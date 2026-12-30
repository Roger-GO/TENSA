"""Power flow at every step of a load profile, solved by PowerFlows."""

from __future__ import annotations

from typing import Any

from tensa.core.errors import ElementValidationError
from tensa.engines.routines import Answer
from tensa.engines.sienna.edit_log import NeutralOp, make_set_field, ops_to_json


def _number(value: Any) -> float:
    """Read a topology parameter as a float."""
    return float(value)


def _apply(state: Any, edits: list[NeutralOp]) -> None:
    """Apply one step to the temporary System without adding session edits."""
    if not edits:
        return
    answer = state._require_bridge().apply_edits(state._require_session(), ops_to_json(edits))
    refused = answer.get("refused") or []
    if refused:
        reasons = "; ".join(
            f"{row.get('key')}: {row.get('reason')}" for row in refused
        )
        raise ElementValidationError(f"the System refused the profile step: {reasons}")


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Scale every load, optionally scale the non-reference units, and solve each step.

    The steps are solved on a copy of the session's System, so nothing of the scaling
    reaches the session.
    """
    profile = [float(value) for value in options["load_profile"]]
    step_h = float(options["step_min"]) / 60.0
    follows = bool(options["generation_follows"])

    state = state.study_copy()
    topology = state.topology()
    book = state.keys()
    base_mva = float(state.base_mva())
    loads = [entry for entry in topology.loads if entry.key is not None]
    generators = [entry for entry in topology.generators if entry.key is not None]
    bus_keys = [entry.key for entry in topology.buses if entry.key is not None]
    branch_keys = [
        entry.key
        for entry in [*topology.lines, *topology.transformers]
        if entry.key is not None
    ]
    base_load_mw = sum(
        _number(entry.params.get("p0", 0.0)) * base_mva
        for entry in loads
        if _number(entry.params.get("u", 1)) != 0.0
    )

    rows: list[dict[str, Any]] = []
    voltage_lines: dict[str, list[float | None]] = {key: [] for key in bus_keys}
    flow_lines: dict[str, list[float | None]] = {key: [] for key in branch_keys}
    energy_loss_mwh = 0.0
    not_solved = 0
    for index, factor in enumerate(profile):
        edits: list[NeutralOp] = []
        for entry in loads:
            if _number(entry.params.get("u", 1)) == 0.0:
                continue
            assert entry.key is not None
            edits.append(
                make_set_field(
                    book,
                    entry.key,
                    "p_mw",
                    _number(entry.params.get("p0", 0.0)) * base_mva * factor,
                )
            )
            edits.append(
                make_set_field(
                    book,
                    entry.key,
                    "q_mvar",
                    _number(entry.params.get("q0", 0.0)) * base_mva * factor,
                )
            )
        if follows:
            for entry in generators:
                scheduled = _number(entry.params.get("p0", 0.0)) * base_mva
                if (
                    entry.kind == "Slack"
                    or _number(entry.params.get("u", 1)) == 0.0
                    or scheduled <= 0.0
                ):
                    continue
                assert entry.key is not None
                edits.append(make_set_field(book, entry.key, "p_mw", scheduled * factor))
        _apply(state, edits)
        result = state.run_pflow()
        solved = bool(result.converged)
        load_mw = base_load_mw * factor
        if not solved:
            not_solved += 1
            rows.append(
                {
                    "step": index,
                    "solved": False,
                    "load_mw": load_mw,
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
                "load_mw": load_mw,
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
