"""The grid VeraGrid's electromagnetic-transient (EMT) engine works on, made from a case.

The engine wants more of a grid than a power flow does: a voltage shell on every bus, a
model of the waveforms on every device, sequence data for the three phases, and a solved
power flow whose phasors the waveforms start from. This module does that once for the two
studies that need it, ``emt`` and ``emt_eig``, and says in notes what was assumed.

Every voltage and current is per unit of the nominal peak of a phase, so a balanced phase
voltage swings between plus and minus its power-flow magnitude. VeraGrid works per unit
of the nominal rms value; :data:`PEAK` is the ratio.
"""

from __future__ import annotations

import cmath
import contextlib
import io
import math
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from tensa.core.errors import AndesAppError, ElementValidationError
from tensa.engines.case_doc import CaseDocument
from tensa.engines.veragrid.keymap import KeyMap

PEAK = math.sqrt(2.0)

FAULT_OHMS_PU = 1e-4
"""Resistance of the fault from each phase to ground, in per unit. The breaker has half of it
and the ground connection the other half: the engine has no fault of zero resistance."""

_CONNECTIONS = {
    "YNyn": ("grounded star", "grounded star"),
    "Dyn": ("delta", "grounded star"),
    "YNd": ("grounded star", "delta"),
    "Yy": ("star", "star"),
}


class NoPowerFlowError(AndesAppError):
    """The case has no steady state to start from."""


@dataclass
class EmtCase:
    """A grid ready for an EMT study, its keys and the power flow it starts from.

    ``sources`` counts the machines and current sources, each with an angle that turns.
    """

    grid: Any
    keys: KeyMap
    power_flow: Any
    fault: Any = None
    sources: int = 0
    notes: list[str] = field(default_factory=list)


def _named(keys: list[str], limit: int = 8) -> str:
    """Keys for a sentence, cut where a large case has many."""
    more = f" and {len(keys) - limit} more" if len(keys) > limit else ""
    return ", ".join(keys[:limit]) + more


def check_sequence_options(options: dict[str, Any]) -> None:
    """Refuse the sequence ratios the engine's phase models cannot take."""
    for name in ("line_x0_x1", "transformer_x0_x1", "machine_x0_x1"):
        if float(options[name]) <= 0.0:
            raise ElementValidationError(
                f"{name} must be above zero: an inductance of zero has no current to follow in time"
            )
    if abs(float(options["machine_x2_x1"]) - 1.0) > 1e-9:
        raise ElementValidationError(
            "machine_x2_x1 must be 1 here: VeraGrid's EMT machine is a voltage behind a resistance "
            "and an inductance that do not depend on the rotor's position, and such a machine has "
            "the same reactance to negative as to positive sequence"
        )


def _drop_what_is_out(grid: Any, keys: KeyMap) -> list[str]:
    """Take what is out of service, and the islands with no generator, off the grid.

    VeraGrid's EMT problem gives a line that is out of service its currents all the same,
    so such a device is removed and not only marked.
    """
    notes: list[str] = []
    out: list[str] = []
    near: dict[int, list[Any]] = defaultdict(list)
    for branch in keys.branches.values():
        if branch.active and branch.bus_from.active and branch.bus_to.active:
            near[id(branch.bus_from)].append(branch.bus_to)
            near[id(branch.bus_to)].append(branch.bus_from)
    waiting = [g.bus for g in keys.generators.values() if g.active and g.bus.active]
    fed: set[int] = set()
    while waiting:
        bus = waiting.pop()
        if id(bus) not in fed:
            fed.add(id(bus))
            waiting.extend(near[id(bus)])
    dead = [key for key, bus in keys.buses.items() if id(bus) not in fed]
    for key, branch in list(keys.branches.items()):
        if not branch.active or id(branch.bus_from) not in fed or id(branch.bus_to) not in fed:
            grid.delete_branch(keys.branches.pop(key))
            out.append(key)
    for devices in (keys.generators, keys.loads, keys.shunts):
        for key, device in list(devices.items()):
            if not device.active or id(device.bus) not in fed:
                grid.delete_injection_device(devices.pop(key))
                out.append(key)
    for key in dead:
        grid.delete_bus(keys.buses.pop(key), delete_associated=True)
    if not keys.buses:
        raise ElementValidationError("no generator is in service, so there is nothing to simulate")
    if out:
        notes.append(f"Left out because it is out of service or has no generator: {_named(out)}.")
    if dead:
        notes.append(f"Buses with no generator in their island are left out: {_named(dead)}.")
    return notes


