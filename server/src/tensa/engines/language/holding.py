"""Which generators of a case hold a voltage, and which give the reactive power they are set to.

The type of the bus says whether a voltage is held there, and the set points of its units say
at what. Every engine that solves a power flow takes the answer from here, so that a unit does
the same in all of them.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from tensa.engines.case_doc import CaseDocument, GeneratorRecord
from tensa.engines.keys import named


@dataclass
class Holding:
    """The voltage each unit that holds one holds, in per unit, and what a person is told."""

    volts: dict[str, float] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


def holding(document: CaseDocument) -> Holding:
    """The units that hold a voltage, by key. Any other gives its stated reactive power.

    A unit without a set point stands back for one beside it that has one; where no unit of a
    held bus has any, the first takes 1 pu. A bus has one voltage, so units set to different
    ones all hold what the first of them is set to.
    """
    at: dict[int, list[GeneratorRecord]] = {}
    for unit in document.generators:
        at.setdefault(unit.bus, []).append(unit)
    kind = {bus.number: bus.type for bus in document.buses}
    found = Holding()
    idle: list[str] = []
    assumed: list[str] = []
    for number, units in at.items():
        stated = [unit for unit in units if unit.v_set_pu is not None]
        if kind.get(number) not in ("pv", "ref"):
            idle += [unit.key for unit in stated if unit.in_service]
            continue
        running = [unit for unit in stated if unit.in_service]
        if not running:
            # Nobody that runs is set to a voltage: the first unit without one takes it on.
            free = [unit for unit in units if unit.v_set_pu is None]
            for unit in sorted(free, key=lambda unit: not unit.in_service)[:1]:
                found.volts[unit.key] = 1.0
                assumed += [unit.key] if unit.in_service else []
        volts = [(unit.key, float(unit.v_set_pu or 0.0)) for unit in running]
        for unit in stated:
            found.volts[unit.key] = volts[0][1] if unit.in_service else float(unit.v_set_pu or 0.0)
        for key, value in volts[1:]:
            if value != volts[0][1]:
                found.notes.append(
                    f"{key} is set to {value:g} pu and {volts[0][0]} on the same bus to "
                    f"{volts[0][1]:g} pu: the bus is held at {volts[0][1]:g} pu"
                )
    if idle:
        found.notes.append(
            f"{named(idle)}: the case has the bus as one whose voltage no unit holds (type pq), so "
            "each gives its stated reactive power and its voltage set point is not used"
        )
    if assumed:
        found.notes.append(f"{named(assumed)}: no voltage set point is given, and 1 pu is taken")
    return found


__all__ = ["Holding", "holding"]
