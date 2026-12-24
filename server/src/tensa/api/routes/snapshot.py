"""Snapshot + reproducibility-bundle endpoints (Units 3 and 7 of the v2.0 plan).

This module hosts:

- ``POST /sessions/{id}/bundle/export`` (Unit 3): streams a ``.zip``
  reproducibility bundle to the caller.
- ``POST /sessions/{id}/snapshot`` (Unit 7): save a snapshot.
- ``POST /sessions/{id}/snapshot/restore`` (Unit 7): restore a snapshot.
- ``GET /sessions/{id}/snapshots`` (Unit 7): list snapshots for the case.
- ``DELETE /sessions/{id}/snapshot/{name}`` (Unit 7): delete a snapshot.

The bundle assembly orchestrator lives in ``tensa.core.bundle``; the
snapshot orchestrator lives in ``tensa.core.snapshot``. This module
is only the HTTP-shape glue (auth, request-body validation, worker
dispatch, error mapping).
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from tensa.api._run_as_job import _run_as_job
from tensa.api.error_mapping import map_worker_error
from tensa.api.schemas import ProblemDetails, SidecarLayout
from tensa.core.disturbance import AlterSpec, FaultSpec, ToggleSpec
from tensa.core.layout import MAX_LAYOUT_BYTES, LayoutTooLargeError, check_layout_size
from tensa.core.session import (
    SessionExpiredError,
    SessionManager,
    WorkerError,
)

router = APIRouter()


# ---- request / response models --------------------------------------------


class BundleSimParams(BaseModel):
    """Sim-params subset embedded in ``sim_params.json`` of the bundle.

    Mirrors the fields the ``RunStream`` start-tds message ships. All
    fields are optional so a partially-populated client (e.g., a
    pre-Unit-7 session) can still produce a bundle.
    """

    model_config = ConfigDict(extra="allow")

    tf: float | None = Field(
        None, description="Final sim time of the last TDS run, in seconds."
    )
    h: float | None = Field(
        None,
        description=(
            "Fixed integration step of the last TDS run, in seconds. "
            "``null`` when the substrate's adaptive integrator was used."
        ),
    )
    vars: list[str] | None = Field(
        None,
        description=(
            "Variable groups streamed during the last run "
            "(e.g., ``[\"bus_v\", \"gen_state\"]``)."
        ),
    )
    decimation: str | None = Field(
        None,
        description="Decimation mode used during streaming (``none`` or ``mean``).",
    )
    max_rate_hz: float | None = Field(
        None,
        description="Output-rate clamp (Hz) the UI applied to the stream.",
    )


class BundleExportRequest(BaseModel):
    """Request body for ``POST /sessions/{id}/bundle/export``.

    All fields are optional — the substrate happily exports a minimal
    bundle (case + manifest only) when none are present. The substrate
    contributes the case file, the ANDES + ``tensa`` versions, and
    the manifest; this body carries the substrate-external state that
    lives in the frontend's runs / disturbance / ui slices today.
    """

    model_config = ConfigDict(extra="forbid")

    disturbances: list[FaultSpec | ToggleSpec | AlterSpec] = Field(
        default_factory=list,
        description=(
            "Disturbance specs (the discriminated union) the user composed "
            "in the timeline editor. Empty list when no disturbances were "
            "registered; ``disturbances.json`` is omitted from the bundle in "
            "that case."
        ),
    )
    sim_params: BundleSimParams | None = Field(
        None,
        description=(
            "Last TDS run's sim params. ``null`` when no run has fired yet; "
            "``sim_params.json`` is omitted from the bundle in that case."
        ),
    )
    results_csv: str | None = Field(
        None,
        description=(
            "Last TDS run's results as a long-form CSV body. ``null`` when "
            "no run has fired yet OR the caller chose not to ship the body. "
            "When omitted, ``results.csv`` is absent from the bundle but the "
            "run is still reproducible from case + disturbances + sim_params."
        ),
    )
    run_id: str | None = Field(
        None,
        description=(
            "Run id of the most recent TDS run. Surfaced in the manifest "
            "for cross-referencing with run-history exports."
        ),
    )
    layout: SidecarLayout | None = Field(
        None,
        description=(
            "The diagram's layout as the client shows it, written to the "
            "bundle as ``layout.json`` so an import opens with the same "
            "picture. ``null`` uses the layout saved beside the case file; "
            "with neither, the bundle holds no ``layout.json``. One over the "
            "cap ``PUT /workspace/layout`` holds a layout to is refused (413)."
        ),
    )


# ---- helpers ---------------------------------------------------------------


def _manager(request: Request) -> SessionManager:
    mgr = getattr(request.app.state, "session_manager", None)
    if mgr is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="session manager is not configured",
        )
    assert isinstance(mgr, SessionManager)
    return mgr


def _refuse_layout_over_the_cap(layout: SidecarLayout | None) -> None:
    """Answer 413 to a ``layout`` over the cap ``PUT /workspace/layout`` holds one to.

    A snapshot or a bundle that took a larger one would hold a layout no
    restore and no import could put back beside a case.
    """
    if layout is None:
        return
    try:
        check_layout_size(layout)
    except LayoutTooLargeError as exc:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=str(exc),
        ) from exc


_LAYOUT_OVER_THE_CAP: dict[str, Any] = {
    "model": ProblemDetails,
    "description": (
        f"``layout`` is over the {MAX_LAYOUT_BYTES // (1024 * 1024)} MiB cap "
        "``PUT /workspace/layout`` holds a layout to, measured as the server "
        "stores it (compact JSON with every field written out)."
    ),
}


def _to_http_error(exc: WorkerError) -> HTTPException:
    """Bundle-export adapter over the shared ``map_worker_error`` (Unit 4b).

    The shared mapper owns the canonical category→status table, recovery, and the
    body shape. The bundle-export route carries one documented per-route delta
    (audit #6): a wide 422 bucket — ``ElementValidationError`` / ``CaseLoadError``
    (both canonical 422) PLUS the bare ``AndesAppError`` category, which is NOT in
    the shared table (it would 500) and is **overridden to 422** here — all with the
    "roundtrip-capable case (reload to recover)" hint appended. ``no-case-loaded``
    → 409 and everything else → 500 come straight from the shared mapper.
    """
    if exc.category in {
        "ElementValidationError",
        "CaseLoadError",
        "UnsupportedModelsError",
        "AndesAppError",
    }:
        exc.detail = (
            f"{exc.detail} — bundle export needs a roundtrip-capable case "
            "(reload to recover)."
        )
        if exc.category == "AndesAppError":
            # Audit #6 override: the bare ``AndesAppError`` category is unmapped in
            # the shared table (a deliberate 500 default + log). Build the 422 body
            # directly so the legitimate export-failure path neither 500s nor emits
            # the shared mapper's "unmapped category" error log. ``AndesAppError``'s
            # ``recovery_kind`` is the base ``None`` → no CTA, matching the original.
            return HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail={"detail": exc.detail, "recovery": None},
            )
        # ElementValidationError / CaseLoadError already resolve to 422 in the
        # shared table; route through it to pick up their per-class recovery.
        return map_worker_error(exc)
    return map_worker_error(exc)


# ---- routes ---------------------------------------------------------------


@router.post(
    "/sessions/{session_id}/bundle/export",
    openapi_extra={"x-tensa-gui-location": "bundle-dialog"},
    operation_id="exportBundle",
    summary="Export a reproducibility bundle (.zip) for the current session.",
    response_class=Response,
    responses={
        200: {
            "content": {"application/zip": {}},
            "description": (
                "Bundle stream. Body is a ``.zip`` containing case + "
                "disturbances.json + sim_params.json + results.csv + "
                "layout.json + manifest.json (each optional except case + "
                "manifest). Snapshots are NOT included."
            ),
        },
        404: {"model": ProblemDetails, "description": "Session not found or already closed."},
        409: {
            "model": ProblemDetails,
            "description": "No case has been loaded into this session yet.",
        },
        413: _LAYOUT_OVER_THE_CAP,
        422: {
            "model": ProblemDetails,
            "description": (
                "The substrate could not produce a canonical xlsx export "
                "for the dirty case (elements ANDES can't roundtrip), or a "
                "case file has a name the importer would refuse (a Windows "
                "device name such as CON, a ':', a leading dot, a trailing "
                "dot or space), or the case has more case files than an "
                "import accepts (16); the message names the file or the count."
            ),
        },
    },
)
async def export_bundle(
    session_id: str,
    body: BundleExportRequest,
    request: Request,
) -> Response:
    """Assemble a reproducibility-bundle ``.zip`` and return it as a stream.

    The substrate gathers the case file (verbatim or canonical xlsx),
    builds the manifest, and zips the lot together with the
    request-body-supplied disturbances / sim_params / results.csv and the
    diagram's layout (the request's, else the one saved beside the case).
    The response is the raw zip bytes with ``Content-Type: application/zip``
    and a ``Content-Disposition`` header that suggests a sensible
    filename.

    Snapshots (dill payloads) are explicitly NOT in the bundle: they're
    version-locked and undermine portability.
    """
    mgr = _manager(request)
    _refuse_layout_over_the_cap(body.layout)

    args: dict[str, Any] = {
        "disturbances": [d.model_dump() for d in body.disturbances],
        "sim_params": body.sim_params.model_dump() if body.sim_params is not None else None,
        "results_csv": body.results_csv,
        "run_id": body.run_id,
        "layout": body.layout.model_dump() if body.layout is not None else None,
    }

    # request_summary drops the (potentially large) ``results_csv`` body and the
    # layout: the activity-panel Retry only needs the user-facing knobs, not
    # the CSV blob or a few thousand coordinates.
    summary = body.model_dump(exclude={"results_csv", "layout"})

    try:
        async with _run_as_job(
            mgr, session_id, "bundle-export", request_summary=summary
        ) as job_id:
            payload = await mgr.invoke(session_id, "export_bundle", args)
    except SessionExpiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except WorkerError as exc:
        raise _to_http_error(exc) from exc

    if not isinstance(payload, (bytes, bytearray)):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=(
                "worker returned a non-bytes payload for export_bundle: "
                f"{type(payload).__name__}"
            ),
        )

    # Suggest a filename — the client's BundleExportDialog overrides it
    # locally before triggering the download, but the header is still
    # the right thing to ship for direct-curl callers. The binary body can't
    # carry a ``job_id`` JSON field, so the mirrored job id rides an
    # ``X-Job-Id`` header (additive; the JobRecord is the source of truth).
    filename = f"andes-bundle-{session_id[:8]}.zip"
    return Response(
        content=bytes(payload),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Job-Id": job_id,
        },
    )


# ---- snapshot endpoints (Unit 7) ------------------------------------------


class SaveSnapshotRequest(BaseModel):
    """Request body for ``POST /sessions/{id}/snapshot``."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(
        ...,
        description=(
            "Snapshot name. 1-64 chars of [A-Za-z0-9._-] starting with "
            "an alphanumeric, not ending in a dot, and not a Windows "
            "device name (CON, NUL, COM1, ...). Names are unique per "
            "case; collisions return 409 unless ``force=true``."
        ),
    )
    force: bool = Field(
        False,
        description=(
            "When True, overwrite any existing snapshot under the same "
            "name. Default False rejects collisions with 409 so the UI "
            "can prompt the user."
        ),
    )
    include_dill: bool = Field(
        False,
        description=(
            "When True, also write the full System state as a dill blob "
            "(``andes.utils.snapshot.save_ss``) beside the metadata, so a "
            "later restore can opt in to ``use_dill_optimization``. Costs a "
            "couple of seconds and 2-3 MB per save, and the blob only loads "
            "on the same ANDES major.minor. A snapshot saved after the power "
            "flow but before the TDS was initialised on a case with dynamic "
            "models cannot be loaded by ANDES 2.0; its restore falls back to "
            "replay. Default False writes the metadata only."
        ),
    )
    layout: SidecarLayout | None = Field(
        None,
        description=(
            "The diagram's layout as the client shows it. It is kept in the "
            "snapshot and put back beside the case when the snapshot is "
            "restored. ``null`` keeps the layout saved beside the case file, "
            "if there is one. One over the cap ``PUT /workspace/layout`` holds "
            "a layout to is refused (413)."
        ),
    )


