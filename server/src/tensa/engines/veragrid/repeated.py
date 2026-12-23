"""Many power flows of one case with VeraGrid, from one compiled network.

VeraGrid compiles the whole grid into arrays before every power flow, which takes longer
than solving it. A study that changes only the loads, the schedule of the units, the ratios
of transformers or which branches are in service keeps the arrays and writes the new values
into them.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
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


def profile_scale(keys: KeyMap, document: CaseDocument) -> Callable[[float], None]:
    """Sets the loads and the schedule for a value of a load profile, as
    :meth:`RepeatedPowerFlow.scale` does, on the devices of a grid that is compiled again."""
    reference = {bus.number for bus in document.buses if bus.type == "ref"}
    # Constant power, current and impedance.
    parts = ("P", "Q", "Ir", "Ii", "G", "B")
    loads = [
        (load, {name: float(getattr(load, name)) for name in parts}) for load in keys.loads.values()
    ]
    units = [
        (keys.generators[record.key], float(keys.generators[record.key].P))
        for record in document.generators
        if record.bus not in reference
    ]
    held = [
        (keys.generators[record.key], float(keys.generators[record.key].P))
        for record in document.generators
        if record.bus in reference
    ]

    def scale(factor: float) -> None:
        for load, values in loads:
            for name, value in values.items():
                setattr(load, name, value * factor)
        for unit, p_mw in units:
            unit.P = p_mw * factor if p_mw > 0.0 else p_mw
        # A study may have written the balance into these.
        for unit, p_mw in held:
            unit.P = p_mw

    return scale


def at_steps(steps: list[int]) -> str:
    """The steps a note is about, the first ten by number."""
    named = ", ".join(str(step) for step in steps[:10]) + (", ..." if len(steps) > 10 else "")
    return f"step {named}" if len(steps) == 1 else f"steps {named}"


@dataclass(frozen=True)
class Solved:
    """One power flow: complex voltages in pu, and what enters each branch in MVA."""

    voltage: Any
    s_from: Any
    s_to: Any


class RepeatedPowerFlow:
    """One grid whose loads, schedule and ratios change, solved as often as asked."""

    def __init__(self, grid: Any, keys: KeyMap, document: CaseDocument) -> None:
        self.grid = grid
        self.document = document
        self._units = keys.generators
        self.bus_keys = _positions(grid.buses, keys.buses)
        self.branches = grid.get_branches()
        self.branch_keys = _positions(self.branches, keys.branches)
        self.rates = [_rate(branch) for branch in self.branches]
        self._without_unit = [key for key, _bus in self._drop_empty_references()]
        self.network = self._compile()
        self._scaled = (1.0, False)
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

    def _compile(self) -> Any:
        from VeraGridEngine.Compilers.circuit_to_data import compile_numerical_circuit_at

        return compile_numerical_circuit_at(self.grid)

    def _drop_empty_references(self) -> list[tuple[str, Any]]:
        """A reference bus is a source for VeraGrid with or without a unit in service. One
        without holds nothing here, so no power comes from a unit the case does not have."""
        supplied = {id(unit.bus) for unit in self.grid.get_generators() if unit.active}
        dropped = []
        for key, bus in zip(self.bus_keys, self.grid.buses, strict=True):
            if bus.is_slack and id(bus) not in supplied:
                bus.is_slack = False
                dropped.append((key, bus))
        return dropped

    @contextmanager
    def without(self, key: str | None) -> Iterator[None]:
        """One branch or unit out of service for as long as the block runs."""
        place = self._place.get(key) if key else None
        if place is not None:
            active = self.network.passive_branch_data.active
            was = active[place]
            active[place] = 0
            try:
                yield
            finally:
                active[place] = was
        elif key and self._units[key].active:
            # A bus may lose the unit that held its voltage or its angle, which VeraGrid
            # decides as it compiles.
            unit, whole = self._units[key], self.network
            unit.active = False
            dropped = self._drop_empty_references()
            try:
                self.network = self._compile()
                self.scale(self._scaled[0], generation_follows=self._scaled[1])
                self.network.active_branch_data.tap_module = whole.active_branch_data.tap_module
                yield
            finally:
                self.network = whole
                unit.active = True
                for _key, bus in dropped:
                    bus.is_slack = True
        else:
            yield

    def scale(self, factor: float, *, generation_follows: bool) -> None:
        """The case's loads times ``factor``, and with them, when asked, every unit in
        service with a positive output that is not on a reference bus."""
        self._scaled = (factor, generation_follows)
        loads = self.network.load_data
        loads.S, loads.I, loads.Y = (part * factor for part in self._powers)
        scales = np.where(self._follows, factor, 1.0) if generation_follows else 1.0
        self.network.generator_data.p = self._schedule * scales

    def scale_ratio(self, key: str, factor: float) -> None:
        """The case's ratio of one transformer times ``factor``."""
        self.network.active_branch_data.tap_module[self._place[key]] = (
            self._ratios[self._place[key]] * factor
        )

    def solve(self, *, dc: bool = False) -> Solved | None:
        """Newton's method from a flat start, or a DC power flow; None where there is no
        solution."""
        import VeraGridEngine as vg
        from VeraGridEngine.Simulations.PowerFlow.power_flow_worker import multi_island_pf_nc

        options = vg.PowerFlowOptions(
            solver_type=vg.SolverType.Linear if dc else vg.SolverType.NR,
            tolerance=TOLERANCE_PU,
            # Off, or a step that fails would be answered for by another method.
            retry_with_other_methods=False,
        )
        # VeraGrid writes the bus it makes a reference into the arrays it is given.
        types = self.network.bus_data.bus_types
        case_types = np.array(types)
        try:
            with np.errstate(all="ignore"):
                result = multi_island_pf_nc(self.network, options)
        except (ValueError, RuntimeError, ArithmeticError):
            return None
        finally:
            types[:] = case_types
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

    def flows_mw(self, solved: Solved) -> Any:
        """The MW of a DC power flow in the order of ``branch_keys``, not a number for a
        branch that is off or in a part without supply."""
        data = self.network.passive_branch_data
        fed = (np.asarray(data.active) != 0) & (np.abs(solved.voltage)[np.asarray(data.F)] > 0.0)
        return np.where(fed, np.real(solved.s_from), np.nan)

    def _parts_without_reference(self) -> list[Any]:
        """The places of the buses that hold a voltage in each part of the network, as its
        branches are now, that has such buses and no reference."""
        from scipy.sparse import coo_matrix  # type: ignore[import-untyped]
        from scipy.sparse.csgraph import (  # type: ignore[import-untyped]
            connected_components,
        )
        from VeraGridEngine.enumerations import BusMode

        data = self.network.passive_branch_data
        on = np.asarray(data.active) != 0
        size = len(self.bus_keys)
        ends = (np.asarray(data.F)[on], np.asarray(data.T)[on])
        _count, part = connected_components(
            coo_matrix((np.ones(int(on.sum())), ends), shape=(size, size)), directed=False
        )
        types = np.asarray(self.network.bus_data.bus_types)
        held = {int(value) for value in part[types == BusMode.Slack_tpe.value]}
        found: dict[int, list[int]] = {}
        for place in np.flatnonzero(types == BusMode.PV_tpe.value):
            if int(part[place]) not in held:
                found.setdefault(int(part[place]), []).append(int(place))
        return list(found.values())

    def references(self) -> Any | None:
        """Which buses are references, those VeraGrid makes one included; None where it has a
        choice, which it makes by the output of the units and so afresh at every step."""
        from VeraGridEngine.enumerations import BusMode

        parts = self._parts_without_reference()
        if any(len(buses) > 1 for buses in parts):
            return None
        answer = np.asarray(self.network.bus_data.bus_types) == BusMode.Slack_tpe.value
        answer[[buses[0] for buses in parts]] = True
        return answer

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
            f"The island of {key} has no reference bus with a unit in service: VeraGrid lets a "
            "unit there that holds a voltage meet its balance."
            for key in carried.values()
        ]


__all__ = ["TOLERANCE_PU", "RepeatedPowerFlow", "Solved"]
