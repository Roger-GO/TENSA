"""An open case as a TENSA workbook, and one opened again.

The document names an element by its key and a client by its kind and idx. The tables of the
app, a saved diagram and a script all go by the idx, so the workbook has it in a column of each
sheet (:data:`ID_HEADER`): a system that is saved and opened again goes by the names it had. A
row a person adds needs none, and gets one as an element added in the app does. The devices of
an event have no row, and those of a name of their own are in ``ext["event_ids"]``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from tensa.engines.andes.events import EVENT_KINDS
from tensa.engines.case_doc import CaseDocument, DeviceRecord, TransformerRecord
from tensa.engines.language.held import SPLIT, Handle, HeldCase, open_case, split_key
from tensa.engines.language.workbook import (
    GENERATORS,
    ID_HEADER,
    KIND_HEADER,
    SPLIT_HEADER,
    AnalysisReadiness,
    read_workbook,
    write_workbook,
)

_SHEET_OF = {
    "Bus": "Buses",
    "Line": "Lines",
    "PV": GENERATORS,
    "Slack": GENERATORS,
    "PQ": "Loads",
    "Shunt": "Shunts",
}
_EVENT_IDS = "event_ids"
_OURS = (ID_HEADER, KIND_HEADER, SPLIT_HEADER)

Columns = dict[str, dict[str, dict[str, Any]]]


def _columns(held: HeldCase) -> tuple[Columns, dict[str, list[Any]]]:
    """What the columns of the idx hold, by sheet and header, and the handles of events that
    are not the ones they would get."""
    columns: Columns = {}
    events: dict[str, list[Any]] = {}
    usual = open_case(held.document).handles
    for key, (kind, idx) in held.handles.items():
        if kind in EVENT_KINDS:
            if usual.get(key) != (kind, idx):
                events[key] = [kind, idx]
            continue
        if kind == SPLIT:
            columns.setdefault("Loads", {}).setdefault(SPLIT_HEADER, {})[_load_of(key)] = idx
            continue
        record = held.records[key]
        if isinstance(record, DeviceRecord):
            sheet = kind
        else:
            sheet = "Transformers" if isinstance(record, TransformerRecord) else _SHEET_OF[kind]
        columns.setdefault(sheet, {}).setdefault(ID_HEADER, {})[key] = idx
        if usual[key][0] != kind:
            columns[sheet].setdefault(KIND_HEADER, {})[key] = kind
    return columns, events


def _load_of(split: str) -> str:
    return split.removesuffix(split_key(""))


def _with_columns(document: CaseDocument, ours: Columns) -> CaseDocument:
    held = document.ext.get("workbook")
    book: dict[str, Any] = dict(held) if isinstance(held, dict) else {}
    theirs = book.get("columns")
    columns = {name: dict(item) for name, item in theirs.items()} if isinstance(theirs, dict) else {}
    for sheet, headers in ours.items():
        columns[sheet] = headers | {
            header: cells for header, cells in columns.get(sheet, {}).items() if header not in _OURS
        }
    if columns:
        book["columns"] = columns
    return document.model_copy(update={"ext": {**document.ext, "workbook": book}}) if book else document


def save_workbook(
    held: HeldCase, path: Path, *, readiness: Sequence[AnalysisReadiness] = ()
) -> None:
    """Write an open case as a TENSA workbook. Raises ``WorkbookError`` as ``write_workbook``."""
    columns, events = _columns(held)
    document = _with_columns(held.document, columns)
    if events:
        document = document.model_copy(update={"ext": {**document.ext, _EVENT_IDS: events}})
    write_workbook(document, path, readiness=readiness)


def open_workbook(path: Path) -> HeldCase:
    """The open case of a TENSA workbook. Raises ``WorkbookError`` with every mistake in it.

    An idx that two rows of a kind share, or that is no name, is passed over, so the second row
    gets a new one: it is a copy of a row, which a person makes to add an element.
    """
    document = read_workbook(path)
    book = document.ext.get("workbook")
    columns: Mapping[str, Any] = book.get("columns", {}) if isinstance(book, dict) else {}
    usual = open_case(document).handles
    handles: dict[str, Handle] = {}
    taken: set[tuple[str, str]] = set()

    def give(key: str, kind: str, idx: Any) -> None:
        if isinstance(idx, float) and idx.is_integer():
            idx = int(idx)
        if isinstance(idx, bool) or not isinstance(idx, int | str) or not str(idx).strip():
            return
        if (kind, str(idx)) not in taken:
            taken.add((kind, str(idx)))
            handles[key] = (kind, idx)

    left: dict[str, Any] = {}
    for sheet, headers in columns.items():
        kinds_given = headers.get(KIND_HEADER, {})
        for key, idx in headers.get(ID_HEADER, {}).items():
            if key in usual:
                kind = kinds_given.get(key)
                fits = sheet == GENERATORS and kind in ("PV", "Slack")
                give(key, kind if fits else usual[key][0], idx)
        for key, idx in headers.get(SPLIT_HEADER, {}).items():
            if split_key(key) in usual:
                give(split_key(key), SPLIT, idx)
        theirs = {header: cells for header, cells in headers.items() if header not in _OURS}
        if theirs:
            left[sheet] = theirs
    events = document.ext.get(_EVENT_IDS)
    if isinstance(events, dict):
        for key, handle in events.items():
            if key in usual and isinstance(handle, list) and handle[:1] == [usual[key][0]]:
                give(key, *handle[:2])
        ext = {name: part for name, part in document.ext.items() if name != _EVENT_IDS}
        document = document.model_copy(update={"ext": ext})
    if isinstance(book, dict):
        rest = {name: part for name, part in book.items() if name != "columns"}
        if left:
            rest["columns"] = left
        ext = {name: part for name, part in document.ext.items() if name != "workbook"}
        document = document.model_copy(update={"ext": {**ext, "workbook": rest} if rest else ext})
    return open_case(document, handles)


__all__ = ["open_workbook", "save_workbook"]
