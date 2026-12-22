"""Many power flows of one case with VeraGrid, from one compiled network.

VeraGrid compiles the whole grid into arrays before every power flow, which takes longer
than solving it. A study that changes only the loads, the schedule of the units or the
ratios of transformers keeps the arrays and writes the new values into them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from tensa.engines.case_doc import CaseDocument
from tensa.engines.distributed_slack import islands
from tensa.engines.loading import loading_pct
from tensa.engines.veragrid.keymap import KeyMap
from tensa.engines.veragrid.static import _number, _positions, _rate

#: The largest mismatch of a solved power flow, in per unit of the system base.
TOLERANCE_PU = 1.0e-10


@dataclass(frozen=True)
class Solved:
    """One power flow: complex voltages in pu, and what enters each branch in MVA."""

    voltage: Any
    s_from: Any
    s_to: Any


class RepeatedPowerFlow:
    """One grid whose loads, schedule and ratios change, solved as often as asked."""

    def __init__(self, grid: Any, keys: KeyMap, document: CaseDocument) -> None:
        from VeraGridEngine.Compilers.circuit_to_data import compile_numerical_circuit_at

        self.grid = grid
        self.document = document
        self.bus_keys = _positions(grid.buses, keys.buses)
        self.branches = grid.get_branches()
        self.branch_keys = _positions(self.branches, keys.branches)
        self.rates = [_rate(branch) for branch in self.branches]
        self._without_unit = self._drop_empty_references()
        self.network = compile_numerical_circuit_at(grid)
        self._place = {key: i for i, key in enumerate(self.branch_keys)}
        self._ratios = np.array(self.network.active_branch_data.tap_module, dtype=float)
        loads, units = self.network.load_data, self.network.generator_data
        self._powers = [np.array(part) for part in (loads.S, loads.I, loads.Y)]
        self._schedule = np.array(units.p, dtype=float)
        reference = {bus.number for bus in document.buses if bus.type == "ref"}
        self._follows = np.array(
            [
                bool(unit.active) and float(unit.P) > 0.0 and _number(unit.bus) not in reference
                for unit in grid.get_generators()
            ],
            dtype=bool,
        )

    def _drop_empty_references(self) -> list[str]:
        """A reference bus is a source for VeraGrid with or without a unit in service. One
        without holds nothing here, so no power comes from a unit the case does not have."""
        supplied = {unit.bus for unit in self.document.generators if unit.in_service}
        dropped = []
        for key, bus in zip(self.bus_keys, self.grid.buses, strict=True):
            if bus.is_slack and _number(bus) not in supplied:
                bus.is_slack = False
                dropped.append(key)
        return dropped

    def scale(self, factor: float, *, generation_follows: bool) -> None:
        """The case's loads times ``factor``, and with them, when asked, every unit in
        service with a positive output that is not on a reference bus."""
        loads = self.network.load_data
        loads.S, loads.I, loads.Y = (part * factor for part in self._powers)
        scales = np.where(self._follows, factor, 1.0) if generation_follows else 1.0
        self.network.generator_data.p = self._schedule * scales

    def scale_ratio(self, key: str, factor: float) -> None:
        """The case's ratio of one transformer times ``factor``."""
        self.network.active_branch_data.tap_module[self._place[key]] = (
            self._ratios[self._place[key]] * factor
        )

    def solve(self) -> Solved | None:
        """Newton's method from a flat start; None where there is no solution."""
        import VeraGridEngine as vg
        from VeraGridEngine.Simulations.PowerFlow.power_flow_worker import multi_island_pf_nc

        options = vg.PowerFlowOptions(
            solver_type=vg.SolverType.NR,
            tolerance=TOLERANCE_PU,
            # Off, or a step that fails would be answered for by another method.
            retry_with_other_methods=False,
        )
        try:
            with np.errstate(all="ignore"):
                result = multi_island_pf_nc(self.network, options)
        except (ValueError, RuntimeError, ArithmeticError):
            return None
        found = Solved(*(np.asarray(part) for part in (result.voltage, result.Sf, result.St)))
        finite = all(
            bool(np.all(np.isfinite(part))) for part in (found.voltage, found.s_from, found.s_to)
        )
        return found if bool(result.converged) and finite else None

    def load_mw(self, solved: Solved | None) -> float:
        """What the loads take at the solved voltages, nothing at a bus without one; with
        no solution, what they take at 1 pu."""
        loads = self.network.load_data
        power, current, admittance = (np.real(part) for part in (loads.S, loads.I, loads.Y))
        at = np.asarray(loads.bus_idx)
        on = np.asarray(loads.active, dtype=bool) & (at >= 0)
        size = np.ones(len(at)) if solved is None else np.abs(solved.voltage)[at]
        taken = np.where(size > 0.0, power + current * size + admittance * size**2, 0.0)
        return float(np.sum(taken[on]))

    def loadings(self, solved: Solved) -> list[float | None]:
        """Each branch's loading in percent, in the order of ``branch_keys``."""
        return [
            loading_pct(rate, a.real, a.imag, b.real, b.imag) if rate is not None else None
            for rate, a, b in zip(
                self.rates, solved.s_from.tolist(), solved.s_to.tolist(), strict=True
            )
        ]

    def voltages(self, solved: Solved) -> list[float | None]:
        """Each bus's voltage in pu, in the order of ``bus_keys``; none where nothing
        holds one, which VeraGrid answers with zero."""
        return [size if size > 0.0 else None for size in np.abs(solved.voltage).tolist()]

    def notes(self) -> list[str]:
        """What VeraGrid does with the parts of the case that have no reference bus."""
        held = {
            bus.number
            for bus in self.document.buses
            if bus.type == "ref" and bus.key not in self._without_unit
        }
        part = islands(self.document)
        with_reference = {part[number] for number in held}
        records = {bus.number: bus for bus in self.document.buses}
        carried: dict[int, str] = {}
        for unit in self.document.generators:
            bus = records[unit.bus]
            if (
                unit.in_service
                and bus.in_service
                and bus.type == "pv"
                and part[unit.bus] not in with_reference
            ):
                carried.setdefault(part[unit.bus], bus.key)
        return [
            f"The island of {key} has no reference bus with a unit in service: VeraGrid lets a unit there that holds "
            "a voltage meet its balance."
            for key in carried.values()
        ]


__all__ = ["TOLERANCE_PU", "RepeatedPowerFlow", "Solved"]
