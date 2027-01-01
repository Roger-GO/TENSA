"""The waveforms of the three phases, by VeraGrid's electromagnetic-transient engine."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.routines import Answer
from tensa.engines.veragrid.emt import (
    FAULT_OHMS_PU,
    PEAK,
    EmtCase,
    NoPowerFlowError,
    build_emt_case,
    quiet,
)
from tensa.engines.veragrid.grid import _logger_sentences, reason_of

_METHOD = (
    "VeraGrid integrates the instantaneous voltages and currents of the three phases with the "
    "second-order backward difference rule at a fixed step, from the phasors of its power flow."
)
_STEADY = 1e-3
"""How far, in per unit, a voltage may stand from its power-flow phasor before anything acts."""
_MOST_VALUES = 250_000_000
"""Values the engine may keep, about 2 GB: it stores every variable at every step."""
_VALUES_PER_ELEMENT = 20


def _steps(options: dict[str, Any]) -> int:
    """How many whole steps reach the end time."""
    t_end, step = float(options["t_end"]), float(options["step"])
    steps = math.ceil(t_end / step - 1e-6)
    if steps < 3:
        raise ElementValidationError(
            f"a step of {step:g} s gives {steps} points up to {t_end:g} s; it must be smaller"
        )
    return steps


def _fault_steps(options: dict[str, Any], steps: int, notes: list[str]) -> tuple[int, int]:
    """The steps the fault starts and is cleared on."""
    step = float(options["step"])
    start, end = float(options["fault_start"]), float(options["fault_end"])
    if end <= start:
        raise ElementValidationError(
            f"the fault must be cleared after it starts: fault_end is {end:g} s and fault_start "
            f"{start:g} s"
        )
    first, last = round(start / step), round(end / step)
    if first >= steps:
        raise ElementValidationError(
            f"the fault starts at {start:g} s, after the end of the run at {steps * step:g} s"
        )
    if last <= first:
        raise ElementValidationError(
            f"the fault lasts {end - start:g} s, less than the step of {step:g} s"
        )
    moved = max(abs(first * step - start), abs(last * step - end))
    if moved > 1e-9:
        notes.append(
            f"The fault acts on whole steps: from {first * step:g} s to {last * step:g} s."
        )
    return first, last


def _add_events(case: EmtCase, group: Any, times: tuple[float, float]) -> None:
    """Close the fault's breaker at the first time and tell it to open at the second."""
    from VeraGridEngine.Devices.Events.emt_event import EmtEvent

    closed = next(v for v in case.fault.emt_model.mode_dict if v.name == "switch_closed_mode")
    for time, value in zip(times, (1.0, 0.0), strict=True):
        case.grid.add_emt_event(
            EmtEvent(device=case.fault, parameter=closed, time=time, value=value, group=group)
        )


def _record(options: dict[str, Any], case: EmtCase) -> list[str]:
    """The keys of the buses whose voltages are answered, in the order asked.

    With none asked it is every bus, the faulted one first: a plot of many buses starts with the
    first few.
    """
    fault = [options["fault_bus"]] if options["fault_bus"] is not None else []
    asked = list(dict.fromkeys(options["record_buses"] or [*fault, *case.keys.buses]))
    unknown = [key for key in asked if key not in case.keys.buses]
    if unknown:
        raise ElementValidationError(
            f"record_buses names {unknown[0]!r}, which is not a bus of the part of the case that "
            "is simulated"
        )
    return asked


