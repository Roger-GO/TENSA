"""Side sessions owned by a home session, one for each analysis engine."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field

from tensa.core.errors import EngineUnavailableError
from tensa.core.session.base import _Session
from tensa.core.session.registry import RegistryMixin
from tensa.engines import engine_unavailable_reason
from tensa.engines.ops import ENGINE_NAMES


@dataclass
class SideSession:
    """The public handle of one side session.

    ``loaded`` is the fingerprint of the case the caller has loaded into the
    worker. The manager does not interpret it. ``lock`` serializes a complete
    analysis, including loading a changed case and running it.
    """

    session_id: str
    engine: str
    loaded: str | None = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


class SideMixin(RegistryMixin):
    """Create, reuse and drop the side sessions of home sessions."""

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
                    return existing
                await self._drop_side_session_locked(key)

            # Reserve a slot while the subprocess starts. Without the reservation,
            # creations for different engines could all pass the cap together.
            with self._registry_lock:
                running = sum(
                    1
                    for sess in self._sessions.values()
                    if sess.home_id is not None and not sess.closed
                )
                if running + self._side_starting >= self._max_side_sessions:
                    raise RuntimeError(
                        "max_side_sessions cap reached "
                        f"({running} side sessions running)"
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