def _sequence_data(
    grid: Any, keys: KeyMap, document: CaseDocument, options: dict[str, Any]
) -> None:
    """Put the impedances of the case and the requested ratios on lines and machines."""
    from VeraGridEngine.enumerations import ShuntConnectionType

    transformers = {id(device) for device in grid.transformers2w}
    for key, branch in keys.branches.items():
        if float(branch.X) <= 0.0:
            raise ElementValidationError(
                f"branch {key} has a series reactance of {float(branch.X):g} pu: its model in time "
                "is a resistance and an inductance, which needs a reactance above zero"
            )
        if id(branch) in transformers:
            continue
        branch.R0 = float(branch.R) * float(options["line_r0_r1"])
        branch.X0 = float(branch.X) * float(options["line_x0_x1"])
        branch.B0 = float(branch.B) * float(options["line_b0_b1"])
        branch.fill_3_phase_from_sequence()
    records = {record.key: record for record in document.generators}
    for key, generator in keys.generators.items():
        record = records[key]
        if not record.x_subtransient_pu or not record.mbase_mva:
            raise ElementValidationError(
                f"generator {key} has no subtransient reactance or MVA base, which its voltage "
                "source in an electromagnetic study stands behind"
            )
        scale = float(grid.Sbase) / float(record.mbase_mva)
        generator.R1 = generator.R2 = generator.R0 = float(record.r_source_pu or 0.0) * scale
        generator.X1 = generator.X2 = float(record.x_subtransient_pu) * scale
        generator.X0 = generator.X1 * float(options["machine_x0_x1"])
        generator.conn = ShuntConnectionType.GroundedStar


def _charging_to_shunts(grid: Any, keys: KeyMap) -> None:
    """Move the charging of the transformers to shunts at their two buses.

    The two circuits are the same one, so the power flow does not change; the engine's
    transformer in time has a series branch alone.
    """
    import VeraGridEngine as vg

    transformers = {id(device) for device in grid.transformers2w}
    for key, transformer in keys.branches.items():
        if id(transformer) not in transformers or not (transformer.B or transformer.G):
            continue
        tap_f, tap_t = _taps(transformer)
        for bus, tap in ((transformer.bus_from, tap_f), (transformer.bus_to, tap_t)):
            half = float(grid.Sbase) / (2.0 * tap * tap)
            name = f"tensa_charging_{key}"
            shunt = vg.Shunt(name=name, G=transformer.G * half, B=transformer.B * half)
            grid.add_shunt(bus, shunt)
        transformer.G = transformer.B = 0.0


def _split_feeding_devices(grid: Any, keys: KeyMap) -> list[Any]:
    """Give each load or shunt that feeds active power a second device for that part.

    VeraGrid's constant-impedance equivalent takes a negative active power for none. As a
    negative resistance it would make a lightly damped network ring by itself, so this part
    becomes a source of the current it feeds (``_attach_sources``).
    """
    import VeraGridEngine as vg

    parts: list[Any] = []
    for key, load in keys.loads.items():
        if load.P + load.Ir + load.G < 0.0:
            name = f"tensa_feeding_{key}"
            part = vg.Load(name=name, P=load.P, Q=0.0, Ir=load.Ir, G=load.G)
            grid.add_load(load.bus, part)
            load.P = load.Ir = load.G = 0.0
            parts.append(part)
    for key, shunt in keys.shunts.items():
        if shunt.G < 0.0:
            part = vg.Shunt(name=f"tensa_feeding_{key}", G=shunt.G, B=0.0)
            grid.add_shunt(shunt.bus, part)
            shunt.G = 0.0
            parts.append(part)
    return parts


def _attach_sources(grid: Any, parts: list[Any], power_flow: Any) -> None:
    """The engine's sinusoidal current source, at the phasor each part feeds."""
    from VeraGridEngine.enumerations import EmtImpedanceEquivalent
    from VeraGridEngine.Simulations.EMT.injection_operating_point import (
        get_balanced_device_power_pu,
    )
    from VeraGridEngine.Templates.Emt.sources.balanced_source_emt_template import (
        get_balanced_3ph_current_source_emt_template,
    )
    from VeraGridEngine.Utils.Symbolic.templates_common_functions import set_emt_model

    places = {bus: index for index, bus in enumerate(grid.buses)}
    for part in parts:
        voltage = complex(power_flow.voltage[places[part.bus]])
        fed = get_balanced_device_power_pu(
            grid=grid,
            power_flow_results=power_flow,
            injection=part,
            bus_dict=places,
            generator_index=-1,
            battery_index=-1,
        )
        current = (complex(fed) / voltage).conjugate()
        block = get_balanced_3ph_current_source_emt_template(
            grid.var_factory,
            amplitude_value=PEAK * abs(current),
            frequency_hz=float(grid.fBase),
            phase_a_deg=math.degrees(cmath.phase(current)),
            name=part.name,
        ).block
        # The template leaves out how fast its angle turns at the start.
        block.diff_init_eqs = {block.diff_vars[0]: block.state_eqs[0]}
        part.emt_equivalent = EmtImpedanceEquivalent.Template
        set_emt_model(part, block, grid.var_factory)