class SnapshotMetadataModel(BaseModel):
    """Sidecar JSON metadata shape echoed in save/restore/list responses."""

    model_config = ConfigDict(extra="allow")

    andes_version: str = Field(
        ..., description="ANDES version that produced the snapshot."
    )
    tensa_version: str = Field(
        ..., description="tensa version that produced the snapshot."
    )
    engine: str = Field(
        "andes",
        description=(
            "Engine that saved the snapshot. ``andes`` for a snapshot "
            "saved before the stamp existed."
        ),
    )
    case_filename: str | None = Field(
        ..., description="Workspace-relative case filename loaded when the snapshot was saved."
    )
    case_sha256: str | None = Field(
        ..., description="SHA-256 of the case file at save time (drift detection on restore)."
    )
    disturbance_log: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Disturbance specs active at save time; replayed on the fallback restore path.",
    )
    saved_at: str = Field(..., description="ISO-8601 UTC timestamp of the save.")
    has_pflow: bool = Field(
        ..., description="Whether a converged power flow existed at save time."
    )
    has_tds: bool = Field(
        ..., description="Whether a TDS run had completed at save time."
    )
    has_layout: bool = Field(
        False,
        description=(
            "Whether the snapshot holds the diagram's layout. The layout "
            "itself is left out of this echo; a restore returns it."
        ),
    )


