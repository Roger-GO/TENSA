"""Loading, reloading, rebuilding and creating the case."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, cast

from tensa.core.case_edits import EMPTY_CASE, file_stamp
from tensa.core.case_events import CaseEvent, events_in_case
from tensa.core.codegen_cache import wait_for_background_warm
from tensa.core.disturbance import DisturbanceSpec
from tensa.core.edit_log import Op
from tensa.core.errors import (
    NoCaseLoadedError,
    SystemAlreadyLoadedError,
)
from tensa.core.wrapper.disturbances import DisturbanceMixin
from tensa.core.wrapper.results import TopologySnapshot
from tensa.core.wrapper.topology import TopologyMixin
from tensa.engines.case_doc import CaseDocument

if TYPE_CHECKING:
    from andes.system import System

    from tensa.core.wrapper import Wrapper
    from tensa.engines.andes.build import BuiltSystem
    from tensa.engines.language.held import Handle, HeldCase


def _without_vn(held: HeldCase) -> frozenset[int | str]:
    """The buses the case gives no rated voltage, for which ANDES fills in its own."""
    return frozenset(
        held.handles[bus.key][1] for bus in held.document.buses if bus.vn_kv is None
    )


class CaseMixin(TopologyMixin, DisturbanceMixin):
    """Everything that replaces or writes the System: load, reload, rebuild, adopt
    a rebuilt System, create a blank one, and what a file that is saved is written from."""

    def load_case(
        self, path: str | Path, addfiles: list[str | Path] | None = None
    ) -> TopologySnapshot:
        """Load an ANDES case file with ``setup=False`` so disturbances can be
        added before commit. Resets all wrapper state.

        Raises ``CaseLoadError`` on any failure (file not found, parse error,
        format detection failure). The wrapper survives the failure — a
        subsequent ``load_case`` call with a valid path works.
        """
        case_path = Path(path)
        resolved_addfiles: list[Path] | None = (
            [Path(a) for a in addfiles] if addfiles else None
        )
        # A reload calls this with the paths the session already holds. While the files are
        # as they were read, the case they gave is at hand, and so are the keys: they do not
        # change within a session. Files that changed are read again, with fresh keys, since
        # those read from the old content would be given to the new one's elements.
        stamp = tuple(file_stamp(file) for file in (case_path, *(resolved_addfiles or [])))
        if self._base is not None and self._read_from == stamp:
            from tensa.engines.language.held import follow_keys

            base = self._base
            ss = self._system_of(base, case_path.parent)
            follow_keys(self._key_book, base)
        else:
            from tensa.engines.open_file import read_case_file

            read = read_case_file(case_path, resolved_addfiles)
            base = read.held
            ss = self._system_of(base, case_path.parent, notify=True)
            self._identity = read.identity
            self._key_book = read.book
            self._key_notes_logged = 0
            self._read_from = stamp
        self._case_path = case_path
        self._addfiles = resolved_addfiles
        self._start_from(ss, base)
        # Every note of the keys is said once, here where the case is read.
        self.keys()
        return self._topology_snapshot_locked()

    def load_document(
        self,
        document: CaseDocument,
        handles: Mapping[str, Handle] | None = None,
        folder: Path | None = None,
    ) -> TopologySnapshot:
        """Open a case that is a document already. ``folder`` has the data files it names."""
        from tensa.engines.language.held import book_of, open_case

        base = open_case(document, handles)
        ss = self._system_of(base, folder, notify=True)
        self._identity = None
        self._key_book = book_of(base)
        self._key_notes_logged = 0
        self._read_from = None
        self._case_path = None
        self._addfiles = None
        self._start_from(ss, base)
        return self._topology_snapshot_locked()

    def _start_from(self, ss: System, base: HeldCase) -> None:
        """Make ``base``, and ``ss`` which was built from it, the open case with no edits.

        What was made on the System before is gone with it: the edits, the disturbances and
        the measurements of a state estimation, which go
        by the devices of that System.
        """
        self._ss = ss
        self._open(base)
        self._buses_without_vn = _without_vn(base)
        self._case_events = events_in_case(ss)
        self._setup_failed = False
        self._disturbance_log = []
        self._client_events = []
        self._restored_events = []
        self._se_measurements = None
        self._pflow_asked_for = None

    def _system_of(
        self, held: HeldCase, folder: Path | None = None, *, notify: bool = False
    ) -> System:
        """A new System, before ``setup()``, with what ANDES has a model for in ``held``.

        ``folder`` is where the data files the case names are: that of the case file, or the
        workspace. Touches nothing on the wrapper, so a caller can build a System and decide
        afterwards whether to keep it.
        """
        from tensa.engines.andes.build import build_system

        # Building the System is what makes ANDES generate code it lacks, so wait for
        # the server's background generation instead of running a second one.
        wait_for_background_warm()
        if folder is None:
            folder = self._case_path.parent if self._case_path is not None else self._workspace
        built = build_system(held.document, held.handles, None if folder is None else str(folder))
        if notify:
            log = logging.getLogger("tensa.notice")
            for text in built.left_out:
                log.warning("not in the runs of ANDES: %s", text)
            for text in built.notes:
                log.warning(text)
        return built.system

    def reload_case(self, *, keep_edits: bool = False) -> TopologySnapshot:
        """The current case again, in its state before any run.

        A case file's reload is the file again: the edits made since it was loaded
        (``self._edit_log``) are gone. With ``keep_edits`` it is the case as it stands, and
        so it is for a session that was started blank, which has no file.

        Either way the committed disturbances are gone: the new System has none, so the log
        of them is emptied with it.
        """
        if self._case_path is not None and not keep_edits:
            return self.load_case(
                self._case_path,
                addfiles=[str(a) for a in self._addfiles] if self._addfiles else None,
            )
        if self._base is None or self._held is None:
            raise NoCaseLoadedError(
                "no case has been loaded; call load_case() or create_blank() first"
            )
        self._adopt_system(
            self._system_of(self._held),
            held=self._held,
            edit_log=self._edit_log,
            redo_log=self._redo_log if keep_edits else [],
            disturbances=[],
            restored_events=[],
        )
        return self._topology_snapshot_locked()

    def _build_system(self, ops: Sequence[Op]) -> System:
        """A new System, before ``setup()``, of the case with ``ops`` made on it.

        Touches nothing on the wrapper. A caller builds the System it wants
        and swaps it in with ``_adopt_system`` once that worked, so a failure
        here leaves the session as it was.
        """
        return self._system_of(self._held_after(ops))

    def _follow(self, op: Op) -> None:
        """Make on the case the edit the System has just taken, and note it in the log.

        Where the case cannot take it the System is put back as it was, and the error raised.
        """
        try:
            held = self._held_after([*self._edit_log, op])
        except Exception:
            self._rebuild()
            raise
        self._move_to(held, [*self._edit_log, op], [])

    def _rebuild(self) -> None:
        """Put a new System in the place of the session's, from the case as it is."""
        self._adopt_system(
            self._system_of(self.held),
            held=self.held,
            edit_log=self._edit_log,
            redo_log=self._redo_log,
            disturbances=self._disturbance_log,
            restored_events=self._restored_events,
        )

    def _adopt_system(
        self,
        ss: System,
        *,
        held: HeldCase,
        edit_log: Sequence[Op],
        redo_log: Sequence[Op],
        disturbances: Sequence[DisturbanceSpec],
        restored_events: Sequence[CaseEvent],
    ) -> None:
        """Make ``ss``, which was built from ``held``, the session's System.

        ``disturbances`` are the pending ones the session keeps: each is added
        to ``ss`` again, since a System that was built afresh has none. If
        ANDES refuses one, the session is put back as it was and the error
        raised.
        """
        from tensa.engines.language.held import follow_keys

        before = self._state()
        self._ss = ss
        self._setup_failed = False
        self._move_to(held, edit_log, redo_log)
        self._buses_without_vn = _without_vn(held)
        # Read before a pending disturbance is added back: what ``ss`` holds
        # now is what the case file defines, less what a delete removed.
        self._case_events = events_in_case(ss)
        self._disturbance_log = []
        self._client_events = []
        self._restored_events = list(restored_events)
        self._se_measurements = None
        try:
            for spec in disturbances:
                self.add_disturbance(spec)
        except Exception:
            self._put_back(before)
            raise
        follow_keys(self._key_book, held)

    def create_blank(
        self, *, replace: bool = False, freq_hz: float = 60.0, base_mva: float = 100.0
    ) -> TopologySnapshot:
        """Create a brand-new empty ``andes.System()`` for this session.

        409s if a System is already loaded, unless ``replace`` says to put the new one in
        its place, which is what a load of another case does. Everything that belongs to
        the System before goes with it, so the new one starts from zero.
        """
        if self._ss is not None and not replace:
            raise SystemAlreadyLoadedError(
                "a System is already loaded; send replace to put an empty one in its "
                "place, or open a fresh session"
            )

        from tensa.engines.keys import KeyBook
        from tensa.engines.language.held import HeldCase

        base = HeldCase(EMPTY_CASE.model_copy(update={"freq_hz": freq_hz, "base_mva": base_mva}))
        self._case_path = None
        self._addfiles = None
        # A blank system has no file, so no identity, and a fresh book.
        self._identity = None
        self._key_book = KeyBook()
        self._key_notes_logged = 0
        self._read_from = None
        self._start_from(self._system_of(base), base)
        return self._topology_snapshot_locked()

    def _case_document(self) -> CaseDocument:
        from tensa.engines.andes.case_doc import build_case_document

        return build_case_document(cast("Wrapper", self))

    def _as_solved(self) -> CaseDocument:
        from tensa.engines.andes.exchange import at_operating_point

        return at_operating_point(cast("Wrapper", self), self._case_document())

    def _system_to_write(self, built: BuiltSystem) -> System:
        # The session's own has the disturbances it was given, which a new file keeps.
        return self._require_loaded()

    def _holds_disturbances(self) -> bool:
        return bool(self._disturbance_log or self._restored_events)
