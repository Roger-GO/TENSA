"""The dynamic models of a case that an engine has no equations for, and what is said of them.

A run that uses the dynamic models is refused where its engine lacks one of the case, and goes
without it where it was told to. What is lacking is known here without starting an engine.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any, Final

from tensa.engines.case_doc import CaseDocument
from tensa.engines.language import kinds
from tensa.engines.language.plain import SWITCHED_SHUNTS, unit_of
from tensa.engines.ops import ENGINE_LABELS

#: The groups whose kinds no study of a unit or a network needs, as ``TensaSiennaCase.jl`` has them.
BYSTANDERS: Final = frozenset(
    {
        "Calculation", "Collection", "DataSeries", "FreqMeasurement", "Information", "OutputSelect",
        "PhasorMeasurement", "PLL", "TimedEvent",
    }
)  # fmt: skip


def is_studied(kind: str) -> bool:
    """Whether a run is another one without a device of ``kind``."""
    return kind not in SWITCHED_SHUNTS and kinds()[kind]["group"] not in BYSTANDERS


def devices_without(
    document: CaseDocument,
    has: Callable[[str], bool],
    unfinished: Mapping[str, str] | None = None,
) -> list[dict[str, str]]:
    """The devices of ``document`` of a kind that ``has`` says no of: ``model``, ``bus``, ``id``.

    So are those of ``unfinished``, by key, which has the sentence on each: it is their ``why``.
    A switched shunt is none of them, since its fixed part runs.
    """
    said = unfinished or {}
    records: dict[str, Any] = {unit.key: unit for unit in document.generators}
    records |= {device.key: device for device in document.devices}
    found = []
    for device in document.devices:
        why = said.get(device.key)
        if why is None and has(device.kind) or not is_studied(device.kind):
            continue
        unit = records.get(unit_of(device.key, records) or "")
        bus = unit.bus if unit is not None else str(device.refs.get("bus") or "").removeprefix("bus:")
        row = {"model": device.kind, "bus": str(bus), "id": str(unit.id).strip() if unit is not None else ""}
        found.append(row if why is None else row | {"why": why})
    return found


def lacking_in(engine: str, document: CaseDocument) -> list[dict[str, str]]:
    """The devices of ``document`` that ``engine`` is known to lack. VeraGrid says so itself."""
    if engine == "andes":
        from tensa.engines.andes.stand_ins import runs_as

        return devices_without(document, lambda kind: runs_as(kind) is not None)
    if engine == "sienna":
        from tensa.engines.sienna.dyr_models import lacking_devices

        return lacking_devices(document)
    return []


def refusal(engine: str, records: Iterable[Mapping[str, str]]) -> str:
    """The sentence a run is refused with, and what to do about it."""
    label = ENGINE_LABELS[engine]
    rows = list(records)
    told = list(dict.fromkeys(row["why"] for row in rows if "why" in row))
    named = "; ".join(
        f"{row['model']} at bus {row['bus']}, id {row['id']}" for row in rows if "why" not in row
    )
    if named:
        told.insert(0, f"{label} has no model for these dynamic records: {named}")
    return (
        f"{'. '.join(told)}. Turn on 'Leave out models {label} lacks' (leave_out_unsupported) to run "
        "without them, where a generator left without a model gives a constant power, or choose "
        "another engine."
    )


__all__ = ["BYSTANDERS", "devices_without", "is_studied", "lacking_in", "refusal"]
