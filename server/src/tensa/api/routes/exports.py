"""Export the open case to the format of any engine."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Request

from tensa.api._run_as_job import _run_as_job
from tensa.api.case_export import export_case
from tensa.api.error_mapping import map_worker_error
from tensa.api.schemas import ProblemDetails
from tensa.api.schemas.exports import (
    ExportCaseRequest,
    ExportCaseResponse,
    ExportFormatOut,
    ExportFormatsResponse,
)
from tensa.core.errors import EngineUnavailableError
from tensa.core.session import SessionExpiredError, SessionManager, WorkerError
from tensa.core.session.side import SideSessionsFullError
from tensa.engines.case_doc import CaseDocumentError
from tensa.engines.export_formats import EXPORT_FORMATS, ExportFormat, export_format
from tensa.security.paths import WorkspacePathError, open_workspace_file_for_write

router = APIRouter()


@router.get(
    "/export-formats",
    openapi_extra={"x-tensa-gui-location": "command-palette"},
    operation_id="listExportFormats",
    summary="The formats a case can be exported to, and which engines read each.",
    response_model=ExportFormatsResponse,
)
async def list_export_formats() -> ExportFormatsResponse:
    """Every format, those this installation cannot write with the reason."""
    formats = []
    for item in EXPORT_FORMATS:
        reason = item.unavailable_reason()
        formats.append(
            ExportFormatOut(
                format=item.format,
                label=item.label,
                extensions=list(item.extensions),
                read_by=list(item.read_by),
                available=reason is None,
                reason=reason,
                keeps=list(item.keeps),
                leaves_out=list(item.leaves_out),
            )
        )
    return ExportFormatsResponse(formats=formats)


def _targets(workspace: Path, fmt: ExportFormat, filename: str) -> list[Path]:
    """The canonical path of every file, from the name with or without its extension."""
    lowered = filename.lower()
    ending = next((item for item in fmt.extensions if lowered.endswith(item)), "")
    stem = filename[: len(filename) - len(ending)]
    try:
        answer = []
        for extension in fmt.extensions:
            with open_workspace_file_for_write(workspace, stem + extension) as canonical:
                answer.append(canonical)
        return answer
    except WorkspacePathError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/sessions/{session_id}/export",
    openapi_extra={"x-tensa-gui-location": "command-palette"},
    operation_id="exportCase",
    summary="Write the open case to the workspace in the format of any engine.",
    response_model=ExportCaseResponse,
    status_code=201,
    responses={
        404: {"model": ProblemDetails, "description": "Session not found or no case loaded."},
        409: {
            "model": ProblemDetails,
            "description": "A file of that name is there and ``overwrite`` was not set, the name is "
            "that of the open case, or the engine that writes the format is not installed.",
        },
        422: {"model": ProblemDetails, "description": "Unknown format or a name that is refused."},
        503: {"model": ProblemDetails, "description": "Too many analyses are running."},
    },
)
async def export_open_case(
    session_id: str, body: ExportCaseRequest, request: Request
) -> ExportCaseResponse:
    """The open case stays as it is, its edits included, which the files hold."""
    manager = getattr(request.app.state, "session_manager", None)
    workspace = getattr(request.app.state, "workspace", None)
    if not isinstance(manager, SessionManager) or not isinstance(workspace, Path):
        raise HTTPException(status_code=500, detail="the server has no session manager or workspace")
    try:
        fmt = export_format(body.format)
    except KeyError as exc:
        known = ", ".join(item.format for item in EXPORT_FORMATS)
        raise HTTPException(
            status_code=422, detail=f"unknown format {body.format!r}; there are {known}"
        ) from exc
    reason = fmt.unavailable_reason()
    if reason is not None:
        raise HTTPException(status_code=409, detail=reason)
    targets = _targets(workspace, fmt, body.filename)
    taken = [target.name for target in targets if target.exists()]
    if taken and not body.overwrite:
        raise HTTPException(
            status_code=409,
            detail=f"{' and '.join(taken)} already there; pass overwrite=true to replace",
        )
    try:
        async with _run_as_job(
            manager, session_id, "case-save", request_summary=body.model_dump()
        ):
            files, notes = await export_case(manager, session_id, workspace, fmt, targets)
    except SessionExpiredError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except WorkerError as exc:
        raise map_worker_error(exc) from exc
    except CaseDocumentError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (FileExistsError, EngineUnavailableError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except SideSessionsFullError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    root = workspace.resolve()
    return ExportCaseResponse(
        files=[path.resolve().relative_to(root).as_posix() for path in files], notes=notes
    )


__all__ = ["router"]
