"""The case Sienna runs, and the PowerSystems System that is built of it.

A session's case is TENSA's own and is held elsewhere (``tensa.core.open_case``). The process Sienna
runs in is handed it as a document, with the ids its elements go by, and builds the System of it
(``julia/TensaSiennaCase.jl``). Julia reads no case file.

The elements go by two sets of ids. A client names them as the case does (``held.handles``, the
book :meth:`SiennaCase.keys` answers), and the System by the names PowerSystems has
(``_names``). The key of an element is the same in both, and every answer leaves here under the
ids of the case.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from tensa.core.errors import (
    AndesAppError,
    CaseLoadError,
    DisturbanceValidationError,
    ElementValidationError,
    NoCaseLoadedError,
)
from tensa.core.messages import PathScrubber
from tensa.core.session_dirs import SESSIONS_DIRNAME, write_owner_marker
from tensa.core.wrapper.results import (
    PflowResult,
)
from tensa.engines.case_doc import CaseDocument
from tensa.engines.keys import KeyBook, KeyEntry
from tensa.engines.language.held import Handle, HeldCase, book_of, open_case
from tensa.engines.language.plain import SWITCHED_SHUNT_FIXED, idle_devices, plain_document
from tensa.engines.language.running import as_it_runs
from tensa.engines.sienna.bridge import JuliaBridge
from tensa.engines.sienna.case_builder import build_session
from tensa.engines.sienna.disturbances import from_study, islands, network_rows
from tensa.engines.sienna.dyr_models import lacking_by_key

if TYPE_CHECKING:
    from tensa.core.eig_result import EigResult
    from tensa.core.pflow_options import PflowSettings

log = logging.getLogger("tensa.notice")

def log_notes(notes: Iterable[Any]) -> None:
    """Send the notes of an answer of Julia to the session's messages, at their level."""
    for note in notes:
        if isinstance(note, str):
            log.info("%s", note)
        elif isinstance(note, Mapping):
            warns = note.get("level", "info") in ("warning", "error")
            log.log(logging.WARNING if warns else logging.INFO, "%s", note.get("text", ""))


class SiennaCase:
    """The case of a session, its System in Julia and the disturbances of the next run.

    ``workspace`` and ``session_id`` decide the scratch folder Julia works in; ``owner_pid``
    is kept for the owner marker the session directories write.
    """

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
        self._held: HeldCase | None = None
        self._key_book = KeyBook()
        #: What the next run goes through, in the form of a study document.
        self._acting: list[dict[str, Any]] = []
        self._said: set[str] = set()
        #: What a user should know of the System that was made of the case: of its network, and of
        #: its dynamic models with what is left out of them.
        self.notes: list[str] = []
        self.dynamics_notes: list[str] = []
        #: The dynamic models of the case that are not in the System: ``model``, ``bus`` and
        #: ``id``, and ``why`` where there is more to say.
        self.left_out: list[dict[str, str]] = []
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

    def _require_workspace(self) -> Path:
        """The workspace, which has the folder Julia writes in."""
        if self._workspace is None:
            raise AndesAppError(
                "the Sienna engine works in a workspace only, and this session has none"
            )
        return self._workspace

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
            self._build(held)
        return self._session

    def _build(self, held: HeldCase) -> None:
        """Build the System of ``held``, and keep it. A build that fails leaves the one before."""
        document = plain_document(as_it_runs(held.document))
        name = document.name
        lacking = lacking_by_key(document)
        workspace = self._require_workspace()
        bridge = self._require_bridge()
        session, answer = build_session(bridge, document, self._scratch_dir(workspace, name))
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
        # Julia is handed a switched shunt as the fixed one it is here, and has nothing to say of it.
        fixed = [note for note in document.notes if note.startswith(SWITCHED_SHUNT_FIXED)]
        self.notes = [*fixed, *(str(note) for note in answer["notes"])]
        self.dynamics_notes = [str(note) for note in answer["dynamics_notes"]]
        # What is known without Julia, and what the build could not take beside that. A device on
        # no bus has 0 for one in the answer of the build.
        told = lacking.keys() | idle_devices(document)
        self.left_out = [*lacking.values()] + [
            {field: str(row.get(field) or "") for field in ("model", "bus", "id")}
            | {"why": f"{row['key']} ({row['model']}): {row['reason']}"}
            for row in answer.get("unsupported") or []
            if row.get("key") not in told
        ]
        self._forget_solution()
        told_here = [{"level": "info", "text": note} for note in fixed]
        new = [note for note in told_here + report["notes"] if note["text"] not in self._said]
        self._said.update(note["text"] for note in new)
        log_notes(new)

    def _forget_system(self) -> None:
        self._session = None
        self._built = None
        self._names = KeyBook()
        self._topology_json, self._report_json = {}, {}
        self.notes, self.dynamics_notes, self.left_out = [], [], []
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

    # ---- the case --------------------------------------------------------------------

    @property
    def held(self) -> HeldCase:
        """The case, as TENSA's own document with the ids of its elements."""
        if self._held is None:
            raise NoCaseLoadedError("no case has been loaded")
        return self._held

    def load_document(
        self,
        document: CaseDocument,
        handles: Mapping[str, Handle] | None = None,
    ) -> None:
        """Take a case to run, and build its System.

        ``handles`` are the ids the answers go by. What the System lacks of the dynamic models
        of the case is in ``left_out``, for whoever runs it to refuse, and in the notes. The
        events of the case do not act: a run goes through what :meth:`go_through` was told.
        """
        held = open_case(document, handles)
        before = (self._said, self.notes, self.dynamics_notes, self.left_out)
        self._said = set()
        try:
            if held.document.buses:
                self._build(held)
            else:
                self._forget_system()
        except Exception:
            if self._held is not None:
                self._said, self.notes, self.dynamics_notes, self.left_out = before
            raise
        self._held = held
        self._key_book = book_of(held)
        self._acting = []

    def case_document(self) -> CaseDocument:
        """The case as every engine is told it."""
        return plain_document(self.held.document)

    def keys(self) -> KeyBook:
        """The keys of the elements of the case."""
        self.held  # noqa: B018 - no case is the first refusal
        return self._key_book

    def base_mva(self) -> float:
        """The system base of the case."""
        return float(self.held.document.base_mva or 100.0)

    # ---- the disturbances of the next run -------------------------------------------

    def go_through(self, disturbances: Sequence[Mapping[str, Any]]) -> None:
        """Have the next run go through these disturbances of a study document and nothing else.

        One PowerSimulationsDynamics cannot make is refused with
        :class:`DisturbanceValidationError`, and what the run was to go through stays then.
        Whether the branches split the network is looked at when the run starts.
        """
        found = []
        for one in disturbances:
            if not float(one.get("t_on", one.get("t")) or 0.0) > 0.0:
                raise DisturbanceValidationError(
                    f"the {one['kind']} of {one.get('target') or one.get('bus')} is at the start of "
                    "the run, where PowerSimulationsDynamics makes no change. Give it a later time."
                )
            found.append(from_study(one, self.keys(), self.base_mva()))
        self._acting = found

    def _refuse_islands(self) -> None:
        """Raise :class:`DisturbanceValidationError` when a branch that goes out splits the
        network as it is at that time, which PSID cannot simulate."""
        refused = islands(network_rows(self.held.document), self._acting)
        if refused is not None:
            raise DisturbanceValidationError(refused)


__all__ = ["SiennaCase", "log_notes"]
