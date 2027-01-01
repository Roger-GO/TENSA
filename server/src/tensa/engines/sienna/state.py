"""The analyses Sienna runs on a case.

``SiennaState`` is the counterpart of the ANDES ``Wrapper``. The case it works on, with its
edits, its files and the System in Julia, is :class:`~tensa.engines.sienna.session_case.SiennaCase`;
this module runs the power flow, the dynamics, the matrices and the operations on it. An
analysis asks for the System (``_system``), which is built where the case has changed since, and
its answer goes out under the ids the case has for its elements.

Everything the engine says about a run is logged on the ``tensa.notice`` logger, which the
worker's log capture sends to the session's message log (``tensa.core.messages``).
"""

from __future__ import annotations

import contextlib
import logging
import math
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any

from tensa.core.eig_math import (
    _ZERO_EIGENVALUE_TOL,
    _compute_damping_ratio,
    _compute_frequency_hz,
    _settle_axis,
    _settle_zero,
    eigen_decomposition,
)
from tensa.core.eig_result import ComplexNumber, EigResult
from tensa.core.errors import (
    AndesAppError,
    EigComputationError,
    EigPrerequisiteError,
    ElementNotFoundError,
    PflowRequestError,
    SiennaError,
    TdsRequestError,
    short_repr,
)
from tensa.core.pflow_options import PflowSettings
from tensa.core.wrapper.results import PflowResult
from tensa.core.wrapper.ybus import MAX_YBUS_ENTRIES
from tensa.engines.angle_limits import angle_limit_notes
from tensa.engines.costs import curve_in_pieces, output_before, running_before
from tensa.engines.keys import named
from tensa.engines.language.holding import holding
from tensa.engines.language.running import as_it_runs
from tensa.engines.left_without import said_of_units
from tensa.engines.load_shares import load_notes
from tensa.engines.matrix_answer import kinds_of
from tensa.engines.one_reference import taken_out_at, with_one_reference
from tensa.engines.series_names import build_name
from tensa.engines.sienna.bridge import JuliaBridge
from tensa.engines.sienna.convert import pflow_result
from tensa.engines.sienna.dispatch import DispatchResult, check_network_model, dispatch_result
from tensa.engines.sienna.disturbances import run_json_entries
from tensa.engines.sienna.ext import SiennaExtSpec, ext_to_json, validate_ext
from tensa.engines.sienna.matrix_io import matrix_notes, outage_factors, read_matrix
from tensa.engines.sienna.operations import check_case, running_case
from tensa.engines.sienna.session_case import SiennaCase, log_notes
from tensa.engines.sienna.sim import SimResult, check_load_profile, sim_result
from tensa.engines.sienna.starts import notes_on_start, start_refused
from tensa.engines.sienna.uc import UcResult, check_uc_overrides, check_uc_request, uc_result
from tensa.engines.starting import COLLAPSED_PU, started_again, starting_voltages
from tensa.engines.voltage_limits import opf_voltage_limits

if TYPE_CHECKING:
    from tensa.engines.case_doc import CaseDocument

log = logging.getLogger("tensa.notice")

# The network matrix kinds the engine builds (spec section 6.1, ``matrices``).
NETWORK_MATRIX_KINDS = frozenset(kinds_of("sienna"))


class NetworkMatrixKindError(AndesAppError):
    """A network matrix kind the Sienna engine does not build."""

    def __init__(self, kind: object) -> None:
        super().__init__(
            f"unknown network matrix kind: {short_repr(kind)}; "
            f"the kinds are ptdf, lodf, ybus, incidence"
        )


class NetworkMatrixTooLargeError(AndesAppError):
    """A network matrix with more entries than one answer carries."""

    def __init__(self, kind: str, entries: int, cap: int) -> None:
        super().__init__(
            f"the {kind} matrix has {entries} entries, more than the {cap} "
            f"one answer carries"
        )

# The ops the Sienna engine does not take, named for the error message.
_ANDES_ONLY_PFLOW_OPTIONS = ("n_factorize", "linesearch")

# The AC solvers of the PowerFlows version in the shipped Manifest, by the names
# of ``_AC_SOLVERS`` in ``TensaSienna.jl``. ``None`` and ``"ac"`` are Newton's.
AC_PFLOW_METHODS = (
    "newton",
    "trust_region",
    "levenberg_marquardt",
    "robust_homotopy",
    "gradient_descent",
)
# Every power flow method the engine takes; the last two are the DC solvers.
PFLOW_METHODS = ("ac", *AC_PFLOW_METHODS, "dc", "ptdf-dc")

# Why a dynamic analysis refuses to start after a DC power flow.
_DC_NOT_AN_OPERATING_POINT = (
    "the last power flow was a DC one, which gives no operating point a dynamic "
    "analysis can start from; solve the AC power flow (method ac) first"
)

# The load models a dynamic analysis takes (spec section 6.3).
# How far past a limit, in MW or MVAr, a unit is said to be outside it.
_AT_LIMIT = 1.0e-3

_LOAD_MODELS = ("impedance", "power", "as-case")

# The TDS request options the Sienna engine does not have, named for the
# refusal message. ``integrator`` is special-cased: the route always sends it,
# and its schema default is read as "not given".
_TDS_OPTIONS_NOT_TAKEN = ("tds_config_overrides", "dae_vars", "controllers")

# The note a batch result carries for the relative rotor angles it does not
# hold (the dyn plan's machines report no inertia; see the unit's resolutions).
_ROTOR_REL_NOTE = (
    "relative rotor angles need each machine's inertia, "
    "which the Sienna engine does not report yet"
)


def _finite_or_none(value: Any) -> float | None:
    """A value of a run's row as a float, or ``None`` for a gap: ``null`` (how
    the Julia side writes a value that is not finite) or a NaN or infinity."""
    if value is None:
        return None
    number = float(value)
    return number if math.isfinite(number) else None

# The note every Sienna eigenvalue result carries (spec section 13: PSID's own
# docs call the validation of its small-signal results work in progress, and
# every cross-engine eig comparison shows that note).
SIENNA_EIG_NOTE = (
    "PSID's small-signal results are work in progress in validation, "
    "by PSID's own documentation."
)


