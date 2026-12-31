"""The dynamic models of one generating unit taken together: which of them stand for the unit,
what share of it each takes, and what an engine misses beside the ones that are there.

A machine, a converter or a distributed source takes over the output of its generator, in whole
or by the shares its record gives. The other models of a unit act on one of these. An engine puts
a unit together from the kinds it has, and can refuse one whose kinds it has every one of,
because another belongs beside them. All of it is read from the groups, the parameters and the
engine entries of the catalogue.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from typing import Any, Final

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import BusRecord, CaseDocument, DeviceRecord, GeneratorRecord
from tensa.engines.language import kinds
from tensa.engines.language.plain import idle_devices, unit_of
from tensa.engines.roles import IN_A_UNIT, SHARES

_SMALL = 1e-6

#: The parts PowerSystems puts a machine and an inverter together from that have no stand-in, as
#: ``TensaSiennaCase.jl`` has them.
_MACHINE_PARTS: Final = ("machine", "shaft")
_INVERTER_PARTS: Final = (
    "converter", "active_power_control", "reactive_power_control", "inner_control",
)  # fmt: skip
#: The part of a kind that is a whole unit by itself.
_WHOLE: Final = "dynamic_injection"


def unit_name(unit: GeneratorRecord, buses: Mapping[int, BusRecord]) -> str:
    """How a person tells a generator from the others: its name, or where it stands."""
    if unit.name:
        return str(unit.name)
    bus = buses.get(unit.bus)
    return f"Generator {unit.id} at {bus.name if bus is not None and bus.name else unit.bus}"


def _group(kind: str) -> str:
    return str(kinds()[kind]["group"])


# --- the models that stand for a unit ---------------------------------------------------------


def stands_for_unit(kind: str) -> bool:
    """Whether a model of ``kind`` takes over the output of a generator."""
    at = kinds()[kind]["params"].get("gen")
    return at is not None and at.get("to") == "StaticGen"


def _shares(kind: str, params: Mapping[str, Any]) -> dict[str, float]:
    """The part of each power a model of ``kind`` takes over: all of it where it has no share."""
    known = kinds()[kind]["params"]
    found = {}
    for name in SHARES:
        value = params.get(name)
        if value is None:
            value = known.get(name, {}).get("default")
        found[name] = float(value) if isinstance(value, int | float) else 1.0
    return found


def standing(document: CaseDocument) -> dict[str, list[DeviceRecord]]:
    """The models in service that stand for each unit, by the key of the unit."""
    found: dict[str, list[DeviceRecord]] = {}
    for device in document.devices:
        unit = device.refs.get("gen")
        if device.in_service and isinstance(unit, str) and stands_for_unit(device.kind):
            found.setdefault(unit, []).append(device)
    return found


def _over(models: Iterable[tuple[str, Mapping[str, Any]]]) -> dict[str, float]:
    """The shares of ``models`` that add up to more than all of a unit, by their names."""
    totals = dict.fromkeys(SHARES, 0.0)
    for kind, params in models:
        for name, value in _shares(kind, params).items():
            totals[name] += value
    return {name: total for name, total in totals.items() if total > 1.0 + _SMALL}


def overtaken(document: CaseDocument) -> dict[str, list[DeviceRecord]]:
    """The units whose models together take over more than all of the output."""
    return {
        unit: models
        for unit, models in standing(document).items()
        if len(models) > 1 and _over((model.kind, model.params) for model in models)
    }


def require_room(
    document: CaseDocument,
    unit: str,
    kind: str,
    params: Mapping[str, Any],
    own: str | None = None,
) -> None:
    """Refuse a model of ``kind`` that would take over more of ``unit`` than the others leave.

    ``own`` is the key of the model where it is there already and changes. A change that takes
    less than before is let through, whatever the total comes to.
    """
    there = standing(document).get(unit, [])
    others = [model for model in there if model.key != own]
    if not others:
        return
    before = _over((model.kind, model.params) for model in there) if own is not None else {}
    after = _over([*((model.kind, model.params) for model in others), (kind, params)])
    if not any(total > before.get(name, 0.0) + _SMALL for name, total in after.items()):
        return
    powers = " and ".join(SHARES[name] for name in after)
    names = ", ".join(f"{model.kind} ({model.key})" for model in others)
    shared = all(name in kinds()[each]["params"] for each in (kind, *(m.kind for m in others)) for name in after)
    way = (
        f", or set {' and '.join(after)} of each so that they add up to 1 at most" if shared else ""
    )
    raise ElementValidationError(
        f"{unit} already has {names}, and a {kind} beside it would take over the same {powers} power "
        f"a second time. Delete the model that is there first{way}"
    )


# --- what an engine misses beside the models of a unit ----------------------------------------


@dataclass(frozen=True)
class Unfinished:
    """A unit an engine cannot put together from the models it has, and the sentence on it."""

    unit: GeneratorRecord
    models: tuple[tuple[str, str], ...]
    """The key and the kind of each of its models."""
    said: str


def _listed(words: Sequence[str], last: str = "and") -> str:
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} {last} {words[-1]}"


def _with_article(word: str) -> str:
    return f"{'an' if word[0] in 'aeiou' else 'a'} {word}"


def _models_of_units(document: CaseDocument) -> dict[str, dict[str, str]]:
    """The kinds of the models in service of each unit, by their keys.

    A document can list a model by its name alone, without its parameters.
    """
    records: dict[str, Any] = {unit.key: unit for unit in document.generators}
    records |= {device.key: device for device in document.devices}
    idle = idle_devices(document)
    found: dict[str, dict[str, str]] = {}
    for device in document.devices:
        unit = unit_of(device.key, records)
        if unit is not None and device.key not in idle and _group(device.kind) in IN_A_UNIT:
            found.setdefault(unit, {})[device.key] = device.kind
    for record in document.dynamics:
        if record.key not in records and record.model in kinds() and _group(record.model) in IN_A_UNIT:
            found.setdefault(record.unit, {})[record.key] = record.model
    return found


def _sienna(kind: str) -> Mapping[str, Any]:
    """What PowerSystems makes of ``kind``, by part, under its own name or as another kind."""
    told = kinds()[kind].get("sienna") or {}
    other = told.get("as")
    return _sienna(other) if other is not None and other != kind else told


@cache
def _groups_making(parts: tuple[str, ...]) -> frozenset[str]:
    return frozenset(_group(kind) for kind in kinds() if any(part in _sienna(kind) for part in parts))


def _fields(kind: str, parts: Iterable[str]) -> set[tuple[str, str]]:
    held = _sienna(kind)
    return {(part, field) for part in parts if part in held for field in held[part]["fields"]}


def _said_of(name: str, present: Iterable[str], missing: Mapping[str, Sequence[str]], has: Collection[str]) -> str:
    """What a unit has, what it lacks and which kinds of Sienna go there."""
    order = list(IN_A_UNIT)
    good = [kind for kind in present if kind in has]
    words = [
        f"{_with_article(IN_A_UNIT[_group(kind)])} ({kind})"
        + ("" if kind in has else " that Sienna does not have")
        for kind in sorted(present, key=lambda kind: order.index(_group(kind)))
    ]
    held = {_group(kind) for kind in present}
    absent = [IN_A_UNIT[group] for group in missing if group not in held]
    if absent:
        words.append(f"no {_listed(absent, 'or')}")
    wanted = _listed([_listed(options, "or") for options in missing.values()])
    beside = "" if not good else " beside it" if len(words) == 2 and absent else f" beside {_listed(good)}"
    return f"{name} has {_listed(words)}; Sienna needs {wanted}{beside}"


def unfinished_in_sienna(document: CaseDocument, has: Collection[str]) -> list[Unfinished]:
    """The units PowerSimulationsDynamics cannot run as they are, though it has a model of theirs.

    ``has`` are the kinds it has equations for. A unit whose kinds it has none of is not listed:
    there it lacks the kinds and not something beside them.
    """
    machine, inverter = _groups_making(_MACHINE_PARTS), _groups_making(_INVERTER_PARTS)
    controls = _groups_making(("avr", "prime_mover", "pss"))
    units = {unit.key: unit for unit in document.generators}
    buses = {bus.number: bus for bus in document.buses}
    found: list[Unfinished] = []
    for key, models in _models_of_units(document).items():
        unit = units.get(key)
        kinds_here = list(models.values())
        usable = {kind for kind in kinds_here if kind in has or _as_another(kind) in has}
        if unit is None or not usable:
            continue
        name = unit_name(unit, buses)
        groups = {_group(kind) for kind in kinds_here}
        stands = [kind for kind in kinds_here if stands_for_unit(kind) or _WHOLE in _sienna(kind)]
        said = ""
        if len(stands) > 1:
            said = (
                f"{name} has {_listed([f'{_with_article(IN_A_UNIT[_group(kind)])} ({kind})' for kind in stands])}; "
                "Sienna takes one of them for a unit"
            )
        elif any(_WHOLE in _sienna(kind) for kind in usable):
            if len(kinds_here) > 1:
                alone = next(kind for kind in usable if _WHOLE in _sienna(kind))
                said = f"{name} has {_listed(kinds_here)}; Sienna takes {alone} for a unit with no other model"
        else:
            parts, belong = (
                (_INVERTER_PARTS, inverter) if groups & inverter else (_MACHINE_PARTS, machine | controls)
            )
            options = [kind for kind in kinds() if kind in has and _group(kind) in belong]
            asked = set().union(*(_fields(kind, parts) for kind in options if parts is _INVERTER_PARTS))
            asked |= {(part, "") for part in parts}
            given = {pair for kind in usable for pair in _fields(kind, parts)}
            given |= {(part, "") for kind in usable for part in _sienna(kind) if part in parts}
            missing: dict[str, list[str]] = {}
            for group in IN_A_UNIT:
                makers = [
                    kind for kind in options
                    if _group(kind) == group
                    and (_fields(kind, parts) | {(part, "") for part in _sienna(kind)}) & (asked - given)
                ]
                # A kind that shares a part with one that is there is not asked for that part.
                if makers and not any(_group(kind) == group for kind in usable):
                    missing[group] = makers
            if missing:
                said = _said_of(name, kinds_here, missing, usable)
        if said:
            found.append(Unfinished(unit, tuple(models.items()), said))
    return found


def _as_another(kind: str) -> str:
    return str((kinds()[kind].get("sienna") or {}).get("as", kind))


def unfinished_in_veragrid(document: CaseDocument) -> list[Unfinished]:
    """The converters without an electrical control, which VeraGrid puts together with one alone."""
    units = {unit.key: unit for unit in document.generators}
    buses = {bus.number: bus for bus in document.buses}
    found = []
    for key, models in _models_of_units(document).items():
        converters = [kind for kind in models.values() if _group(kind) == "RenGen"]
        if key not in units or not converters or any(_group(kind) == "RenExciter" for kind in models.values()):
            continue
        said = (
            f"{unit_name(units[key], buses)} has {_with_article(IN_A_UNIT['RenGen'])} ({_listed(converters)}) and no "
            f"{IN_A_UNIT['RenExciter']}; VeraGrid needs one beside it"
        )
        found.append(Unfinished(units[key], tuple(models.items()), said))
    return found


__all__ = [
    "Unfinished",
    "overtaken",
    "require_room",
    "standing",
    "stands_for_unit",
    "unfinished_in_sienna",
    "unfinished_in_veragrid",
    "unit_name",
]
