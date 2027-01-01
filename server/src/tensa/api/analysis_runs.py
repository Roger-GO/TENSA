"""Run one analysis in side sessions and map its neutral options to worker ops.

The option tables are the only place where an analysis name becomes an engine's
wire arguments. An engine that cannot take an option is refused while the request
is checked, never silently given a different calculation. This module imports no
engine package; the engines run in their own worker processes.
"""

from __future__ import annotations

import asyncio
import contextlib
import math
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal, NamedTuple, Protocol, cast

from fastapi import HTTPException, status

from tensa.api.error_mapping import map_worker_error
from tensa.api.routes.eig import eig_answer
from tensa.api.routes.pflow import _result_from_payload
from tensa.api.routes.results_doc import _eig_result, _key_book, _pflow_result
from tensa.api.schemas.keys import KeyEntrySchema
from tensa.api.schemas.tds import TdsTraces, TdsTraceSeries
from tensa.core.errors import ElementValidationError, EngineUnavailableError
from tensa.core.messages import MessageLevel
from tensa.core.pflow_options import MAX_ITERATIONS_MAX
from tensa.core.session import SessionExpiredError, SessionManager, WorkerError
from tensa.core.session.calculate import by_the_ids_of_the_case, refuse_left_out, refuse_unfit
from tensa.core.session.side import SideSession, SideSessionsFullError
from tensa.core.stream import decode_batch
from tensa.engines import routine_unavailable
from tensa.engines.analyses import analysis
from tensa.engines.angle_limits import angle_limit_notes, branches_of
from tensa.engines.at_limits import mark_limits
from tensa.engines.capabilities import engine_capabilities
from tensa.engines.case_doc import CaseDocument
from tensa.engines.fidelity import UNSUPPORTED, model_notes
from tensa.engines.in_step import OutOfStep, beside_a_short, out_of_step, what_to_say
from tensa.engines.lacking import LEAVE_OUT
from tensa.engines.left_without import said_of_units, units_left_without
from tensa.engines.loading import loading_pct
from tensa.engines.needs import too_little_power
from tensa.engines.ops import ENGINE_LABELS, engines_with_op
from tensa.engines.results_doc import (
    EngineBlock,
    ResultsDocError,
    ResultsDocument,
    eig_document,
    matrix_document,
    opf_document,
    pflow_document,
    short_circuit_document,
    study_document,
    tds_document,
)
from tensa.engines.study_doc import Disturbance, StudyDocError, StudyDocument

#: A bound for a worker that never answers. A study of a large system is let run,
#: since whoever asked for it can cancel it.
ANALYSIS_TIMEOUT = 6 * 3600.0

#: The engines that are told what a run goes through before it, and not with it.
_TOLD_BEFORE = frozenset({"andes", "sienna"})


class AnalysisRequestLike(Protocol):
    """The part of an analyses request the runner reads."""

    routine: str
    options: dict[str, Any]
    engine_options: dict[str, dict[str, Any]]
    load_model: Literal["impedance", "power"] | None
    disturbances: list[Disturbance] | None


@dataclass
class EngineAnalysisOutcome:
    """One engine's answer, or its problem; one failure hides no other answer."""

    engine: str
    ran: bool
    #: What the case and the calculation took, without the start of the engine.
    seconds: float
    document: ResultsDocument | None
    problem: dict[str, Any] | None
    notes: list[str]
    #: What of the notes is about the engine's models of the case, for a comparison.
    model_notes: list[str] = field(default_factory=list)
    #: The answer as the engine's own route gives it, where it has one the page shows.
    result: dict[str, Any] | None = None
    #: How long this run waited for its engine to start.
    start_seconds: float = 0.0
    #: Where the machines of a time-domain run fell out of step, whichever engine it is.
    out_of_step: OutOfStep | None = None


class _Answered(NamedTuple):
    """What one engine answered: its document, what to say of it, and its own route's answer."""

    document: ResultsDocument
    notes: list[str]
    result: dict[str, Any] | None = None
    out_of_step: OutOfStep | None = None


@dataclass(frozen=True)
class _Operation:
    """The worker op and argument mapping of one engine and routine."""

    op: str
    arguments: Callable[[Mapping[str, Any], str | None], dict[str, Any]]


