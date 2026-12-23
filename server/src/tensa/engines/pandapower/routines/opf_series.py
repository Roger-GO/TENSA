"""The cheapest dispatch at every step of a load profile, one solve after the other."""

from __future__ import annotations

import math
from typing import Any

from tensa.engines.pandapower.convert import branch_loadings
from tensa.engines.pandapower.opf import OptimalPowerFlow
from tensa.engines.pandapower.state import PandapowerState
from tensa.engines.routines import Answer


def run(state: PandapowerState, options: dict[str, Any]) -> Answer:
    """Dispatch the units at every step. Nothing ties a step to the one before."""
    problem = OptimalPowerFlow(
        state.require_built(),
        str(options["network_model"]),
        v_min_pu=options.get("v_min_pu"),
        v_max_pu=options.get("v_max_pu"),
    )
    built, dc = problem.built, problem.dc
    step_h = float(options["step_min"]) / 60.0
    demand = math.fsum(load.p_mw or 0.0 for load in built.document.loads if load.in_service)
    running = [row.key for row in built.generators if row.in_service]
    buses = {
        number: bus.key
        for number, bus in built.buses.items()
        if bus.in_service and bus.type != "isolated"
    }
    steps: list[dict[str, Any]] = []
    dispatch: dict[str, list[float | None]] = {key: [] for key in running}
    price: dict[str, list[float | None]] = {key: [] for key in buses.values()}
    costs: list[float] = []
    dead: list[str] = []
    reasons: list[str] = []
    for step, factor in enumerate(options["load_profile"]):
        why_not = problem.solve(float(factor))
        row: dict[str, Any] = {
            "step": step,
            "solved": why_not is None,
            "load_mw": demand * float(factor),
            "cost_usd_h": None,
            "max_loading_pct": None,
            "max_loading_key": None,
        }
        steps.append(row)
        if why_not is not None:
            reasons.append(why_not)
            for line in (*dispatch.values(), *price.values()):
                line.append(None)
            continue
        outputs = problem.outputs()
        row["cost_usd_h"] = problem.cost(outputs)
        costs.append(row["cost_usd_h"])
        loadings = branch_loadings(built.net, built, dc=dc)
        if loadings:
            worst = max(loadings, key=lambda key: loadings[key])
            row["max_loading_pct"], row["max_loading_key"] = loadings[worst], worst
        for key in running:
            dispatch[key].append(outputs.get(key, 0.0))
        dead = problem.unsupplied()
        marginal = built.net.res_bus["lam_p"].to_dict()
        for number, key in buses.items():
            price[key].append(None if key in dead else float(marginal[number]))

    not_solved = len(reasons)
    notes = [*built.notes, *problem.notes]
    if dead:
        more = f" and {len(dead) - 5} more" if len(dead) > 5 else ""
        notes.append(
            f"No branch in service joins {', '.join(dead[:5])}{more} to a reference bus, so "
            "their loads are not served and their units give nothing."
        )
    if not costs:
        status = f"no step has a solution: {reasons[0]}"
    elif not_solved:
        status = f"{not_solved} of {len(steps)} steps have no solution"
    else:
        status = "solved"
    return Answer(
        method=(
            "pandapower's DC optimal power flow at each step; each step is solved by itself."
            if dc
            else "pandapower's AC optimal power flow at each step, an interior point method; "
            "each step is solved by itself."
        ),
        converged=bool(costs),
        status=status,
        summary={
            "cost_usd": math.fsum(costs) * step_h if costs else None,
            "not_solved": not_solved,
        },
        tables={"steps": steps},
        curves={
            name: {"x": [step * step_h for step in range(len(steps))], "lines": lines}
            for name, lines in (("dispatch", dispatch), ("price", price))
        },
        notes=notes,
    )