class SaveSnapshotResponse(BaseModel):
    """Response body for ``POST /sessions/{id}/snapshot``."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., description="Snapshot name as saved (unique per session workspace).")
    metadata: SnapshotMetadataModel = Field(
        ..., description="Sidecar metadata written alongside the snapshot."
    )
    dill_bytes: int = Field(
        ...,
        description=(
            "Size of the dill blob on disk, in bytes. 0 when the snapshot "
            "was saved without one (``include_dill=false``)."
        ),
    )
    metadata_bytes: int = Field(
        ..., description="Size of the sidecar JSON on disk, in bytes."
    )
    job_id: str | None = Field(
        default=None,
        description=(
            "Job-registry id mirroring the snapshot-save routine (kind "
            "``snapshot-save``). ``null`` on legacy responses."
        ),
    )


class RestoreSnapshotRequest(BaseModel):
    """Request body for ``POST /sessions/{id}/snapshot/restore``."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., description="Snapshot name to restore.")
    use_dill_optimization: bool = Field(
        False,
        description=(
            "Default False restores by reloading the case, re-adding the "
            "recorded disturbances, and re-running setup and the power flow, "
            "which works on any ANDES version. When True, try the dill blob "
            "first (``andes.utils.snapshot.load_ss``) and skip all of that. "
            "Falls back to the replay path on ANDES version mismatch, a "
            "missing dill blob (the snapshot was saved without "
            "``include_dill``), or a load failure; the response's "
            "``fallback_reason`` carries the explanation."
        ),
    )


