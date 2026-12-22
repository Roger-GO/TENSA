"""Export an ANDES session's case for the other engines."""

from __future__ import annotations

import hashlib
import os
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING, Any

from tensa.core.dyr_writer import write_dyr
from tensa.core.errors import AndesAppError
from tensa.engines.andes.case_doc import build_case_document
from tensa.engines.exchange import Exchange, exchange_directory, fingerprint, write_common

if TYPE_CHECKING:
    from tensa.core.wrapper import Wrapper


def _files_match_source(wrapper: Wrapper) -> bool:
    """Whether the case's files still have the bytes the document recorded."""
    document = build_case_document(wrapper)
    source = document.source
    case_path = wrapper._case_path  # noqa: SLF001 - the adapter owns the wrapper
    if source is None or source.sha256 is None or case_path is None:
        return False
    paths = [case_path, *(wrapper._addfiles or [])]  # noqa: SLF001
    try:
        return [hashlib.sha256(path.read_bytes()).hexdigest() for path in paths] == source.sha256
    except OSError:
        return False


def _normalise_xlsx(path: Path) -> None:
    """Fix ZIP timestamps so repeated exports of one case are byte-identical."""
    temporary = path.with_suffix(".normalising.xlsx")
    with zipfile.ZipFile(path) as source, zipfile.ZipFile(temporary, "w") as target:
        for old in source.infolist():
            info = zipfile.ZipInfo(old.filename, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = old.compress_type
            info.comment = old.comment
            info.extra = old.extra
            info.internal_attr = old.internal_attr
            info.external_attr = old.external_attr
            info.create_system = old.create_system
            target.writestr(info, source.read(old.filename))
    os.replace(temporary, path)


def export_exchange(wrapper: Wrapper, directory: str) -> dict[str, Any]:
    """Write the case without changing the System, disturbances or edit log."""
    try:
        target = exchange_directory(wrapper._workspace, wrapper._session_id, directory)  # noqa: SLF001
    except ValueError as exc:
        raise AndesAppError(str(exc)) from exc
    document = build_case_document(wrapper)
    raw, matpower, notes = write_common(document, target)

    # Rebuilding from the file and edit log leaves session disturbances out;
    # case events remain part of the case, as they should.
    system = wrapper._build_system(wrapper._edit_log)  # noqa: SLF001
    generator_ids: dict[Any, str] = {}
    book = wrapper.keys()
    for generator in document.generators:
        entry = book.entry_of(generator.key)
        if entry is not None:
            generator_ids[entry.idx] = generator.id
    dyr_path = target / "exchange.dyr"
    report = write_dyr(system, dyr_path, generator_ids=generator_ids)
    notes.extend(
        f"{skipped.model} {skipped.idx} has no PSS/E reader entry and was not written"
        for skipped in report.skipped
    )
    notes.extend(report.notes)
    dyr_bytes = dyr_path.read_bytes()
    dyr: Path | None = dyr_path if report.records else None
    if dyr is None:
        dyr_path.unlink(missing_ok=True)

    snapshot = wrapper.topology_snapshot()
    has_events = bool(document.events) or any(event.source == "case" for event in snapshot.events)
    native: dict[str, Any] | None = None
    case_path = wrapper._case_path  # noqa: SLF001
    if not wrapper._edit_log and case_path is not None and _files_match_source(wrapper):  # noqa: SLF001
        native = {
            "path": str(case_path),
            "addfiles": [str(path) for path in (wrapper._addfiles or [])],  # noqa: SLF001
            "has_events": has_events,
        }
    elif not report.skipped and not report.notes and not any(
        "left out" in note for note in document.notes
    ):
        native = {
            "path": str(raw),
            "addfiles": [str(dyr)] if dyr is not None else [],
            "has_events": has_events,
        }
    else:
        from andes.io import xlsx

        xlsx_path = target / "exchange.xlsx"
        xlsx.write(system, str(xlsx_path), overwrite=True)
        _normalise_xlsx(xlsx_path)
        native = {"path": str(xlsx_path), "addfiles": [], "has_events": has_events}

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
