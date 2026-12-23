"""Faults to earth and between phases, from VeraGrid's sequence networks."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.routines import Answer
from tensa.engines.veragrid.grid import _logger_sentences
from tensa.engines.veragrid.sequence import set_branches, set_machines
from tensa.engines.veragrid.static import newton_options
from tensa.engines.zero_sequence import OPEN_PU, unearthed_parts

_METHOD = (
    "VeraGrid joins the positive, negative and zero-sequence networks at the fault, on the "
    "voltages of the power flow before it."
)

# VeraGrid keeps about forty results for each bus and fault, so the faults go in lots of
# about this many buses times faults.
_LOT = 400_000

# Only this small a current, per unit, is that of the stand-in for a missing earth.
_NOTHING_PU = 100.0 / OPEN_PU


def _companions(grid: Any, buses: list[Any]) -> None:
    """Give each bus that is an island of its own a second one.

    VeraGrid answers no current at all for an island of one bus. A bus on the end of a
    branch that nothing leaves changes neither the voltage nor an impedance.
    """
    import VeraGridEngine as vg

    joined = {
        id(bus)
        for branch in grid.get_branches()
        if branch.active
        for bus in (branch.bus_from, branch.bus_to)
    }
    for bus in buses:
        if id(bus) not in joined:
            other = grid.add_bus(vg.Bus(name=f"{bus.name} companion", Vnom=float(bus.Vnom)))
            grid.add_line(
                vg.Line(bus_from=bus, bus_to=other, name=other.name, r=0.0, x=1.0, b=0.0,
                        r0=0.0, x0=1.0, b0=0.0, r2=0.0, x2=1.0, b2=0.0, rate=0.0)
            )


def _weak_earth(grid: Any, buses: list[Any]) -> None:
    """A path for the zero sequence that carries nothing, at each of ``buses``."""
    import VeraGridEngine as vg
    from VeraGridEngine.enumerations import GeneratorControlMode

    for bus in buses:
        grid.add_generator(
            bus,
            vg.Generator(name=f"{bus.name} earth", P=0.0, control_mode=GeneratorControlMode.Q,
                         r1=0.0, x1=1.0e20, r2=0.0, x2=1.0e20, r0=0.0, x0=OPEN_PU),
        )


def run(state: Any, options: dict[str, Any]) -> Answer:
    """The current of the asked fault at each bus, one bus at a time."""
    import VeraGridEngine as vg
    from VeraGridEngine.Devices.Events.short_cirtcuit_event import ShortCircuitEvent
    from VeraGridEngine.enumerations import MethodShortCircuit, PhasesShortCircuit
    from VeraGridEngine.Simulations.ShortCircuitStudies.short_circuit_driver import (
        ShortCircuitDriver,
        ShortCircuitOptions,
    )

    _exchange, document, _held_grid, held_keys = state.require()
    selected = list(dict.fromkeys(options["buses"] or held_keys.buses))
    for key in selected:
        if key not in held_keys.buses:
            raise ElementValidationError(f"unknown bus key {key!r} in buses")
    grid, keys = state.fresh_grid()
    notes = [
        *state.notes,
        "VeraGrid leaves the loads out of the impedances, and the shunts out of those of the "
        "negative and the zero sequence.",
        "A machine has its source resistance in all three sequences.",
    ]
    set_branches(document, keys, options)
    set_machines(document, keys, options, float(grid.Sbase), "a fault")
    _companions(grid, [bus for bus in keys.buses.values() if bus.active])
    # The current is in proportion to the voltage before the fault, so that is solved closely.
    settings = newton_options(tolerance=1.0e-10)
    before = vg.power_flow(grid, settings)
    if not before.converged:
        return Answer(
            _METHOD,
            converged=False,
            status="the power flow before the fault did not converge",
            notes=notes,
        )
    numbers = {bus.number: keys.buses[bus.key] for bus in document.buses}
    parts = unearthed_parts(document, str(options["transformer_connection"]))
    _weak_earth(grid, [numbers[part[0]] for part in parts])

    fault, phases = {
        "line_to_ground": (vg.FaultType.LG, PhasesShortCircuit.a),
        "line_to_line": (vg.FaultType.LL, PhasesShortCircuit.bc),
        "double_line_to_ground": (vg.FaultType.LLG, PhasesShortCircuit.bc),
    }[str(options["fault_type"])]
    position = {id(bus): i for i, bus in enumerate(grid.buses)}
    voltage = np.abs(np.asarray(before.voltage))
    # A bus that no machine feeds has no voltage before the fault, and no current in it.
    live = [
        key for key in selected if keys.buses[key].active and voltage[position[id(keys.buses[key])]]
    ]
    found: dict[str, float] = {}
    size = max(1, _LOT // len(grid.buses))
    for start in range(0, len(live), size):
        lot = live[start : start + size]
        for event in list(grid.short_circuit_event):
            grid.delete_short_circuit_event(event)
        for key in lot:
            grid.add_short_circuit_event(
                ShortCircuitEvent(
                    device=keys.buses[key],
                    fault_type=fault,
                    method=MethodShortCircuit.sequences,
                    phases=phases,
                    r_fault=options["r_fault_pu"],
                    x_fault=options["x_fault_pu"],
                )
            )
        driver = ShortCircuitDriver(
            grid=grid,
            options=ShortCircuitOptions(),
            pf_options=settings,
            pf_results=before,
            pf_results3ph=None,
        )
        driver.run()
        errors = _logger_sentences(driver.logger, "error")
        if errors:
            return Answer(
                _METHOD,
                converged=False,
                status="VeraGrid did not solve the faults: " + "; ".join(errors[:3]),
                notes=notes,
            )
        currents = np.abs(np.asarray(driver.results.ICurrent))
        solved = np.asarray(driver.results.fault_solved)
        for column, key in enumerate(lot):
            if not bool(solved[column]):
                return Answer(
                    _METHOD,
                    converged=False,
                    status=f"VeraGrid did not solve the fault at {key}",
                    notes=notes,
                )
            bus = keys.buses[key]
            base_ka = float(grid.Sbase) / (math.sqrt(3.0) * float(bus.Vnom))
            current = float(currents[position[id(bus)], column])
            found[key] = current if current > _NOTHING_PU * base_ka else 0.0
    if len(live) < len(selected):
        notes.append("A bus that no machine in service feeds has no fault current to give.")
    return Answer(
        _METHOD,
        tables={"buses": [{"key": key, "ik_ka": found.get(key)} for key in selected]},
        notes=notes,
    )


__all__ = ["run"]
