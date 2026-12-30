"""Cascading outages: what is overloaded trips, stage by stage, on VeraGrid's power flow.

VeraGrid's own cascading driver is not used. It reads a loading from the sending end alone,
takes a branch without a rating for an overloaded one, and trips the most loaded branch when
nothing is overloaded, so that its cascade never ends by itself.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.loading import loading_pct
from tensa.engines.routines import Answer
from tensa.engines.veragrid.grid import reason_of
from tensa.engines.veragrid.keymap import KeyMap
from tensa.engines.veragrid.static import _positions, _rate, newton_options

_METHOD = (
    "VeraGrid's Newton power flow is solved after every stage, and each branch loaded past the "
    "threshold at either end trips in the next one, all of a stage together. Nothing is "
    "redispatched and no load is shed: in each part of the network its reference unit, or a "
    "unit that holds a voltage where there is none, meets the imbalance whatever its limits."
)


class _NoSolution(Exception):
    """The power flow of a stage has no solution, and why."""


def _first_out(options: dict[str, Any], keys: KeyMap) -> tuple[list[str], list[str]]:
    """The elements to take out first, and those of them that are out already."""
    first: list[str] = []
    already: list[str] = []
    for key in dict.fromkeys(options["outages"]):
        device = keys.branches.get(key) or keys.generators.get(key)
        if device is None:
            known = key in keys.buses or key in keys.loads or key in keys.shunts
            reason = "is not a branch or a generator" if known else "is not in the case"
            raise ElementValidationError(f"the outage {key!r} {reason}")
        (first if device.active else already).append(key)
    return first, already


class _Network:
    """One grid that loses elements, with its loadings and the loads it still feeds."""

    def __init__(self, grid: Any, keys: KeyMap) -> None:
        self.grid = grid
        self.keys = keys
        self.branches = grid.get_branches()
        self.branch_keys = _positions(self.branches, keys.branches)
        self.place = {id(bus): i for i, bus in enumerate(grid.buses)}

    def take_out(self, key: str) -> None:
        """Switch an element off. A reference bus that loses its last unit is one no more:
        VeraGrid would go on drawing the missing power out of it."""
        unit = self.keys.generators.get(key)
        if unit is None:
            self.keys.branches[key].active = False
            return
        unit.active = False
        others = self.keys.generators.values()
        if not any(other.active and other.bus is unit.bus for other in others):
            unit.bus.is_slack = False

    def solve(self) -> tuple[dict[str, float | None], set[str]]:
        """The loading of every branch in service, and the loads at a bus with a voltage."""
        import VeraGridEngine as vg

        try:
            result = vg.power_flow(self.grid, newton_options())
        except (ValueError, RuntimeError, ArithmeticError, IndexError) as exc:
            raise _NoSolution(str(exc)) from exc
        voltage = np.abs(np.asarray(result.voltage))
        s_from, s_to = np.asarray(result.Sf), np.asarray(result.St)
        if not bool(result.converged) or not all(
            bool(np.all(np.isfinite(values))) for values in (voltage, s_from, s_to)
        ):
            raise _NoSolution(f"its mismatch stays at {float(result.error):.3g} pu")
        loading = {
            key: loading_pct(
                _rate(branch),
                float(s_from[i].real),
                float(s_from[i].imag),
                float(s_to[i].real),
                float(s_to[i].imag),
            )
            for i, (key, branch) in enumerate(zip(self.branch_keys, self.branches, strict=True))
            if branch.active
        }
        # VeraGrid leaves the buses of a part without any source at zero.
        fed = {
            key
            for key, load in self.keys.loads.items()
            if load.active and voltage[self.place[id(load.bus)]] > 0.0
        }
        return loading, fed

    def islands(self) -> int:
        """The parts the network is in, a bus on its own being one."""
        import networkx as nx

        graph = nx.Graph()
        graph.add_nodes_from(id(bus) for bus in self.grid.buses if bus.active)
        graph.add_edges_from(
            (id(branch.bus_from), id(branch.bus_to))
            for branch in self.branches
            if branch.active and branch.bus_from.active and branch.bus_to.active
        )
        return int(nx.number_connected_components(graph))


def _names(keys: list[str]) -> str:
    """The first few keys of a list, and how many more there are."""
    shown = ", ".join(keys[:5])
    return shown if len(keys) <= 5 else f"{shown} and {len(keys) - 5} more"


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Take the first elements out, then every overloaded branch, until none is."""
    _exchange, document, _grid, held = state.require()
    first, already = _first_out(options, held)
    threshold = float(options["trip_loading_pct"])
    network = _Network(*state.fresh_grid())
    notes = list(state.notes)
    if already:
        notes.append(f"Out of service before the study, so not tripped: {_names(already)}.")

    def overloaded(loading: dict[str, float | None]) -> list[str]:
        return [key for key, value in loading.items() if value is not None and value > threshold]

    try:
        loading, fed_before = network.solve()
    except _NoSolution as exc:
        return Answer(
            method=_METHOD,
            converged=False,
            status=f"the power flow before the outages has no solution: {reason_of(exc)}",
            notes=notes,
        )
    past = [key for key in overloaded(loading) if key not in first]
    if past:
        notes.append(f"Past the threshold before the first outage: {_names(past)}.")
    if all(value is None for value in loading.values()):
        notes.append("No branch in service has a rating, so none can trip by itself.")

    trips: list[dict[str, Any]] = []
    stage = 0
    tripping = first
    fed = fed_before
    # Every stage but the first takes out at least one branch, so the loop ends.
    while stage == 0 or tripping:
        stage += 1
        for key in tripping:
            trips.append({"key": key, "stage": stage, "loading_pct": loading.get(key)})
            network.take_out(key)
        try:
            loading, fed = network.solve()
        except _NoSolution as exc:
            return Answer(
                method=_METHOD,
                converged=False,
                status=(
                    f"the power flow after stage {stage} has no solution, so the cascade "
                    f"cannot be followed further: {reason_of(exc)}"
                ),
                summary={"stages": stage, "load_lost_mw": None, "islands": network.islands()},
                tables={"trips": trips},
                notes=notes,
            )
        tripping = overloaded(loading)

    # At 1.0 pu voltage. A load below zero stands for generation, which is not load lost.
    lost = sum(
        max(load.p_mw or 0.0, 0.0) for load in document.loads if load.key in fed_before - fed
    )
    unfed = [key for key, load in network.keys.loads.items() if load.active and key not in fed_before]
    if unfed:
        notes.append(f"Without a source before the first outage, so not counted: {_names(unfed)}.")
    return Answer(
        method=_METHOD,
        status="nothing is overloaded any more",
        summary={"stages": stage, "load_lost_mw": lost, "islands": network.islands()},
        tables={"trips": trips},
        notes=notes,
    )
