"""Power flow at every step of a load profile, solved by PowerFlows."""

from __future__ import annotations

from typing import Any

from tensa.engines.language.holding import holding
from tensa.engines.routines import Answer
from tensa.engines.sienna.operations import running_case


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Scale every load, optionally scale the non-reference units, and solve each step.

    The steps are solved on a copy of the session's System, so nothing of the scaling
    reaches the session.
    """
    profile = [float(value) for value in options["load_profile"]]
    step_h = float(options["step_min"]) / 60.0
    follows = bool(options["generation_follows"])

    document = running_case(state)
    state = state.study_copy()
    loads = [load for load in document.loads if load.in_service]
    balance = holding(document).balance
    followers = [
        unit
        for unit in document.generators
        if unit.in_service and unit.key not in balance and (unit.p_mw or 0.0) > 0.0
    ]
    bus_keys = [bus.key for bus in document.buses]
    branch_keys = [line.key for line in document.lines]
    branch_keys += [transformer.key for transformer in document.transformers]
    nominal_mw = sum(load.p_mw or 0.0 for load in loads)

    rows: list[dict[str, Any]] = []
    voltage_lines: dict[str, list[float | None]] = {key: [] for key in bus_keys}
    flow_lines: dict[str, list[float | None]] = {key: [] for key in branch_keys}
    energy_loss_mwh = 0.0
    not_solved = 0
    for index, factor in enumerate(profile):
        powers = [
            (load.key, field, (value or 0.0) * factor)
            for load in loads
            for field, value in (("p_mw", load.p_mw), ("q_mvar", load.q_mvar))
        ]
        if follows:
            powers += [(unit.key, "p_mw", (unit.p_mw or 0.0) * factor) for unit in followers]
        state.set_in_system(powers)
        result = state.run_pflow()
        solved = bool(result.converged)
        if not solved:
            not_solved += 1
            rows.append(
                {
                    "step": index,
                    "solved": False,
                    "load_mw": nominal_mw * factor,
                    "loss_mw": None,
                    "v_min_pu": None,
                    "v_min_key": None,
                    "max_loading_pct": None,
                    "max_loading_key": None,
                }
            )
            for line in [*voltage_lines.values(), *flow_lines.values()]:
                line.append(None)
            continue

        voltages = {
            str(result.keys.get("bus", {}).get(str(idx))): float(value)
            for idx, value in result.bus_voltages.items()
            if result.keys.get("bus", {}).get(str(idx)) is not None
        }
        v_min_key = min(voltages, key=lambda key: voltages[key]) if voltages else None
        flows = result.line_flows
        loss_mw = sum(float(flow.loss) for flow in flows.values())
        energy_loss_mwh += loss_mw * step_h
        rated = [
            (float(flow.loading_pct), result.keys.get("line", {}).get(str(idx)))
            for idx, flow in flows.items()
            if flow.loading_pct is not None
        ]
        max_loading, max_loading_key = max(rated, default=(None, None), key=lambda x: x[0])
        rows.append(
            {
                "step": index,
                "solved": True,
                "load_mw": sum(float(load.p) for load in result.load_consumption.values()),
                "loss_mw": loss_mw,
                "v_min_pu": voltages[v_min_key] if v_min_key is not None else None,
                "v_min_key": v_min_key,
                "max_loading_pct": max_loading,
                "max_loading_key": max_loading_key,
            }
        )
        for key in voltage_lines:
            voltage_lines[key].append(voltages.get(key))
        branch_values = {
            result.keys.get("line", {}).get(str(idx)): float(flow.p)
            for idx, flow in flows.items()
        }
        for key in flow_lines:
            flow_lines[key].append(branch_values.get(key))

    solved_steps = len(profile) - not_solved
    answer = Answer(
        method=(
            "PowerFlows solves an AC Newton power flow at each profile step, with loads "
            "scaled in P and Q and positive non-reference generation scaled when requested."
        ),
        converged=solved_steps > 0,
        status="solved" if not_solved == 0 else f"{solved_steps} of {len(profile)} steps solved",
        summary={
            "steps": len(profile),
            "not_solved": not_solved,
            "energy_loss_mwh": energy_loss_mwh if solved_steps else None,
        },
    )
    if solved_steps:
        answer.tables = {"steps": rows}
        answer.curves = {
            "voltage": {"x": [index * step_h for index in range(len(profile))], "lines": voltage_lines},
            "flow": {"x": [index * step_h for index in range(len(profile))], "lines": flow_lines},
        }
    return answer
