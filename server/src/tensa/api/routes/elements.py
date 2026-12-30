"""Topology-mutation endpoints (Unit 2).

All gated to pre-setup state:

- ``POST /sessions/{id}/elements`` — add a Bus/Line/generator/load/shunt.
- ``PUT /sessions/{id}/elements/{model}/{idx}`` — edit one or more
  parameters on an existing element.
- ``DELETE /sessions/{id}/elements/{model}/{idx}`` — delete an element,
  with what depends on it when ``cascade=true``.
- ``POST /sessions/{id}/undo-last-edit`` and ``POST /sessions/{id}/redo-edit``
  — take back the last of those edits, whichever it was, and put it back.
- ``POST /sessions/{id}/blank`` — create a blank ``andes.System()``.

Pre-setup gate copies ``add_disturbance``'s pattern: ``self._ss.is_setup``
or ``self._setup_failed`` returns 409 with ``ProblemDetails`` directing the
caller to ``POST /api/sessions/{id}/reload`` first.

Body-size cap: each request body is limited to ``BODY_SIZE_LIMIT`` bytes
via a Content-Length pre-check. Oversize requests return 413.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse

from tensa.api._run_as_job import _run_as_job
from tensa.api.error_mapping import map_worker_error
from tensa.api.schemas import (
    AddElementRequest,
    BlankSystemRequest,
    BlankSystemResponse,
    DeleteBlockedResponse,
    DeletedDisturbance,
    DeleteElementResponse,
    EditElementRequest,
    ElementCreated,
    ProblemDetails,
    SaveCaseRequest,
    SaveCaseResponse,
    TopologyEntry,
    TopologyModelMeta,
    TopologyParamMeta,
    TopologySchema,
    TopologySummary,
)

# UndoLastEditResponse aliased to TopologySummary — the substrate just
# returns the post-undo topology snapshot.
from tensa.core.andes_models import ANDES_MODELS
from tensa.core.session import (
    SessionExpiredError,
    SessionManager,
    WorkerError,
)
from tensa.core.wrapper import _PARAMS_BY_MODEL
from tensa.engines.andes.stand_ins import STAND_INS
from tensa.engines.language import kinds
from tensa.engines.ops import ENGINE_NAMES
from tensa.security.paths import (
    WorkspacePathError,
    open_workspace_file_for_write,
)

router = APIRouter()

#: The groups every engine has, each in its own way: the network of the power flow.
_OF_THE_NETWORK = frozenset({"ACNode", "ACLine", "StaticGen", "StaticLoad", "StaticShunt"})


# Body-size cap (in bytes). Element params are small flat dicts; 64 KB
# leaves headroom for any realistic payload while protecting the substrate
# from accidental or hostile oversize POSTs.
BODY_SIZE_LIMIT = 64 * 1024


def _manager(request: Request) -> SessionManager:
    mgr = getattr(request.app.state, "session_manager", None)
    if mgr is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="session manager is not configured",
        )
    assert isinstance(mgr, SessionManager)
    return mgr


def _enforce_body_size(request: Request) -> None:
    """Reject requests whose declared Content-Length exceeds the cap.

    For requests without a Content-Length header (chunked transfer), the
    actual body read at parse time is bounded by the schema validator, so
    no further check is needed here. The header check catches the common
    case fast — before any JSON parsing.
    """
    raw = request.headers.get("content-length")
    if raw is None:
        return
    try:
        size = int(raw)
    except ValueError:
        return
    if size > BODY_SIZE_LIMIT:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=(
                f"request body exceeds the {BODY_SIZE_LIMIT}-byte cap on "
                "topology mutation endpoints"
            ),
        )


def _to_http_error(exc: WorkerError) -> HTTPException:
    """Route-local adapter over the shared ``map_worker_error`` (Unit 4b).

    The shared mapper owns the canonical category→status table, recovery, and the
    body shape. This route carries two documented per-route deltas (audit #9):

    - ``SetupFailedError`` → **409** here (pre-setup gate semantics), overriding the
      shared table's canonical 422. ``disturbance-commit`` is also 409. Both get the
      "reload to pre-setup state" hint appended to their detail.
    - everything else uses the canonical mapping (``SystemAlreadyLoadedError`` /
      ``no-case-loaded`` → 409, ``ElementNotFoundError`` → 404,
      ``ElementValidationError`` / ``DisturbanceValidationError`` / ``CaseLoadError``
      / ``ElementHasDependentsError`` → 422). The DELETE and redo routes handle
      ``ElementHasDependentsError`` with their bespoke ``DeleteBlockedResponse`` branch
      *before* calling this adapter, so the generic 422 path here only fires for the
      other call sites.
    """
    if exc.category in ("disturbance-commit", "SetupFailedError"):
        exc.detail = (
            f"{exc.detail} — call POST /api/sessions/{{id}}/reload to return "
            "to pre-setup state."
        )
        http = map_worker_error(exc)
        # Audit #9 override: pre-setup gate semantics make ``SetupFailedError`` a
        # 409 here (the canonical table is 422). ``disturbance-commit`` is already
        # 409 in the shared table; the assignment is a no-op for it.
        http.status_code = status.HTTP_409_CONFLICT
        return http
    return map_worker_error(exc)


# ---- topology schema --------------------------------------------------------


@router.get(
    "/topology/schema",
    openapi_extra={"x-tensa-gui-location": "inspector"},
    operation_id="getTopologySchema",
    summary="Per-model parameter metadata for the add/edit forms.",
    response_model=TopologySchema,
)
async def topology_schema() -> TopologySchema:
    """Static endpoint — the schema mirrors a compile-time table on the
    wrapper."""
    models: dict[str, list[TopologyParamMeta]] = {}
    for model_name, metas in _PARAMS_BY_MODEL.items():
        models[model_name] = [
            TopologyParamMeta(
                name=m.name,
                kind=m.kind,
                required=m.required,
                unit=m.unit,
                label=m.label,
                group=m.group,
                info=m.info,
                default=m.default,
                refers_to=m.refers_to,
                more=m.more,
            )
            for m in metas
        ]
    told = {
        name: TopologyModelMeta(
            group=kind["group"],
            info=ANDES_MODELS[name].info if name in ANDES_MODELS else None,
            engines=(
                None
                if kind["group"] in _OF_THE_NETWORK
                else [engine for engine in ENGINE_NAMES if kind["engines"].get(engine)]
            ),
            andes_runs_it_as=STAND_INS[name].model if name in STAND_INS else None,
        )
        for name, kind in kinds().items()
        if name in models
    }
    return TopologySchema(models=models, kinds=told)


# ---- mutations --------------------------------------------------------------


@router.post(
    "/sessions/{session_id}/elements",
    openapi_extra={"x-tensa-gui-location": "inspector"},
    operation_id="addElement",
    summary="Add a topology element to a pre-setup session.",
    response_model=ElementCreated,
    status_code=status.HTTP_201_CREATED,
    responses={
        404: {"model": ProblemDetails, "description": "Session not found or already closed."},
        409: {
            "model": ProblemDetails,
            "description": (
                "Session has already been committed (PF or TDS has run); "
                "call POST /api/sessions/{id}/reload to return to pre-setup."
            ),
        },
        413: {
            "model": ProblemDetails,
            "description": (
                f"Request body exceeded the {BODY_SIZE_LIMIT}-byte cap on "
                "topology mutation endpoints."
            ),
        },
        422: {
            "model": ProblemDetails,
            "description": (
                "ANDES rejected the add() call (unknown model, missing "
                "required param, invalid bus reference, etc.) or the "
                "wrapper-side whitelist found unknown param keys."
            ),
        },
    },
)
async def add_element(
    session_id: str,
    body: AddElementRequest,
    request: Request,
) -> ElementCreated:
    _enforce_body_size(request)
    mgr = _manager(request)
    try:
        async with _run_as_job(
            mgr, session_id, "element-add", request_summary=body.model_dump()
        ) as job_id:
            payload: Any = await mgr.invoke(
                session_id,
                "add_element",
                {"model": body.model, "params": body.params},
            )
    except SessionExpiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except WorkerError as exc:
        raise _to_http_error(exc) from exc
    return ElementCreated(element=TopologyEntry(**payload), job_id=job_id)


@router.put(
    "/sessions/{session_id}/elements/{model}/{idx}",
    openapi_extra={"x-tensa-gui-location": "inspector"},
    operation_id="editElement",
    summary="Edit parameters on an existing pre-setup element.",
    response_model=TopologyEntry,
    responses={
        404: {
            "model": ProblemDetails,
            "description": (
                "Session not found, or no element of the given model+idx exists "
                "in the loaded System."
            ),
        },
        409: {
            "model": ProblemDetails,
            "description": (
                "Session has already been committed; call POST /api/sessions/{id}"
                "/reload to return to pre-setup."
            ),
        },
        413: {
            "model": ProblemDetails,
            "description": (
                f"Request body exceeded the {BODY_SIZE_LIMIT}-byte cap on "
                "topology mutation endpoints."
            ),
        },
        422: {
            "model": ProblemDetails,
            "description": (
                "ANDES rejected the parameter write (e.g., unknown param key, "
                "wrong type, attempt to edit idx/name)."
            ),
        },
    },
)
async def edit_element(
    session_id: str,
    model: str,
    idx: str,
    body: EditElementRequest,
    request: Request,
) -> TopologyEntry:
    _enforce_body_size(request)
    mgr = _manager(request)
    summary = {"model": model, "idx": idx, **body.model_dump()}
    try:
        async with _run_as_job(
            mgr, session_id, "element-edit", request_summary=summary
        ) as job_id:
            payload: Any = await mgr.invoke(
                session_id,
                "edit_element",
                {"model": model, "idx": idx, "params": body.params},
            )
    except SessionExpiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except WorkerError as exc:
        raise _to_http_error(exc) from exc
    return TopologyEntry(**payload, job_id=job_id)


@router.post(
    "/sessions/{session_id}/blank",
    openapi_extra={"x-tensa-gui-location": "command-palette"},
    operation_id="createBlankSystem",
    summary="Create an empty andes.System() for a session.",
    response_model=BlankSystemResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        404: {"model": ProblemDetails, "description": "Session not found or already closed."},
        409: {
            "model": ProblemDetails,
            "description": (
                "A System is already loaded on this session and the request does "
                "not say to replace it."
            ),
        },
    },
)
async def create_blank(
    session_id: str,
    request: Request,
    body: BlankSystemRequest | None = None,
) -> BlankSystemResponse:
    # No body; size cap is moot but we still don't want a giant Content-Length
    # to slip through.
    _enforce_body_size(request)
    mgr = _manager(request)
    try:
        payload: Any = await mgr.invoke(
            session_id,
            "create_blank",
            {"replace": body is not None and body.replace},
        )
    except SessionExpiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except WorkerError as exc:
        raise _to_http_error(exc) from exc
    return BlankSystemResponse(topology=TopologySummary(**payload))


# ---- save (Unit 11) --------------------------------------------------------


def _validate_save_filename(workspace: Path, filename: str, format: str) -> Path:
    """Reject paths that escape the workspace; verify extension matches
    the chosen format. Returns the canonical absolute target path."""
    expected_ext = {"tensa": ".xlsx", "xlsx": ".xlsx", "json": ".json", "raw": ".raw", "m": ".m"}[format]
    if not filename.endswith(expected_ext):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"filename {filename!r} does not match format {format!r}; "
                f"expected extension {expected_ext}"
            ),
        )
    try:
        with open_workspace_file_for_write(workspace, filename) as canonical:
            return canonical
    except WorkspacePathError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc


@router.post(
    "/sessions/{session_id}/save",
    openapi_extra={"x-tensa-gui-location": "command-palette"},
    operation_id="saveCase",
    summary="Write the open case to the workspace as a TENSA workbook, or as xlsx, json, raw or m.",
    response_model=SaveCaseResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        404: {"model": ProblemDetails, "description": "Session not found or no case loaded."},
        409: {
            "model": ProblemDetails,
            "description": (
                "A file at the given filename exists and ``overwrite`` was "
                "not set, OR no case is loaded on this session."
            ),
        },
        413: {
            "model": ProblemDetails,
            "description": "Body exceeded the 64 KB cap.",
        },
        422: {
            "model": ProblemDetails,
            "description": (
                "Filename failed validation (path traversal, mismatched "
                "extension, or unwriteable target), or ``filename`` is the "
                "case file this session loaded and the system holds "
                "disturbances, which would be written into it."
            ),
        },
    },
)
async def save_case(
    session_id: str,
    body: SaveCaseRequest,
    request: Request,
) -> SaveCaseResponse:
    _enforce_body_size(request)
    mgr = _manager(request)
    workspace = getattr(request.app.state, "workspace", None)
    if workspace is None or not isinstance(workspace, Path):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="workspace is not configured",
        )
    canonical = _validate_save_filename(workspace, body.filename, body.format)
    if canonical.exists() and not body.overwrite:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"file {body.filename!r} already exists; pass overwrite=true "
                "to replace it."
            ),
        )
    try:
        async with _run_as_job(
            mgr, session_id, "case-save", request_summary=body.model_dump()
        ) as job_id:
            payload: Any = await mgr.invoke(
                session_id,
                "save_case",
                {"format": body.format, "filename": str(canonical)},
            )
    except SessionExpiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except WorkerError as exc:
        raise _to_http_error(exc) from exc
    bytes_written = canonical.stat().st_size if canonical.exists() else 0
    dyr_filename: str | None = None
    if body.format == "raw":
        candidate = canonical.with_suffix(".dyr")
        if candidate.is_file():
            try:
                dyr_filename = str(candidate.relative_to(workspace))
            except ValueError:
                dyr_filename = candidate.name
    return SaveCaseResponse(
        filename=body.filename,
        bytes_written=bytes_written,
        dyr_filename=dyr_filename,
        dyr_notes=payload["notes"],
        job_id=job_id,
    )


# ---- undo / redo (Unit 12) ------------------------------------------------


@router.post(
    "/sessions/{session_id}/undo-last-edit",
    openapi_extra={"x-tensa-gui-location": "command-palette"},
    operation_id="undoLastEdit",
    summary="Take back the last element added, changed or deleted.",
    response_model=TopologySummary,
    responses={
        404: {"model": ProblemDetails, "description": "Session not found or already closed."},
        409: {
            "model": ProblemDetails,
            "description": (
                "Session has been committed (PF / TDS already ran); reset "
                "the run before undoing."
            ),
        },
        422: {
            "model": ProblemDetails,
            "description": (
                "No edits to undo on this session, or the edit added an "
                "element a committed disturbance acts on."
            ),
        },
    },
)
async def undo_last_edit(
    session_id: str,
    request: Request,
) -> TopologySummary:
    """Takes back the newest edit made since the case was loaded, whether it
    added an element, changed its params or deleted it (with everything a
    cascade took). The edits before it stay, and so do the committed
    disturbances; the ones a delete had removed come back with it. The
    summary's ``undo`` names the edit that is now the newest, and ``redo``
    the one just taken back."""
    _enforce_body_size(request)
    mgr = _manager(request)
    try:
        async with _run_as_job(
            mgr, session_id, "element-undo", request_summary={}
        ) as job_id:
            payload: Any = await mgr.invoke(session_id, "undo_last_edit", {})
    except SessionExpiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except WorkerError as exc:
        raise _to_http_error(exc) from exc
    return TopologySummary(**payload, job_id=job_id)


@router.post(
    "/sessions/{session_id}/redo-edit",
    openapi_extra={"x-tensa-gui-location": "command-palette"},
    operation_id="redoEdit",
    summary="Put back the edit that was taken back last.",
    response_model=TopologySummary,
    responses={
        404: {"model": ProblemDetails, "description": "Session not found or already closed."},
        409: {
            "model": ProblemDetails,
            "description": (
                "Session has been committed (PF / TDS already ran); reset "
                "the run before redoing."
            ),
        },
        422: {
            "model": DeleteBlockedResponse,
            "description": (
                "No edits to redo on this session (body matches "
                "``ProblemDetails``), or the edit is a delete that something "
                "has come to depend on since (body matches "
                "``DeleteBlockedResponse``)."
            ),
        },
    },
)
async def redo_edit(
    session_id: str,
    request: Request,
) -> TopologySummary | JSONResponse:
    """Applies again the edit ``POST /sessions/{id}/undo-last-edit`` took back
    last. Any new edit empties what there is to redo."""
    _enforce_body_size(request)
    mgr = _manager(request)
    try:
        async with _run_as_job(
            mgr, session_id, "element-redo", request_summary={}
        ) as job_id:
            payload: Any = await mgr.invoke(session_id, "redo_edit", {})
    except SessionExpiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except WorkerError as exc:
        if exc.category == "ElementHasDependentsError":
            return _delete_blocked(exc)
        raise _to_http_error(exc) from exc
    return TopologySummary(**payload, job_id=job_id)


# ---- delete (Unit 1, v0.1.y) -----------------------------------------------


def _delete_blocked(exc: WorkerError) -> JSONResponse:
    """The typed 422 body of a delete that dependents stand in the way of.

    The lists and their counts cross the worker Pipe in ``WorkerError.extra``
    (set by the worker's ``ElementHasDependentsError`` handler).
    """
    extra = exc.extra
    dependents_raw = extra.get("dependents", [])
    disturbances_raw = extra.get("disturbances", [])
    body = DeleteBlockedResponse(
        dependents=[TopologyEntry(**d) for d in dependents_raw],
        total=int(extra.get("total", len(dependents_raw))),
        disturbances=[DeletedDisturbance(**d) for d in disturbances_raw],
        disturbances_total=int(extra.get("disturbances_total", len(disturbances_raw))),
        detail=exc.detail,
    )
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content=body.model_dump(),
    )


@router.delete(
    "/sessions/{session_id}/elements/{model}/{idx}",
    openapi_extra={"x-tensa-gui-location": "inspector"},
    operation_id="deleteElement",
    summary="Delete an element of a pre-setup session.",
    response_model=DeleteElementResponse,
    responses={
        404: {
            "model": ProblemDetails,
            "description": (
                "Session not found, or no element of the given model+idx "
                "exists in the loaded System."
            ),
        },
        409: {
            "model": ProblemDetails,
            "description": (
                "Session has already been committed (PF or TDS has run); "
                "call POST /api/sessions/{id}/reload to return to pre-setup."
            ),
        },
        422: {
            "model": DeleteBlockedResponse,
            "description": (
                "Deletion is refused. Two sub-cases share this status: "
                "(a) other elements depend on the element, or disturbances "
                "act on it or on one of those, and ``cascade`` is not set "
                "(body matches ``DeleteBlockedResponse``); (b) unknown "
                "model name, or the device is a committed disturbance "
                "(body matches ``ProblemDetails``)."
            ),
        },
    },
)
async def delete_element(
    session_id: str,
    model: str,
    idx: str,
    request: Request,
    cascade: bool = Query(
        False,
        description=(
            "Delete with the element everything that cannot stay without "
            "it: the elements that depend on it and the disturbances that "
            "act on any of them. Without it, a delete that would leave any "
            "of those behind is refused with the list."
        ),
    ),
) -> DeleteElementResponse | JSONResponse:
    """Deletes any element of the loaded system: one the case file brought as
    well as one added since. The case file is not written. The delete is one
    edit, which ``POST /sessions/{id}/undo-last-edit`` takes back whole, with
    the dependents and the disturbances that went with it. The disturbances
    committed for the next run that act on nothing deleted are kept."""
    _enforce_body_size(request)
    mgr = _manager(request)
    summary = {"model": model, "idx": idx, "cascade": cascade}
    try:
        async with _run_as_job(
            mgr, session_id, "element-delete", request_summary=summary
        ) as job_id:
            payload: Any = await mgr.invoke(
                session_id,
                "delete_element",
                {"model": model, "idx": idx, "cascade": cascade},
            )
    except SessionExpiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except WorkerError as exc:
        # Dependents case: surface the typed ``DeleteBlockedResponse``
        # body instead of the generic ``ProblemDetails`` envelope. The
        # wrapping ``_run_as_job`` already transitioned the job to
        # ``failed`` (the delete did not happen).
        if exc.category == "ElementHasDependentsError":
            return _delete_blocked(exc)
        raise _to_http_error(exc) from exc
    return DeleteElementResponse(**payload, job_id=job_id)
