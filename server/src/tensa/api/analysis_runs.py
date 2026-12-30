"""Run one analysis in side sessions and map its neutral options to worker ops.

The option tables are the only place where an analysis name becomes an engine's
wire arguments. An engine that cannot take an option is refused while the request
is checked, never silently given a different calculation. This module imports no
engine package; the engines run in their own worker processes.
"""

from __future__ import annotations

import asyncio
import math
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol, cast

from fastapi import HTTPException, status

from tensa.api.error_mapping import map_worker_error
from tensa.api.routes.pflow import _result_from_payload
from tensa.api.routes.results_doc import _eig_result, _key_book, _pflow_result
from tensa.api.schemas.keys import KeyEntrySchema
from tensa.api.schemas.tds import TdsTraces, TdsTraceSeries
from tensa.core.errors import ElementValidationError, EngineUnavailableError
from tensa.core.pflow_options import MAX_ITERATIONS_MAX
from tensa.core.session import SessionExpiredError, SessionManager, WorkerError
from tensa.core.session.side import SideSessionsFullError
from tensa.core.stream import decode_batch
from tensa.engines import routine_unavailable
from tensa.engines.analyses import analysis
from tensa.engines.andes.case_doc import CONVERTER_MODELS
from tensa.engines.angle_limits import angle_limit_notes
from tensa.engines.capabilities import engine_capabilities
from tensa.engines.case_doc import CaseDocument
from tensa.engines.doc_matpower import MATPOWER_HOLDS_NO
from tensa.engines.doc_raw import RAW_HOLDS_NO
from tensa.engines.exchange_names import (
    names_by_handle,
    names_in_file,
    renamed,
    reversed_names,
)
from tensa.engines.fidelity import model_notes
from tensa.engines.ops import ENGINE_LABELS, HOME_ENGINES, engines_with_op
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
from tensa.engines.sienna.dyr_models import lacking_records, refusal
from tensa.engines.study_doc import Disturbance, StudyDocError, StudyDocument

#: A bound for a worker that never answers. A study of a large system is let run,
#: since whoever asked for it can cancel it.
ANALYSIS_TIMEOUT = 6 * 3600.0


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
    seconds: float
    document: ResultsDocument | None
    problem: dict[str, Any] | None
    notes: list[str]
    #: What of the notes is about the engine's models of the case, for a comparison.
    model_notes: list[str] = field(default_factory=list)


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
    return {"load_model": load_model or "impedance"}


def _home_tds_arguments(options: Mapping[str, Any], load_model: str | None) -> dict[str, Any]:
    return {
        "tf": options["t_end"],
        "h": options["step"],
        "load_model": load_model or "impedance",
    }


