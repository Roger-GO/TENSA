"""One element of a case out of service at a time with VeraGrid, on one compiled network."""

from __future__ import annotations

from typing import Any

import numpy as np

from tensa.engines.outage_series import DcNetwork
from tensa.engines.veragrid.repeated import RepeatedPowerFlow

#: What VeraGrid does with a part an outage cuts off.
CUT_OFF = (
    "A part that an outage leaves without a reference is carried by a unit there that holds a "
    "voltage, as VeraGrid has it; one without such a unit has no supply and is not counted."
)


class Outages:
    """The network the outage studies solve, as ``outage_series.OutageNetwork`` asks."""

    def __init__(self, state: Any, *, dc: bool, follows: bool = False) -> None:
        """``dc`` is whether the study asks for DC solutions, and ``follows`` whether the units
        follow the load."""
        _exchange, document, _grid, _keys = state.require()
        grid, keys = state.fresh_grid(for_dc=dc)
        self.flow = RepeatedPowerFlow(grid, keys, document)
        self.branch_keys, self.rates = self.flow.branch_keys, self.flow.rates
        self._follows = follows
        # A line to a bus out of service carries nothing, so the network without it is the same.
        self._on = {
            key: bool(one.active and one.bus_from.active and one.bus_to.active)
            for key, one in keys.branches.items()
        } | {key: bool(one.active and one.bus.active) for key, one in keys.generators.items()}

    def is_on(self, key: str) -> bool:
        return self._on[key]

    def scale(self, factor: float) -> None:
        self.flow.scale(factor, generation_follows=self._follows)

    def solution(self, out: str | None, *, dc: bool) -> tuple[Any, list[float | None]] | None:
        """The loading of every branch in percent, not a number where it has none, and the
        voltage of every bus in pu; None without a solution."""
        with self.flow.without(out):
            solved = self.flow.solve(dc=dc)
            if solved is None:
                return None
            on = np.isfinite(self.flow.flows_mw(solved))
        found = self.flow.loadings(solved)
        loadings = np.array([np.nan if value is None else value for value in found], dtype=float)
        return np.where(on, loadings, np.nan), self.flow.voltages(solved)

    def loadings(self, out: str | None) -> Any | None:
        found = self.solution(out, dc=False)
        return None if found is None else found[0]

    def flows(self, out: str | None) -> Any | None:
        with self.flow.without(out):
            solved = self.flow.solve(dc=True)
            return None if solved is None else self.flow.flows_mw(solved)

    def is_linear(self, out: str | None) -> bool:
        with self.flow.without(out):
            return self.flow.references() is not None

    def dc_network(self) -> DcNetwork | None:
        held = self.flow.references()
        passive = self.flow.network.passive_branch_data
        ratios = np.asarray(self.flow.network.active_branch_data.tap_module, dtype=float)
        reactance = np.asarray(passive.X, dtype=float) * ratios
        on = np.asarray(passive.active) != 0
        if held is None or bool(np.any(reactance[on] == 0.0)):
            return None
        return DcNetwork(
            ends=np.column_stack([passive.F, passive.T]).astype(int),
            susceptance=np.where(on, 1.0 / np.where(on, reactance, 1.0), 0.0),
            held=held,
        )


__all__ = ["CUT_OFF", "Outages"]
