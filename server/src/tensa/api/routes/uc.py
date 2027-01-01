"""The unit commitment of a session's case: ``POST /sessions/{id}/uc``."""

from __future__ import annotations

from fastapi import APIRouter, Request

from tensa.api.operations import by_key, run_operation
from tensa.api.schemas import ProblemDetails, UcRequest, UcResponse

router = APIRouter()

@router.post(
    "/sessions/{session_id}/uc",
    openapi_extra={
        "x-tensa-gui-location": "none",
        "x-tensa-parity-deferred": (
            "The Analysis tab runs a unit commitment through "
            "runAnalysis; this route holds the same schedule, for scripts."
        ),
    },
    operation_id="runUnitCommitment",
    summary="Solve the unit commitment of the loaded case.",
    response_model=UcResponse,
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
                "The request is not one the engine takes (network model, "
                "horizon, resolution, series length, an override), or the "
                "case has no generator cost data (a PSS/E .raw case carries "
                "none; use a MATPOWER case)."
            ),
        },
    },
)
async def run_uc(
    session_id: str,
    body: UcRequest,
    request: Request,
) -> UcResponse:
    """Solve the unit commitment of the loaded case, with
    PowerSimulations: on a deep copy of the system every generator starts off
    (so a generator on in the first period pays its start-up), every load is
    given the request's profile as one forecast over the horizon, the cost
    curves are labelled as natural units so the objective is the true cost in
    $, and a ramp limit of 0 from the file (no data) becomes no limit. The
    answer lists, per period, each generator's on/off and MW, the cost split
    into energy, start-up and fixed, the solver's objective beside the cost
    recomputed from the file's own gencost coefficients, and every slack
    variable past 1e-6 MW. The generators are keyed by their neutral key.
    """
    args = {
        "network_model": body.network_model,
        "horizon_h": body.horizon_h,
        "resolution_min": body.resolution_min,
        "series": body.series,
        "overrides": {
            key: value.model_dump(exclude_none=True) for key, value in body.overrides.items()
        },
    }
    ran = await run_operation(request, session_id, "run_uc", args, body.engine)
    payload = ran.payload
    generators = by_key(payload, payload.get("generators", {}))
    answer = {**payload, "engine": ran.engine, "generators": generators}
    return UcResponse.model_validate(answer)