def _without_none(values: Mapping[str, Any]) -> dict[str, Any]:
    return {name: value for name, value in values.items() if value is not None}


def _pflow_arguments(options: Mapping[str, Any], load_model: str | None) -> dict[str, Any]:
    del load_model
    return _without_none(
        {
            name: options.get(name)
            for name in (
                "tolerance",
                "max_iterations",
                "enforce_q_limits",
                "method",
                "distributed_slack",
            )
        }
    )


#: ANDES's own names of the solution methods.
_ANDES_METHODS = {"newton": "NR", "dishonest_newton": "dishonest", "newton_krylov": "NK"}


def _andes_pflow_arguments(options: Mapping[str, Any], load_model: str | None) -> dict[str, Any]:
    arguments = _pflow_arguments(options, load_model)
    if "method" in arguments:
        arguments["method"] = _ANDES_METHODS[arguments["method"]]
    if "max_iterations" in arguments:
        # The slow methods of other engines take more than ANDES allows, and none of its own
        # gets anywhere near its limit.
        arguments["max_iterations"] = min(arguments["max_iterations"], MAX_ITERATIONS_MAX)
    return arguments


def _sienna_dcpf(options: Mapping[str, Any], load_model: str | None) -> dict[str, Any]:
    del options, load_model
    return {"method": "dc"}


def _no_arguments(options: Mapping[str, Any], load_model: str | None) -> dict[str, Any]:
    del options, load_model
    return {}


def _eig_arguments(options: Mapping[str, Any], load_model: str | None) -> dict[str, Any]:
    del options
    return {"load_model": load_model}


def _tds_arguments(options: Mapping[str, Any], load_model: str | None) -> dict[str, Any]:
    return {
        "tf": options["t_end"],
        "h": options["step"],
        "load_model": load_model,
    }


def _veragrid_tds(options: Mapping[str, Any], load_model: str | None) -> dict[str, Any]:
    return {
        "t_end": options["t_end"],
        "step": options["step"],
        "load_model": load_model,
    }


def _sienna_opf(options: Mapping[str, Any], load_model: str | None) -> dict[str, Any]:
    return {**_opf_arguments(options, load_model), "duals": True}


def _opf_arguments(options: Mapping[str, Any], load_model: str | None) -> dict[str, Any]:
    del load_model
    return _without_none(
        {name: options.get(name) for name in ("network_model", "v_min_pu", "v_max_pu")}
    )


def _veragrid_opf(options: Mapping[str, Any], load_model: str | None) -> dict[str, Any]:
    own = ("quadratic_costs", "losses", "tolerance", "max_iterations")
    return _opf_arguments(options, load_model) | _without_none(
        {name: options.get(name) for name in own}
    )


def _short_circuit_arguments(
    options: Mapping[str, Any], load_model: str | None
) -> dict[str, Any]:
    del load_model
    return _without_none(
        {
            "buses": options.get("buses"),
            "r_fault_pu": options.get("r_fault_pu"),
            "x_fault_pu": options.get("x_fault_pu"),
            "rated_power_factor": options.get("rated_power_factor"),
        }
    )


def _matrix_arguments(options: Mapping[str, Any], load_model: str | None) -> dict[str, Any]:
    del load_model
    return {name: options[name] for name in ("kind", "outage") if options.get(name) is not None}


