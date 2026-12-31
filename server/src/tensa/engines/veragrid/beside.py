"""What VeraGrid needs beside each dynamic model of a unit, and which kinds it takes for it.

VeraGrid takes the dynamic models of a unit together or not at all, and its reader says no more of
a unit that is not complete than that something is missing. The rules here are those its reader
puts a unit together by (``dyr_to_veragrid.py`` of release 7.0.4), by the role of each model.
``incomplete_units`` applies them to a case. It starts no engine, so what tells a person
beforehand what a case lacks (``engines/needs.py``) and what refuses the study read the same
table. ``tests/unit/test_veragrid_beside.py`` holds the table to VeraGrid itself: every unit with
one of its models taken away is refused by both or by neither, and so is every value the table
says it does not take.

VeraGrid also takes only some values of the flags and constants of a converter and its controls
(``VALUES``). No value of the case is changed for it. A constant that is in no equation goes as 0,
and a REECB1 with a value VeraGrid does not take is run as the REECA1 that does the same
(``stand_ins.py``); ``taken_as`` says which these are. What is left is refused, with the name of
the parameter, what it has and what VeraGrid takes. The values are read off the records VeraGrid
is given, so a parameter the case leaves out counts with the default that is written for it.

A converter on its own is complete: its current orders stay what the power flow gives.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from contextlib import suppress
from dataclasses import dataclass, replace
from functools import cache

from tensa.engines.case_doc import CaseDocument, DeviceRecord
from tensa.engines.keys import named
from tensa.engines.lacking import devices_without
from tensa.engines.language import kinds, references
from tensa.engines.language.psse import write_records
from tensa.engines.veragrid.stand_ins import STAND_INS, as_reeca1, without_idle

CONVERTERS = ("REGCA1", "REGCAU1")

#: The role of the kinds whose group in the catalogue does not say it.
_ROLES = {
    "converter": CONVERTERS,
    "electrical control": ("REECA1", "REECAU1", "REECB1", "REECBU1", "REECC1", "REECCU1"),
    "plant control": ("REPCA1", "REPCAU1", "REPCTA1", "REPCTAU1"),
    "turbine shaft": ("WTDTA1", "WTDTAU1"),
    "turbine aerodynamics": ("WTARA1", "WTARAU1"),
    "turbine torque control": ("WTTQA1", "WTTQAU1"),
    "turbine pitch control": ("WTPTA1", "WTPTAU1"),
    "type 3 wind generator": ("WT3G1",),
    "type 3 electrical control": ("WT3E1",),
    "type 3 turbine": ("WT3T1",),
    "type 3 pitch control": ("WT3P1",),
    "distributed resource": ("DERA1",),
    "static var compensator": ("CSVGN1",),
}
_ROLE_OF_GROUP = {
    "SynGen": "synchronous machine",
    "Exciter": "exciter",
    "TurbineGov": "governor",
    "PSS": "stabiliser",
    "VoltComp": "voltage compensator",
    "OverexcitationLimiter": "overexcitation limiter",
    "UnderexcitationLimiter": "underexcitation limiter",
    "TurbineLoadController": "turbine load controller",
}


@dataclass(frozen=True)
class Beside:
    """One thing a unit lacks for VeraGrid: a model of ``role``, which ``asking`` models of it
    need, and the kinds that VeraGrid takes for it. ``when`` is a flag that asks for it."""

    asking: tuple[str, ...]
    role: str
    takes: tuple[str, ...]
    when: tuple[str, int] | None = None


@dataclass(frozen=True)
class Takes:
    """The values VeraGrid takes of the first of ``names``, a parameter of ``kinds``: those with
    which ``holds`` is true of all of ``names``. ``beside`` is the roles that ask for it."""

    kinds: tuple[str, ...]
    names: tuple[str, ...]
    holds: Callable[..., bool]
    wants: str
    beside: tuple[str, ...] = ()


@dataclass(frozen=True)
class Unfit:
    """A value VeraGrid does not take: of which device, what it is and what would do. ``given``
    says whether the case has it, or it is the default of the parameter."""

    device: str
    kind: str
    name: str
    value: float
    wants: str
    given: bool


@dataclass(frozen=True)
class IncompleteUnit:
    """A unit whose dynamic models VeraGrid does not run together, what it lacks, the values it
    has that VeraGrid does not take, and the sentence for all of it.

    Both are empty where a unit has two models of one role.
    """

    unit: str
    lacks: tuple[Beside, ...]
    values: tuple[Unfit, ...]
    detail: str


def _taken(names: Iterable[str]) -> tuple[str, ...]:
    """Those of ``names`` that the catalogue lists VeraGrid for."""
    return tuple(name for name in names if "veragrid" in kinds()[name]["engines"])


@cache
def roles() -> dict[str, str]:
    """The role of each kind of dynamic model VeraGrid runs on a unit."""
    found = {
        name: _ROLE_OF_GROUP[kind["group"]]
        for name, kind in kinds().items()
        if kind["group"] in _ROLE_OF_GROUP and "veragrid" in kind["engines"]
    }
    return found | {name: role for role, names in _ROLES.items() for name in _taken(names)}


@cache
def rules() -> tuple[Beside, ...]:
    """What VeraGrid needs beside a model, for every kind that needs something."""
    by_role: dict[str, tuple[str, ...]] = {}
    for name, role in roles().items():
        by_role[role] = (*by_role.get(role, ()), name)
    electrical = by_role["electrical control"]
    # Of the controls for solar plants and batteries none has the signals of a turbine.
    wind = _taken(("REECA1", "REECAU1"))
    shaft, blades = by_role["turbine shaft"], by_role["turbine aerodynamics"]
    torque, pitch = by_role["turbine torque control"], by_role["turbine pitch control"]
    turbine = (*shaft, *blades, *torque, *pitch)
    by_torque = _taken(("REPCTA1", "REPCTAU1"))
    needs = [
        Beside((*electrical, *by_role["plant control"], *turbine), "converter", CONVERTERS),
        Beside(_taken(("REPCA1", "REPCAU1")), "electrical control", electrical),
        Beside((*by_torque, *turbine), "electrical control", wind),
        Beside((*blades, *torque, *pitch), "turbine shaft", shaft),
        Beside(pitch, "turbine aerodynamics", blades),
        Beside((*by_torque, *pitch), "turbine torque control", torque),
        Beside(wind, "turbine shaft", shaft, when=("PFLAG", 1)),
        Beside(shaft, "turbine torque control", torque, when=("PFLAG", 0)),
    ]
    type_3 = [role for role in by_role if role.startswith("type 3")]
    needs += [
        Beside(
            tuple(name for other in type_3 if other != role for name in by_role[other]),
            role,
            by_role[role],
        )
        for role in type_3
    ]
    controls = [role for role in _ROLE_OF_GROUP.values() if role in by_role]
    machine = by_role["synchronous machine"]
    needs.append(
        Beside(
            tuple(name for role in controls for name in by_role[role] if name not in machine),
            "synchronous machine",
            machine,
        )
    )
    return tuple(needs)


#: The kinds that have the constants of another one, in its order, whose names are not in the
#: catalogue. A REECC1 begins with those of a REECB1.
_LIKE = {
    "REGCAU1": "REGCA1",
    "REECAU1": "REECA1",
    "REECBU1": "REECB1",
    "REECC1": "REECB1",
    "REECCU1": "REECB1",
    "REPCAU1": "REPCA1",
    "REPCTA1": "REPCA1",
    "REPCTAU1": "REPCA1",
}
_OWN = {"WT3E1": ("remote bus", "VARFLG", "VLTFLG", "from bus", "to bus", "circuit")}

#: A constant that VeraGrid checks and has in no equation, with its own value for it. That stands
#: in the record of a device whose case gives none: the default of the case may be one VeraGrid
#: does not take.
OWN_VALUES = {"Accel": 0.4}

_A, _B, _C = ("REECA1", "REECAU1"), ("REECB1", "REECBU1"), ("REECC1", "REECCU1")
_PLANT = _ROLES["plant control"]


def _flag(value: float) -> bool:
    return value in (0, 1)


def _none(value: float) -> bool:
    return value == 0


def _least(value: float) -> bool:
    return value >= 0


def _more(value: float) -> bool:
    return value > 0


def _below(value: float, other: float) -> bool:
    return value < other


def _above(value: float, other: float) -> bool:
    return value > other


_HERE = "none, which is the bus of the unit"

#: What VeraGrid takes, the narrower of two rows for one parameter first.
VALUES = (
    Takes(CONVERTERS, ("Lvplsw",), _flag, "0 or 1"),
    Takes(CONVERTERS, ("Tg",), _more, "more than 0"),
    Takes(CONVERTERS, ("Rrpwr",), _more, "more than 0"),
    Takes(CONVERTERS, ("Tfltr",), _least, "0 or more"),
    Takes(CONVERTERS, ("Brkpt", "Zerox"), _above, "more than Zerox"),
    Takes(CONVERTERS, ("Lvpnt1", "Lvpnt0"), _above, "more than Lvpnt0"),
    Takes(CONVERTERS, ("Lvpl1",), _more, "more than 0"),
    Takes(CONVERTERS, ("Iqrmax",), _least, "0 or more"),
    Takes(CONVERTERS, ("Iqrmin",), lambda v: v <= 0, "0 or less"),
    Takes(CONVERTERS, ("Volim",), _more, "more than 0"),
    Takes(CONVERTERS, ("Iolim",), lambda v: v < 0, "less than 0"),
    Takes(CONVERTERS, ("Khv",), _least, "0 or more"),
    Takes(CONVERTERS, ("Accel",), lambda v: 0 < v <= 1, "more than 0 and at most 1"),
    Takes((*_A, *_B, *_C), ("busr",), _none, _HERE),
    Takes((*_A, *_B, *_C), ("PFFLAG",), _none, "0 beside a plant control", ("plant control",)),
    Takes((*_A, *_B, *_C), ("QFLAG",), _none, "0 beside a plant control", ("plant control",)),
    Takes(_B, ("VFLAG",), _none, "0 beside a plant control", ("plant control",)),
    Takes((*_A, *_B, *_C), ("PFFLAG",), _flag, "0 or 1"),
    Takes((*_A, *_B, *_C), ("QFLAG",), _flag, "0 or 1"),
    Takes((*_A, *_B, *_C), ("VFLAG",), _flag, "0 or 1"),
    Takes((*_A, *_B, *_C), ("PQFLAG",), _flag, "0 or 1"),
    Takes(_A, ("PFLAG",), _flag, "0 or 1"),
    Takes((*_A, *_B, *_C), ("PFFLAG", "QFLAG"), lambda p, q: not (p and q), "0 where QFLAG is 1"),
    Takes(_B, ("VFLAG", "QFLAG"), lambda v, q: v == q, "the value of QFLAG"),
    Takes(_B, ("Kqp",), _least, "0 or more"),
    Takes(_B, ("Kqi",), _least, "0 or more"),
    Takes(_B, ("Kvi",), _least, "0 or more"),
    Takes(_B, ("Kqp", "QFLAG"), lambda k, q: q == 1 or k == 0, "0 where QFLAG is 0"),
    Takes(_B, ("Kqi", "QFLAG"), lambda k, q: q == 1 or k == 0, "0 where QFLAG is 0"),
    Takes(_B, ("Kvi", "QFLAG"), lambda k, q: q == 1 or k == 0, "0 where QFLAG is 0"),
    Takes(_B, ("Kvp", "QFLAG"), lambda k, q: q == 1 or k == 0, "0 where QFLAG is 0"),
    Takes(_B, ("Vref0", "Kqv"), lambda v, k: v == 0 or k == 0, "0 where Kqv is not 0"),
    Takes(_B, ("dbd1",), lambda v: v <= 0, "0 or less"),
    Takes(_B, ("dbd2",), _least, "0 or more"),
    Takes(_B, ("Iql1",), lambda v: v <= 0, "0 or less"),
    Takes(_B, ("Iqh1",), _least, "0 or more"),
    Takes(_B, ("Imax",), _more, "more than 0"),
    Takes(_B, ("Vdip", "Vup"), _below, "less than Vup"),
    Takes(_B, ("Tiq",), _more, "more than 0"),
    Takes(_B, ("Tpord",), _more, "more than 0"),
    Takes(_B, ("dPmin",), lambda v: v <= 0, "0 or less"),
    Takes(_B, ("dPmax",), _least, "0 or more"),
    Takes(_C, ("PMIN",), lambda v: v < 0, "less than 0, since a battery takes power"),
    Takes(_PLANT, ("busr",), _none, _HERE),
    Takes(_PLANT, ("line",), _none, "none, which is the power of the unit"),
    Takes(_PLANT, ("VCFlag",), _none, "0"),
    Takes(_PLANT, ("RefFlag",), _none, "0"),
    Takes(_PLANT, ("Fflag",), _none, "0"),
    Takes(_PLANT, ("Ki",), _none, "0 beside a REECB1", _B),
    Takes(_PLANT, ("Kpg",), _none, "0 beside a REECB1", _B),
    Takes(_PLANT, ("Kig",), _none, "0 beside a REECB1", _B),
    Takes(("WT3E1",), ("VARFLG",), lambda v: v == 1, "1"),
    Takes(("WT3E1",), ("VLTFLG",), _flag, "0 or 1"),
    Takes(("WT3E1",), ("from bus",), _none, "none, which is the power of the unit"),
    Takes(("WT3E1",), ("to bus",), _none, "none, which is the power of the unit"),
)


@cache
def constants_of(kind: str) -> tuple[str, ...]:
    """The names TENSA has for what a record of ``kind`` holds, as far as ``VALUES`` reads them;
    none for a kind it does not read."""
    if not any(kind in row.kinds for row in VALUES):
        return ()
    told = _OWN.get(kind) or kinds()[_LIKE.get(kind, kind)]["psse"]
    # A bus is told by its reference, and a branch by the first of its three items.
    return tuple(
        item if isinstance(item, str) else str(item.get("bus") or item["branch"]) for item in told
    )


def with_own_values(device: DeviceRecord, items: list[str]) -> tuple[list[str], list[str]]:
    """The values of a record with VeraGrid's own for what the case does not give and no equation
    has, and the names of those."""
    names = [
        name
        for name in constants_of(device.kind)
        if name in OWN_VALUES and device.values is None and name not in device.params
    ]
    changed = list(items)
    for name in names:
        changed[constants_of(device.kind).index(name)] = f"{OWN_VALUES[name]:g}"
    return changed, names


def unfit(
    devices: Iterable[DeviceRecord], values: Mapping[str, Mapping[str, float]]
) -> tuple[Unfit, ...]:
    """The values of the models of one unit that VeraGrid does not take. ``values`` has, by
    device, what its record gives each parameter."""
    here = list(devices)
    present = {device.kind for device in here} | {roles()[device.kind] for device in here}
    found: dict[tuple[str, str], Unfit] = {}
    for row in VALUES:
        for device in here:
            held = values.get(device.key, {})
            if (
                device.kind not in row.kinds
                or (row.beside and not present & set(row.beside))
                or not all(name in held for name in row.names)
                or row.holds(*(held[name] for name in row.names))
            ):
                continue
            name = row.names[0]
            given = device.values is not None or name in device.params or name in device.refs
            found.setdefault(
                (device.key, name),
                Unfit(device.key, device.kind, name, held[name], row.wants, given),
            )
    return tuple(found.values())


def _held(document: CaseDocument) -> dict[str, dict[str, float]]:
    """What the record of each converter and control that VeraGrid is given holds, by name."""
    read = {name for row in VALUES for name in row.kinds}
    chosen = [device for device in document.devices if device.kind in read and device.in_service]
    if not chosen:
        return {}
    written = write_records(document)
    texts = [text for text in written.text.split(" /\n") if text]
    found: dict[str, dict[str, float]] = {}
    of = {device.key: device for device in chosen}
    for key, text in zip(written.written, texts, strict=True):
        if key not in of:
            continue
        # The bus, the model and the id come before the values.
        items = [item.strip("' ") for item in re.findall(r"'[^']*'|[^\s']+", text)[3:]]
        items, _own = with_own_values(of[key], items)
        row: dict[str, float] = {}
        for name, item in zip(constants_of(of[key].kind), items, strict=False):
            # A circuit is a text, and a branch is three items: the first says whether there is one.
            with suppress(ValueError):
                row.setdefault(name, float(item))
        found[key] = row
    return found


def lacking(devices: Iterable[DeviceRecord]) -> tuple[Beside, ...]:
    """What the models of one unit need that is not among them, each with those that ask."""
    here = list(devices)
    names = {device.kind for device in here}
    flags = {(name, value) for device in here for name, value in device.params.items()}
    found: dict[str, Beside] = {}
    for rule in rules():
        asking = tuple(name for name in rule.asking if name in names)
        if not asking or names & set(rule.takes) or (rule.when and rule.when not in flags):
            continue
        # The narrower of two rules for one role is the one to meet.
        known = found.get(rule.role)
        if known is None or len(rule.takes) < len(known.takes):
            found[rule.role] = Beside(asking, rule.role, rule.takes, rule.when)
    return tuple(found.values())


def carriers(document: CaseDocument) -> dict[str, str]:
    """The unit or the load each device acts on, along what it is connected to."""
    units = {unit.key for unit in document.generators}
    at = {(unit.bus, str(unit.id).strip()): unit.key for unit in document.generators}
    loads = {(load.bus, str(load.id).strip()): load.key for load in document.loads}
    numbers = {bus.key: bus.number for bus in document.buses}
    devices = {record.key: record for record in document.devices}

    def carrier(key: str, seen: frozenset[str] = frozenset()) -> str | None:
        if key in units:
            return key
        if key not in devices or key in seen:
            return None
        record = devices[key]
        given = [record.refs.get(name) for name in references(record.kind)]
        for other in given:
            if isinstance(other, str) and (found := carrier(other, seen | {key})) is not None:
                return found
        bus = numbers.get(str(record.refs.get("bus")))
        # A motor is on a load of its bus, and everything else on a unit.
        there = loads if kinds()[record.kind]["group"] == "Motor" else at
        return None if bus is None else there.get((bus, str(record.params.get("id", "1")).strip()))

    found = {key: carrier(key) for key in devices}
    return {key: on for key, on in found.items() if on is not None}


@dataclass(frozen=True)
class Taken:
    """A case as VeraGrid is given it: the document with the models it has in the place of others,
    each of those with its kind in the case, the devices whose constants in no equation are 0 in
    it, with their kinds, and the units it does not take."""

    document: CaseDocument
    stood_in: Mapping[str, tuple[str, DeviceRecord]]
    idle: Mapping[str, str]
    incomplete: Mapping[str, IncompleteUnit]


def taken_as(document: CaseDocument) -> Taken:
    """``document`` as VeraGrid computes what its models say: with 0 for what is in no
    equation, and a REECA1 for each REECB1 of a unit VeraGrid takes more of with it."""
    off = {
        device.key: other
        for device in document.devices
        if device.in_service
        and (other := without_idle(device, constants_of(device.kind))) is not None
    }
    idle = {key: device.kind for key, device in off.items()}
    if off:
        devices = [off.get(device.key, device) for device in document.devices]
        document = document.model_copy(update={"devices": devices})
    refused = refused_units(document)
    on = carriers(document)
    tried: dict[str, tuple[str, DeviceRecord]] = {}
    for device in document.devices:
        unit = refused.get(on.get(device.key, ""))
        if device.in_service and device.kind in STAND_INS and unit is not None and unit.values:
            other = as_reeca1(device, constants_of(device.kind))
            if other is not None:
                tried[device.key] = (device.kind, other)
    if not tried:
        return Taken(document, {}, idle, refused)

    def with_these(chosen: Mapping[str, tuple[str, DeviceRecord]]) -> CaseDocument:
        devices = [chosen[d.key][1] if d.key in chosen else d for d in document.devices]
        return document.model_copy(update={"devices": devices})

    after = refused_units(with_these(tried), {key: kind for key, (kind, _) in tried.items()})
    better = {
        unit
        for unit, before in refused.items()
        if unit not in after or len(after[unit].values) < len(before.values)
    }
    chosen = {key: one for key, one in tried.items() if on[key] in better}
    still = {unit: after.get(unit) if unit in better else before for unit, before in refused.items()}
    left = {unit: one for unit, one in still.items() if one is not None}
    return Taken(with_these(chosen), chosen, idle, left)


def incomplete_units(document: CaseDocument) -> dict[str, IncompleteUnit]:
    """The units in service whose dynamic models VeraGrid does not run as they are, by key."""
    return dict(taken_as(document).incomplete)


def not_run(kind: str) -> str | None:
    """Why VeraGrid runs no study with a model of ``kind`` it has, where that is known."""
    reason: str | None = kinds()[kind].get("not_run", {}).get("veragrid")
    return reason


def why_lacking(document: CaseDocument) -> dict[str, str]:
    """What there is to say, by device, of a model VeraGrid is known not to run, beyond that it
    has none of its kind: the models of a unit it cannot put together, and a kind whose equations
    in it are not to be relied on."""
    on = carriers(document)
    incomplete = incomplete_units(document)
    found: dict[str, str] = {}
    for device in document.devices:
        if "veragrid" in kinds()[device.kind]["engines"]:
            unit = incomplete.get(on.get(device.key, ""))
            if unit is not None and device.kind in roles():
                found[device.key] = unit.detail
        elif (reason := not_run(device.kind)) is not None:
            alike = [other.key for other in document.devices if other.kind == device.kind]
            found[device.key] = f"VeraGrid does not run {device.kind} ({named(alike)}): {reason}"
    return found


def devices_lacking(document: CaseDocument) -> list[dict[str, str]]:
    """The devices of ``document`` VeraGrid runs no study with: ``model``, ``bus`` and ``id``, and
    ``why`` where there is more to say than that it has no such model."""
    found = devices_without(
        document, lambda kind: "veragrid" in kinds()[kind]["engines"], why_lacking(document)
    )
    return list(found.values())


def refused_units(
    document: CaseDocument, called: Mapping[str, str] | None = None
) -> dict[str, IncompleteUnit]:
    """The units in service whose dynamic models VeraGrid's own reader refuses, by key. ``called``
    has the kind a device has in the case, where the document has another in its place."""
    on = carriers(document)
    running = {unit.key: unit for unit in document.generators if unit.in_service}
    here: dict[str, list[DeviceRecord]] = {}
    for device in document.devices:
        unit = on.get(device.key)
        if device.in_service and unit in running and device.kind in roles():
            here.setdefault(unit, []).append(device)
    held = _held(document)
    found = {}
    for key, devices in here.items():
        name = running[key].name
        who = f"{name} ({key})" if name else key
        lacks = lacking(devices)
        said = [_lacks(who, devices, lack) for lack in lacks]
        said += _too_many(who, devices)
        # What a value has to be follows from what is beside it, so that comes first.
        values = () if said else unfit(devices, held)
        if called:
            values = tuple(replace(one, kind=called.get(one.device, one.kind)) for one in values)
        said += _does_not_take(who, values)
        if said:
            found[key] = IncompleteUnit(key, lacks, values, "; ".join(said))
    return found


def _does_not_take(who: str, values: Iterable[Unfit]) -> list[str]:
    """``Wind (gen:5-1) has values VeraGrid does not take: REECB1 VFLAG = 1 (it takes 0 ...)``."""
    said = [
        f"{value.kind} {value.name} = {value.value:g}{'' if value.given else ' by default'} "
        f"(it takes {value.wants})"
        for value in values
    ]
    return [f"{who} has values VeraGrid does not take: {', '.join(said)}"] if said else []


def _lacks(who: str, devices: list[DeviceRecord], lack: Beside) -> str:
    asking = _by_role(name for name in lack.asking)
    here = [device.kind for device in devices if roles()[device.kind] == lack.role]
    has = f"has {asking} with {lack.when[0]} = {lack.when[1]}" if lack.when else f"has {asking}"
    rest = f"{' and '.join(here)} as its {lack.role}" if here else f"no {lack.role}"
    takes = f"one of {', '.join(lack.takes)}" if len(lack.takes) > 1 else lack.takes[0]
    return f"{who} {has} and {rest}; VeraGrid needs {takes} beside it"


def _by_role(names: Iterable[str]) -> str:
    """``a converter (REGCA1) and a plant control (REPCA1)``."""
    said = [f"{'an' if roles()[n][0] in 'aeiou' else 'a'} {roles()[n]} ({n})" for n in names]
    return said[0] if len(said) == 1 else f"{', '.join(said[:-1])} and {said[-1]}"


def _too_many(who: str, devices: list[DeviceRecord]) -> list[str]:
    by_role: dict[str, list[str]] = {}
    for device in devices:
        by_role.setdefault(roles()[device.kind], []).append(device.kind)
    return [
        f"{who} has {len(names)} models of one role, {role} ({', '.join(names)}); VeraGrid takes "
        "one of them"
        for role, names in by_role.items()
        if len(names) > 1
    ]


def needed_beside(kind: str) -> Mapping[str, tuple[str, ...]]:
    """By role, the kinds VeraGrid takes for what a model of ``kind`` always needs beside it."""
    found: dict[str, tuple[str, ...]] = {}
    for rule in rules():
        if kind in rule.asking and rule.when is None:
            known = found.get(rule.role)
            if known is None or len(rule.takes) < len(known):
                found[rule.role] = rule.takes
    return found


__all__ = [
    "CONVERTERS", "VALUES", "Beside", "IncompleteUnit", "Taken", "Takes", "Unfit", "carriers",
    "constants_of", "devices_lacking", "incomplete_units", "lacking", "needed_beside", "not_run",
    "refused_units", "roles", "rules", "taken_as", "unfit", "why_lacking", "with_own_values",
]
