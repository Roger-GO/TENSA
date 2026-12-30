"""Write the open case in the format of any engine.

Every file is made in the session's scratch folder and put in place when it is whole.
The open session is asked for its case and never changed. What an engine's own package
writes is written by a side session of that engine, which reads the case as it does for
an analysis; the PSS/E, MATPOWER and TENSA files are written by TENSA itself.
"""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from tensa.api.analysis_runs import load_side_case
from tensa.core.layout import carry_layout_sidecar
from tensa.core.session import SessionManager
from tensa.core.session_dirs import SESSIONS_DIRNAME, remove_tree
from tensa.engines.case_doc import DYNAMICS_NOTE, CaseDocument, validate_case_document
from tensa.engines.doc_raw import RAW_HOLDS_NO, beyond_the_network, format_defaults
from tensa.engines.export_formats import EXPORT_PARTS, ExportFormat
from tensa.engines.language.held import HELD_MARK, HeldCase, from_dict, open_case
from tensa.engines.left_out import dynamic_kinds
from tensa.engines.study_doc import Disturbance

#: Reading a large case into another engine and writing it can take minutes.
EXPORT_TIMEOUT = 1800.0
_IDS_ANEW = (
    "The document names elements by their keys. The ids the tables of the app show are not in it, and "
    "{} elements get another id when the file is opened. The TENSA workbook keeps them."
)


@dataclass
class _AsRead:
    """A case read for its files alone: whole, with the engine's own options."""

    routine: str = "tds"
    options: dict[str, Any] = field(default_factory=dict)
    engine_options: dict[str, dict[str, Any]] = field(default_factory=dict)
    load_model: Literal["impedance", "power"] | None = None
    disturbances: list[Disturbance] | None = None


async def export_case(
    manager: SessionManager,
    session_id: str,
    workspace: Path,
    fmt: ExportFormat,
    targets: list[Path],
) -> tuple[list[Path], list[str]]:
    """Write the case to ``targets``, one for each file of ``fmt``.

    Answers the files written, which leaves the ``.dyr`` out for a case with no dynamic
    model, and what they do not hold of the case.
    """
    scratch = workspace / SESSIONS_DIRNAME / session_id / f"export-{uuid4().hex}"
    try:
        exchange: dict[str, Any] = await manager.invoke(
            session_id, "export_exchange", {"directory": str(scratch)}, timeout=EXPORT_TIMEOUT
        )
        source = Path(exchange["case_path"]) if exchange.get("case_path") else None
        if source is not None and any(_same(source, target) for target in targets):
            raise FileExistsError(
                f"{targets[0].name} is the case that is open; an export is a copy under another name"
            )
        made, notes = await _write(manager, session_id, fmt, exchange, scratch)
        put_in_place(list(zip(made, targets, strict=False)))
        if fmt.format in ("tensa", "xlsx", "andes-json", "psse"):
            carry_layout_sidecar(source, targets[0], renumbered=fmt.format == "psse")
        return targets[: len(made)], list(dict.fromkeys(notes))
    finally:
        remove_tree(scratch)