_OPERATIONS: dict[tuple[str, str], _Operation] = {
    ("andes", "pflow"): _Operation("run_pflow", _andes_pflow_arguments),
    ("sienna", "pflow"): _Operation("run_pflow", _pflow_arguments),
    ("pandapower", "pflow"): _Operation("run_pflow", _pflow_arguments),
    ("veragrid", "pflow"): _Operation("run_pflow", _pflow_arguments),
    ("sienna", "dcpf"): _Operation("run_pflow", _sienna_dcpf),
    ("pandapower", "dcpf"): _Operation("run_dcpf", _no_arguments),
    ("veragrid", "dcpf"): _Operation("run_dcpf", _no_arguments),
    ("andes", "eig"): _Operation("run_eig", _eig_arguments),
    ("sienna", "eig"): _Operation("run_eig", _eig_arguments),
    ("veragrid", "eig"): _Operation("run_eig", _eig_arguments),
    ("andes", "tds"): _Operation("run_tds", _tds_arguments),
    ("sienna", "tds"): _Operation("run_tds", _tds_arguments),
    ("veragrid", "tds"): _Operation("run_tds", _veragrid_tds),
    ("sienna", "opf"): _Operation("run_dispatch", _sienna_opf),
    ("pandapower", "opf"): _Operation("run_opf", _opf_arguments),
    ("veragrid", "opf"): _Operation("run_opf", _veragrid_opf),
    ("pandapower", "short_circuit"): _Operation("run_short_circuit", _short_circuit_arguments),
    ("veragrid", "short_circuit"): _Operation("run_short_circuit", _short_circuit_arguments),
    ("sienna", "matrices"): _Operation("network_matrix", _matrix_arguments),
    ("pandapower", "matrices"): _Operation("network_matrix", _matrix_arguments),
    ("veragrid", "matrices"): _Operation("network_matrix", _matrix_arguments),
}


def operation_for(engine: str, routine: str) -> tuple[str, dict[str, Any]]:
    """The op and unchecked argument template of an engine and routine.

    This lookup is also the refusal table: an absent pair names exactly what the
    engine cannot run. Option values are checked by the API before it gets here.
    """
    item = analysis(routine)
    if item.study:
        if engine not in item.engines:
            raise ElementValidationError(f"{engine} has no study {routine!r}")
        return "run_routine", {}
    try:
        operation = _OPERATIONS[(engine, routine)]
    except KeyError:
        raise ElementValidationError(f"{engine} has no analysis {routine!r}") from None
    return operation.op, {}


def operation_args(
    engine: str,
    routine: str,
    options: Mapping[str, Any],
    engine_options: Mapping[str, Any],
    load_model: str | None,
) -> tuple[str, dict[str, Any]]:
    """Map checked neutral and engine-specific options to one worker invocation."""
    item = analysis(routine)
    if item.study:
        if engine not in item.engines:
            raise ElementValidationError(f"{engine} has no study {routine!r}")
        # Which models a run goes without is settled before the study is asked for.
        asked = {name: value for name, value in engine_options.items() if name != LEAVE_OUT}
        return "run_routine", {"routine": routine, "options": {**options, **asked}}
    try:
        operation = _OPERATIONS[(engine, routine)]
    except KeyError:
        raise ElementValidationError(f"{engine} has no analysis {routine!r}") from None
    merged = {**options, **engine_options}
    return operation.op, operation.arguments(merged, load_model)


