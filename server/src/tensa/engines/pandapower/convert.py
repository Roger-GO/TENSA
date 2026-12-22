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
    if row.table == "line":
        result = net.res_line.loc[row.index]
        p_from, p_to = result["p_from_mw"], result["p_to_mw"]
        q_from = None if dc else result["q_from_mvar"]
        q_to = None if dc else result["q_to_mvar"]
    else:
        result = net.res_trafo.loc[row.index]
        p_from, p_to = result["p_hv_mw"], result["p_lv_mw"]
        q_from = q_to = None
        if not dc:
            v_from = float(net.res_bus.at[row.from_bus, "vm_pu"])
            v_to = float(net.res_bus.at[row.to_bus, "vm_pu"])
            q_from = result["q_hv_mvar"] - row.charging_mvar[0] * v_from**2
            q_to = result["q_lv_mvar"] - row.charging_mvar[1] * v_to**2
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
                q = result[f"q_{end}_mvar"].to_numpy(dtype=float)[place]
                if table == "trafo":
                    buses = [(row.from_bus, row.to_bus)[side] for row in rows]
                    v = net.res_bus["vm_pu"].reindex(buses).to_numpy(dtype=float)
                    q = q - np.array([row.charging_mvar[side] for row in rows]) * v**2
            largest = np.maximum(largest, np.hypot(p, q))
        rate = np.array([row.rate_a_mva for row in rows], dtype=float)
        on = net[table]["in_service"].reindex([row.index for row in rows]).to_numpy(dtype=bool)
        angle = net.res_bus["va_degree"].reindex([row.from_bus for row in rows])
        fed = on & np.isfinite(angle.to_numpy(dtype=float))
        for row, value, counts in zip(rows, 100.0 * largest / rate, fed, strict=True):
            if counts and math.isfinite(value):
                answer[row.key] = float(value)
    return answer


def _generator_values(
    built: BuiltNetwork,
    *,
    dc: bool,
    optimal: bool = False,
    limits: bool = False,
) -> dict[str, tuple[float, float | None]]:
    """Read every generator, sharing each ext_grid residual over its ref keys."""
    net = built.net
    values: dict[str, tuple[float, float | None]] = {}
    ref_buses = {row.bus for row in built.generators if row.is_ref}
    for bus in ref_buses:
        rows = [row for row in built.generators if row.bus == bus]
        ext_rows = [row for row in rows if row.table == "ext_grid"]
        if not ext_rows:
            continue
        ext_p = sum(float(net.res_ext_grid.at[row.index, "p_mw"]) for row in ext_rows)
        ext_q = 0.0 if dc else sum(
            float(net.res_ext_grid.at[row.index, "q_mvar"]) for row in ext_rows
        )
        if optimal:
            for row in rows:
                own_p = 0.0 if row.table == "ext_grid" else float(
                    getattr(net, f"res_{row.table}").at[row.index, "p_mw"]
                )
                own_q = 0.0 if dc or row.table == "ext_grid" else float(
                    getattr(net, f"res_{row.table}").at[row.index, "q_mvar"]
                )
                values[row.key] = (own_p + ext_p / len(rows), None if dc else own_q + ext_q / len(rows))
        else:
            scheduled_p = sum(row.p_mw for row in rows)
            scheduled_q = sum(row.q_mvar for row in rows)
            for row in rows:
                values[row.key] = (
                    row.p_mw + (ext_p - scheduled_p) / len(rows),
                    None if dc else row.q_mvar + (ext_q - scheduled_q) / len(rows),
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
    if not (dc or optimal or limits):
        _share_reactive(built, values, ref_buses)
    return values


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
        bus_voltages[key] = 1.0 if dc else float(net.res_bus.at[number, "vm_pu"])
        bus_angles[key] = math.radians(float(net.res_bus.at[number, "va_degree"]))
    line_flows = {row.key: _branch_flow(net, row, dc=dc) for row in built.branches}
    generator_values = _generator_values(built, dc=dc, limits=limits)
    generator_outputs: dict[str, GeneratorOutput] = {}
    for row in built.generators:
        p_mw, q_mvar = generator_values[row.key]
        generator_outputs[row.key] = GeneratorOutput(
            p=p_mw,
            q=q_mvar,
            v=bus_voltages[f"bus:{row.bus}"],
            bus=row.bus,
            q_min=None,
            q_max=None,
        )
    load_consumption: dict[str, LoadConsumption] = {}
    document_loads = {load.key: load for load in built.document.loads}
    for key, index in built.loads.items():
        load = document_loads[key]
        if load.in_service:
            p_mw = float(net.res_load.at[index, "p_mw"])
            q_mvar = None if dc else float(net.res_load.at[index, "q_mvar"])
        else:
            p_mw, q_mvar = 0.0, None if dc else 0.0
        load_consumption[key] = LoadConsumption(p=p_mw, q=q_mvar, bus=load.bus)

    generation_p = sum(output.p for output in generator_outputs.values())
    generation_q = None if dc else sum(output.q or 0.0 for output in generator_outputs.values())
    load_p = sum(load.p for load in load_consumption.values())
    load_q = None if dc else sum(load.q or 0.0 for load in load_consumption.values())
    # The case's own shunts: a branch's charging is in the losses of the branch.
    shunt_rows = list(built.shunts.values())
    shunt_p = float(net.res_shunt.p_mw.loc[shunt_rows].sum())
    shunt_q = None if dc else float(net.res_shunt.q_mvar.loc[shunt_rows].sum())
    loss_p = sum(flow.loss for flow in line_flows.values())
    loss_q = None if dc else sum(
        (flow.q or 0.0) + (flow.q_to or 0.0) for flow in line_flows.values()
    )
    ref_rows = [row for row in built.generators if row.is_ref and row.in_service]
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
    """The AC or DC OPF answer, including positive marginal prices in $/MWh."""
    net = built.net
    dc = network_model == "dc"
    generator_values = _generator_values(built, dc=dc, optimal=True)
    generators = [
        {"key": row.key, "p_mw": generator_values[row.key][0], "q_mvar": generator_values[row.key][1]}
        for row in built.generators
    ]
    buses = []
    for number in built.buses:
        lam_p = _finite(net.res_bus.at[number, "lam_p"]) if "lam_p" in net.res_bus else None
        buses.append(
            {
                "key": f"bus:{number}",
                "v_pu": 1.0 if dc else _finite(net.res_bus.at[number, "vm_pu"]),
                "angle_rad": math.radians(float(net.res_bus.at[number, "va_degree"])),
                "price_usd_mwh": lam_p,
            }
        )
    branches = []
    for row in built.branches:
        flow = _branch_flow(net, row, dc=dc)
        branches.append({"key": row.key, "p_from_mw": flow.p, "loading_pct": flow.loading_pct})
    converged = bool(net.get("OPF_converged", True))
    return {
        "converged": converged,
        "status": "converged" if converged else "not converged",
        "objective_usd_h": _finite(net.res_cost),
        "network_model": network_model,
        "generators": generators,
        "buses": buses,
        "branches": branches,
    }