def _taps(transformer: Any) -> tuple[float, float]:
    """The voltage ratios at the two ends, off-nominal tap and rated voltages together."""
    virtual_f, virtual_t = transformer.get_virtual_taps()
    return float(transformer.tap_module) * float(virtual_f), float(virtual_t)


def _check_earth(grid: Any, keys: KeyMap, options: dict[str, Any]) -> None:
    """Refuse a part of the network whose voltage to ground nothing sets.

    A delta or an ungrounded star passes no zero-sequence current. A part cut off by such
    windings with no machine, load, shunt or charged line has no path to ground, and the
    engine's equations for it have no single solution.
    """
    parent = {id(bus): id(bus) for bus in grid.buses}

    def root(bus: Any) -> int:
        found = id(bus)
        while parent[found] != found:
            parent[found] = parent[parent[found]]
            found = parent[found]
        return found

    grounded: list[Any] = [g.bus for g in keys.generators.values()]
    grounded += [d.bus for d in keys.loads.values() if any((d.P, d.Q, d.Ir, d.Ii, d.G, d.B))]
    grounded += [d.bus for d in grid.get_shunts() if d.G or d.B]
    ends = _CONNECTIONS[str(options["transformer_connection"])]
    transformers = {id(device) for device in grid.transformers2w}
    for branch in keys.branches.values():
        if id(branch) not in transformers:
            parent[root(branch.bus_from)] = root(branch.bus_to)
            if branch.B0 > 0.0:
                grounded.append(branch.bus_from)
        elif ends == ("grounded star", "grounded star"):
            parent[root(branch.bus_from)] = root(branch.bus_to)
        elif "delta" in ends:
            grounded.append(branch.bus_to if ends[0] == "delta" else branch.bus_from)
    earthed = {root(bus) for bus in grounded}
    for key, bus in keys.buses.items():
        if root(bus) not in earthed:
            raise ElementValidationError(
                f"bus {key} has no path to ground with every transformer connected "
                f"{options['transformer_connection']}: nothing sets the voltage of its three "
                "phases to ground together, so the study has no single answer"
            )


