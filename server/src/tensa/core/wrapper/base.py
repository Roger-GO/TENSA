"""The state the Wrapper's parts share, and the scrubber for ANDES messages."""

from __future__ import annotations

import contextlib
import functools
import re
import weakref
from collections import deque
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, Concatenate

from tensa.core.case_events import CaseEvent
from tensa.core.disturbance import BOLTED_FAULT_PU, DisturbanceSpec
from tensa.core.edit_log import DeviceRef, Op
from tensa.core.errors import AndesAppError, NoCaseLoadedError, SetupFailedError
from tensa.core.klu_pattern import factorise_new_patterns
from tensa.core.pflow_options import give_fixed_q
from tensa.core.tds_controllers import ControllerBank
from tensa.core.unit_data import UnitKey, unit_fact
from tensa.engines.angle_limits import angle_limits
from tensa.engines.keys import KeyBook

if TYPE_CHECKING:
    from andes.system import System

    from tensa.core.pflow_options import PflowSettings
    from tensa.engines.angle_limits import AngleLimit
    from tensa.engines.case_facts import GeneratorOpFact
    from tensa.engines.identity import CaseIdentity
    from tensa.engines.language.held import HeldCase

#: A file as it was when it was read: its path, its modification time and its size.
FileStamp = tuple[Path, int, int]
#: How many edits can be taken back without applying the ones before them again.
_STATES_KEPT = 100


