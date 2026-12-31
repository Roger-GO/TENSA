"""The Sienna engine's runtime: a handler table over ``SiennaState``.

Shaped like the worker's own table (``tensa.core.worker.HANDLERS``): each
handler takes the state and the op's args and answers the payload the worker
sends back, serialised with the worker's ``_serialize_dataclass``. The case comes with
``load_document`` and what its next run goes through with ``go_through``. An op outside
the table is refused by the worker before dispatch. ``run_tds`` is dispatched directly, as the
ANDES table special-cases it: it needs the abort event.
"""

from __future__ import annotations

import logging
import math
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from tensa.core import worker
from tensa.core.errors import AndesAppError, SetupFailedError, short_repr
from tensa.core.messages import NOTICE_LOGGER
from tensa.core.stream import run_tds_stream
from tensa.core.worker import _serialize_dataclass
from tensa.engines.base import EngineRuntime, TdsStreamPlan
from tensa.engines.routines import run_routine
from tensa.engines.sienna.bridge import JuliaBridge
from tensa.engines.sienna.ext import SiennaExtSpec
from tensa.engines.sienna.state import SiennaState

if TYPE_CHECKING:
    from tensa.engines.case_doc import CaseDocument

log = logging.getLogger("tensa.sienna")

# The load models a dynamic run takes (spec section 6.3).
_LOAD_MODELS = ("impedance", "power", "as-case")

# The default ``vars`` the WebSocket route sends when the client named none;
# here it means "not given" and is accepted and ignored.
_WS_DEFAULT_VARS = ["bus_v", "gen_state"]


def _handle_load_document(state: SiennaState, args: dict[str, Any]) -> Any:
    """Take a case to run: ``document`` as JSON data, and the ids its elements go by as
    ``handles``.

    The answer has ``notes`` and ``dynamics_notes``, which are what a user should know of the
    System's network and of its dynamic models, and ``left_out``, the models it lacks.
    """
    from tensa.engines.case_doc import validate_case_document

    handles = {key: (kind, idx) for key, (kind, idx) in (args.get("handles") or {}).items()}
    state.load_document(validate_case_document(args["document"]), handles)
    return {
        "notes": state.notes,
        "dynamics_notes": state.dynamics_notes,
        "left_out": state.left_out,
    }


def _handle_run_pflow(state: SiennaState, args: dict[str, Any]) -> Any:
    options = {
        key: args[key]
        for key in (
            "tolerance",
            "max_iterations",
            "flat_start",
            "enforce_q_limits",
            "method",
            "n_factorize",
            "linesearch",
        )
        if args.get(key) is not None
    }
    return _serialize_dataclass(state.run_pflow(**options))


def _handle_run_eig(state: SiennaState, args: dict[str, Any]) -> Any:
    load_model = args.get("load_model")
    result = state.run_eig(load_model=load_model if load_model is not None else "impedance")
    payload = _serialize_dataclass(result)
    payload["load_model"] = load_model if load_model is not None else "impedance"
    payload["notes"] = list(state.eig_notes)
    return payload


def _handle_eig_participation(state: SiennaState, args: dict[str, Any]) -> Any:
    return state.eig_participation(int(args["mode_idx"]))


def _handle_go_through(state: SiennaState, args: dict[str, Any]) -> Any:
    """Have the next run go through the ``disturbances`` of a study document and nothing else."""
    state.go_through(args["disturbances"])
    return None


def _sienna_tds_stream_plan(state: SiennaState, args: dict[str, Any]) -> TdsStreamPlan:
    """The Sienna engine's column plan for one streaming run: neutral names
    (``<quantity>|<key>``), fixed when the run starts, from the bridge's
    ``dyn_plan``; ``collect`` copies the row the Julia callback delivers.
    """
    load_model = args.get("load_model") or "impedance"
    system = state._system()  # noqa: SLF001 - the runtime is the state's own layer
    plan_answer = state._require_bridge().dyn_plan(system, load_model=load_model)  # noqa: SLF001
    if not plan_answer.get("ready", False):
        raise SetupFailedError(str(plan_answer.get("reason", "the run cannot be built")))
    # A name with no key says so in the notes of the run.
    var_columns = [
        state._column_key(entry, [])  # noqa: SLF001
        for entry in plan_answer.get("columns", [])
    ]

    def collect(t: float, values: Any) -> Any:
        n = len(values)
        if n != len(var_columns):
            raise AndesAppError(
                f"sienna on_step row has {n} values; the column plan has {len(var_columns)}"
            )
        # The Julia hook is called after the step it reports, at its time.
        return t, np.asarray(values, dtype=np.float64)

    return TdsStreamPlan(
        var_columns=var_columns,
        metadata_extra={"load_model": load_model, "vars": [], "dae_vars": []},
        collect=collect,
    )


