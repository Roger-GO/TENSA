"""Convert pandapower result tables into the answers of analyses section 7."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from tensa.core.wrapper.results import (
    GeneratorOutput,
    LineFlow,
    LoadConsumption,
    PflowResult,
    PflowSummary,
)
from tensa.engines.loading import loading_pct
from tensa.engines.pandapower.network import BranchRow, BuiltNetwork
from tensa.engines.reactive_split import split_evenly


def _finite(value: Any) -> float | None:
    number = float(value)
    return number if math.isfinite(number) else None


def _mismatch(net: Any) -> float:
    """The largest power left over at a bus in the solution, in pu of the system base: the
    active one where it is given, and the reactive one where the voltage is not held.

    It is worked out from the voltages the run ended with, whatever method found them: what
    pandapower keeps of the run itself is an earlier run's for some of its methods.
    """
    from pandapower.pypower.idx_bus import BUS_TYPE, VA, VM
    from pandapower.pypower.makeSbus import makeSbus
    from pandapower.pypower.makeYbus import makeYbus

    ppc = net._ppc  # noqa: SLF001 - pandapower keeps the solved network here
    base, bus, gen = ppc["baseMVA"], ppc["bus"], ppc["gen"]
    solved = np.isfinite(bus[:, VM].astype(float)) & np.isfinite(bus[:, VA].astype(float))
    magnitude = np.where(solved, bus[:, VM].real, 0.0)
    voltage = magnitude * np.exp(1j * np.radians(np.where(solved, bus[:, VA].real, 0.0)))
    ybus = makeYbus(base, bus, ppc["branch"])[0]
    left = makeSbus(base, bus, gen, vm=magnitude) - voltage * np.conj(ybus @ voltage)
    kind = bus[:, BUS_TYPE].real
    active = left.real[solved & (kind < 3)]
    reactive = left.imag[solved & (kind == 1)]
    return float(max(np.max(np.abs(part), initial=0.0) for part in (active, reactive)))


def _iterations(net: Any) -> int:
    ppc = net._ppc  # noqa: SLF001
    try:
        return int(ppc.get("iterations", 0))
    except (AttributeError, TypeError, ValueError):
        return 0


def _branch_flow(net: Any, row: BranchRow, *, dc: bool) -> LineFlow:
    if not row.in_service:
        return LineFlow(
            p=0.0,
            q=None if dc else 0.0,
            from_idx=str(row.from_bus),
            to_idx=str(row.to_bus),
            p_to=0.0,
            q_to=None if dc else 0.0,
            loss=0.0,
            rate_a=row.rate_a_mva,
            loading_pct=None,
        )
    first, second = ("from", "to") if row.table == "line" else ("hv", "lv")
    result = net[f"res_{row.table}"].loc[row.index]
    p_from, p_to = result[f"p_{first}_mw"], result[f"p_{second}_mw"]
    q_from = q_to = None
    if not dc:
        # What the branch has to earth as shunts at its buses is part of it.
        square = [float(net.res_bus.at[bus, "vm_pu"]) ** 2 for bus in (row.from_bus, row.to_bus)]
        p_from, p_to = p_from + row.loss_mw[0] * square[0], p_to + row.loss_mw[1] * square[1]
        q_from = result[f"q_{first}_mvar"] - row.charging_mvar[0] * square[0]
        q_to = result[f"q_{second}_mvar"] - row.charging_mvar[1] * square[1]
    p = _finite(p_from) or 0.0
    p_other = _finite(p_to) or 0.0
    q = None if q_from is None else _finite(q_from)
    q_other = None if q_to is None else _finite(q_to)
    return LineFlow(
        p=p,
        q=q,
        from_idx=str(row.from_bus),
        to_idx=str(row.to_bus),
        p_to=p_other,
        q_to=q_other,
        loss=p + p_other,
        rate_a=row.rate_a_mva,
        loading_pct=loading_pct(row.rate_a_mva, p, q, p_other, q_other),
    )


def branch_loadings(net: Any, built: BuiltNetwork, *, dc: bool) -> dict[str, float]:
    """The loading of every rated branch in the net's last solution, as `_branch_flow` has it.

    A study that solves the network many times reads the result tables whole. A branch that is
    off, or whose island has no supply, is left out.
    """
    answer: dict[str, float] = {}
    for table, ends in (("line", ("from", "to")), ("trafo", ("hv", "lv"))):
        rows = [
            row for row in built.branches if row.table == table and row.in_service and row.rate_a_mva
        ]
        if not rows:
            continue
        result = net[f"res_{table}"]
        place = result.index.get_indexer([row.index for row in rows])
        largest = np.zeros(len(rows))
        for side, end in enumerate(ends):
            p = result[f"p_{end}_mw"].to_numpy(dtype=float)[place]
            q = np.zeros(len(rows))
            if not dc:
                buses = [(row.from_bus, row.to_bus)[side] for row in rows]
                square = net.res_bus["vm_pu"].reindex(buses).to_numpy(dtype=float) ** 2
                p = p + np.array([row.loss_mw[side] for row in rows]) * square
                q = result[f"q_{end}_mvar"].to_numpy(dtype=float)[place]
                q = q - np.array([row.charging_mvar[side] for row in rows]) * square
            largest = np.maximum(largest, np.hypot(p, q))
        rate = np.array([row.rate_a_mva for row in rows], dtype=float)
        on = net[table]["in_service"].reindex([row.index for row in rows]).to_numpy(dtype=bool)
        angle = net.res_bus["va_degree"].reindex([row.from_bus for row in rows])
        fed = on & np.isfinite(angle.to_numpy(dtype=float))
        for row, value, counts in zip(rows, 100.0 * largest / rate, fed, strict=True):
            if counts and math.isfinite(value):
                answer[row.key] = float(value)
    return answer


def load_power(built: BuiltNetwork, net: Any) -> dict[int, tuple[float, float]]:
    """What each load of the case draws in the net's last solution, in MW and MVAr, by its row.

    It is worked out from the load's own voltage dependence: the net has every load of a bus
    with the one of them all (see ``network._share_dependence``), so that only their sum is
    right in its table.
    """
    drawn: dict[int, tuple[float, float]] = {}
    for load in built.document.loads:
        index = built.loads[load.key]
        row = net.load.loc[index]
        v = float(net.res_bus.at[load.bus, "vm_pu"])
        if not bool(row["in_service"]) or not math.isfinite(v):
            drawn[index] = (0.0, 0.0)
            continue
        scaling = float(row["scaling"])
        p, q = float(row["p_mw"]) * scaling, float(row["q_mvar"]) * scaling
        if load.zip is not None:
            (zp, ip, _pp), (zq, iq, _pq) = load.zip.p, load.zip.q
            p *= zp * v**2 + ip * v + 1.0 - zp - ip
            q *= zq * v**2 + iq * v + 1.0 - zq - iq
        drawn[index] = (p, q)
    return drawn


def _unsaid_by_voltage(built: BuiltNetwork, net: Any) -> dict[int, tuple[float, float]]:
    """By bus, what its loads draw past their power at 1 pu, in MW and MVAr.

    pandapower solves with the voltage dependence of the loads, and then gives a unit that
    holds a voltage what flows out of its bus and the power the loads there have at 1 pu
    (``pypower/pfsoln.py``). What is missing of its output is this. The unit and the shunt that
    cancel at 1 pu (``network._pair_at``) count the same way.
    """
    more: dict[int, tuple[float, float]] = {}
    drawn = load_power(built, net)
    for load in built.document.loads:
        row = net.load.loc[built.loads[load.key]]
        if not bool(row["in_service"]) or load.zip is None:
            continue
        p, q = drawn[built.loads[load.key]]
        scaling = float(row["scaling"])
        before = more.get(load.bus, (0.0, 0.0))
        more[load.bus] = (
            before[0] + p - float(row["p_mw"]) * scaling,
            before[1] + q - float(row["q_mvar"]) * scaling,
        )
    for bus, (_unit, shunt) in built.pairs.items():
        square = float(net.res_bus.at[bus, "vm_pu"]) ** 2 - 1.0
        if bus in more and bool(net.shunt.at[shunt, "in_service"]) and math.isfinite(square):
            p, q = (float(net.shunt.at[shunt, name]) for name in ("p_mw", "q_mvar"))
            more[bus] = (more[bus][0] - p * square, more[bus][1] - q * square)
    return more


def _generator_values(
    built: BuiltNetwork,
    *,
    dc: bool,
    optimal: bool = False,
    limits: bool = False,
) -> dict[str, tuple[float, float | None]]:
    """Read every generator. What an ext_grid gives past its schedule is shared: the active power
    over the units that meet the balance of its bus, the reactive power over those that hold its
    voltage. One beside them gives what it is set to."""
    net = built.net
    values: dict[str, tuple[float, float | None]] = {}
    ref_buses = {row.bus for row in built.generators if row.is_ref}
    unsaid = {} if dc or optimal else _unsaid_by_voltage(built, net)
    # Of a dispatch each element has its own output. In a power flow the ext_grid stands for
    # every unit that holds its bus: what it gives past its own schedule is shared over them.
    for bus in [] if optimal else sorted(ref_buses):
        rows = [row for row in built.generators if row.bus == bus and row.in_service and row.holds]
        ext_rows = [row for row in rows if row.table == "ext_grid"]
        if not ext_rows:
            continue
        ext_p = sum(float(net.res_ext_grid.at[row.index, "p_mw"]) for row in ext_rows)
        ext_q = 0.0 if dc else sum(
            float(net.res_ext_grid.at[row.index, "q_mvar"]) for row in ext_rows
        )
        more_p, more_q = unsaid.get(bus, (0.0, 0.0))
        ext_p += more_p - sum(row.p_mw for row in ext_rows)
        ext_q += more_q - sum(row.q_mvar for row in ext_rows)
        meeting = [row.key for row in rows if row.balances] or [row.key for row in rows]
        for row in rows:
            values[row.key] = (
                row.p_mw + (ext_p / len(meeting) if row.key in meeting else 0.0),
                None if dc else row.q_mvar + ext_q / len(rows),
            )
    for row in built.generators:
        if row.key in values:
            continue
        if not row.in_service:
            values[row.key] = (0.0, None if dc else 0.0)
            continue
        table = getattr(net, f"res_{row.table}")
        values[row.key] = (
            float(table.at[row.index, "p_mw"]),
            None if dc else float(table.at[row.index, "q_mvar"]),
        )
    for bus in unsaid.keys() - ref_buses:
        # A unit that is held at a limit gives what the limit says.
        free = [
            row
            for row in built.generators
            if row.bus == bus and row.in_service and row.table == "gen"
            and not (limits and _at_limit(net, row.index))
        ]
        for row in free:
            p, q = values[row.key]
            values[row.key] = (p, (q or 0.0) + unsaid[bus][1] / len(free))
    if not (dc or optimal or limits):
        _share_reactive(built, values, ref_buses)
    return values


def _at_limit(net: Any, index: int) -> bool:
    """Whether a unit's reactive output in the last solution is one of its limits."""
    q = float(net.res_gen.at[index, "q_mvar"])
    return any(
        name in net.gen and math.isclose(q, float(net.gen.at[index, name]), abs_tol=1e-9)
        for name in ("min_q_mvar", "max_q_mvar")
    )


