"""Which generators of a case hold a voltage, and which meet the balance of a reference bus.

The type of the bus says whether a voltage is held there, and the set points of its units say
at what. Every engine that solves a power flow takes the answer from here, so that a unit does
the same in all of them.

At a reference bus some unit gives what the network needs. That is each unit the case gives no
output for. Where every unit there has one, they share the difference.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from tensa.engines.case_doc import CaseDocument, GeneratorRecord
from tensa.engines.keys import named


@dataclass
class Holding:
    """The voltage each unit that holds one holds, in per unit, and what a person is told."""

    volts: dict[str, float] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    #: The units that meet the balance of a reference bus. The others there give their output.
    balance: set[str] = field(default_factory=set)

    def meeting(self, running: Iterable[str]) -> list[str]:
        """Those of the units that run on one reference bus that share the difference. Where a
        study took the ones of the case out, it is the units that hold the voltage, or all."""
        there = list(running)
        for group in (self.balance, self.volts):
            if found := [key for key in there if key in group]:
                return found
        return there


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
        if kind[number] == "ref":
            holds = [unit for unit in units if unit.key in found.volts]
            led = any(unit.in_service and unit.p_mw is None for unit in holds)
            found.balance.update(unit.key for unit in holds if unit.p_mw is None or not led)
    if idle:
        found.notes.append(
            f"{named(idle)}: the case has the bus as one whose voltage no unit holds (type pq), so "
            "each gives its stated reactive power and its voltage set point is not used"
        )
    if assumed:
        found.notes.append(f"{named(assumed)}: no voltage set point is given, and 1 pu is taken")
    return found


def fixed_beside(document: CaseDocument) -> dict[str, float]:
    """The reactive power, in MVAr, of each unit that holds no voltage beside one that does.

    A RAW file has one voltage for a bus and no word for such a unit. It has the two reactive
    limits, and with both at the set value the unit gives that and no other.
    """
    held = holding(document).volts
    buses = {unit.bus for unit in document.generators if unit.in_service and unit.key in held}
    return {
        unit.key: unit.q_mvar or 0.0
        for unit in document.generators
        if unit.in_service and unit.key not in held and unit.bus in buses
    }


def _is_fixed(unit: GeneratorRecord) -> bool:
    return unit.q_min_mvar is not None and unit.q_min_mvar == unit.q_max_mvar == (unit.q_mvar or 0.0)


def without_fixed_set_points(document: CaseDocument) -> CaseDocument:
    """``document`` as a file that says it as :func:`fixed_beside` does: a unit whose two reactive
    limits are its set value holds no voltage where another on its bus can."""
    able = {
        unit.bus
        for unit in document.generators
        if unit.in_service and unit.v_set_pu is not None and not _is_fixed(unit)
    }
    units = [
        unit.model_copy(update={"v_set_pu": None}) if _is_fixed(unit) and unit.bus in able else unit
        for unit in document.generators
    ]
    return document.model_copy(update={"generators": units})


__all__ = ["Holding", "fixed_beside", "holding", "without_fixed_set_points"]
