"""The engine-neutral part of the exchange of section 4 of analyses.md.

The document writers own the network formats. This module owns the answer's
shape, its stable fingerprint and the scratch-directory boundary; it imports
no engine.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from tensa.core.session_dirs import SESSIONS_DIRNAME, write_owner_marker
from tensa.engines.case_doc import CaseDocument
from tensa.engines.study_doc import Disturbance


@dataclass(frozen=True)
class Exchange:
    """The files and document one home engine hands to another engine.

    ``acting`` is what a time-domain run of the open case would go through: the
    case's own events and the disturbances added in the session, each as a
    disturbance of the study document. ``acting_notes`` names what is not in it.
    Neither counts for ``fingerprint``, since no engine loads them with the case.
    ``notes`` is what the ``.raw`` and the ``.dyr`` do not hold of the case and
    ``matpower_notes`` what the ``.m`` does not. ``dynamics_notes`` are those of ``notes``
    about the dynamic models, which mean nothing to an analysis that uses none. ``case_path`` is the file the open
    case was read from.
    """

    document: dict[str, Any]
    raw: str
    dyr: str | None
    matpower: str | None
    native: dict[str, Any] | None
    fingerprint: str
    notes: list[str]
    acting: list[dict[str, Any]] = field(default_factory=list)
    acting_notes: list[str] = field(default_factory=list)
    matpower_notes: list[str] = field(default_factory=list)
    dynamics_notes: list[str] = field(default_factory=list)
    case_path: str | None = None

    def as_dict(self) -> dict[str, Any]:
        """The wire shape of the exchange."""
        return asdict(self)


def fingerprint(document: CaseDocument, dyr_bytes: bytes) -> str:
    """Hash the document without its source, then the dynamic file's bytes.

    Source paths and digests describe where a case came from, not the case an
    analysis engine receives, so they cannot make an unchanged case look dirty.
    """
    payload = document.model_dump(mode="json", by_alias=True, exclude={"source"})
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    digest = hashlib.sha256()
    digest.update(encoded)
    digest.update(b"\0dyr\0")
    digest.update(dyr_bytes)
    return digest.hexdigest()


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


def exchange_directory(
    workspace: Path | None,
    session_id: str | None,
    directory: str | os.PathLike[str],
    owner_pid: int | None,
) -> Path:
    """Make and return ``directory``, refusing anything outside session scratch.

    The scratch folder is marked as the server's, so that a later one can tell whether it was
    left behind.
    """
    if workspace is None or not session_id:
        raise ValueError("export_exchange needs the session's scratch folder")
    root = (workspace / SESSIONS_DIRNAME / session_id).resolve()
    target = Path(directory).resolve()
    try:
        relative = target.relative_to(root)
    except ValueError as exc:
        raise ValueError("directory must be inside the session's scratch folder") from exc
    if not relative.parts:
        raise ValueError("directory must be a folder inside the session's scratch folder")
    target.mkdir(parents=True, exist_ok=True)
    write_owner_marker(root, owner_pid)
    return target


def write_common(
    document: CaseDocument, directory: Path
) -> tuple[Path, Path | None, list[str], list[str]]:
    """Write the document as PSS/E v33 and, when it has costs, MATPOWER.

    The answer ends with what each file does not hold of the case, but for its events: a
    study hands those to the other engine as disturbances, beside the files.

    Both writers read the neutral document rather than an engine's objects, so
    bus numbers, circuit ids and device ids survive the trip into another engine.
    """
    from tensa.engines.doc_raw import RAW_HOLDS_NO, write_raw_document

    raw = directory / "exchange.raw"
    notes = list(write_raw_document(document, raw, no_limit_as_zero=True))
    notes = [note for note in notes if note != RAW_HOLDS_NO["events"]]
    matpower_notes: list[str] = []
    matpower: Path | None = None
    if any(generator.op is not None and generator.op.cost is not None for generator in document.generators):
        from tensa.engines.doc_matpower import MATPOWER_HOLDS_NO, write_matpower_document

        matpower = directory / "exchange.m"
        matpower_notes = write_matpower_document(document, matpower, no_limit_as_zero=True)
        matpower_notes = [note for note in matpower_notes if note != MATPOWER_HOLDS_NO["events"]]
    return raw, matpower, notes, matpower_notes


__all__ = ["Exchange", "exchange_directory", "fingerprint", "write_common"]
