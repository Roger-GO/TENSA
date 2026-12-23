"""How much more one area can send to another, with VeraGrid's rule for the transfer.

The shift of the units and the flow factors are VeraGrid's. The list of limits its driver makes
of them is not used: in 7.0.4 that has a row for every pair of branches, passes over a branch
that takes part in the transfer only after an outage, and does not name the outages that
split the network.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.distributed_slack import islands
from tensa.engines.routines import Answer
from tensa.engines.veragrid.grid import splitting_branches
from tensa.engines.veragrid.routines.optimal_transfer_capacity import (
    _balance,
    _outage_factors,
    _ties,
    find_areas,
)
from tensa.engines.veragrid.static import _positions, _rate

METHOD = (
    "VeraGrid's DC flow factors. The units of the sending area go up and those of the receiving "
    "one down, each in proportion to its output, and the capacity is the generation in MW that "
    "can be moved that way before the active power on a branch reaches its rating."
)
NO_LIMIT = "no branch with a rating takes part in the transfer"
PAST_RATING_NOTE = (
    "A capacity below zero is that of a branch past its rating before anything moves: so much "
    "would have to move the other way."
)
UNITS_NOTE = "The limits of the units are not looked at."


def _moving_buses(document: Any, grid: Any, keys: Any, dead: set[Any], areas: tuple[int, int]) -> Any:
    """By area, the places of the buses that take part, which are all on one network."""
    island = islands(document)
    generation: dict[int, list[float]] = {}
    numbers = {bus.number: bus.area for bus in document.buses}
    for record in document.generators:
        unit, area = keys.generators[record.key], numbers[record.bus]
        if area in areas and unit.active and unit.bus not in dead:
            at = generation.setdefault(island[record.bus], [0.0, 0.0])
            at[areas.index(area)] += abs(float(unit.P))
    where = max(generation, key=lambda name: min(generation[name]), default=None)
    if where is None or min(generation[where]) < 1.0e-6:
        raise ElementValidationError(
            f"areas {areas[0]} and {areas[1]} have no units with an output in service on one "
            "network, so there is no generation to move from the one to the other"
        )
    place = {id(bus): i for i, bus in enumerate(grid.buses)}
    chosen: tuple[list[int], list[int]] = ([], [])
    for bus in document.buses:
        if bus.area in areas and island[bus.number] == where:
            chosen[areas.index(bus.area)].append(place[id(keys.buses[bus.key])])
    return tuple(np.array(places, dtype=int) for places in chosen)


def _shift(grid: Any, sending: Any, receiving: Any) -> Any:
    """What each bus gives more for a MW moved from the receiving to the sending area."""
    from VeraGridEngine.Simulations.ATC.available_transfer_capacity_driver import compute_dP

    place = {id(bus): i for i, bus in enumerate(grid.buses)}
    outputs = np.zeros(len(place))
    for unit in grid.get_generators():
        if unit.active:
            outputs[place[id(unit.bus)]] += float(unit.P)
    # The other powers are for the ways of moving that this study does not use.
    none = np.zeros(len(place))
    return compute_dP(
        P0=none,
        Pgen=outputs,
        P_installed=none,
        Pload=none,
        bus_a1_idx=sending,
        bus_a2_idx=receiving,
        dT=1.0,
        mode=0,
    )


def _room(flows: Any, sensitivities: Any, rate: float, least: float) -> tuple[Any, Any]:
    """The MW until the rating is met, and the same for the sensitivities under ``least``."""
    size = np.abs(sensitivities)
    with np.errstate(divide="ignore", invalid="ignore"):
        room = (rate - np.sign(sensitivities) * flows) / size
    return (
        np.where(size >= least, room, np.inf),
        # One that is full already is so with or without the transfer.
        np.where((size < least) & (size > 1.0e-6) & (room >= 0.0), room, np.inf),
    )


class TransferLimits:
    """What the ratings leave for the transfer between two areas of one grid.

    The flow factors are worked out once. :meth:`find` can be asked again after the loads and
    the outputs of the grid were changed.
    """

    def __init__(self, state: Any, options: dict[str, Any]) -> None:
        from VeraGridEngine.Compilers.circuit_to_data import compile_numerical_circuit_at
        from VeraGridEngine.Simulations.ATC.available_transfer_capacity_options import (
            AvailableTransferCapacityOptions,
        )
        from VeraGridEngine.Simulations.LinearFactors.linear_analysis import LinearAnalysis

        _exchange, self.document, _grid, _keys = state.require()
        self.areas = find_areas(self.document, options)
        self.grid, self.keys = state.fresh_grid()
        self.ties = _ties(self.document, self.grid, self.keys, *self.areas)
        self.least = float(AvailableTransferCapacityOptions().threshold)
        self.branches = self.grid.get_branches()
        self.names = _positions(self.branches, self.keys.branches)
        self.notes = [
            *state.notes,
            f"A branch counts when it takes {100.0 * self.least:g} % of the transfer or more, "
            "which is VeraGrid's own rule.",
        ]
        circuit = compile_numerical_circuit_at(circuit=self.grid, scn_idx=0, t_idx=None)
        self.ptdf = np.asarray(
            LinearAnalysis(nc=circuit, distributed_slack=False, correct_values=False).PTDF
        )
        self.exchange = 0.0
        self.taken: Any = np.zeros(0, dtype=int)
        self.factors: Any = np.zeros((len(self.branches), 0))
        if options["consider_contingencies"]:
            split = splitting_branches(self.grid)
            self.taken = np.array(
                [
                    i
                    for i, branch in enumerate(self.branches)
                    if branch.active and id(branch) not in split
                ],
                dtype=int,
            )
            self.factors = _outage_factors(self.grid)[:, self.taken]
            if split:
                self.notes.append(
                    f"The loss of any of {len(split)} branches would split the network, and is "
                    "not among the outages."
                )

    def find(self) -> tuple[list[dict[str, Any]], tuple[float, str]]:
        """The limits of the branches with the tightest first, and the capacity and key of the
        tightest branch whose share is too small to count. Sets the exchange as it is."""
        from VeraGridEngine.Simulations.ATC.available_transfer_capacity_driver import (
            compute_alpha,
        )

        flows, dead = _balance(self.grid, self.keys)
        self.exchange = sum(float(flows[i]) * sense for i, sense in self.ties)
        moving = _moving_buses(self.document, self.grid, self.keys, dead, self.areas)
        alpha = compute_alpha(ptdf=self.ptdf, dP=_shift(self.grid, *moving), dT=1.0)
        rows: list[dict[str, Any]] = []
        slight: tuple[float, str] = (np.inf, "")
        for i, (key, branch) in enumerate(zip(self.names, self.branches, strict=True)):
            rate = _rate(branch)
            if rate is None or not branch.active:
                continue
            # The intact network first, then each outage.
            others = self.taken[self.taken != i]
            lodf = self.factors[i, self.taken != i]
            after = np.concatenate([[flows[i]], flows[i] + lodf * flows[others]])
            shares = np.concatenate([[alpha[i]], alpha[i] + lodf * alpha[others]])
            room, small = _room(after, shares, rate, self.least)
            slight = min(slight, (float(small.min()), key))
            worst = 1 + int(np.argmin(room[1:])) if len(others) else 0
            for case in dict.fromkeys((0, worst)):
                if np.isfinite(room[case]):
                    rows.append({
                        "key": key,
                        "contingency": self.names[others[case - 1]] if case else "",
                        "alpha": float(shares[case]),
                        "capacity_mw": float(room[case]),
                    })
        rows.sort(key=lambda row: (row["capacity_mw"], row["key"], row["contingency"]))
        return rows, slight


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Find for each branch what its rating leaves for the transfer, intact and after outages."""
    limits = TransferLimits(state, options)
    rows, slight = limits.find()
    notes = limits.notes
    limit = rows[0] if rows else None
    if limit is not None and limit["capacity_mw"] < 0.0:
        notes.append(PAST_RATING_NOTE)
    if slight[0] < (limit["capacity_mw"] if limit else np.inf):
        notes.append(
            f"{slight[1]}, which takes less than that, would be at its rating at {slight[0]:.4g} MW."
        )
    if len(limits.taken):
        notes.append("Each branch is listed with the worst outage for it alone.")
    notes.append(UNITS_NOTE)
    return Answer(
        method=METHOD,
        status="solved" if limit else NO_LIMIT,
        summary={
            "base_exchange_mw": limits.exchange,
            "capacity_mw": limit["capacity_mw"] if limit else None,
            "limiting_key": limit["key"] if limit else None,
            "contingency_key": (limit["contingency"] or None) if limit else None,
        },
        tables={"limits": rows},
        notes=notes,
    )


__all__ = ["METHOD", "NO_LIMIT", "PAST_RATING_NOTE", "UNITS_NOTE", "TransferLimits", "run"]