def _phase_voltages(results: Any, bus: Any) -> Any:
    """The three phase voltages of a bus over time, per unit of the nominal peak."""
    variables = results.devices_vars_info[bus]
    phases = [next(v for v in variables if v.name.endswith(f"_{phase}")) for phase in "ABC"]
    return results.get_vars_data(phases) / PEAK


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Simulate the case from its steady state, through a fault if one is asked."""
    from VeraGridEngine.Devices.Events.emt_events_group import EmtEventsGroup
    from VeraGridEngine.enumerations import DynamicIntegrationMethod, EmtInitializationMethod
    from VeraGridEngine.Simulations.EMT.emt_driver import EmtSimulationDriver
    from VeraGridEngine.Simulations.EMT.emt_options import EmtOptions

    step = float(options["step"])
    steps = _steps(options)
    fault_bus = options["fault_bus"]
    fault_notes: list[str] = []
    span = (steps, steps)
    if fault_bus is not None:
        span = _fault_steps(options, steps, fault_notes)

    _exchange, document, _grid, _keys = state.require()
    elements = len(document.buses) + len(document.lines) + len(document.transformers)
    if steps * elements * _VALUES_PER_ELEMENT > _MOST_VALUES:
        raise ElementValidationError(
            f"{steps} steps of a case with {elements} buses and branches are more than the engine "
            "can keep in memory; end sooner or take a longer step"
        )
    try:
        case = build_emt_case(state, options, fault_bus)
    except NoPowerFlowError as exc:
        return Answer(method=_METHOD, converged=False, status=str(exc))
    recorded = _record(options, case)
    group = EmtEventsGroup(name="tensa_study")
    case.grid.add_emt_events_group(group)
    if fault_bus is not None:
        _add_events(case, group, (span[0] * step, span[1] * step))

    driver = EmtSimulationDriver(
        case.grid,
        EmtOptions(
            # Half a step short of the last one: the engine rounds the quotient of the two up.
            simulation_time=(steps - 0.5) * step,
            time_step=step,
            tolerance=1e-8,
            integration_method=DynamicIntegrationMethod.DaeBDF2,
            initialization_method=EmtInitializationMethod.Explicit,
        ),
        pf_results=case.power_flow,
    )
    try:
        with quiet():
            driver.run()
    except (ValueError, RuntimeError, ArithmeticError) as exc:
        return Answer(method=_METHOD, converged=False, status=f"VeraGrid stopped: {reason_of(exc)}")
    if driver.results is None:
        return Answer(method=_METHOD, converged=False, status="the run was cancelled")

    times = np.arange(steps + 1) * step
    lines: dict[str, Any] = {}
    solved = np.ones(steps + 1, dtype=bool)
    off = 0.0
    calm = min(span[0], round(1.0 / (case.grid.fBase * step))) + 1
    omega = 2.0 * math.pi * float(case.grid.fBase)
    places = {id(bus): i for i, bus in enumerate(case.grid.buses)}
    for key in recorded:
        bus = case.keys.buses[key]
        waves = _phase_voltages(driver.results, bus)
        solved &= np.all(np.isfinite(waves), axis=1)
        phasor = complex(case.power_flow.voltage[places[id(bus)]])
        for k, phase in enumerate("abc"):
            lines[f"{key}|{phase}"] = waves[:, k]
            turned = omega * times[:calm] - 2.0 * math.pi * k / 3.0
            expected = np.imag(phasor * np.exp(1j * turned))
            off = max(off, float(np.nanmax(np.abs(waves[:calm, k] - expected))))
    count = int(np.argmin(solved)) if not solved.all() else steps + 1
    final_t = float(times[count - 1]) if count else 0.0

    notes = [*case.notes, *fault_notes]
    notes.append(
        "A voltage of 1 pu is the nominal peak from phase to ground. Phase a starts at "
        "|V| sin(angle), with the magnitude and the angle of the power flow, and b and c follow by "
        "a third of a period each."
    )
    if fault_bus is not None:
        notes.append(
            f"The fault joins the three phases of {fault_bus} to ground through "
            f"{FAULT_OHMS_PU:g} pu; its breaker opens each phase at the first current zero after "
            "the clearing time."
        )
    summary = {"final_t": final_t}
    curves = {
        "voltage": {
            "x": times[:count].tolist(),
            "lines": {name: wave[:count].tolist() for name, wave in lines.items()},
        }
    }
    status = "solved"
    if not bool(driver.results.converged[0]) or count <= steps:
        errors = "; ".join(_logger_sentences(driver.logger, "error"))
        status = f"VeraGrid's solver stopped at {final_t:g} s" + (f": {errors}" if errors else "")
    elif off > _STEADY:
        status = (
            f"the run did not start from the steady state: a voltage stood {off:.2g} pu from the "
            "power flow's before anything acted; a smaller step may be needed"
        )
    return Answer(
        method=_METHOD,
        converged=status == "solved",
        status=status,
        summary=summary,
        curves=curves,
        notes=notes,
    )


__all__ = ["run"]
