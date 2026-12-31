"""The open case of a session.

A session holds one system, in TENSA's own language (``tensa.engines.language.held``), and it
belongs to no engine. This module is that system: a case file, a document or an empty case is
opened here, changed, saved and kept in a snapshot, its topology and its keys are read here, and
the disturbances of the next run are held here. No engine takes part in any of it, so a case no
engine could run opens and can be put right.

An engine makes a system of its own of the case when a run needs one, and makes it again once the
case, or what happens to it, is no longer what it was made of (:meth:`OpenCase._stands`).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from tensa.core.case_bundle import CaseBundles
from tensa.core.case_disturbances import Pending
from tensa.core.case_edits import (
    EMPTY_CASE,
    add_op,
    bound_to,
    case_events,
    check_profile_path,
    deleted_disturbance,
    dropped_with,
    edit_op,
    entry_at,
    file_stamp,
    filled_values,
    put_back,
    require_asked,
    require_params,
    topology_of,
)
from tensa.core.case_events import CaseEvent
from tensa.core.edit_log import AddOp, DeleteOp, FillOp, Op, step_of
from tensa.core.errors import (
    ElementNotFoundError,
    ElementValidationError,
    SystemAlreadyLoadedError,
)
from tensa.core.esd1 import MODEL as ESD1_MODEL
from tensa.core.esd1 import log_base_notice
from tensa.core.profiles import store_profile
from tensa.engines.andes.events import EVENT_KINDS
from tensa.engines.case_doc import CaseDocument, system_base
from tensa.engines.exchange import Exchange, fingerprint
from tensa.engines.keys import KeyBook
from tensa.engines.language import kinds
from tensa.engines.language.held import (
    Handle,
    HeldCase,
    apply_op,
    as_dict,
    book_of,
    follow_keys,
    open_case,
)

if TYPE_CHECKING:
    from tensa.core.wrapper.results import (
        DeleteResult,
        FillResult,
        TopologyEntry,
        TopologySnapshot,
    )

_log = logging.getLogger("tensa.notice")

#: The case and what happens to it, as a system of an engine was made of them.
Stand = tuple[HeldCase | None, list[Pending], bool]


def of_the_same(stand: Stand | None, old: HeldCase | None, new: HeldCase) -> Stand | None:
    """``stand`` with ``new`` for the case, where that was ``old``."""
    return (new, *stand[1:]) if stand is not None and stand[0] is old else stand


class OpenCase(CaseBundles):
    """One session's case, with its edits and the disturbances of its next run."""

    def __init__(
        self,
        *,
        workspace: str | Path | None = None,
        session_id: str | None = None,
        owner_pid: int | None = None,
    ) -> None:
        self._workspace = Path(workspace) if workspace is not None else None
        # The session's scratch folder is ``<workspace>/.sessions/<session_id>``.
        self._session_id = session_id
        self._owner_pid = owner_pid
        self._case_path = None
        self._addfiles = None
        self._read_from = None
        #: Where the data files the case names are, for a case that came without its file.
        self._folder: Path | None = None
        self.save_notes = []
        self.file_differs = False
        self._open(None)
        self._key_book = KeyBook()
        self._start_disturbances()
        self._ran_on: Stand | None = None
        #: The case an engine with a process of its own was handed for a run.
        self._handed: Stand | None = None

    # ---- what an engine's system is made of -----

    def _stand(self) -> Stand:
        """The case as it stands, with what happens to it."""
        return (self._held, self._pending, self._events_act)

    def _stands(self, stand: Stand | None) -> bool:
        """Whether the case is still what ``stand`` was. A change that is taken back is none."""
        if stand is None or stand[0] is not self._held:
            return False
        return stand[1] == self._pending and stand[2] == self._events_act

    def note_run(self) -> None:
        """Something has run on the case as it stands, in whatever engine."""
        self._ran_on = self._stand()

    def hand_out(self) -> None:
        """An engine takes the case as it stands for a run, which it may still refuse."""
        self._handed = self._stand()

    def note_run_of_handed(self) -> None:
        """The run the case was handed out for begins. It is of the case as it stood then."""
        self._ran_on = self._handed

    def _rename(self, held: HeldCase) -> None:
        """Have the open case be ``held``, the same system under another name, which takes
        nothing from what has run on it."""
        self._ran_on = of_the_same(self._ran_on, self._held, held)
        self._handed = of_the_same(self._handed, self._held, held)
        super()._rename(held)

    @property
    def has_run(self) -> bool:
        """Whether anything has run on the case as it stands."""
        return self._stands(self._ran_on)

    def exchange(self) -> dict[str, Any]:
        """The case and what happens to it, as every engine is handed them
        (``tensa.engines.exchange``). The case is left as it is."""
        document, folder, held = self.case_document(), self._data_folder(), as_dict(self.held)
        acting, notes = self.acting()
        return Exchange(
            document=document.model_dump(mode="json", by_alias=True),
            held=held,
            fingerprint=fingerprint(held),
            acting=acting,
            acting_notes=notes,
            case_path=None if self._case_path is None else str(self._case_path),
            folder=None if folder is None else str(folder),
        ).as_dict()

    def _data_folder(self) -> Path | None:
        """Where a file the case names is looked for."""
        if self._folder is not None:
            return self._folder
        return self._case_path.parent if self._case_path is not None else self._workspace

    # ---- opening a case -----

    def load_case(
        self, path: str | Path, addfiles: Sequence[str | Path] | None = None
    ) -> TopologySnapshot:
        """Open a case file of any program TENSA reads (``tensa.engines.open_file``), with the
        dynamic data files that go with it.

        A file that cannot be read raises ``CaseLoadError``, and the case open before stays.
        """
        from tensa.engines.open_file import read_case_file

        path = Path(path)
        added = [Path(file) for file in addfiles or []] or None
        # While the files are as they were read, the case they gave is at hand, with its keys,
        # which do not change within a session. Files that changed are read again, with fresh
        # keys, since those of the old content would go to the new one's elements.
        stamp = tuple(file_stamp(file) for file in (path, *(added or [])))
        if self._base is not None and self._read_from == stamp:
            base, book, problems = self._base, self._key_book, []
            follow_keys(book, base)
        else:
            read = read_case_file(path, added)
            base, book = read.held, read.book
            follow_keys(book, base)
            problems = list(book.problems)
        self._start_from(base, book)
        self._case_path, self._addfiles, self._read_from = path, added, stamp
        for problem in problems:
            _log.warning("keys: %s", problem)
        return self.topology_snapshot()

    def load_document(
        self,
        document: CaseDocument,
        handles: Mapping[str, Handle] | None = None,
        folder: Path | None = None,
    ) -> TopologySnapshot:
        """Open a case that is a document already. ``folder`` has the data files it names."""
        base = open_case(document, handles)
        self._start_from(base, book_of(base))
        self._folder = folder
        return self.topology_snapshot()

    def create_blank(
        self, *, replace: bool = False, freq_hz: float = 60.0, base_mva: float = 100.0
    ) -> TopologySnapshot:
        """Start a case with nothing in it. Refused where one is open, unless ``replace``."""
        if self._held is not None and not replace:
            raise SystemAlreadyLoadedError(
                "a system is already open; send replace to put an empty one in its "
                "place, or open a fresh session"
            )
        base = HeldCase(EMPTY_CASE.model_copy(update={"freq_hz": freq_hz, "base_mva": base_mva}))
        self._start_from(base, KeyBook())
        return self.topology_snapshot()

    def _start_from(self, base: HeldCase, book: KeyBook) -> None:
        """Make ``base`` the open case, of no file, with no edits and nothing pending."""
        self._open(base)
        self._key_book = book
        self._case_path = None
        self._addfiles = None
        self._read_from = None
        self._folder = None
        self._start_disturbances()
        self._forget_runs()

    def _forget_runs(self) -> None:
        """Have the case as it is before anything has run on it."""
        self._ran_on = None

    def reload_case(self, *, keep_edits: bool = False) -> TopologySnapshot:
        """The current case again, in its state before any run, with no disturbance pending.

        A case file's reload is the file again, without the edits made since. With
        ``keep_edits`` it is the case as it stands, and so it is for one that has no file.
        """
        if self._case_path is not None and not keep_edits:
            return self.load_case(self._case_path, self._addfiles)
        self.held  # noqa: B018 - no case is the first refusal
        if not keep_edits:
            self._redo_log = []
        self.clear_disturbances()
        self._events_act = True
        self._forget_runs()
        return self.topology_snapshot()

    # ---- the case as it stands -----

    def topology_snapshot(self) -> TopologySnapshot:
        """The open case as a topology lists it, with the events a run would go through and the
        edits ``undo_last_edit`` and ``redo_edit`` would act on."""
        snapshot = topology_of(self.held)
        if self.has_run:
            snapshot.state = "committed"
        snapshot.events = [*snapshot.events, *self._restored_events]
        snapshot.undo = step_of(self._edit_log[-1]) if self._edit_log else None
        snapshot.redo = step_of(self._redo_log[-1]) if self._redo_log else None
        return snapshot

    def keys(self) -> KeyBook:
        """The keys of the open case's elements, which name each the same way in every engine."""
        self.held  # noqa: B018 - no case is the first refusal
        return self._key_book

    # ---- changing the case -----

    def _change(
        self,
        held: HeldCase,
        edit_log: Sequence[Op],
        redo_log: Sequence[Op],
        pending: list[Pending] | None = None,
        restored: list[CaseEvent] | None = None,
    ) -> None:
        """Make ``held``, which is the case with ``edit_log`` made on it, the open one."""
        if pending is not None:
            self._pending = pending
        if restored is not None:
            self._restored_events = restored
        self._move_to(held, edit_log, redo_log)
        follow_keys(self._key_book, held)

    def _record(self, op: Op) -> None:
        """Make an edit on the case, as the last of its log."""
        ops = [*self._edit_log, op]
        self._change(self._held_after(ops), ops, [])

    def _entry(self, key: str) -> TopologyEntry:
        entry = entry_at(self.held, key)
        assert entry is not None  # noqa: S101 - an element that was just written
        return entry

    def _check_values(self, kind: str, idx: Any, params: Mapping[str, Any]) -> None:
        """What is asked of the values of an element beyond the catalogue, once they are known."""
        if kind == "TimeSeries":
            check_profile_path(params.get("path"), self._data_folder(), self._workspace)
        if kind == ESD1_MODEL and "Sn" in params:
            log_base_notice(idx, params["Sn"], system_base(self.held.document))

    def add_element(self, model: str, params: dict[str, Any]) -> TopologyEntry:
        """Add an element of any kind to the case."""
        held = self.held
        self._require_room_in_edit_log()
        require_params(model, params)
        op = add_op(held, model, params)
        self._check_values(model, op.params["idx"], op.params)
        self._record(op)
        return self._entry(op.key or self.held.keys[(model, str(op.params["idx"]))])

    def edit_element(self, model: str, idx: int | str, params: dict[str, Any]) -> TopologyEntry:
        """Change params of an element."""
        held = self.held
        require_params(model, params)
        self._require_room_in_edit_log()
        op = edit_op(held, model, idx, params)
        self._check_values(model, op.idx, op.params)
        key = held.keys[(model, str(op.idx))]
        self._record(op)
        return self._entry(key)

    # ---- the elements with a way of their own to be added -----

    def _of_kind(self, kind: str) -> list[TopologyEntry]:
        """Every element of one kind, in the order of the case."""
        return [self._entry(key) for key, (model, _) in self.held.handles.items() if model == kind]

    def add_pmu(self, bus_idx: int | str, Ta: float = 0.05, Tv: float = 0.05) -> TopologyEntry:
        """Put a phasor measurement unit on a bus. ``Ta`` and ``Tv`` are the time constants, in
        seconds, of its angle and of its voltage."""
        return self.add_element("PMU", {"bus": bus_idx, "Ta": float(Ta), "Tv": float(Tv)})

    def list_pmus(self) -> list[TopologyEntry]:
        """The phasor measurement units of the case."""
        return self._of_kind("PMU")

    def delete_pmu(self, idx: int | str) -> None:
        """Take a phasor measurement unit out of the case."""
        self.delete_element("PMU", idx)

    def upload_profile(self, filename: str, content_bytes: bytes) -> str:
        """Keep a profile in the workspace, for a ``TimeSeries``, and answer its path."""
        return store_profile(self._workspace, filename, content_bytes)

    def add_timeseries(
        self,
        *,
        profile_path: str,
        sheet: str,
        fields: str,
        model: str,
        dev: int | str,
        dests: str,
        tkey: str = "t",
        mode: int = 1,
    ) -> TopologyEntry:
        """Have the ``dests`` of an element follow the columns ``fields`` of a profile, whose
        times are in its column ``tkey``."""
        if int(mode) != 1:
            raise ElementValidationError(
                "a profile is read at the times it has (mode 1). No engine takes the values "
                "between them (mode 2)"
            )
        if self.held.key_of(model, dev) is None:
            raise ElementValidationError(f"the case has no {model} with idx={dev!r} for the TimeSeries")
        return self.add_element(
            "TimeSeries",
            {
                "mode": 1,
                "path": str(profile_path),
                "sheet": str(sheet),
                "fields": str(fields),
                "tkey": str(tkey),
                "model": str(model),
                "dev": dev,
                "dests": str(dests),
            },
        )

    def list_timeseries(self) -> list[TopologyEntry]:
        """The time series of the case."""
        return self._of_kind("TimeSeries")

    def delete_timeseries(self, idx: int | str) -> None:
        """Take a time series out of the case."""
        self.delete_element("TimeSeries", idx)

    def fill_values(self, values: Mapping[str, Mapping[str, Any]]) -> FillResult:
        """Put values into the case by key and field of the case document, all or none.

        They are one entry of the edit log, so one undo takes them back. Raises ``FillError``
        with what is wrong of each value that cannot be taken. The answer says whether something
        had run on the case, whose results are then of another one.
        """
        from tensa.core.wrapper.results import FillResult

        before = self.held
        self._require_room_in_edit_log()
        given = {key: dict(fields) for key, fields in values.items() if fields}
        if not given:
            raise ElementValidationError("there is no value to fill in")
        op = FillOp(given)
        held = apply_op(before, op)
        filled = filled_values(before, given)
        reset = self.has_run
        self._change(held, [*self._edit_log, op], [])
        return FillResult(self.topology_snapshot(), filled, reset)

    def undo_last_edit(self) -> TopologySnapshot:
        """Take back the last edit. One of a delete brings back the disturbances it took along.

        Refused when there is none, and when the edit added an element a pending disturbance now
        acts on.
        """
        held = self.held
        if not self._edit_log:
            raise ElementValidationError("no edits to undo")
        op, kept = self._edit_log[-1], self._edit_log[:-1]
        before = self._held_after(kept)
        pending, restored = list(self._pending), list(self._restored_events)
        if isinstance(op, AddOp):
            key = held.keys[(op.model, str(op.params["idx"]))]
            acting = [item for item in pending if self._acts_on(item, {key})]
            if acting:
                raise ElementValidationError(
                    f"cannot undo the addition of {op.model} {op.params['idx']!r}: "
                    f"{len(acting)} pending disturbance(s) act on it. Reload the "
                    "case to clear them first"
                )
        elif isinstance(op, DeleteOp):
            put_back(op, pending, restored, lambda item: self._event_of(item, before))
        self._change(before, kept, [*self._redo_log, op], pending, restored)
        return self.topology_snapshot()

    def redo_edit(self) -> TopologySnapshot:
        """Put back the edit ``undo_last_edit`` took back last. A delete takes what it took the
        first time, and is refused over anything else that has come to depend on the element."""
        self.held  # noqa: B018 - no case is the first refusal
        if not self._redo_log:
            raise ElementValidationError("no edits to redo")
        op, remaining = self._redo_log[-1], self._redo_log[:-1]
        if isinstance(op, DeleteOp):
            self._delete(op.model, op.idx, cascade=True, again=op)
            self._redo_log = remaining
        else:
            ops = [*self._edit_log, op]
            self._change(self._held_after(ops), ops, remaining)
        return self.topology_snapshot()

    def delete_element(self, model: str, idx: int | str, *, cascade: bool = False) -> DeleteResult:
        """Delete an element of the case, or one of its events.

        What cannot stay without it (the devices that name it, the events and the pending
        disturbances that act on any of those) is listed in the refusal
        (``ElementHasDependentsError``), or goes with it with ``cascade``.
        """
        self.held  # noqa: B018 - no case is the first refusal
        self._require_room_in_edit_log()
        result = self._delete(model, idx, cascade=cascade)
        self._redo_log = []
        return result

    def _delete(
        self, model: str, idx: int | str, *, cascade: bool, again: DeleteOp | None = None
    ) -> DeleteResult:
        from tensa.core.wrapper.results import DeleteResult

        held = self.held
        if model not in kinds() and model not in EVENT_KINDS:
            raise ElementValidationError(f"unknown model {model!r}")
        key = held.keys.get((model, str(idx)))
        if key is None:
            if any(item.device == (model, str(idx)) for item in self._pending):
                raise ElementValidationError(
                    f"{model} {idx!r} is a disturbance of the next run, not part of the case. "
                    "Clear the disturbances of the session to take it off"
                )
            raise ElementNotFoundError(f"no {model} with idx={idx!r}")
        target = held.handles[key]
        elements, events = bound_to(held, key)
        going = {key, *elements}
        dropped, kept_restored = dropped_with(
            [(item, self._event_of(item)) for item in self._pending],
            self._restored_events,
            [self._acts_on(item, going) for item in self._pending],
        )
        listed = case_events(held)
        told = [
            (held.handles[one], deleted_disturbance(listed[one][0], "case", fires=listed[one][1]))
            for one in events
            if one in listed
        ]
        told_dropped = [
            (
                one,
                deleted_disturbance(
                    self._event_of(one.spec),
                    "committed" if one.restored_position is None else "restored",
                ),
            )
            for one in dropped
        ]
        entries = [entry for one in elements if (entry := entry_at(held, one)) is not None]
        require_asked(target, entries, told, told_dropped, cascade=cascade, again=again)
        own = entry_at(held, key)
        # The dependents go before what they depend on, the case's events first of all, so no
        # entry of the log leaves a reference to nothing.
        op = DeleteOp(
            model=target[0],
            idx=target[1],
            devices=(
                *(held.handles[one] for one in events),
                *(held.handles[one] for one in reversed(elements)),
                target,
            ),
            dropped=tuple(dropped),
        )
        ops = [*self._edit_log, op]
        gone = {one.position for one in dropped}
        self._change(
            self._held_after(ops),
            ops,
            self._redo_log,
            [item for at, item in enumerate(self._pending) if at not in gone],
            kept_restored,
        )
        return DeleteResult(
            topology=self.topology_snapshot(),
            deleted=[*entries, *([own] if own is not None else [])],
            disturbances=[one for _, one in (*told, *told_dropped)],
        )


__all__ = ["OpenCase", "Stand"]
