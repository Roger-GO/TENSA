"""The negative and zero sequence of a VeraGrid grid, from the ratios a study asks for.

VeraGrid holds them on every device and reads none of them from a PSS/E file, so what is
not set here stays at the constants VeraGrid gives a new device.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import CaseDocument
from tensa.engines.veragrid.keymap import KeyMap
from tensa.engines.zero_sequence import OPEN_PU, named, unearthed_parts, without_reactance

#: How VeraGrid has the loads in a fault. Its voltages and currents are those before the fault with
#: V / (Zth + Zf) at the bus put on top, and Zth has the machines, the branches and the shunts. That
#: is the exact answer of the network where each load is a source of the current it drew before.
LOADS_IN_A_FAULT = (
    "Each load goes on drawing the current it drew before the fault, so the loads are not in the "
    "impedance the fault sees. With loads as impedances, as a time-domain run has them unless it is "
    "asked otherwise, the current differs by what they stop drawing as the voltage falls."
)
NOTHING_FEEDS = "A bus that no machine in service feeds has no fault current to give."

# The impedance of a machine that has none to give: VeraGrid divides by it.
_OPEN_MACHINE_PU = 1.0e20


def set_branches(document: CaseDocument, keys: KeyMap, options: dict[str, Any]) -> None:
    """The three sequences of lines and transformers, and the transformers' connection."""
    from VeraGridEngine.enumerations import WindingType

    star, delta, open_star = (
        WindingType.GroundedStar, WindingType.Delta, WindingType.FloatingStar,
    )
    connection = {
        "YNyn": (star, star),
        "Dyn": (delta, star),
        "YNd": (star, delta),
        "Yy": (open_star, open_star),
    }[str(options["transformer_connection"])]
    lines = {line.key for line in document.lines}
    for key, branch in keys.branches.items():
        branch.R2, branch.X2, branch.B2 = float(branch.R), float(branch.X), float(branch.B)
        # A line between two nominal voltages is a transformer in VeraGrid and stays a line.
        if key in lines:
            branch.R0 = float(branch.R) * options["line_r0_r1"]
            branch.X0 = float(branch.X) * options["line_x0_x1"]
            branch.B0 = float(branch.B) * options["line_b0_b1"]
        else:
            branch.R0 = float(branch.R) * options["transformer_x0_x1"]
            branch.X0 = float(branch.X) * options["transformer_x0_x1"]
            branch.B0 = 0.0
        if hasattr(branch, "conn_f"):
            branch.conn_f, branch.conn_t = (star, star) if key in lines else connection


def set_machines(
    document: CaseDocument, keys: KeyMap, options: dict[str, Any] | None, base_mva: float
) -> None:
    """The three sequences of the machines, on the system base.

    A unit without a reactance is open in all three. Without ``options`` only the positive
    sequence is asked for.
    """
    without = set(without_reactance(document))
    records = {record.key: record for record in document.generators}
    for key, unit in keys.generators.items():
        record = records[key]
        if not unit.active:
            continue
        if key in without:
            unit.R1 = unit.R2 = unit.R0 = 0.0
            unit.X1 = unit.X2 = unit.X0 = _OPEN_MACHINE_PU
            continue
        # The case has them on the machine's base, VeraGrid on the system's.
        scale = base_mva / float(record.mbase_mva or base_mva)
        unit.R1 = float(record.r_source_pu or 0.0) * scale
        unit.X1 = float(record.x_subtransient_pu or 0.0) * scale
        if options is None:
            continue
        unit.R2 = unit.R0 = unit.R1
        unit.X2 = unit.X1 * options["machine_x2_x1"]
        unit.X0 = unit.X1 * options["machine_x0_x1"]
        for name in ("X2", "X0"):
            if getattr(unit, name) == 0.0 and unit.R1 == 0.0:
                raise ElementValidationError(
                    f"machine_{name.lower()}_x1 must be above 0: {key} has no resistance, so it "
                    "would have no impedance at all in that sequence"
                )


