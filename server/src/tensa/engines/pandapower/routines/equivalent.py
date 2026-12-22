"""Ward equivalent of the buses that are not kept, at pandapower's solved power flow.

pandapower ships a Ward reduction (``grid_equivalents.get_equivalent``) that this study does
not use, because its branches and loads do not rebuild the network they stand for: it merges
the lines and shunts between kept buses into the new elements, it scales the equivalent
shunts by the squared voltage a second time, and it takes the admittance matrix to be
symmetric, which it is not where a phase-shifting transformer is taken away. The elimination
is therefore done here on the admittance matrix pandapower builds.
"""

from __future__ import annotations

import copy
import math
from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.pandapower.convert import _branch_flow
from tensa.engines.pandapower.network import BuiltNetwork
from tensa.engines.routines import Answer

_METHOD = (
    "Ward equivalent: the buses outside the kept ones are eliminated from pandapower's "
    "admittance matrix at its solved Newton power flow. The branches come in addition to those "
    "between kept buses, and what they do not carry of the flow into the part taken away is a "
    "constant-power load."
)
# An admittance under this, in pu, is rounding: its flow is part of the added load anyway.
_NO_COUPLING_PU = 1.0e-9
# Columns of the elimination solved at a time, which bounds its memory on a large case.
_COLUMNS = 256


def _solve(net: Any, *, init: str) -> str | None:
    """Solve ``net`` as the engine's own power flow does; a reason when it has no solution."""
    import pandapower as pp
    from pandapower.powerflow import LoadflowNotConverged

    try:
        pp.runpp(
            net,
            algorithm="nr",
            init=init,
            calculate_voltage_angles=True,
            tolerance_mva=1.0e-8,  # pu, whatever its name says
            trafo_model="pi",
            numba=False,
        )
    except LoadflowNotConverged as exc:
        return str(exc) or "it did not converge"
    return None


def _kept_numbers(built: BuiltNetwork, keys: list[str]) -> list[int]:
    """The bus numbers of ``keys``, once each, with every reference bus in service among them."""
    by_key = {bus.key: number for number, bus in built.buses.items()}
    for key in keys:
        if key not in by_key:
            raise ElementValidationError(f"keep names {key!r}, which is not a bus of the case")
    numbers = list(dict.fromkeys(by_key[key] for key in keys))
    kept = set(numbers)
    references = {row.bus for row in built.generators if row.table == "ext_grid" and row.in_service}
    if not references:
        raise ElementValidationError(
            "a Ward equivalent starts from a solved power flow, and the case has no reference "
            "generator in service to solve one with"
        )
    missing = [
        built.buses[number].key
        for number in sorted(references - kept)
        if bool(built.net.bus.at[number, "in_service"])
    ]
    if missing:
        raise ElementValidationError(
            "every reference bus must be kept for a Ward equivalent; missing " + ", ".join(missing)
        )
    return numbers


def _coupling(ybus: Any, boundary: Any, outside: Any) -> Any:
    """``Y_be Y_ee^-1 Y_eb``: how the kept buses are joined through the ones taken away.

    Its entry (i, j), with i and j apart, is the admittance of the branch between them.
    """
    from scipy.sparse import csc_matrix  # type: ignore[import-untyped]
    from scipy.sparse.linalg import splu  # type: ignore[import-untyped]

    rows = csc_matrix(ybus)[boundary, :][:, outside].tocsr()
    columns = csc_matrix(ybus)[:, boundary][outside, :].tocsc()
    factor = splu(csc_matrix(ybus)[outside, :][:, outside].tocsc())
    answer = np.zeros((len(boundary), len(boundary)), dtype=complex)
    for start in range(0, len(boundary), _COLUMNS):
        part = columns[:, start : start + _COLUMNS].toarray()
        answer[:, start : start + _COLUMNS] = rows @ factor.solve(part)
    return answer