def _veragrid_tds(options: Mapping[str, Any], load_model: str | None) -> dict[str, Any]:
    return {
        "t_end": options["t_end"],
        "step": options["step"],
        "load_model": load_model or "impedance",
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
    ("andes", "tds"): _Operation("run_tds", _home_tds_arguments),
    ("sienna", "tds"): _Operation("run_tds", _home_tds_arguments),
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
        return "run_routine", {"routine": routine, "options": {**options, **engine_options}}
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


def _unit_member_entry(
    keys: list[dict[str, Any]], unit_key: str, role: str
) -> dict[str, Any] | None:
    """Find a unit member, including the suffixed form used for shared roles."""
    wanted = f"{unit_key}/{role}"
    for entry in keys:
        key = entry.get("key")
        if key == wanted or (isinstance(key, str) and key.startswith(f"{wanted}:")):
            return entry
    return None


def _andes_load_step(
    disturbance: Disturbance,
    model: str,
    idx: Any,
    load_model: str,
    voltages: Mapping[str, tuple[float, float]] | None,
) -> list[dict[str, Any]]:
    """The changes of a load's own constants that make it draw the powers asked for.

    ANDES works a run's loads out from the solved power flow and reads ``p0`` and
    ``q0`` no more, so the step goes to what its equations read: the powers
    themselves, or the conductance and susceptance that draw them at the voltage
    the load started from, as a constant-impedance load is.
    """
    known = (voltages or {}).get(str(disturbance.target))
    if known is None:
        raise StudyDocError(
            f"the voltage {disturbance.target!r} starts from is not known, so its step cannot be set"
        )
    voltage, base = known
    assert disturbance.p_mw is not None and disturbance.q_mvar is not None
    scale = base if load_model == "power" else base * voltage**2
    names = ("Ppf", "Qpf") if load_model == "power" else ("Req", "Xeq")
    return [
        {
            "kind": "alter",
            "model": model,
            "dev_idx": idx,
            "src": name,
            "t": disturbance.t,
            "method": "=",
            "amount": power / scale,
        }
        for name, power in zip(names, (disturbance.p_mw, disturbance.q_mvar), strict=True)
    ]


def _andes_spec(
    disturbance: Disturbance,
    keys: list[dict[str, Any]],
    load_model: str = "impedance",
    voltages: Mapping[str, tuple[float, float]] | None = None,
) -> list[dict[str, Any]]:
    """One neutral disturbance as the specs ANDES takes.

    ``voltages`` holds, by load, the voltage of its bus before the run and the
    system base, which a load step is worked out from.
    """
    if disturbance.kind == "bus_fault":
        assert disturbance.bus is not None
        bus_entry = next((entry for entry in keys if entry.get("key") == disturbance.bus), None)
        if bus_entry is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"disturbance bus {disturbance.bus!r} is not a bus of the case",
            )
        return [
            {
                "kind": "fault",
                "bus_idx": bus_entry["idx"],
                "tf": disturbance.t_on,
                "tc": disturbance.t_clear,
                "xf": disturbance.x_pu,
                "rf": disturbance.r_pu,
            }
        ]
    assert disturbance.target is not None
    entry = next((item for item in keys if item.get("key") == disturbance.target), None)
    if entry is None:
        raise StudyDocError(
            f"disturbance target {disturbance.target!r} is not an element of "
            "the case as ANDES holds it"
        )
    model = str(entry["model"])
    idx = entry["idx"]
    if disturbance.kind in ("branch_trip", "branch_close"):
        return [{"kind": "toggle", "model": model, "dev_idx": idx, "t": disturbance.t}]
    if disturbance.kind == "gen_trip":
        # The unit's machine goes, or the converter of a unit that has none: with a
        # static generator that a dynamic model replaced, nothing would happen.
        machine = _unit_member_entry(keys, disturbance.target, "machine") or next(
            (
                item
                for item in keys
                if item.get("model") in CONVERTER_MODELS
                and str(item.get("key", "")).startswith(f"{disturbance.target}/")
            ),
            None,
        )
        if machine is not None:
            return [
                {
                    "kind": "toggle",
                    "model": str(machine["model"]),
                    "dev_idx": machine["idx"],
                    "t": disturbance.t,
                }
            ]
        return [{"kind": "toggle", "model": model, "dev_idx": idx, "t": disturbance.t}]
    if disturbance.kind == "load_step":
        return _andes_load_step(disturbance, model, idx, load_model, voltages)
    if disturbance.kind == "set" and disturbance.param in ("u", "in_service"):
        # A status changes by the engine's own switch, which brings what hangs on it along.
        return [{"kind": "toggle", "model": model, "dev_idx": idx, "t": disturbance.t}]
    return [
        {
            "kind": "alter",
            "model": model,
            "dev_idx": idx,
            "src": str(disturbance.param),
            "t": disturbance.t,
            "method": disturbance.method or "=",
            "amount": disturbance.value,
        }
    ]


def _tds_args(study: StudyDocument, engine: str) -> dict[str, Any]:
    """The run_tds args of a tds study's options, shared with ``POST /studies``."""
    options = study.options
    if "t_end" not in options:
        raise StudyDocError("a tds study needs options.t_end")
    args: dict[str, Any] = {"tf": options["t_end"]}
    if "step" in options:
        args["h"] = options["step"]
    args["load_model"] = study.load_model or "impedance"
    method = options.get("method")
    if method is not None and engine == "andes":
        if method == "adaptive":
            raise StudyDocError("an andes tds study takes no adaptive method")
    elif method is not None:
        args["solver"] = method
    return args


