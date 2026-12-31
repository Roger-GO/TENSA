"""The open case of a Sienna session, and the PowerSystems System that is built of it.

The case is TENSA's own (``tensa.engines.language.held``), whatever file it was read from: it is
opened, changed, saved and kept in a snapshot by the code every engine's session shares
(``tensa.core.case_edits``, ``case_files``, ``case_snapshots``, ``case_bundle``). Julia reads no
case file. It is handed the document, and builds the System of it
(``julia/TensaSiennaCase.jl``).

A load builds at once, so that what Sienna cannot represent is said when the case is opened. A
change of the case does not: the System is then out of date and is built again by the first
analysis that needs one (:meth:`SiennaCase._system`), so a case is put together without a build
after every element.

The elements go by two sets of ids. A client names them as the case does (``held.handles``, the
book :meth:`SiennaCase.keys` answers), and the System by the names PowerSystems has
(``_names``). The key of an element is the same in both, and every answer leaves here under the
ids of the case.
"""

from __future__ import annotations

import json
import logging
import math
import os
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Literal, NoReturn

from pydantic import ValidationError

from tensa.core.case_bundle import CaseBundles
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
from tensa.core.case_events import CaseEvent, event_from_spec
from tensa.core.disturbance import DisturbanceSpec, FaultSpec, ToggleSpec
from tensa.core.edit_log import AddOp, DeleteOp, FillOp, Op, step_of
from tensa.core.errors import (
    CaseLoadError,
    DisturbanceValidationError,
    ElementNotFoundError,
    ElementValidationError,
    NoCaseLoadedError,
    SystemAlreadyLoadedError,
    UnsupportedModelsError,
    short_repr,
)
from tensa.core.messages import PathScrubber
from tensa.core.session_dirs import SESSIONS_DIRNAME, write_owner_marker
from tensa.core.wrapper.results import (
    DeleteResult,
    FillResult,
    PflowResult,
    TopologyEntry,
    TopologySnapshot,
)
from tensa.engines.andes.events import EVENT_EXTRAS, EVENT_KINDS, event_devices
from tensa.engines.case_doc import CaseDocument
from tensa.engines.exchange import as_disturbance
from tensa.engines.keys import KeyBook, KeyEntry
from tensa.engines.language import kinds
from tensa.engines.language.held import HeldCase, apply_op, book_of, follow_keys, open_case
from tensa.engines.language.plain import plain_document
from tensa.engines.language.running import as_it_runs
from tensa.engines.sienna.bridge import JuliaBridge
from tensa.engines.sienna.case_builder import build_session
from tensa.engines.sienna.disturbances import (
    PendingDisturbance,
    Switching,
    from_study,
    network_rows,
    to_pending,
    walk_switchings,
)
from tensa.engines.sienna.dyr_models import has_no_model, lacking_devices, refusal
from tensa.engines.study_doc import Disturbance
from tensa.security.paths import (
    WorkspacePathError,
    canonical_directory,
    open_workspace_file_for_andes,
)

if TYPE_CHECKING:
    from tensa.core.eig_result import EigResult
    from tensa.core.pflow_options import PflowSettings
    from tensa.core.snapshot import SnapshotMetadata

log = logging.getLogger("tensa.notice")

_ON_UNSUPPORTED = ("refuse", "drop")


def _validated(workspace: Path, path: Path) -> Path:
    """``path`` checked against the workspace by the validation the case route
    uses (``open_workspace_file_for_andes``), answered in its canonical form.

    The route has checked it already; this is the check again in the process that reads it.
    A path outside the workspace, missing, or otherwise refused raises
    :class:`CaseLoadError` naming the file only.
    """
    try:
        root = canonical_directory(workspace)
        try:
            relative = Path(os.path.abspath(path)).relative_to(root)
        except ValueError:
            relative = Path(os.path.realpath(path)).relative_to(root)
        with open_workspace_file_for_andes(root, str(relative)) as canonical:
            return canonical
    except (ValueError, WorkspacePathError) as exc:
        raise CaseLoadError(path.name, f"{path.name} is not a file in the workspace") from exc


def _check_handling(name: str, on_unsupported: str) -> None:
    if on_unsupported not in _ON_UNSUPPORTED:
        raise CaseLoadError(
            name, f'on_unsupported must be "refuse" or "drop", got {short_repr(on_unsupported)}'
        )


def _when(event: Mapping[str, Any]) -> float:
    """The time of an event of the case."""
    return float(event.get("t_on", event.get("t")) or 0.0)


def _named(event: Mapping[str, Any]) -> str:
    return str(event.get("name") or event["key"])


