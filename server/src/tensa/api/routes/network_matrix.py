"""A network matrix of a session's case: ``GET /sessions/{id}/network-matrix``."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, status

from tensa.api.calculation import calculate
from tensa.api.error_mapping import map_worker_error
from tensa.api.schemas import NetworkMatrixResponse, ProblemDetails
from tensa.api.schemas.engine_choice import EngineQuery
from tensa.core.session import WorkerError
from tensa.core.wrapper.ybus import MAX_YBUS_ENTRIES

router = APIRouter()

# Worker error categories this route answers itself, beside the shared map:
# the two network matrix refusals are 422 and no case is 409, as the pflow
# route's own categories are mapped in ``error_mapping``.
_CATEGORY_STATUS = {
    "NoCaseLoadedError": status.HTTP_409_CONFLICT,
    "NetworkMatrixKindError": status.HTTP_422_UNPROCESSABLE_CONTENT,
    "NetworkMatrixTooLargeError": status.HTTP_422_UNPROCESSABLE_CONTENT,
}


@router.get(
    "/sessions/{session_id}/network-matrix",
    openapi_extra={
        "x-tensa-gui-location": "none",
        "x-tensa-parity-deferred": (
            "The Analysis tab reads the matrices through "
            "runAnalysis; this route answers one matrix, for scripts."
        ),
    },
    operation_id="getNetworkMatrix",
    summary="Get a network matrix (ptdf, lodf, ybus or incidence) of the loaded case.",
    response_model=NetworkMatrixResponse,
    response_model_exclude_unset=True,
    responses={
        404: {"model": ProblemDetails, "description": "Session not found or already closed."},
        409: {
            "model": ProblemDetails,
            "description": (
                "No case has been loaded into this session yet, or the engine does not "
                "make these matrices or is not installed. GET /sessions/{id}/ybus has the "
                "admittance matrix as ANDES builds it."
            ),
        },
        422: {
            "model": ProblemDetails,
            "description": (
                "The engine has no matrix of this kind, or the matrix has more entries "
                f"than one answer carries (Sienna: {MAX_YBUS_ENTRIES})."
            ),
        },
    },
)
async def get_network_matrix(
    session_id: str,
    request: Request,
    kind: str = "ptdf",
    engine: EngineQuery = None,
) -> NetworkMatrixResponse:
    """One network matrix of the loaded case, in per unit on the system base. Every engine
    that makes them has the PTDF, the LODF, the bus admittance matrix and the incidence
    matrix, and some have more: ``GET /engines`` lists the kinds of each. The axes name each
    row and column: branches as ``from`` and ``to`` bus numbers with the keys of the branches
    between the two, buses with their keys. The real kinds answer their values row by row,
    the complex ones their nonzero entries as sparse triplets. A matrix with more entries
    than one answer carries is a 422 with the count.
    """
    try:
        ran = await calculate(request, session_id, "network_matrix", {"kind": kind}, engine=engine)
    except WorkerError as exc:
        http_status = _CATEGORY_STATUS.get(exc.category)
        if http_status is not None:
            raise HTTPException(status_code=http_status, detail=exc.detail) from exc
        raise map_worker_error(exc) from exc
    # Fields the kind does not carry (``values`` of a ybus, ``entries`` of a
    # dense kind, ``ref_buses`` of a ybus) are absent from the JSON, not null.
    found = {name: value for name, value in ran.payload.items() if value is not None}
    return NetworkMatrixResponse.model_validate({**found, "engine": ran.engine})
