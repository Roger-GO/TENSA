"""Optimal transmission switching, solved by PowerModels."""

from __future__ import annotations

import math
from typing import Any

from tensa.core.errors import ElementValidationError
from tensa.engines.loading import loading_pct
from tensa.engines.pandapower import powermodels
from tensa.engines.routines import Answer

_METHOD = (
    "PowerModels chooses which branches are closed together with the dispatch, with the lossless "
    "DC equations (taps and phase shifts included), as a mixed-integer program HiGHS solves."
)


def _switchable(problem: powermodels.Problem, asked: list[str] | None) -> dict[str, int]:
    """The branches that may open, by key."""
    if asked is None:
        return dict(problem.branches)
    known = {row.key: row for row in problem.built.branches}
    for key in asked:
        if key not in known:
            raise ElementValidationError(f"the case has no branch {key!r}")
        if not known[key].in_service:
            raise ElementValidationError(f"{key} is out of service already, so it cannot open")
    return {key: problem.branches[key] for key in asked if key in problem.branches}


def _bound_flows(problem: powermodels.Problem) -> None:
    """Give every branch the tightest limit of its flow and its angle that says nothing new.

    A branch that can open is tied to its angles by a term as large as they can get, so
    the smaller that is the faster the search. A flow within the rating keeps the angle
    within ``rating x tap`` of the shift, and an angle within its limit bounds the flow of a
    branch without a rating.
    """
    for branch in problem.data["branch"].values():
        shift, per_angle = branch["shift"], abs(branch["br_x"]) * branch["tap"]
        if "rate_a" in branch:
            window = branch["rate_a"] * per_angle
            low, high = max(branch["angmin"], shift - window), min(branch["angmax"], shift + window)
            # Where the two leave no angle at all, the solver is the one to say so.
            if low <= high:
                branch["angmin"], branch["angmax"] = low, high
        else:
            reach = max(abs(branch["angmin"] - shift), abs(branch["angmax"] - shift))
            branch["rate_a"] = reach / per_angle


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Find which branches to open so that serving the load costs least."""
    problem = powermodels.build_problem(state.require_built(), dc=True, costs=True)
    switchable = _switchable(problem, options["switchable"])
    _bound_flows(problem)
    found = powermodels.solve(
        {
            "study": "switching",
            "data": problem.data,
            "switchable": sorted(switchable.values()),
            "time_limit_s": options["time_limit_s"],
        }
    )
    solution, notes = found["solution"], problem.notes
    if solution is None:
        return Answer(
            method=_METHOD,
            converged=False,
            status=powermodels.failure(found["ending"], "dispatch"),
            notes=notes,
        )

    def cost(of: dict[str, Any]) -> float:
        return problem.cost_per_hour(
            {row["key"]: row["p_mw"] for row in problem.generator_rows(of)}
        )

    powermodels.note_angles(problem, solution)
    opened = {
        key
        for key, index in switchable.items()
        if solution["branch"][str(index)]["br_status"] < 0.5
    }
    # The dispatch with every branch closed is reported only where it is the best one.
    closed = found["closed"] if found["ending_closed"] == "solved" else None
    if closed is None:
        notes.append(
            "There is no cost with every branch closed: "
            + powermodels.failure(found["ending_closed"], "dispatch")
            + "."
        )
    proven = bool(found["proven"])
    if not proven:
        notes.append("The time ran out before this was proven to be the best; a longer search may find better.")
    before = powermodels.island_count(problem, set())
    after = powermodels.island_count(problem, {switchable[key] for key in opened})
    if after > before:
        notes.append(
            f"The branches opened split the network into {after} islands, where it had {before}."
        )
    flows = {row["key"]: row["p_mw"] for row in problem.branch_rows(solution)}
    rows = []
    for row in problem.built.branches:
        is_closed = row.in_service and row.key not in opened
        p = flows[row.key] if is_closed else 0.0
        in_model = is_closed and row.key in problem.branches
        rows.append(
            {
                "key": row.key,
                "closed": is_closed,
                "p_mw": p,
                "loading_pct": loading_pct(row.rate_a_mva, p, None, -p, None) if in_model else None,
            }
        )
    return Answer(
        method=_METHOD,
        status="solved" if proven else "stopped at the time limit",
        summary={
            "cost_usd_h": cost(solution),
            "cost_all_closed_usd_h": None if closed is None else cost(closed),
            "opened": math.fsum(1 for _ in opened),
            "proven": proven,
        },
        tables={
            "branches": rows,
            "generators": [
                {"key": row["key"], "p_mw": row["p_mw"]} for row in problem.generator_rows(solution)
            ],
        },
        notes=notes,
    )
