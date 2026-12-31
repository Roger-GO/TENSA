"""One power balance shared by many units, by one rule for every engine.

A power flow leaves what the schedule does not cover, the losses above all, to the
reference unit. With a distributed slack every unit in service takes a share. The
engines share it by rules of their own, one of them on the reference unit's whole
output, so the share is worked out here: the power flow is solved, what the reference
units give beyond their schedule goes to every unit of the island by weight, and that is
repeated until nothing is left. It holds for every solution method of an engine.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from tensa.engines.case_doc import CaseDocument, LineRecord, TransformerRecord, system_base

#: Below this part of the system base the reference units are on their schedule.
_SETTLED_PU = 1e-9
_MOST_ROUNDS = 50


def slack_weights(document: CaseDocument) -> tuple[dict[str, float], str]:
    """Each unit's weight, and what it is: its power limit where every unit has one, its
    rating where they all have that, and 1 where neither is given."""
    units = [unit for unit in document.generators if unit.in_service]
    limits = {
        unit.key: unit.op.p_max_mw if unit.op is not None else None for unit in units
    }
    ratings = {unit.key: unit.mbase_mva for unit in units}
    for values, name in ((limits, "their largest active power"), (ratings, "their rating")):
        if values and all(value is not None and value > 0.0 for value in values.values()):
            return {key: float(value or 0.0) for key, value in values.items()}, name
    return {unit.key: 1.0 for unit in units}, "equal parts, since not all have a limit or a rating"


def islands(document: CaseDocument) -> dict[int, int]:
    """The island of every bus, named by one of its buses, over the branches in service.

    A bus that is off joins nothing: it is an island of its own, whatever its branches say.
    """
    off = {bus.number for bus in document.buses if not bus.in_service or bus.type == "isolated"}
    parent = {bus.number: bus.number for bus in document.buses}

    def root(bus: int) -> int:
        while parent[bus] != bus:
            parent[bus] = parent[parent[bus]]
            bus = parent[bus]
        return bus

    branches: list[LineRecord | TransformerRecord] = [*document.lines, *document.transformers]
    for branch in branches:
        if branch.in_service and branch.from_bus not in off and branch.to_bus not in off:
            parent[root(branch.from_bus)] = root(branch.to_bus)
    return {bus: root(bus) for bus in parent}


def island_of_each(document: CaseDocument) -> dict[str, int]:
    """The island of every bus and every unit, by its key."""
    island = islands(document)
    return {
        **{bus.key: island[bus.number] for bus in document.buses},
        **{unit.key: island[unit.bus] for unit in document.generators if unit.bus in island},
    }


def share_the_slack(
    document: CaseDocument,
    solve: Callable[[Mapping[str, float]], dict[str, Any]],
) -> dict[str, Any]:
    """The power flow in which every unit gives its schedule and its share of the rest.

    ``solve`` takes the units' active powers in MW by key and answers the wire shape of a
    power flow. Units at a reference bus give what the solution needs of them, whatever
    they are told. The answer's units are at the powers the shares gave them.
    """
    weights, what = slack_weights(document)
    schedule = {unit.key: float(unit.p_mw or 0.0) for unit in document.generators if unit.in_service}
    reference = {bus.number for bus in document.buses if bus.type == "ref"}
    island = islands(document)
    members: dict[int, list[str]] = {}
    references: dict[int, list[str]] = {}
    for unit in document.generators:
        if unit.in_service:
            members.setdefault(island[unit.bus], []).append(unit.key)
            if unit.bus in reference:
                references.setdefault(island[unit.bus], []).append(unit.key)
    settled = _SETTLED_PU * system_base(document)
    for _round in range(_MOST_ROUNDS):
        answer = solve(schedule)
        if not answer["converged"]:
            return answer
        given = answer["generator_outputs"]
        left = {
            place: sum(given[key]["p"] - schedule[key] for key in keys)
            for place, keys in references.items()
        }
        if all(abs(power) <= settled for power in left.values()):
            break
        for place, power in left.items():
            total = sum(weights[key] for key in members[place])
            for key in members[place]:
                schedule[key] += power * weights[key] / total
    else:
        answer["converged"] = False
        answer["message"] = (
            f"the shares of the slack did not settle in {_MOST_ROUNDS} power flows"
        )
        return answer
    for key, power in schedule.items():
        given[key]["p"] = power
    answer["notes"] = [
        *(answer.get("notes") or []),
        f"What the schedule does not cover is shared by the units in service by {what}.",
    ]
    return answer


__all__ = ["islands", "share_the_slack", "slack_weights"]
