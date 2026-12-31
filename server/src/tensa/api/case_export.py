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

from tensa.api.analysis_runs import run_on_engine
from tensa.core.layout import carry_layout_sidecar
from tensa.core.session import SessionManager
from tensa.core.session_dirs import SESSIONS_DIRNAME, remove_tree, write_owner_marker
from tensa.engines.balance_written import STATE_EVERY_OUTPUT, open_beside_stated, with_outputs
from tensa.engines.case_doc import DYNAMICS_NOTE, CaseDocument, validate_case_document
from tensa.engines.doc_raw import RAW_HOLDS_NO, beyond_the_network
from tensa.engines.exchange import held_case_of
from tensa.engines.export_formats import EXPORT_PARTS, ExportFormat
from tensa.engines.language.held import open_case
from tensa.engines.language.psse import write_records
from tensa.engines.left_out import dynamic_kinds
from tensa.engines.study_doc import Disturbance

#: Reading a large case into another engine and writing it can take minutes.
EXPORT_TIMEOUT = 1800.0
_IDS_ANEW = (
    "The document names elements by their keys. The ids the tables of the app show are not in it, and "
    "{} elements get another id when the file is opened. The TENSA workbook keeps them."
)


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
    session_root = workspace / SESSIONS_DIRNAME / session_id
    scratch = session_root / f"export-{uuid4().hex}"
    exchange: dict[str, Any] = await manager.invoke(
        session_id, "export_exchange", {}, timeout=EXPORT_TIMEOUT
    )
    source = Path(exchange["case_path"]) if exchange.get("case_path") else None
    if source is not None and any(_same(source, target) for target in targets):
        raise FileExistsError(
            f"{targets[0].name} is the case that is open; an export is a copy under another name"
        )
    scratch.mkdir(parents=True)
    try:
        write_owner_marker(session_root)
        exchange, balance = await _with_every_output(manager, session_id, fmt, exchange)
        made, notes = await _write(manager, session_id, fmt, exchange, scratch, targets[0].name)
        notes = [*balance, *notes]
        put_in_place(list(zip(made, targets, strict=False)))
        if fmt.format in ("tensa", "xlsx", "andes-json", "psse"):
            carry_layout_sidecar(source, targets[0], renumbered=fmt.format == "psse")
        return targets[: len(made)], list(dict.fromkeys(notes))
    finally:
        remove_tree(scratch)


@dataclass
class _PowerFlow:
    """The power flow of the case, as :func:`run_on_engine` is asked for one."""

    routine: str = "pflow"
    options: dict[str, Any] = field(default_factory=dict)
    engine_options: dict[str, dict[str, Any]] = field(default_factory=dict)
    load_model: Literal["impedance", "power"] | None = None
    disturbances: list[Disturbance] | None = None


async def _with_every_output(
    manager: SessionManager, session_id: str, fmt: ExportFormat, exchange: dict[str, Any]
) -> tuple[dict[str, Any], list[str]]:
    """The case with the outputs a file of ``fmt`` cannot leave open, and what is said of them."""
    document = validate_case_document(exchange["document"])
    if fmt.format not in STATE_EVERY_OUTPUT or not open_beside_stated(document):
        return exchange, []
    engine = fmt.written_by or "andes"
    answer = await run_on_engine(manager, session_id, engine, _PowerFlow(), exchange)
    table = answer.document.tables.pflow if answer.document is not None else None
    given = (
        {unit.key: unit.p_mw for unit in table.generators}
        if table is not None and table.converged
        else None
    )
    document, notes = with_outputs(document, given)
    changed = document.model_dump(mode="json", by_alias=True)
    # Another case to an engine that writes the file, so it does not take it for the open one.
    return {**exchange, "document": changed, "fingerprint": f"{exchange['fingerprint']}-outputs"}, notes


async def _write(
    manager: SessionManager,
    session_id: str,
    fmt: ExportFormat,
    exchange: dict[str, Any],
    scratch: Path,
    name: str,
) -> tuple[list[Path], list[str]]:
    """Make the files in ``scratch`` and answer them with what they leave out.

    ``name`` is what the first of them will be called, for a format whose files name each other.
    """
    document = validate_case_document(exchange["document"])
    if fmt.format == "tensa":
        from tensa.engines.language.saved import save_workbook

        path = scratch / "export.xlsx"
        save_workbook(held_case_of(exchange), path)
        return [path], []
    if fmt.format == "psse":
        from tensa.engines.doc_raw import write_raw_document

        path = scratch / "export.raw"
        notes = write_raw_document(document, path)
        records = write_records(document)
        if not records.written:
            return [path], [*notes, *records.said()]
        beside = scratch / "export.dyr"
        beside.write_text(records.text, encoding="utf-8")
        notes = [note for note in notes if note != RAW_HOLDS_NO["dynamics"]]
        return [path, beside], [*notes, *records.said()]
    if fmt.format == "matpower":
        from tensa.engines.doc_matpower import write_matpower_document

        path = scratch / "export.m"
        return [path], write_matpower_document(document, path)
    if fmt.format == "tensa-case":
        path = scratch / "export.tensa.json"
        held = held_case_of(exchange)
        text = json.dumps(held.document.model_dump(mode="json", by_alias=True), indent=2, ensure_ascii=False)
        path.write_text(text + "\n", encoding="utf-8", newline="\n")
        anew = sum(open_case(held.document).handles.get(key) != own for key, own in held.handles.items())
        return [path], [_IDS_ANEW.format(anew)] if anew else []
    engine = fmt.written_by
    assert engine is not None
    path = scratch / f"export{fmt.extensions[0]}"
    side = await manager.side_session(session_id, engine)
    async with side.lock:
        if engine == "sienna":
            # From the document alone: nothing has to be simulated, so no model is refused.
            path = scratch / name
            answer = await manager.invoke(
                side.session_id,
                "export_case",
                {"path": str(path), "document": exchange["document"]},
                timeout=EXPORT_TIMEOUT,
            )
            parts = [path.with_name(path.name[: -len(".json")] + end) for end in fmt.extensions]
            return [file for file in parts if file.exists()], [str(note) for note in answer["notes"]]
        await manager.hand_over(side, exchange)
        notes = list(side.notes)
        if engine == "andes":
            arguments = {"format": fmt.extensions[0].removeprefix("."), "filename": str(path)}
            answer = await manager.invoke(
                side.session_id, "save_case", arguments, timeout=EXPORT_TIMEOUT
            )
            notes.extend(str(note) for note in answer.get("notes", []))
            # What the session was given beside its case is input of a run, not of the case.
            held = await manager.invoke(session_id, "list_disturbances", {})
            if held["neutral"]:
                notes.append(
                    "The disturbances added in the session are not in the file; Save system writes them."
                )
        else:
            answer = await manager.invoke(
                side.session_id, "export_case", {"path": str(path)}, timeout=EXPORT_TIMEOUT
            )
            notes.extend(str(note) for note in answer.get("notes", []))
    return [path], _of_the_file_written(fmt, document, notes)


def _of_the_file_written(
    fmt: ExportFormat, document: CaseDocument, notes: list[str]
) -> list[str]:
    """``notes`` with what the case has and the file does not, said of the file itself."""
    missing = (
        []
        if fmt.says_losses
        else [
            EXPORT_PARTS[part].lower() + _how_many(document, part)
            for part in beyond_the_network(document)
            if EXPORT_PARTS[part] in fmt.leaves_out
        ]
    )
    told = [note for note in notes if note != DYNAMICS_NOTE]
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