class WrapperBase:
    """The state every part of the Wrapper shares, and the two checks that
    routines begin with: a System is loaded, and ``setup()`` has run.

    The routines live in the sibling modules as mixins over this class; ``Wrapper``
    (``tensa.core.wrapper``) puts them together."""

    def __init__(
        self,
        *,
        workspace: str | Path | None = None,
        session_id: str | None = None,
        owner_pid: int | None = None,
    ) -> None:
        self._ss: System | None = None
        self._case_path: Path | None = None
        self._addfiles: list[Path] | None = None
        # The buses the loaded case file gives no ``Vn`` (ANDES fills in 110 kV),
        # worked out when the case is loaded: ANDES forgets it at ``setup()``.
        self._buses_without_vn: frozenset[int | str] = frozenset()
        # The ``Fault`` / ``Toggle`` / ``Alter`` devices the loaded case file
        # defines, read when it is loaded, before anything is added to the System.
        self._case_events: list[CaseEvent] = []
        # The disturbances a bundle import or snapshot restore replayed onto the
        # System, which the client never scheduled. Emptied with every new System.
        self._restored_events: list[CaseEvent] = []
        self._setup_failed: bool = False
        # ``_workspace`` is the per-launch workspace directory (the same one
        # the CLI hands the FastAPI app). Snapshot files (Unit 7) live under
        # ``<workspace>/snapshots/<case_basename>/``. ``None`` is honoured
        # by the snapshot routes — they 409 with an actionable message —
        # so the wrapper itself stays usable in pure unit tests that
        # don't touch the snapshot surface.
        self._workspace: Path | None = (
            Path(workspace) if workspace is not None else None
        )
        # ``_edit_log`` records, in order, every element added, changed or
        # deleted since the case was loaded (``tensa.core.edit_log``). The
        # pre-setup System is always the case file, or an empty System, with
        # this log applied: that is how an edit is taken back, how an element
        # of the case file is deleted, and how a blank session (which has no
        # file) comes back from ``reload_case``. It holds at most
        # ``EDIT_LOG_MAX`` entries; an edit past that is refused, since a
        # dropped entry would change what the next rebuild gives.
        self._edit_log: list[Op] = []
        # The open case itself, as TENSA's own document (``tensa.engines.language.held``): what
        # the file gave, and that with the log applied. The System is built from the second.
        # ``_held_before`` has it as it was before each of the last edits, newest last, so
        # that taking one back does not apply the whole log again.
        self._base: HeldCase | None = None
        self._held: HeldCase | None = None
        self._held_before: deque[HeldCase] = deque(maxlen=_STATES_KEPT)
        # The edits ``undo_last_edit`` took back, newest last, for ``redo_edit``.
        # A new edit empties it.
        self._redo_log: list[Op] = []
        # The ``Fault`` / ``Toggle`` / ``Alter`` devices ``add_disturbance`` put
        # on the current System. Every other device of those models came with
        # the case file, which is what tells the two apart when one is deleted.
        self._client_events: list[DeviceRef] = []
        # The disturbances the next run has, in the order they were added. They are put on
        # every System built from the case, until a load, a reload or
        # ``clear_disturbances`` empties the list. A snapshot keeps them.
        self._disturbance_log: list[DisturbanceSpec] = []
        # ``_se_measurements`` holds the in-memory ``Measurements`` object
        # populated by ``generate_measurements_from_pflow`` (Unit 13). The
        # two-step SE flow (generate → run) keeps the measurement count
        # visible to the UI before the (potentially slow) iteration cost,
        # and lets the user re-run SE against the same measurement set
        # without regenerating noise. Reset on ``load_case`` /
        # ``reload_case`` because a new System invalidates the cached
        # measurement model references.
        self._se_measurements: object | None = None
        # The session's scratch folder is ``<workspace>/.sessions/<session_id>``.
        self._session_id: str | None = session_id
        self._owner_pid: int | None = owner_pid
        # The controllers of the last time-domain run that had any (see
        # ``tensa.core.tds_controllers``), kept so a run that carries on where
        # that one stopped carries its controllers on too. It holds their state
        # and no reference to the System.
        self._controller_bank: ControllerBank | None = None
        # The identity of the case file (``tensa.engines.identity``) and the
        # book of the keys assigned from it (``tensa.engines.keys``): how every
        # element is named the same in every engine. Both live as long as the
        # case does: a reload, an undo, a redo and a delete keep them, since a
        # key never changes within a session; a new case or a blank system
        # starts a fresh book.
        self._identity: CaseIdentity | None = None
        self._key_book: KeyBook = KeyBook()
        # What the file of the last ``save_case`` does not hold of the case, for the answer
        # to the save.
        self.save_notes: list[str] = []
        # How many of the book's problem notes have been logged already, so a
        # note is logged once however often ``keys`` is called.
        self._key_notes_logged: int = 0
        # The files ``_base``, the identity and the book were read from, each as its path,
        # its modification time and its size: a load of others, or of these after one changed
        # on disk, reads them afresh; a reload of the unchanged files does not.
        self._read_from: tuple[FileStamp, ...] | None = None
        # The settings of the last power flow ``run_pflow`` ran, with the System it
        # ran on (held weakly, so a System that was replaced is not kept alive). An
        # eigenvalue sweep solves the power flow of each System it builds with them,
        # so its points are taken at the operating point the session has.
        self._pflow_settings: tuple[weakref.ref[System], PflowSettings] | None = None
        # The settings of the last power flow the session asked for on this case, whatever
        # System it was solved on: what the next one is solved with where an analysis needs it.
        self._pflow_asked_for: PflowSettings | None = None

    def _require_loaded(self) -> System:
        if self._ss is None:
            raise NoCaseLoadedError("no case has been loaded")
        return self._ss

    @property
    def held(self) -> HeldCase:
        """The open case as TENSA's own document, with the edits of the session."""
        if self._held is None:
            raise NoCaseLoadedError("no case has been loaded")
        return self._held

    def keys(self) -> KeyBook:
        """The keys of the loaded case's elements, assigning any not yet keyed.

        A key names an element the same way in every engine (section 4 of
        ``design/multiengine/spec.md``). Entries whose element is gone from the
        System (a delete rebuilt it without them) are dropped first, so a
        handle that comes back is keyed afresh; every other key is stable, and
        calling this twice changes nothing. A problem the assignment notes is
        logged once as a ``tensa.notice`` warning.
        """
        import logging

        from tensa.core.wrapper.beyond import handles_in
        from tensa.engines.andes.keys import assign_andes_keys

        ss = self._require_loaded()
        handles: set[tuple[str, str]] = set()
        if self._held is not None:
            handles.update(handles_in(self._held))
        models = getattr(ss, "models", None)
        if models is not None:
            for model_name, model in models.items():
                idx_var = getattr(model, "idx", None)
                values = getattr(idx_var, "v", None)
                if values is None:
                    continue
                try:
                    for value in list(values):
                        handles.add((model_name, str(value)))
                except TypeError:
                    continue
        self._key_book.retain(handles)
        self._key_book.know_also(self._stand_ins())
        assign_andes_keys(ss, self._identity, self._key_book)
        problems = self._key_book.problems
        if len(problems) > self._key_notes_logged:
            log = logging.getLogger("tensa.notice")
            for note in problems[self._key_notes_logged :]:
                log.warning("keys: %s", note)
            self._key_notes_logged = len(problems)
        return self._key_book

    def _stand_ins(self) -> dict[str, tuple[str, int | str]]:
        """The model and the idx in the System of each element ANDES runs as another kind."""
        from tensa.engines.andes.stand_ins import stand_ins

        return {} if self._held is None else stand_ins(self._held.document, self._held.handles)

    def units(self) -> dict[UnitKey, GeneratorOpFact]:
        """What each static generator costs and how it may move, by its model and its idx as
        text."""
        if self._held is None:
            return {}
        handles = self._held.handles
        return {
            (handles[unit.key][0], str(handles[unit.key][1])): fact
            for unit in self._held.document.generators
            if (fact := unit_fact(unit)) is not None
        }

    def angle_limits(self) -> dict[str, AngleLimit]:
        """The limits of the angle across a branch, by the idx of the ``Line`` as text."""
        if self._held is None:
            return {}
        return {
            str(self._held.handles[key][1]): limit
            for key, limit in angle_limits(self._held.document).items()
            if limit != (None, None)
        }

    def _rebuild(self) -> None:
        """Put a new System in the place of the session's (``CaseMixin`` has it)."""
        raise NotImplementedError

    def _state(self) -> dict[str, Any]:
        """The System and what goes with it, to put back where a change fails half way."""
        names = (
            "_ss",
            "_setup_failed",
            "_held",
            "_held_before",
            "_buses_without_vn",
            "_edit_log",
            "_redo_log",
            "_case_events",
            "_disturbance_log",
            "_client_events",
            "_restored_events",
            "_se_measurements",
        )
        return {name: getattr(self, name) for name in names}

    def _put_back(self, state: Mapping[str, Any]) -> None:
        for name, value in state.items():
            setattr(self, name, value)

    @contextlib.contextmanager
    def _open_to_changes(self) -> Iterator[System]:
        """The System as it was before any run, for a change of the case or of what acts on it.

        ANDES takes nothing more on a System that a run has set up. The case is TENSA's own
        document, so another System is built from it, with the disturbances the session has,
        and the change is made there. A change that is refused leaves the session with the
        System of the run, results and all.
        """
        ss = self._require_loaded()
        if not (ss.is_setup or self._setup_failed):
            yield ss
            return
        before = self._state()
        self._rebuild()
        try:
            yield self._require_loaded()
        except Exception:
            self._put_back(before)
            raise

    def _solved(self, refusal: type[AndesAppError]) -> System:
        """The System with its power flow solved (``PflowMixin`` has it)."""
        raise NotImplementedError

    def _ensure_setup(self) -> None:
        """Call ``ss.setup()`` if not yet committed.

        ANDES 2.0.0 verified contract (see ANDES_VERSIONS.md, contract #6):
        ``PFlow.run`` and ``TDS.run`` do NOT auto-call setup. We must call it
        explicitly. A System whose setup failed is of no use any more: the next call
        builds another from the case, which an edit may have put right by then.
        """
        if self._setup_failed:
            self._rebuild()
        ss = self._require_loaded()
        if ss.is_setup:
            return
        # ANDES divides by the impedance of a fault, and a run with none ends in NaN.
        fault = ss.Fault
        for place, (rf, xf) in enumerate(zip(fault.rf.v, fault.xf.v, strict=True)):
            if rf == 0.0 and xf == 0.0:
                fault.xf.v[place] = BOLTED_FAULT_PU
        # An entry of the Jacobian that is zero at first and not later would crash the solver.
        factorise_new_patterns()
        try:
            ok = ss.setup()
        except Exception as exc:  # noqa: BLE001
            self._setup_failed = True
            raise SetupFailedError(f"setup() raised: {exc}") from exc
        if not ok:
            self._setup_failed = True
            raise SetupFailedError("setup() returned False")
        give_fixed_q(ss)


