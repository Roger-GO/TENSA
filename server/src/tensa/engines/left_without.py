"""What a generating unit does in a run that leaves its dynamic models out.

A case can have a dynamic model an engine has no equations for, and a run can be told to go
without it (``leave_out_unsupported``). Where the models of a whole unit go, something has to
stand at its bus, and it is the same in every engine: a source of the active and reactive power
the unit gives in the power flow. Constant power alone has no solution near a fault, where the
current it takes grows without end as the voltage falls. So below ``KEEPS_DOWN_TO`` of the voltage
the run starts from the source is the admittance that gives that power there, and its current
goes to nothing with the voltage. Programs treat the constant power of a load in this way for
the same reason.

A unit the case itself gives no dynamic model is another matter. ANDES holds its voltage, as a
strong network behind it would, and Sienna and VeraGrid refuse it (``needs.py``).

A source of power follows whatever frequency there is. A part of the network in which no unit
keeps a model has nothing to set one, so it cannot be simulated.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Final

from tensa.engines.case_doc import CaseDocument, GeneratorRecord
from tensa.engines.distributed_slack import islands
from tensa.engines.keys import named
from tensa.engines.unit_models import standing

#: The part of its first voltage down to which a unit without its models gives constant power.
KEEPS_DOWN_TO: Final = 0.7

_GIVES: Final = (
    "the active and reactive power it starts from, and once its voltage is below "
    f"{KEEPS_DOWN_TO:g} of what it was at the start, less by the square of the voltage"
)

#: The rule as a person reads it before a run, in the words of every engine.
RULE: Final = f"A generator left without a model gives {_GIVES}."


def part_given(voltage: Any, start: float, least: Any = min) -> Any:
    """The part of its first power a unit without its models gives at ``voltage``.

    ``least`` is the smaller of two, for a voltage that is a symbol or an array.
    """
    return least(1.0, (voltage / (KEEPS_DOWN_TO * start)) ** 2)


def slope_of_part(voltage: float, start: float) -> float:
    """How fast :func:`part_given` changes with the voltage."""
    kept = KEEPS_DOWN_TO * start
    return 2.0 * voltage / kept**2 if voltage < kept else 0.0


def units_left_without(
    document: CaseDocument, lacking: Iterable[Mapping[str, str]]
) -> list[GeneratorRecord]:
    """The units in service whose models are all among ``lacking``, the rows of what an engine
    does not have of a case (``lacking.py``). A unit that keeps its machine is none of them."""
    gone: dict[tuple[str, str], set[str]] = {}
    for row in lacking:
        gone.setdefault((str(row["bus"]), str(row["id"])), set()).add(str(row["model"]))
    models = standing(document)
    return [
        unit
        for unit in document.generators
        if unit.in_service
        and (without := gone.get((str(unit.bus), str(unit.id).strip()))) is not None
        and all(model.kind in without for model in models.get(unit.key, []))
    ]


def without_a_frequency(
    document: CaseDocument, left: Iterable[GeneratorRecord], *, reference_holds: bool
) -> list[int]:
    """The buses of the units ``left`` without a model in a part of the network where no other
    unit has one.

    With ``reference_holds`` a unit the case gives no model sets the frequency as well where it
    stands at the reference bus, as it does in ANDES, which holds the angle there.
    """
    gone = {unit.key: unit for unit in left}
    if not gone:
        return []
    part, models = islands(document), standing(document)
    reference = {bus.number for bus in document.buses if bus.type == "ref"}
    driven = {
        part.get(unit.bus)
        for unit in document.generators
        if unit.in_service
        and unit.key not in gone
        and (unit.key in models or (reference_holds and unit.bus in reference))
    }
    return sorted({unit.bus for unit in gone.values() if part.get(unit.bus) not in driven})


def said_of_units(units: Iterable[GeneratorRecord]) -> list[str]:
    """What a run says of the units it leaves without a model, as no sentence or one."""
    names = [f"{unit.name} ({unit.key})" if unit.name else unit.key for unit in units]
    if not names:
        return []
    return [f"Without a dynamic model in this run: {named(names)}. Each gives {_GIVES}."]


__all__ = [
    "KEEPS_DOWN_TO",
    "RULE",
    "part_given",
    "said_of_units",
    "slope_of_part",
    "units_left_without",
    "without_a_frequency",
]
