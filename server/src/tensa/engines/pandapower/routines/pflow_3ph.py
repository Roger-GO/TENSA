"""Three-phase power flow with pandapower's sequence-frame solver."""

from __future__ import annotations

import cmath
import copy
import math
from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.pandapower.network import BuiltNetwork, GeneratorRow
from tensa.engines.routines import Answer

METHOD = (
    "pandapower couples a Newton positive-sequence power flow to zero- and "
    "negative-sequence current-injection solutions, using wye loads and the given sequence data."
)


# A zero-sequence magnetising impedance this many percent of the leakage is an open circuit.
_OPEN_PERCENT = 1.0e10

# pandapower divides the short-circuit power of an external grid by this voltage factor.
_GRID_VOLTAGE_FACTOR = 1.1


def _finite(value: Any) -> float | None:
    """Read a result cell without turning an unsupplied element into a number."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


# How near the power of the units has to come to what it is meant to be, in MW.
_SETTLED_MW = 1.0e-6
_MOST_ROUNDS = 50


def _held_buses(net: Any) -> list[int]:
    """The buses whose voltage a unit holds, without the reference."""
    reference = set(net.ext_grid.bus[net.ext_grid.in_service.astype(bool)])
    return [
        int(bus) for bus in dict.fromkeys(net.gen.bus[net.gen.in_service.astype(bool)])
        if bus not in reference
    ]


def _apply_load_shares(net: Any, built: BuiltNetwork, rows: Any) -> None:
    """Replace each listed constant-power load by its three wye phase loads.

    The loads on a bus whose voltage a unit holds are all replaced: ``solve_three_phase`` takes
    their power off the unit's, and reads it from the phase loads.
    """
    import pandapower as pp

    if not isinstance(rows, list):
        raise ElementValidationError("load_shares must be a list of load rows")
    held = set(_held_buses(net))
    listed = {row.get("key") for row in rows if isinstance(row, dict)}
    rows = rows + [
        {"key": key, "a": 1.0 / 3.0, "b": 1.0 / 3.0, "c": 1.0 / 3.0}
        for key, index in built.loads.items()
        if key not in listed and int(net.load.at[index, "bus"]) in held
    ]
    seen: set[str] = set()
    for place, row in enumerate(rows, start=1):
        key = row.get("key") if isinstance(row, dict) else None
        if not isinstance(key, str) or key not in built.loads:
            raise ElementValidationError(f"load_shares row {place} names unknown load {key!r}")
        if key in seen:
            raise ElementValidationError(f"load_shares lists load {key!r} more than once")
        seen.add(key)
        try:
            shares = tuple(float(row[phase]) for phase in ("a", "b", "c"))
        except (KeyError, TypeError, ValueError):
            raise ElementValidationError(
                f"load_shares for {key!r} must give a number for each of a, b and c"
            ) from None
        if abs(sum(shares) - 1.0) > 1.0e-6:
            raise ElementValidationError(
                f"load_shares for {key!r} sum to {sum(shares):.12g}, not 1 within 1e-6"
            )
        index = built.loads[key]
        p_mw = float(net.load.at[index, "p_mw"])
        q_mvar = float(net.load.at[index, "q_mvar"])
        net.load.at[index, "p_mw"] = 0.0
        net.load.at[index, "q_mvar"] = 0.0
        pp.create_asymmetric_load(
            net,
            bus=int(net.load.at[index, "bus"]),
            p_a_mw=p_mw * shares[0],
            p_b_mw=p_mw * shares[1],
            p_c_mw=p_mw * shares[2],
            q_a_mvar=q_mvar * shares[0],
            q_b_mvar=q_mvar * shares[1],
            q_c_mvar=q_mvar * shares[2],
            scaling=float(net.load.at[index, "scaling"]),
            in_service=bool(net.load.at[index, "in_service"]),
            type="wye",
            name=key,
        )


def _machine_data(net: Any, built: BuiltNetwork, options: dict[str, Any]) -> None:
    """Give every sequence network the machine impedance behind its injection."""
    generators = {generator.key: generator for generator in built.document.generators}
    x2_ratio = float(options["machine_x2_x1"])
    x0_ratio = float(options["machine_x0_x1"])
    for row in built.generators:
        if not row.in_service:
            continue
        generator = generators[row.key]
        reactance = generator.x_subtransient_pu
        if reactance is None or reactance <= 0.0:
            raise ElementValidationError(
                f"generator {row.key!r} has no positive subtransient reactance; "
                "the three-phase sequence networks need one"
            )
        resistance = float(generator.r_source_pu or 0.0)
        mbase = float(generator.mbase_mva or built.base_mva)
        table = getattr(net, row.table)
        if row.table == "ext_grid":
            # pandapower gives the grid one impedance for the positive and the negative sequence.
            # The reference holds the positive-sequence voltage at its bus, so only the negative
            # sequence sees it, and it is given that one here.
            negative = reactance * x2_ratio
            zero = reactance * x0_ratio
            if negative <= 0.0 or zero <= 0.0:
                raise ElementValidationError(
                    "machine_x2_x1 and machine_x0_x1 must be above 0: the reference's "
                    "sequence networks need an impedance"
                )
            impedance = math.hypot(resistance, negative)
            table.at[row.index, "s_sc_max_mva"] = _GRID_VOLTAGE_FACTOR * mbase / impedance
            table.at[row.index, "rx_max"] = resistance / negative
            table.at[row.index, "x0x_max"] = zero / negative
            table.at[row.index, "r0x0_max"] = resistance / zero
            continue
        _earth_path(net, row, resistance, reactance * x0_ratio, mbase)


def _earth_path(net: Any, row: GeneratorRow, r_pu: float, x0_pu: float, mbase_mva: float) -> None:
    """Let the zero sequence through a machine other than the reference.

    pandapower gives only the external grid one. A delta-star transformer with nothing on its
    delta side is what earths a network and nothing else: open to the positive and the negative
    sequence, and its leakage to earth in the zero sequence, which is given the machine's.
    """
    import pandapower as pp

    if x0_pu <= 0.0:
        raise ElementValidationError(
            "machine_x0_x1 must be above 0: the machines' zero-sequence network needs an impedance"
        )
    voltage = float(net.bus.at[row.bus, "vn_kv"])
    delta = pp.create_bus(net, vn_kv=voltage, name=f"{row.key} earth")
    impedance = 100.0 * math.hypot(r_pu, x0_pu)
    pp.create_transformer_from_parameters(
        net,
        hv_bus=delta,
        lv_bus=row.bus,
        sn_mva=mbase_mva,
        vn_hv_kv=voltage,
        vn_lv_kv=voltage,
        vk_percent=impedance,
        vkr_percent=100.0 * r_pu,
        pfe_kw=0.0,
        i0_percent=0.0,
        vector_group="Dyn",
        vk0_percent=impedance,
        vkr0_percent=100.0 * r_pu,
        mag0_percent=_OPEN_PERCENT,
        mag0_rx=0.0,
        si0_hv_partial=0.5,
        name=f"{row.key} earth",
    )


def _sequence_data(net: Any, built: BuiltNetwork, options: dict[str, Any]) -> None:
    """Add the zero-sequence line, transformer and machine data the solver reads."""
    for column, ratio_name in (
        ("r0_ohm_per_km", "line_r0_r1"),
        ("x0_ohm_per_km", "line_x0_x1"),
        ("c0_nf_per_km", "line_b0_b1"),
    ):
        positive = column.replace("0_", "_", 1)
        net.line[column] = net.line[positive].astype(float) * float(options[ratio_name])
    if not net.trafo.empty:
        ratio = float(options["transformer_x0_x1"])
        net.trafo["vector_group"] = str(options["transformer_connection"])
        net.trafo["vk0_percent"] = net.trafo["vk_percent"].astype(float) * ratio
        net.trafo["vkr0_percent"] = net.trafo["vkr_percent"].astype(float) * ratio
        # The case has no zero-sequence magnetising data, so there is no magnetising path. Very
        # large and not infinite, since pandapower works out the star's delta with it.
        net.trafo["mag0_percent"] = _OPEN_PERCENT
        net.trafo["mag0_rx"] = 0.0
        net.trafo["si0_hv_partial"] = 0.5
    _machine_data(net, built, options)


def _unbalance(va: complex, vb: complex, vc: complex) -> float | None:
    """V2/V1 in percent from the phase voltages' symmetrical components."""
    rotation = cmath.exp(2.0j * math.pi / 3.0)
    v1 = (va + rotation * vb + rotation * rotation * vc) / 3.0
    v2 = (va + rotation * rotation * vb + rotation * vc) / 3.0
    if abs(v1) <= 1.0e-12:
        return None
    return 100.0 * abs(v2) / abs(v1)


