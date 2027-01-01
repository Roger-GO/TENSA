"""ANDES on the open case: the System a run needs, and the scrubber for ANDES messages.

The case is TENSA's (``tensa.core.open_case``), and nothing of it is kept in a System. One is made
of the case when a routine asks for it (:meth:`WrapperBase._require_loaded`), and another once the
case, or what happens to it, is no longer what the System was made of.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

from tensa.core.codegen_cache import wait_for_background_warm
from tensa.core.disturbance import BOLTED_FAULT_PU
from tensa.core.errors import (
    AndesAppError,
    DisturbanceValidationError,
    NoCaseLoadedError,
    RunOutdatedError,
    SetupFailedError,
)
from tensa.core.klu_pattern import factorise_new_patterns
from tensa.core.open_case import OpenCase, Stand, of_the_same
from tensa.core.pflow_options import give_fixed_q
from tensa.engines.keys import KeyBook

if TYPE_CHECKING:
    from andes.system import System

    from tensa.engines.language.held import HeldCase

_log = logging.getLogger("tensa.notice")


class WrapperBase(OpenCase):
    """The System of the open case, and the two checks that routines begin with: there is one,
    and ``setup()`` has run.

    The routines live in the sibling modules as mixins over this class; ``Wrapper``
    (``tensa.core.wrapper``) puts them together."""

    def __init__(
        self,
        *,
        workspace: str | Path | None = None,
        session_id: str | None = None,
        owner_pid: int | None = None,
    ) -> None:
        self._system: System | None = None
        #: What the System was made of.
        self._made_of: Stand | None = None
        self._setup_failed: bool = False
        #: What was said of the System of this case already, so that it is said once.
        self._said: set[str] = set()
        # ``_se_measurements`` holds the in-memory ``Measurements`` object
        # populated by ``generate_measurements_from_pflow`` (Unit 13). The
        # two-step SE flow (generate → run) keeps the measurement count
        # visible to the UI before the (potentially slow) iteration cost,
        # and lets the user re-run SE against the same measurement set
        # without regenerating noise. A System built afresh has none, since
        # they go by the devices of the one before.
        self._se_measurements: object | None = None
        #: The settings of the power flow they were taken from.
        self._measured_at: dict[str, Any] = {}
        #: Whether a routine has been given the System to run on. What it leaves there is for
        #: reading: the next one starts from a System of its own.
        self._moved = False
        #: The settings the System's power flow was solved with, where nothing has run since;
        #: ``None`` where it does not stand at one.
        self._stands_at: dict[str, Any] | None = None
        #: Whether the state the buses were left in last is that of the System, and not the
        #: power flow another engine found.
        self._andes_ran_last = True
        super().__init__(workspace=workspace, session_id=session_id, owner_pid=owner_pid)

    # ---- the System -----

    @property
    def _ss(self) -> System | None:
        """The System of the case as it stands, made where there is none; ``None`` with no case."""
        if self._held is not None and not self._has_system():
            self._make_system()
        return self._system

    @_ss.setter
    def _ss(self, system: System | None) -> None:
        self._system = system
        self._made_of = self._stand()
        self._moved = False
        self._stands_at = None

    def _has_system(self) -> bool:
        """Whether there is a System of the case as it stands."""
        return self._system is not None and self._stands(self._made_of)

    def _outdated(self) -> bool:
        """Whether the last System that something ran on was of the case before it was changed.

        A disturbance that was added since changes what the next run goes through, and not the
        case, so what the last one left can still be read.
        """
        ran = self._system is not None and bool(self._system.is_setup)
        return ran and (self._made_of is None or self._made_of[0] is not self._held)

    def _as_it_was_run(self, what: str) -> System | None:
        """The System ``what`` was run on, to read what it left there; ``None`` where nothing has
        run. Never makes one.

        Raises :class:`RunOutdatedError` where the case has been changed since, so that what is
        read would be of another system.
        """
        if self._held is None and self._system is None:
            raise NoCaseLoadedError("no case has been loaded")
        if self._outdated():
            raise RunOutdatedError(what)
        return self._system

    def _rename(self, held: HeldCase) -> None:
        self._made_of = of_the_same(self._made_of, self._held, held)
        super()._rename(held)

    def _forget_runs(self) -> None:
        super()._forget_runs()
        self._system = None
        self._made_of = None
        self._setup_failed = False
        self._said = set()
        self._se_measurements, self._measured_at = None, {}
        self._stands_at = None
        self._solved_case = None

    def _make_system(self) -> None:
        """Make the System of the case as it stands, with everything a run goes through in it."""
        held = self.held
        events, notes = self.happening()
        if self._pending or not self._events_act:
            document = held.document.model_copy(update={"events": events})
            handles = {**held.handles, **{item.key: item.device for item in self._pending}}
        else:
            document, handles, notes = held.document, dict(held.handles), []
        ss = self._system_of(document, handles, notify=True, notes=notes)
        self._ss = ss
        self._setup_failed = False
        self._se_measurements, self._measured_at = None, {}

    def _system_of(
        self,
        document: Any,
        handles: Any,
        *,
        notify: bool = False,
        notes: list[str] | None = None,
    ) -> System:
        """A new System, before ``setup()``, with what ANDES has a model for in ``document``.

        Raises :class:`SetupFailedError` for a case ANDES cannot build and
        :class:`DisturbanceValidationError` for a disturbance of the session it cannot make.
        """
        from tensa.engines.andes.build import build_system

        # Building the System is what makes ANDES generate code it lacks, so wait for
        # the server's background generation instead of running a second one.
        wait_for_background_warm()
        folder = self._data_folder()
        given = {item.key for item in self._pending}
        setpoints = [event for event in document.events if event["kind"] == "setpoint"]
        document = document.model_copy(
            update={"events": [event for event in document.events if event["kind"] != "setpoint"]}
        )
        try:
            built = build_system(document, handles, None if folder is None else str(folder))
        except AndesAppError:
            raise
        except Exception as exc:  # noqa: BLE001 - whatever ANDES has against the case
            raise SetupFailedError(
                f"ANDES cannot build a system of this case: {_sanitize_message(str(exc))}"
            ) from exc
        # What ANDES's messages and its reports call the case.
        built.system.files.case = str(self._case_path or document.name or "not saved yet")
        for text in built.left_out:
            key, _, why = text.partition(": ")
            if key in given:
                raise DisturbanceValidationError(f"ANDES cannot make a disturbance of the run: {why}")
        left_out = list(built.left_out)
        for event in setpoints:
            key = str(event["key"])
            try:
                self._move_setpoint(built.system, event)
            except DisturbanceValidationError as exc:
                if key in given:
                    raise
                left_out.append(f"{key}: {exc}")
        if notify:
            for text in (
                *(f"not in the runs of ANDES: {text}" for text in left_out),
                *built.notes,
                *(notes or []),
            ):
                if text not in self._said:
                    self._said.add(text)
                    _log.warning("%s", text)
        return built.system

    def _move_setpoint(self, ss: System, event: dict[str, Any]) -> None:
        """Put a change of a unit's reference on ``ss`` (``DisturbanceMixin`` has it)."""
        raise NotImplementedError

    def _build_system(self, held: HeldCase) -> System:
        """A new System of ``held``, with its own events, beside the one of the session."""
        return self._system_of(held.document, held.handles)

    def _rebuild(self) -> None:
        """Have the next use of the System make it afresh of the case as it stands."""
        self._system = None
        self._made_of = None
        self._setup_failed = False

    def _require_loaded(self) -> System:
        ss = self._ss
        if ss is None:
            raise NoCaseLoadedError("no case has been loaded")
        return ss

    def keys(self) -> KeyBook:
        """The keys of the open case's elements, with the model and the idx in the System of each
        element ANDES runs as another kind."""
        book = super().keys()
        book.know_also(self._stand_ins())
        return book

    def _stand_ins(self) -> dict[str, tuple[str, int | str]]:
        """The model and the idx in the System of each element ANDES runs as another kind."""
        from tensa.engines.andes.stand_ins import stand_ins

        return {} if self._held is None else stand_ins(self._held.document, self._held.handles)

    def _solved(
        self, refusal: type[AndesAppError], pflow: Mapping[str, Any] | None = None
    ) -> System:
        """The System with its power flow solved (``PflowMixin`` has it)."""
        raise NotImplementedError

    def _fresh(self) -> System:
        """A System of the case that nothing has run on, set up, for a routine to run on.

        ANDES keeps on a System what a run leaves: the state, the limits a generator was held
        at, the blocks of a switched shunt, the settings of a run. A routine that started there
        would answer for what ran before it and not for the case.
        """
        kept: Any = self._se_measurements if self._has_system() else None
        measured_at = self._measured_at
        if self._moved:
            self._rebuild()
        self._ensure_setup()
        ss = self._require_loaded()
        if kept is not None:
            # The case is the same, and so are the devices they were taken at.
            kept.system = ss
            self._se_measurements, self._measured_at = kept, measured_at
        self._moved = True
        return ss

    def _spend(self) -> None:
        """Say that a routine takes the System away from its power flow."""
        self._stands_at = None

    def _as_the_case_is(self) -> System:
        """A System of the case that is set up and that nothing has run on, to read the case off.
        What the last run left stays where it is."""
        if not (self._has_system() and self._moved):
            self._ensure_setup()
            return self._require_loaded()
        ss = self._build_system(self.held)
        set_up(ss)
        return ss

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
        try:
            set_up(ss)
        except SetupFailedError:
            self._setup_failed = True
            raise
        self.note_run()


def set_up(ss: System) -> None:
    """``setup()`` of ``ss``, with what ANDES has to be helped with before and after it."""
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
        raise SetupFailedError(f"setup() raised: {exc}") from exc
    if not ok:
        raise SetupFailedError("setup() returned False")
    give_fixed_q(ss)


# Filesystem path patterns to strip from ANDES exception messages before
# they reach the API surface. Workspace paths leak per-user directory
# structure; the andes install path leaks the wheel layout. Both add noise
# without giving the client actionable detail.
_PATH_PATTERN = re.compile(r"/[\w./\-_]+(?:\.py|\.raw|\.dyr|\.xlsx|\.json|\.m)\b")


def _sanitize_message(message: str) -> str:
    """Strip filesystem paths from an ANDES exception message.

    Best-effort regex sweep — leaves the structural message intact while
    removing absolute paths that would otherwise leak workspace and
    install-tree details. Replaces matches with ``<path>``.
    """
    return _PATH_PATTERN.sub("<path>", message)