class SiennaState(SiennaCase):
    """One session's Sienna state: its case and the analyses of it.

    The constructor takes the same first three arguments
    :meth:`EngineRuntime.make_state` passes the ANDES wrapper.
    """

    def __init__(
        self,
        workspace: str | None,
        session_id: str | None,
        owner_pid: int | None,
        bridge: JuliaBridge | None = None,
    ) -> None:
        super().__init__(workspace, session_id, owner_pid, bridge)
        self._versions: dict[str, str] | None = None
        #: What the last eigenvalue analysis says of its own result.
        self.eig_notes: list[str] = []

    def study_copy(self) -> SiennaState:
        """A state of its own for a study that changes the System as it goes.

        It holds the same case, with a System of its own on the same Julia. What a study does to
        that (a scaled load, a branch out of service, a power flow) leaves the session's
        System, what its next run goes through and its solved power flow as they were.
        """
        held = self.held
        copy = SiennaState(
            workspace=str(self._workspace) if self._workspace is not None else None,
            session_id=self._session_id,
            owner_pid=self._owner_pid,
            bridge=self._require_bridge(),
        )
        copy._held = held
        copy._key_book = self._key_book
        # What the build has to say was said for the session.
        copy._said = set(self._said)
        copy._system()
        return copy

    def _ratings(self) -> dict[str, float]:
        """The rating the case gives each branch, by key, 0 where it gives none."""
        document = self.held.document
        lines = {line.key: line.rate_a_mva or 0.0 for line in document.lines}
        return lines | {unit.key: unit.rate_a_mva or 0.0 for unit in document.transformers}

    def _pflow_answer(self) -> PflowResult:
        """The last power flow, by the ids of the case."""
        assert self._pflow_json is not None  # noqa: S101 - the caller has seen one
        return self._pflow_as_in_case(
            pflow_result(
                self._pflow_json,
                self._topology_json,
                self._names,
                self._ratings(),
                holding(self.case_document()).balance,
            )
        )

    # ---- run_pflow ------------------------------------------------------------

    def run_pflow(
        self,
        tolerance: float | None = None,
        max_iterations: int | None = None,
        flat_start: bool | None = None,
        enforce_q_limits: bool | None = None,
        method: str | None = None,
        **other: Any,
    ) -> PflowResult:
        """Solve the power flow.

        ``method`` is a name of :data:`PFLOW_METHODS`: ``"ac"`` (the default)
        is ``"newton"``, the other AC methods solve the same equations another
        way, and ``"dc"`` and ``"ptdf-dc"`` are the DC solvers, which take
        neither ``tolerance`` nor ``max_iterations`` and cannot hold reactive
        limits. ``enforce_q_limits`` holds the generators of every PV bus to
        their reactive limits. ``flat_start`` is refused: PowerFlows chooses
        between the case's voltages and a start of its own. Any ANDES-only
        option (``n_factorize``,
        ``linesearch``) that is not ``None`` raises :class:`PflowRequestError`
        naming the option, as does a ``method`` the engine does not have.
        ``tolerance`` must be a finite number above 0 and ``max_iterations``
        an integer of at least 1 (not a bool).
        """
        self.held  # noqa: B018 - no case is the first refusal
        if flat_start is not None:
            raise PflowRequestError("the Sienna engine does not take flat_start")
        if method is not None and method not in PFLOW_METHODS:
            raise PflowRequestError(
                f"the Sienna engine does not have method {short_repr(method)}; "
                f"it has {', '.join(PFLOW_METHODS)}"
            )
        if enforce_q_limits is not None and not isinstance(enforce_q_limits, bool):
            raise PflowRequestError(
                f"enforce_q_limits must be true or false, got {short_repr(enforce_q_limits)}"
            )
        is_dc = method in ("dc", "ptdf-dc")
        ac_method = "newton" if method in (None, "ac") else str(method)
        if is_dc:
            if enforce_q_limits:
                raise PflowRequestError(
                    f"method {method} computes no reactive power, so it cannot take "
                    "enforce_q_limits"
                )
            if tolerance is not None:
                raise PflowRequestError(
                    f"method {method} takes neither tolerance nor max_iterations"
                )
            if max_iterations is not None:
                raise PflowRequestError(
                    f"method {method} takes neither tolerance nor max_iterations"
                )
        for name in _ANDES_ONLY_PFLOW_OPTIONS:
            value = other.pop(name, None)
            if value is not None:
                raise PflowRequestError(
                    f"the Sienna engine does not take {name}"
                )
        for name, value in other.items():
            if value is not None:
                raise PflowRequestError(
                    f"the Sienna engine does not take {name}"
                )
        if tolerance is not None and (
            isinstance(tolerance, bool)
            or not isinstance(tolerance, int | float)
            or not math.isfinite(float(tolerance))
            or float(tolerance) <= 0
        ):
            raise PflowRequestError(
                f"tolerance must be a finite number above 0, got "
                f"{short_repr(tolerance)}"
            )
        if max_iterations is not None and (
            isinstance(max_iterations, bool)
            or not isinstance(max_iterations, int)
            or max_iterations < 1
        ):
            raise PflowRequestError(
                f"max_iterations must be a whole number of at least 1, got "
                f"{short_repr(max_iterations)}"
            )

        system = self._system()
        bridge = self._require_bridge()
        if is_dc:
            assert method is not None  # noqa: S101 - is_dc implies a method
            pflow = bridge.dc_pflow(system, method)
        else:
            pflow = self._solve_ac(
                lambda **start: bridge.pflow(
                    system,
                    tolerance=None if tolerance is None else float(tolerance),
                    max_iterations=max_iterations,
                    method=ac_method,
                    enforce_q_limits=bool(enforce_q_limits),
                    **start,
                )
            )
        self._pflow_json = pflow
        # A new operating point is not the one the last analysis linearised at.
        self._eig_result = None
        self._eig_participation = None

        log_notes(pflow.get("notes", []))

        result = self._pflow_answer()
        # The settings the JSON reports, with the fields the Sienna engine
        # has no value for set to the value that states "not used". A DC power
        # flow has no tolerance or iteration limit, so both are 0 there, and
        # the method says which solver ran.
        result.settings = PflowSettings(
            tolerance=float(pflow["tolerance"])
            if pflow.get("tolerance") is not None
            else 0.0,
            max_iterations=int(pflow["max_iterations"])
            if pflow.get("max_iterations") is not None
            else 0,
            flat_start=False,
            enforce_q_limits=bool(enforce_q_limits),
            method=str(method) if is_dc else "NR" if ac_method == "newton" else ac_method,
            n_factorize=1,
            linesearch=False,
        )
        self._pflow_settings = result.settings
        return result

    def _solve_ac(self, solve: Callable[..., dict[str, Any]]) -> dict[str, Any]:
        """The power flow ``solve`` finds from the voltages of the case or, where that is none or
        one with a bus that has collapsed, from the start the network alone gives."""

        def lowest(found: Mapping[str, Any]) -> float:
            if not found["converged"]:
                return -1.0
            on = {bus.number for bus in document.buses if bus.in_service and bus.type != "isolated"}
            return min((bus["v_pu"] for bus in found["buses"] if bus["number"] in on), default=1.0)

        document = as_it_runs(self.held.document)
        first = solve()
        before = lowest(first)
        if before >= COLLAPSED_PU:
            return first
        again = solve(start=starting_voltages(document, afresh=True))
        if lowest(again) > before:
            log.warning("%s", started_again(before < 0.0))
            return again
        # The System holds what was solved last, so the first is solved again.
        return solve()

    def _beyond_limits(self) -> list[str]:
        """What is said of the units that give more or less than their limits in the last power
        flow, which has not to keep to them. A simulation starts there and reads no such limit."""
        outputs = self._pflow_answer()
        given = {outputs.keys["generator"].get(str(idx)): row for idx, row in outputs.generator_outputs.items()}
        beyond = [
            unit.key
            for unit in self.held.document.generators
            if (row := given.get(unit.key)) is not None
            and unit.in_service
            and any(
                value is not None
                and ((low is not None and value < low - _AT_LIMIT) or (high is not None and value > high + _AT_LIMIT))
                for value, low, high in (
                    (row.p, unit.op.p_min_mw if unit.op else None, unit.op.p_max_mw if unit.op else None),
                    (row.q, unit.q_min_mvar, unit.q_max_mvar),
                )
            )
        ]
        if not beyond:
            return []
        return [
            f"{named(beyond)}: outside its limits of active or reactive power in the power flow, "
            "where the run starts. These limits have no part in the dynamics"
        ]

    def _load_notes(self, load_model: str, loads: Mapping[str, Any]) -> list[str]:
        """What a result says of the loads, from what Julia did with them."""
        own = {str(row["key"]) for row in loads.get("left") or [] if row.get("key") is not None}
        return load_notes(self.held.document, load_model, own)

    # ---- run_eig ------------------------------------------------------------

    def run_eig(self, load_model: str = "as-case") -> EigResult:
        """Small-signal analysis at the solved operating point.

        ``load_model`` is ``"as-case"``, which is what nothing asked is as well,
        ``"impedance"`` or ``"power"`` (spec section 6.3); any other value raises
        :class:`EigComputationError`. Without a converged power flow in this
        session raises :class:`EigPrerequisiteError` with the message the ANDES
        engine uses. A failure the Julia side reports (``ok`` false) arrives as
        :class:`SiennaError` carrying the answer's ``stage`` and becomes
        :class:`EigComputationError` with the stage and the message, so a case
        with no dynamic models or no solved power flow is a 422 that says why.
        """
        self.held  # noqa: B018 - no case is the first refusal
        # The same gate as the ANDES engine's, on this session's own record.
        if self._pflow_json is None or not self._pflow_json.get("converged"):
            raise EigPrerequisiteError(
                "Run the power flow first; EIG requires a converged operating point."
            )
        if self._dc_pflow_last():
            raise EigPrerequisiteError(_DC_NOT_AN_OPERATING_POINT)
        if load_model not in _LOAD_MODELS:
            raise EigComputationError(
                f'load_model must be "impedance", "power" or "as-case", got '
                f"{short_repr(load_model)}"
            )

        workspace = self._require_workspace()
        scratch = self._scratch_dir(workspace, "eig")
        sim_dir = scratch / "sim"
        sim_dir.mkdir(parents=True, exist_ok=True)
        matrix_file = sim_dir / "eig-state-matrix.bin"

        system = self._system()
        bridge = self._require_bridge()
        try:
            answer = bridge.eig(system, load_model=load_model, matrix_file=matrix_file)
        except SiennaError as exc:
            stage = getattr(exc, "stage", "eig")
            raise EigComputationError(
                f"eigenvalue analysis failed at {stage}: {start_refused(exc)}"
            ) from exc

        # State names: the unit key of the machine the state belongs to, then
        # the state as PSID names it (``gen:1-1 δ``). A device the key book has
        # no entry for (one PowerSystems renamed) falls back to the name Julia
        # gave, so a name is never empty.
        state_names: list[str] = []
        for row in answer["states"]:
            key = self._unit_key(int(row["bus"]), str(row["id"]))
            prefix = key if key is not None else str(row["device"])
            state_names.append(f"{prefix} {row['state']}")

        n_states = int(answer["n_states"])
        matrix = read_matrix(matrix_file, n_states, n_states)
        try:
            matrix_file.unlink()
        except OSError:
            log.debug("the state matrix file %s could not be removed", matrix_file.name)
        # The eigenvalues and their factors come from one decomposition of the
        # matrix, as ANDES pairs them: PSID lists the same eigenvalues, but not
        # necessarily in the order a decomposition of ours would, and a factor
        # row must belong to the eigenvalue at its position.
        eigenvalues, self._eig_participation = eigen_decomposition(matrix)
        reported = int(len(answer["eigenvalues"]))
        if len(eigenvalues) != reported:
            raise EigComputationError(
                f"the state matrix has {len(eigenvalues)} eigenvalues and the "
                f"analysis reported {reported}"
            )
        settled = [
            _settle_axis(_settle_zero(z, _ZERO_EIGENVALUE_TOL)) for z in eigenvalues
        ]

        loads = answer.get("loads") or {}
        log.info(
            "Sienna eig: load model %s, %d load(s) converted",
            load_model,
            int(loads.get("converted", 0)),
        )
        log_notes(answer.get("notes", []))
        self.eig_notes = [
            SIENNA_EIG_NOTE,
            *notes_on_start(answer.get("notes", [])),
            *self._beyond_limits(),
            *self._load_notes(load_model, loads),
            *(str(text) for text in answer.get("changed") or []),
            *self._without_models(answer),
        ]
        for text in self.eig_notes:
            log.info("%s", text)

        result = EigResult(
            eigenvalues=[ComplexNumber.from_complex(z) for z in settled],
            damping_ratios=[_compute_damping_ratio(z) for z in settled],
            frequencies_hz=[_compute_frequency_hz(z) for z in settled],
            mode_count=len(settled),
            state_count=len(settled),
            state_names=state_names,
            tds_initialized=True,
        )
        self._eig_result = result
        return result

    def eig_participation(self, mode_idx: int) -> dict[str, object]:
        """Per-mode participation factors, the same dict the ANDES engine answers.

        Served from the matrix of the session's last ``run_eig``, kept in
        memory. Without a prior ``run_eig`` raises :class:`EigPrerequisiteError`
        with the ANDES message; a ``mode_idx`` out of range raises
        :class:`ElementNotFoundError` as the ANDES engine's does.
        """
        self.held  # noqa: B018 - no case is the first refusal
        if self._eig_result is None or self._eig_participation is None:
            raise EigPrerequisiteError(
                "EIG has not been run on this session; run /eig first"
            )
        n_modes = self._eig_result.mode_count
        if mode_idx < 0 or mode_idx >= n_modes:
            raise ElementNotFoundError(
                f"mode_idx {mode_idx} out of range [0, {n_modes - 1}]"
            )
        participation = [
            {"state_name": name, "factor": factor}
            for name, factor in zip(
                self._eig_result.state_names,
                self._eig_participation[mode_idx],
                strict=False,
            )
        ]
        return {"mode_idx": mode_idx, "participation": participation}

    def _unit_key(self, bus: int, id: str) -> str | None:
        """The key of the unit Julia tells by its bus and the id its name in the System ends in."""
        for model in ("PV", "Slack"):
            key = self._names.key_of(model, f"generator-{bus}-{id}")
            if key is not None:
                return key
        return None

    def _without_models(self, answer: Mapping[str, Any]) -> list[str]:
        """What a run or an analysis says of the units it had no dynamic model for."""
        rows = answer.get("without_models") or []
        keys = {self._unit_key(int(row["bus"]), str(row["id"])) for row in rows}
        return said_of_units(unit for unit in self.held.document.generators if unit.key in keys)

    # ---- run_dispatch ---------------------------------------------------------

    def run_dispatch(
        self,
        network_model: Any,
        duals: bool = False,
        v_min_pu: float | None = None,
        v_max_pu: float | None = None,
    ) -> DispatchResult:
        """Solve the one-period economic dispatch of the loaded case.

        ``network_model`` is ``"copper_plate"``, ``"dc"``, ``"ptdf"`` or
        ``"ac"``; any other value raises :class:`DispatchRequestError` before
        any Julia
        call, mirroring the ``run_pflow`` validation messages. With no case
        loaded raises :class:`NoCaseLoadedError`, and for a case that lacks a cost or a limit
        of a unit :class:`ElementValidationError` naming the units. A :class:`SiennaError` from
        the bridge (a build or solve that failed)
        propagates unchanged; the route maps it. The notes the Julia side
        captured are logged on ``tensa.notice``.

        With ``"ac"`` every bus is held to the voltage limits of the case, and
        where the case gives none to ``v_min_pu`` and ``v_max_pu``
        (:func:`~tensa.engines.voltage_limits.opf_voltage_limits`, the rule of
        every engine; a bus left without is an :class:`ElementValidationError`).
        The other network models have no voltages and do not read the two.
        """
        self.held  # noqa: B018 - no case is the first refusal
        check_network_model(network_model)
        limits: dict[int, tuple[float, float]] | None = None
        said: list[str] = []
        document = running_case(self)
        self._require_costs(document, network_model, commits=False)
        if network_model == "ac":
            limits, said = opf_voltage_limits(document, v_min_pu, v_max_pu)
        system = self._system()
        bridge = self._require_bridge()
        payload = bridge.dispatch(
            system, network_model, duals=duals, voltage_limits=limits
        )
        said.extend(
            angle_limit_notes("sienna", "opf", {"network_model": network_model}, document)
        )
        payload["notes"] = [*said, *payload.get("notes", [])]
        log_notes(payload["notes"])
        result = dispatch_result(payload, self._names)
        for kind, name in (("generator", "generators"), ("bus", "buses"), ("branch", "branches")):
            found, result.keys[kind] = self._as_in_case(getattr(result, name), result.keys[kind])
            setattr(result, name, {str(idx): value for idx, value in found.items()})
        return result

    def _require_costs(self, document: CaseDocument, network_model: str, *, commits: bool) -> None:
        """Refuse a study of the costs of a case that lacks some, naming the units, since
        PowerSystems gives a unit without a cost a placeholder of 1 $/MWh."""
        for note in check_case(document, network_model, commits=commits):
            log.info("%s", note)

    # ---- run_uc ---------------------------------------------------------------

    def _curves(self, pieces: int) -> dict[str, Any]:
        """The ``curves`` of a commitment for the bridge, where a unit's cost is not straight."""
        found = []
        for unit in running_case(self).generators:
            entry = self._names.entry_of(unit.key)
            points = curve_in_pieces(unit, pieces) if unit.in_service else None
            if points is None or entry is None:
                continue
            own = unit.op is not None and unit.op.cost is not None and unit.op.cost.kind == "piecewise"
            found.append({"name": str(entry.idx), "points": points, "piecewise": own})
        return {"curves": found} if found else {}

    def _before(self, units_before: str) -> dict[str, Any]:
        """The ``before`` of a commitment for the bridge: what runs before the first period.

        ``as_in_case`` is the state the case gives: a unit in service runs, at its output there.
        """
        if units_before != "as_in_case":
            return {}
        found = []
        for unit in running_case(self).generators:
            entry = self._names.entry_of(unit.key)
            if entry is None or not running_before(unit):
                continue
            found.append({"name": str(entry.idx), "p_mw": output_before(unit)})
        return {"before": found} if found else {}

    def run_uc(
        self,
        network_model: Any,
        horizon_h: Any,
        resolution_min: Any,
        series: Any,
        overrides: Mapping[str, Any] | None = None,
        cost_pieces: int = 10,
        units_before: str = "all_off",
    ) -> UcResult:
        """Solve the unit commitment of the loaded case.

        HiGHS starts and stops units on straight costs only, so a quadratic cost is given to
        it in ``cost_pieces`` straight pieces; the cost of the answer is that of the curve. ``units_before`` is
        ``"all_off"`` (every unit is off before the first period) or ``"as_in_case"`` (:meth:`_before`).

        All request validation is ``check_uc_request`` and
        ``check_uc_overrides``, before any Julia call, mirroring the
        ``run_pflow`` validation messages. With no case loaded raises
        :class:`NoCaseLoadedError`; the costs are as in :meth:`run_dispatch`. A
        :class:`SiennaError` from the bridge propagates unchanged; the route maps it.
        """
        self.held  # noqa: B018 - no case is the first refusal
        check_uc_request(network_model, horizon_h, resolution_min, series)
        self._require_costs(running_case(self), str(network_model), commits=True)
        system = self._system()
        named = check_uc_overrides(overrides or {}, self._names)
        bridge = self._require_bridge()
        payload = bridge.uc(
            system,
            str(network_model),
            int(horizon_h),
            int(resolution_min),
            [float(f) for f in series],
            named,
            **self._curves(cost_pieces),
            **self._before(units_before),
        )
        log_notes(payload.get("notes", []))
        result = uc_result(payload, self._names)
        found, result.keys["generator"] = self._as_in_case(
            result.generators, result.keys["generator"]
        )
        result.generators = {str(idx): unit for idx, unit in found.items()}
        return result

    # ---- run_sim ----------------------------------------------------------------

    def run_sim(
        self,
        load_profile: Any,
        network_model: Any = "copper_plate",
        cost_pieces: int = 10,
        units_before: str = "all_off",
    ) -> SimResult:
        """Run the two-stage simulation of the loaded case, on costs as in :meth:`run_uc`.

        ``load_profile`` is 96 fractions of each load's max active power, one
        per 15-minute step of the day; ``network_model`` is
        ``"copper_plate"``, ``"dc"`` or ``"ptdf"``. All request validation is
        ``check_load_profile`` and ``check_network_model``, before any Julia
        call, mirroring the ``run_dispatch`` validation. With no case loaded
        raises :class:`NoCaseLoadedError`; the costs are as in :meth:`run_dispatch`. A
        :class:`SiennaError` from the bridge propagates unchanged; the route maps it.
        """
        self.held  # noqa: B018 - no case is the first refusal
        profile = check_load_profile(load_profile)
        check_network_model(network_model)
        self._require_costs(running_case(self), str(network_model), commits=True)
        system = self._system()
        bridge = self._require_bridge()
        payload = bridge.sim(
            system,
            profile,
            str(network_model),
            **self._curves(cost_pieces),
            **self._before(units_before),
        )
        log_notes(payload.get("notes", []))
        result = sim_result(payload, self._names)
        keys = result.keys["generator"]
        for stage in result.stages:
            for name in ("commitment", "dispatch"):
                found, _ = self._as_in_case(getattr(stage, name), keys)
                setattr(stage, name, {str(idx): series for idx, series in found.items()})
        _, result.keys["generator"] = self._as_in_case(keys, keys)
        return result

    # ---- network_matrix -------------------------------------------------------

    def _bus_axis_key(self, number: Any) -> str:
        """The key of one bus axis entry. The book holds every bus of the loaded
        case; a bus it does not hold (a reduced bus, say) falls back to the raw
        ``bus:<n>`` key so the answer stays well-formed."""
        from tensa.engines.keys import bus_key

        n = int(number)
        return self._names.key_of("Bus", n) or bus_key(n)

    def _arc_axis_entry(self, entry: Mapping[str, Any]) -> dict[str, Any]:
        """One arc axis entry as ``{"from", "to", "keys"}``: the bus numbers of
        the arc and the key of every branch in service on that arc
        (parallel circuits share an arc)."""
        from_bus = int(entry["from"])
        to_bus = int(entry["to"])
        pair = (min(from_bus, to_bus), max(from_bus, to_bus))
        keys: list[str] = []
        for branch in self._topology_json.get("branches", []):
            ends = (int(branch["from"]), int(branch["to"]))
            if (min(ends), max(ends)) != pair or not branch.get("available", True):
                continue
            key = self._names.key_of("Line", str(branch.get("name")))
            if key is not None:
                keys.append(key)
        return {"from": from_bus, "to": to_bus, "keys": keys}

    def _matrix_axis(self, axis: list[Any]) -> list[Any]:
        """One axis of the descriptor with its entries keyed: arc entries as
        ``{"from", "to", "keys"}``, bus entries as ``{"bus", "key"}``."""
        out: list[Any] = []
        for entry in axis:
            if isinstance(entry, Mapping):
                out.append(self._arc_axis_entry(entry))
            else:
                n = int(entry)
                out.append({"bus": n, "key": self._bus_axis_key(n)})
        return out

    def network_matrix(self, kind: str) -> dict[str, Any]:
        """One network matrix of the loaded case.

        ``kind`` is ``"ptdf"``, ``"lodf"``, ``"ybus"`` or ``"incidence"``; any
        other value raises :class:`NetworkMatrixKindError` before any Julia
        call. The answer is the descriptor the route serialises: the axes with
        TENSA keys, the shape, the entry count, and either the values inline
        (``values``) or, for ``ybus``, the sparse triplets (``entries``). A
        matrix with more entries than one answer carries raises
        :class:`NetworkMatrixTooLargeError` after the build.
        """
        self.held  # noqa: B018 - no case is the first refusal
        if kind not in NETWORK_MATRIX_KINDS:
            raise NetworkMatrixKindError(kind)
        system = self._system()
        workspace = self._require_workspace()
        scratch = self._scratch_dir(workspace, "network-matrix")
        file = scratch / f"{kind}.bin"
        descriptor = self._require_bridge().network_matrix(system, kind, file)

        n_rows = int(descriptor["n_rows"])
        n_cols = int(descriptor["n_cols"])
        rows_axis: list[Any] = list(descriptor["rows"])
        cols_axis: list[Any] = list(descriptor["cols"])
        rows = self._matrix_axis(rows_axis)
        cols = self._matrix_axis(cols_axis)
        answer: dict[str, Any] = {
            "kind": kind,
            "n_rows": n_rows,
            "n_cols": n_cols,
            "complex": bool(descriptor["complex"]),
            "base_mva": self.base_mva(),
            "rows": rows,
            "cols": cols,
            "distributed_slack": False,
            "notes": [
                *matrix_notes(kind, rows),
                *(taken_out_at(with_one_reference(self.held.document)[1]) if kind == "ptdf" else []),
            ],
        }
        if "ref_buses" in descriptor:
            answer["ref_buses"] = [
                self._bus_axis_key(number) for number in descriptor["ref_buses"]
            ]

        what = f"{kind} matrix"
        files = [file]
        try:
            if kind == "ybus":
                # The Julia side writes the nonzero entries alone, row by row
                # as the ANDES route lists them (0-based row, 0-based column,
                # real part, imaginary part), and says how many: the count is
                # refused by its size before the file is read, and a large
                # case's Ybus is never written dense.
                n_entries = int(descriptor["n_entries"])
                if n_entries > MAX_YBUS_ENTRIES:
                    raise NetworkMatrixTooLargeError(kind, n_entries, MAX_YBUS_ENTRIES)
                triplets = read_matrix(file, n_entries, 4, what=what, error=SiennaError)
                answer["n_entries"] = n_entries
                answer["entries"] = [
                    {"row": int(r), "col": int(c), "re": float(re), "im": float(im)}
                    for r, c, re, im in triplets.tolist()
                ]
            else:
                # A dense answer: refused by its size before the file is read.
                n_entries = n_rows * n_cols
                if n_entries > MAX_YBUS_ENTRIES:
                    raise NetworkMatrixTooLargeError(kind, n_entries, MAX_YBUS_ENTRIES)
                matrix = read_matrix(file, n_rows, n_cols, what=what, error=SiennaError)
                answer["n_entries"] = n_entries
                answer["values"] = outage_factors(matrix) if kind == "lodf" else matrix.tolist()
        finally:
            for path in files:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    log.debug("the matrix file %s could not be removed", path.name)
        return answer

    # ---- run_tds ------------------------------------------------------------

    def _dc_pflow_last(self) -> bool:
        """Whether the last power flow was a DC one, which solves a copy of the
        System and leaves no operating point a dynamic analysis can start from."""
        return self._pflow_json is not None and self._pflow_json.get("method") in (
            "dc",
            "ptdf-dc",
        )

    def _require_converged_pflow(self) -> None:
        """The gate every dynamic analysis shares: a solved AC power flow."""
        if self._pflow_json is None or not self._pflow_json.get("converged"):
            raise TdsRequestError("solve the power flow first")
        if self._dc_pflow_last():
            raise TdsRequestError(_DC_NOT_AN_OPERATING_POINT)

    def _reference_bus(self) -> int:
        """The bus the relative angles are taken against: the case's reference
        bus, else the first bus by number."""
        buses = sorted(
            int(row["number"]) for row in self._topology_json.get("buses", [])
        )
        for row in self._topology_json.get("buses", []):
            # The Julia module writes PowerSystems' bus types as they are named
            # there, ``REF`` for the reference.
            if str(row.get("type", "")).upper() == "REF":
                return int(row["number"])
        return buses[0] if buses else 0

    def _column_key(self, column: Mapping[str, Any], notes: list[str]) -> str:
        """The key part of a trace name for one column of the run's plan.

        A column whose element the key book lacks is named from its address
        (``bus 7`` or ``2-1``) and noted; the run's result must not fail for
        it.
        """
        quantity = str(column.get("quantity"))
        if column.get("kind") == "branch":
            from_bus = int(column.get("from", 0))
            to_bus = int(column.get("to", 0))
            ckt = str(column.get("ckt", ""))
            branch = next(
                (
                    self._names.key_of("Line", str(row.get("name")))
                    for row in self._topology_json.get("branches", [])
                    if (int(row["from"]), int(row["to"]), str(row.get("ckt", "")))
                    == (from_bus, to_bus, ckt)
                ),
                None,
            )
            if branch is not None:
                # Not ``build_name``: the quantity catalogue of spec section
                # 6.5 is not extended, so it has no ``i_from``/``i_to``; the
                # name is composed here, as the fallback below composes it.
                return f"{quantity}|{branch}"
            notes.append(
                f"no key for branch {from_bus}-{to_bus}-{ckt}; "
                f"its series is named {quantity}|branch {from_bus}-{to_bus}-{ckt}"
            )
            return f"{quantity}|branch {from_bus}-{to_bus}-{ckt}"
        bus = int(column.get("bus", 0))
        if column.get("kind") == "bus":
            key = self._names.key_of("Bus", bus)
            if key is not None:
                return build_name(quantity, key)
            notes.append(f"no key for bus {bus}; its series is named {quantity}|bus {bus}")
            return f"{quantity}|bus {bus}"
        id = str(column.get("id", ""))
        key = self._unit_key(bus, id)
        if key is not None:
            return build_name(quantity, key)
        notes.append(f"no key for the generator at bus {bus} id {id}; its series is named {quantity}|{bus}-{id}")
        return f"{quantity}|{bus}-{id}"

    def _disturbances_until(self, tf: float) -> list[dict[str, Any]]:
        """What a run that ends at ``tf`` goes through, as Julia takes it."""
        self._refuse_islands()
        entries = run_json_entries(self._acting, self._names, self._topology_json)
        reached = [entry for entry in entries if float(entry.get("t", entry.get("t_on", 0.0))) < tf]
        if len(reached) < len(entries):
            log.info(
                "%d event(s) or disturbance(s) at or after the end of the run are not reached",
                len(entries) - len(reached),
            )
        return reached

    def run_tds(
        self,
        tf: float,
        h: float | None = None,
        load_model: str = "as-case",
        ext_sienna: SiennaExtSpec | None = None,
        abort_event: Any = None,
        on_step: Any = None,
        **other: Any,
    ) -> dict[str, Any]:
        """The batch time-domain run, in the shape the ANDES engine answers.

        Options the engine does not have (``integrator`` other than the
        schema's default, ``tds_config_overrides``, ``dae_vars``,
        ``controllers``, and any other unexpected keyword) are refused by name
        with :class:`TdsRequestError` before anything runs, as are a ``tf`` or
        ``h`` that is not a finite number of seconds above 0 and a
        ``load_model`` outside the three of spec section 6.3. Without a
        converged power flow the refusal is "solve the power flow first".

        ``on_step`` is a per-step callback handed to the bridge's
        ``tds_run``: it is called once for the initial point and once after
        every accepted step with ``(t, values)``, and its ``False`` return
        stops the run (the P5-A contract). The streaming driver uses it to
        hand each row to the stream; ``abort_event`` is the other abort
        channel, checked here on every step through the same hook.

        The run goes through the events of the case and the pending disturbances. One at or
        after ``tf`` is not reached.
        """
        self.held  # noqa: B018 - no case is the first refusal
        integrator = other.pop("integrator", None)
        if integrator not in (None, "trapezoidal"):
            raise TdsRequestError(
                f"the Sienna engine does not take integrator {integrator!r}; "
                "it runs IDA on the residual model"
            )
        for name in _TDS_OPTIONS_NOT_TAKEN:
            value = other.pop(name, None)
            if value is not None and value != [] and value != {}:
                raise TdsRequestError(f"the Sienna engine does not take {name}")
        for name, value in other.items():
            if value is not None and value != [] and value != {}:
                raise TdsRequestError(f"the Sienna engine does not take {name}")
        if (
            isinstance(tf, bool)
            or not isinstance(tf, int | float)
            or not math.isfinite(float(tf))
            or float(tf) <= 0
        ):
            raise TdsRequestError(
                f"tf must be a finite number of seconds above 0, got {short_repr(tf)}"
            )
        if h is not None and (
            isinstance(h, bool)
            or not isinstance(h, int | float)
            or not math.isfinite(float(h))
            or float(h) <= 0
        ):
            raise TdsRequestError(
                f"h must be a finite number of seconds above 0, got {short_repr(h)}"
            )
        if load_model not in _LOAD_MODELS:
            raise TdsRequestError(
                f'load_model must be "impedance", "power" or "as-case", got '
                f"{short_repr(load_model)}"
            )
        if ext_sienna is not None:
            self._system()
            validate_ext(ext_sienna, self._names, self._topology_json)
        self._require_converged_pflow()
        system = self._system()

        ext_doc = (
            ext_to_json(ext_sienna, self._names, self._topology_json)
            if ext_sienna is not None
            else None
        )
        if ext_sienna is not None:
            for branch in ext_sienna.dynamic_branches:
                log.info(
                    "ext.sienna: branch %s is simulated dynamically (DynamicBranch)",
                    branch.target,
                )
            for inverter in ext_sienna.inverters:
                log.info(
                    "ext.sienna: generator %s runs as an inverter (%s)",
                    inverter.target,
                    inverter.parameter_set,
                )

        entries = self._disturbances_until(float(tf))

        hook: Any = on_step
        if abort_event is not None:
            user_on_step = on_step

            def hook(t: float, values: Any) -> bool:
                # The abort channel of spec section 13: False stops the run.
                try:
                    if abort_event.is_set():
                        return False
                except Exception:  # noqa: BLE001 - a broken event must not kill a run
                    pass
                if user_on_step is not None:
                    return bool(user_on_step(t, values))
                return True

        bridge = self._require_bridge()
        # ``ext`` is passed only when a document exists, as the bridge passes
        # it to Julia only then; a bridge double written before the keyword
        # existed keeps answering the runs that name no ext.
        ext_kw: dict[str, Any] = {"ext": ext_doc} if ext_doc is not None else {}
        try:
            answer = bridge.tds_run(
                system,
                tf=float(tf),
                step=h,
                disturbances=entries or None,
                load_model=load_model,
                on_step=hook,
                **ext_kw,
            )
        except SiennaError as exc:
            raise start_refused(exc) from exc
        finally:
            # As the ANDES runs do (worker.py): an abort sent while nothing ran
            # stops this run at once, and is spent by it, so it never reaches
            # the run after.
            if abort_event is not None:
                with contextlib.suppress(Exception):
                    abort_event.clear()

        status = str(answer.get("status", "failed"))
        t_values = [float(v) for v in answer.get("t", [])]
        final_t = t_values[-1] if t_values else 0.0
        steps = int(answer.get("steps", 0))
        converged = status == "completed"
        if status == "aborted":
            log.info("the run was aborted at t=%s s", final_t)
        elif status == "failed":
            log.warning("the run failed at t=%s s: %s", final_t, answer.get("error"))

        notes: list[str] = []
        columns = answer.get("columns", [])
        rows = answer.get("rows", [])
        variables: list[dict[str, Any]] = []
        angle_series: list[tuple[int, list[float | None]]] = []
        for position, column in enumerate(columns):
            name = self._column_key(column, notes)
            # The Julia side writes a value that is not finite as null (JSON has
            # no NaN); either is a gap in the series.
            values = [_finite_or_none(row[position]) for row in rows]
            variables.append({"name": name, "values": values})
            if column.get("kind") == "bus" and column.get("quantity") == "angle":
                angle_series.append((int(column.get("bus", 0)), values))

        # angle_rel of every bus against the reference bus, by the shared
        # arithmetic of engines/frames.py. rotor_angle_rel is left out: the
        # dyn plan's machines report no inertia (see _ROTOR_REL_NOTE).
        if angle_series:
            import numpy as np

            from tensa.engines.frames import angle_rel, unwrap_angle

            reference = self._reference_bus()
            bus_numbers = [bus for bus, _ in angle_series]
            reference_index = (
                bus_numbers.index(reference) if reference in bus_numbers else 0
            )
            matrix = np.asarray(
                [
                    [math.nan if value is None else value for value in values]
                    for _, values in angle_series
                ],
                dtype=float,
            ).T
            # The Julia side reports a bus angle as atan(Vi, Vr), wrapped into
            # one turn, so a bus passing pi jumps by 2 pi; each series is made
            # continuous in time before the difference, or angle_rel would
            # jump with it.
            relative = angle_rel(unwrap_angle(matrix), reference_index)
            for column_index, (bus, _) in enumerate(angle_series):
                key = self._names.key_of("Bus", bus)
                if key is None:
                    continue
                values = [
                    float(relative[row, column_index])
                    if math.isfinite(float(relative[row, column_index]))
                    else None
                    for row in range(relative.shape[0])
                ]
                variables.append({"name": build_name("angle_rel", key), "values": values})
        notes.append(_ROTOR_REL_NOTE)
        notes.extend(notes_on_start(answer.get("notes", [])))
        notes.extend(self._beyond_limits())
        notes.extend(self._load_notes(load_model, answer.get("loads") or {}))
        notes.extend(str(text) for text in answer.get("changed") or [])
        notes.extend(self._without_models(answer))

        post_payload: dict[str, Any] | None = None
        post = answer.get("post")
        if isinstance(post, Mapping) and post.get("series") is not None:
            post_variables = []
            for series in post.get("series", []):
                bus = int(series.get("bus", 0))
                id = str(series.get("id", ""))
                key = self._unit_key(bus, id)
                if key is None:
                    notes.append(
                        f"no key for the generator at bus {bus} id {id}; "
                        "its post series is left out"
                    )
                    continue
                values = [
                    float(v) if v is not None and math.isfinite(float(v)) else None
                    for v in series.get("y", [])
                ]
                post_variables.append(
                    {"name": build_name(str(series.get("quantity")), key), "values": values}
                )
            post_payload = {
                "t": [float(v) for v in post.get("t", [])],
                "variables": post_variables,
                "truncated": False,
            }

        log.info(
            "TDS to %s s: %s, %d steps, load model %s",
            tf,
            status,
            steps,
            load_model,
        )
        log_notes(answer.get("notes", []))
        loads = answer.get("loads") or {}
        for left in loads.get("left", []) or []:
            if isinstance(left, Mapping):
                log.warning(
                    "load %s at bus %s was left unconverted: %s",
                    left.get("name"),
                    left.get("bus"),
                    left.get("reason"),
                )

        payload: dict[str, Any] = {
            "converged": converged,
            "final_t": final_t,
            "callpert_count": steps,
            "integrator": "ida",
            # completed, aborted or failed: what a streamed run's end reports.
            "status": status,
            "message": answer.get("error") if status == "failed" else None,
            "traces": {
                "t": t_values,
                "variables": variables,
                "truncated": False,
            },
            "controllers": None,
            "notes": notes,
        }
        if post_payload is not None:
            payload["post"] = post_payload
        return payload

    # ---- init_tds -----------------------------------------------------------

    def init_tds(self, test_init: bool = True) -> dict[str, Any]:
        """The initialisation report, in the route's ``TdsInitResult`` shape.

        The Sienna engine has no residual-test toggle: PSID's
        ``read_initial_conditions`` always reports what it found, so
        ``test_init=False`` is refused. ``n_states`` counts the devices'
        states and ``n_algeb`` the bus voltage parts of PSID's state vector.
        Fields with no Sienna meaning (``max_residual``, ``nan_residuals``,
        ``clamped``, ``residuals``) answer the value that states "not used",
        the convention ``run_pflow`` already uses; PSID reports no residual
        table and no clamped-limits table.
        """
        self.held  # noqa: B018 - no case is the first refusal
        if not isinstance(test_init, bool):
            raise TdsRequestError(
                f"test_init must be true or false, got {short_repr(test_init)}"
            )
        if not test_init:
            raise TdsRequestError(
                "the Sienna engine always checks the initialisation; "
                "it does not take test_init false"
            )
        self._require_converged_pflow()
        system = self._system()
        answer = self._require_bridge().tds_init(system, load_model="as-case")
        initialized = bool(answer.get("initialized"))
        for note in answer.get("notes", []):
            if isinstance(note, str):
                text, level = note, "info"
            elif isinstance(note, Mapping):
                text, level = str(note.get("text", "")), str(note.get("level", "info"))
            else:
                continue
            if not initialized or level in ("warning", "error"):
                log.warning("%s", text)
            else:
                log.info("%s", text)
        # PSID's state vector holds the devices' states and, after them, the
        # real and imaginary voltage of every bus; the Julia answer's
        # ``n_states`` is the whole vector and its ``states`` the devices' part.
        # The route's fields are ANDES's: differential states and algebraic
        # variables apart.
        n_vector = int(answer.get("n_states", 0))
        n_device = len(answer.get("states", []))
        return {
            "initialized": initialized,
            "test_ok": initialized,
            "test_init": True,
            "n_states": n_device,
            "n_algeb": max(n_vector - n_device, 0),
            "max_residual": 0.0,
            "nan_residuals": 0,
            "clamped": [],
            "residuals": [],
            "diagnostics_truncated": False,
        }

    def versions(self) -> dict[str, str]:
        """The versions the running Julia reports, cached after the first call.

        For the results document of a later unit (spec section 9: "The adapter
        records the versions it ran with in every result"). They cannot change
        while the worker lives. A bridge whose ``versions()`` raises answers an
        empty dict, logged at warning: a version lookup must never fail an op.
        """
        if self._versions is None:
            try:
                reported = self._require_bridge().versions()
            except Exception as exc:  # noqa: BLE001 - never fail an op for this
                logging.getLogger("tensa.sienna").warning(
                    "could not read the Sienna versions (%s: %s)",
                    exc.__class__.__name__,
                    exc,
                )
                reported = {}
            self._versions = {str(k): str(v) for k, v in reported.items()}
        return dict(self._versions)
