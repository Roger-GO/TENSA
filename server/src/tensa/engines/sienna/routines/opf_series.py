"""The cheapest dispatch at every step of a load profile, one solve after the other."""

from __future__ import annotations

import math
from typing import Any

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import CaseDocument, LineRecord, TransformerRecord
from tensa.engines.costs import dispatch_cost
from tensa.engines.loading import loading_pct
from tensa.engines.routines import Answer
from tensa.engines.sienna.dispatch import DispatchResult
from tensa.engines.sienna.edit_log import make_set_field, ops_to_json
from tensa.engines.sienna.operations import (
    attempt,
    case_document,
    check_case,
    every_unit,
    named,
    said,
)


def _scale_loads(state: Any, document: CaseDocument, factor: float) -> None:
    edits = [
        make_set_field(state.keys(), load.key, field, (value or 0.0) * factor)
        for load in document.loads
        if load.in_service
        for field, value in (("p_mw", load.p_mw), ("q_mvar", load.q_mvar))
    ]
    if not edits:
        return
    answer = state._require_bridge().apply_edits(state._require_session(), ops_to_json(edits))
    if refused := answer.get("refused"):
        first = refused[0]
        raise ElementValidationError(
            f"the load {first.get('key')} cannot follow the profile: {first.get('reason')}"
        )


def _loadings(document: CaseDocument, result: DispatchResult) -> dict[str, float]:
    """The loading of every rated branch in service, from the flows of the model itself."""
    ends: dict[str, tuple[float, float | None, float, float | None]] = {
        key: (p, None, -p, None) for key, p in result.flows_mw.items()
    }
    for name, flow in result.branches.items():
        ends[result.keys["branch"][name]] = (
            flow.p_from_mw, flow.q_from_mvar, flow.p_to_mw, flow.q_to_mvar,
        )
    branches: list[LineRecord | TransformerRecord] = [*document.lines, *document.transformers]
    found = {
        branch.key: loading_pct(branch.rate_a_mva, *ends[branch.key])
        for branch in branches
        if branch.in_service and branch.key in ends
    }
    return {key: value for key, value in found.items() if value is not None}


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Dispatch the units at every step, on a copy of the session's System."""
    network_model = str(options["network_model"])
    step_h = float(options["step_min"]) / 60.0
    document = case_document(state)
    notes = check_case(document, network_model, commits=False)
    if network_model == "ac":
        # The dispatch reads the limits off the System, which has those of the case.
        free = [bus.key for bus in document.buses if None in (bus.v_min_pu, bus.v_max_pu)]
        if free:
            raise ElementValidationError(
                f"the case gives no voltage limits for {named(free)}, which the AC dispatch needs; "
                "PowerSimulations takes them from the case and not from the request"
            )
    demand = math.fsum(load.p_mw or 0.0 for load in document.loads if load.in_service)
    running = [unit.key for unit in document.generators if unit.in_service]
    buses = [bus.key for bus in document.buses if bus.in_service]
    state = state.study_copy()

    steps: list[dict[str, Any]] = []
    dispatch: dict[str, list[float | None]] = {key: [] for key in running}
    price: dict[str, list[float | None]] = {key: [] for key in buses}
    costs: list[float] = []
    reasons: list[str] = []
    for step, factor in enumerate(options["load_profile"]):
        _scale_loads(state, document, float(factor))
        result, why_not = attempt(lambda: state.run_dispatch(network_model, duals=True))
        row: dict[str, Any] = {
            "step": step,
            "solved": result is not None,
            "load_mw": demand * float(factor),
            "cost_usd_h": None,
            "max_loading_pct": None,
            "max_loading_key": None,
        }
        steps.append(row)
        if result is None:
            reasons.append(why_not)
            for line in (*dispatch.values(), *price.values()):
                line.append(None)
            continue
        outputs = {
            result.keys["generator"][name]: unit.p_mw for name, unit in result.generators.items()
        }
        every_unit(document, outputs)
        row["cost_usd_h"] = dispatch_cost(document, outputs)
        costs.append(row["cost_usd_h"])
        loadings = _loadings(document, result)
        if loadings:
            worst = max(loadings, key=lambda key: loadings[key])
            row["max_loading_pct"], row["max_loading_key"] = loadings[worst], worst
        for key in running:
            dispatch[key].append(outputs[key])
        for key in buses:
            price[key].append(result.prices_usd_mwh.get(key))
        notes += [note for note in said(result.notes) if note not in notes]

    if network_model == "ac" and reasons and any(s.in_service for s in document.shunts):
        notes.append(
            "PowerSimulations' AC model leaves the shunts of the buses out, and a step without a "
            "solution can have one with them."
        )
    if not costs:
        status = f"no step has a solution ({reasons[0]})"
    elif reasons:
        status = f"{len(reasons)} of {len(steps)} steps have no solution"
    else:
        status = "solved"
    return Answer(
        method=(
            "PowerSimulations' economic dispatch at each step, solved by itself, with every unit "
            "running and "
            + (
                "the DC network, solved by HiGHS. A branch has the susceptance x / (r^2 + x^2), "
                "without the ratio of a transformer."
                if network_model == "dc"
                else "the AC power flow equations, solved by Ipopt."
            )
        ),
        converged=bool(costs),
        status=status,
        summary={
            "cost_usd": math.fsum(costs) * step_h if costs else None,
            "not_solved": len(reasons),
        },
        tables={"steps": steps},
        curves={
            name: {"x": [step * step_h for step in range(len(steps))], "lines": lines}
            for name, lines in (("dispatch", dispatch), ("price", price))
        },
        notes=notes,
    )