async def _write(
    manager: SessionManager,
    session_id: str,
    fmt: ExportFormat,
    exchange: dict[str, Any],
    scratch: Path,
) -> tuple[list[Path], list[str]]:
    """Make the files in ``scratch`` and answer them with what they leave out."""
    document = validate_case_document(exchange["document"])
    if fmt.format == "tensa":
        from tensa.engines.language.saved import save_workbook

        path = scratch / "export.xlsx"
        save_workbook(_held(exchange, document), path)
        return [path], []
    if fmt.format == "psse":
        from tensa.engines.doc_raw import write_raw_document

        # The file of the exchange is for an engine: it says "no limit" as 0, which a person
        # would read as a limit, and leaves its notes to what the engine is given beside it.
        path = scratch / "export.raw"
        notes = write_raw_document(document, path)
        if not exchange.get("dyr"):
            return [path], notes
        notes = [note for note in notes if note != RAW_HOLDS_NO["dynamics"]]
        notes += [str(note) for note in exchange.get("dynamics_notes", [])]
        return [path, Path(exchange["dyr"])], notes
    if fmt.format == "matpower":
        from tensa.engines.doc_matpower import write_matpower_document

        path = scratch / "export.m"
        return [path], write_matpower_document(document, path)
    if fmt.format == "tensa-case":
        path = scratch / "export.tensa.json"
        held = _held(exchange, document)
        text = json.dumps(held.document.model_dump(mode="json", by_alias=True), indent=2, ensure_ascii=False)
        path.write_text(text + "\n", encoding="utf-8", newline="\n")
        anew = sum(open_case(held.document).handles.get(key) != own for key, own in held.handles.items())
        return [path], [_IDS_ANEW.format(anew)] if anew else []
    engine = fmt.written_by
    assert engine is not None
    path = scratch / f"export{fmt.extensions[0]}"
    side = await manager.side_session(session_id, engine)
    async with side.lock:
        notes = await load_side_case(manager, session_id, engine, _AsRead(), exchange, side)
        if engine == "andes":
            arguments = {"format": fmt.extensions[0].removeprefix("."), "filename": str(path)}
            await manager.invoke(
                side.session_id, "save_case", arguments, timeout=EXPORT_TIMEOUT
            )
            # What the session was given beside its case is input of a run, not of the case.
            if manager.engine_of(session_id) == "andes" and await manager.invoke(
                session_id, "list_disturbances", {}
            ):
                notes.append(
                    "The disturbances added in the session are not in the file; Save system writes them."
                )
        else:
            answer = await manager.invoke(
                side.session_id, "export_case", {"path": str(path)}, timeout=EXPORT_TIMEOUT
            )
            notes.extend(str(note) for note in answer.get("notes", []))
    return [path], _of_the_file_written(fmt, document, notes)


def _held(exchange: dict[str, Any], document: CaseDocument) -> HeldCase:
    """The case as TENSA holds it, with the ids its elements go by.

    The document of an exchange is the view an engine gets, in which what one of them has a name
    for is folded into its fields. A session that keeps no case of its own has that one only.
    """
    native = exchange.get("native") or {}
    path = Path(native.get("path") or "")
    if path.suffix.lower() == ".json" and path.is_file():
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and HELD_MARK in data:
            return from_dict(data)
    return open_case(document)


def _of_the_file_written(
    fmt: ExportFormat, document: CaseDocument, notes: list[str]
) -> list[str]:
    """``notes`` with what the case has and the file does not, said of the file itself.

    An engine can have read the case from a RAW file on the way. What that file has no
    place for is lost to the one written, but the user never sees a RAW file.
    """
    missing = (
        []
        if fmt.says_losses
        else [
            EXPORT_PARTS[part].lower() + _how_many(document, part)
            for part in beyond_the_network(document)
            if EXPORT_PARTS[part] in fmt.leaves_out or RAW_HOLDS_NO[part] in notes
        ]
    )
    in_raw = format_defaults(document, "RAW")
    of_raw = {DYNAMICS_NOTE, *RAW_HOLDS_NO.values(), *in_raw}
    told = [note for note in notes if note not in of_raw]
    if any(note in in_raw for note in notes):
        told.extend(format_defaults(document, fmt.label))
    if missing:
        told.append(f"The case has parts that are not in the file: {', '.join(missing)}.")
    return told


def _how_many(document: CaseDocument, part: str) -> str:
    """How many a part of the case has, in brackets: the models by kind, and the events."""
    if part == "dynamics":
        return f" ({', '.join(f'{model} {count}' for model, count in dynamic_kinds(document).items())})"
    return f" ({len(document.events)})" if part == "events" else ""


def _same(first: Path, second: Path) -> bool:
    return os.path.normcase(first.resolve()) == os.path.normcase(second.resolve())


def put_in_place(moves: list[tuple[Path, Path]]) -> None:
    """Move every file to its place, or leave every place as it was."""
    kept: list[tuple[Path, Path | None]] = []
    try:
        for made, target in moves:
            old: Path | None = None
            if target.exists():
                old = made.with_name(f"{made.name}.replaced")
                shutil.copy2(target, old)
            # Into the target's own folder first, so that the last step is one rename.
            near = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
            shutil.copyfile(made, near)
            kept.append((target, old))
            try:
                os.replace(near, target)
            except OSError:
                near.unlink(missing_ok=True)
                raise
    except OSError:
        for target, old in reversed(kept):
            if old is None:
                target.unlink(missing_ok=True)
            else:
                shutil.copy2(old, target)
        raise


__all__ = ["EXPORT_TIMEOUT", "export_case", "put_in_place"]
