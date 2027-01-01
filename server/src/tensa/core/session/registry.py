"""The live sessions: a worker subprocess for each, one request at a time to it, the
idle reaper and the shutdown."""

from __future__ import annotations

import asyncio
import contextlib
import functools
import logging
import os
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from tensa.core.errors import SessionBusyError, WorkerDiedError
from tensa.core.jobs import JobRecord, JobStatus
from tensa.core.messages import NOTICE_LOGGER, MessageLog
from tensa.core.session.base import _Session
from tensa.core.session.buffers import RUN_BUFFER_RETENTION_SECONDS
from tensa.core.session.errors import SweepInProgressError, WorkerError
from tensa.core.session.jobs import JobsMixin
from tensa.core.session_dirs import SESSIONS_DIRNAME, remove_tree, sweep_stale_session_dirs
from tensa.core.worker import worker_main
from tensa.core.worker_spawn import (
    AnswerPipe,
    CommandPipe,
    attach_kill_on_close_job,
    worker_spawn_env,
)
from tensa.engines.ops import READS

log = logging.getLogger("tensa.session")

# Default tick for the idle-reaper background task. Smaller = more responsive
# reaping but more wakeups; larger = laggier reaping. 5 s is a fine balance for
# a default 180 s idle timeout.
IDLE_REAP_TICK = 5.0


#: How long a request waits for the reads before it.
READ_WAIT_SECONDS = 30.0


def _take(sess: _Session, within_run: bool = False) -> bool:
    """Take the session, once the reads that hold it have been answered.

    The page reads the case in several requests of its own whenever it changes, and what
    the user or a script asks for meanwhile is not in conflict with them. False at once
    when something else holds the session, and after ``READ_WAIT_SECONDS``. A run beside the
    process of the case holds it as well (``occupied``), for all but its own requests, which come
    ``within_run``.
    """
    asked = time.monotonic()
    if sess.occupied is not None and not within_run:
        return False
    while not sess.lock.acquire(timeout=0.05):
        waited = time.monotonic() - asked
        # A request that has only just taken the session has not said yet what it is; a
        # stream, which holds it for the whole of a run, never does.
        if waited >= (0.5 if sess.answering is None else READ_WAIT_SECONDS):
            return False
        if sess.answering is not None and sess.answering not in READS:
            return False
    return True


@contextlib.asynccontextmanager
async def _held(sess: _Session) -> AsyncIterator[None]:
    """The session's lock, on the event loop, which goes on with the rest while it waits."""
    while sess.occupied is not None or not sess.lock.acquire(blocking=False):
        await asyncio.sleep(0.02)
    try:
        yield
    finally:
        sess.lock.release()


def _current_inflight_job(sess: _Session) -> JobRecord | None:
    """Return the session's current in-flight job for ``SessionBusyError``.

    Prefers a ``running`` job over a ``pending`` one, and the
    most-recently-updated within each bucket. Returns ``None`` when the
    registry holds no in-flight record — the race window where the lock is
    held but the row has not yet been inserted, and (until Unit 5 wires
    per-route registration) the common case.
    """
    statuses: tuple[JobStatus, ...] = ("running", "pending")
    for status in statuses:
        jobs = sess.job_registry.list_jobs(status=status)
        if jobs:
            return max(jobs, key=lambda job: job.updated_at)
    return None


def _absorb_log(sess: _Session, message: object) -> None:
    """Move what ANDES logged, carried on a worker message as ``log`` (and
    ``log_dropped``), into the session's message log. Any message may carry it:
    a result, an error, a streamed frame.

    Each is marked with the engine that said it. What the process of the case says of its own
    outside a run is TENSA's."""
    if not isinstance(message, dict):
        return
    entries = message.get("log")
    dropped = message.get("log_dropped")
    if entries or dropped:
        sess.messages.extend(
            [
                {"engine": _said_by(sess, entry), **entry}
                for entry in (entries if isinstance(entries, list) else [])
                if isinstance(entry, dict)
            ],
            dropped if isinstance(dropped, int) else 0,
        )