class RestoreSnapshotResponse(BaseModel):
    """Response body for ``POST /sessions/{id}/snapshot/restore``."""

    model_config = ConfigDict(extra="forbid")

    used_dill: bool = Field(
        ...,
        description=(
            "True when the dill optimisation succeeded. False means the "
            "replay+PF path was taken (the default, or a fallback when "
            "``use_dill_optimization`` was requested)."
        ),
    )
    fallback_reason: str | None = Field(
        None,
        description=(
            "Human-readable explanation when ``used_dill=False`` despite "
            "``use_dill_optimization=True``. Surfaced inline in the load "
            "dialog so the user understands why a fallback fired."
        ),
    )
    disturbances_replayed: int = Field(
        ...,
        description=(
            "Count of disturbance specs from the snapshot metadata that the "
            "restored System carries (re-applied on the replay path, already "
            "inside the dill blob on the dill path)."
        ),
    )
    metadata: SnapshotMetadataModel = Field(
        ..., description="Sidecar metadata of the restored snapshot."
    )
    layout: SidecarLayout | None = Field(
        None,
        description=(
            "The diagram's layout the snapshot held, in the current schema "
            "version, or ``null`` when it held none. For a case loaded from "
            "a file the server has already written it beside that file, "
            "replacing the layout that was there; a system built from "
            "scratch has no file, so the layout is only returned here."
        ),
    )
    job_id: str | None = Field(
        default=None,
        description=(
            "Job-registry id mirroring the snapshot-restore routine (kind "
            "``snapshot-restore``). Recorded in the manager-wide "
            "global registry so it survives the session being "
            "replaced, yet still surfaces via "
            "``GET /sessions/{id}/jobs/{job_id}``. ``null`` on legacy responses."
        ),
    )


