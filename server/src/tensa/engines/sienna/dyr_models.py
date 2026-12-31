"""The dynamic models of a PSS/E ``.dyr`` file that Sienna can simulate, by their PSS/E names.

PowerSystems skips a record of a model it does not have, and PowerSimulationsDynamics has no
equations for some of those PowerSystems reads (``UNSIMULATED`` in ``TensaSienna.jl``). Julia
says which when a case is loaded, and that takes the minute or more Julia needs to start, so
what a case holds that Sienna does not have is looked up here first. The list is that of the
releases of the shipped Manifest, and a test that starts Julia holds it to them. A record can
still be refused by Julia for another reason, such as naming no generator.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any, Final

from tensa.engines.case_doc import CaseDocument
from tensa.engines.language import kinds
from tensa.engines.language.plain import unit_of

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


def lacking_devices(document: CaseDocument) -> list[dict[str, str]]:
    """The devices of ``document`` Sienna has no model for: ``model``, ``bus`` and ``id``."""
    records: dict[str, Any] = {unit.key: unit for unit in document.generators}
    records |= {device.key: device for device in document.devices}
    found = []
    for device in document.devices:
        if _simulated(device.kind) or kinds()[device.kind]["group"] in _BYSTANDERS:
            continue
        unit = records.get(unit_of(device.key, records) or "")
        bus = unit.bus if unit is not None else str(device.refs.get("bus") or "").removeprefix("bus:")
        found.append(
            {"model": device.kind, "bus": str(bus), "id": str(unit.id).strip() if unit is not None else ""}
        )
    return found


def lacking_records(dyr: Path) -> list[dict[str, str]]:
    """The device records of ``dyr`` Sienna has no model for: ``model``, ``bus`` and ``id``.

    A record is split as PowerSystems splits it. A file that cannot be read has none: the
    load then says what is wrong with it.
    """
    try:
        text = dyr.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    found = []
    # What follows the last slash is no record.
    for piece in text.split("/")[:-1]:
        tokens = piece.replace("'", "").replace(",", " ").split()
        if len(tokens) < 3 or tokens[1] in DYR_MODELS:
            continue
        try:
            bus = int(tokens[0])
        except ValueError:
            continue  # an event of ANDES's, or a comment
        found.append({"model": tokens[1], "bus": str(bus), "id": tokens[2]})
    return found


def lacking_models(models: Iterable[str]) -> list[str]:
    """The names among ``models`` Sienna has no model for, each once and sorted."""
    return sorted({name for name in models if not _simulated(name)})


#: The way on for a client that loads the case, and for one that runs an analysis of it.
_LOADED = 'Load it with on_unsupported "drop" to leave these out, or use the ANDES engine.'
ASKED = (
    "Turn on 'Leave out models Sienna lacks' for Sienna (leave_out_unsupported) to run without "
    "them, or choose another engine."
)


def refusal(records: Iterable[dict[str, str]], way_on: str = _LOADED) -> str:
    """The sentence a case is refused with, and what to do about it."""
    named = "; ".join(f"{row['model']} at bus {row['bus']}, id {row['id']}" for row in records)
    return f"the Sienna engine does not support these dynamic records: {named}. {way_on}"