def transformer_block(
    factory: Any,
    *,
    name: str,
    connection: str,
    omega: float,
    r1: float,
    x1: float,
    r0: float,
    x0: float,
    tap_f: float,
    tap_t: float,
    shift: float,
) -> Any:
    """A two-winding transformer in time, written in VeraGrid's block language.

    VeraGrid has a transformer with series R and X and a tap (its
    ``get_series_transformer_emt_template``), and this is the same circuit, with the
    same states, for grounded stars with X0 = X1. What it adds is what a case can ask for:
    a zero-sequence impedance of its own, which a delta turns into a path to ground on the
    other side and an ungrounded star opens, and a phase shift. The 30 degrees of a
    star-delta pair are not there, as they are not in the case.

    ``i`` are the phase currents into the from side. Their positive and negative sequence
    parts follow ``v_f - m e^(j shift) v_t`` through m^2 Z1, with ``m = tap_f / tap_t``
    and Z referred to the to side's rated voltage; the mean of the three is the zero sequence.
    """
    from VeraGridEngine.enumerations import VarPowerFlowReferenceType as Reference
    from VeraGridEngine.Utils.Symbolic.block import Block

    phases = "ABC"
    ratio = tap_f / tap_t
    square = tap_f * tap_f
    v_f = [factory.add_var(f"vf_{p}", reference=getattr(Reference, f"vf_{p}")) for p in phases]
    v_t = [factory.add_var(f"vt_{p}", reference=getattr(Reference, f"vt_{p}")) for p in phases]
    i_f = [factory.add_var(f"if_{p}", reference=getattr(Reference, f"if_{p}")) for p in phases]
    i_t = [factory.add_var(f"it_{p}", reference=getattr(Reference, f"it_{p}")) for p in phases]

    def turned(x: list[Any], angle: float) -> list[Any]:
        """The positive sequence of ``x`` moved ahead by ``angle``, the negative one back."""
        if angle == 0.0:
            return list(x)
        cosine, sine = math.cos(angle), math.sin(angle) / math.sqrt(3.0)
        mean = (x[0] + x[1] + x[2]) / 3.0
        return [
            mean + cosine * (x[k] - mean) + sine * (x[(k + 2) % 3] - x[(k + 1) % 3])
            for k in range(3)
        ]

    ends = _CONNECTIONS[connection]
    through = ends == ("grounded star", "grounded star")
    far = turned(v_t, shift)
    drive = [v_f[k] - ratio * far[k] for k in range(3)]
    drive_0 = (drive[0] + drive[1] + drive[2]) / 3.0
    states = [factory.add_var(f"i_ser_{p}") for p in (phases if through else phases[:2])]
    zero: Any = 0.0
    if through:
        current = list(states)
        mean = (states[0] + states[1] + states[2]) / 3.0
        slopes = [
            omega / (square * x1) * (drive[k] - drive_0 - square * r1 * (states[k] - mean))
            + omega / (square * x0) * (drive_0 - square * r0 * mean)
            for k in range(3)
        ]
    else:
        current = [states[0], states[1], -states[0] - states[1]]
        slopes = [
            omega / (square * x1) * (drive[k] - drive_0 - square * r1 * states[k])
            for k in range(2)
        ]
        if "delta" in ends:
            zero = factory.add_var("i_zero")
            earthed, scale = (v_f, square) if ends[1] == "delta" else (v_t, tap_t * tap_t)
            voltage_0 = (earthed[0] + earthed[1] + earthed[2]) / 3.0
            states.append(zero)
            slopes.append(omega / (scale * x0) * (voltage_0 - scale * r0 * zero))
    back = turned(current, -shift)
    at_f = zero if ends[1] == "delta" else 0.0
    at_t = zero if ends[0] == "delta" else 0.0

    block = Block(
        state_vars=states,
        state_eqs=slopes,
        algebraic_vars=[*i_f, *i_t],
        algebraic_eqs=[
            *(i_f[k] - current[k] - at_f for k in range(3)),
            *(i_t[k] + ratio * back[k] - at_t for k in range(3)),
        ],
        in_vars=[*v_f, *v_t],
        out_vars=[*i_f, *i_t],
    )
    block.name = name
    block.diff_vars = [factory.add_diff_var(f"d_{s.name}", base_var=s) for s in states]
    block.external_mapping = {
        **{getattr(Reference, f"{end}_N"): None for end in ("vf", "vt", "if", "it")},
        **{variable.ref: variable for variable in (*v_f, *v_t, *i_f, *i_t)},
    }
    block.init_eqs = {
        state: (i_f[k] if k < (3 if through else 2) else factory.add_const(0.0))
        for k, state in enumerate(states)
    }
    block.diff_init_eqs = dict(zip(block.diff_vars, slopes, strict=True))
    return block


def _attach_models(grid: Any, keys: KeyMap, options: dict[str, Any]) -> None:
    """Give every device its model in time."""
    from VeraGridEngine.enumerations import EmtImpedanceEquivalent
    from VeraGridEngine.Templates.bus_templates import get_bus_emt_template
    from VeraGridEngine.Templates.Emt.line.pi_line_emt_template import get_pi_line_emt_template
    from VeraGridEngine.Templates.Emt.synchronous_machines import (
        thevenin_equivalent_emt_generator_template as machines,
    )
    from VeraGridEngine.Utils.Symbolic.templates_common_functions import set_emt_model

    factory = grid.var_factory
    for bus in grid.buses:
        shell = get_bus_emt_template(grid, bus)
        if shell is not None:
            set_emt_model(bus, shell.block if hasattr(shell, "block") else shell, factory)
    transformers = {id(device) for device in grid.transformers2w}
    for key, branch in keys.branches.items():
        if id(branch) not in transformers:
            set_emt_model(branch, get_pi_line_emt_template(factory).block, factory)
            continue
        tap_f, tap_t = _taps(branch)
        block = transformer_block(
            factory,
            name=f"transformer {key}",
            connection=str(options["transformer_connection"]),
            omega=2.0 * math.pi * float(grid.fBase),
            r1=float(branch.R),
            x1=float(branch.X),
            r0=float(branch.R),
            x0=float(branch.X) * float(options["transformer_x0_x1"]),
            tap_f=tap_f,
            tap_t=tap_t,
            shift=float(branch.tap_phase),
        )
        set_emt_model(branch, block, factory)
    for generator in keys.generators.values():
        machine = machines.get_generator_thevenin_rl_emt_template_with_ref(factory)
        set_emt_model(generator, machine.block, factory)
    for device in (*grid.get_loads(), *grid.get_shunts()):
        device.emt_equivalent = EmtImpedanceEquivalent.ConstantZParallel


