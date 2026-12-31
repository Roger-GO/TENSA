"""The bus admittance matrix of a session's case: ``GET /sessions/{id}/ybus``."""

from __future__ import annotations

from fastapi import APIRouter, Request

from tensa.api.calculation import calculate
from tensa.api.error_mapping import map_worker_error
from tensa.api.schemas import ProblemDetails, YbusResponse
from tensa.api.schemas.engine_choice import EngineQuery
from tensa.core.session import WorkerError
from tensa.core.wrapper.ybus import MAX_YBUS_ENTRIES

router = APIRouter()


# parity-reviewed: 2026-11-21. The Admittance matrix (Ybus) dialog, opened by the
# command of that name, reads it when the user presses Read matrix (``useYbus``).
@router.get(
    "/sessions/{session_id}/ybus",
    openapi_extra={"x-tensa-gui-location": "ybus-dialog"},
    operation_id="getBusAdmittanceMatrix",
    summary="Get the bus admittance matrix of the loaded case, as sparse triplets.",
    response_model=YbusResponse,
    responses={
        404: {"model": ProblemDetails, "description": "Session not found or already closed."},
        409: {
            "model": ProblemDetails,
            "description": (
                "No case has been loaded into this session yet, or the engine has no such matrix "
                "or is not installed."
            ),
        },
        422: {
            "model": ProblemDetails,
            "description": (
                "ANDES setup() failed before the matrix could be built, or the matrix has "
                f"more than {MAX_YBUS_ENTRIES} nonzero entries, the most one "
                "answer carries."
            ),
        },
    },
)
async def get_bus_admittance_matrix(
    session_id: str,
    request: Request,
    engine: EngineQuery = None,
) -> YbusResponse:
    """The bus admittance matrix ANDES builds from the case's lines,
    transformers and shunts, in per unit on the system base, as the nonzero
    entries with ``bus_idx`` and ``bus_key`` naming the bus of each row and
    column. It is of the case as it stands: a branch that is out of service has no part in it,
    and one that a disturbance opened during a run has.

    ANDES builds the matrix only on a System that is set up, so the wrapper
    sets it up first when it is not, as the connectivity check does. No power
    flow is needed. A ``SetupFailedError`` answers 422.
    """
    try:
        ran = await calculate(request, session_id, "bus_admittance_matrix", engine=engine)
    except WorkerError as exc:
        raise map_worker_error(exc) from exc
    return YbusResponse.model_validate({**ran.payload, "engine": ran.engine})
