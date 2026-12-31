"""Whether the machines of a run stayed in step: ``POST /sessions/{id}/tds/in-step``.

``POST /analyses`` says it of every time-domain outcome. A run that is streamed, or asked for
with ``POST /sessions/{id}/tds``, has its samples at the client when it ends, so the client sends
the rotor angles back and has them read by the same rule, whichever engine ran.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import ValidationError

from tensa.api.analysis_runs import keys_of
from tensa.api.body_limit import body_limited_route
from tensa.api.calculation import session_manager
from tensa.api.error_mapping import map_worker_error
from tensa.api.routes.results_doc import MAX_CONVERT_BYTES, _key_book
from tensa.api.schemas import KeyEntrySchema, ProblemDetails
from tensa.api.schemas.in_step import InStepRequest, InStepResponse
from tensa.core.session import SessionExpiredError, WorkerError
from tensa.engines.case_doc import CaseDocument
from tensa.engines.in_step import out_of_step
from tensa.engines.results_doc import EngineBlock, ResultsDocError, tds_document
from tensa.engines.study_doc import Disturbance

router = APIRouter(
    route_class=body_limited_route(MAX_CONVERT_BYTES, "a request with the angles of a run")
)


@router.post(
    "/sessions/{session_id}/tds/in-step",
    openapi_extra={"x-tensa-gui-location": "plot-area"},
    operation_id="judgeInStep",
    summary="Say when and which machines of a run fell out of step, from its rotor angles.",
    response_model=InStepResponse,
    responses={
        404: {"model": ProblemDetails, "description": "Session not found or already closed."},
        409: {"model": ProblemDetails, "description": "No case has been loaded."},
        413: {"model": ProblemDetails, "description": "The body is too large to be read."},
        422: {"model": ProblemDetails, "description": "The angles are not series of a run."},
    },
)
async def judge_in_step(session_id: str, body: InStepRequest, request: Request) -> InStepResponse:
    """The networks are those of the open case, with the branches and units its events and the
    session's disturbances switch, so ask before either is changed."""
    manager = session_manager(request)
    try:
        exchange = await manager.invoke(session_id, "export_exchange", {}, timeout=600.0)
        # Only one engine names its columns by its own ids, which the keys are looked up for.
        keys = await keys_of(manager, session_id) if body.engine == "andes" else []
    except SessionExpiredError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except WorkerError as exc:
        raise map_worker_error(exc) from exc
    try:
        document, _skipped, _notes = tds_document(
            body.traces,
            engine=EngineBlock(name=body.engine, versions={}),
            study=None,
            key_book=_key_book([KeyEntrySchema.model_validate(entry) for entry in keys]),
        )
    except (ValidationError, ResultsDocError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from exc
    return InStepResponse(
        out_of_step=out_of_step(
            document,
            CaseDocument.model_validate(exchange["document"]),
            [Disturbance.model_validate(item) for item in exchange.get("acting", [])],
        )
    )