def bus_rows(net: Any, built: BuiltNetwork) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for number, bus in built.buses.items():
        values = [_finite(net.res_bus_3ph.at[number, f"vm_{phase}_pu"]) for phase in "abc"]
        angles = [_finite(net.res_bus_3ph.at[number, f"va_{phase}_degree"]) for phase in "abc"]
        unbalance = None
        phasors = [
            cmath.rect(value, math.radians(angle))
            for value, angle in zip(values, angles, strict=True)
            if value is not None and angle is not None
        ]
        if len(phasors) == 3:
            unbalance = _unbalance(phasors[0], phasors[1], phasors[2])
        rows.append(
            {
                "key": bus.key,
                "va_pu": values[0],
                "vb_pu": values[1],
                "vc_pu": values[2],
                "unbalance_pct": unbalance,
            }
        )
    return rows


def branch_rows(net: Any, built: BuiltNetwork) -> tuple[list[dict[str, Any]], float | None]:
    """Read from-end phase flows and accumulate from plus to active losses."""
    rows: list[dict[str, Any]] = []
    losses = 0.0
    loss_seen = False
    for branch in built.branches:
        result = getattr(net, f"res_{branch.table}_3ph")
        from_end = "from" if branch.table == "line" else "hv"
        to_end = "to" if branch.table == "line" else "lv"
        row: dict[str, Any] = {"key": branch.key}
        for phase in "abc":
            if branch.in_service:
                p = _finite(result.at[branch.index, f"p_{phase}_{from_end}_mw"])
                q = _finite(result.at[branch.index, f"q_{phase}_{from_end}_mvar"])
                p_to = _finite(result.at[branch.index, f"p_{phase}_{to_end}_mw"])
            else:
                p, q, p_to = 0.0, 0.0, 0.0
            row[f"p{phase}_mw"] = p
            row[f"q{phase}_mvar"] = q
            if p is not None and p_to is not None:
                losses += p + p_to
                loss_seen = True
        rows.append(row)
    return rows, losses if loss_seen else None


