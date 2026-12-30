"""Put the values an analysis waits for into the open case.

The listing of the analyses says where each value goes (``GET /sessions/{id}/analyses``). This
route takes any number of them at once, on any elements, and takes all of them or none. The
edit is one of the open case, as every edit is, so the engines that run after it read the same
values, and one undo takes them back.
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from tensa.api._run_as_job import _run_as_job
from tensa.api.body_limit import body_limited_route
from tensa.api.error_mapping import map_worker_error
from tensa.api.routes.analyses import case_document_of, known_routine, listing_of
from tensa.api.schemas import FilledValueOut, FillRequest, FillResponse, ProblemDetails
from tensa.core.session import SessionExpiredError, SessionManager, WorkerError

#: Room for four values on each of ten thousand elements.
_MOST_BYTES = 4 * 1024 * 1024

router = APIRouter(route_class=body_limited_route(_MOST_BYTES, "a fill"))


@router.post(
    "/sessions/{session_id}/analyses/fill",
    openapi_extra={"x-tensa-gui-location": "run-controls"},
    operation_id="fillValues",
    summary="Put the values an analysis waits for into the case, all of them or none.",
    response_model=FillResponse,
    responses={
        404: {"model": ProblemDetails, "description": "Session not found or already closed."},
        409: {
            "model": ProblemDetails,
            "description": "No case is loaded, the session is busy, or its case cannot be filled in.",
        },
        413: {"model": ProblemDetails, "description": "The body is too large."},
        422: {
            "model": ProblemDetails,
            "description": "A value that cannot be taken; problems has the key, the field and the "
            "reason of each. Nothing was filled in.",
        },
    },
)
async def fill_values(session_id: str, body: FillRequest, request: Request) -> FillResponse:
    """The values go by key and field, as the places of the listing name them. It works after a
    run as well: the system is built again with the values, and ``reset`` says that what the
    runs before found has to be run again."""
    if body.routine is not None:
        known_routine(body.routine)
    manager = getattr(request.app.state, "session_manager", None)
    if not isinstance(manager, SessionManager):
        raise HTTPException(status_code=500, detail="session manager is not configured")
    count = sum(len(fields) for fields in body.values.values())
    try:
        async with _run_as_job(
            manager, session_id, "element-edit", request_summary={"values": count}
        ) as job_id:
            payload: Any = await manager.invoke(session_id, "fill_values", {"values": body.values})
        document = await case_document_of(manager, session_id)
        engine = manager.engine_of(session_id)
    except SessionExpiredError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except WorkerError as exc:
        raise map_worker_error(exc) from exc
    return FillResponse(
        filled=[FilledValueOut(**entry) for entry in payload["filled"]],
        reset=payload["reset"],
        readiness=await asyncio.to_thread(listing_of, document, engine, body.routine),
        job_id=job_id,
    )