class SnapshotListEntry(BaseModel):
    """One entry in the ``GET /sessions/{id}/snapshots`` response."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., description="Snapshot name.")
    saved_at: str = Field(..., description="ISO-8601 UTC timestamp of the save.")
    has_pflow: bool = Field(
        ..., description="Whether a converged power flow existed at save time."
    )
    has_tds: bool = Field(
        ..., description="Whether a TDS run had completed at save time."
    )
    has_dill: bool = Field(
        ...,
        description=(
            "Whether the optional dill blob is present on disk. False for a "
            "snapshot saved without ``include_dill`` or when only the "
            "sidecar JSON survives (e.g., manual half-delete); the "
            "snapshot is still restorable via the replay path."
        ),
    )
    andes_version: str = Field(
        ..., description="ANDES version that produced the snapshot."
    )
    engine: str = Field(
        "andes",
        description=(
            "Engine that saved the snapshot. ``andes`` for a snapshot saved "
            "before the stamp existed. The UI marks a foreign one before a "
            "restore is attempted."
        ),
    )
    disturbance_count: int = Field(
        ..., description="Number of disturbance specs recorded in the snapshot metadata."
    )


class ListSnapshotsResponse(BaseModel):
    """Response body for ``GET /sessions/{id}/snapshots``."""

    model_config = ConfigDict(extra="forbid")

    snapshots: list[SnapshotListEntry] = Field(
        default_factory=list,
        description="Saved snapshots for this session's case, newest first.",
    )


def _map_snapshot_error(exc: WorkerError) -> HTTPException:
    """Translate snapshot-specific worker error categories into HTTP responses.

    - ``SnapshotNotFoundError`` → 404 (snapshot doesn't exist).
    - ``SnapshotCollisionError`` → 409 (name already taken).
    - ``SnapshotEngineMismatchError`` → 409 (the snapshot belongs to another
      engine; the detail points at opening the case file under the engine
      that saved it).
    - ``SnapshotMetadataError`` / ``SnapshotVersionMismatchError`` /
      ``SetupFailedError`` → 422 (corrupt metadata, version mismatch on
      forced dill load, save-time failure inside ANDES).
    - ``no-case-loaded`` → 409 (snapshot ops scope to a loaded case).
    - ``EngineUnsupportedError`` and ``EngineUnavailableError`` → what the shared
      mapper answers (409): the session's engine has no snapshots.
    - Anything else → 500.
    """
    if exc.category in {"EngineUnsupportedError", "EngineUnavailableError"}:
        return map_worker_error(exc)
    if exc.category == "SnapshotEngineMismatchError":
        return HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=exc.detail,
        )
    if exc.category == "SnapshotNotFoundError":
        return HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=exc.detail,
        )
    if exc.category == "SnapshotCollisionError":
        return HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"{exc.detail} — re-issue with ``force=true`` to "
                "overwrite, or pick a different name."
            ),
        )
    if exc.category in {
        "SnapshotMetadataError",
        "SnapshotVersionMismatchError",
        "SetupFailedError",
        "DisturbanceValidationError",
    }:
        return HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=exc.detail,
        )
    if exc.category == "no-case-loaded":
        return HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=exc.detail,
        )
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail=f"{exc.category}: {exc.detail}",
    )


@router.post(
    "/sessions/{session_id}/snapshot",
    openapi_extra={"x-tensa-gui-location": "snapshot-dialog"},
    operation_id="saveSnapshot",
    summary="Save the current operating point as a named snapshot.",
    response_model=SaveSnapshotResponse,
    responses={
        404: {"model": ProblemDetails, "description": "Session not found or already closed."},
        409: {
            "model": ProblemDetails,
            "description": (
                "Snapshot name collision (re-issue with ``force=true``) "
                "OR no case loaded yet."
            ),
        },
        413: _LAYOUT_OVER_THE_CAP,
        422: {
            "model": ProblemDetails,
            "description": "Invalid snapshot name or save-time failure inside ANDES.",
        },
    },
)
async def save_snapshot(
    session_id: str,
    body: SaveSnapshotRequest,
    request: Request,
) -> SaveSnapshotResponse:
    """Save snapshot endpoint.

    Writes sidecar JSON metadata under
    ``<workspace>/snapshots/<case_basename>/<name>.json`` and, when
    ``include_dill`` is true, ANDES's ``andes.utils.snapshot.save_ss`` blob
    beside it as ``<name>.dill``. The metadata holds the diagram's layout,
    so a restore brings the placement back with the operating point.
    """
    mgr = _manager(request)
    _refuse_layout_over_the_cap(body.layout)
    try:
        # The job's summary is what a Retry repeats; the layout is not a knob.
        async with _run_as_job(
            mgr,
            session_id,
            "snapshot-save",
            request_summary=body.model_dump(exclude={"layout"}),
        ) as job_id:
            payload = await mgr.invoke(
                session_id,
                "save_snapshot",
                {
                    "name": body.name,
                    "force": body.force,
                    "include_dill": body.include_dill,
                    "layout": body.layout.model_dump() if body.layout is not None else None,
                },
                timeout=60.0,
            )
    except SessionExpiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except WorkerError as exc:
        raise _map_snapshot_error(exc) from exc

    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=(
                "worker returned a non-dict payload for save_snapshot: "
                f"{type(payload).__name__}"
            ),
        )
    return SaveSnapshotResponse(**payload, job_id=job_id)


@router.post(
    "/sessions/{session_id}/snapshot/restore",
    openapi_extra={"x-tensa-gui-location": "snapshot-dialog"},
    operation_id="restoreSnapshot",
    summary="Restore a previously-saved snapshot onto the session.",
    response_model=RestoreSnapshotResponse,
    responses={
        404: {"model": ProblemDetails, "description": "Session or snapshot not found."},
        409: {
            "model": ProblemDetails,
            "description": (
                "No case loaded — restore needs a case to scope the "
                "snapshot directory. OR the snapshot was written by another "
                "engine (the detail points at opening the case file under "
                "the engine that saved it)."
            ),
        },
        422: {
            "model": ProblemDetails,
            "description": (
                "Invalid snapshot name OR corrupt metadata OR version "
                "mismatch on forced dill restore."
            ),
        },
    },
)
async def restore_snapshot(
    session_id: str,
    body: RestoreSnapshotRequest,
    request: Request,
) -> RestoreSnapshotResponse:
    """Restore snapshot endpoint.

    By default reloads the case, replays the snapshot's
    ``disturbance_log`` from the sidecar JSON, and re-runs ``setup`` +
    ``PFlow.run``. With ``use_dill_optimization`` it first tries to
    substitute the dill-loaded System (when the snapshot has a blob and
    the ANDES version matches) and falls back to the replay otherwise.
    The diagram's layout the snapshot holds is put back beside the case
    file and returned.
    """
    mgr = _manager(request)
    try:
        # Session-MUTATING (KTD-20): restore replaces the session's System, so
        # the record lives in the manager-wide global registry to survive it.
        async with _run_as_job(
            mgr,
            session_id,
            "snapshot-restore",
            request_summary=body.model_dump(),
            use_global_registry=True,
        ) as job_id:
            payload = await mgr.invoke(
                session_id,
                "restore_snapshot",
                {
                    "name": body.name,
                    "use_dill_optimization": body.use_dill_optimization,
                },
                timeout=120.0,
            )
    except SessionExpiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except WorkerError as exc:
        raise _map_snapshot_error(exc) from exc

    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=(
                "worker returned a non-dict payload for restore_snapshot: "
                f"{type(payload).__name__}"
            ),
        )
    return RestoreSnapshotResponse(**payload, job_id=job_id)


@router.get(
    "/sessions/{session_id}/snapshots",
    openapi_extra={"x-tensa-gui-location": "snapshot-dialog"},
    operation_id="listSnapshots",
    summary="List snapshots saved against the current case.",
    response_model=ListSnapshotsResponse,
    responses={
        404: {"model": ProblemDetails, "description": "Session not found or already closed."},
    },
)
async def list_snapshots(
    session_id: str,
    request: Request,
) -> ListSnapshotsResponse:
    """List snapshots for the current case.

    Empty list (200, ``{"snapshots": []}``) when no case is loaded, no
    snapshots have been saved, or the workspace lacks a snapshots
    directory. The route does NOT 404 on "no case loaded" — the UI's
    "Load snapshot…" menu wants to render an empty state cleanly.
    """
    mgr = _manager(request)
    try:
        payload = await mgr.invoke(session_id, "list_snapshots", {})
    except SessionExpiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except WorkerError as exc:
        raise _map_snapshot_error(exc) from exc

    if not isinstance(payload, list):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=(
                "worker returned a non-list payload for list_snapshots: "
                f"{type(payload).__name__}"
            ),
        )
    return ListSnapshotsResponse(
        snapshots=[SnapshotListEntry(**e) for e in payload if isinstance(e, dict)]
    )


@router.delete(
    "/sessions/{session_id}/snapshot/{name}",
    openapi_extra={"x-tensa-gui-location": "snapshot-dialog"},
    operation_id="deleteSnapshot",
    summary="Delete a snapshot by name.",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        404: {"model": ProblemDetails, "description": "Session or snapshot not found."},
        409: {
            "model": ProblemDetails,
            "description": "No case loaded — delete needs a case to scope the snapshot directory.",
        },
        422: {
            "model": ProblemDetails,
            "description": "Invalid snapshot name.",
        },
    },
)
async def delete_snapshot(
    session_id: str,
    name: str,
    request: Request,
) -> Response:
    """Delete snapshot endpoint."""
    mgr = _manager(request)
    try:
        async with _run_as_job(
            mgr, session_id, "snapshot-delete", request_summary={"name": name}
        ) as job_id:
            await mgr.invoke(session_id, "delete_snapshot", {"name": name})
    except SessionExpiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except WorkerError as exc:
        raise _map_snapshot_error(exc) from exc
    # 204 has no JSON body; the mirrored job id rides an ``X-Job-Id`` header.
    return Response(
        status_code=status.HTTP_204_NO_CONTENT,
        headers={"X-Job-Id": job_id},
    )