def _handle_run_tds(
    state: SiennaState,
    args: dict[str, Any],
    abort_event: Any,
    data: Any = None,
    seq: Any = None,
) -> Any:
    """The Sienna ``run_tds``, batch or streamed.

    A batch request is the state's own run (``SiennaState.run_tds``), which
    refuses the options the engine does not have by name. A ``start_tds``
    frame that names Sienna takes ``tf``, ``step`` (or
    ``h``, the wire's step field, mapped to the Julia ``dtmax``),
    ``load_model``, ``decimation`` and ``max_rate_hz``. Every other field the
    frame can carry (a non-default ``integrator`` or ``vars``,
    ``tds_config_overrides``, ``dae_vars``, ``controllers``) is refused by
    name before the run starts, so a refused run never opens a stream. The
    route always sends ``integrator`` and ``vars``; their schema defaults
    (``"trapezoidal"``, ``["bus_v", "gen_state"]``) mean "the client named
    nothing" and are accepted and ignored.
    """
    if not args.get("stream"):
        # The batch run is the state's own (P5-A): the dispatch passes the
        # abort event through, as the ANDES table's special case does.
        ext_raw = args.get("ext_sienna")
        ext = SiennaExtSpec.model_validate(ext_raw) if ext_raw is not None else None
        return _serialize_dataclass(
            state.run_tds(
                tf=args["tf"],
                h=args.get("h") if args.get("h") is not None else args.get("step"),
                load_model=args.get("load_model") or "impedance",
                ext_sienna=ext,
                abort_event=abort_event,
                integrator=args.get("integrator"),
                tds_config_overrides=args.get("tds_config_overrides"),
                dae_vars=args.get("dae_vars"),
                controllers=args.get("controllers"),
            )
        )
    if data is None or seq is None:
        raise AndesAppError(
            "streaming mode requires data_pipe + seq context (worker bug)"
        )

    integrator = args.get("integrator")
    if integrator is not None and integrator != "trapezoidal":
        raise AndesAppError(
            "sienna tds has no integrator selection; the solver is IDA on the "
            "ResidualModel (ext.sienna.solver in a study)"
        )
    if args.get("tds_config_overrides") is not None:
        raise AndesAppError(
            "tds_config_overrides is an ANDES feature; sienna takes ext.sienna "
            "options in a study"
        )
    vars_raw = args.get("vars")
    if vars_raw is not None and vars_raw != [] and vars_raw != _WS_DEFAULT_VARS:
        raise AndesAppError(
            "var groups are ANDES columns; a sienna stream always carries its "
            "neutral column plan"
        )
    if args.get("dae_vars"):
        raise AndesAppError("dae_vars are ANDES variable names; a sienna stream has none")
    if args.get("controllers"):
        raise AndesAppError("droop and ffr controllers are ANDES-only")
    if args.get("ext_sienna") is not None:
        raise AndesAppError("ext.sienna is not taken on a streamed run yet; run it batch")
    h = args.get("h")
    step = args.get("step")
    if h is not None and step is not None:
        raise AndesAppError("name only one of 'h' and 'step'")
    if step is None:
        step = h
    if step is not None:
        if (
            isinstance(step, bool)
            or not isinstance(step, int | float)
            or not math.isfinite(float(step))
            or float(step) <= 0
        ):
            raise AndesAppError(
                f"step must be a finite number of seconds above 0, got {short_repr(step)}"
            )
        step = float(step)
    tf_raw = args.get("tf")
    if (
        isinstance(tf_raw, bool)
        or not isinstance(tf_raw, int | float)
        or not math.isfinite(float(tf_raw))
        or float(tf_raw) <= 0
    ):
        raise AndesAppError(
            f"tf must be a finite number of seconds above 0, got {short_repr(tf_raw)}"
        )
    tf = float(tf_raw)
    load_model = args.get("load_model") or "impedance"
    if load_model not in _LOAD_MODELS:
        raise AndesAppError(
            f"unknown load_model {short_repr(load_model)}; expected 'impedance', "
            "'power' or 'as-case'"
        )
    decimation_raw = args.get("decimation") or "none"
    if decimation_raw not in ("none", "mean"):
        raise AndesAppError(
            f"unknown decimation mode: {decimation_raw!r}; expected 'none' or 'mean'"
        )
    max_rate_hz_raw = args.get("max_rate_hz")
    max_rate_hz = float(max_rate_hz_raw) if max_rate_hz_raw is not None else None

    plan = _sienna_tds_stream_plan(state, args)

    def _run(on_step: Any) -> Any:
        # Polarity: the driver's callback returns True to stop; the bridge's
        # callable must return False to Julia to stop (P5-A's contract), so the
        # adapter negates it.
        return state.run_tds(
            tf=tf,
            h=step,
            load_model=load_model,
            abort_event=None,
            on_step=lambda t, values: not on_step(t, values),
        )

    try:
        result = run_tds_stream(
            plan=plan,
            run=_run,
            abort_event=abort_event,
            data_pipe=data,
            seq=seq,
            decimation=decimation_raw,  # type: ignore[arg-type]
            max_rate_hz=max_rate_hz,
            # IDA is variable-step, so a mean decimation is honestly best-effort.
            fixed_step=False,
        )
    except ValueError as exc:
        raise AndesAppError(str(exc)) from exc
    finally:
        # As after a batch run: the abort is spent by the run it stopped,
        # however the run ended.
        abort_event.clear()

    payload = _serialize_dataclass(result)
    # The rows went out frame by frame; the end of a stream carries the summary
    # only, as an ANDES stream's does.
    payload.pop("traces", None)
    payload.pop("post", None)
    return payload


