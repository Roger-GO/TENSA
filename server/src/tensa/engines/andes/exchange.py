"""Export an ANDES session's case for the other engines."""

from __future__ import annotations

import hashlib
import math
import os
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING, Any

from tensa.core.case_events import event_from_spec
from tensa.core.disturbance import FaultSpec
from tensa.core.dyr_writer import write_dyr
from tensa.core.errors import AndesAppError
from tensa.engines.andes.case_doc import at_power_flow, build_case_document, neutral_events
from tensa.engines.case_doc import CaseDocument
from tensa.engines.doc_raw import RAW_HOLDS_NO
from tensa.engines.exchange import (
    Exchange,
    as_disturbance,
    exchange_directory,
    fingerprint,
    write_common,
)
from tensa.engines.file_numbers import numbered_for_files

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


def names_for_dyr(wrapper: Wrapper, document: CaseDocument) -> dict[str, dict[Any, Any]]:
    """What the RAW file of ``document`` calls the generators and the buses of the System."""
    book = wrapper.keys()
    written = numbered_for_files(document)
    ids: dict[Any, Any] = {record.key: record.id for record in written.generators}
    numbers: dict[Any, Any] = {record.key: record.number for record in written.buses}

    def by_idx(names: dict[Any, Any]) -> dict[Any, Any]:
        return {entry.idx: name for key, name in names.items() if (entry := book.entry_of(key))}

    return {"generator_ids": by_idx(ids), "bus_numbers": by_idx(numbers)}


def at_operating_point(wrapper: Wrapper, document: CaseDocument) -> CaseDocument:
    """``document`` with the voltages and outputs of the power flow, where one has converged.

    After a time-domain run the System stands at the end of it, which is no power flow, and
    the document keeps what the case says. So does a generator a machine has taken over, which
    ANDES switches off when a run is prepared, its output with it.
    """
    ss = wrapper._require_loaded()  # noqa: SLF001
    if not at_power_flow(ss):
        return document
    book = wrapper.keys()
    base = float(ss.config.mva)
    voltage = {
        str(idx): (float(v), math.degrees(float(a)))
        for idx, v, a in zip(ss.Bus.idx.v, ss.Bus.v.v, ss.Bus.a.v, strict=True)
    }
    output = {
        str(idx): (float(p) * base, float(q) * base)
        for model in (ss.PV, ss.Slack)
        if model.n
        for idx, u, p, q in zip(model.idx.v, model.u.v, model.p.v, model.q.v, strict=True)
        if u
    }

    def held(record: Any, values: dict[str, tuple[float, float]], *names: str) -> Any:
        entry = book.entry_of(record.key)
        found = values.get(str(entry.idx)) if entry is not None else None
        if found is None or not all(math.isfinite(value) for value in found):
            return record
        return record.model_copy(update=dict(zip(names, found, strict=True)))

    buses = [held(bus, voltage, "v_pu", "angle_deg") for bus in document.buses]

    return document.model_copy(
        update={
            "buses": buses,
            "generators": [held(g, output, "p_mw", "q_mvar") for g in document.generators],
        }
    )


def export_exchange(wrapper: Wrapper, directory: str) -> dict[str, Any]:
    """Write the case without changing the System, disturbances or edit log."""
    try:
        target = exchange_directory(wrapper._workspace, wrapper._session_id, directory)  # noqa: SLF001
    except ValueError as exc:
        raise AndesAppError(str(exc)) from exc
    document = build_case_document(wrapper)
    raw, matpower, notes, matpower_notes = write_common(document, target)

    # Rebuilding from the file and edit log leaves session disturbances out;
    # case events remain part of the case, as they should.
    system = wrapper._build_system(wrapper._edit_log)  # noqa: SLF001
    dyr_path = target / "exchange.dyr"
    report = write_dyr(system, dyr_path, **names_for_dyr(wrapper, document))
    dynamics_notes = [
        f"{skipped.model} {skipped.idx} has no PSS/E reader entry and was not written"
        for skipped in report.skipped
    ]
    dynamics_notes.extend(report.notes)
    notes.extend(dynamics_notes)
    dyr_bytes = dyr_path.read_bytes()
    dyr: Path | None = dyr_path if report.records else None
    if dyr is None:
        dyr_path.unlink(missing_ok=True)
    else:
        notes = [note for note in notes if note != RAW_HOLDS_NO["dynamics"]]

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

    acting, acting_notes = _acting(wrapper, snapshot)
    answer = Exchange(
        document=document.model_dump(mode="json", by_alias=True),
        raw=str(raw),
        dyr=str(dyr) if dyr is not None else None,
        matpower=str(matpower) if matpower is not None else None,
        native=native,
        fingerprint=fingerprint(document, dyr_bytes),
        notes=notes,
        matpower_notes=matpower_notes,
        dynamics_notes=dynamics_notes,
        case_path=str(case_path) if case_path is not None else None,
        acting=acting,
        acting_notes=acting_notes,
    )
    return answer.as_dict()


def _acting(wrapper: Wrapper, snapshot: Any) -> tuple[list[dict[str, Any]], list[str]]:
    """The case's events and the session's disturbances, as study disturbances."""
    ss = wrapper._ss  # noqa: SLF001
    session = [(event_from_spec(spec), spec) for spec in wrapper.list_disturbances()]
    impedances = {id(event): (spec.rf, spec.xf) for event, spec in session if isinstance(spec, FaultSpec)}
    events = [event for event in snapshot.events if event.source == "case"]
    notes: list[str] = []
    told: list[dict[str, Any]] = []
    # One list, because a second toggle of a device undoes the first whoever added it.
    for event, neutral in neutral_events([*events, *(event for event, _ in session)], wrapper, ss, notes):
        if id(event) in impedances:
            neutral["r_pu"], neutral["x_pu"] = impedances[id(event)]
        told.append(as_disturbance(neutral))
    return told, notes


__all__ = ["at_operating_point", "export_exchange", "names_for_dyr"]
