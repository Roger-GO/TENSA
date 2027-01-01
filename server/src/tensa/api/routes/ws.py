"""WebSocket route for TDS streaming.

Wire protocol (text frames are JSON; binary frames are Arrow IPC stream
chunks, each holding the ``t`` column and one ``v`` list column of the row's
values in ``metadata.var_columns`` order; the column names are sent only in
``stream_start``, see ``tensa.core.stream``):

  server → client (text)  {"type":"ready"}    once the session is validated

  --- new run ---
  client → server (text)  {"type":"start_tds","tf":1.0,"h":0.0083}  start the run
                           (optional "vars": variable groups, "dae_vars": ANDES
                           variable names such as "omega GENROU 1", each one more
                           column named as given, "controllers": droop and fast
                           frequency response loops, "engine": which engine runs
                           and "leave_out_unsupported": without the dynamic models
                           it does not have, "pflow": the settings of the power
                           flow it starts from, as in the REST body)
  server → client (text)  {"type":"stream_start","run_id":"...",    schema preamble,
                            "engine":"...","metadata":{...}}        run identifier, engine
  server → client (binary) <Arrow IPC stream chunk with frame_seq=N>
                                       ...
  server → client (text)  {"type":"done","engine":"...","converged":true,"final_t":1.0,...}
                           (with "controllers", what each controller did, when
                           the run had any)

  --- resume an existing run after WS drop ---
  client → server (text)  {"type":"resume","run_id":"...","last_seq":N}
  server → client (text)  {"type":"stream_start","run_id":"...",    re-emitted so the
                            "metadata":{...}}                       client decoder
                                                                    can rebuild
  server → client (binary) <Arrow IPC stream chunk for seq N+1>
                                       ...                          buffered + live
  server → client (text)  {"type":"done",...}

Frames carry a monotonic ``frame_seq`` (matching the server-side ``seq``)
so the client can resume from the last frame it processed. The server's
ring buffer holds ~30 seconds of frames at the configured output rate;
reconnect attempts past that window receive ``{"type":"resync",...}`` and
must re-fetch via the batch endpoint.

The run does not wait for its clients: a client that reads more slowly than
the run produces frames does not hold the solver back. Once it is 10000 events
behind (``RUN_CONSUMER_QUEUE_SIZE`` in ``tensa.core.session``), it receives the
same ``resync`` (with a ``reason`` saying it fell behind) and the socket
closes, instead of a stream with frames missing.

A ``resync`` says why in ``cause``: ``"buffer_evicted"`` when the frames a
resuming client asked for have left the buffer, ``"client_lagged"`` when the
client fell behind a live run. ``reason`` is the same thing in words for a
person; a client that needs to tell the two apart reads ``cause``.

Unknown session id closes with 4404. Unknown run_id on resume closes with
4404. Worker / wrapper errors close with code 4500 + a JSON
``{"type":"error",...}`` text frame just before close. The frame's ``reason`` is
the whole message; the close frame repeats it cut to 120 bytes, since a close
reason holds at most 123.
"""

from __future__ import annotations

import contextlib
import json
import logging
from typing import Any

from fastapi import APIRouter, Request, WebSocket, status
from pydantic import ValidationError
from starlette.websockets import WebSocketDisconnect, WebSocketState

from tensa.api.schemas.pflow import StartsFromAPowerFlow
from tensa.core.errors import (
    EngineUnavailableError,
    EngineUnsupportedError,
    NotStreamedError,
    TdsRequestError,
    short_repr,
)
from tensa.core.session import (
    SessionExpiredError,
    SessionManager,
)
from tensa.core.stream import DEFAULT_VARS, VAR_GROUPS
from tensa.core.tds_controllers import parse_controllers
from tensa.core.wrapper import validate_step_size
from tensa.core.wrapper.tds import validate_integrator
from tensa.engines.ops import ENGINE_NAMES, is_engine

router = APIRouter()
log = logging.getLogger("tensa.ws")

