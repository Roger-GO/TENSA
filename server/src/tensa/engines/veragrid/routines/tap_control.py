"""Transformer taps moved in whole steps until each holds a voltage, solved by VeraGrid."""

from __future__ import annotations

import math
from typing import Any

from tensa.engines.routines import Answer
from tensa.engines.tap_steps import hold_voltages, read_controls
from tensa.engines.veragrid.repeated import RepeatedPowerFlow, Solved
from tensa.engines.veragrid.static import _case_angles

_METHOD = (
    "VeraGrid's Newton power flow, solved again after every whole step of the taps, which "
    "move together from the ratios of the case."
)


class _Taps:
    """The case's network with the ratios the taps are at."""

    def __init__(self, network: RepeatedPowerFlow) -> None:
        self.network = network
        self.solved: Solved | None = None
        self._place = {key: i for i, key in enumerate(network.bus_keys)}

    def scale_ratio(self, key: str, factor: float) -> None:
        self.network.scale_ratio(key, factor)

    def solve_voltages(self) -> bool:
        self.solved = self.network.solve()
        return self.solved is not None

    def voltage(self, bus: str) -> float | None:
        assert self.solved is not None
        return float(abs(self.solved.voltage[self._place[bus]])) or None


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Move the taps of the given transformers until each holds its voltage."""
    _exchange, document, _held_grid, _held_keys = state.require()
    controls = read_controls(options["controls"], document)
    grid, keys = state.fresh_grid()
    network = RepeatedPowerFlow(grid, keys, document)
    taps = _Taps(network)
    answer = hold_voltages(taps, controls, _METHOD)
    answer.notes = [*state.notes, *network.notes()]
    if answer.converged and taps.solved is not None:
        angles = _case_angles(grid, document, taps.solved.voltage)
        answer.tables["buses"] = [
            {
                "key": key,
                "v_pu": size,
                "angle_deg": None if size is None else math.degrees(angle),
            }
            for key, size, angle in zip(
                network.bus_keys, network.voltages(taps.solved), angles, strict=True
            )
        ]
    return answer