def _said_by(sess: _Session, entry: dict[str, Any]) -> str:
    """The engine an entry of the log of ``sess`` is from, or empty for TENSA."""
    of_the_run = str(entry.get("source", "")).startswith(("run_", "init_"))
    if sess.owner_id is not None or of_the_run or entry.get("logger") != NOTICE_LOGGER:
        return sess.engine
    return ""


def _answers_a_close(sess: _Session, message: object, seq: int) -> bool:
    """Whether ``message`` is the worker's answer to the ``shutdown`` of a close,
    read by the request ``seq`` in place of its own reply.

    A close does not wait for the request a session has in flight: it marks the
    session closed and sends ``shutdown`` at once (``_close_session``). A request
    that found the session open a moment before can then reach the worker after
    the ``shutdown``, and what it reads back is the worker's last word, the answer
    to that (``seq`` -1, no payload). Handed on as the request's own reply it is a
    result of ``None``, which a route fails on with a 500. The caller raises
    ``SessionExpiredError`` for it, as for a request that came after the close. A
    reply with the request's own ``seq`` is its own, closed session or not.
    """
    return sess.closed and isinstance(message, dict) and message.get("seq") != seq


class RegistryMixin(JobsMixin):
    """Spawning, closing and reaping sessions, and the requests to a session's worker
    (``invoke`` for one reply, ``invoke_streaming`` for a stream of them)."""

    if TYPE_CHECKING:
        # ``SideMixin`` has them; one definition each, so the order of the mixins settles nothing.
        async def _close_side_sessions(self, owner_id: str) -> None: ...

        def _close_side_sessions_after_death(self, owner_id: str) -> None: ...

    async def start(self) -> None:
        """Clear abandoned scratch dirs, then start the background reaper +
        job-liveness sweeper tasks. Idempotent."""
        self._loop = asyncio.get_running_loop()
        if not self._scratch_swept:
            self._scratch_swept = True
            await self._sweep_stale_scratch_dirs()
        if self._reaper_task is None or self._reaper_task.done():
            self._reaper_task = asyncio.create_task(
                self._reap_loop(), name="session-reaper"
            )
        if self._liveness_task is None or self._liveness_task.done():
            self._liveness_task = asyncio.create_task(
                self._liveness_loop(), name="job-liveness-sweeper"
            )

    async def _sweep_stale_scratch_dirs(self) -> None:
        """Remove ``<workspace>/.sessions/<id>/`` dirs a killed server left behind.

        Only dirs whose recorded owner process is gone (or, with no marker, that
        have sat untouched for a day) go; a live server sharing the workspace keeps
        its own. Runs before any session exists, so ``keep`` is just a guard.
        Never raises: a failed sweep must not stop the server from starting.
        """
        if self._workspace is None:
            return
        with self._registry_lock:
            keep = set(self._sessions)
        loop = asyncio.get_running_loop()
        try:
            removed = await loop.run_in_executor(
                None,
                functools.partial(sweep_stale_session_dirs, self._workspace, keep=keep),
            )
        except Exception:  # noqa: BLE001 — startup must not fail on housekeeping
            log.warning("could not sweep stale session dirs", exc_info=True)
            return
        if removed:
            log.info(
                "removed %d abandoned session scratch dir(s) from %s",
                len(removed),
                Path(self._workspace) / SESSIONS_DIRNAME,
            )

    async def shutdown(self) -> None:
        """Reap all sessions and stop the reaper task. Safe to call multiple times."""
        self._closed = True
        if self._reaper_task is not None:
            self._reaper_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._reaper_task
            self._reaper_task = None
        if self._liveness_task is not None:
            self._liveness_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._liveness_task
            self._liveness_task = None

        # Cancel any in-flight streaming run tasks so they release their
        # per-session locks and the worker subprocesses can be torn down.
        run_tasks = list(self._run_tasks.values())
        for task in run_tasks:
            task.cancel()
        for task in run_tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        self._run_tasks.clear()
        self._runs.clear()

        # Unit 18: same teardown for sweeps. Cancel the background
        # tasks, await them, then drop the buffers.
        sweep_tasks = list(self._sweep_tasks.values())
        for task in sweep_tasks:
            task.cancel()
        for task in sweep_tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        self._sweep_tasks.clear()
        self._sweeps.clear()

        # Take the sessions out of the registry, as ``close_session`` does. A reaped
        # session left in it would keep its worker handle and its abort Event (five
        # POSIX semaphores) alive for as long as the manager is, which can be long
        # after the shutdown when something else still points at the manager.
        with self._registry_lock:
            sessions = list(self._sessions.values())
            self._sessions.clear()
        # All at once: a worker in the middle of a run is given two seconds before
        # it is terminated, and a server asked to stop cannot spend that once for
        # every session. A close that fails does not keep the others from theirs.
        results = await asyncio.gather(
            *(self._close_session(sess, reason="shutdown") for sess in sessions),
            return_exceptions=True,
        )
        for sess, result in zip(sessions, results, strict=True):
            if isinstance(result, BaseException):
                log.warning(
                    "could not close session %s at shutdown: %r",
                    sess.session_id,
                    result,
                )

    async def create_session(self) -> str:
        """Spawn the worker that holds the case of a new session. Returns the session_id.

        A session has no engine: what runs on its case is said by each request
        (:meth:`~tensa.core.session.calculate.CalculateMixin.calculate`). Raises ``RuntimeError`` if at the ``max_sessions`` cap (the API layer
        translates this to HTTP 429).
        """
        self._loop = asyncio.get_running_loop()
        with self._registry_lock:
            home_count = sum(
                1 for sess in self._sessions.values() if sess.owner_id is None
            )
            if home_count >= self._max_sessions:
                raise RuntimeError(
                    f"max_sessions cap reached ({self._max_sessions} active)"
                )
            session_id = uuid.uuid4().hex
        sess = self._spawn_session(session_id, "andes")
        with self._registry_lock:
            self._sessions[session_id] = sess
        return session_id

    def _spawn_session(self, session_id: str, engine: str) -> _Session:
        """Spawn and wire one worker for a session or a side session."""
        # Allocate the IPC primitives outside the lock — Pipe creation can be
        # slow on macOS. ``duplex=True`` so each end can both read and write;
        # we still use ctrl for parent→worker commands and data for
        # worker→parent responses by convention, but this keeps the ends
        # symmetrical and avoids accidental direction bugs.
        parent_ctrl, child_ctrl = self._spawn_ctx.Pipe(duplex=True)
        parent_data, child_data = self._spawn_ctx.Pipe(duplex=True)
        abort_event = self._spawn_ctx.Event()

        process = self._spawn_ctx.Process(
            target=worker_main,
            args=(
                child_ctrl,
                child_data,
                abort_event,
                self._workspace,
                session_id,
                os.getpid(),
                engine,
            ),
            name=f"{engine}-worker-{session_id[:8]}",
            daemon=False,
        )
        # The thread caps must be in the environment before the child loads numpy.
        with worker_spawn_env():
            process.start()
        # Windows only: tie the worker's life to the server's. No-op elsewhere.
        if process.pid is not None:
            attach_kill_on_close_job(process.pid)

        # Close the child ends in the parent — the parent only writes to ``parent_ctrl``
        # and reads from ``parent_data``.
        child_ctrl.close()
        child_data.close()

        answers = AnswerPipe(parent_data, process)
        return _Session(
            session_id=session_id,
            process=process,
            ctrl=CommandPipe(parent_ctrl, answers),
            data=answers,
            abort_event=abort_event,
            engine=engine,
        )

    async def close_session(self, session_id: str) -> None:
        """Cleanly terminate a session. Idempotent — closing an unknown
        session is a no-op."""
        with self._registry_lock:
            sess = self._sessions.pop(session_id, None)
        if sess is None:
            return
        await self._close_session(sess, reason="user-requested")

    async def _close_session(self, sess: _Session, *, reason: str) -> None:
        if sess.closed:
            return
        # Finish the side workers before the session becomes observably closed. In
        # particular, the reaper keeps the session registered until this returns, so
        # a caller that sees it reaped can also rely on every side process having
        # ended.
        if sess.owner_id is None:
            await self._close_side_sessions(sess.session_id)
        sess.closed = True
        # Wake any /jobs/events subscribers parked on ``consumer.get()`` with a
        # terminal sentinel so their generator unblocks and the WS closes,
        # instead of leaking a half-open socket + parked task across reaps.
        for queue in list(sess.job_event_subscribers):
            with contextlib.suppress(asyncio.QueueFull):
                queue.put_nowait({"__closed__": True})
        # Best-effort graceful shutdown
        with contextlib.suppress(BrokenPipeError, OSError):
            sess.ctrl.send({"op": "shutdown", "args": {}, "seq": -1})

        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, sess.process.join, 2.0)
        if sess.process.is_alive():
            sess.process.terminate()
            await loop.run_in_executor(None, sess.process.join, 2.0)
            if sess.process.is_alive():
                sess.process.kill()
                await loop.run_in_executor(None, sess.process.join, None)

        for conn in (sess.ctrl, sess.data):
            with contextlib.suppress(OSError):
                conn.close()

        # Delete the session's scratch dir
        # ``<workspace>/.sessions/<session_id>/`` on reap. Its files live
        # on the parent-visible filesystem, so cleanup does not require the
        # (now-dead) worker. Best-effort — a missing dir is fine.
        self._remove_scratch(sess.session_id)

    def _remove_scratch(self, session_id: str) -> None:
        """Remove the session's scratch dir, if any."""
        if self._workspace is None:
            return
        scratch = Path(self._workspace) / SESSIONS_DIRNAME / session_id
        if scratch.exists():
            with contextlib.suppress(OSError):
                remove_tree(scratch)

    def _raise_worker_died(
        self, sess: _Session, exc: BaseException
    ) -> WorkerDiedError:
        """Mark a session dead after its worker crashed mid-RPC, then return the
        :class:`WorkerDiedError` to raise.

        Runs on the executor thread inside ``_rpc`` (the session ``RLock`` is
        held), so it only touches thread-safe state: flips ``closed`` + stamps
        ``death_reason``, drops the session from the registry so follow-up
        ``invoke`` calls fast-fail, and best-effort terminates the worker process
        + closes the pipes. It deliberately does NOT call the async
        ``_close_session`` (no event loop here); the idle reaper / shutdown path
        tolerates an already-dead, already-popped session.
        """
        err = WorkerDiedError()
        closed_on_purpose = sess.closed
        sess.closed = True
        sess.death_reason = err.detail
        if closed_on_purpose:
            # A close does not wait for the request in flight (a server asked to
            # stop ends every session this way): the worker was ended, it did not
            # crash, and a warning for each would read as one.
            log.info(
                "session %s was closed while a request waited for its worker",
                sess.session_id,
            )
        else:
            log.warning(
                "session %s worker died mid-RPC (%s: %s); marking session dead",
                sess.session_id,
                type(exc).__name__,
                exc,
            )
        # Drop from the registry so subsequent invoke() calls fast-fail with the
        # death-reason SessionExpiredError rather than racing on the dead pipe.
        with self._registry_lock:
            self._sessions.pop(sess.session_id, None)
        # Best-effort process teardown — the worker is presumed gone, but if it
        # is a zombie/half-dead, terminate then kill so no orphan lingers.
        proc = sess.process
        if proc is not None:
            with contextlib.suppress(Exception):
                if proc.is_alive():
                    proc.terminate()
                    proc.join(timeout=1.0)
                    if proc.is_alive():
                        proc.kill()
        for conn in (sess.ctrl, sess.data):
            with contextlib.suppress(Exception):
                conn.close()
        # Clean up the session's scratch dir (mirrors _close_session).
        self._remove_scratch(sess.session_id)
        if sess.owner_id is None:
            self._close_side_sessions_after_death(sess.session_id)
        return err

    def _stamp_home_activity(self, sess: _Session) -> None:
        """Count work in a side session as activity of the session it is of."""
        if sess.owner_id is None:
            return
        with self._registry_lock:
            owner = self._sessions.get(sess.owner_id)
        if owner is not None and not owner.closed:
            owner.last_active = time.monotonic()

    async def invoke(
        self,
        session_id: str,
        op: str,
        args: dict[str, Any] | None = None,
        *,
        timeout: float | None = None,
        bypass_sweep_gate: bool = False,
        bypass_session_gate: bool = False,
        within_run: bool = False,
    ) -> Any:
        """Send an op to the session's worker and await the response.

        At most one in-flight invocation per session at a time (per-session
        ``RLock``). A second concurrent request waits for a read (``READS`` of
        ``engines/ops.py``) and fails fast behind any other op.
        Raises:

        - ``SessionExpiredError`` if the session was reaped or never existed, or
          was closed while this request was on its way to the worker.
        - ``SweepInProgressError`` if a sweep is holding the session lock
          (Unit 18). Skip this check by passing ``bypass_sweep_gate=True``
          — only the sweep's own background-task path uses this escape.
        - ``SessionBusyError`` if another operation already holds the session
          ``RLock`` and is no read, or a read that does not end. The routes layer
          maps this to 409. ``bypass_session_gate=True`` skips this fail-fast
          gate and acquires with a blocking wait instead (re-entrant on the
          same thread); it is reserved for future internal callers and is
          unused in v3.1. ``within_run`` marks a request of the run that has the
          session occupied (``calculate``), which is not refused for that run.
        - ``WorkerError`` if the worker returned a structured error response.
        - ``asyncio.TimeoutError`` if ``timeout`` is set and exceeded.
        """
        with self._registry_lock:
            sess = self._sessions.get(session_id)
        if sess is None or sess.closed:
            raise self._session_expired_error(session_id, sess)
        if not bypass_sweep_gate and sess.sweep_in_progress is not None:
            raise SweepInProgressError(
                sess.sweep_in_progress,
                iter_done=sess.sweep_iter_done,
                iter_total=sess.sweep_iter_total,
            )

        loop = asyncio.get_running_loop()

        def _rpc() -> Any:
            # Non-blocking session gate (KTD-2a/2b). The RLock is acquired and
            # released on this executor thread (never the event loop), so it
            # provides true mutual exclusion between distinct concurrent
            # invocations. A second request waits for a read that is in flight (see
            # ``_take``) and fails fast with SessionBusyError during anything else.
            # bypass_session_gate (see the docstring) takes a blocking acquire.
            if bypass_session_gate:
                sess.lock.acquire()
            elif not _take(sess, within_run):
                raise SessionBusyError(current_job=_current_inflight_job(sess))
            sess.requests_in_flight += 1
            sess.answering = op
            try:
                sess.seq += 1
                sess.last_active = time.monotonic()
                self._stamp_home_activity(sess)
                seq = sess.seq
                try:
                    sess.ctrl.send({"op": op, "args": args or {}, "seq": seq})
                    response = sess.data.recv()
                    # Here, not after the await: a caller that timed out still
                    # reads the reply on this thread, and its messages are kept.
                    _absorb_log(sess, response)
                except (
                    EOFError,
                    BrokenPipeError,
                    ConnectionResetError,
                    OSError,
                ) as exc:
                    # The worker subprocess died mid-RPC: the pipe is torn, so
                    # send/recv raises a raw IPC error. Translate it into a
                    # structured, recoverable ``WorkerDiedError`` and flag the
                    # session dead so EVERY subsequent invoke fast-fails as a
                    # SessionExpiredError instead of re-bubbling a bare 500.
                    raise self._raise_worker_died(sess, exc) from exc
                sess.last_active = time.monotonic()
                if _answers_a_close(sess, response, seq):
                    raise self._session_expired_error(session_id, sess)
                return response
            finally:
                sess.requests_in_flight -= 1
                sess.last_active = time.monotonic()
                self._stamp_home_activity(sess)
                sess.answering = None
                sess.lock.release()

        if timeout is not None:
            response = await asyncio.wait_for(
                loop.run_in_executor(None, _rpc), timeout=timeout
            )
        else:
            response = await loop.run_in_executor(None, _rpc)

        if response.get("type") == "error":
            raise WorkerError(
                category=response.get("category", "unknown"),
                detail=response.get("detail", ""),
                extra=response.get("extra"),
            )
        return response.get("payload")

    async def invoke_streaming(
        self,
        session_id: str,
        op: str,
        args: dict[str, Any] | None = None,
        *,
        on_metadata: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
        on_frame: Callable[[bytes], Awaitable[None]] | None = None,
        timeout: float | None = None,
    ) -> Any:
        """Like ``invoke``, but the worker may emit ``stream_start`` and
        ``stream_frame`` messages before the final ``result``. The caller
        supplies async callbacks to forward each frame to a downstream
        consumer (typically a WebSocket sender task).

        Returns the final result payload (the same shape ``invoke`` would
        return). Raises ``WorkerError`` on a structured error response,
        ``SessionExpiredError`` if the session was reaped, or
        ``asyncio.TimeoutError`` on overall timeout.
        """
        with self._registry_lock:
            sess = self._sessions.get(session_id)
        if sess is None or sess.closed:
            raise self._session_expired_error(session_id, sess)

        loop = asyncio.get_running_loop()

        # Send the request from the executor (Pipe.send is sync); then loop
        # on Pipe.recv (also sync) on the executor for each frame, dispatching
        # callbacks back on the running loop.
        async with _held(sess):
            sess.seq += 1
            sess.last_active = time.monotonic()
            self._stamp_home_activity(sess)
            seq = sess.seq
            try:
                await loop.run_in_executor(
                    None,
                    lambda: sess.ctrl.send(
                        {"op": op, "args": args or {}, "seq": seq}
                    ),
                )
            except (
                EOFError,
                BrokenPipeError,
                ConnectionResetError,
                OSError,
            ) as exc:
                raise self._raise_worker_died(sess, exc) from exc

            async def _read_one() -> dict[str, Any]:
                try:
                    msg = await loop.run_in_executor(None, sess.data.recv)
                except (
                    EOFError,
                    BrokenPipeError,
                    ConnectionResetError,
                    OSError,
                ) as exc:
                    # Same hazard as the batch ``invoke``: a worker that dies
                    # mid-stream tears the pipe and ``recv`` raises raw. Mark the
                    # session dead and surface the structured WorkerDiedError so
                    # the run driver finishes the buffer as a recoverable error
                    # rather than letting an EOFError escape uncaught.
                    raise self._raise_worker_died(sess, exc) from exc
                sess.last_active = time.monotonic()
                self._stamp_home_activity(sess)
                if not isinstance(msg, dict):
                    raise WorkerError("malformed", f"non-dict response: {msg!r}")
                _absorb_log(sess, msg)
                return msg

            deadline = (
                None if timeout is None else asyncio.get_event_loop().time() + timeout
            )
            while True:
                if deadline is not None:
                    remaining = deadline - asyncio.get_event_loop().time()
                    if remaining <= 0:
                        raise TimeoutError(
                            f"streaming invoke timed out after {timeout}s"
                        )
                    msg = await asyncio.wait_for(_read_one(), timeout=remaining)
                else:
                    msg = await _read_one()

                msg_type = msg.get("type")
                if msg_type == "stream_start":
                    if on_metadata is not None:
                        metadata = msg.get("metadata") or {}
                        await on_metadata(metadata)
                    continue
                if msg_type == "stream_frame":
                    if on_frame is not None:
                        payload = msg.get("payload")
                        if isinstance(payload, (bytes, bytearray)):
                            await on_frame(bytes(payload))
                    continue
                if msg_type == "result":
                    if _answers_a_close(sess, msg, seq):
                        raise self._session_expired_error(session_id, sess)
                    return msg.get("payload")
                if msg_type == "error":
                    raise WorkerError(
                        category=msg.get("category", "unknown"),
                        detail=msg.get("detail", ""),
                        extra=msg.get("extra"),
                    )
                # Unknown — ignore but log via raising a structured error so
                # the test suite catches it.
                raise WorkerError("malformed", f"unexpected message type: {msg_type!r}")

    async def signal_abort(self, session_id: str) -> None:
        """Set the abort event of the worker that runs something for the session, whichever
        engine it is of. Cooperatively terminates an active ``run_tds`` invocation. No-op if no
        TDS is running."""
        owner = self._require_session(session_id)
        sess = self._running_worker(owner)
        self._stamp_home_activity(sess)
        if owner.occupied is not None and owner.running_beside is None:
            # Its engine is being given the case, and takes the stop when it begins.
            owner.stop_asked = True
            return
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, sess.abort_event.set)

    def session_messages(self, session_id: str) -> MessageLog:
        """Return the session's log of what ANDES said while its worker ran commands.

        Raises ``SessionExpiredError`` for an unknown / closed session.
        """
        return self._require_session(session_id).messages

    def list_sessions(self) -> list[str]:
        """Return the active session IDs, leaving side sessions out."""
        with self._registry_lock:
            return [
                session_id
                for session_id, sess in self._sessions.items()
                if sess.owner_id is None and not sess.closed
            ]

    def is_alive(self, session_id: str) -> bool:
        with self._registry_lock:
            sess = self._sessions.get(session_id)
        return sess is not None and not sess.closed and sess.process.is_alive()

    def touch(self, session_id: str) -> bool:
        """Count a client's check-in as activity, so the idle reaper leaves the
        session alone for another ``idle_timeout``.

        Returns ``False`` when the session is gone (reaped, closed, never
        existed) and ``True`` once it has been stamped. Cheap and lock-free:
        it never talks to the worker, so it works while a job holds the session.
        """
        with self._registry_lock:
            sess = self._sessions.get(session_id)
        if sess is None or sess.closed:
            return False
        sess.last_active = time.monotonic()
        self._stamp_home_activity(sess)
        return True

    async def _reap_loop(self) -> None:
        """Background task: every ``IDLE_REAP_TICK`` seconds, sweep for idle
        sessions and stale run buffers."""
        while not self._closed:
            try:
                await asyncio.sleep(IDLE_REAP_TICK)
            except asyncio.CancelledError:
                return

            now = time.monotonic()
            stale: list[_Session] = []
            with self._registry_lock:
                for sid, sess in list(self._sessions.items()):
                    if sess.closed:
                        del self._sessions[sid]
                # A side session whose session has gone is closed at once. One with
                # a live session is never idle-reaped on its own.
                for sid, sess in list(self._sessions.items()):
                    if sess.owner_id is None:
                        continue
                    owner = self._sessions.get(sess.owner_id)
                    if owner is None or owner.closed:
                        del self._sessions[sid]
                        stale.append(sess)
                for sid, sess in list(self._sessions.items()):
                    if sess.owner_id is not None:
                        continue
                    sides = [
                        side
                        for side in self._sessions.values()
                        if side.owner_id == sid and not side.closed
                    ]
                    # A request waiting for either worker is not idleness.
                    if sess.requests_in_flight > 0 or any(
                        side.requests_in_flight > 0 for side in sides
                    ):
                        continue
                    last_active = max(
                        [sess.last_active, *(side.last_active for side in sides)]
                    )
                    if now - last_active > self._idle_timeout:
                        # Keep a session visible as live while its side workers close.
                        # ``_close_session`` marks it closed only after they end.
                        stale.append(sess)
            for sess in stale:
                await self._close_session(sess, reason="idle-reaped")
                with self._registry_lock:
                    if self._sessions.get(sess.session_id) is sess:
                        del self._sessions[sess.session_id]

            # Clean up run buffers whose retention window has elapsed.
            for run_id, run_buf in list(self._runs.items()):
                if run_buf.finished_at is None:
                    continue
                if now - run_buf.finished_at > RUN_BUFFER_RETENTION_SECONDS:
                    self._runs.pop(run_id, None)
            # Same retention for sweep buffers (Unit 18). Iterations are
            # bounded so memory pressure is moderate; we still drop the
            # buffer after the retention window so a never-attached
            # sweep doesn't leak.
            for sweep_id, sweep_buf in list(self._sweeps.items()):
                if sweep_buf.finished_at is None:
                    continue
                if now - sweep_buf.finished_at > RUN_BUFFER_RETENTION_SECONDS:
                    self._sweeps.pop(sweep_id, None)
