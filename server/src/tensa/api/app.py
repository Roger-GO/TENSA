"""FastAPI application factory.

Middleware ordering is load-bearing — the Host/Origin check is pure ASGI
(not BaseHTTPMiddleware), so it applies uniformly to HTTP and
WebSocket-upgrade scopes. The execution order (outermost → innermost) is:

    1. Request log (one ``DEBUG`` line per request, outside everything else so
       the requests the next steps turn away are in it too)
    2. Security headers (stamps every HTTP response, so the 400 that step 3
       sends carries them too)
    3. Host/Origin check (rejects bad-host before any FastAPI code runs)
    4. CORS (FastAPI's middleware — allows preflights and validates origins)
    5. GZip (compresses a response only when the client sent
       ``Accept-Encoding: gzip``; it sits inside CORS so a rejected preflight is
       never compressed, and outside the router so every route, the error
       envelopes and the SPA files share it)
    6. FastAPI router

There is no authentication: the server is a local-first tool that binds to
loopback by default. uvicorn's own access log is disabled at startup; the request
log in step 1 stands in for it, and only writes anything under ``--log-level debug``.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.gzip import GZipMiddleware
from starlette.responses import JSONResponse, Response
from starlette.types import Scope

from tensa import __version__
from tensa.api.error_mapping import recovery_for
from tensa.api.request_log import make_request_log_middleware
from tensa.api.routes.analyses import router as analyses_router
from tensa.api.routes.bundle import router as bundle_import_router
from tensa.api.routes.case_document import router as case_document_router
from tensa.api.routes.cases import router as cases_router
from tensa.api.routes.clone import router as clone_router
from tensa.api.routes.compare import router as compare_router
from tensa.api.routes.comtrade import router as comtrade_router
from tensa.api.routes.cpf import router as cpf_router
from tensa.api.routes.dispatch import router as dispatch_router
from tensa.api.routes.disturbances import router as disturbances_router
from tensa.api.routes.eig import router as eig_router
from tensa.api.routes.elements import router as elements_router
from tensa.api.routes.engines import router as engines_router
from tensa.api.routes.examples import router as examples_router
from tensa.api.routes.exports import router as exports_router
from tensa.api.routes.external_results import router as external_results_router
from tensa.api.routes.fidelity import router as fidelity_router
from tensa.api.routes.fill import router as fill_router
from tensa.api.routes.health import router as health_router
from tensa.api.routes.jobs import router as jobs_router
from tensa.api.routes.keys import router as keys_router
from tensa.api.routes.messages import router as messages_router
from tensa.api.routes.metrics import router as metrics_router
from tensa.api.routes.models import router as models_router
from tensa.api.routes.network_matrix import router as network_matrix_router
from tensa.api.routes.pflow import router as pflow_router
from tensa.api.routes.pmu import router as pmu_router
from tensa.api.routes.profiles import router as profiles_router
from tensa.api.routes.reports import router as reports_router
from tensa.api.routes.results_doc import router as results_doc_router
from tensa.api.routes.se import router as se_router
from tensa.api.routes.sessions import router as sessions_router
from tensa.api.routes.sim import router as sim_router
from tensa.api.routes.snapshot import router as snapshot_router
from tensa.api.routes.studies import router as studies_router
from tensa.api.routes.sweep import router as sweep_router
from tensa.api.routes.tds import router as tds_router
from tensa.api.routes.uc import router as uc_router
from tensa.api.routes.version import router as version_router
from tensa.api.routes.workspace import router as workspace_router
from tensa.api.routes.ws import router as ws_router
from tensa.api.routes.ybus import router as ybus_router
from tensa.api.schemas import JobRecordSchema, ProblemDetails
from tensa.core.errors import SessionBusyError, WorkerDiedError
from tensa.core.session import SessionManager, SweepInProgressError
from tensa.security.middleware import (
    make_host_origin_middleware,
    make_security_headers_middleware,
)

log = logging.getLogger(__name__)


# Vite names every file under ``assets/`` after a hash of its contents, so one
# URL always means the same bytes and a browser can keep it for good. Everything
# else in the bundle (``index.html``, which names the current hashes, and the
# unhashed icons) has to be revalidated on each load, or a browser would keep
# opening last release's page against files the new server no longer has.
_HASHED_ASSET_PREFIX = "assets/"
_IMMUTABLE_CACHE_CONTROL = "public, max-age=31536000, immutable"
_REVALIDATE_CACHE_CONTROL = "no-cache"

# Responses smaller than this are sent as they are: the gzip header and the
# round trip through the compressor cost more than they save.
_GZIP_MINIMUM_SIZE = 1024
# zlib's default. Level 9 (Starlette's default) is markedly slower for a percent
# or two less, and the first load compresses some 750 kB of scripts (the entry
# chunk, the chunk it shares with the lazily loaded parts, React's and the
# panels').
_GZIP_LEVEL = 6


def _url_path(path: str) -> str:
    """``StaticFiles`` hands over an ``os.path.normpath``'d path, which has
    backslashes on Windows; the checks below are written against URL paths."""
    return path.replace("\\", "/")


def _names_a_file(path: str) -> bool:
    """True when the last segment has an extension (``assets/a.js``,
    ``favicon.ico``), as opposed to a client-side route (``case/foo``)."""
    return "." in _url_path(path).rsplit("/", 1)[-1]


def _is_api_path(path: str) -> bool:
    """True for ``api`` and anything under it: the substrate's routers answer
    there, so a path of theirs that reaches the mount is one no route has."""
    url = _url_path(path)
    return url == "api" or url.startswith("api/")


class _SpaStaticFiles(StaticFiles):
    """``StaticFiles`` with SPA-style fallback and cache headers.

    Stock Starlette ``StaticFiles(html=True)`` only serves an ``index.html``
    when the URL points at a real directory; otherwise it returns 404. A
    React/Vite SPA wants the opposite: any unknown path that doesn't have
    a file extension should fall through to ``index.html`` so the
    client-side router can pick up the route on hard reload.

    We override ``get_response`` to catch a 404 on a missing path and
    re-serve ``index.html`` with a 200. A missing path that names a file
    (``assets/old-3f9a.js``, ``favicon.ico``) stays a 404: a page left open
    across an upgrade asks for code-split chunks that no longer exist, and
    answering with the HTML shell would make the browser fail on a MIME type
    instead of on the missing file. The ``/api/*`` namespace lives on
    its own routers (registered before this mount in ``make_app``), so
    the fallback never shadows the substrate API.

    A file under ``assets/`` is served with ``Cache-Control: immutable`` and a
    year of max-age; every other response (``index.html`` and the SPA
    fallback included) with ``no-cache``, which still lets the browser
    revalidate by ETag and get a ``304``.
    """

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            response = await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            # Only 404 from a missing file falls back. 401 / 405 / etc.
            # propagate untouched. The ``api/`` namespace also propagates
            # — an unknown ``/api/<path>`` is a real API miss and must
            # surface as 404, not the SPA HTML.
            if exc.status_code != 404:
                raise
            if _is_api_path(path) or _names_a_file(path):
                raise
            return self._with_cache_control(
                "index.html", await super().get_response("index.html", scope)
            )
        except (FileNotFoundError, PermissionError) as exc:
            # If the SPA bundle directory disappears post-mount (or its
            # permissions change to deny read), Starlette can leak a bare
            # OSError instead of an HTTPException. Re-raise as a 404 so the
            # surrounding fallback logic handles it like any other miss.
            if _is_api_path(path) or _names_a_file(path):
                raise StarletteHTTPException(status_code=404) from exc
            try:
                return self._with_cache_control(
                    "index.html", await super().get_response("index.html", scope)
                )
            except (FileNotFoundError, PermissionError) as inner:
                raise StarletteHTTPException(status_code=404) from inner
        return self._with_cache_control(path, response)

    @staticmethod
    def _with_cache_control(path: str, response: Response) -> Response:
        """Stamp ``response`` for the file ``path`` that produced it."""
        if response.status_code in (200, 206, 304) and _url_path(path).startswith(
            _HASHED_ASSET_PREFIX
        ):
            response.headers["Cache-Control"] = _IMMUTABLE_CACHE_CONTROL
        else:
            response.headers["Cache-Control"] = _REVALIDATE_CACHE_CONTROL
        return response


def _find_spa_dir() -> Path | None:
    """Resolve the SPA bundle directory for the StaticFiles mount.

    Two locations are considered, in order:

    1. ``tensa/static/`` next to the package (wheel-installed location;
       the build hook in ``server/hatch_build.py`` copies ``web/dist/`` here
       at build time).
    2. ``../../web/dist/`` relative to the package (dev mode where the
       source tree is editable-installed alongside ``web/``).

    Returns ``None`` if neither location holds an ``index.html`` — the
    substrate stays usable via ``/api/*`` and ``GET /`` will 404.
    """
    # ``app.py`` is at ``server/src/tensa/api/app.py``. Going up:
    #   parent      → ``server/src/tensa/api/``
    #   parent.parent → ``server/src/tensa/`` (the package root)
    pkg_static = Path(__file__).resolve().parent.parent / "static"
    if (pkg_static / "index.html").is_file():
        return pkg_static
    # Dev mode: ``web/dist/`` sits five levels up from app.py:
    #   api → tensa → src → server → <project root> → web/dist
    dev_dist = (
        Path(__file__).resolve().parent.parent.parent.parent.parent / "web" / "dist"
    )
    if (dev_dist / "index.html").is_file():
        return dev_dist
    return None


def make_app(
    *,
    workspace: Path,
    bind_host: str = "127.0.0.1",
    bind_port: int = 0,
    max_sessions: int = 4,
    idle_timeout_seconds: float = 180.0,
    sweep_workers: int | None = None,
    extra_allowed_hosts: frozenset[str] = frozenset(),
    extra_allowed_origins: frozenset[str] = frozenset(),
    static_override: Path | None = None,
) -> FastAPI:
    """Build the FastAPI app. Caller is responsible for serving it via
    uvicorn (see ``tensa.cli``).

    The workspace is created by the CLI before this is called and passed in.

    ``sweep_workers`` bounds how many worker processes one sensitivity sweep
    spreads its iterations over; ``None`` means ``min(4, usable CPUs)`` and ``1``
    runs every sweep on the session's own worker. The bound is per sweep, so sweeps
    in several sessions at once add up.

    ``static_override`` lets tests pin the SPA directory to a tmp_path with a
    minimal ``index.html``; production callers leave it ``None`` so the
    resolver picks up the wheel-installed or dev-mode bundle.
    """

    @asynccontextmanager
    async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
        mgr = SessionManager(
            max_sessions=max_sessions,
            idle_timeout=idle_timeout_seconds,
            workspace=str(workspace),
            sweep_workers=sweep_workers,
        )
        # ``start`` launches BOTH the idle-session reaper AND the v3.1 Unit 5a
        # job-liveness sweeper (10s; KTD-18). ``shutdown`` cancels both.
        await mgr.start()
        app.state.session_manager = mgr
        app.state.workspace = workspace
        try:
            yield
        finally:
            await mgr.shutdown()

    app = FastAPI(
        title="TENSA API",
        version=__version__,
        description=(
            "HTTP / WebSocket API for the ANDES power-system simulator. "
            "Everything the web UI does goes through this API, so scripts and "
            "LLM agents have full parity. Typical flow: POST /api/sessions → "
            "POST /api/sessions/{id}/case → (optional) POST .../disturbances → "
            "POST .../pflow or .../tds → GET .../operating-point. See llms.txt "
            "in the repository root for a condensed map, and examples/ for "
            "copy-paste clients."
        ),
        lifespan=_lifespan,
    )
    # ``GET /health`` reports the cap beside the live count, and the manager that
    # holds the count is built later, in the lifespan.
    app.state.max_sessions = max_sessions

    # ProblemDetails error envelope (RFC 7807). Wrap any HTTPException raised
    # by routes/dependencies into the schema declared in ``schemas/errors.py`` so the
    # OpenAPI ``responses`` declarations match the wire shape. Registered
    # before the routers so the handler is in place before any route fires.
    app.add_exception_handler(HTTPException, _problem_details_handler)
    app.add_exception_handler(
        RequestValidationError, _request_validation_to_problem_details
    )
    # Unit 18: any session-scoped route that triggers an ``invoke()``
    # while a sweep holds the lock will let ``SweepInProgressError``
    # bubble. Translate to 503 with ``Retry-After: 5`` here so every
    # route inherits the behaviour without per-route boilerplate.
    app.add_exception_handler(
        SweepInProgressError, _sweep_in_progress_to_problem_details
    )
    # v3.1 Unit 4a: a second concurrent invoke on a busy session fails fast
    # with ``SessionBusyError`` (KTD-2). Translate to 409 with a
    # ``wait-for-job`` recovery CTA and the in-flight job as a ``current_job``
    # extra so the activity panel can offer wait/cancel instead of freezing.
    app.add_exception_handler(SessionBusyError, _session_busy_to_problem_details)
    # A session's worker subprocess can die mid-RPC (OOM / unsupported ANDES
    # op). ``SessionManager.invoke`` detects the torn IPC pipe, marks the
    # session dead, and raises ``WorkerDiedError``. Translate to 503 with a
    # ``reload-case`` recovery CTA here so EVERY session-scoped route inherits
    # the structured, recoverable response without per-route catch blocks — the
    # same global-handler convention as ``SessionBusyError`` /
    # ``SweepInProgressError`` above.
    app.add_exception_handler(WorkerDiedError, _worker_died_to_problem_details)

    # Build the allow-lists. Hosts are checked against the request's Host
    # header (which is "127.0.0.1:port" or "localhost:port" by default).
    # Origins are checked against the Origin header on cross-origin browser
    # requests.
    bind_hosts: set[str] = {"127.0.0.1", "localhost"}
    if bind_port:
        bind_hosts.add(f"{bind_host}:{bind_port}")
        bind_hosts.add(f"127.0.0.1:{bind_port}")
        bind_hosts.add(f"localhost:{bind_port}")
    allowed_hosts = frozenset(bind_hosts | extra_allowed_hosts)

    bind_origins = {
        f"http://127.0.0.1:{bind_port}" if bind_port else "http://127.0.0.1",
        f"http://localhost:{bind_port}" if bind_port else "http://localhost",
    }
    allowed_origins = frozenset(bind_origins | extra_allowed_origins)

    # Mount in *reverse* order — Starlette's user_middleware is applied as a
    # stack, with the most-recently-added middleware being innermost.
    # GZip goes first, so it ends up innermost (see the module docstring). It
    # compresses API JSON (topologies, results, and every error envelope) and
    # the SPA's scripts and styles for clients that ask for it, and leaves
    # WebSockets and bodies that already carry a Content-Encoding alone.
    app.add_middleware(
        GZipMiddleware,
        minimum_size=_GZIP_MINIMUM_SIZE,
        compresslevel=_GZIP_LEVEL,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=sorted(allowed_origins),
        allow_credentials=False,  # no cookies; the API is unauthenticated
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type"],
    )

    # Pure-ASGI middleware goes on the outermost layer. We wrap ``app`` itself
    # rather than using ``add_middleware`` because the latter doesn't support
    # callable factories cleanly with our parameters.
    app.add_middleware(
        _PureASGIWrapper,
        wrap=lambda inner: make_host_origin_middleware(
            inner,
            allowed_hosts=allowed_hosts,
            allowed_origins=allowed_origins,
        ),
    )
    # Added after it, so it is outermost and stamps the Host/Origin rejections too.
    app.add_middleware(_PureASGIWrapper, wrap=make_security_headers_middleware)
    # Added last, so it is outermost and also logs the requests the two above reject.
    app.add_middleware(_PureASGIWrapper, wrap=make_request_log_middleware)

    # Routers — all substrate routes are namespaced under ``/api`` so the
    # SPA mount at ``/`` (added below) doesn't shadow them. ``/openapi.json``
    # is registered by FastAPI itself and stays at the root path.
    app.include_router(sessions_router, prefix="/api", tags=["sessions"])
    app.include_router(cases_router, prefix="/api", tags=["cases"])
    app.include_router(ybus_router, prefix="/api", tags=["ybus"])
    app.include_router(network_matrix_router, prefix="/api", tags=["network-matrix"])
    app.include_router(keys_router, prefix="/api", tags=["keys"])
    app.include_router(case_document_router, prefix="/api", tags=["case-document"])
    app.include_router(fidelity_router, prefix="/api", tags=["fidelity"])
    app.include_router(pflow_router, prefix="/api", tags=["pflow"])
    app.include_router(dispatch_router, prefix="/api", tags=["dispatch"])
    app.include_router(uc_router, prefix="/api", tags=["uc"])
    app.include_router(sim_router, prefix="/api", tags=["sim"])
    app.include_router(disturbances_router, prefix="/api", tags=["disturbances"])
    app.include_router(elements_router, prefix="/api", tags=["elements"])
    app.include_router(clone_router, prefix="/api", tags=["clone"])
    app.include_router(tds_router, prefix="/api", tags=["tds"])
    app.include_router(metrics_router, prefix="/api", tags=["tds"])
    app.include_router(results_doc_router, prefix="/api", tags=["results"])
    app.include_router(compare_router, prefix="/api", tags=["results"])
    app.include_router(studies_router, prefix="/api", tags=["results"])
    app.include_router(analyses_router, prefix="/api", tags=["analyses"])
    app.include_router(fill_router, prefix="/api", tags=["analyses"])
    app.include_router(exports_router, prefix="/api", tags=["analyses"])
    app.include_router(external_results_router, prefix="/api", tags=["external-results"])
    app.include_router(comtrade_router, prefix="/api", tags=["tds"])
    app.include_router(workspace_router, prefix="/api", tags=["workspace"])
    app.include_router(examples_router, prefix="/api", tags=["examples"])
    app.include_router(version_router, prefix="/api", tags=["version"])
    app.include_router(models_router, prefix="/api", tags=["models"])
    app.include_router(engines_router, prefix="/api", tags=["engines"])
    app.include_router(health_router, prefix="/api", tags=["health"])
    # Houses both the Unit-3 bundle-export endpoint AND the Unit-7
    # snapshot save / restore / list / delete endpoints. The OpenAPI tag
    # is "snapshot" since that's the broader concept; the bundle export
    # is conceptually a snapshot of session state for sharing.
    app.include_router(snapshot_router, prefix="/api", tags=["snapshot"])
    # Unit 10 — bundle import endpoint (counterpart to the Unit-3
    # export above; lives in its own module since the conflict-
    # resolution surface is substantively different from the export
    # side).
    app.include_router(bundle_import_router, prefix="/api", tags=["bundle"])
    app.include_router(reports_router, prefix="/api", tags=["reports"])
    app.include_router(eig_router, prefix="/api", tags=["eig"])
    app.include_router(cpf_router, prefix="/api", tags=["cpf"])
    app.include_router(se_router, prefix="/api", tags=["se"])
    # Unit 14 — PMU placement (pre-setup add/list/delete) + post-run CSV export.
    app.include_router(pmu_router, prefix="/api", tags=["pmu"])
    # Unit 15 — TimeSeries profile import + assignment (pre-setup
    # upload/add/list/delete).
    app.include_router(profiles_router, prefix="/api", tags=["profiles"])
    # Unit 18 — sensitivity sweep harness (POST + WS progress channel).
    app.include_router(sweep_router, prefix="/api", tags=["sweep"])
    # v3.1 Unit 5a — jobs surface (list / get / cancel + per-session
    # multiplexed WS). The 10s liveness sweeper is owned by SessionManager and
    # started in ``mgr.start()`` / cancelled in ``mgr.shutdown()`` above.
    app.include_router(jobs_router, prefix="/api", tags=["jobs"])
    app.include_router(messages_router, prefix="/api", tags=["messages"])
    app.include_router(ws_router, prefix="/api", tags=["streaming"])

    # SPA mount goes LAST so the ``/api/*`` routers and ``/openapi.json``
    # win the dispatch race. ``html=True`` makes ``GET /`` return
    # ``index.html`` and unknown sub-paths fall back to it (so client-side
    # routes like ``/case/foo`` survive a hard reload).
    spa_dir = static_override if static_override is not None else _find_spa_dir()
    if spa_dir is not None and (spa_dir / "index.html").is_file():
        # parity-reviewed: 2026-05-30 — gui-location: workspace. This mount IS
        # the GUI (it serves the React SPA at /); it has no separate capability
        # to surface, so it is reviewed-as-shell rather than tagged per-route.
        app.mount(
            "/",
            _SpaStaticFiles(directory=str(spa_dir), html=True),
            name="spa",
        )
        log.info("SPA mounted at / from %s", spa_dir)
    else:
        log.warning(
            "No SPA bundle found at tensa/static or ../web/dist; "
            "GET / will 404. Run 'pnpm build' in web/ to populate the bundle, "
            "or install the wheel that ships it."
        )

    return app


def _problem_details_handler(_request: Request, exc: Exception) -> JSONResponse:
    """Wrap ``HTTPException`` into a ``ProblemDetails`` JSON envelope.

    Maps:

    - ``exc.status_code`` → ``status``
    - ``exc.detail`` (str)  → ``detail``
    - ``exc.detail`` (dict) → spread into the body, with ``detail`` and
      ``instance`` fields preserved if present.

    The ``type`` URI defaults to ``about:blank`` per RFC 7807 §4.2.
    """
    if not isinstance(exc, HTTPException):  # pragma: no cover — defensive
        raise exc
    status_code = int(exc.status_code)
    title = _http_reason_phrase(status_code)
    detail_value = exc.detail
    instance: str | None = None
    extra: dict[str, object] = {}
    # ``recovery`` is the typed CTA the shared error mapper (Unit 4a) embeds in
    # a dict-shaped ``detail``. Lift it onto the ProblemDetails field rather
    # than spreading it as an opaque extra so it validates as a
    # ``RecoveryDescriptor`` and matches the OpenAPI shape.
    recovery: object | None = None
    if isinstance(detail_value, dict):
        # Preserve `instance` if the route author embedded one; spread any
        # other fields into the response so callers don't lose context.
        instance = detail_value.get("instance") if isinstance(
            detail_value.get("instance"), str
        ) else None
        if "title" in detail_value and isinstance(detail_value["title"], str):
            title = detail_value["title"]
        detail_str = (
            detail_value["detail"]
            if isinstance(detail_value.get("detail"), str)
            else None
        )
        if "recovery" in detail_value:
            recovery = detail_value["recovery"]
        for k, v in detail_value.items():
            if k in {"detail", "instance", "title", "recovery"}:
                continue
            extra[k] = v
    elif isinstance(detail_value, str):
        detail_str = detail_value
    elif detail_value is None:
        detail_str = None
    else:
        detail_str = str(detail_value)
    body = ProblemDetails(
        type="about:blank",
        title=title,
        status=status_code,
        detail=detail_str,
        instance=instance,
        recovery=recovery,  # type: ignore[arg-type]  # coerced/validated by pydantic
    ).model_dump(mode="json")
    body.update(extra)
    headers = getattr(exc, "headers", None)
    return JSONResponse(status_code=status_code, content=body, headers=headers)


def _sweep_in_progress_to_problem_details(
    _request: Request, exc: Exception
) -> JSONResponse:
    """Translate ``SweepInProgressError`` to ``503 Service Unavailable``.

    Per Unit 18 of the v2.0 plan: while a sweep holds the per-session
    worker lock, every other session-scoped route returns 503 with a
    ``Retry-After`` header (estimated remaining sweep time, conservatively
    5 seconds — the UI polls and refreshes when the sweep completes) and
    a detail string identifying the sweep.
    """
    if not isinstance(exc, SweepInProgressError):  # pragma: no cover
        raise exc
    body = ProblemDetails(
        type="about:blank",
        title="Service Unavailable",
        status=503,
        detail=str(exc),
        instance=None,
        recovery=recovery_for(exc),
    ).model_dump(mode="json")
    body["sweep_id"] = exc.sweep_id
    body["iter_done"] = exc.iter_done
    body["iter_total"] = exc.iter_total
    return JSONResponse(
        status_code=503,
        content=body,
        headers={"Retry-After": "5"},
    )


def _session_busy_to_problem_details(
    _request: Request, exc: Exception
) -> JSONResponse:
    """Translate ``SessionBusyError`` to ``409 Conflict`` (v3.1 Unit 4a).

    A second concurrent ``invoke()`` on a session whose per-session lock is
    already held fails fast with ``SessionBusyError`` (KTD-2). We surface a
    ``wait-for-job`` recovery CTA and attach the in-flight ``JobRecord`` (or
    ``None`` during the race window before the row is inserted, and until
    Unit 5 wires per-route registry population) as a ``current_job`` extra so
    the activity panel can offer wait/cancel instead of freezing the UI.
    """
    if not isinstance(exc, SessionBusyError):  # pragma: no cover
        raise exc
    body = ProblemDetails(
        type="about:blank",
        title="Conflict",
        status=409,
        detail=str(exc),
        instance=None,
        recovery=recovery_for(exc),
    ).model_dump(mode="json")
    # ``current_job`` rides along as an extra (ProblemDetails is extra="allow").
    # Serialize the JobRecord dataclass through JobRecordSchema so the wire
    # shape matches the rest of the jobs API; ``None`` stays null.
    if exc.current_job is not None:
        body["current_job"] = JobRecordSchema.model_validate(
            exc.current_job, from_attributes=True
        ).model_dump(mode="json")
    else:
        body["current_job"] = None
    return JSONResponse(status_code=409, content=body)


def _worker_died_to_problem_details(
    _request: Request, exc: Exception
) -> JSONResponse:
    """Translate ``WorkerDiedError`` to ``503 Service Unavailable``.

    503 (not 409) because the worker is GONE, not a client conflict: the
    condition is transient and recoverable — the case is safe on disk, so the
    UI reloads it (or starts a new session) per the ``reload-case`` recovery
    CTA. The session was already marked dead in ``SessionManager.invoke``, so
    follow-up calls fast-fail as ``SessionExpiredError`` rather than re-bubbling
    here.
    """
    if not isinstance(exc, WorkerDiedError):  # pragma: no cover — defensive
        raise exc
    body = ProblemDetails(
        type="about:blank",
        title="Service Unavailable",
        status=503,
        detail=str(exc),
        instance=None,
        recovery=recovery_for(exc),
    ).model_dump(mode="json")
    return JSONResponse(status_code=503, content=body)


#: The most errors of one request, and characters of one value, that an answer repeats.
_ERRORS_SHOWN = 10
_INPUT_SHOWN = 80


def _error_lines(errors: Sequence[Mapping[str, Any]]) -> list[str]:
    """What is wrong with a request, one sentence for each field at fault."""
    lines = [_error_line(error) for error in errors[:_ERRORS_SHOWN]]
    if len(errors) > _ERRORS_SHOWN:
        lines.append(f"and {len(errors) - _ERRORS_SHOWN} more")
    return lines


def _error_line(error: Mapping[str, Any]) -> str:
    where, *path = error["loc"]
    name = ""
    for part in path:
        name += f"[{part}]" if isinstance(part, int) else f".{part}" if name else str(part)
    if not name:
        name = f"the {where}"
    kind = error["type"]
    if kind == "missing":
        return f"{name} is required"
    if kind == "extra_forbidden":
        return f"{name} is not a field of this request"
    if kind == "json_invalid":
        return f"the body is not JSON ({error.get('ctx', {}).get('error', error['msg'])})"
    text = str(error["msg"]).removeprefix("Value error, ")
    if kind == "value_error":
        return f"{name}: {text}" if path else text
    given = error.get("input")
    if kind in ("model_attributes_type", "dict_type") and isinstance(given, bytes):
        return "the body must be a JSON object, sent with the header Content-Type: application/json"
    shown = repr(given)
    if len(shown) > _INPUT_SHOWN:
        shown = shown[:_INPUT_SHOWN] + "..."
    return f"{name}: {text[:1].lower()}{text[1:]}, got {shown}"


def _request_validation_to_problem_details(
    _request: Request, exc: Exception
) -> JSONResponse:
    """Wrap FastAPI's ``RequestValidationError`` into ``ProblemDetails``.

    The default FastAPI handler emits ``{"detail": [errors]}`` and, on inputs
    containing non-finite floats (e.g., a JSON ``Infinity`` literal), the
    JSON encoder raises ``ValueError``. We write the errors as sentences, so the
    response is always JSON-serializable and says which field to change.
    """
    if not isinstance(exc, RequestValidationError):  # pragma: no cover
        raise exc
    body = ProblemDetails(
        type="about:blank",
        title="Unprocessable Content",
        status=422,
        detail="the request is not valid: " + "; ".join(_error_lines(exc.errors())),
        instance=None,
        # ``RequestValidationError`` carries no ``recovery_kind`` attr, so this
        # resolves to ``None`` today — wire shape is byte-identical with or
        # without the call (``recovery`` defaults to ``None``). Kept for
        # uniformity with the other three handlers per the Unit 4a spec's
        # "use ``recovery_for`` when building EVERY ProblemDetails" rule, so a
        # future "fix-request" CTA has a single consistent attach point.
        recovery=recovery_for(exc),
    ).model_dump(mode="json")
    return JSONResponse(status_code=422, content=body)


def _http_reason_phrase(status_code: int) -> str:
    """Return the canonical reason phrase for an HTTP status code."""
    try:
        from http import HTTPStatus

        return HTTPStatus(status_code).phrase
    except ValueError:
        return "Error"


class _PureASGIWrapper:
    """Adapter that lets us mount a pure-ASGI middleware via FastAPI's
    ``add_middleware`` API, which expects a class. The class instance becomes
    the wrapping ASGI app.
    """

    def __init__(self, app, wrap):  # type: ignore[no-untyped-def]
        self._app = wrap(app)

    async def __call__(self, scope, receive, send):  # type: ignore[no-untyped-def]
        await self._app(scope, receive, send)