# WS close codes — RFC 6455 §7.4 reserves 4000-4999 for application use.
WS_CLOSE_SESSION_NOT_FOUND = 4404
WS_CLOSE_WORKER_ERROR = 4500
WS_CLOSE_INTERNAL_ERROR = 4500

# A close frame's reason is at most 123 bytes (RFC 6455 §5.5: 125 for a control
# frame, less the two bytes of the code). The full text goes in the ``error``
# frame that precedes the close.
WS_CLOSE_REASON_MAX_BYTES = 120


def _manager(request: Request | WebSocket) -> SessionManager | None:
    return getattr(request.app.state, "session_manager", None)


# parity-reviewed: 2026-05-30 — gui-location: run-controls. The TDS "Run"
# affordance (web/src/components/tds/RunButton.tsx) opens this WS for live
# streaming plots; it is the GUI's sole TDS path (batch POST /tds is CLI-only).
@router.websocket("/ws/{session_id}")
async def ws_tds_stream(websocket: WebSocket, session_id: str) -> None:
    """WebSocket endpoint for streaming TDS results.

    Flow: the server accepts the connection, validates the session (4404
    close on unknown session), then sends ``{"type":"ready"}`` and waits for
    ``start_tds`` (or ``resume``). While streaming, the worker emits per-step
    Arrow IPC batches that are forwarded as binary frames; the run ends with
    a ``done`` text frame and a clean close.
    """
    await websocket.accept()
    mgr = _manager(websocket)
    if mgr is None:
        await _close_with_error(
            websocket, WS_CLOSE_INTERNAL_ERROR, "server not configured"
        )
        return

    if not mgr.is_alive(session_id):
        await _close_with_error(
            websocket,
            WS_CLOSE_SESSION_NOT_FOUND,
            f"session {session_id!r} is not active",
        )
        return

    await websocket.send_text(json.dumps({"type": "ready"}))

    # ---- START_TDS or RESUME ----
    try:
        cfg_text = await websocket.receive_text()
    except WebSocketDisconnect:
        return
    try:
        cfg = json.loads(cfg_text)
    except json.JSONDecodeError:
        await _close_with_error(websocket, WS_CLOSE_INTERNAL_ERROR, "bad start message")
        return

    cfg_type = cfg.get("type")
    if cfg_type == "resume":
        await _handle_resume(websocket, mgr, session_id, cfg)
        return
    if cfg_type != "start_tds":
        await _close_with_error(
            websocket,
            WS_CLOSE_INTERNAL_ERROR,
            f"expected start_tds or resume, got {short_repr(cfg_type)}",
        )
        return

    # New run path.
    try:
        tf = float(cfg["tf"])
    except (KeyError, TypeError, ValueError):
        await _close_with_error(websocket, WS_CLOSE_INTERNAL_ERROR, "missing or invalid 'tf'")
        return
    try:
        h = validate_step_size(cfg.get("h"))
    except TdsRequestError as exc:
        # Nothing has touched the System, so the reason is the refusal alone,
        # with no reload to offer.
        await _close_with_error(websocket, WS_CLOSE_INTERNAL_ERROR, str(exc))
        return

    # How loads behave in the run (spec section 6.3); the engine refuses what
    # it does not take (ANDES takes only ``impedance``, which is what it does).
    load_model_raw = cfg.get("load_model")
    if load_model_raw is not None and load_model_raw not in ("impedance", "power", "as-case"):
        await _close_with_error(
            websocket,
            WS_CLOSE_INTERNAL_ERROR,
            f"unknown load_model {short_repr(load_model_raw)}; expected 'impedance', "
            "'power' or 'as-case'",
        )
        return

    # Optional decimation controls. Defaults match the v0.1 baseline: every
    # callpert step is one row in its own one-row Arrow batch (algorithm
    # "none"). ``decimation="mean"`` requires ``max_rate_hz``; the worker
    # raises if the combination is invalid and the WS surface translates
    # that to a structured error.
    decimation_raw = cfg.get("decimation", "none")
    if decimation_raw not in ("none", "mean"):
        await _close_with_error(
            websocket,
            WS_CLOSE_INTERNAL_ERROR,
            f"unknown decimation mode {short_repr(decimation_raw)}; expected 'none' or 'mean'",
        )
        return
    max_rate_hz_raw = cfg.get("max_rate_hz")
    max_rate_hz = float(max_rate_hz_raw) if max_rate_hz_raw is not None else None
    if decimation_raw == "mean" and max_rate_hz is None:
        await _close_with_error(
            websocket,
            WS_CLOSE_INTERNAL_ERROR,
            "decimation='mean' requires max_rate_hz to be set",
        )
        return

    # Optional ``dae_vars``: ANDES variables to stream as columns of their own,
    # by the names ``dae.x_name`` / ``dae.y_name`` give them. The shape is checked
    # here; the worker checks the names against the loaded case before the run
    # starts, and a bad one closes the socket with the reason.
    dae_vars_raw = cfg.get("dae_vars", [])
    if not isinstance(dae_vars_raw, list) or not all(isinstance(v, str) for v in dae_vars_raw):
        await _close_with_error(
            websocket,
            WS_CLOSE_INTERNAL_ERROR,
            "'dae_vars' must be a list of ANDES variable names",
        )
        return

    # Optional ``vars`` selector — picks which variable groups (bus_v,
    # gen_state, gen_power, line_flow, load_pq) appear as columns in each Arrow
    # record batch.
    # Validation lives here (not just in the schemas/Pydantic layer) because
    # the WS path doesn't go through FastAPI request-body machinery.
    vars_raw = cfg.get("vars", list(DEFAULT_VARS))
    if not isinstance(vars_raw, list) or not all(
        isinstance(v, str) for v in vars_raw
    ):
        await _close_with_error(
            websocket,
            WS_CLOSE_INTERNAL_ERROR,
            "'vars' must be a list of variable-group strings",
        )
        return
    if not vars_raw and not dae_vars_raw:
        await _close_with_error(
            websocket,
            WS_CLOSE_INTERNAL_ERROR,
            "'vars' must be a non-empty list when provided",
        )
        return
    unknown = [v for v in vars_raw if v not in VAR_GROUPS]
    if unknown:
        await _close_with_error(
            websocket,
            WS_CLOSE_INTERNAL_ERROR,
            f"unknown var group(s) {short_repr(unknown, 80)}; "
            f"expected one of {list(VAR_GROUPS)!r}",
        )
        return

    # Optional Unit 16 fields: integrator + tolerance overrides. These
    # default to the trapezoidal-fixed-step path so existing clients see
    # no change. Validation is light-touch here (literal + dict shape);
    # the wrapper raises ``TdsRequestError`` on unknown override keys
    # which the WS path surfaces as a worker_error close. The integrator is
    # held to the literal the REST body takes (``IntegratorName``).
    try:
        integrator_raw = validate_integrator(cfg.get("integrator", "trapezoidal"))
    except TdsRequestError as exc:
        await _close_with_error(websocket, WS_CLOSE_INTERNAL_ERROR, str(exc))
        return
    overrides_raw = cfg.get("tds_config_overrides")
    if overrides_raw is not None and not isinstance(overrides_raw, dict):
        await _close_with_error(
            websocket,
            WS_CLOSE_INTERNAL_ERROR,
            "'tds_config_overrides' must be an object of {string → number}; "
            "keys are canonical aliases (rtol/atol/max_step/min_step) or real "
            "ss.TDS.config field names, validated by the substrate",
        )
        return

    # Optional ``controllers``: the droop and fast-frequency-response loops the
    # run closes (``tensa.core.tds_controllers``). Their shape and ranges are
    # checked here, by the rule the REST body carries; the worker checks each
    # against the loaded case before the run starts.
    try:
        controllers = parse_controllers(cfg.get("controllers"))
    except TdsRequestError as exc:
        await _close_with_error(websocket, WS_CLOSE_INTERNAL_ERROR, str(exc))
        return

    # Optional ``names``: ``engine`` (the default, the columns as ANDES names
    # them) or ``neutral`` (``<quantity>|<key>``, with the relative quantities;
    # spec section 6.5). The same style of error as the other literals. A frame
    # without the field forwards nothing, so the stream's metadata stays
    # exactly what a request without ``names`` always got (no ``names`` key).
    names_raw = cfg.get("names")
    if names_raw is not None and names_raw not in ("engine", "neutral"):
        await _close_with_error(
            websocket,
            WS_CLOSE_INTERNAL_ERROR,
            f"unknown names mode {short_repr(names_raw)}; expected 'engine' or 'neutral'",
        )
        return

    # Optional ``engine`` and ``leave_out_unsupported``, as in the REST body.
    engine_raw = cfg.get("engine")
    if engine_raw is not None and not (isinstance(engine_raw, str) and is_engine(engine_raw)):
        await _close_with_error(
            websocket,
            WS_CLOSE_INTERNAL_ERROR,
            f"unknown engine {short_repr(engine_raw)}; expected one of {', '.join(ENGINE_NAMES)}",
        )
        return
    leave_out_raw = cfg.get("leave_out_unsupported", False)
    if not isinstance(leave_out_raw, bool):
        await _close_with_error(
            websocket, WS_CLOSE_INTERNAL_ERROR, "'leave_out_unsupported' must be true or false"
        )
        return

    # Optional ``pflow``: the settings of the power flow the run starts from.
    try:
        start = StartsFromAPowerFlow.model_validate({"pflow": cfg.get("pflow")}).start()
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(part) for part in first["loc"])
        await _close_with_error(websocket, WS_CLOSE_INTERNAL_ERROR, f"'{where}': {first['msg']}")
        return

    # Start the streaming run as a background task; the run survives WS
    # disconnect and can be resumed via {"type":"resume",...}.
    run_args: dict[str, Any] = {
        "tf": tf,
        "h": h,
        "stream": True,
        "decimation": decimation_raw,
        "max_rate_hz": max_rate_hz,
        "vars": vars_raw,
        "integrator": integrator_raw,
        **start,
    }
    if names_raw is not None:
        run_args["names"] = names_raw
    if load_model_raw is not None:
        run_args["load_model"] = load_model_raw
    if dae_vars_raw:
        run_args["dae_vars"] = dae_vars_raw
    if overrides_raw is not None:
        run_args["tds_config_overrides"] = overrides_raw
    if controllers:
        run_args["controllers"] = [controller.model_dump() for controller in controllers]
    try:
        run_id = await mgr.start_streaming_run(
            session_id,
            "run_tds",
            run_args,
            engine=engine_raw,
            leave_out_unsupported=leave_out_raw,
        )
    except SessionExpiredError as exc:
        await _close_with_error(websocket, WS_CLOSE_SESSION_NOT_FOUND, str(exc))
        return
    except (EngineUnsupportedError, EngineUnavailableError, NotStreamedError) as exc:
        await _close_with_error(websocket, WS_CLOSE_INTERNAL_ERROR, str(exc))
        return

    await _stream_run_to_websocket(
        websocket, mgr, session_id, run_id, last_seq=0, include_run_id_in_metadata=True
    )


