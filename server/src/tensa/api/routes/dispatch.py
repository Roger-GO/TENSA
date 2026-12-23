"""The Sienna economic dispatch of a session's case: ``POST /sessions/{id}/dispatch``."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request, status

from tensa.api.error_mapping import map_worker_error
from tensa.api.schemas import DispatchRequest, DispatchResponse, ProblemDetails
from tensa.core.session import SessionExpiredError, SessionManager, WorkerError
from tensa.engines.sienna.dispatch import NO_COST_DATA_MESSAGE

router = APIRouter()

# Worker error categories this route answers itself, beside the shared map:
# no case is 409 and a bad network model is 422, as the pflow route's own
# categories are mapped in ``error_mapping``. A case with no cost data is a
# 422 through the existing SiennaError path (no new category): the message is
# the one the Julia module throws, matched verbatim.
_CATEGORY_STATUS = {
    "NoCaseLoadedError": status.HTTP_409_CONFLICT,
    "DispatchRequestError": status.HTTP_422_UNPROCESSABLE_CONTENT,
}


def _manager(request: Request) -> SessionManager:
    mgr = getattr(request.app.state, "session_manager", None)
    if mgr is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="session manager is not configured",
        )
    assert isinstance(mgr, SessionManager)
    return mgr


@router.post(
    "/sessions/{session_id}/dispatch",
    openapi_extra={
        "x-tensa-gui-location": "none",
        "x-tensa-parity-deferred": (
            "No web surface runs an economic dispatch yet; the route is for "
            "scripts and agents. A later operations unit adds it to the run "
            "drawer."
        ),
    },
    operation_id="runDispatch",
    summary="Solve the one-period economic dispatch of the loaded case (Sienna only).",
    response_model=DispatchResponse,
    responses={
        404: {"model": ProblemDetails, "description": "Session not found or already closed."},
        409: {
            "model": ProblemDetails,
            "description": (
                "No case has been loaded into this session yet, or the session's "
                "engine does not run a dispatch (an ANDES session has none)."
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
    """Solve the one-period economic dispatch of the loaded case of a Sienna
    session, with PowerSimulations: on a deep copy of the system every load is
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
    mgr = _manager(request)
    try:
        payload: Any = await mgr.invoke(
            session_id,
            "run_dispatch",
            body.model_dump(exclude_none=True),
        )
    except SessionExpiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except WorkerError as exc:
        if exc.category == "SiennaError" and exc.detail == NO_COST_DATA_MESSAGE:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=exc.detail,
            ) from exc
        http_status = _CATEGORY_STATUS.get(exc.category)
        if http_status is not None:
            raise HTTPException(status_code=http_status, detail=exc.detail) from exc
        if exc.category == "SiennaError":
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=exc.detail,
            ) from exc
        raise map_worker_error(exc) from exc
    # The worker's payload keys the elements by the PowerSystems name (the
    # idx); the answer keys them by the neutral key, with the idx inside. The
    # id is the key's (gen:<bus>-<id>): the one the engine reads off the name
    # is, for a MATPOWER generator, its row in the file. A branch's ckt is
    # the key's for the same reason.
    generators: dict[str, Any] = {}
    by_idx = payload.get("generators", {})
    key_of = payload.get("keys", {}).get("generator", {})
    for idx, row in by_idx.items():
        key = key_of.get(idx)
        if key is None:
            generators[str(idx)] = {**row, "idx": idx}
            continue
        generators[key] = {**row, "idx": idx, "id": key.split(":", 1)[1].split("-", 1)[1]}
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
        "engine": "sienna",
        "generators": generators,
        "buses": buses,
        "branches": branches,
    }
    return DispatchResponse.model_validate(answer)
