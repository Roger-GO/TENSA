"""Side sessions owned by a home session, one for each analysis engine."""

from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass, field

from tensa.core.errors import EngineUnavailableError
from tensa.core.session.base import _Session
from tensa.core.session.registry import RegistryMixin
from tensa.engines import engine_unavailable_reason
from tensa.engines.ops import ENGINE_NAMES


class SideSessionsFullError(RuntimeError):
    """Every side session the server allows is running an analysis."""


@dataclass
class SideSession:
    """The public handle of one side session.

    ``loaded`` is the fingerprint of the case the caller has loaded into the
    worker, ``notes`` what was said when it was loaded and ``names`` what this
    engine calls the elements it names otherwise than the home session does.
    ``folder`` is where the files of that case are, which the worker can read again. The
    manager does not interpret any of them. ``lock`` serializes a complete analysis, including loading
    a changed case and running it. ``used`` orders the side sessions by their
    last use, so that room for a new one is made by closing the one idle longest.
    """

    session_id: str
    engine: str
    loaded: str | None = None
    notes: list[str] = field(default_factory=list)
    names: dict[str, str] = field(default_factory=dict)
    folder: str | None = None
    used: float = field(default_factory=time.monotonic)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


class SideMixin(RegistryMixin):
    """Create, reuse and drop the side sessions of home sessions."""

    def case_writing(self, home_id: str) -> asyncio.Lock:
        """What a run of the analyses holds while the home session's worker reads the case
        and writes it for the engines. Raises ``SessionExpiredError`` for a closed session."""
        return self._require_session(home_id).case_writing

    async def side_session(self, home_id: str, engine: str) -> SideSession:
        """Return the live side session of ``home_id`` for ``engine``.

        Creation is serialized per home session and engine, so concurrent first
        calls receive the same handle. A side session whose worker has stopped
        is replaced with an unloaded one. Side sessions use the ordinary worker
        registry but have their own cap and do not consume a home-session slot.
        """
        self._loop = asyncio.get_running_loop()
        home = self._require_session(home_id)
        if home.home_id is not None:
            raise self._session_expired_error(home_id, home)
        if engine not in ENGINE_NAMES:
            raise ValueError(f"unknown engine: {engine!r}")
        reason = engine_unavailable_reason(engine)
        if reason is not None:
            raise EngineUnavailableError(engine, reason)

        key = (home_id, engine)
        creation_lock = self._side_locks.setdefault(key, asyncio.Lock())
        async with creation_lock:
            existing = self._side_sessions.get(key)
            if existing is not None:
                with self._registry_lock:
                    existing_sess = self._sessions.get(existing.session_id)
                if (
                    existing_sess is not None
                    and not existing_sess.closed
                    and existing_sess.process.is_alive()
                ):
                    existing.used = time.monotonic()
                    return existing
                await self._drop_side_session_locked(key)

            await self._make_side_room(key)
            # Reserve a slot while the subprocess starts. Without the reservation,
            # creations for different engines could all pass the cap together.
            with self._registry_lock:
                running = sum(
                    1
                    for sess in self._sessions.values()
                    if sess.home_id is not None and not sess.closed
                )
                if running + self._side_starting >= self._max_side_sessions:
                    raise SideSessionsFullError(
                        f"{running} analyses are running at once, which is as many as this "
                        "server takes; run this one again when one of them has ended"
                    )
                self._side_starting += 1

            try:
                session_id = uuid.uuid4().hex
                new_sess = self._spawn_session(session_id, engine)
                new_sess.home_id = home_id
                side = SideSession(session_id=session_id, engine=engine)
                with self._registry_lock:
                    current_home = self._sessions.get(home_id)
                    if (
                        current_home is None
                        or current_home.closed
                        or current_home.home_id is not None
                    ):
                        home_gone = True
                    else:
                        home_gone = False
                        self._sessions[session_id] = new_sess
                        self._side_sessions[key] = side
                if home_gone:
                    await self._close_session(new_sess, reason="home-closed")
                    raise self._session_expired_error(home_id, current_home)
                return side
            finally:
                with self._registry_lock:
                    self._side_starting -= 1

    async def _make_side_room(self, wanted: tuple[str, str]) -> None:
        """Close the side session idle longest when there is room for no other."""
        with self._registry_lock:
            running = sum(
                1 for sess in self._sessions.values() if sess.home_id is not None and not sess.closed
            )
        if running + self._side_starting < self._max_side_sessions:
            return
        idle = [
            (side.used, key)
            for key, side in self._side_sessions.items()
            if key != wanted and not side.lock.locked()
        ]
        if idle:
            await self._drop_side_session_locked(min(idle)[1])

    async def stop_side_session(self, home_id: str, engine: str, *, cooperative: bool) -> None:
        """End what a side session is doing now; one that is not there is left so.

        ``cooperative`` asks the run to stop and keeps the worker and its case.
        Otherwise the worker is ended, since most calculations look at no flag
        while they run, and the next analysis starts a new one.
        """
        side = self._side_sessions.get((home_id, engine))
        if side is None:
            return
        if cooperative:
            await self.signal_abort(side.session_id)
        else:
            await self.drop_side_session(home_id, engine)

    def side_folders(self, home_id: str) -> set[str]:
        """The folders the side sessions of a home session have their case from."""
        return {
            side.folder
            for (home, _engine), side in self._side_sessions.items()
            if home == home_id and side.folder is not None
        }

    async def forget_stop(self, session_id: str) -> None:
        """Take back a stop no run was there to take, before the next run starts.

        One that comes as a run ends, or while the worker does something that
        looks at no flag, would otherwise end the next run at its first step.
        """
        sess = self._require_session(session_id)
        await asyncio.get_running_loop().run_in_executor(None, sess.abort_event.clear)

    async def drop_side_session(self, home_id: str, engine: str) -> None:
        """Close and forget one side session. Dropping an unknown one is a no-op."""
        key = (home_id, engine)
        creation_lock = self._side_locks.setdefault(key, asyncio.Lock())
        async with creation_lock:
            await self._drop_side_session_locked(key)

    async def _drop_side_session_locked(self, key: tuple[str, str]) -> None:
        """Drop one side session while its per-home-and-engine lock is held."""
        side = self._side_sessions.pop(key, None)
        if side is None:
            return
        with self._registry_lock:
            sess = self._sessions.pop(side.session_id, None)
        if sess is not None:
            await self._close_session(sess, reason="side-dropped")

    def _take_side_sessions(self, home_id: str) -> list[_Session]:
        """Remove every side session of a home session from both registries."""
        keys = [key for key in self._side_sessions if key[0] == home_id]
        sides: list[_Session] = []
        with self._registry_lock:
            for key in keys:
                side = self._side_sessions.pop(key, None)
                if side is not None:
                    sess = self._sessions.pop(side.session_id, None)
                    if sess is not None:
                        sides.append(sess)
                self._side_locks.pop(key, None)
        return sides

    async def _close_side_sessions(self, home_id: str) -> None:
        """Close all side sessions after their home session has closed."""
        sides = self._take_side_sessions(home_id)
        # All at once, as ``shutdown`` does: a busy worker is given two seconds.
        await asyncio.gather(
            *(self._close_session(sess, reason="home-closed") for sess in sides),
            return_exceptions=True,
        )

    def _close_side_sessions_after_death(self, home_id: str) -> None:
        """Close side sessions from the executor thread that saw a worker die.

        The normal close path is async, so hand it back to the manager's event
        loop. The synchronous fallback is for a manager used without ``start``.
        """
        sides = self._take_side_sessions(home_id)
        loop = self._loop
        if loop is not None and loop.is_running():
            for sess in sides:
                asyncio.run_coroutine_threadsafe(
                    self._close_session(sess, reason="home-worker-died"), loop
                )
            return
        for sess in sides:
            sess.closed = True
            if sess.process.is_alive():
                sess.process.terminate()
                sess.process.join(timeout=1.0)
                if sess.process.is_alive():
                    sess.process.kill()
                    sess.process.join(timeout=None)
            for conn in (sess.ctrl, sess.data):
                conn.close()
            self._cleanup_clone_dir(sess.session_id)