def _share_reactive(
    built: BuiltNetwork,
    values: dict[str, tuple[float, float | None]],
    ref_buses: set[int],
) -> None:
    """Split a bus's reactive power over its voltage-holding units by the shared rule."""
    at_bus: dict[int, list[Any]] = {}
    for row in built.generators:
        if row.in_service and row.table == "gen" and row.bus not in ref_buses:
            at_bus.setdefault(row.bus, []).append(row)
    for rows in at_bus.values():
        total = sum(values[row.key][1] or 0.0 for row in rows)
        shares = split_evenly(total, [row.q_mvar for row in rows])
        for row, share in zip(rows, shares, strict=True):
            values[row.key] = (values[row.key][0], share)


def pflow_result(
    built: BuiltNetwork, *, dc: bool = False, limits: bool = False
) -> PflowResult:
    """The converged AC or DC power flow, in ANDES's units and signs.

    ``limits`` says that the run held the generators to their reactive limits.
    """
    net = built.net
    bus_voltages: dict[int | str, float] = {}
    bus_angles: dict[int | str, float] = {}
    for number in built.buses:
        key = f"bus:{number}"
        angle = float(net.res_bus.at[number, "va_degree"])
        if not math.isfinite(angle):
            continue  # out of service, or with nothing to feed it
        bus_voltages[key] = 1.0 if dc else float(net.res_bus.at[number, "vm_pu"])
        bus_angles[key] = math.radians(angle)
    line_flows = {row.key: _branch_flow(net, row, dc=dc) for row in built.branches}
    generator_values = _generator_values(built, dc=dc, limits=limits)
    generator_outputs: dict[str, GeneratorOutput] = {}
    records = {unit.key: unit for unit in built.document.generators if unit.in_service}
    for row in built.generators:
        p_mw, q_mvar = generator_values[row.key]
        record = records.get(row.key)
        generator_outputs[row.key] = GeneratorOutput(
            p=p_mw,
            q=q_mvar,
            v=bus_voltages.get(f"bus:{row.bus}", 0.0),
            bus=row.bus,
            q_min=None if record is None else record.q_min_mvar,
            q_max=None if record is None else record.q_max_mvar,
        )
    load_consumption: dict[str, LoadConsumption] = {}
    document_loads = {load.key: load for load in built.document.loads}
    drawn = {} if dc else load_power(built, net)
    for key, index in built.loads.items():
        load = document_loads[key]
        p_mw, q_mvar = 0.0, None
        if not dc:
            p_mw, q_mvar = drawn[index]
        elif load.in_service:
            p_mw = float(net.res_load.at[index, "p_mw"])
        load_consumption[key] = LoadConsumption(p=p_mw, q=q_mvar, bus=load.bus)

    generation_p = sum(output.p for output in generator_outputs.values())
    generation_q = None if dc else sum(output.q or 0.0 for output in generator_outputs.values())
    load_p = sum(load.p for load in load_consumption.values())
    load_q = None if dc else sum(load.q or 0.0 for load in load_consumption.values())
    # The case's own shunts: a branch's charging is in the losses of the branch.
    shunt_rows = list(built.shunts.values())
    if dc:
        # pandapower draws the power at 1 pu in its equations and lists it at the set voltage.
        fed = np.isfinite(net.res_bus.va_degree.loc[net.shunt.bus.loc[shunt_rows]].to_numpy(dtype=float))
        own = net.shunt.loc[shunt_rows]
        shunt_p = float((own.p_mw * own.step * own.in_service)[fed].sum())
    else:
        shunt_p = float(net.res_shunt.p_mw.loc[shunt_rows].sum())
    shunt_q = None if dc else float(net.res_shunt.q_mvar.loc[shunt_rows].sum())
    loss_p = sum(flow.loss for flow in line_flows.values())
    loss_q = None if dc else sum(
        (flow.q or 0.0) + (flow.q_to or 0.0) for flow in line_flows.values()
    )
    ref_rows = [row for row in built.generators if row.is_ref and row.in_service and row.holds]
    ref_rows = [row for row in ref_rows if row.balances] or ref_rows
    slack_p = sum(generator_outputs[row.key].p for row in ref_rows) if ref_rows else None
    slack_q = None if dc else (
        sum(generator_outputs[row.key].q or 0.0 for row in ref_rows) if ref_rows else None
    )
    keys: dict[str, dict[str, str]] = {
        "bus": {str(key): str(key) for key in bus_voltages},
        "line": {key: key for key in line_flows},
        "generator": {key: key for key in generator_outputs},
        "load": {key: key for key in load_consumption},
    }
    return PflowResult(
        converged=True,
        iterations=_iterations(net),
        mismatch=_mismatch(net) if not dc else 0.0,
        bus_voltages=bus_voltages,
        bus_angles=bus_angles,
        line_flows=line_flows,
        generator_outputs=generator_outputs,
        load_consumption=load_consumption,
        summary=PflowSummary(
            generation_p=generation_p,
            generation_q=generation_q,
            load_p=load_p,
            load_q=load_q,
            shunt_p=shunt_p,
            shunt_q=shunt_q,
            loss_p=loss_p,
            loss_q=loss_q,
            slack_p=slack_p,
            slack_q=slack_q,
        ),
        keys=keys,
    )


