"""What an outage leaves without supply: the buses it cuts off from every reference, and their load.

An outage study counts a part that is cut off as solved, because nothing is left there to go
past a limit. The table would then say of a line that feeds a whole town that its loss does no
harm. How much goes dark is a fact of the case and not of an engine's solution, so it is worked
out once here, for every engine.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from tensa.engines.case_doc import CaseDocument, LineRecord, TransformerRecord
from tensa.engines.language.running import as_it_runs

#: The place that stands for every reference at once.
_ROOT = 0


def _walk(
    places: int, ends: list[tuple[int, int]]
) -> tuple[list[int], dict[int, tuple[int, int]]]:
    """The places in the order a walk from the root reaches them, and for each branch that alone
    joins a part to the root the stretch of that order the part is."""
    beside: list[list[tuple[int, int]]] = [[] for _ in range(places)]
    for branch, (one, other) in enumerate(ends):
        beside[one].append((other, branch))
        beside[other].append((one, branch))
    order = [_ROOT]
    reached, lowest = [-1] * places, [0] * places
    reached[_ROOT] = 0
    alone: dict[int, tuple[int, int]] = {}
    path: list[tuple[int, int, Iterator[tuple[int, int]]]] = [(_ROOT, -1, iter(beside[_ROOT]))]
    while path:
        place, came_by, others = path[-1]
        for other, branch in others:
            if branch == came_by:
                continue
            if reached[other] >= 0:
                lowest[place] = min(lowest[place], reached[other])
                continue
            reached[other] = lowest[other] = len(order)
            order.append(other)
            path.append((other, branch, iter(beside[other])))
            break
        else:
            path.pop()
            if path:
                before = path[-1][0]
                lowest[before] = min(lowest[before], lowest[place])
                if lowest[place] == reached[place]:
                    alone[came_by] = (reached[place], len(order))
    return order, alone


class Supply:
    """What each outage of a case leaves without supply."""

    def __init__(self, document: CaseDocument) -> None:
        document = as_it_runs(document)
        buses = [bus for bus in document.buses if bus.in_service]
        place = {bus.number: i for i, bus in enumerate(buses, start=1)}
        both: list[LineRecord | TransformerRecord] = [*document.lines, *document.transformers]
        branches = [branch for branch in both if branch.in_service]
        ends = [(place[branch.from_bus], place[branch.to_bus]) for branch in branches]
        references = [bus.number for bus in buses if bus.type == "ref"]
        order, alone = _walk(
            len(buses) + 1, [*ends, *((_ROOT, place[number]) for number in references)]
        )
        load = [0.0] * (len(buses) + 1)
        for one in document.loads:
            if one.in_service:
                load[place[one.bus]] += one.p_mw or 0.0
        so_far = [0.0]
        for at in order:
            so_far.append(so_far[-1] + load[at])
        self._parts = {
            branches[at].key: (last - first, so_far[last] - so_far[first])
            for at, (first, last) in alone.items()
            if at < len(branches)
        }
        units = [unit for unit in document.generators if unit.in_service]
        self._balance = {
            unit.key
            for unit in units
            if unit.bus in references and sum(other.bus == unit.bus for other in units) == 1
        }

    def without(self, key: str) -> tuple[int | None, float | None]:
        """How many buses go dark with this branch or unit out, and their load in MW. None for
        the one unit of a reference bus: each engine lets another take over in its own way."""
        if key in self._balance:
            return None, None
        return self._parts.get(key, (0, 0.0))


def with_supply(document: CaseDocument, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The rows of an outage table with what each outage leaves without supply."""
    supply = Supply(document)
    told = []
    for row in rows:
        dark, load = supply.without(row["key"])
        told.append({**row, "buses_without_supply": dark, "load_lost_mw": load})
    return told


def leave_load_dark(rows: list[dict[str, Any]]) -> int:
    """How many of the outages leave load without supply."""
    return sum(bool(row["load_lost_mw"]) for row in rows)


__all__ = ["Supply", "leave_load_dark", "with_supply"]
