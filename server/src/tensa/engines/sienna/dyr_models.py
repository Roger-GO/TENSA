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
from typing import Final

from tensa.engines.case_doc import CaseDocument
from tensa.engines.lacking import devices_without
from tensa.engines.language import kinds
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


def _simulated(kind: str) -> bool:
    """Whether Sienna has a model for ``kind``, under its own name or as another one."""
    told = kinds().get(kind, {}).get("sienna")
    return told is not None and told.get("as", kind) in DYR_MODELS


def unfinished_units(document: CaseDocument) -> list[Unfinished]:
    """The units Sienna needs another model beside, or in the place of, one that is there."""
    return unfinished_in_sienna(document, DYR_MODELS)


def lacking_by_key(document: CaseDocument) -> dict[str, dict[str, str]]:
    """The devices of ``document`` Sienna cannot simulate, by key: ``model``, ``bus`` and ``id``.

    They are those it has no model for, and those of a unit that lacks another model beside
    them, which have the sentence on it as ``why`` (:func:`unfinished_units`). A switched shunt
    is none of them: its fixed part is in the System.
    """
    unfinished = {key: one.said for one in unfinished_units(document) for key, _ in one.models}
    return devices_without(document, _simulated, unfinished)


def lacking_devices(document: CaseDocument) -> list[dict[str, str]]:
    """What :func:`lacking_by_key` finds, without the keys."""
    return list(lacking_by_key(document).values())


def lacking_models(models: Iterable[str]) -> list[str]:
    """The names among ``models`` Sienna has no model for, each once and sorted."""
    return sorted({name for name in models if not _simulated(name)})
