"""Power-flow endpoints.

POST /sessions/{id}/pflow runs PF synchronously. The wrapper calls
``ss.setup()`` first if not yet committed (verified: PFlow.run does not
auto-call setup; see ANDES_VERSIONS.md contract #6).
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Request, status

from tensa.api.calculation import calculate_as_job, session_manager
from tensa.api.error_mapping import map_worker_error
from tensa.api.schemas import (
    GeneratorOutput,
    LineFlow,
    LoadConsumption,
    PflowResult,
    PflowRunRequest,
    PflowSettings,
    PflowSummary,
    ProblemDetails,
)
from tensa.api.schemas.engine_choice import CHOICE, RunEngineQuery
from tensa.core.session import (
    SessionExpiredError,
    WorkerError,
)

router = APIRouter()


def _result_from_payload(payload: dict[str, Any], run_id: str, engine: str) -> PflowResult:
    """Build a PflowResult response model from the wrapper's serialized
    PflowResult dict. The wrapper sends bus_voltages / bus_angles keyed by
    Python idx values (which can be int or str on the wire); JSON object keys
    must be strings, so we stringify them at the boundary."""
    raw_flows = payload.get("line_flows") or {}
    line_flows: dict[str, LineFlow] = {}
    for line_idx, flow in raw_flows.items():
        line_flows[str(line_idx)] = LineFlow(
            p=float(flow["p"]),
            q=None if flow["q"] is None else float(flow["q"]),
            from_idx=flow["from_idx"],
            to_idx=flow["to_idx"],
            p_to=float(flow["p_to"]),
            q_to=None if flow["q_to"] is None else float(flow["q_to"]),
            loss=float(flow["loss"]),
            rate_a=flow["rate_a"],
            loading_pct=flow["loading_pct"],
        )
    raw_gen = payload.get("generator_outputs") or {}
    generator_outputs: dict[str, GeneratorOutput] = {}
    for gen_idx, gen in raw_gen.items():
        generator_outputs[str(gen_idx)] = GeneratorOutput(
            p=float(gen["p"]),
            q=None if gen["q"] is None else float(gen["q"]),
            v=float(gen["v"]),
            bus=gen["bus"],
            q_min=gen["q_min"],
            q_max=gen["q_max"],
        )
    raw_load = payload.get("load_consumption") or {}
    load_consumption: dict[str, LoadConsumption] = {}
    for load_idx, load in raw_load.items():
        load_consumption[str(load_idx)] = LoadConsumption(
            p=float(load["p"]),
            q=None if load["q"] is None else float(load["q"]),
            bus=load["bus"],
        )
    return PflowResult(
        run_id=run_id,
        engine=engine,
        converged=bool(payload["converged"]),
        iterations=int(payload["iterations"]),
        mismatch=float(payload["mismatch"]),
        bus_voltages={str(k): float(v) for k, v in payload["bus_voltages"].items()},
        bus_angles={str(k): float(v) for k, v in payload["bus_angles"].items()},
        line_flows=line_flows,
        generator_outputs=generator_outputs,
        load_consumption=load_consumption,
        settings=(
            PflowSettings(**payload["settings"]) if payload.get("settings") else None
        ),
        summary=PflowSummary(**payload["summary"]) if payload.get("summary") else None,
        keys={
            str(kind): {str(idx): str(key) for idx, key in entries.items()}
            for kind, entries in (payload.get("keys") or {}).items()
        },
    )


@router.post(
    "/sessions/{session_id}/pflow",
    openapi_extra={"x-tensa-gui-location": "run-controls"},
    operation_id="runPflow",
    summary="Run power flow on the session's loaded case.",
    response_model=PflowResult,
    responses={
        404: {"model": ProblemDetails, "description": "Session not found or already closed."},
        409: {
            "model": ProblemDetails,
            "description": "No case has been loaded into this session.",
        },
        422: {
            "model": ProblemDetails,
            "description": (
                "ANDES setup() failed, or a setting is outside its range "
                "(``tolerance``, ``max_iterations``, ``method``, "
                "``n_factorize``, ``linesearch``)."
            ),
        },
    },
)
async def run_pflow(
    session_id: str,
    body: PflowRunRequest,
    request: Request,
) -> PflowResult:
    # Only what the request names: the job record shows what the run was asked
    # to do, and a setting left out is the case's own.
    settings = body.model_dump(exclude_none=True, exclude=set(CHOICE))
    ran, job_id = await calculate_as_job(
        request, session_id, "pflow", "run_pflow", settings, summary=settings, engine=body.engine
    )

    run_id = uuid.uuid4().hex
    result = _result_from_payload(ran.payload, run_id, ran.engine)
    result.job_id = job_id
    return result


@router.get(
    "/sessions/{session_id}/operating-point",
    openapi_extra={"x-tensa-gui-location": "data-grid"},
    operation_id="getOperatingPoint",
    summary="Read the session's current operating point (bus V/θ) without running.",
    response_model=PflowResult,
    responses={
        404: {"model": ProblemDetails, "description": "Session not found or already closed."},
        409: {
            "model": ProblemDetails,
            "description": "No case is loaded, or it was changed since the last run.",
        },
    },
)
async def get_operating_point(
    session_id: str,
    request: Request,
    engine: RunEngineQuery = None,
) -> PflowResult:
    """Return the System's current solved bus voltages/angles WITHOUT
    re-running anything. After a TDS run the data grid otherwise sits empty
    (only PF writes ``usePflowStore.lastRun``); the client fetches this on
    run completion to surface the final operating point. Read-only — does
    not run a job or mutate dae state. Before any run ``converged`` is false
    and there are no voltages: solve the power flow first."""
    try:
        payload = await session_manager(request).invoke(
            session_id, "operating_point", {"engine": engine}
        )
    except SessionExpiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except WorkerError as exc:
        raise map_worker_error(exc) from exc

    return _result_from_payload(payload["point"], uuid.uuid4().hex, payload["engine"])
