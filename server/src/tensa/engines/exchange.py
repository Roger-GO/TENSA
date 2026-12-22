"""The engine-neutral part of the exchange of section 4 of analyses.md.

The document writers own the network formats. This module owns the answer's
shape, its stable fingerprint and the scratch-directory boundary; it imports
no engine.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from tensa.core.session_dirs import SESSIONS_DIRNAME
from tensa.engines.case_doc import CaseDocument


@dataclass(frozen=True)
class Exchange:
    """The files and document one home engine hands to another engine."""

    document: dict[str, Any]
    raw: str
    dyr: str | None
    matpower: str | None
    native: dict[str, Any] | None
    fingerprint: str
    notes: list[str]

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


def exchange_directory(
    workspace: Path | None, session_id: str | None, directory: str | os.PathLike[str]
) -> Path:
    """Make and return ``directory``, refusing anything outside session scratch."""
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
    return target


def write_common(
    document: CaseDocument, directory: Path
) -> tuple[Path, Path | None, list[str]]:
    """Write the document as PSS/E v33 and, when it has costs, MATPOWER.

    Both writers read the neutral document rather than an engine's objects, so
    bus numbers, circuit ids and device ids survive the trip into another engine.
    """
    from tensa.engines.doc_raw import write_raw_document

    raw = directory / "exchange.raw"
    notes = list(write_raw_document(document, raw))
    matpower: Path | None = None
    if any(generator.op is not None and generator.op.cost is not None for generator in document.generators):
        from tensa.engines.doc_matpower import write_matpower_document

        matpower = directory / "exchange.m"
        notes.extend(write_matpower_document(document, matpower))
    return raw, matpower, notes


__all__ = ["Exchange", "exchange_directory", "fingerprint", "write_common"]
