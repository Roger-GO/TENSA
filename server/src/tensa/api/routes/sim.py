"""The multi-stage simulation of a session's case: ``POST /sessions/{id}/sim``."""

from __future__ import annotations

from fastapi import APIRouter, Request

from tensa.api.operations import by_key, run_operation
from tensa.api.schemas import ProblemDetails, SimRequest, SimResponse

router = APIRouter()

@router.post(
    "/sessions/{session_id}/sim",
    openapi_extra={
        "x-tensa-gui-location": "none",
        "x-tensa-parity-deferred": (
            "The Analysis tab runs the day through "
            "runAnalysis; this route holds the same day, for scripts."
        ),
    },
    operation_id="runSim",
    summary=(
        "Run the day-ahead unit commitment and real-time dispatch of the "
        "loaded case."
    ),
    response_model=SimResponse,
    responses={
        404: {"model": ProblemDetails, "description": "Session not found or already closed."},
        409: {
            "model": ProblemDetails,
            "description": (
                "No case has been loaded into this session yet, or the "
                "engine does not have it or is not installed."
            ),
        },
        422: {
            "model": ProblemDetails,
            "description": (
                "The load profile is not 96 finite numbers at or above 0, "
                "the network model is not one of copper_plate, dc, ptdf, or "
                "the case has no generator cost data (a PSS/E .raw case "
                "carries none; use a MATPOWER case)."
            ),
        },
    },
)
async def run_sim(
    session_id: str,
    body: SimRequest,
    request: Request,
) -> SimResponse:
    """Run the two-stage simulation of the loaded case, with PowerSimulations: a day-ahead unit commitment at hourly resolution
    over the day (every generator starting off, so one on in the first hour
    pays its start-up), then a real-time economic dispatch at 15 minutes held
    to that commitment through a SemiContinuousFeedforward, one simulation
    step over the day. The request's load profile is the time series of every
    load, held constant within each hour for the real-time stage. The answer
    lists, per stage and per period, each generator's on/off (day-ahead) and
    MW, the cost of each stage recomputed from its dispatch and the file's
    own gencost coefficients, and every slack variable past 1e-6 MW. The
    generators are keyed by their neutral key.
    """
    args = {"load_profile": body.load_profile, "network_model": body.network_model}
    ran = await run_operation(request, session_id, "run_sim", args, body.engine)
    payload = ran.payload
    stages = [
        {
            **stage,
            "commitment": by_key(payload, stage.get("commitment", {})),
            "dispatch": by_key(payload, stage.get("dispatch", {})),
        }
        for stage in payload.get("stages", [])
    ]
    answer = {**payload, "engine": ran.engine, "stages": stages}
    answer.pop("store_dir", None)
    return SimResponse.model_validate(answer)
