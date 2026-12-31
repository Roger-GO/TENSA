"""Disturbance management endpoints.

- ``POST /sessions/{id}/disturbances`` accepts a list of FaultSpec /
  ToggleSpec / AlterSpec, which act in the next run. After a run the ones
  sent before are still there, so what the next run has is what the list says.
- ``DELETE /sessions/{id}/disturbances`` takes all of them off.
- ``GET /sessions/{id}/disturbances`` lists the ones taken since the case was
  loaded, reloaded or cleared of them, as they were sent and in neutral form.

They belong to the system and to no engine: each engine that runs a simulation
is given all of them. What one cannot do with a disturbance its run says.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field

from tensa.api._run_as_job import _run_as_job
from tensa.api.error_mapping import map_worker_error
from tensa.api.schemas import (
    AddDisturbancesRequest,
    AddDisturbancesResponse,
    DisturbanceAck,
    ProblemDetails,
)
from tensa.core.disturbance import AlterSpec, FaultSpec, ToggleSpec
from tensa.core.session import (
    SessionExpiredError,
    SessionManager,
    WorkerError,
)

router = APIRouter()


class ListDisturbancesResponse(BaseModel):
    """Wire shape of ``GET /sessions/{id}/disturbances``.

    The disturbances of the system, which every engine's next run goes through. Both lists
    are empty when there are none.
    """

    model_config = ConfigDict(extra="forbid")

    disturbances: list[FaultSpec | ToggleSpec | AlterSpec] = Field(
        ...,
        description=(
            "Currently-recorded disturbance specs. Same shape as the "
            "``POST /sessions/{id}/disturbances`` request body's "
            "``disturbances`` field."
        ),
    )
    neutral: list[dict[str, Any]] = Field(
        ...,
        description=(
            "The same disturbances by the keys of the elements, in the order they happen, as a "
            "study document has them (``bus_fault``, ``branch_trip``, ``set``, ...). Every engine "
            "that runs a simulation is given this list, with the events of the case."
        ),
    )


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
    "/sessions/{session_id}/disturbances",
    openapi_extra={"x-tensa-gui-location": "disturbance-panel"},
    operation_id="addDisturbances",
    summary="Register one or more disturbances on a session.",
    response_model=AddDisturbancesResponse,
    responses={
        404: {"model": ProblemDetails, "description": "Session not found or already closed."},
        409: {
            "model": ProblemDetails,
            "description": "No case has been loaded into this session yet.",
        },
        422: {
            "model": ProblemDetails,
            "description": "A disturbance names something the case does not have (a bus, a parameter), or its times are out of order.",
        },
    },
)
async def add_disturbances(
    session_id: str,
    body: AddDisturbancesRequest,
    request: Request,
) -> AddDisturbancesResponse:
    mgr = _manager(request)
    accepted: list[DisturbanceAck] = []
    try:
        # One job covers the whole batch (kind ``disturbance-commit``); a
        # rejected spec mid-loop fails the job and re-raises so the existing
        # error mapping is unchanged.
        async with _run_as_job(
            mgr,
            session_id,
            "disturbance-commit",
            request_summary=body.model_dump(),
        ) as job_id:
            for spec in body.disturbances:
                idx = await mgr.invoke(
                    session_id,
                    "add_disturbance",
                    {"spec": spec.model_dump()},
                )
                accepted.append(DisturbanceAck(kind=spec.kind, idx=idx))
    except SessionExpiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except WorkerError as exc:
        raise map_worker_error(exc) from exc
    return AddDisturbancesResponse(accepted=accepted, job_id=job_id)


def _spec_from_dict(spec_dict: dict[str, Any]) -> FaultSpec | ToggleSpec | AlterSpec:
    """Re-build a Pydantic disturbance spec from the worker's dict payload."""
    kind = spec_dict.get("kind")
    if kind == "fault":
        return FaultSpec(**spec_dict)
    if kind == "toggle":
        return ToggleSpec(**spec_dict)
    if kind == "alter":
        return AlterSpec(**spec_dict)
    raise HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail=f"worker returned a disturbance with unknown kind: {kind!r}",
    )


@router.delete(
    "/sessions/{session_id}/disturbances",
    openapi_extra={"x-tensa-gui-location": "disturbance-panel"},
    operation_id="clearDisturbances",
    summary="Take every disturbance of the session off the next run.",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses={
        404: {"model": ProblemDetails, "description": "Session not found or already closed."},
        409: {
            "model": ProblemDetails,
            "description": "No case has been loaded into this session yet.",
        },
    },
)
async def clear_disturbances(session_id: str, request: Request) -> Response:
    """The case and its edits stay as they are, and so do the events its own file
    schedules, which are elements of the case."""
    mgr = _manager(request)
    try:
        await mgr.invoke(session_id, "clear_disturbances", {})
    except SessionExpiredError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except WorkerError as exc:
        raise map_worker_error(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/sessions/{session_id}/disturbances",
    openapi_extra={
        "x-tensa-gui-location": "none",
        "x-tensa-parity-deferred": "Recorded disturbances are mirrored in the disturbance-panel Zustand store and rehydrated from snapshot restore; the web client never re-reads them via this GET (read-back endpoint kept for API/agent parity).",
    },
    operation_id="listDisturbances",
    summary="List the disturbance specs currently recorded on the session.",
    response_model=ListDisturbancesResponse,
    responses={
        404: {"model": ProblemDetails, "description": "Session not found or already closed."},
    },
)
async def list_disturbances(
    session_id: str,
    request: Request,
) -> ListDisturbancesResponse:
    """What the next run goes through beside the events of the case, whichever engine runs it.

    A reload of the case takes them off. With no case loaded the list is empty.
    """
    mgr = _manager(request)
    try:
        payload = await mgr.invoke(session_id, "list_disturbances", {})
    except SessionExpiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except WorkerError as exc:
        raise map_worker_error(exc) from exc

    specs = [_spec_from_dict(item) for item in payload["specs"]]
    return ListDisturbancesResponse(disturbances=specs, neutral=payload["neutral"])
