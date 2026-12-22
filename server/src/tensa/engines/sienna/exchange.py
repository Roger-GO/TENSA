"""Export a Sienna session's case for the other engines."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from tensa.core.errors import AndesAppError
from tensa.engines.exchange import Exchange, exchange_directory, fingerprint, write_common
from tensa.engines.sienna.case_doc import build_case_document
from tensa.engines.sienna.state import SiennaState


def export_exchange(state: SiennaState, directory: str) -> dict[str, Any]:
    """Write the held case and its own dynamic file, without rebuilding it."""
    try:
        target = exchange_directory(state._workspace, state._session_id, directory)  # noqa: SLF001
    except ValueError as exc:
        raise AndesAppError(str(exc)) from exc
    topology, report, corrections, identity, book, case_path, addfiles = state.case_document_parts()
    document = build_case_document(
        topology, report, corrections, identity, book, case_path, addfiles
    )
    raw, matpower, notes = write_common(document, target)

    own_dyr = next(
        (path for path in (addfiles or []) if path.suffix.lower() == ".dyr"), None
    )
    dyr: Path | None = None
    dyr_bytes = b""
    if own_dyr is not None:
        dyr_bytes = own_dyr.read_bytes()
        dyr = target / "exchange.dyr"
        temporary = target / ".exchange.dyr.tmp"
        temporary.write_bytes(dyr_bytes)
        os.replace(temporary, dyr)

    has_events = bool(document.events) or any(
        event.source == "case" for event in state.topology().events
    )
    if state._edit_log or case_path is None:  # noqa: SLF001 - the adapter owns the state
        native = {
            "path": str(raw),
            "addfiles": [str(dyr)] if dyr is not None else [],
            "has_events": has_events,
        }
    else:
        native = {
            "path": str(case_path),
            "addfiles": [str(path) for path in (addfiles or [])],
            "has_events": has_events,
        }
    answer = Exchange(
        document=document.model_dump(mode="json", by_alias=True),
        raw=str(raw),
        dyr=str(dyr) if dyr is not None else None,
        matpower=str(matpower) if matpower is not None else None,
        native=native,
        fingerprint=fingerprint(document, dyr_bytes),
        notes=notes,
    )
    return answer.as_dict()


__all__ = ["export_exchange"]