def failed_pflow(built: BuiltNetwork) -> PflowResult:
    """A non-convergence answer using only the failed run's internal state."""
    return PflowResult(
        converged=False,
        iterations=_iterations(built.net),
        mismatch=_mismatch(built.net),
        bus_voltages={},
        bus_angles={},
    )


def opf_result(built: BuiltNetwork, network_model: str) -> dict[str, Any]:
    """The AC or DC OPF answer without its cost; the prices are positive, in $/MWh."""
    net = built.net
    dc = network_model == "dc"
    generator_values = _generator_values(built, dc=dc, optimal=True)
    generators = [
        {"key": row.key, "p_mw": generator_values[row.key][0], "q_mvar": generator_values[row.key][1]}
        for row in built.generators
    ]
    buses = []
    for number in built.buses:
        angle = _finite(net.res_bus.at[number, "va_degree"])
        # A bus without a supply has no price, which pandapower gives as zero.
        price = None if angle is None else _finite(net.res_bus.at[number, "lam_p"])
        buses.append(
            {
                "key": f"bus:{number}",
                "v_pu": 1.0 if dc else _finite(net.res_bus.at[number, "vm_pu"]),
                "angle_rad": None if angle is None else math.radians(angle),
                "price_usd_mwh": price,
            }
        )
    branches = []
    for row in built.branches:
        flow = _branch_flow(net, row, dc=dc)
        branches.append({"key": row.key, "p_from_mw": flow.p, "loading_pct": flow.loading_pct})
    return {
        "converged": True,
        "status": "converged",
        "network_model": network_model,
        "generators": generators,
        "buses": buses,
        "branches": branches,
    }
