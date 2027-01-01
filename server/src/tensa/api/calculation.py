"""Running an operation of an engine for a route, and its failures as HTTP answers."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request, status

from tensa.api._run_as_job import _run_as_job
from tensa.api.error_mapping import map_worker_error
from tensa.core.errors import EngineUnavailableError, EngineUnsupportedError
from tensa.core.jobs import JobKind
from tensa.core.session import Calculated, SessionExpiredError, SessionManager, WorkerError
from tensa.core.session.side import SideSessionsFullError


def session_manager(request: Request) -> SessionManager:
    """The session manager of the server ``request`` came to."""
    manager = getattr(request.app.state, "session_manager", None)
    if not isinstance(manager, SessionManager):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="session manager is not configured",
        )
    return manager


def engine_problem(exc: EngineUnsupportedError | EngineUnavailableError) -> HTTPException:
    """The 409 of an engine that cannot do what was asked, or cannot run here."""
    detail: dict[str, Any] = {"detail": str(exc), "recovery": None, "engine": exc.engine}
    if isinstance(exc, EngineUnsupportedError):
        detail |= {"category": "engine_unsupported", "engines_with_op": exc.engines_with_op}
    else:
        detail["category"] = "engine_unavailable"
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)


def choose_engine(manager: SessionManager, session_id: str, op: str, engine: str | None) -> str:
    """The engine that is to do ``op``, with what keeps it from that as an HTTP answer."""
    try:
        return manager.engine_of_run(session_id, op, engine)
    except SessionExpiredError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (EngineUnsupportedError, EngineUnavailableError) as exc:
        raise engine_problem(exc) from exc


async def calculate(
    request: Request,
    session_id: str,
    op: str,
    args: dict[str, Any] | None = None,
    *,
    engine: str | None = None,
    leave_out_unsupported: bool = False,
    timeout: float | None = None,
) -> Calculated:
    """``SessionManager.calculate`` for a route: a failure is the HTTP answer it has."""
    manager = session_manager(request)
    name = choose_engine(manager, session_id, op, engine)
    try:
        return await manager.calculate(
            session_id,
            op,
            args,
            engine=name,
            leave_out_unsupported=leave_out_unsupported,
            timeout=timeout,
        )
    except SessionExpiredError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except SideSessionsFullError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    except EngineUnavailableError as exc:
        raise engine_problem(exc) from exc


async def calculate_as_job(
    request: Request,
    session_id: str,
    kind: JobKind,
    op: str,
    args: dict[str, Any] | None = None,
    *,
    summary: dict[str, Any],
    engine: str | None = None,
    leave_out_unsupported: bool = False,
) -> tuple[Calculated, str]:
    """:func:`calculate` as a job of the session, whose record names the engine; and its id."""
    manager = session_manager(request)
    name = choose_engine(manager, session_id, op, engine)
    try:
        async with _run_as_job(
            manager, session_id, kind, request_summary={**summary, "engine": name}
        ) as job_id:
            ran = await calculate(
                request,
                session_id,
                op,
                args,
                engine=name,
                leave_out_unsupported=leave_out_unsupported,
            )
    except SessionExpiredError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except WorkerError as exc:
        raise map_worker_error(exc) from exc
    return ran, job_id


def payload_dict(ran: Calculated, op: str) -> dict[str, Any]:
    """The answer of an op that answers with a dict."""
    if not isinstance(ran.payload, dict):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"worker returned a non-dict payload for {op}: {type(ran.payload).__name__}",
        )
    return ran.payload


__all__ = [
    "calculate",
    "calculate_as_job",
    "choose_engine",
    "engine_problem",
    "payload_dict",
    "session_manager",
]
