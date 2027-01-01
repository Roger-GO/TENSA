"""The processes of a session beside the one that holds its case, one for each engine."""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from tensa.core.errors import EngineUnavailableError
from tensa.core.session.base import _Session
from tensa.core.session.registry import RegistryMixin
from tensa.engines import engine_unavailable_reason
from tensa.engines.ops import ENGINE_NAMES

#: A bound for a worker that never answers. A large case takes long, and Julia minutes to start.
HAND_OVER_TIMEOUT = 6 * 3600.0


class SideSessionsFullError(RuntimeError):
    """Every side session the server allows is running an analysis."""


@dataclass
class SideSession:
    """The public handle of one side session.

    ``loaded`` is the fingerprint of the case the worker has, ``notes`` what was said when it
    was loaded, ``dynamics_notes`` those of them about the dynamic models and ``left_out`` the
    models the engine could not take. ``ready`` says that the engine has started. ``solved`` has
    the settings of its last power flow where that is a solution of the case, and ``ran`` has the
    mark of the case each operation whose results are read later
    was done on. ``lock`` serializes a complete analysis, including loading a changed case and
    running it. ``used`` orders the side sessions by their last use, so that room for a new one
    is made by closing the one idle longest.
    """

    session_id: str
    engine: str
    loaded: str | None = None
    notes: list[str] = field(default_factory=list)
    dynamics_notes: list[str] = field(default_factory=list)
    left_out: list[dict[str, str]] = field(default_factory=list)
    ready: bool = False
    solved: dict[str, Any] | None = None
    ran: dict[str, str] = field(default_factory=dict)
    used: float = field(default_factory=time.monotonic)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


def case_given(engine: str, exchange: Mapping[str, Any]) -> tuple[str, dict[str, Any]]:
    """The op ``engine`` takes the case of ``exchange`` by, and its arguments."""
    if engine == "andes":
        return "load_document", {name: exchange.get(name) for name in ("held", "document", "folder")}
    if engine == "sienna":
        given = {"document": exchange["document"], "handles": exchange["held"]["handles"]}
        return "load_document", given
    return "load_exchange", {"document": exchange["document"]}