def _handle_init_tds(state: SiennaState, args: dict[str, Any]) -> Any:
    return state.init_tds(test_init=args.get("test_init", True))


def _handle_network_matrix(state: SiennaState, args: dict[str, Any]) -> Any:
    return state.network_matrix(args["kind"])


def _handle_run_dispatch(state: SiennaState, args: dict[str, Any]) -> Any:
    # A missing network_model reaches the state's validation as None, which it
    # refuses by name, as a missing pflow method is handled there.
    return _serialize_dataclass(
        state.run_dispatch(
            network_model=args.get("network_model"),
            duals=bool(args.get("duals", False)),
            v_min_pu=args.get("v_min_pu"),
            v_max_pu=args.get("v_max_pu"),
        )
    )


def _handle_run_uc(state: SiennaState, args: dict[str, Any]) -> Any:
    # Missing fields reach the state's validation as None, which it refuses
    # by name, as a missing network_model is handled there.
    return _serialize_dataclass(
        state.run_uc(
            network_model=args.get("network_model"),
            horizon_h=args.get("horizon_h"),
            resolution_min=args.get("resolution_min"),
            series=args.get("series"),
            overrides=args.get("overrides"),
        )
    )


def _handle_run_sim(state: SiennaState, args: dict[str, Any]) -> Any:
    # A missing load_profile reaches the state's validation as None, which it
    # refuses by name, as a missing network_model is handled there.
    return _serialize_dataclass(
        state.run_sim(
            load_profile=args.get("load_profile"),
            network_model=args.get("network_model", "copper_plate"),
        )
    )


def _handle_fidelity(state: SiennaState, args: dict[str, Any]) -> Any:
    """The fidelity entries of the loaded case. With no case loaded the
    state's :class:`NoCaseLoadedError` propagates, as ``topology``'s does."""
    from tensa.engines.fidelity import fidelity_entries

    return fidelity_entries("sienna", *state.dynamic_records())


def _handle_export_case(state: SiennaState, args: dict[str, Any]) -> Any:
    """Write a case as a system file of PowerSystems: the document given, or the open case."""
    from tensa.engines.case_doc import validate_case_document

    given = args.get("document")
    document = state.case_document() if given is None else validate_case_document(given)
    path = Path(args["path"])
    return {"path": str(path), "notes": state.write_system(document, path)}


