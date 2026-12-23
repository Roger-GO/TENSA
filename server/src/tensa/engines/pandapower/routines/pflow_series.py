"""Power flow at every step of a load profile, using pandapower's time-series driver."""

from __future__ import annotations

import copy
import math
from typing import Any

from tensa.core.errors import ElementValidationError
from tensa.engines.pandapower.convert import _branch_flow, _finite
from tensa.engines.pandapower.network import BuiltNetwork
from tensa.engines.routines import Answer


def _capture(net: Any, built: BuiltNetwork, solved: bool) -> dict[str, Any]:
    """Copy one step's results out of the net before the next solve overwrites them."""
    if not solved:
        # The load the step asked for, so that a reader sees where the solution was lost.
        asked = float(net.load.p_mw[net.load.in_service.astype(bool)].sum())
        return {"solved": False, "load_mw": asked, "voltages": {}, "flows": {}}
    voltages = {
        number: value
        for number in built.buses
        if (value := _finite(net.res_bus.at[number, "vm_pu"])) is not None
    }
    flows: dict[str, float] = {}
    losses: list[float] = []
    loadings: list[tuple[float, str]] = []
    for row in built.branches:
        flow = _branch_flow(net, row, dc=False)
        flows[row.key] = flow.p
        losses.append(flow.loss)
        if flow.loading_pct is not None:
            loadings.append((flow.loading_pct, row.key))
    load_mw = math.fsum(
        value
        for index in net.res_load.index
        if (value := _finite(net.res_load.at[index, "p_mw"])) is not None
    )
    v_min_key = min(voltages, key=voltages.__getitem__) if voltages else None
    highest = max(loadings, default=None)
    return {
        "solved": True,
        "load_mw": load_mw,
        "loss_mw": math.fsum(losses),
        "v_min_pu": voltages[v_min_key] if v_min_key is not None else None,
        "v_min_key": f"bus:{v_min_key}" if v_min_key is not None else None,
        "max_loading_pct": highest[0] if highest is not None else None,
        "max_loading_key": highest[1] if highest is not None else None,
        "voltages": voltages,
        "flows": flows,
    }


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Scale every load, and optionally the non-reference generation, at each step."""
    import pandapower as pp
    from pandapower.timeseries.run_time_series import run_timeseries

    built = state.require_built()
    if not any(row.table == "ext_grid" and row.in_service for row in built.generators):
        raise ElementValidationError(
            "Power flow over time needs a reference generator in service; "
            "pandapower cannot solve a network without one."
        )
    net = copy.deepcopy(built.net)
    profile = [float(value) for value in options["load_profile"]]
    step_h = float(options["step_min"]) / 60.0
    follows = bool(options["generation_follows"])
    base_loads = {
        int(index): (float(net.load.at[index, "p_mw"]), float(net.load.at[index, "q_mvar"]))
        for index in net.load.index
    }
    following = [
        (row, row.p_mw)
        for row in built.generators
        if follows
        and not row.is_ref
        and row.in_service
        and row.p_mw > 0.0
        and row.table in ("gen", "sgen")
    ]
    steps: list[dict[str, Any]] = []

    def solve_step(net: Any, ctrl_variables: dict[str, Any], **kwargs: Any) -> None:
        """Apply one profile point, then let the time-series driver handle failure."""
        del ctrl_variables
        factor = profile[len(steps)]
        for index, (p_mw, q_mvar) in base_loads.items():
            net.load.at[index, "p_mw"] = p_mw * factor
            net.load.at[index, "q_mvar"] = q_mvar * factor
        for row, p_mw in following:
            getattr(net, row.table).at[row.index, "p_mw"] = p_mw * factor
        pp.runpp(
            net,
            algorithm="nr",
            # A flat start also solves branches with zero reactance, whose DC
            # initialization would divide by zero.
            init="flat",
            calculate_voltage_angles=True,
            trafo_model="pi",
            numba=False,
            **kwargs,
        )

    def capture_step(
        net: Any,
        time_step: int,
        pf_converged: bool,
        ctrl_converged: bool,
        recycle_options: Any,
    ) -> None:
        """The driver's output callback, keeping results in memory rather than files."""
        del time_step, ctrl_converged, recycle_options
        steps.append(_capture(net, built, pf_converged))

    run_timeseries(
        net,
        time_steps=list(range(len(profile))),
        continue_on_divergence=True,
        verbose=False,
        check_controllers=False,
        run_control_fct=solve_step,
        output_writer_fct=capture_step,
        recycle=False,
    )

    not_solved = sum(not step["solved"] for step in steps)
    energy_loss = math.fsum(step["loss_mw"] * step_h for step in steps if step["solved"])
    summary = {
        "steps": len(profile),
        "not_solved": not_solved,
        "energy_loss_mwh": energy_loss,
    }
    notes = list(built.notes)
    method = (
        "pandapower's time-series driver runs a Newton power flow at each profile step, "
        "with pi transformer models and the reference bus supplying the residual."
    )
    if not_solved == len(profile):
        return Answer(
            method=method,
            converged=False,
            status="no power flow in the series converged",
            summary={**summary, "energy_loss_mwh": None},
            notes=notes,
        )
    if not_solved:
        notes.append("A step whose power flow did not converge has its load and no results.")
    rows = [
        {
            "step": index,
            "solved": step["solved"],
            "load_mw": step.get("load_mw"),
            "loss_mw": step.get("loss_mw"),
            "v_min_pu": step.get("v_min_pu"),
            "v_min_key": step.get("v_min_key"),
            "max_loading_pct": step.get("max_loading_pct"),
            "max_loading_key": step.get("max_loading_key"),
        }
        for index, step in enumerate(steps)
    ]
    voltage_lines = {
        f"bus:{number}": [step["voltages"].get(number) for step in steps]
        for number in built.buses
    }
    flow_lines = {
        row.key: [step["flows"].get(row.key) for step in steps] for row in built.branches
    }
    return Answer(
        method=method,
        status="solved" if not not_solved else f"{not_solved} steps did not converge",
        summary=summary,
        tables={"steps": rows},
        curves={
            "voltage": {"x": [index * step_h for index in range(len(profile))],
                        "lines": voltage_lines},
            "flow": {"x": [index * step_h for index in range(len(profile))], "lines": flow_lines},
        },
        notes=notes,
    )