def finite_json(value: Any) -> Any:
    """Make a worker answer safe for JSON: every non-finite number becomes null."""
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, Mapping):
        return {str(name): finite_json(item) for name, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [finite_json(item) for item in value]
    return value


def _tds_args(study: StudyDocument, engine: str) -> dict[str, Any]:
    """The run_tds args of a tds study's options, shared with ``POST /studies``."""
    options = study.options
    if "t_end" not in options:
        raise StudyDocError("a tds study needs options.t_end")
    args: dict[str, Any] = {"tf": options["t_end"]}
    if "step" in options:
        args["h"] = options["step"]
    args["load_model"] = study.load_model
    method = options.get("method")
    if method is not None and engine == "andes":
        if method == "adaptive":
            raise StudyDocError("an andes tds study takes no adaptive method")
    elif method is not None:
        args["solver"] = method
    return args


async def streamed_tds(
    stream: Callable[..., Awaitable[Any]], sid: str, args: dict[str, Any]
) -> tuple[Any, TdsTraces]:
    """Collect a run of ANDES into traces. Its stream has every bus and machine, and a run
    that answers once it has ended only the variables it is given by name."""
    names: list[str] = []
    times: list[float] = []
    rows: list[list[float]] = []

    async def on_metadata(metadata: dict[str, Any]) -> None:
        names.extend(str(name) for name in metadata.get("var_columns") or [])

    async def on_frame(frame: bytes) -> None:
        t, values = decode_batch(frame)
        times.extend(float(value) for value in t)
        rows.extend(values.tolist())

    try:
        payload = await stream(
            sid,
            "run_tds",
            {**args, "stream": True},
            on_metadata=on_metadata,
            on_frame=on_frame,
            timeout=ANALYSIS_TIMEOUT,
        )
    except SessionExpiredError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    traces = TdsTraces(
        t=times,
        variables=[
            TdsTraceSeries(name=name, values=[row[index] for row in rows])
            for index, name in enumerate(names)
        ],
        truncated=False,
    )
    return payload, traces


def pflow_wire(payload: Any) -> dict[str, Any]:
    """Put a worker power-flow answer in the shape its result reader takes."""
    return _result_from_payload(dict(payload), run_id="analysis", engine="").model_dump(mode="json")


def _without_factors(document: ResultsDocument) -> list[str]:
    """What to say of the outages an outage factor matrix has null for."""
    matrix = document.tables.matrix
    if matrix is None or matrix.kind != "lodf" or not matrix.values:
        return []
    empty = [
        key
        for column, key in enumerate(matrix.col_keys)
        if any(row[column] is None for row in matrix.values)
    ]
    if not empty:
        return []
    listed = ", ".join(empty[:5]) + (f" and {len(empty) - 5} more" if len(empty) > 5 else "")
    return [f"The loss of each of these splits the network, so it has no factors: {listed}."]


def _why_no_power_flow(payload: Any, wire: Mapping[str, Any]) -> str:
    """What to say of a power flow without a solution: the engine's own words where it has some."""
    said = payload.get("notes") if isinstance(payload, dict) else None
    if isinstance(said, list) and said:
        return " ".join(str(note) for note in said)
    # An engine that keeps no count of its iterations gives none.
    after = f" after {wire['iterations']} iterations" if wire["iterations"] else ""
    return (
        f"The power flow did not converge{after}. More iterations, "
        "another method or a case with less load may have a solution."
    )


def _run_status(payload: Any) -> Literal["completed", "aborted", "failed"]:
    if isinstance(payload, dict):
        run_status = payload.get("status")
        if run_status in ("completed", "aborted", "failed"):
            return cast(Literal["completed", "aborted", "failed"], run_status)
        if run_status == "cancelled":
            return "aborted"
        if payload.get("aborted"):
            return "aborted"
        if payload.get("completed") is False or payload.get("converged") is False:
            return "failed"
    return "completed"


def _why_it_ended(payload: Any, outcome: str, t_end: float) -> list[str]:
    """What to say of a time-domain run that did not go as asked, in its notes."""
    if outcome == "completed" or not isinstance(payload, dict):
        return []
    at = float(payload.get("final_t") or 0.0)
    if outcome == "aborted":
        return [f"The run was stopped at t = {at:g} s of the {t_end:g} s asked for."]
    said = payload.get("message") or payload.get("error")
    if said:
        return [str(said)]
    if at >= t_end * (1 - 1e-9):
        return [
            f"The run reached t = {at:g} s, but it did not start at rest: the dynamic models "
            "could not be initialised on the power flow, so its values cannot be relied on."
        ]
    return [f"The solver did not converge: the run ended at t = {at:g} s of the {t_end:g} s asked for."]


def _versions(engine: str, payload: Any) -> dict[str, str]:
    """The versions the answer names, or those of the installed engine."""
    found = payload.get("versions") if isinstance(payload, dict) else None
    if not isinstance(found, dict) or not found:
        found = engine_capabilities(engine)["versions"]
    return {str(name): str(version) for name, version in found.items()}


def _sienna_opf_wire(
    payload: Mapping[str, Any], ratings: Mapping[str, float | None]
) -> dict[str, Any]:
    """Read the dispatch answer as the common OPF answer, without inventing values.

    The objective is the whole cost of the dispatch, the constant terms of the cost
    curves included, as every engine's is; PowerSimulations' own leaves them out. An
    AC answer has its buses and branches as rows; the linear ones have the prices and
    the flows alone, by key, and a bus or a branch gets what there is of it. ``ratings``
    are those of the branches in MVA, by key, which the loadings are worked out from.
    """
    raw_keys = payload.get("keys")
    keys = raw_keys if isinstance(raw_keys, dict) else {}

    def rows(kind: str) -> list[dict[str, Any]]:
        source = payload.get(kind)
        if not isinstance(source, dict):
            return []
        answer: list[dict[str, Any]] = []
        key_map = keys.get(
            {"generators": "generator", "buses": "bus", "branches": "branch"}[kind],
            {},
        )
        for idx, value in source.items():
            if isinstance(value, dict):
                answer.append({**value, "key": key_map.get(idx, value.get("key", str(idx)))})
        return answer

    generators = [
        {
            "key": row["key"],
            "p_mw": row.get("p_mw", row.get("p")),
            "q_mvar": row.get("q_mvar", row.get("q")),
        }
        for row in rows("generators")
    ]
    buses = [
        {
            "key": row["key"],
            "v_pu": row.get("v_pu", row.get("v")),
            "angle_rad": row.get("angle_rad", row.get("angle")),
            "price_usd_mwh": row.get("price_usd_mwh", row.get("price")),
        }
        for row in rows("buses")
    ]
    branches = [
        {
            "key": row["key"],
            "p_from_mw": row.get("p_from_mw", row.get("p_from")),
            "loading_pct": loading_pct(
                ratings.get(row["key"]),
                *(row.get(name) for name in ("p_from_mw", "q_from_mvar", "p_to_mw", "q_to_mvar")),
            ),
        }
        for row in rows("branches")
    ]
    prices = payload.get("prices_usd_mwh") or {}
    for bus in buses:
        if bus["price_usd_mwh"] is None:
            bus["price_usd_mwh"] = prices.get(bus["key"])
    if not buses:
        buses = [
            {"key": key, "v_pu": None, "angle_rad": None, "price_usd_mwh": price}
            for key, price in prices.items()
        ]
    if not branches:
        branches = [
            {
                "key": key,
                "p_from_mw": flow,
                # A lossless flow is the same at both ends.
                "loading_pct": loading_pct(ratings.get(key), flow, None, -flow, None),
            }
            for key, flow in (payload.get("flows_mw") or {}).items()
        ]
    return {
        "converged": payload.get("converged", True),
        "status": payload.get("status", payload.get("termination_status", "unknown")),
        "objective_usd_h": payload.get("objective_check_per_h"),
        "network_model": payload.get("network_model"),
        "generators": generators,
        "buses": buses,
        "branches": branches,
    }


def _acting(
    request: AnalysisRequestLike, exchange: Mapping[str, Any]
) -> tuple[list[Disturbance], list[str]]:
    """What the run goes through: the list asked for, or what acts in the open case."""
    if request.disturbances is not None:
        return list(request.disturbances), []
    return (
        [Disturbance.model_validate(item) for item in exchange.get("acting", [])],
        [str(note) for note in exchange.get("acting_notes", [])],
    )


async def _solve_first(manager: SessionManager, session_id: str) -> dict[str, Any]:
    """The power flow a dynamic analysis starts from, which has to have a solution."""
    solved = await _invoke(manager, session_id, "run_pflow", {})
    if not isinstance(solved, dict) or not solved.get("converged"):
        raise ElementValidationError(
            "the power flow did not converge, so there is no operating point to start from"
        )
    return solved


async def keys_of(manager: SessionManager, session_id: str) -> list[dict[str, Any]]:
    """The keys of the case a session holds, with the ids of each."""
    answer = await _invoke(manager, session_id, "list_keys", {})
    entries = answer.get("keys", answer) if isinstance(answer, dict) else answer
    if not isinstance(entries, list):
        raise ResultsDocError("the engine did not answer with its list of keys")
    return cast(list[dict[str, Any]], entries)


async def _invoke(
    manager: SessionManager, session_id: str, op: str, args: dict[str, Any], timeout: float = ANALYSIS_TIMEOUT
) -> Any:
    return finite_json(await manager.invoke(session_id, op, args, timeout=timeout))


async def _document_for_run(
    manager: SessionManager,
    engine: str,
    request: AnalysisRequestLike,
    exchange: dict[str, Any],
    side: Any,
) -> _Answered:
    """Run the mapped op and turn its answer into the neutral document."""
    op, args = operation_args(
        engine,
        request.routine,
        request.options,
        request.engine_options.get(engine, {}),
        request.load_model,
    )
    study: dict[str, Any] = {
        "routine": request.routine,
        "options": request.options,
        "engine_options": request.engine_options.get(engine, {}),
        "load_model": request.load_model,
    }
    notes: list[str] = []
    keys: list[dict[str, Any]] = []
    if request.routine == "tds":
        acting, notes = _acting(request, exchange)
        told = [item.model_dump(mode="json", exclude_none=True) for item in acting]
        study["disturbances"] = told
        if engine in _TOLD_BEFORE:
            await _invoke(manager, side.session_id, "go_through", {"disturbances": told})
            keys = await keys_of(manager, side.session_id)
        else:
            args["disturbances"] = told
    if request.routine in ("eig", "tds"):
        await _solve_first(manager, side.session_id)
    if op == "run_tds" and engine == "andes":
        payload, traces = await streamed_tds(manager.invoke_streaming, side.session_id, args)
    else:
        payload = await _invoke(
            manager,
            side.session_id,
            op,
            args,
            timeout=ANALYSIS_TIMEOUT,
        )
        if op == "run_tds":
            traces = TdsTraces.model_validate(payload["traces"])
    block = EngineBlock(name=engine, versions=_versions(engine, payload))
    if isinstance(payload, dict) and isinstance(payload.get("notes"), list):
        notes.extend(str(note) for note in payload["notes"])
    if request.routine in ("pflow", "dcpf"):
        wire = pflow_wire(payload)
        if not wire["converged"]:
            raise ResultsDocError(_why_no_power_flow(payload, wire))
        document = pflow_document(_pflow_result(wire), engine=block, study=study)
        if request.routine != "pflow":
            return _Answered(document, notes)
        named = by_the_ids_of_the_case(dict(payload), exchange["held"]["handles"])
        own = _result_from_payload(named, run_id=uuid.uuid4().hex, engine=engine)
        return _Answered(document, notes, own.model_dump(mode="json"))
    if request.routine == "eig":
        document = eig_document(_eig_result(dict(payload)), engine=block, study=study)
        result = eig_answer(dict(payload), engine)
        return _Answered(document, notes, result.model_dump(mode="json"))
    if request.routine == "tds":
        book = None
        if engine == "andes":
            book = _key_book([KeyEntrySchema.model_validate(entry) for entry in keys])
        outcome = _run_status(payload)
        # First, where the reader of a run that did not go as asked is told to look.
        notes = [*_why_it_ended(payload, outcome, float(request.options["t_end"])), *notes]
        document, skipped, document_notes = tds_document(
            traces,
            engine=block,
            study=study,
            status=outcome,
            key_book=book,
        )
        notes.extend(document_notes)
        notes.extend(f"{item.name}: {item.reason}" for item in skipped)
        case = CaseDocument.model_validate(exchange["document"])
        apart = out_of_step(document, case, acting)
        if apart is not None:
            # An engine that ends its run there says so in words of its own, first of its notes.
            ended = outcome == "failed" and "out of step" in str(payload.get("message"))
            notes = [what_to_say(apart, case, ended=ended), *notes[1 if ended else 0 :]]
        elif outcome == "failed":
            why = beside_a_short(case, acting, request.load_model, float(payload.get("final_t") or 0.0))
            notes[1:1] = [why] if why else []
        return _Answered(document, notes, out_of_step=apart)
    if request.routine == "opf":
        dispatch = payload
        if engine == "sienna":
            case = CaseDocument.model_validate(exchange["document"])
            ratings = {branch.key: branch.rate_a_mva for branch in branches_of(case)}
            dispatch = _sienna_opf_wire(payload, ratings)
        return _Answered(opf_document(dispatch, engine=block, study=study), notes)
    if request.routine == "short_circuit":
        return _Answered(short_circuit_document(payload, engine=block, study=study), notes)
    if request.routine == "matrices":
        document = matrix_document(payload, engine=block, study=study)
        return _Answered(document, [*notes, *_without_factors(document)])
    # A study keeps its notes in its table too.
    unused = _unused_notes(request.routine, side)
    payload = {**payload, "notes": notes_of_a_run(payload.get("notes") or [], unused)}
    return _Answered(study_document(payload, engine=block, study=study), notes)


def _limits_not_held(
    engine: str, request: AnalysisRequestLike, exchange: Mapping[str, Any]
) -> list[str]:
    """The angle limits of the case this run leaves out, by the names the case has."""
    document = CaseDocument.model_validate(exchange["document"])
    asked = {**request.options, **request.engine_options.get(engine, {})}
    return angle_limit_notes(engine, request.routine, asked, document)


async def _model_notes(
    manager: SessionManager,
    engine: str,
    request: AnalysisRequestLike,
    side: Any,
    document: CaseDocument,
    lacking: list[dict[str, str]],
) -> list[str]:
    """What the engine models otherwise than the case has it, or not at all, and what it has in
    the place of a unit that keeps no model."""
    if "dynamics" not in analysis(request.routine).needs:
        return []
    if engine in engines_with_op("fidelity"):
        entries = await _invoke(manager, side.session_id, "fidelity", {})
    else:
        # A row without an id is of a device on no unit, as a motor, which goes by its load.
        on = {(device.kind, device.refs.get("bus")): device.key.split("/")[0] for device in document.devices}
        entries = [
            {
                "state": UNSUPPORTED,
                "model": row["model"],
                "key": f"gen:{row['bus']}-{row['id']}"
                if row["id"]
                else on.get((row["model"], f"bus:{row['bus']}"), f"bus:{row['bus']}"),
            }
            for row in lacking
        ]
    return [
        *model_notes(ENGINE_LABELS[engine], entries, linear=request.routine == "eig"),
        *said_of_units(units_left_without(document, lacking)),
    ]


def _problem(exc: Exception) -> dict[str, Any]:
    """Turn one engine's failure into the problem document of its outcome."""
    if isinstance(exc, WorkerError):
        mapped = map_worker_error(exc)
        worker_detail = (
            mapped.detail
            if isinstance(mapped.detail, dict)
            else {"detail": str(mapped.detail)}
        )
        return worker_detail | {
            "status": mapped.status_code,
            "category": exc.category,
            "detail": worker_detail.get("detail", exc.detail),
            "recovery": worker_detail.get("recovery"),
        }
    if isinstance(exc, HTTPException):
        http_detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
        return {
            "status": exc.status_code,
            "category": "request_refused",
            "detail": http_detail,
            "recovery": None,
        }
    if isinstance(exc, SideSessionsFullError):
        return {
            "status": 503,
            "category": "TooManyAnalyses",
            "detail": str(exc),
            "recovery": None,
        }
    if isinstance(exc, EngineUnavailableError):
        return {
            "status": 409,
            "category": type(exc).__name__,
            "detail": str(exc),
            "recovery": None,
        }
    if isinstance(exc, (ElementValidationError, ResultsDocError, StudyDocError, ValueError)):
        return {
            "status": 422,
            "category": type(exc).__name__,
            "detail": str(exc),
            "recovery": None,
        }
    return {
        "status": 500,
        "category": type(exc).__name__,
        "detail": str(exc),
        "recovery": None,
    }


def _unused_notes(routine: str, side: Any) -> list[str]:
    """What the engine said of the dynamic models, for an analysis that uses none."""
    return [] if "dynamics" in analysis(routine).needs else list(side.dynamics_notes)


def notes_of_a_run(notes: Iterable[str], unused: Iterable[str] = ()) -> list[str]:
    """``notes``, each once, without those on what this analysis does not read."""
    left_out = set(unused)
    return [note for note in dict.fromkeys(notes) if note not in left_out]


@contextlib.asynccontextmanager
async def _telling(manager: SessionManager, owner_id: str, side: SideSession) -> AsyncIterator[None]:
    """What the engine logs meanwhile goes to the messages of the session."""
    with manager.telling(owner_id, side):
        yield


def said_of_a_run(outcome: EngineAnalysisOutcome) -> list[tuple[MessageLevel, str]]:
    """What the messages of the session say of an outcome: why it failed, what of its models may
    change the numbers, and the rest of its notes."""
    said: list[tuple[MessageLevel, str]] = []
    if outcome.problem is not None:
        said.append(("error", str(outcome.problem.get("detail") or "The run failed.")))
    document = outcome.document
    early = outcome.out_of_step is not None or (
        document is not None and document.status != "completed"
    )
    for place, note in enumerate(outcome.notes):
        # The first note of a run that ended early says so.
        warns = (early and place == 0) or note in outcome.model_notes
        said.append(("warning" if warns else "info", note))
    return said


async def run_on_engine(
    manager: SessionManager,
    owner_id: str,
    engine: str,
    request: AnalysisRequestLike,
    exchange: dict[str, Any],
) -> EngineAnalysisOutcome:
    """Run one engine under its side session's lock and answer its outcome.

    What the engine would refuse of the case is refused before it is started for it. An unchanged
    case is loaded once for all of them: each analysis starts from the case, whatever the one
    before left.
    """
    started = time.monotonic()
    starting = 0.0
    notes: list[str] = []
    models: list[str] = []
    side: Any = None
    document: ResultsDocument | None = None
    result: dict[str, Any] | None = None
    apart: OutOfStep | None = None
    problem: dict[str, Any] | None = None
    try:
        unavailable = routine_unavailable(engine, request.routine)
        if unavailable is not None:
            raise unavailable
        leave_out = bool(request.engine_options.get(engine, {}).get(LEAVE_OUT))
        uses_models = "dynamics" in analysis(request.routine).needs
        lacking = await asyncio.to_thread(
            refuse_unfit,
            engine,
            request.routine,
            exchange["document"],
            leave_out=leave_out or not uses_models,
        )
        side = await manager.side_session(owner_id, engine)
        async with side.lock, _telling(manager, owner_id, side):
            starting = await manager.get_ready(side)
            await manager.forget_stop(side.session_id)
            # What the last run left is gone, so nothing of it can be read or started from.
            side.solved = None
            side.ran.clear()
            await manager.hand_over(side, exchange)
            notes.extend(
                note for note in side.notes if note not in _unused_notes(request.routine, side)
            )
            if uses_models and not leave_out:
                refuse_left_out(side)
            answered = await _document_for_run(manager, engine, request, exchange, side)
            document, said, result, apart = answered
            said.extend(_limits_not_held(engine, request, exchange))
            case = CaseDocument.model_validate(exchange["document"])
            mark_limits(document, case)
            # What the engine found it lacks once it had the case counts before what was known.
            models = await _model_notes(
                manager, engine, request, side, case, side.left_out or lacking
            )
            ended_early = document.status != "completed" or apart is not None
            notes = [*said, *notes, *models] if ended_early else [*notes, *said, *models]
    except TimeoutError:
        # The worker is still at it and would keep the next analysis waiting.
        await manager.drop_side_session(owner_id, engine)
        problem = {
            "status": 504,
            "category": "Timeout",
            "detail": f"{engine} did not answer within {ANALYSIS_TIMEOUT / 3600:g} hours and was stopped",
            "recovery": None,
        }
    except Exception as exc:  # noqa: BLE001 - one engine's failure is an outcome beside the others
        problem = _problem(exc)
        if request.routine == "opf":
            # Each engine says that it found no solution in words of its own, and none says why.
            asked = {**request.options, **request.engine_options.get(engine, {})}
            alone = asked.get("network_model") != "copper_plate"
            why = too_little_power(CaseDocument.model_validate(exchange["document"])) if alone else None
            problem |= {"detail": f"{why} ({problem['detail']})"} if why else {}
    return EngineAnalysisOutcome(
        engine=engine,
        ran=document is not None,
        seconds=time.monotonic() - started - starting,
        start_seconds=starting,
        document=document,
        problem=problem,
        notes=notes_of_a_run(notes, [] if side is None else _unused_notes(request.routine, side)),
        model_notes=models,
        result=result,
        out_of_step=apart,
    )


__all__ = [
    "ANALYSIS_TIMEOUT",
    "EngineAnalysisOutcome",
    "finite_json",
    "operation_args",
    "operation_for",
    "run_on_engine",
    "said_of_a_run",
]