def _add_fault_point(grid: Any, bus: Any) -> Any:
    """An open breaker from the faulted bus to a point of its own, before the power flow.

    The breaker is on the grid when the power flow is solved, open, so that the results
    have a row for it.
    """
    import VeraGridEngine as vg
    from VeraGridEngine.Devices.Branches.switch import Switch

    point = vg.Bus(name="tensa_fault", code="tensa_fault", Vnom=bus.Vnom)
    grid.add_bus(point)
    breaker = Switch(bus_from=bus, bus_to=point, name="tensa_fault", active=False)
    grid.add_switch(breaker)
    return breaker


def _earth_fault_point(grid: Any, breaker: Any) -> None:
    """Give the fault breaker the engine's switch model and its far side a path to ground."""
    import VeraGridEngine as vg
    from VeraGridEngine.enumerations import EmtImpedanceEquivalent
    from VeraGridEngine.Templates.Emt.common.switch_emt_template import get_switch_emt_template
    from VeraGridEngine.Utils.Symbolic.templates_common_functions import set_emt_model

    breaker.active = True
    template = get_switch_emt_template(
        grid.var_factory,
        name="tensa_fault",
        seed_from_pf_active=False,
        initial_closed=False,
        manual_closed_conductance=2.0 / FAULT_OHMS_PU,
        open_conductance=1e-8,
        algebraic_branch=True,
        zero_current_opening=True,
        zero_current_threshold=1e-3,
    )
    set_emt_model(breaker, template.block, grid.var_factory)
    earth = vg.Shunt(name="tensa_fault", G=2.0 / FAULT_OHMS_PU * float(grid.Sbase))
    grid.add_shunt(breaker.bus_to, earth)
    earth.emt_equivalent = EmtImpedanceEquivalent.ConstantZParallel


def build_emt_case(state: Any, options: dict[str, Any], fault_bus: str | None = None) -> EmtCase:
    """A fresh grid with an EMT model on every device and the power flow it starts from."""
    import VeraGridEngine as vg

    check_sequence_options(options)
    _exchange, document, _grid, _keys = state.require()
    grid, keys = state.fresh_grid()
    notes = _drop_what_is_out(grid, keys)
    _sequence_data(grid, keys, document, options)
    _charging_to_shunts(grid, keys)
    feeding = _split_feeding_devices(grid, keys)
    _check_earth(grid, keys, options)
    fault = None
    if fault_bus is not None:
        if fault_bus not in keys.buses:
            raise ElementValidationError(
                f"bus {fault_bus!r} is not in the part of the case that is simulated"
            )
        fault = _add_fault_point(grid, keys.buses[fault_bus])
    _attach_models(grid, keys, options)
    solved = vg.power_flow(grid, vg.PowerFlowOptions(tolerance=1e-10))
    if not solved.converged:
        raise NoPowerFlowError(
            "VeraGrid's power flow did not converge, so the waveforms have nothing to start from"
        )
    _attach_sources(grid, feeding, solved)
    if fault is not None:
        _earth_fault_point(grid, fault)
    notes.append(
        "A generator is a voltage behind its subtransient reactance at a constant speed; the "
        "case's machine, exciter, governor and other dynamic models take no part."
    )
    notes.append(
        "A load is the resistance and the inductance or capacitance, in parallel, that draw its "
        "power at the voltage of the power flow."
    )
    if feeding:
        notes.append(
            "A load or shunt that feeds active power is a source of the current it feeds in the "
            "power flow, which stays the same through a fault."
        )
    if grid.transformers2w:
        notes.append(
            f"Every transformer is connected {options['transformer_connection']}, without the 30 "
            "degrees a star and a delta would add, which the case does not have either."
        )
    return EmtCase(
        grid=grid,
        keys=keys,
        power_flow=solved,
        fault=fault,
        sources=len(keys.generators) + len(feeding),
        notes=notes,
    )


@contextlib.contextmanager
def quiet() -> Iterator[None]:
    """Keep what VeraGrid's EMT solver prints out of the worker's output."""
    with contextlib.redirect_stdout(io.StringIO()):
        yield


__all__ = [
    "FAULT_OHMS_PU",
    "PEAK",
    "EmtCase",
    "NoPowerFlowError",
    "build_emt_case",
    "check_sequence_options",
    "quiet",
    "transformer_block",
]