def three_phase_network(built: BuiltNetwork, options: dict[str, Any]) -> tuple[Any, list[str]]:
    """A net of its own with the loads by phase and the sequence data, and what to say of it."""
    net = copy.deepcopy(built.net)
    notes = list(built.notes)
    _apply_load_shares(net, built, options["load_shares"])
    _sequence_data(net, built, options)
    if any(load.zip is not None for load in built.document.loads):
        notes.append("The three-phase solver treats every load as constant power.")
    notes.append("Zero- and negative-sequence machine resistances equal the source resistance.")
    if any(row.in_service and row.table != "ext_grid" for row in built.generators):
        notes.append(
            "pandapower's three-phase power flow gives only the reference bus a path for the "
            "negative sequence; the other machines carry positive and zero sequence."
        )
    return net, notes


def _drawn(net: Any, bus: int) -> float:
    """The positive-sequence power the phase loads of a solved bus draw, in MW of three phases."""
    turn = cmath.exp(2.0j * math.pi / 3.0)
    loads = net.asymmetric_load
    here = loads[(loads["bus"] == bus) & loads["in_service"].astype(bool)]
    voltage, current = 0.0j, 0.0j
    for phase, factor in (("a", 1.0), ("b", turn), ("c", turn * turn)):
        at = cmath.rect(
            float(net.res_bus_3ph.at[bus, f"vm_{phase}_pu"]),
            math.radians(float(net.res_bus_3ph.at[bus, f"va_{phase}_degree"])),
        )
        if not cmath.isfinite(at) or not at:
            return 0.0
        power = complex(
            float((here[f"p_{phase}_mw"] * here["scaling"]).sum()),
            float((here[f"q_{phase}_mvar"] * here["scaling"]).sum()),
        )
        voltage += factor * at / 3.0
        current += factor * (power / at).conjugate() / 3.0
    return 3.0 * (voltage * current.conjugate()).real


