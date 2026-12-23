"""How often and how long load is not served, from outages that VeraGrid draws at random.

VeraGrid 7.0.4 draws the hours in which each element works, and its rules say when load is not
served. Its own driver is not used. It cuts the last failure of a year off when that lasts to
the end of the year, which in a large case is all of them, takes a year without a failure to
serve all load whatever the units can give, starts every year with all elements working, and
does not follow the seed.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.routines import Answer

_HOURS = 8760
# How many times the network's time to settle a year is started ahead of its first hour, and
# the most hours that may take.
_SETTLE, _MOST_AHEAD = 5.0, 10 * _HOURS
_METHODS = {
    "generation_adequacy": (
        "VeraGrid draws the hours in which each unit works, year by year. The load of an hour "
        "is served as far as the units that work can give it, wherever they are."
    ),
    "grid": (
        "VeraGrid draws the hours in which each unit and branch works, year by year. By its "
        "rule, the load of an island is served in full while any unit works there and not at "
        "all otherwise."
    ),
}


def _drawn_means(mttf: float, mttr: float, what: str) -> tuple[float, float]:
    """The means to draw with, for times that have the given means in whole hours.

    VeraGrid rounds each time it draws down to whole hours, so times come out short, and one of
    no hours joins its two neighbours into one. The means that make up for both follow from the
    geometric distribution an exponential time has when it is rounded down.
    """
    down = mttr - 1.0 - mttr / mttf
    if down <= 0.0:
        raise ElementValidationError(
            f"{what}_mttf_h and {what}_mttr_h are too short: the study goes hour by hour, so 1/"
            "mttf + 1/mttr must be under 1"
        )
    up = down * mttf / mttr
    return 1.0 / math.log1p(1.0 / up), 1.0 / math.log1p(1.0 / down)


def _seed(value: int) -> None:
    np.random.seed(value)


class _Years:
    """The hours in which each element works, one year at a time."""

    def __init__(self, options: dict[str, Any], units: int, branches: int) -> None:
        import numba
        from VeraGridEngine.Simulations.Reliability.reliability import generate_states_matrix

        kinds = [("generator", units)] + ([("branch", branches)] if branches else [])
        means, settle = [], 1.0
        for kind, count in kinds:
            mttf, mttr = float(options[f"{kind}_mttf_h"]), float(options[f"{kind}_mttr_h"])
            means += [_drawn_means(mttf, mttr, kind)] * count
            settle = max(settle, _SETTLE / (1.0 / mttf + 1.0 / mttr))
        self.up = np.array([mean[0] for mean in means])
        self.down = np.array([mean[1] for mean in means])
        self.settled = settle <= _MOST_AHEAD
        self.ahead = min(math.ceil(settle), _MOST_AHEAD)
        self.draw = generate_states_matrix

        # The random numbers of compiled code are its own, which numpy's seed does not reach.
        numba.njit(_seed)(int(options["seed"]) % 2**32)

    def next(self) -> Any:
        """By hour and element, with the hour before the year as the first row."""
        states, _failures = self.draw(self.up, self.down, self.ahead + _HOURS, True)
        return states[self.ahead - 1 :]


def _capacities(document: Any, keys: Any) -> Any:
    """What each unit in service can give, in MW."""
    limits = []
    for record in document.generators:
        unit = keys.generators[record.key]
        if not unit.active or not unit.bus.active:
            continue
        if record.op is None or record.op.p_max_mw is None:
            raise ElementValidationError(
                f"generator {record.key} has no highest active power in the case, so there is "
                "no telling how much load it can serve"
            )
        limits.append(max(record.op.p_max_mw, 0.0))
    return np.array(limits)


class _Islands:
    """The load that no working unit is connected to, by the elements that work."""

    def __init__(self, grid: Any, units: list[Any], branches: list[Any], loads: Any) -> None:
        place = {id(bus): i for i, bus in enumerate(grid.buses)}
        self.loads = loads
        self.at = np.array([place[id(unit.bus)] for unit in units], dtype=int)
        self.first = np.array([place[id(branch.bus_from)] for branch in branches], dtype=int)
        self.second = np.array([place[id(branch.bus_to)] for branch in branches], dtype=int)
        self.known: dict[bytes, float] = {}

    def __call__(self, states: Any) -> Any:
        """The MW not served in each hour; what an hour shares with the one before is kept."""
        changed = np.flatnonzero(np.any(states[1:] != states[:-1], axis=1)) + 1
        starts = np.concatenate([[0], changed])
        packed = np.packbits(states[starts], axis=1)
        values = np.empty(len(starts))
        for i, start in enumerate(starts):
            key = packed[i].tobytes()
            if key not in self.known:
                self.known[key] = self._unfed(states[start])
            values[i] = self.known[key]
        return np.repeat(values, np.diff(np.concatenate([starts, [len(states)]])))

    def _unfed(self, state: Any) -> float:
        from scipy.sparse import coo_matrix  # type: ignore[import-untyped]
        from scipy.sparse.csgraph import connected_components  # type: ignore[import-untyped]

        units, branches = state[: len(self.at)], state[len(self.at) :]
        size = len(self.loads)
        ends = (self.first[branches], self.second[branches])
        graph = coo_matrix((np.ones(len(ends[0])), ends), shape=(size, size))
        count, island = connected_components(graph, directed=False)
        fed = np.zeros(count, dtype=bool)
        fed[island[self.at[units]]] = True
        return float(self.loads[~fed[island]].sum())


def _bus_loads(document: Any, grid: Any, keys: Any) -> Any:
    place = {id(bus): i for i, bus in enumerate(grid.buses)}
    loads = np.zeros(len(grid.buses))
    for record in document.loads:
        load = keys.loads[record.key]
        if load.active and load.bus.active:
            loads[place[id(load.bus)]] += record.p_mw or 0.0
    return loads


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Go through the years and count the hours, the energy and the times load is lost."""
    _exchange, document, grid, keys = state.require()
    mode, samples = str(options["mode"]), int(options["samples"])
    loads = _bus_loads(document, grid, keys)
    notes = [
        *state.notes,
        "Every hour of the year has the load of the case, and losses are not counted.",
        "A year is one of steady operation, in which elements may be out of service from the "
        "first hour on. Elements the case has out of service stay so.",
    ]
    not_served: Callable[[Any], Any]
    if mode == "grid":
        units = [unit for unit in keys.generators.values() if unit.active and unit.bus.active]
        branches = [
            branch
            for branch in keys.branches.values()
            if branch.active and branch.bus_from.active and branch.bus_to.active
        ]
        years = _Years(options, len(units), len(branches))
        not_served = _Islands(grid, units, branches, loads)
        notes.append("Neither the limits of the units nor the ratings of the branches count.")
    else:
        capacities, total = _capacities(document, keys), float(loads.sum())
        years = _Years(options, len(capacities), 0)

        def not_served(states: Any) -> Any:
            return np.maximum(total - states @ capacities, 0.0)

        notes.append("The network is left out, and the failure rates of the branches with it.")
        whole = max(total - float(capacities.sum()), 0.0)
        if whole > 0.0:
            notes.append(f"With every unit at work {whole:.6g} MW are still not served.")
    if not years.settled:
        notes.append(
            "The mean times are so long that the years are not quite those of steady operation."
        )

    # By year: hours with load lost, energy not served in MWh, and how often it began.
    counts = np.zeros((samples, 3))
    for sample in range(samples):
        short = not_served(years.next())
        lost = short > 1.0e-6
        counts[sample] = (
            np.count_nonzero(lost[1:]),
            float(short[1:].sum()),
            np.count_nonzero(lost[1:] & ~lost[:-1]),
        )
    hours, energy, times = counts.mean(axis=0)
    error = float(counts[:, 1].std(ddof=1)) / math.sqrt(samples)
    notes.append(f"The standard error of the energy not served is {error:.3g} MWh.")
    return Answer(
        method=_METHODS[mode],
        summary={"lole_h": float(hours), "ens_mwh": float(energy), "lolf": float(times)},
        curves={
            "convergence": {
                "x": list(range(1, samples + 1)),
                "lines": {
                    "ens_mwh": (np.cumsum(counts[:, 1]) / np.arange(1, samples + 1)).tolist()
                },
            }
        },
        notes=notes,
    )


__all__ = ["run"]