_HANDLERS: dict[str, Any] = {
    "load_document": _handle_load_document,
    "list_keys": worker._handle_list_keys,
    "go_through": _handle_go_through,
    "fidelity": _handle_fidelity,
    "run_pflow": _handle_run_pflow,
    "network_matrix": _handle_network_matrix,
    "run_eig": _handle_run_eig,
    "eig_participation": _handle_eig_participation,
    "init_tds": _handle_init_tds,
    "export_case": _handle_export_case,
    "run_dispatch": _handle_run_dispatch,
    "run_uc": _handle_run_uc,
    "run_sim": _handle_run_sim,
    "run_routine": lambda state, args: run_routine("sienna", state, args),
}


def _dispatch(
    state: Any,
    op: str,
    args: dict[str, Any],
    abort_event: Any,
    data: Any,
    seq: Any,
) -> Any:
    """Answer one op on a ``SiennaState``. ``run_tds`` is special-cased, as the
    worker's ANDES dispatch special-cases it: it needs the abort event, the
    data pipe and the seq."""
    if op == "run_tds":
        return _handle_run_tds(state, args, abort_event, data, seq)
    return _HANDLERS[op](state, args)


def _smallest_case() -> CaseDocument:
    """Two buses with a line between them, a unit on the one and a load on the other."""
    from tensa.engines.case_doc import validate_case_document

    return validate_case_document(
        {
            "tensa_case": 1,
            "name": "warm-up",
            "base_mva": 100.0,
            "freq_hz": 60.0,
            "buses": [
                {"key": "bus:1", "number": 1, "type": "ref", "vn_kv": 110.0, "v_pu": 1.0, "angle_deg": 0.0},
                {"key": "bus:2", "number": 2, "type": "pq", "vn_kv": 110.0, "v_pu": 1.0, "angle_deg": 0.0},
            ],
            "lines": [
                {"key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1", "r_pu": 0.01, "x_pu": 0.1, "b_pu": 0.02}
            ],
            "generators": [
                {"key": "gen:1-1", "bus": 1, "id": "1", "p_mw": 50.0, "q_mvar": 0.0, "v_set_pu": 1.0}
            ],
            "loads": [{"key": "load:2-1", "bus": 2, "id": "1", "p_mw": 50.0, "q_mvar": 10.0}],
        }
    )


def _warm_up() -> None:
    """Start the bridge and run a small case through its load and a power flow, so the first op
    pays for neither Julia's start nor the compilation of the code paths it uses.

    The case is a document made here and given to ``load_document``, as every case an engine runs
    is. Best effort: any failure is logged and ends the warm-up; the first op then reports the
    real error itself, as the ANDES warm-up treats one.
    """
    try:
        bridge = JuliaBridge()
        bridge.start()
        # The warm-up case's own notes are about a case the user never opened, and the notice
        # logger is what the worker's capture hands to the first reply; so it is off while the
        # case runs. Julia can still hold a file of the folder open when it is removed,
        # which Windows refuses; that is no reason to call the warm-up failed.
        notices = logging.getLogger(NOTICE_LOGGER)
        was_disabled = notices.disabled
        notices.disabled = True
        try:
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
                state = SiennaState(
                    workspace=tmp, session_id="warmup", owner_pid=None, bridge=bridge
                )
                state.load_document(_smallest_case())
                state.run_pflow()
        finally:
            notices.disabled = was_disabled
    except Exception as exc:  # noqa: BLE001 — warming is an optimisation
        log.warning(
            "could not warm Julia ahead of the first op (%s: %s); "
            "the first op will try again",
            exc.__class__.__name__,
            exc,
        )


def sienna_runtime() -> EngineRuntime:
    """The Sienna engine: a ``SiennaState`` per session, the ops table."""
    return EngineRuntime(
        name="sienna",
        make_state=lambda workspace, session_id, owner_pid: SiennaState(
            workspace=workspace, session_id=session_id, owner_pid=owner_pid
        ),
        dispatch=_dispatch,
        warm_up=_warm_up,
    )