def changes_the_case[**P, R](
    method: Callable[Concatenate[Any, P], R],
) -> Callable[Concatenate[Any, P], R]:
    """For a method of the wrapper that changes the case or what acts on it, which can be
    called whether or not something has run (:meth:`WrapperBase._open_to_changes`)."""

    @functools.wraps(method)
    def changed(self: Any, /, *args: P.args, **kwargs: P.kwargs) -> R:
        with self._open_to_changes():
            return method(self, *args, **kwargs)

    return changed


# Filesystem path patterns to strip from ANDES exception messages before
# they reach the API surface. Workspace paths leak per-user directory
# structure; the andes install path leaks the wheel layout. Both add noise
# without giving the client actionable detail.
_PATH_PATTERN = re.compile(r"/[\w./\-_]+(?:\.py|\.raw|\.dyr|\.xlsx|\.json|\.m)\b")


#: How many of what a system holds a refusal names.
_HELD_SHOWN = 10


def held_text(held: Sequence[Any]) -> str:
    """What the system does hold, for the refusal of a name it does not."""
    if not held:
        return "It has none."
    shown = ", ".join(str(idx) for idx in held[:_HELD_SHOWN])
    more = f" and {len(held) - _HELD_SHOWN} more" if len(held) > _HELD_SHOWN else ""
    return f"It has {shown}{more}."


def _sanitize_message(message: str) -> str:
    """Strip filesystem paths from an ANDES exception message.

    Best-effort regex sweep — leaves the structural message intact while
    removing absolute paths that would otherwise leak workspace and
    install-tree details. Replaces matches with ``<path>``.
    """
    return _PATH_PATTERN.sub("<path>", message)
