"""The economic dispatch of a session's case: ``POST /sessions/{id}/dispatch``."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from tensa.api.operations import by_key, run_operation
from tensa.api.schemas import DispatchRequest, DispatchResponse, ProblemDetails
from tensa.api.schemas.engine_choice import CHOICE

router = APIRouter()

@router.post(
    "/sessions/{session_id}/dispatch",
    openapi_extra={
        "x-tensa-gui-location": "none",
        "x-tensa-parity-deferred": (
            "The Analysis tab runs an optimal power flow through "
            "runAnalysis; this route holds the same dispatch, for scripts."
        ),
    },
    operation_id="runDispatch",
    summary="Solve the one-period economic dispatch of the loaded case.",
    response_model=DispatchResponse,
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
                "The network model is not one of copper_plate, dc, ptdf, ac, "
                "or the case has no generator cost data (economic dispatch "
                "needs the gencost records of a MATPOWER case; a PSS/E .raw "
                "case carries none), or the ac network model has no voltage "
                "limits for a bus."
            ),
        },
    },
)
async def run_dispatch(
    session_id: str,
    body: DispatchRequest,
    request: Request,
) -> DispatchResponse:
    """Solve the one-period economic dispatch of the loaded case, with PowerSimulations: on a deep copy of the system every load is
    given a one-step forecast, the ramp limits are taken off (one period has
    nothing to ramp from), and the cost curves are labelled as natural units
    so the objective is the true cost in $/h of power in MW; the answer
    carries the solver's objective and the cost recomputed from the dispatch
    and the file's own gencost coefficients, which agree. The linear models
    solve with HiGHS. With network_model ac the model holds the full AC power
    flow equations and is solved with Ipopt, and the answer also carries the
    bus voltages and angles, the generator reactive powers, the branch flows
    at both ends and the losses; each bus is held to the voltage limits
    of the case, and to v_min_pu and v_max_pu where the case gives none, and
    a bus left without a limit is a 422. The generators are keyed by their neutral
    key, and every slack variable past 1e-6 MW is reported. Duals are read
    back only when asked for.
    """
    args = body.model_dump(exclude_none=True, exclude=set(CHOICE))
    ran = await run_operation(request, session_id, "run_dispatch", args, body.engine)
    payload = ran.payload
    # The worker's payload keys the elements by the PowerSystems name (the idx); the answer keys
    # them by the neutral key, with the idx inside. A branch's ckt is the key's, as a
    # generator's id is.
    generators = by_key(payload, payload.get("generators", {}))
    buses: dict[str, Any] = {}
    for idx, row in payload.get("buses", {}).items():
        key = payload.get("keys", {}).get("bus", {}).get(idx)
        buses[key if key is not None else str(idx)] = {**row, "idx": idx}
    # The worker answers the state's DispatchResult, whose branches carry
    # from_bus and to_bus as the response schema names them.
    branches: dict[str, Any] = {}
    for idx, row in payload.get("branches", {}).items():
        renamed = {**row, "idx": idx}
        key = payload.get("keys", {}).get("branch", {}).get(idx)
        if key is None:
            branches[str(idx)] = renamed
            continue
        branches[key] = {**renamed, "ckt": key.rsplit("-", 1)[1]}
    answer = {
        **payload,
        "engine": ran.engine,
        "generators": generators,
        "buses": buses,
        "branches": branches,
    }
    return DispatchResponse.model_validate(answer)
