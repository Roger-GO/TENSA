"""The open case as the engines of an analysis are handed it.

Every engine is given TENSA's own case and builds its system from that. No file of another
program is written in between, so what such a format has no place for is not lost on the way.
This module imports no engine.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from typing import Any

from tensa.engines.case_doc import CaseDocument, validate_case_document
from tensa.engines.language.held import HELD_MARK, HeldCase, from_dict, open_case
from tensa.engines.study_doc import Disturbance


@dataclass(frozen=True)
class Exchange:
    """One case for every engine.

    ``held`` is the case as TENSA holds it, with the ids its elements go by. ``document`` is the same case in the form every engine reads, in
    which what one of them has a device of its own for is folded into the fields of the element
    it acts on. ``acting`` is what a time-domain run of the open case would go through: the
    case's own events and the disturbances added in the session, each as a disturbance of the
    study document. ``acting_notes`` names what is not in it. Neither counts for
    ``fingerprint``, since no engine loads them with the case. ``case_path`` is the file the
    open case was read from and ``folder`` where the data files it names are.
    ``case`` is a mark of the case alone: it stays when a power flow settles which blocks of a
    switched shunt are in, which changes the document.
    """

    document: dict[str, Any]
    held: dict[str, Any]
    fingerprint: str
    acting: list[dict[str, Any]] = field(default_factory=list)
    acting_notes: list[str] = field(default_factory=list)
    case_path: str | None = None
    folder: str | None = None
    case: str = ""

    def as_dict(self) -> dict[str, Any]:
        """The wire shape of the exchange."""
        return asdict(self)


def fingerprint(document: CaseDocument) -> str:
    """Hash the document without its source and its name.

    Source paths and digests describe where a case came from, and its name what it is
    called, not the case an analysis engine receives, so they cannot make an unchanged
    case look dirty.
    """
    payload = document.model_dump(mode="json", by_alias=True, exclude={"source", "name"})
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def mark_of(held: Mapping[str, Any]) -> str:
    """Hash a case as it is held, which is the same for the same case under any name."""
    unnamed = {**held, "document": {**held["document"], "name": ""}}
    encoded = json.dumps(unnamed, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def held_case_of(exchange: Mapping[str, Any]) -> HeldCase:
    """The case of an exchange with the ids its elements go by, given anew where it has none."""
    held = exchange.get("held")
    if held is not None and HELD_MARK in held:
        return from_dict(held)
    return open_case(validate_case_document(exchange["document"]))


#: When a fault that is never cleared is told to clear, long after any run ends.
NEVER_CLEARS_S = 1.0e6


def as_disturbance(event: dict[str, Any]) -> dict[str, Any]:
    """A neutral event as a study disturbance: what it does, without what the case says of the
    event itself (its key, its name, where it came from), and no field left empty."""
    told = {
        name: value
        for name, value in event.items()
        if name in Disturbance.model_fields and value is not None
    }
    if told["kind"] == "bus_fault":
        told.setdefault("t_clear", told["t_on"] + NEVER_CLEARS_S)
        told.setdefault("r_pu", 0.0)
        told.setdefault("x_pu", 0.0)
    return told


__all__ = ["Exchange", "as_disturbance", "fingerprint", "held_case_of", "mark_of"]