def log_notes(notes: Iterable[Any]) -> None:
    """Send the notes of an answer of Julia to the session's messages, at their level."""
    for note in notes:
        if isinstance(note, str):
            log.info("%s", note)
        elif isinstance(note, Mapping):
            warns = note.get("level", "info") in ("warning", "error")
            log.log(logging.WARNING if warns else logging.INFO, "%s", note.get("text", ""))


class SiennaCase(CaseBundles):
    """One session's case, its System in Julia and the disturbances of the next run.

    ``workspace`` and ``session_id`` decide the scratch folder Julia works in; ``owner_pid``
    is kept for the owner marker the session directories write.
    """

    ENGINE: ClassVar[str] = "sienna"

    def __init__(
        self,
        workspace: str | None,
        session_id: str | None,
        owner_pid: int | None,
        bridge: JuliaBridge | None = None,
    ) -> None:
        self._workspace = Path(workspace) if workspace is not None else None
        self._session_id = session_id
        self._owner_pid = owner_pid
        self._bridge = bridge
        self._case_path = None
        self._addfiles = None
        self._read_from = None
        self.save_notes = []
        self._open(None)
        self._key_book = KeyBook()
        self._on_unsupported = "refuse"
        #: Whether the events of the case act in a run of the session. They do in a session of
        #: a case that was opened, and not in one an analysis was handed the case for, which
        #: is told what acts.
        self._events_act = True
        self._pending_disturbances: list[PendingDisturbance] = []
        self._restored_events: list[CaseEvent] = []
        self._said: set[str] = set()
        #: What a user should know of the System that was made of the case: of its network, and of
        #: its dynamic models with what is left out of them.
        self.notes: list[str] = []
        self.dynamics_notes: list[str] = []
        self._session: Any = None
        self._built: HeldCase | None = None
        self._names = KeyBook()
        self._topology_json: dict[str, Any] = {}
        self._report_json: dict[str, Any] = {}
        self._pflow_json: dict[str, Any] | None = None
        self._pflow_settings: PflowSettings | None = None
        self._eig_result: EigResult | None = None
        self._eig_participation: list[list[float]] | None = None

    # ---- Julia ----------------------------------------------------------------

    def write_system(self, document: CaseDocument, path: Path) -> list[str]:
        """Write ``document`` as the system file ``path``; the session's own case is not touched."""
        from tensa.engines.sienna.case_builder import write_sienna_file

        return write_sienna_file(document, path, bridge=self._require_bridge())

    def _require_bridge(self) -> JuliaBridge:
        """The bridge, made and started on first use. Its messages name a file of
        the workspace relative to it, as the worker's own log capture does."""
        if self._bridge is None:
            self._bridge = JuliaBridge(scrub=PathScrubber(self._workspace))
        if not self._bridge.started:
            self._bridge.start()
        return self._bridge

    def _require_workspace(self, path: Path) -> Path:
        """The workspace, which every file of the session is in."""
        if self._workspace is None:
            raise CaseLoadError(
                path.name,
                "the Sienna engine works in a workspace only, and this session has none",
            )
        return self._workspace

    def _case_file(self) -> Path:
        """The case file, or the name of the case in its place, for a message to name."""
        return self._case_path or Path(self.held.document.name)

    def _scratch_dir(self, workspace: Path, name: str) -> Path:
        """The ``sienna`` subfolder of the session's own scratch directory,
        ``<workspace>/.sessions/<session id>/sienna``, made with the owner marker
        the session directories carry (``tensa.core.session_dirs``). The server removes the
        session directory when the session closes."""
        if not self._session_id:
            raise CaseLoadError(
                name, "the Sienna engine needs the session's id for its scratch folder"
            )
        session_root = workspace / SESSIONS_DIRNAME / self._session_id
        scratch = session_root / "sienna"
        scratch.mkdir(parents=True, exist_ok=True)
        write_owner_marker(session_root, self._owner_pid)
        return scratch

    # ---- the System -------------------------------------------------------------

    def _system(self) -> Any:
        """The Julia session of the System of the case as it stands, built when there is none.

        Raises :class:`NoCaseLoadedError` with no case and :class:`ElementValidationError` for
        one with nothing in it to build.
        """
        held = self.held
        if self._built is not held:
            if not held.document.buses:
                raise ElementValidationError("the case has no bus, so there is nothing to run")
            self._build(held, "drop")
        return self._session

    def _build(self, held: HeldCase, on_unsupported: str) -> None:
        """Build the System of ``held``, and keep it.

        A case with a dynamic model Sienna does not have is refused with ``"refuse"``: no case
        is open then. A build that fails leaves the session as it was.
        """
        document = plain_document(as_it_runs(held.document))
        name = document.name
        if on_unsupported == "refuse":
            # Known without Julia, which takes a minute or more to start.
            lacking = lacking_devices(document)
            if lacking:
                self._refuse(name, lacking)
        workspace = self._require_workspace(Path(name))
        bridge = self._require_bridge()
        session, answer = build_session(bridge, document, self._scratch_dir(workspace, name))
        unsupported = answer.get("unsupported") or []
        if unsupported and on_unsupported == "refuse":
            del session
            self._refuse(
                name,
                [
                    {field: str(row.get(field)) for field in ("model", "bus", "id")}
                    | {"why": f"{row['key']} ({row['model']}): {row['reason']}"}
                    for row in unsupported
                ],
            )
        report = bridge.report(session)
        topology = bridge.topology(session)
        names = KeyBook()
        for row in answer["names"]:
            names.assign(KeyEntry(row["key"], row["bucket"], row["model"], row["idx"], "document"))
        self._session = session
        self._built = held
        self._names = names
        self._topology_json = topology
        self._report_json = report
        self.notes = [str(note) for note in answer["notes"]]
        self.dynamics_notes = [str(note) for note in answer["dynamics_notes"]]
        self._forget_solution()
        new = [note for note in report["notes"] if note["text"] not in self._said]
        self._said.update(note["text"] for note in new)
        log_notes(new)

    def _refuse(self, name: str, models: list[dict[str, str]]) -> NoReturn:
        """End a load that found dynamic models Sienna cannot simulate: no case is open."""
        self._drop_case()
        raise UnsupportedModelsError(name, refusal(models), models)

    def _drop_case(self) -> None:
        """Forget the case: the state holds none afterwards, and the Julia session is released."""
        self._open(None)
        self._case_path = None
        self._addfiles = None
        self._read_from = None
        self._key_book = KeyBook()
        self._on_unsupported = "refuse"
        self._forget_system()
        self._pending_disturbances = []
        self._restored_events = []

    def _forget_system(self) -> None:
        self._session = None
        self._built = None
        self._names = KeyBook()
        self._topology_json, self._report_json = {}, {}
        self.notes, self.dynamics_notes = [], []
        self._said = set()
        self._forget_solution()

    def _forget_solution(self) -> None:
        """What was solved is of a System that is no longer the case's."""
        self._pflow_json = None
        self._pflow_settings = None
        self._eig_result = None
        self._eig_participation = None

    def set_in_system(self, changes: Iterable[tuple[str, str, Any]]) -> None:
        """Set fields of elements in the System alone, by key and field of the case document.

        For a study on a copy (:meth:`~tensa.engines.sienna.state.SiennaState.study_copy`): the
        case is not changed. Raises :class:`ElementValidationError` for what the System does
        not take.
        """
        rows = []
        for key, field, value in changes:
            entry = self._names.entry_of(key)
            if entry is None:
                raise ElementValidationError(f"{key} is not in the System")
            rows.append(
                {"key": key, "name": str(entry.idx), "field": field, "value": value}
            )
        if not rows:
            return
        answer = self._require_bridge().set_fields(self._session, json.dumps(rows))
        refused = answer.get("refused") or []
        if refused:
            reasons = "; ".join(f"{row.get('key')}: {row.get('reason')}" for row in refused)
            raise ElementValidationError(f"the System does not take the change: {reasons}")

    def dynamic_records(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """The dynamic models the System has, and those of the case it has not, as Julia lists
        them: ``bus``, ``id`` and ``model``, and the ``reason`` of one that is left out."""
        if not self.held.document.buses:
            return [], []
        self._system()
        return (
            list(self._topology_json.get("dynamics", [])),
            list(self._report_json.get("unsupported", [])),
        )

    # ---- the ids of the case ----------------------------------------------------

    def _own_idx(self, key: str | None, name: Any) -> Any:
        """The id the case has for an element, or its ``name`` in the System for one it lacks."""
        handle = self.held.handles.get(key or "")
        return name if handle is None else handle[1]

    def _as_in_case[Value](
        self, found: Mapping[Any, Value], keys: Mapping[str, str]
    ) -> tuple[dict[Any, Value], dict[str, str]]:
        """``found``, which is by the names of the System, by the ids of the case, and the key
        of each id."""
        answer: dict[Any, Value] = {}
        named: dict[str, str] = {}
        for name, value in found.items():
            key = keys.get(str(name))
            idx = self._own_idx(key, name)
            answer[idx] = value
            if key is not None:
                named[str(idx)] = key
        return answer, named

    def _pflow_as_in_case(self, result: PflowResult) -> PflowResult:
        """A power flow by the ids of the case."""
        keys = result.keys
        at = self.held.idx_of_bus
        bus, line = keys.get("bus", {}), keys.get("line", {})
        unit, load = keys.get("generator", {}), keys.get("load", {})
        result.bus_voltages, bus_keys = self._as_in_case(result.bus_voltages, bus)
        result.bus_angles, _ = self._as_in_case(result.bus_angles, bus)
        flows = {
            name: replace(
                flow,
                from_idx=at.get(flow.from_idx, flow.from_idx),  # type: ignore[arg-type]
                to_idx=at.get(flow.to_idx, flow.to_idx),  # type: ignore[arg-type]
            )
            for name, flow in result.line_flows.items()
        }
        result.line_flows, line_keys = self._as_in_case(flows, line)
        outputs = {
            name: replace(output, bus=at.get(output.bus, output.bus))  # type: ignore[arg-type]
            for name, output in result.generator_outputs.items()
        }
        result.generator_outputs, unit_keys = self._as_in_case(outputs, unit)
        drawn = {
            name: replace(power, bus=at.get(power.bus, power.bus))  # type: ignore[arg-type]
            for name, power in result.load_consumption.items()
        }
        result.load_consumption, load_keys = self._as_in_case(drawn, load)
        if keys:
            result.keys = {
                "bus": bus_keys, "line": line_keys, "generator": unit_keys, "load": load_keys,
            }
        return result

    # ---- opening a case -----------------------------------------------------------

    def load_case(
        self,
        path: Path,
        addfiles: list[Path] | None = None,
        on_unsupported: str = "refuse",
    ) -> TopologySnapshot:
        """Open a case file of any program TENSA reads (``engines.open_file``), with the dynamic
        data files that go with it, and build the System of the case.

        Every path is checked against the workspace first. ``on_unsupported`` is what becomes of
        a case with a dynamic model Sienna does not have: ``"refuse"`` raises
        :class:`UnsupportedModelsError` and leaves the session with no case, ``"drop"`` opens
        it, and the runs of Sienna go without those models, which the notes name.
        A file that cannot be read raises :class:`CaseLoadError`, and the case open before stays.
        """
        from tensa.engines.open_file import read_case_file

        path = Path(path)
        _check_handling(path.name, on_unsupported)
        workspace = self._require_workspace(path)
        path = _validated(workspace, path)
        added = [_validated(workspace, Path(file)) for file in addfiles or []] or None
        # While the files are as they were read, the case they gave is at hand, with its keys,
        # which do not change within a session.
        stamp = tuple(file_stamp(file) for file in (path, *(added or [])))
        problems: list[str] = []
        if self._base is not None and self._read_from == stamp:
            base, book = self._base, self._key_book
        else:
            read = read_case_file(path, added)
            base, book = read.held, read.book
            problems = list(book.problems)
        self._start_from(base, on_unsupported)
        follow_keys(book, base)
        self._key_book = book
        self._case_path = path
        self._addfiles = added
        self._read_from = stamp
        for problem in problems:
            log.warning("%s", problem)
        return self.topology_snapshot()

    def load_document(
        self, document: CaseDocument, on_unsupported: str = "refuse"
    ) -> TopologySnapshot:
        """Open a case that is a document already, for an analysis that says what acts in it.

        ``on_unsupported`` is as for :meth:`load_case`.
        """
        _check_handling(document.name, on_unsupported)
        base = open_case(document)
        self._start_from(base, on_unsupported)
        self._events_act = False
        self._key_book = book_of(base)
        self._case_path = None
        self._addfiles = None
        self._read_from = None
        return self.topology_snapshot()

    def _start_from(self, base: HeldCase, on_unsupported: str) -> None:
        """Make ``base`` the open case, with no edits and nothing pending, and build its System.

        A build that fails leaves the case open before.
        """
        before = (self._said, self.notes, self.dynamics_notes)
        self._said = set()
        try:
            if base.document.buses:
                self._build(base, on_unsupported)
            else:
                self._forget_system()
        except Exception:
            if self._held is not None:
                self._said, self.notes, self.dynamics_notes = before
            raise
        self._open(base)
        self._on_unsupported = on_unsupported
        self._events_act = True
        self._pending_disturbances = []
        self._restored_events = []

    def create_blank(
        self, *, replace: bool = False, freq_hz: float = 60.0, base_mva: float = 100.0
    ) -> TopologySnapshot:
        """Start a case with nothing in it. Refused where one is open, unless ``replace``."""
        if self._held is not None and not replace:
            raise SystemAlreadyLoadedError(
                "a case is already open; send replace to put an empty one in its "
                "place, or open a fresh session"
            )
        base = HeldCase(EMPTY_CASE.model_copy(update={"freq_hz": freq_hz, "base_mva": base_mva}))
        self._drop_case()
        self._start_from(base, "drop")
        return self.topology_snapshot()

    def reload_case(self, *, keep_edits: bool = False) -> TopologySnapshot:
        """The current case again, with nothing solved and nothing pending.

        A case file's reload is the file again, without the edits made since. With
        ``keep_edits`` it is the case as it stands, and so it is for one that has no file.
        """
        if self._case_path is not None and not keep_edits:
            return self.load_case(self._case_path, self._addfiles, self._on_unsupported)
        held = self.held
        self._pending_disturbances = []
        self._restored_events = []
        self._forget_solution()
        if self._built is not held and held.document.buses:
            self._build(held, "drop")
        return self.topology_snapshot()

    # ---- the case as it stands ------------------------------------------------------

    def _case_document(self) -> CaseDocument:
        return plain_document(self.held.document)

    def case_document(self) -> CaseDocument:
        """The open case as every engine is told it."""
        return self._case_document()

    def _solved_pflow(self) -> PflowResult | None:
        """The last power flow, where it converged and is of the case as it stands."""
        raise NotImplementedError

    def _as_solved(self) -> CaseDocument:
        """The case with the voltages and outputs of the power flow, where an AC one has converged."""
        document = self._case_document()
        found = self._solved_pflow()
        if found is None:
            return document
        volts = {
            key: (found.bus_voltages[idx], math.degrees(found.bus_angles[idx]))
            for idx in found.bus_voltages
            if (key := found.keys["bus"].get(str(idx))) is not None
        }
        output = {
            key: (unit.p, unit.q)
            for idx, unit in found.generator_outputs.items()
            if (key := found.keys["generator"].get(str(idx))) is not None and unit.q is not None
        }

        def at(record: Any, values: Mapping[str, tuple[float, ...]], *fields: str) -> Any:
            solved = values.get(record.key)
            if solved is None or not record.in_service or not all(map(math.isfinite, solved)):
                return record
            return record.model_copy(update=dict(zip(fields, solved, strict=True)))

        return document.model_copy(
            update={
                "buses": [at(bus, volts, "v_pu", "angle_deg") for bus in document.buses],
                "generators": [at(unit, output, "p_mw", "q_mvar") for unit in document.generators],
            }
        )

    def topology_snapshot(self) -> TopologySnapshot:
        """The open case as a topology lists it, with the events a run would go through and the
        edits ``undo_last_edit`` and ``redo_edit`` would act on."""
        snapshot = topology_of(self.held)
        snapshot.events = [*snapshot.events, *self._restored_events]
        snapshot.undo = step_of(self._edit_log[-1]) if self._edit_log else None
        snapshot.redo = step_of(self._redo_log[-1]) if self._redo_log else None
        return snapshot

    def keys(self) -> KeyBook:
        """The keys of the open case's elements."""
        if self._held is None:
            raise NoCaseLoadedError("no case has been loaded")
        return self._key_book

    def base_mva(self) -> float:
        """The system base of the open case."""
        return float(self.held.document.base_mva or 100.0)

    # ---- changing the case --------------------------------------------------------

    def _change(
        self,
        held: HeldCase,
        edit_log: Sequence[Op],
        redo_log: Sequence[Op],
        pending: list[PendingDisturbance] | None = None,
        restored: list[CaseEvent] | None = None,
    ) -> None:
        """Make ``held``, which is the case with ``edit_log`` made on it, the open one."""
        if pending is not None:
            self._pending_disturbances = pending
        if restored is not None:
            self._restored_events = restored
        self._move_to(held, edit_log, redo_log)
        follow_keys(self._key_book, held)
        self._forget_solution()

    def _record(self, op: Op) -> None:
        """Make an edit on the case, as the last of its log."""
        ops = [*self._edit_log, op]
        self._change(self._held_after(ops), ops, [])

    def _entry(self, key: str) -> TopologyEntry:
        entry = entry_at(self.held, key)
        assert entry is not None  # noqa: S101 - an element that was just written
        return entry

    def _check_profile(self, kind: str, params: Mapping[str, Any]) -> None:
        """A profile is read from its file, which has to be one of the workspace's."""
        if kind == "TimeSeries":
            folder = self._case_path.parent if self._case_path is not None else self._workspace
            check_profile_path(params.get("path"), folder, self._workspace)

    def add_element(self, model: str, params: dict[str, Any]) -> TopologyEntry:
        """Add an element of any kind to the case.

        One Sienna has no model for is kept in the case and is in no run of Sienna, which a
        warning says.
        """
        held = self.held
        self._require_room_in_edit_log()
        require_params(model, params)
        self._check_profile(model, params)
        op = add_op(held, model, params)
        self._record(op)
        key = op.key or self.held.keys[(model, str(op.params["idx"]))]
        if has_no_model(model):
            log.warning(
                "%s is a %s, which Sienna has no model for: it is kept in the case and is not in "
                "the runs of Sienna",
                key,
                model,
            )
        return self._entry(key)

    def edit_element(self, model: str, idx: int | str, params: dict[str, Any]) -> TopologyEntry:
        """Change params of an element."""
        held = self.held
        require_params(model, params)
        self._require_room_in_edit_log()
        self._check_profile(model, params)
        op = edit_op(held, model, idx, params)
        key = held.keys[(model, str(op.idx))]
        self._record(op)
        return self._entry(key)

    def fill_values(self, values: Mapping[str, Mapping[str, Any]]) -> FillResult:
        """Put values into the case by key and field of the case document, all or none.

        They are one entry of the edit log. Raises ``FillError`` with what is wrong of each
        value that cannot be taken.
        """
        before = self.held
        self._require_room_in_edit_log()
        given = {key: dict(fields) for key, fields in values.items() if fields}
        if not given:
            raise ElementValidationError("there is no value to fill in")
        op = FillOp(given)
        held = apply_op(before, op)
        filled = filled_values(before, given)
        reset = self._pflow_json is not None
        self._change(held, [*self._edit_log, op], [])
        return FillResult(self.topology_snapshot(), filled, reset)

    def undo_last_edit(self) -> TopologySnapshot:
        """Take back the last edit. One of a delete brings back the disturbances it took along.

        Refused when the edit added an element a pending disturbance now acts on.
        """
        held = self.held
        if not self._edit_log:
            raise ElementValidationError("no edits to undo")
        op, kept = self._edit_log[-1], self._edit_log[:-1]
        before = self._held_after(kept)
        pending, restored = list(self._pending_disturbances), list(self._restored_events)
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
            put_back(op, pending, restored, partial(self._event_of, held=before))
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
        held = self.held
        if model not in kinds() and model not in EVENT_KINDS:
            raise ElementValidationError(f"unknown model {model!r}")
        key = held.keys.get((model, str(idx)))
        if key is None:
            raise ElementNotFoundError(f"no {model} with idx={idx!r}")
        target = held.handles[key]
        elements, events = bound_to(held, key)
        going = {key, *elements}
        dropped, kept_restored = dropped_with(
            [(item, self._event_of(item)) for item in self._pending_disturbances],
            self._restored_events,
            [self._acts_on(item, going) for item in self._pending_disturbances],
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
            [item for at, item in enumerate(self._pending_disturbances) if at not in gone],
            kept_restored,
        )
        return DeleteResult(
            topology=self.topology_snapshot(),
            deleted=[*entries, *([own] if own is not None else [])],
            disturbances=[one for _, one in (*told, *told_dropped)],
        )

    # ---- the disturbances of the next run -------------------------------------------

    def _acts_on(self, item: PendingDisturbance, going: set[str]) -> bool:
        """Whether a pending disturbance acts on one of the elements ``going``."""
        named = {item.neutral.get("target"), item.neutral.get("bus")}
        if isinstance(item.spec, ToggleSpec):
            # A trip of a unit is told by its machine as well.
            named.add(self.held.key_of(item.spec.model, item.spec.dev_idx))
        return bool(named & going)

    def _event_of(self, item: PendingDisturbance, held: HeldCase | None = None) -> CaseEvent:
        """A pending disturbance as a topology and a delete list it, by the ids of ``held``, which
        is the open case where it is not given."""
        if item.spec is not None:
            return event_from_spec(item.spec)
        neutral = item.neutral
        key = str(neutral.get("target") or neutral.get("bus"))
        model, idx = (held or self.held).handles.get(key, (None, key))
        kind = str(neutral["kind"])
        told: Literal["fault", "toggle", "alter"] = (
            "fault"
            if kind == "bus_fault"
            else "toggle"
            if kind in ("branch_trip", "branch_close", "gen_trip")
            else "alter"
        )
        return CaseEvent(
            source="restored",
            kind=told,
            t=float(neutral.get("t", neutral.get("t_on", 0.0))),
            tc=neutral.get("t_clear"),
            model=model,
            dev_idx=idx,
        )

    def _events_that_act(self) -> list[dict[str, Any]]:
        """The events of the case that change something in a run: not one that is switched off,
        whose time is below zero, or that finds its element as it leaves it."""
        if not self._events_act:
            return []
        held = self.held
        needed = event_devices(held.document, held.handles)
        return [
            event
            for event, acting in zip(held.document.events, needed, strict=True)
            if event.get("in_service", True)
            and (acting.devices or acting.problem is not None)
            and _when(event) >= 0.0
        ]

    def _case_acting(self) -> list[PendingDisturbance]:
        """The events of the case a run of Sienna goes through. One it cannot make is left out of
        the run, which a warning says."""
        found = []
        for event in self._events_that_act():
            try:
                if _when(event) == 0.0:
                    raise DisturbanceValidationError(
                        "PowerSimulationsDynamics makes no change at the start of a run"
                    )
                found.append(from_study(as_disturbance(event), self._key_book, self.base_mva()))
            except DisturbanceValidationError as exc:
                log.warning("the event %s of the case is not in this run: %s", _named(event), exc)
        return found

    def add_disturbance(self, spec: DisturbanceSpec) -> str:
        """Accept one disturbance for the next run, in the neutral form.

        Returns the position of the entry in the pending list as a string
        (``"0"``, ``"1"``, ...): the route's ``DisturbanceAck.idx`` wants the
        handle of what was created, and a Sienna disturbance has no engine idx
        until a run builds it. Raises :class:`NoCaseLoadedError` with no case
        and :class:`DisturbanceValidationError` for a spec the engine does not
        take (``disturbances.to_pending``'s message). A run builds its simulation from
        the System each time, so a disturbance is accepted whenever a case is open.

        A ``Toggle`` on a line changes the line from what it is at that time,
        as it does under ANDES, so the second of two brings it back. One that
        would island the network with what is held already is refused at once.
        """
        pending = to_pending(spec, self.keys())
        if pending.neutral["kind"] == "branch_trip":
            self._switched([*self._told()[0], *self._pending_disturbances, pending])
        return self._hold(pending)

    def add_neutral_disturbance(self, neutral: dict[str, Any]) -> str:
        """Accept one disturbance of a study document for the next run
        (``disturbances.from_study``), and answer its position as
        :meth:`add_disturbance` does. Whether the branches it switches island
        the network is known once all of them are, so the run says that."""
        return self._hold(from_study(neutral, self.keys(), self.base_mva()))

    def _walked(
        self, pending: Sequence[PendingDisturbance]
    ) -> tuple[list[Literal["trip", "close"]], str | None]:
        """What each branch trip or closing of ``pending`` does, in order, and why the first
        that splits the network cannot be run."""
        switchings = [
            Switching(
                t=float(item.neutral["t"]),
                action="toggle"
                if item.spec is not None
                else ("trip" if item.neutral["kind"] == "branch_trip" else "close"),
                key=str(item.neutral["target"]),
            )
            for item in pending
            if item.neutral["kind"] in ("branch_trip", "branch_close")
        ]
        return walk_switchings(network_rows(self.held.document), switchings)

    def _switched(self, pending: Sequence[PendingDisturbance]) -> list[Literal["trip", "close"]]:
        """:meth:`_walked`, which raises :class:`DisturbanceValidationError` when one of them
        splits the network as it is at that time, which PSID cannot simulate."""
        done, refused = self._walked(pending)
        if refused is not None:
            raise DisturbanceValidationError(refused)
        return done

    def _told(self) -> tuple[list[PendingDisturbance], list[str]]:
        """The events of the case that act, for any engine, and what is said of one that is no
        disturbance of a study."""
        found, notes = [], []
        for event in self._events_that_act():
            neutral = as_disturbance(event)
            try:
                Disturbance.model_validate(neutral)
                if of_andes := sorted(EVENT_EXTRAS & event.keys()):
                    raise ValueError(f"only ANDES knows its {', '.join(of_andes)}")
            except ValueError as exc:
                reason = (
                    "; ".join(
                        str(error["msg"]).removeprefix("Value error, ") for error in exc.errors()
                    )
                    if isinstance(exc, ValidationError)
                    else str(exc)
                )
                notes.append(
                    f"the event {_named(event)} at {_when(event)} s is left out of the runs of "
                    f"other engines: {reason}"
                )
                continue
            try:
                found.append(from_study(neutral, self._key_book, self.base_mva()))
            except DisturbanceValidationError:
                # Another engine can have what PowerSimulationsDynamics has not.
                found.append(PendingDisturbance(spec=None, neutral=neutral))
        return found, notes

    def acting(self) -> tuple[list[dict[str, Any]], list[str]]:
        """What a run of the session's case goes through, by key, for any engine: its events and
        what is pending, with each switching as what it does. The notes say what is left out."""
        told, notes = self._told()
        items = [*told, *self._pending_disturbances]
        turns = iter(self._walked(items)[0])
        return [
            {**item.neutral, "kind": f"branch_{next(turns)}"}
            if item.neutral["kind"] in ("branch_trip", "branch_close")
            else item.neutral
            for item in items
        ], notes

    def _hold(self, pending: PendingDisturbance) -> str:
        """Put one disturbance on the pending list; its position as text."""
        self._pending_disturbances.append(pending)
        neutral = pending.neutral
        log.info(
            "disturbance %s on %s at t=%s is held for the next run",
            neutral["kind"],
            neutral.get("target") or neutral.get("bus"),
            neutral.get("t", neutral.get("t_on")),
        )
        return str(len(self._pending_disturbances) - 1)

    def list_disturbances(self) -> list[FaultSpec | ToggleSpec]:
        """The specs accepted since the last load or clear, in order, as the
        ANDES wrapper's ``list_disturbances`` answers them. A disturbance that
        came in the neutral form has no spec and is not among them."""
        self.keys()
        return [item.spec for item in self._pending_disturbances if item.spec is not None]

    def clear_disturbances(self) -> None:
        """Forget the pending disturbances. The events of the case stay."""
        self._pending_disturbances = []
        self._restored_events = []

    # ---- files, snapshots and bundles --------------------------------------------------

    def save_case(
        self, format: Literal["tensa", "xlsx", "json", "raw", "m"], filename: str
    ) -> Path:
        """As every session saves (:meth:`CaseFiles.save_case`). A file of ANDES has the
        disturbances of an ANDES session in it and not those of this one, which is said."""
        path = super().save_case(format, filename)
        if format in ("xlsx", "json") and self._pending_disturbances:
            note = "the disturbances added for the next run are not in the file"
            self.save_notes.append(note)
            log.warning("%s: %s", path.name, note)
        return path

    def _open_bundle_case(self, path: Path, addfiles: list[Path] | None) -> None:
        """The case of a bundle a Sienna session wrote, whoever opened it there having settled
        that it runs without the dynamic models Sienna does not have. The notes name them."""
        self.load_case(path, addfiles, "drop")

    def _read_disturbance(self, data: dict[str, Any]) -> Any:
        if "neutral" in data:
            return dict(data["neutral"])
        return super()._read_disturbance(data)

    def save_snapshot(
        self,
        name: str,
        *,
        force: bool = False,
        include_dill: bool = False,
        layout: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Write a snapshot of the session: the case with its edits, the pending disturbances
        and the layout of the diagram. ``include_dill`` is a way of ANDES, and is refused."""
        if include_dill:
            raise ElementValidationError(
                "a snapshot of a Sienna session has no dill file, which is a System of ANDES"
            )
        return self._write_snapshot(
            name,
            force=force,
            layout=layout,
            log=[
                item.spec.model_dump() if item.spec is not None else {"neutral": item.neutral}
                for item in self._pending_disturbances
            ],
            has_pflow=self._solved_pflow() is not None,
            has_tds=False,
        )

    def restore_snapshot(
        self, name: str, *, use_dill_optimization: bool = False
    ) -> dict[str, Any]:
        """Open the case of a snapshot, with its disturbances pending again, and solve the
        power flow where the snapshot was taken after one."""
        from tensa.core.snapshot import RestoreSnapshotResult

        record = self._read_snapshot_record(name)
        metadata = record.metadata
        self._open_snapshot(metadata)
        for one in record.disturbances:
            if isinstance(one, dict):
                self._hold(PendingDisturbance(spec=None, neutral=one))
            else:
                self.add_disturbance(one)
            self._restored_events.append(self._event_of(self._pending_disturbances[-1]))
        if metadata.has_pflow:
            self._solve_again()
        return RestoreSnapshotResult(
            used_dill=False,
            metadata=metadata,
            fallback_reason=(
                "a snapshot of a Sienna session has no dill file" if use_dill_optimization else None
            ),
            disturbances_replayed=len(record.disturbances),
        ).__dict__ | {
            "metadata": metadata.summary(),
            "layout": self._restore_snapshot_layout(metadata),
        }

    def _open_snapshot(self, metadata: SnapshotMetadata) -> None:
        if metadata.case is None:
            self.reload_case()
            return
        held = self._open_snapshot_case(metadata.case)
        follow_keys(self._key_book, held)
        self._events_act = True
        self.reload_case(keep_edits=True)

    def _solve_again(self) -> None:
        """The power flow of the case, as a snapshot had it."""
        raise NotImplementedError


__all__ = ["SiennaCase", "log_notes"]
