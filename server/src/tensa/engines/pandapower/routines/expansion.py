"""Transmission expansion: the cheapest candidate lines that serve the load, by PowerModels."""

from __future__ import annotations

import math
from typing import Any

from tensa.core.errors import ElementValidationError
from tensa.engines.pandapower import powermodels
from tensa.engines.pandapower.network import BuiltNetwork
from tensa.engines.routines import Answer

_METHOD = (
    "PowerModels chooses the candidates to build together with the dispatch, with the lossless DC "
    "equations (taps and phase shifts included), as a mixed-integer program HiGHS solves."
)


def _candidates(built: BuiltNetwork, rows: list[dict[str, Any]]) -> dict[str, powermodels.CandidateLink]:
    """The candidate rows checked, by name."""
    numbers = {bus.key: bus.number for bus in built.document.buses}
    found: dict[str, powermodels.CandidateLink] = {}
    for place, row in enumerate(rows, start=1):
        name = row.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ElementValidationError(f"candidate {place} has no name")
        if name in found:
            raise ElementValidationError(f"two candidates are named {name!r}")
        ends = []
        for column in ("from_key", "to_key"):
            key = row.get(column)
            if key not in numbers:
                raise ElementValidationError(f"candidate {name!r} has {column} {key!r}, which is no bus of the case")
            bus = built.buses[numbers[key]]
            if not bus.in_service or bus.type == "isolated":
                raise ElementValidationError(f"candidate {name!r} ends at {key}, which is out of service")
            ends.append(numbers[key])
        if ends[0] == ends[1]:
            raise ElementValidationError(f"candidate {name!r} has the same bus at both ends")
        x, rating, cost = row.get("x_pu"), row.get("rate_mva"), row.get("capex")
        if x is None or x <= 0.0:
            raise ElementValidationError(f"candidate {name!r} needs a reactance above 0 (x_pu)")
        if rating is None or rating <= 0.0:
            raise ElementValidationError(f"candidate {name!r} needs a rating above 0 (rate_mva)")
        if cost is None or cost < 0.0:
            raise ElementValidationError(f"candidate {name!r} needs a cost of 0 or more (capex)")
        found[name] = powermodels.CandidateLink(
            from_bus=ends[0],
            to_bus=ends[1],
            x_pu=float(x),
            r_pu=float(row.get("r_pu") or 0.0),
            b_pu=float(row.get("b_pu") or 0.0),
            rate_mva=float(rating),
            cost=float(cost),
        )
    return found


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Choose the candidates that let the network serve its load at the least cost."""
    built = state.require_built()
    candidates = _candidates(built, options["candidates"])
    problem = powermodels.build_problem(
        built, dc=True, costs=False, candidates=list(candidates.values()),
        assumed_deg=options["max_angle_deg"],
    )
    problem.notes.append(
        "The DC equations take the reactance and the rating of a candidate; its resistance and "
        "charging do not change the choice."
    )
    problem.notes.append(
        f"The angle across a candidate, and across a branch the case has no such limit for, is at "
        f"most {options['max_angle_deg']:g} degrees."
    )
    found = powermodels.solve(
        {"study": "expansion", "data": problem.data, "time_limit_s": options["time_limit_s"]}
    )
    solution, notes = found["solution"], problem.notes
    if solution is None:
        status = powermodels.failure(found["ending"], "plan")
        if found["ending"] == "infeasible":
            status = (
                "the load cannot be served within the ratings and the generators' limits, "
                "whichever of the candidates are built"
            )
        return Answer(method=_METHOD, converged=False, status=status, notes=notes)

    rows = []
    for at, (name, link) in enumerate(candidates.items(), start=1):
        branch = solution["ne_branch"][str(at)]
        built_it = branch["built"] > 0.5
        flow = problem.flow(branch, link.rate_mva)
        rows.append(
            {
                "name": name,
                "built": built_it,
                "p_mw": flow["p_mw"] if built_it else 0.0,
                "loading_pct": flow["loading_pct"] if built_it else None,
            }
        )
    powermodels.note_angles(problem, solution)
    proven = bool(found["proven"])
    if not proven:
        notes.append("The time ran out before this was proven to be the best; a longer search may find better.")
    return Answer(
        method=_METHOD,
        status="solved" if proven else "stopped at the time limit",
        summary={
            "capex": math.fsum(candidates[row["name"]].cost for row in rows if row["built"]),
            "built": math.fsum(1 for row in rows if row["built"]),
            "proven": proven,
        },
        tables={
            "candidates": rows,
            "branches": [
                {name: row[name] for name in ("key", "p_mw", "loading_pct")}
                for row in problem.branch_rows(solution)
            ],
        },
        notes=notes,
    )