async def _streamed_tds(
    mgr: SessionManager, sid: str, args: dict[str, Any]
) -> tuple[Any, TdsTraces]:
    """Collect an ANDES stream into traces, as the studies route has always done."""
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
        payload = await mgr.invoke_streaming(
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


def _pflow_wire(payload: Any) -> dict[str, Any]:
    """Put a worker power-flow answer in the shape its result reader takes."""
    return _result_from_payload(dict(payload), run_id="analysis").model_dump(mode="json")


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


def _sienna_opf_wire(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Read the dispatch answer as the common OPF answer, without inventing values.

    The objective is the whole cost of the dispatch, the constant terms of the cost
    curves included, as every engine's is; PowerSimulations' own leaves them out. An
    AC answer has its buses and branches as rows; the linear ones have the prices and
    the flows alone, by key, and a bus or a branch gets what there is of it.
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
            "loading_pct": row.get("loading_pct"),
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
            {"key": key, "p_from_mw": flow, "loading_pct": None}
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


@dataclass(frozen=True)
class _CaseFiles:
    """What a side session loads for one analysis, and the mark it is known by."""

    op: str
    arguments: dict[str, Any]
    mark: str
    exchanged: bool


def case_files(
    engine: str,
    home_engine: str,
    routine: str,
    engine_options: Mapping[str, Any],
    exchange: Mapping[str, Any],
) -> _CaseFiles:
    """The files ``engine`` reads the open case from for ``routine``.

    The engine of the open session reads the case's own files, so nothing is lost
    on the way; the others read the exchange. Sienna gets the dynamic file only for
    an analysis that needs it, since it refuses a case with a model it does not
    have, and the MATPOWER file where the costs count, which PSS/E has no place for.
    """
    fingerprint = str(exchange["fingerprint"])
    if engine not in HOME_ENGINES:
        document = {name: value for name, value in exchange.items() if not name.startswith("acting")}
        return _CaseFiles("load_exchange", document, fingerprint, True)
    needs = analysis(routine).needs
    native = exchange.get("native") if engine == home_engine else None
    source = native or {
        "path": exchange["raw"],
        "addfiles": [exchange["dyr"]] if exchange.get("dyr") else [],
    }
    path = str(source["path"])
    addfiles = [str(item) for item in source.get("addfiles") or []]
    arguments: dict[str, Any] = {}
    if engine == "sienna":
        if "costs" in needs and not path.lower().endswith(".m"):
            if exchange.get("matpower") is None:
                raise ElementValidationError(
                    "the case has costs that could not be written as a MATPOWER file, "
                    "which is how Sienna is given them"
                )
            native, path, addfiles = None, str(exchange["matpower"]), []
        if "dynamics" not in needs:
            addfiles = [item for item in addfiles if not item.lower().endswith(".dyr")]
        arguments["on_unsupported"] = (
            "drop"
            if engine_options.get("leave_out_unsupported")
            else source.get("on_unsupported") or "refuse"
        )
    arguments.update(path=path, addfiles=addfiles or None)
    # Every exchange has a folder of its own, so its files are known by their names: what
    # they hold is what the fingerprint is of.
    written = Path(exchange["raw"]).parent
    known = [Path(item).name if Path(item).parent == written else item for item in (path, *addfiles)]
    mark = "|".join([fingerprint, *known, str(arguments.get("on_unsupported", ""))])
    return _CaseFiles("load_case", arguments, mark, native is None)


def refuse_lacking_models(
    engine: str, home_engine: str, request: AnalysisRequestLike, exchange: Mapping[str, Any]
) -> None:
    """Refuse a case with dynamic models Sienna does not have before Julia is started for it.

    Its own refusal is the same one, a minute or more later. The files are read as the load
    reads them, so this never refuses what the load would take.
    """
    if engine != "sienna":
        return
    options = request.engine_options.get(engine, {})
    arguments = case_files(engine, home_engine, request.routine, options, exchange).arguments
    if arguments["on_unsupported"] != "refuse":
        return
    for item in arguments["addfiles"] or []:
        lacking = lacking_records(Path(item))
        if lacking:
            raise WorkerError(
                "UnsupportedModelsError", refusal(lacking), extra={"unsupported": lacking}
            )


async def load_side_case(
    manager: SessionManager,
    home_id: str,
    engine: str,
    request: AnalysisRequestLike,
    exchange: dict[str, Any],
    side: Any,
) -> list[str]:
    """Load the case where it is not the one held, and answer what was said of it."""
    files = case_files(
        engine,
        manager.engine_of(home_id),
        request.routine,
        request.engine_options.get(engine, {}),
        exchange,
    )
    if side.loaded != files.mark:
        # Whatever happens to the load, the case held so far is gone.
        side.loaded = None
        answer = await manager.invoke(
            side.session_id, files.op, files.arguments, timeout=ANALYSIS_TIMEOUT
        )
        said = answer.get("notes") if isinstance(answer, dict) else None
        side.notes = [str(note) for note in said] if isinstance(said, list) else []
        # An engine that is given the whole exchange says itself what it could not take of
        # it: it may never read the file these notes are about.
        if files.exchanged and files.op == "load_case":
            wrote = "matpower_notes" if str(files.arguments.get("path", "")).endswith(".m") else "notes"
            side.notes = [*(str(note) for note in exchange.get(wrote, [])), *side.notes]
        side.names = await _names_of_side(manager, home_id, engine, files, exchange, side)
        side.loaded = files.mark
        side.folder = str(Path(exchange["raw"]).parent)
    return list(side.notes)


async def _names_of_side(
    manager: SessionManager,
    home_id: str,
    engine: str,
    files: _CaseFiles,
    exchange: Mapping[str, Any],
    side: Any,
) -> dict[str, str]:
    """What the side session calls the elements that have another key in the open case.

    An engine that is given the case document keeps its keys, and so does the one that
    reads the open case's own files.
    """
    path = files.arguments.get("path")
    if files.op != "load_case" or path == exchange.get("case_path"):
        return {}
    if path in (exchange["raw"], exchange.get("matpower")):
        document = CaseDocument.model_validate(exchange["document"])
        return await asyncio.to_thread(names_in_file, document, str(path))
    return names_by_handle(
        await _home_keys(manager, home_id), await _home_keys(manager, side.session_id)
    )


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


async def load_voltages(
    manager: SessionManager, session_id: str, keys: list[dict[str, Any]]
) -> dict[str, tuple[float, float]]:
    """By load key, the voltage its bus settles at and the system base."""
    wire = _pflow_result(_pflow_wire(await _solve_first(manager, session_id)))
    table = pflow_document(wire, engine=EngineBlock(name="andes", versions={}), study=None).tables.pflow
    assert table is not None
    base_mva = float((await _invoke(manager, session_id, "topology", {}))["base_mva"])
    by_bus = {row.key.removeprefix("bus:"): row.v_pu for row in table.buses}
    found: dict[str, tuple[float, float]] = {}
    for entry in keys:
        key = str(entry.get("key"))
        voltage = by_bus.get(key.removeprefix("load:").split("-", 1)[0])
        if key.startswith("load:") and voltage is not None:
            found[key] = (voltage, base_mva)
    return found


async def _home_keys(manager: SessionManager, session_id: str) -> list[dict[str, Any]]:
    answer = await _invoke(manager, session_id, "list_keys", {})
    entries = answer.get("keys", answer) if isinstance(answer, dict) else answer
    if not isinstance(entries, list):
        raise ResultsDocError("the engine did not answer with its list of keys")
    return cast(list[dict[str, Any]], entries)


async def add_disturbances(
    manager: SessionManager,
    engine: str,
    session_id: str,
    acting: list[Disturbance],
    load_model: str,
    *,
    alone: bool,
) -> list[dict[str, Any]]:
    """Give a home engine's session ``acting`` for its next run, and answer its keys.

    With ``alone`` nothing else acts in the run; otherwise what the case's own files
    schedule does too.
    """
    keys = await _home_keys(manager, session_id)
    if engine != "andes":
        if alone:
            await _invoke(manager, session_id, "clear_disturbances", {})
        for item in acting:
            neutral = item.model_dump(mode="json", exclude_none=True)
            await _invoke(manager, session_id, "add_disturbance", {"neutral": neutral})
        return keys
    voltages: dict[str, tuple[float, float]] = {}
    if any(item.kind == "load_step" for item in acting):
        voltages = await load_voltages(manager, session_id, keys)
        # The power flow closed the System to disturbances.
        await _invoke(manager, session_id, "reload_case", {})
    if alone:
        await _invoke(manager, session_id, "silence_events", {})
    specs: list[dict[str, Any]]
    # In the order they happen: what a switch does depends on those before it.
    for item in sorted(acting, key=lambda item: item.t if item.t is not None else item.t_on or 0.0):
        if item.kind == "setpoint":
            found = await _invoke(
                manager,
                session_id,
                "setpoint_target",
                {"key": item.target, "signal": item.signal},
            )
            per_unit = found.pop("per_unit")
            method, amount = item.method or "=", item.value
            if per_unit is not None:
                if method not in ("+", "-"):
                    raise StudyDocError(
                        f"the {item.signal} of {item.target} is a flow in {found['model']}, so only "
                        "a step of it can be told (method + or -)"
                    )
                assert amount is not None
                amount *= per_unit
            change = {"t": item.t, "method": method, "amount": amount}
            specs = [{"kind": "alter", **found, **change}]
        else:
            specs = _andes_spec(item, keys, load_model, voltages)
        for one in specs:
            if one["kind"] == "toggle":
                where = {name: one[name] for name in ("model", "dev_idx", "t")}
                wanted = item.kind == "branch_close" or (item.kind == "set" and bool(item.value))
                if await _invoke(manager, session_id, "in_service_at", where) == wanted:
                    continue
            await _invoke(manager, session_id, "add_disturbance", {"spec": one})
    return keys


async def _invoke(
    manager: SessionManager, session_id: str, op: str, args: dict[str, Any], timeout: float = ANALYSIS_TIMEOUT
) -> Any:
    return finite_json(await manager.invoke(session_id, op, args, timeout=timeout))


def _as_the_case_names_it(
    document: ResultsDocument, notes: list[str], names: Mapping[str, str]
) -> tuple[ResultsDocument, list[str]]:
    """The answer with the open case's keys in place of the engine's own."""
    if not names:
        return document, notes
    back = reversed_names(names)
    whole = document.model_dump(mode="python", by_alias=True)
    # The study is as it was asked, in the open case's keys already.
    told = {name: value if name == "study" else renamed(value, back) for name, value in whole.items()}
    return ResultsDocument.model_validate(told), [renamed(note, back) for note in notes]


async def _document_for_run(
    manager: SessionManager,
    engine: str,
    request: AnalysisRequestLike,
    exchange: dict[str, Any],
    side: Any,
) -> tuple[ResultsDocument, list[str]]:
    """Run the mapped op and turn its answer into the neutral document."""
    op, args = operation_args(
        engine,
        request.routine,
        request.options,
        request.engine_options.get(engine, {}),
        request.load_model,
    )
    args = renamed(args, side.names)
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
        in_engine = [
            Disturbance.model_validate(renamed(item.model_dump(mode="json"), side.names))
            for item in acting
        ]
        told = [item.model_dump(mode="json", exclude_none=True) for item in acting]
        study["disturbances"] = told
        if engine in HOME_ENGINES:
            keys = await add_disturbances(
                manager,
                engine,
                side.session_id,
                in_engine,
                request.load_model or "impedance",
                alone=True,
            )
        else:
            args["disturbances"] = told
    if request.routine in ("eig", "tds"):
        await _solve_first(manager, side.session_id)
    if op == "run_tds" and engine == "andes":
        payload, traces = await _streamed_tds(manager, side.session_id, args)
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
        wire = _pflow_wire(payload)
        if not wire["converged"]:
            raise ResultsDocError(_why_no_power_flow(payload, wire))
        return pflow_document(_pflow_result(wire), engine=block, study=study), notes
    if request.routine == "eig":
        return eig_document(_eig_result(dict(payload)), engine=block, study=study), notes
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
        return document, notes
    if request.routine == "opf":
        dispatch = _sienna_opf_wire(payload) if engine == "sienna" else payload
        return opf_document(dispatch, engine=block, study=study), notes
    if request.routine == "short_circuit":
        return short_circuit_document(payload, engine=block, study=study), notes
    if request.routine == "matrices":
        document = matrix_document(payload, engine=block, study=study)
        return document, [*notes, *_without_factors(document)]
    # A study keeps its notes in its table too.
    unused = _notes_not_its_own(request.routine, exchange)
    payload = {**payload, "notes": notes_of_a_run(payload.get("notes") or [], unused)}
    return study_document(payload, engine=block, study=study), notes


def _limits_not_held(
    engine: str, request: AnalysisRequestLike, exchange: Mapping[str, Any]
) -> list[str]:
    """The angle limits of the case this run leaves out, by the names the case has."""
    document = CaseDocument.model_validate(exchange["document"])
    asked = {**request.options, **request.engine_options.get(engine, {})}
    return angle_limit_notes(engine, request.routine, asked, document)


async def _model_notes(
    manager: SessionManager, engine: str, request: AnalysisRequestLike, side: Any
) -> list[str]:
    """What the engine models otherwise than the case has it, or not at all."""
    if request.routine not in ("eig", "tds") or engine not in engines_with_op("fidelity"):
        return []
    entries = await _invoke(manager, side.session_id, "fidelity", {})
    said = model_notes(ENGINE_LABELS[engine], entries, linear=request.routine == "eig")
    back = reversed_names(side.names)
    return [renamed(note, back) for note in said] if back else said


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


def _notes_not_its_own(routine: str, exchange: Mapping[str, Any]) -> list[str]:
    """The notes on how the dynamic models were written, for an analysis that uses none."""
    if "dynamics" in analysis(routine).needs:
        return []
    return [str(note) for note in exchange.get("dynamics_notes", [])]


def notes_of_a_run(notes: Iterable[str], unused: Iterable[str] = ()) -> list[str]:
    """``notes``, each once, without what a file of the exchange has no place for.

    An engine is given the rest beside that file: the dynamics in the ``.dyr``, the costs in
    the ``.m``, the ids in the document, the events and the series in the request. Its result
    has lost none of it. ``unused`` are the notes on what this analysis does not read.
    """
    beside = {*RAW_HOLDS_NO.values(), *MATPOWER_HOLDS_NO.values(), *unused}
    return [note for note in dict.fromkeys(notes) if note not in beside]


async def run_on_engine(
    manager: SessionManager,
    home_id: str,
    engine: str,
    request: AnalysisRequestLike,
    exchange: dict[str, Any],
) -> EngineAnalysisOutcome:
    """Run one engine under its side session's lock and answer its outcome.

    A dynamic analysis sets an ANDES System up for good and leaves it where the
    run ended, so one starts from a System read afresh and leaves none behind. An
    unchanged case is loaded once for everything else.
    """
    started = time.monotonic()
    notes: list[str] = []
    models: list[str] = []
    side: Any = None
    spends_system = engine == "andes" and request.routine in ("eig", "tds")
    document: ResultsDocument | None = None
    problem: dict[str, Any] | None = None
    try:
        unavailable = routine_unavailable(engine, request.routine)
        if unavailable is not None:
            raise unavailable
        await asyncio.to_thread(
            refuse_lacking_models, engine, manager.engine_of(home_id), request, exchange
        )
        side = await manager.side_session(home_id, engine)
        async with side.lock:
            await manager.forget_stop(side.session_id)
            if spends_system:
                side.loaded = None
            try:
                notes.extend(await load_side_case(manager, home_id, engine, request, exchange, side))
                document, said = await _document_for_run(manager, engine, request, exchange, side)
                document, said = _as_the_case_names_it(document, said, side.names)
                said.extend(_limits_not_held(engine, request, exchange))
                models = await _model_notes(manager, engine, request, side)
                ended_early = document.status != "completed"
                notes = [*said, *notes, *models] if ended_early else [*notes, *said, *models]
            finally:
                if spends_system:
                    side.loaded = None
    except TimeoutError:
        # The worker is still at it and would keep the next analysis waiting.
        await manager.drop_side_session(home_id, engine)
        problem = {
            "status": 504,
            "category": "Timeout",
            "detail": f"{engine} did not answer within {ANALYSIS_TIMEOUT / 3600:g} hours and was stopped",
            "recovery": None,
        }
    except Exception as exc:  # noqa: BLE001 - one engine's failure is an outcome beside the others
        problem = _problem(exc)
        if side is not None:
            problem = renamed(problem, reversed_names(side.names))
    return EngineAnalysisOutcome(
        engine=engine,
        ran=document is not None,
        seconds=time.monotonic() - started,
        document=document,
        problem=problem,
        notes=notes_of_a_run(notes, _notes_not_its_own(request.routine, exchange)),
        model_notes=models,
    )


__all__ = [
    "ANALYSIS_TIMEOUT",
    "EngineAnalysisOutcome",
    "add_disturbances",
    "case_files",
    "finite_json",
    "load_side_case",
    "operation_args",
    "operation_for",
    "run_on_engine",
]
