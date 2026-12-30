"""Export a Sienna session's case for the other engines."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from tensa.core.errors import AndesAppError
from tensa.engines.doc_raw import RAW_HOLDS_NO
from tensa.engines.exchange import (
    Exchange,
    as_disturbance,
    exchange_directory,
    fingerprint,
    write_common,
)
from tensa.engines.language.psse import write_records
from tensa.engines.sienna.state import SiennaState


def export_exchange(state: SiennaState, directory: str) -> dict[str, Any]:
    """Write the held case and its own dynamic file, without rebuilding it."""
    try:
        target = exchange_directory(
            state._workspace,  # noqa: SLF001
            state._session_id,  # noqa: SLF001
            directory,
            state._owner_pid,  # noqa: SLF001
        )
    except ValueError as exc:
        raise AndesAppError(str(exc)) from exc
    *_, case_path, addfiles = state.case_document_parts()
    document = state.case_document()
    raw, matpower, notes, matpower_notes = write_common(document, target)

    own_dyr = next(
        (path for path in (addfiles or []) if path.suffix.lower() == ".dyr"), None
    )
    dyr: Path | None = None
    dyr_bytes = b""
    said: list[str] = []
    if own_dyr is not None:
        dyr_bytes = own_dyr.read_bytes()
    elif document.devices:
        records = write_records(document)
        dyr_bytes = records.text.encode("utf-8")
        said = [*records.notes, *(f"{key}: {why}" for key, why in records.left_out.items())]
    if dyr_bytes:
        dyr = target / "exchange.dyr"
        temporary = target / ".exchange.dyr.tmp"
        temporary.write_bytes(dyr_bytes)
        os.replace(temporary, dyr)
        notes = [note for note in notes if note != RAW_HOLDS_NO["dynamics"]]
    notes = [*notes, *said]

    has_events = bool(document.events) or any(
        event.source == "case" for event in state.topology().events
    )
    if state._edit_log or case_path is None:  # noqa: SLF001 - the adapter owns the state
        native = {
            "path": str(raw),
            "addfiles": [str(dyr)] if dyr is not None else [],
            "on_unsupported": state._on_unsupported,  # noqa: SLF001
            "has_events": has_events,
        }
    else:
        native = {
            "path": str(case_path),
            "addfiles": [str(path) for path in (addfiles or [])],
            "on_unsupported": state._on_unsupported,  # noqa: SLF001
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
        matpower_notes=matpower_notes,
        case_path=str(case_path) if case_path is not None else None,
        # A Sienna run goes through what the session added; the event records of a
        # .dyr file act in no Sienna run, and the load report says so.
        acting=[as_disturbance(item.neutral) for item in state._pending_disturbances],  # noqa: SLF001
    )
    return answer.as_dict()


__all__ = ["export_exchange"]