class SideMixin(RegistryMixin):
    """Create, reuse and drop the side sessions of sessions."""

    def case_writing(self, owner_id: str) -> asyncio.Lock:
        """What a run of the analyses holds while the session's worker reads the case
        for the engines. Raises ``SessionExpiredError`` for a closed session."""
        return self._require_session(owner_id).case_writing

    async def side_session(self, owner_id: str, engine: str) -> SideSession:
        """Return the live side session of ``owner_id`` for ``engine``.

        Creation is serialized per session and engine, so concurrent first
        calls receive the same handle. A side session whose worker has stopped
        is replaced with an unloaded one. Side sessions use the ordinary worker
        registry but have their own cap and do not consume a session slot.
        """
        self._loop = asyncio.get_running_loop()
        owner = self._require_session(owner_id)
        if owner.owner_id is not None:
            raise self._session_expired_error(owner_id, owner)
        if engine not in ENGINE_NAMES:
            raise ValueError(f"unknown engine: {engine!r}")
        reason = engine_unavailable_reason(engine)
        if reason is not None:
            raise EngineUnavailableError(engine, reason)

        key = (owner_id, engine)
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

            await self._take_side_slot(key)
            try:
                session_id = uuid.uuid4().hex
                new_sess = self._spawn_session(session_id, engine)
                new_sess.owner_id = owner_id
                side = SideSession(session_id=session_id, engine=engine)
                with self._registry_lock:
                    current_owner = self._sessions.get(owner_id)
                    if (
                        current_owner is None
                        or current_owner.closed
                        or current_owner.owner_id is not None
                    ):
                        home_gone = True
                    else:
                        home_gone = False
                        self._sessions[session_id] = new_sess
                        self._side_sessions[key] = side
                if home_gone:
                    await self._close_session(new_sess, reason="session-closed")
                    raise self._session_expired_error(owner_id, current_owner)
                return side
            finally:
                with self._registry_lock:
                    self._side_starting -= 1

    async def get_ready(self, side: SideSession) -> float:
        """Wait for the engine of ``side`` to have started, and say how many seconds that took.

        Without it the first operation would wait, and its time would be told as that of the
        calculation. The caller holds ``side.lock``.
        """
        if side.ready:
            return 0.0
        began = time.monotonic()
        await self.invoke(side.session_id, "get_ready", {}, timeout=HAND_OVER_TIMEOUT)
        side.ready = True
        return time.monotonic() - began

    async def hand_over(self, side: SideSession, exchange: Mapping[str, Any]) -> None:
        """Give the engine of ``side`` the case of ``exchange``, unless it has it already.

        Every engine builds its system from TENSA's case. The caller holds ``side.lock``.
        """
        mark = str(exchange["fingerprint"])
        if side.loaded == mark:
            return
        op, given = case_given(side.engine, exchange)
        # Whatever happens to the load, the case held so far is gone.
        side.loaded, side.solved = None, None
        side.ran.clear()
        said = await self.invoke(side.session_id, op, given, timeout=HAND_OVER_TIMEOUT)
        side.notes = [str(note) for note in said.get("notes") or []]
        side.dynamics_notes = [str(note) for note in said.get("dynamics_notes") or []]
        side.left_out = list(said.get("left_out") or [])
        side.loaded = mark

    async def _take_side_slot(self, wanted: tuple[str, str]) -> None:
        """Reserve the place of a side session that starts, closing the one idle longest
        for it when all are taken.

        The count and the reservation are one step under the lock, and the count is made
        again after a close: engines of one run start together, and the place one of them
        made must not be the place another took.
        """
        while True:
            with self._registry_lock:
                running = sum(
                    1
                    for sess in self._sessions.values()
                    if sess.owner_id is not None and not sess.closed
                )
                if running + self._side_starting < self._max_side_sessions:
                    self._side_starting += 1
                    return
                idle = [
                    (side.used, key)
                    for key, side in self._side_sessions.items()
                    if key != wanted and not side.lock.locked()
                ]
            if not idle:
                raise SideSessionsFullError(
                    f"{running} analyses are running at once, which is as many as this "
                    "server takes; run this one again when one of them has ended"
                )
            await self._drop_side_session_locked(min(idle)[1])

    async def stop_side_session(self, owner_id: str, engine: str, *, cooperative: bool) -> None:
        """End what a side session is doing now; one that is not there is left so.

        ``cooperative`` asks the run to stop and keeps the worker and its case.
        Otherwise the worker is ended, since most calculations look at no flag
        while they run, and the next analysis starts a new one.
        """
        side = self._side_sessions.get((owner_id, engine))
        if side is None:
            return
        if cooperative:
            await self.signal_abort(side.session_id)
        else:
            await self.drop_side_session(owner_id, engine)

    async def forget_stop(self, session_id: str) -> None:
        """Take back a stop no run was there to take, before the next run starts.

        One that comes as a run ends, or while the worker does something that
        looks at no flag, would otherwise end the next run at its first step.
        """
        sess = self._require_session(session_id)
        await asyncio.get_running_loop().run_in_executor(None, sess.abort_event.clear)

    async def drop_side_session(self, owner_id: str, engine: str) -> None:
        """Close and forget one side session. Dropping an unknown one is a no-op."""
        key = (owner_id, engine)
        creation_lock = self._side_locks.setdefault(key, asyncio.Lock())
        async with creation_lock:
            await self._drop_side_session_locked(key)

    async def _drop_side_session_locked(self, key: tuple[str, str]) -> None:
        """Drop one side session while its per-session-and-engine lock is held."""
        side = self._side_sessions.pop(key, None)
        if side is None:
            return
        with self._registry_lock:
            sess = self._sessions.pop(side.session_id, None)
        if sess is not None:
            await self._close_session(sess, reason="side-dropped")

    def _take_side_sessions(self, owner_id: str) -> list[_Session]:
        """Remove every side session of a session from both registries."""
        keys = [key for key in self._side_sessions if key[0] == owner_id]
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

    async def _close_side_sessions(self, owner_id: str) -> None:
        """Close all side sessions after their session has closed."""
        sides = self._take_side_sessions(owner_id)
        # All at once, as ``shutdown`` does: a busy worker is given two seconds.
        await asyncio.gather(
            *(self._close_session(sess, reason="session-closed") for sess in sides),
            return_exceptions=True,
        )

    def _close_side_sessions_after_death(self, owner_id: str) -> None:
        """Close side sessions from the executor thread that saw a worker die.

        The normal close path is async, so hand it back to the manager's event
        loop. The synchronous fallback is for a manager used without ``start``.
        """
        sides = self._take_side_sessions(owner_id)
        loop = self._loop
        if loop is not None and loop.is_running():
            for sess in sides:
                asyncio.run_coroutine_threadsafe(
                    self._close_session(sess, reason="session-worker-died"), loop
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
            self._remove_scratch(sess.session_id)