async def _handle_resume(
    websocket: WebSocket,
    mgr: SessionManager,
    session_id: str,
    cfg: dict[str, Any],
) -> None:
    """Validate a resume request and stream the rest of the run to the WS."""
    run_id_raw = cfg.get("run_id")
    last_seq_raw = cfg.get("last_seq", 0)
    if not isinstance(run_id_raw, str) or not run_id_raw:
        await _close_with_error(
            websocket, WS_CLOSE_INTERNAL_ERROR, "resume requires a 'run_id'"
        )
        return
    try:
        last_seq = int(last_seq_raw)
    except (TypeError, ValueError):
        await _close_with_error(
            websocket, WS_CLOSE_INTERNAL_ERROR, "resume 'last_seq' must be an integer"
        )
        return
    if last_seq < 0:
        await _close_with_error(
            websocket, WS_CLOSE_INTERNAL_ERROR, "resume 'last_seq' must be >= 0"
        )
        return

    await _stream_run_to_websocket(
        websocket,
        mgr,
        session_id,
        run_id_raw,
        last_seq=last_seq,
        include_run_id_in_metadata=True,
    )


async def _stream_run_to_websocket(
    websocket: WebSocket,
    mgr: SessionManager,
    session_id: str,
    run_id: str,
    *,
    last_seq: int,
    include_run_id_in_metadata: bool,
) -> None:
    """Pump events from ``mgr.attach_to_run`` to the WebSocket. Translates
    each event to the appropriate JSON text or binary frame, then closes."""
    try:
        async for event in mgr.attach_to_run(session_id, run_id, last_seq):
            event_type = event.get("type")
            if event_type == "not_found":
                await _close_with_error(
                    websocket,
                    WS_CLOSE_SESSION_NOT_FOUND,
                    f"run {short_repr(run_id)} not found for this session",
                )
                return
            if event_type == "resync":
                reason = event.get("reason") or (
                    "frame fell out of the resume buffer; "
                    "re-fetch via the batch endpoint"
                )
                msg = {
                    "type": "resync",
                    "run_id": run_id,
                    "current_seq": int(event.get("current_seq", 0)),
                    "cause": event.get("cause", "buffer_evicted"),
                    "reason": reason,
                }
                if websocket.client_state == WebSocketState.CONNECTED:
                    await websocket.send_text(json.dumps(msg))
                    await websocket.close(code=status.WS_1000_NORMAL_CLOSURE)
                return
            if event_type == "metadata":
                msg = {
                    "type": "stream_start",
                    "engine": event["engine"],
                    "metadata": event.get("data", {}),
                }
                if include_run_id_in_metadata:
                    msg["run_id"] = run_id
                await websocket.send_text(json.dumps(msg))
            elif event_type == "frame":
                await websocket.send_bytes(event["payload"])
            elif event_type == "done":
                result = event.get("result") or {}
                done_msg = {
                    "type": "done",
                    "run_id": run_id,
                    "engine": event["engine"],
                    "converged": bool(result.get("converged", False)),
                    "final_t": float(result.get("final_t", 0.0)),
                    "callpert_count": int(result.get("callpert_count", 0)),
                }
                if result.get("message"):
                    done_msg["message"] = str(result["message"])
                if result.get("controllers"):
                    # What each controller of the run did, without its samples.
                    done_msg["controllers"] = result["controllers"]
                if websocket.client_state == WebSocketState.CONNECTED:
                    await websocket.send_text(json.dumps(done_msg))
                    await websocket.close(code=status.WS_1000_NORMAL_CLOSURE)
                return
            elif event_type == "error":
                category = str(event.get("category", "unknown"))
                detail = str(event.get("detail", ""))
                await _close_with_error(
                    websocket,
                    WS_CLOSE_WORKER_ERROR,
                    f"{category}: {detail}",
                )
                return
    except WebSocketDisconnect:
        # Client went away mid-stream. The run continues running in the
        # background buffer; client can reconnect with {"type":"resume",...}.
        return
    except Exception as exc:  # noqa: BLE001
        log.exception("internal error while streaming run %s", run_id)
        await _close_with_error(
            websocket, WS_CLOSE_INTERNAL_ERROR, f"internal error: {exc!s}"
        )
        return


def _fit_close_reason(reason: str) -> str:
    """``reason`` cut to what a close frame can carry, by UTF-8 bytes (not
    characters), without ending in half of a character."""
    return reason.encode("utf-8")[:WS_CLOSE_REASON_MAX_BYTES].decode("utf-8", errors="ignore")


async def _close_with_error(
    websocket: WebSocket, code: int, reason: str
) -> None:
    """Send a structured error text frame (when possible) and close the socket."""
    if websocket.client_state != WebSocketState.CONNECTED:
        return
    with contextlib.suppress(Exception):
        await websocket.send_text(
            json.dumps({"type": "error", "code": code, "reason": reason})
        )
    with contextlib.suppress(Exception):
        await websocket.close(code=code, reason=_fit_close_reason(reason))
