"""The fidelity report of a session's case: ``GET /sessions/{id}/fidelity``."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, status

from tensa.api.calculation import calculate
from tensa.api.error_mapping import map_worker_error
from tensa.api.schemas import FidelityEntry, FidelityReport, ProblemDetails
from tensa.api.schemas.engine_choice import EngineQuery
from tensa.core.session import WorkerError

router = APIRouter()

# Worker error categories this route answers itself, beside the shared map:
# no case is 409, as the topology route's own category is mapped.
_CATEGORY_STATUS = {
    "NoCaseLoadedError": status.HTTP_409_CONFLICT,
}


@router.get(
    "/sessions/{session_id}/fidelity",
    openapi_extra={
        "x-tensa-gui-location": "none",
        "x-tensa-parity-deferred": (
            "No web surface reads the fidelity report yet; the route is for "
            "scripts and agents. A later unit adds it to the case view."
        ),
    },
    operation_id="getSessionFidelity",
    summary="List the elements of the loaded case whose fidelity is not exact.",
    response_model=FidelityReport,
    responses={
        404: {"model": ProblemDetails, "description": "Session not found or already closed."},
        409: {
            "model": ProblemDetails,
            "description": (
                "No case has been loaded into this session yet, or the engine cannot say: it "
                "has no dynamic models, or is not installed."
            ),
        },
    },
)
async def get_session_fidelity(
    session_id: str, request: Request, engine: EngineQuery = None
) -> FidelityReport:
    """How true the dynamic models of the open case are in an engine: one entry for each whose
    state there is not ``exact``, those the engine has no model for among them, sorted by key.
    The states are found by comparing the engines with each other, so a case whose models are
    all common ones has an empty list.
    """
    try:
        ran = await calculate(request, session_id, "fidelity", engine=engine)
    except WorkerError as exc:
        http_status = _CATEGORY_STATUS.get(exc.category)
        if http_status is not None:
            raise HTTPException(status_code=http_status, detail=exc.detail) from exc
        raise map_worker_error(exc) from exc
    return FidelityReport(
        session_id=session_id,
        engine=ran.engine,
        entries=[FidelityEntry.model_validate(row) for row in ran.payload],
    )