def no_fault_current(document: CaseDocument) -> list[str]:
    """The note on the units ``set_machines`` leaves open."""
    without = without_reactance(document)
    return [f"No subtransient reactance, so no fault current: {named(without)}."] if without else []


@contextmanager
def unturned_zero_sequence() -> Iterator[None]:
    """Keep VeraGrid's fault study from turning the zero sequence by a phase shifter.

    A shifter makes its angle from the voltages between phases, which have no zero sequence.
    """
    from VeraGridEngine.Simulations.ShortCircuitStudies.NumericalMethods import (
        short_circuit_sequences as faults,
    )

    build = faults.compute_admittances_seq

    def unturned(**given: Any) -> Any:
        if given["seq"] == 0:
            given["tap_angle"] = np.zeros_like(given["tap_angle"])
        return build(**given)

    faults.compute_admittances_seq = unturned
    try:
        yield
    finally:
        faults.compute_admittances_seq = build


def weak_earth(
    grid: Any,
    keys: KeyMap,
    document: CaseDocument,
    connection: str,
    *,
    path_pu: float = OPEN_PU,
    power_loads: bool = True,
) -> list[str]:
    """Give a part of the network whose voltage to ground nothing sets a path to ground.

    A delta or an ungrounded star passes no zero sequence. Where they cut off a part with
    no machine, load, shunt or charged line, the voltage its three phases have to ground
    together is free and the equations have no single solution. The path is so weak that it
    carries nothing. The keys of the buses of such parts are returned. Without ``power_loads`` a load of constant power or current is no path.
    """
    import VeraGridEngine as vg

    drawing = ("P", "Q", "Ir", "Ii", "G", "B") if power_loads else ("G", "B")
    grounded = {id(d.bus) for d in keys.loads.values() if any(getattr(d, n) for n in drawing)}
    grounded |= {id(d.bus) for d in grid.get_shunts() if d.G or d.B}
    grounded |= {id(d.bus_from) for d in grid.lines if d.B0 > 0.0}
    names = {bus.number: bus.key for bus in document.buses}
    floating: list[str] = []
    for part in unearthed_parts(document, connection):
        buses = [names[number] for number in part if names[number] in keys.buses]
        if buses and not any(id(keys.buses[key]) in grounded for key in buses):
            path = vg.Shunt(name=f"tensa_earth_{buses[0]}", G=float(grid.Sbase) / path_pu)
            grid.add_shunt(keys.buses[buses[0]], path)
            floating.extend(buses)
    return floating


def weak_earth_note(floating: list[str], path_pu: float = OPEN_PU) -> list[str]:
    """The note on the buses ``weak_earth`` gave a path."""
    if not floating:
        return []
    return [
        f"Nothing but a path of {path_pu:g} pu, which carries no current, holds the three phases "
        f"of these buses to ground together: {named(floating)}."
    ]


def add_companions(grid: Any, buses: list[Any]) -> None:
    """Give each bus that is an island of its own a second one."""
    joined = {
        id(bus)
        for branch in grid.get_branches()
        if branch.active
        for bus in (branch.bus_from, branch.bus_to)
    }
    for bus in buses:
        if id(bus) not in joined:
            add_companion(grid, bus)


def add_companion(grid: Any, bus: Any) -> None:
    """Give a bus a second one, on the end of a branch that nothing leaves.

    VeraGrid answers no current at all for an island of one bus. The companion changes neither
    the voltage nor an impedance.
    """
    import VeraGridEngine as vg

    other = grid.add_bus(vg.Bus(name=f"{bus.name} companion", Vnom=float(bus.Vnom)))
    grid.add_line(
        vg.Line(bus_from=bus, bus_to=other, name=other.name, r=0.0, x=1.0, b=0.0,
                r0=0.0, x0=1.0, b0=0.0, r2=0.0, x2=1.0, b2=0.0, rate=0.0)
    )


__all__ = [
    "LOADS_IN_A_FAULT", "NOTHING_FEEDS", "add_companion", "add_companions", "no_fault_current",
    "set_branches", "set_machines", "unturned_zero_sequence", "weak_earth", "weak_earth_note",
]