def _equivalent_net(
    built: BuiltNetwork, net: Any, kept: set[int], pairs: Any, impedance: Any, loads: Any
) -> Any:
    """The kept part of the solved ``net`` with the equivalent's branches and loads."""
    import pandapower as pp

    small = copy.deepcopy(net)
    small.bus.loc[~small.bus.index.isin(kept), "in_service"] = False
    dropped = [row for row in built.branches if not {row.from_bus, row.to_bus} <= kept]
    for table in ("line", "trafo"):
        off = [row.index for row in dropped if row.table == table]
        small[table].loc[off, "in_service"] = False
    # The charging of a branch built as a transformer stands on its buses as a shunt.
    charging = [f"{row.key} charging" for row in dropped if row.table == "trafo"]
    small.shunt.loc[small.shunt["name"].isin(charging), "in_service"] = False
    if len(pairs):
        pp.create_impedances(
            small, pairs[:, 0], pairs[:, 1], impedance.real, impedance.imag, built.base_mva
        )
    numbers = list(loads)
    pp.create_loads(
        small,
        numbers,
        p_mw=[loads[number].real for number in numbers],
        q_mvar=[loads[number].imag for number in numbers],
    )
    return small


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Replace every bus outside ``keep`` by branches and loads at the buses it hung on."""
    from pandapower.pypower.makeYbus import makeYbus

    built = state.require_built()
    numbers = _kept_numbers(built, list(options["keep"]))
    kept = set(numbers)
    notes = list(built.notes)
    net = copy.deepcopy(built.net)
    failure = _solve(net, init="auto")
    if failure is not None:
        return Answer(
            method=_METHOD,
            converged=False,
            status=f"the power flow of the case has no solution: {failure}",
            notes=notes,
        )
    supplied = set(net.res_bus.index[net.res_bus["vm_pu"].notna()])
    dead = [built.buses[number].key for number in numbers if number not in supplied]
    if dead:
        raise ElementValidationError(
            "a kept bus must have a voltage; these are out of service or have no supply: "
            + ", ".join(dead)
        )

    # What flows from each kept bus into the part that is taken away, in MVA.
    into: dict[int, complex] = {}
    for row in built.branches:
        ends = {row.from_bus, row.to_bus}
        if not row.in_service or not ends <= supplied or len(ends & kept) != 1:
            continue
        flow = _branch_flow(net, row, dc=False)
        if row.from_bus in kept:
            into[row.from_bus] = into.get(row.from_bus, 0j) + complex(flow.p, flow.q or 0.0)
        else:
            into[row.to_bus] = into.get(row.to_bus, 0j) + complex(flow.p_to, flow.q_to or 0.0)
    boundary = sorted(into)

    pairs = np.empty((0, 2), dtype=int)
    impedance = np.empty(0, dtype=complex)
    if len(boundary) > 1:
        lookup = net._pd2ppc_lookups["bus"]  # noqa: SLF001 - the only record of the order
        ppc = net._ppc  # noqa: SLF001
        ybus = makeYbus(ppc["baseMVA"], ppc["bus"], np.real(ppc["branch"]).astype(float))[0]
        outside = [int(lookup[number]) for number in sorted(supplied - kept)]
        try:
            joined = _coupling(ybus, [int(lookup[number]) for number in boundary], outside)
        except RuntimeError as exc:
            return Answer(
                method=_METHOD,
                converged=False,
                status=f"the part to take away cannot be eliminated: {exc}",
                notes=notes,
            )
        # A phase shift in the part taken away makes the two directions differ. A branch of
        # R and X has one value, their mean, and the rest of the flow goes to the loads.
        mean = (joined + joined.T) / 2.0
        first, second = np.nonzero(np.triu(np.abs(mean) > _NO_COUPLING_PU, k=1))
        impedance = 1.0 / mean[first, second]
        places = np.array(boundary)
        pairs = np.column_stack([places[first], places[second]])
        shifted = int(
            np.sum(
                np.abs(joined - joined.T)[first, second] > 1.0e-6 * np.abs(mean[first, second])
            )
        )
        if shifted:
            notes.append(
                f"{shifted} branches of the equivalent stand for paths through a phase shift, "
                "which R and X alone cannot hold. The added loads make up for it at this "
                "operating point only."
            )
        voltage = net.res_bus["vm_pu"] * np.exp(1j * np.radians(net.res_bus["va_degree"]))
        at_first = voltage.loc[pairs[:, 0]].to_numpy()
        at_second = voltage.loc[pairs[:, 1]].to_numpy()
        current = (at_first - at_second) / impedance
        for places, power in (
            (pairs[:, 0], at_first * np.conj(current)),
            (pairs[:, 1], -at_second * np.conj(current)),
        ):
            for number, mva in zip(places.tolist(), power * built.base_mva, strict=True):
                into[number] -= complex(mva)

    # The equivalent is solved from the voltages it has to give back.
    small = _equivalent_net(built, net, kept, pairs, impedance, into)
    failure = _solve(small, init="results")
    if failure is not None:
        return Answer(
            method=_METHOD,
            converged=False,
            status=f"the power flow of the equivalent has no solution: {failure}",
            notes=notes,
        )
    before, after = net.res_bus["vm_pu"], small.res_bus["vm_pu"]
    notes.append(
        "The added loads hold the generation, loads, shunts and charging of the part taken "
        "away at this operating point. They do not follow the voltage, and no generator there "
        "holds one any more."
    )
    return Answer(
        method=_METHOD,
        summary={"buses_before": len(built.buses), "buses_after": len(numbers)},
        tables={
            "branches": [
                {
                    "from_key": built.buses[int(a)].key,
                    "to_key": built.buses[int(b)].key,
                    "r_pu": float(z.real),
                    "x_pu": float(z.imag),
                }
                for (a, b), z in zip(pairs, impedance, strict=True)
            ],
            "buses": [
                {
                    "key": built.buses[number].key,
                    "p_mw": into.get(number, 0j).real,
                    "q_mvar": into.get(number, 0j).imag,
                    "v_pu": _number(after.at[number]),
                    "v_before_pu": _number(before.at[number]),
                }
                for number in numbers
            ],
        },
        notes=notes,
    )


def _number(value: Any) -> float | None:
    number = float(value)
    return number if math.isfinite(number) else None
