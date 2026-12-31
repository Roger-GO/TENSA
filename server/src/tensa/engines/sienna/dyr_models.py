"""The dynamic models Sienna can simulate, by their PSS/E names.

PowerSystems does not have every model, and PowerSimulationsDynamics has no
equations for some of those PowerSystems has (``UNSIMULATED`` in ``TensaSienna.jl``). Julia
says which when a case is loaded, and that takes the minute or more Julia needs to start, so
what a case holds that Sienna does not have is looked up here first. The list is that of the
releases of the shipped Manifest, and a test that starts Julia holds it to them. A device can
still be refused by Julia for another reason, such as working for no generator.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Final

from tensa.engines.case_doc import CaseDocument
from tensa.engines.language import kinds
from tensa.engines.language.held import NETWORK_KINDS, SPLIT
from tensa.engines.language.plain import SWITCHED_SHUNTS, unit_of
from tensa.engines.unit_models import Unfinished, unfinished_in_sienna

DYR_MODELS: Final = frozenset(
    {
        # Machines
        "GENROU", "GENSAL", "GENROE", "GENSAE", "GENCLS",
        # Exciters
        "ESAC1A", "ESST1A", "EXAC1", "EXST1", "SCRX", "SEXS", "ST6B", "ST8C",
        # Governors
        "GAST", "HYGOV", "TGOV1", "TGOV1DU", "DEGOV1", "PIDGOV", "WPIDHY",
        # Stabilisers
        "IEEEST", "STAB1",
        # Inverters
        "REGCA1", "REECB1", "REPCA1", "DERA1",
    }
)  # fmt: skip

#: The groups whose kinds no study of a unit or a network needs, as ``TensaSiennaCase.jl`` has them.
_BYSTANDERS: Final = frozenset(
    {
        "Calculation", "Collection", "DataSeries", "FreqMeasurement", "Information", "OutputSelect",
        "PhasorMeasurement", "PLL", "TimedEvent",
    }
)  # fmt: skip


def _simulated(kind: str) -> bool:
    """Whether Sienna has a model for ``kind``, under its own name or as another one."""
    told = kinds().get(kind, {}).get("sienna")
    return told is not None and told.get("as", kind) in DYR_MODELS


def unfinished_units(document: CaseDocument) -> list[Unfinished]:
    """The units Sienna needs another model beside, or in the place of, one that is there."""
    return unfinished_in_sienna(document, DYR_MODELS)


def lacking_devices(document: CaseDocument) -> list[dict[str, str]]:
    """The devices of ``document`` Sienna cannot simulate: ``model``, ``bus`` and ``id``.

    They are those it has no model for, and those of a unit that lacks another model beside
    them, which have the sentence on it as ``why`` (:func:`unfinished_units`). A switched shunt
    is none of them: its fixed part is in the System.
    """
    unfinished = {key: one for one in unfinished_units(document) for key, _ in one.models}
    records: dict[str, Any] = {unit.key: unit for unit in document.generators}
    records |= {device.key: device for device in document.devices}
    found = []
    for device in document.devices:
        why = unfinished.get(device.key)
        if device.kind in SWITCHED_SHUNTS or (why is None and _simulated(device.kind)):
            continue
        if kinds()[device.kind]["group"] in _BYSTANDERS:
            continue
        unit = records.get(unit_of(device.key, records) or "")
        bus = unit.bus if unit is not None else str(device.refs.get("bus") or "").removeprefix("bus:")
        row = {"model": device.kind, "bus": str(bus), "id": str(unit.id).strip() if unit is not None else ""}
        found.append(row if why is None else row | {"why": why.said})
    return found


def has_no_model(kind: str) -> bool:
    """Whether an element of ``kind`` that is added to a case is in no run of Sienna."""
    if kind in NETWORK_KINDS or kind == SPLIT or kind in SWITCHED_SHUNTS or _simulated(kind):
        return False
    return kinds()[kind]["group"] not in _BYSTANDERS


def lacking_models(models: Iterable[str]) -> list[str]:
    """The names among ``models`` Sienna has no model for, each once and sorted."""
    return sorted({name for name in models if not _simulated(name)})


#: The way on for a client that loads the case, and for one that runs an analysis of it.
_LOADED = 'Load it with on_unsupported "drop" to leave these out, or use the ANDES engine.'
ASKED = (
    "Turn on 'Leave out models Sienna lacks' for Sienna (leave_out_unsupported) to run without "
    "them, where a generator left without a model gives a constant power, or choose another engine."
)


def refusal(records: Iterable[dict[str, str]], way_on: str = _LOADED) -> str:
    """The sentence a case is refused with, and what to do about it."""
    rows = list(records)
    told = list(dict.fromkeys(row["why"] for row in rows if "why" in row))
    named = "; ".join(
        f"{row['model']} at bus {row['bus']}, id {row['id']}" for row in rows if "why" not in row
    )
    if named:
        told.insert(0, f"the Sienna engine does not support these dynamic records: {named}")
    return f"{'. '.join(told)}. {way_on}"