def solve_three_phase(net: Any, options: dict[str, Any]) -> str | None:
    """Solve the net where it stands; why there is no solution, or None with one.

    On a bus whose voltage a unit holds, pandapower's positive sequence leaves out the phase
    loads and counts a balanced load three times. So all loads there are phase loads, and what
    they draw is taken off the power of the unit until the two agree.
    """
    given = net.gen["p_mw"].copy()
    first = {
        bus: next(iter(net.gen.index[(net.gen["bus"] == bus) & net.gen["in_service"].astype(bool)]))
        for bus in _held_buses(net)
    }
    loads = net.asymmetric_load
    on = loads["scaling"] * loads["in_service"].astype(bool)
    total = (loads["p_a_mw"] + loads["p_b_mw"] + loads["p_c_mw"]) * on
    drawn = {bus: float(total[loads["bus"] == bus].sum()) for bus in first}
    try:
        for _ in range(_MOST_ROUNDS):
            for bus, unit in first.items():
                net.gen.at[unit, "p_mw"] = float(given[unit]) - drawn[bus]
            failure = _solve_once(net, options)
            if failure is not None:
                return failure
            now = {bus: _drawn(net, bus) for bus in first}
            if all(abs(now[bus] - drawn[bus]) < _SETTLED_MW for bus in first):
                return None
            drawn = now
    finally:
        net.gen["p_mw"] = given
    return "the power of the units and of the loads beside them did not settle"


def _solve_once(net: Any, options: dict[str, Any]) -> str | None:
    from pandapower.pf.runpp_3ph import runpp_3ph
    from pandapower.powerflow import LoadflowNotConverged

    try:
        runpp_3ph(
            net,
            calculate_voltage_angles=True,
            # The solver compares this with a mismatch in pu, and its outer loop ends at 3e-8.
            tolerance_mva=1.0e-9,
            # With no magnetising branch in the case's transformers, T and pi are the same.
            trafo_model="t",
            numba=False,
        )
    except NotImplementedError:
        raise ElementValidationError(
            f"pandapower's three-phase power flow has no {options['transformer_connection']} "
            "transformers; use YNyn or Dyn, or another engine"
        ) from None
    except LoadflowNotConverged as exc:
        return str(exc)
    # The outer loop goes on while a mismatch is above the tolerance, which one that is not a
    # number never is: a run that diverged ends there and is called solved.
    from pandapower.topology import unsupplied_buses

    fed = net.bus.index[net.bus["in_service"].astype(bool)].difference(list(unsupplied_buses(net)))
    volts = net.res_bus_3ph.loc[fed, ["vm_a_pu", "vm_b_pu", "vm_c_pu"]].to_numpy(dtype=float)
    if not np.all(np.isfinite(volts)):
        return (
            "pandapower's three-phase iteration diverged. Only the reference carries negative "
            "sequence there, so a weak reference or a large unbalance can leave it no solution."
        )
    return None


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Solve the loaded case per phase on a deep copy of its pandapower net."""
    built = state.require_built()
    net, notes = three_phase_network(built, options)
    failure = solve_three_phase(net, options)
    if failure is not None:
        return Answer(METHOD, converged=False, status=failure, notes=notes)

    buses = bus_rows(net, built)
    branches, loss_mw = branch_rows(net, built)
    unbalances = [row["unbalance_pct"] for row in buses if row["unbalance_pct"] is not None]
    return Answer(
        method=METHOD,
        summary={
            "max_unbalance_pct": max(unbalances) if unbalances else None,
            "loss_mw": loss_mw,
        },
        tables={"buses": buses, "branches": branches},
        notes=notes,
    )
