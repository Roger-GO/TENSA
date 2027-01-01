"""The islands of a case, how far each bus is from a reference, and what holds it together."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from typing import Any

import numpy as np

from tensa.engines.routines import Answer
from tensa.engines.veragrid.grid import splitting_branches
from tensa.engines.veragrid.static import _number, _positions


def _order(grid: Any, index: int) -> int:
    return _number(grid.buses[index])


def _islands(grid: Any) -> list[list[int]]:
    """VeraGrid's islands by the positions of their buses, the one of the lowest number first.

    A bus VeraGrid leaves out, because it is out of service, is an island by itself.
    """
    from VeraGridEngine.Compilers.circuit_to_data import compile_numerical_circuit_at

    circuit = compile_numerical_circuit_at(circuit=grid, scn_idx=0, t_idx=None)
    parts = [
        [int(i) for i in np.atleast_1d(island.bus_data.original_idx)]
        for island in circuit.split_into_islands()
    ]
    found = {i for part in parts for i in part}
    parts += [[i] for i in range(len(grid.buses)) if i not in found]
    return sorted((part for part in parts if part), key=lambda p: min(_order(grid, i) for i in p))


class _Walk:
    """The buses reached from some of them, nearest first."""

    def __init__(self, neighbours: list[list[int]], roots: Iterable[int]) -> None:
        self.distance = dict.fromkeys(roots, 0)
        self.parent: dict[int, int] = {}
        self.order = list(self.distance)
        for bus in self.order:
            for other in neighbours[bus]:
                if other not in self.distance:
                    self.distance[other] = self.distance[bus] + 1
                    self.parent[other] = bus
                    self.order.append(other)

    def sizes(self, buses: list[int]) -> dict[int, int]:
        """How many buses of the case hang on each one, itself included. ``buses`` is how many
        of them each one is: several where closed jumpers join them."""
        size = {bus: buses[bus] for bus in self.order}
        for bus in reversed(self.order):
            if bus in self.parent:
                size[self.parent[bus]] += size[bus]
        return size


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Read the structure off the elements in service, without a power flow."""
    del options
    _exchange, _document, grid, keys = state.require()
    place = {id(bus): i for i, bus in enumerate(grid.buses)}
    joined = [
        (key, id(branch), place[id(branch.bus_from)], place[id(branch.bus_to)])
        for key, branch in keys.branches.items()
        if branch.active
        and branch.bus_from.active
        and branch.bus_to.active
        and branch.bus_from is not branch.bus_to
    ]
    neighbours: list[list[int]] = [[] for _ in grid.buses]
    for _key, _branch, first, second in joined:
        neighbours[first].append(second)
        neighbours[second].append(first)

    # The buses of the case at each bus of the grid, and the branches at each of those.
    at = [state.members(key) for key in _positions(grid.buses, keys.buses)]
    buses = [len(members) for members in at]
    branches: Counter[str] = Counter()
    on = {key for key, branch in keys.branches.items() if branch.active}
    records = {bus.number: bus for bus in state.given.buses}
    for record in (*state.given.lines, *state.given.transformers):
        ends = (records[record.from_bus], records[record.to_bus])
        if record.key in on and ends[0] is not ends[1] and all(end.in_service and end.type != "isolated" for end in ends):
            branches.update(end.key for end in ends)

    fed = {id(unit.bus) for unit in keys.generators.values() if unit.active}
    references = [
        i for i, bus in enumerate(grid.buses) if bus.active and bus.is_slack and id(bus) in fed
    ]
    distance = _Walk(neighbours, references).distance

    islands = _islands(grid)
    split = splitting_branches(grid)
    bridges = {
        frozenset((first, second)): key for key, branch, first, second in joined if branch in split
    }
    island_of: dict[int, int] = {}
    cut_off: dict[str, int] = {}
    for number, part in enumerate(islands, start=1):
        island_of.update(dict.fromkeys(part, number))
        own = set(part).intersection(references)
        # With one reference what is cut off is the side without it, else the smaller one.
        walk = _Walk(neighbours, [min(own or part, key=lambda i: _order(grid, i))])
        for bus, size in walk.sizes(buses).items():
            key = bridges.get(frozenset((bus, walk.parent.get(bus, bus))))
            if key is not None:
                cut_off[key] = size if len(own) == 1 else min(size, sum(buses[i] for i in part) - size)
    return Answer(
        method=(
            "VeraGrid splits the case into its islands. The distances count branches in "
            "service, and a branch that splits the network cuts off the side without the "
            "reference, or the smaller side where an island has none or several."
        ),
        summary={"islands": len(islands), "bridges": len(cut_off)},
        tables={
            "buses": [
                {
                    "key": key,
                    "island": island_of[i],
                    "supplied": i in distance,
                    "branches": branches[key],
                    "distance": distance.get(i),
                }
                for i, members in enumerate(at)
                for key in members
            ],
            "bridges": [
                {"key": key, "buses_cut_off": size} for key, size in sorted(cut_off.items())
            ],
        },
        notes=list(state.notes),
    )


__all__ = ["run"]
