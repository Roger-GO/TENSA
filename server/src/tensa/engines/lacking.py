"""The dynamic models of a case that an engine has no equations for, and what is said of them.

A run that uses the dynamic models is refused where its engine lacks one of the case, and goes
without it where it was told to. What is lacking is known here without starting an engine.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any, Final

from tensa.engines.case_doc import CaseDocument
from tensa.engines.language import kinds
from tensa.engines.language.plain import SWITCHED_SHUNTS, idle_devices, unit_of
from tensa.engines.left_without import RULE
from tensa.engines.ops import ENGINE_LABELS

#: The groups whose kinds no study of a unit or a network needs, as ``TensaSiennaCase.jl`` has them.
BYSTANDERS: Final = frozenset(
    {
        "Calculation", "Collection", "DataSeries", "FreqMeasurement", "Information", "OutputSelect",
        "PhasorMeasurement", "PLL", "TimedEvent",
    }
)  # fmt: skip

#: The option of an engine that lets a run go without the models it lacks.
LEAVE_OUT: Final = "leave_out_unsupported"


def is_studied(kind: str) -> bool:
    """Whether a run is another one without a device of ``kind``."""
    return kind not in SWITCHED_SHUNTS and kinds()[kind]["group"] not in BYSTANDERS


def has_model_of(engine: str, kind: str) -> bool:
    """Whether ``engine`` has equations for a dynamic model of ``kind``, its own or those of
    another kind it runs in its place."""
    if engine == "andes":
        from tensa.engines.andes.stand_ins import runs_as

        return runs_as(kind) is not None
    if engine == "sienna":
        from tensa.engines.sienna.dyr_models import lacking_models

        return not lacking_models([kind])
    return engine in kinds()[kind]["engines"]


def without_values(engine: str, document: CaseDocument) -> dict[str, tuple[str, ...]]:
    """The values each device ``engine`` runs has to have and the case does not give, by key.

    They are the numbers and the switches of a kind the catalogue has no usual value for, so an
    engine has nothing to take in their place. ANDES says of its own kinds which of those it asks
    for: one it does not has a meaning where it is left out, as the drop compensation of a plant
    control, which is then that of its line. A device with its constants by position has them
    all, and one that takes no part in a run needs none.
    """
    idle = idle_devices(document)
    found = {}
    for device in document.devices:
        if device.key in idle or device.values is not None or not is_studied(device.kind):
            continue
        kind = kinds()[device.kind]
        absent = tuple(
            name
            for name, item in kind["params"].items()
            if item["type"] in ("number", "flag")
            and item["default"] is None
            and name not in device.params
            and (item.get("required") or "andes" not in kind["engines"])
        )
        if absent and has_model_of(engine, device.kind):
            found[device.key] = absent
    return found


def devices_without(
    document: CaseDocument,
    has: Callable[[str], bool],
    unfinished: Mapping[str, str] | None = None,
) -> dict[str, dict[str, str]]:
    """The devices of ``document`` of a kind that ``has`` says no of, by key: ``model``, ``bus``
    and ``id``.

    So are those of ``unfinished``, by key, which has the sentence on each: it is their ``why``.
    A switched shunt is none of them, since its fixed part runs, and neither is a device that
    takes no part in a run.
    """
    said = unfinished or {}
    idle = idle_devices(document)
    records: dict[str, Any] = {unit.key: unit for unit in document.generators}
    records |= {device.key: device for device in document.devices}
    found = {}
    for device in document.devices:
        why = said.get(device.key)
        if why is None and has(device.kind) or not is_studied(device.kind) or device.key in idle:
            continue
        unit = records.get(unit_of(device.key, records) or "")
        bus = unit.bus if unit is not None else str(device.refs.get("bus") or "").removeprefix("bus:")
        row = {"model": device.kind, "bus": str(bus), "id": str(unit.id).strip() if unit is not None else ""}
        found[device.key] = row if why is None else row | {"why": why}
    return found


def lacking_in(engine: str, document: CaseDocument) -> list[dict[str, str]]:
    """The devices of ``document`` that ``engine`` is known to lack before it is started."""
    if engine == "andes":
        return list(devices_without(document, lambda kind: has_model_of(engine, kind)).values())
    if engine == "sienna":
        from tensa.engines.sienna.dyr_models import lacking_devices

        return lacking_devices(document)
    if engine == "veragrid":
        from tensa.engines.veragrid.beside import devices_lacking

        return devices_lacking(document)
    return []


def said_of(engine: str, records: Iterable[Mapping[str, str]]) -> str:
    """What ``engine`` lacks of the dynamic models of a case, each of ``records`` named."""
    label = ENGINE_LABELS[engine]
    rows = list(records)
    told = list(dict.fromkeys(row["why"] for row in rows if "why" in row))
    named = "; ".join(
        f"{row['model']} at bus {row['bus']}" + (f", id {row['id']}" if row["id"] else "")
        for row in rows
        if "why" not in row
    )
    if named:
        told.insert(0, f"{label} has no model for these dynamic records: {named}")
    return f"{'. '.join(told)}."


def refusal(engine: str, records: Iterable[Mapping[str, str]]) -> str:
    """The sentence a run is refused with, and what to do about it."""
    label = ENGINE_LABELS[engine]
    return (
        f"{said_of(engine, records)} Turn on 'Leave out models {label} lacks' to run without them, "
        f"or choose another engine. {RULE}"
    )


__all__ = ["BYSTANDERS", "LEAVE_OUT", "devices_without", "has_model_of", "is_studied", "lacking_in",
           "refusal", "said_of", "without_values"]
