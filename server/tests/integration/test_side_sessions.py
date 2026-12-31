"""Integration tests for side sessions, using real ANDES worker subprocesses."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator

import pytest

from tensa.core.session import SessionManager
from tensa.core.session import registry as registry_module
from tensa.core.session.side import SideSessionsFullError


@pytest.fixture
async def manager() -> AsyncIterator[SessionManager]:
    """Yield a started manager and close every worker at teardown."""
    mgr = SessionManager(max_sessions=4, idle_timeout=180.0)
    await mgr.start()
    try:
        yield mgr
    finally:
        await mgr.shutdown()


@pytest.mark.integration
async def test_side_session_is_made_once_and_reused(
    manager: SessionManager,
) -> None:
    session_id = await manager.create_session()

    first = await manager.side_session(session_id, "andes")
    first.loaded = "case-fingerprint"
    second = await manager.side_session(session_id, "andes")

    assert second is first
    assert second.session_id == first.session_id
    assert second.loaded == "case-fingerprint"
    assert manager.is_alive(first.session_id)


@pytest.mark.integration
async def test_concurrent_first_calls_make_one_side_session(
    manager: SessionManager,
) -> None:
    session_id = await manager.create_session()

    sides = await asyncio.gather(*(manager.side_session(session_id, "andes") for _ in range(6)))

    assert len({side.session_id for side in sides}) == 1
    assert all(side is sides[0] for side in sides)


@pytest.mark.integration
async def test_side_sessions_are_not_listed_and_do_not_use_the_slots_of_sessions() -> None:
    mgr = SessionManager(max_sessions=1, idle_timeout=180.0)
    await mgr.start()
    try:
        session_id = await mgr.create_session()
        side = await mgr.side_session(session_id, "andes")

        assert mgr.list_sessions() == [session_id]
        with pytest.raises(RuntimeError, match="max_sessions"):
            await mgr.create_session()
        assert mgr.is_alive(side.session_id)
    finally:
        await mgr.shutdown()


@pytest.mark.integration
async def test_closing_a_session_closes_the_side_worker(
    manager: SessionManager,
) -> None:
    session_id = await manager.create_session()
    side = await manager.side_session(session_id, "andes")
    process = manager._sessions[side.session_id].process

    await manager.close_session(session_id)

    assert not process.is_alive()
    assert side.session_id not in manager._sessions


@pytest.mark.integration
async def test_side_session_is_reaped_with_its_session_and_not_before(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(registry_module, "IDLE_REAP_TICK", 0.05)
    mgr = SessionManager(max_sessions=2, idle_timeout=0.4)
    await mgr.start()
    try:
        session_id = await mgr.create_session()
        side = await mgr.side_session(session_id, "andes")
        side_process = mgr._sessions[side.session_id].process

        # Keep only the session itself active well past the side session's own
        # last-activity stamp. The live session must protect it from the reaper.
        deadline = time.monotonic() + 0.9
        while time.monotonic() < deadline:
            assert mgr.touch(session_id)
            await asyncio.sleep(0.1)
        assert mgr.is_alive(side.session_id)

        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and mgr.is_alive(session_id):
            await asyncio.sleep(0.05)
        assert not mgr.is_alive(session_id)
        assert not side_process.is_alive()
    finally:
        await mgr.shutdown()


@pytest.mark.integration
async def test_dead_side_worker_is_replaced_unloaded(
    manager: SessionManager,
) -> None:
    session_id = await manager.create_session()
    first = await manager.side_session(session_id, "andes")
    first.loaded = "old-fingerprint"
    process = manager._sessions[first.session_id].process

    # Kill only the worker this test obtained from the manager.
    process.kill()
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, process.join, 5.0)

    second = await manager.side_session(session_id, "andes")

    assert second.session_id != first.session_id
    assert second.loaded is None
    assert manager.is_alive(second.session_id)


@pytest.mark.integration
async def test_room_is_made_by_closing_an_idle_side_session_and_never_a_busy_one() -> None:
    mgr = SessionManager(max_sessions=2, idle_timeout=180.0, max_side_sessions=1)
    await mgr.start()
    try:
        first_open = await mgr.create_session()
        second_open = await mgr.create_session()
        first = await mgr.side_session(first_open, "andes")

        async with first.lock:
            with pytest.raises(SideSessionsFullError, match="1 analyses are running"):
                await mgr.side_session(second_open, "andes")
            assert mgr.is_alive(first.session_id)

        second = await mgr.side_session(second_open, "andes")
        assert second.session_id != first.session_id
        assert not mgr.is_alive(first.session_id)
    finally:
        await mgr.shutdown()


@pytest.mark.integration
async def test_two_that_start_at_once_each_close_an_idle_one() -> None:
    mgr = SessionManager(max_sessions=4, idle_timeout=180.0, max_side_sessions=2)
    await mgr.start()
    try:
        homes = [await mgr.create_session("andes") for _ in range(4)]
        idle = [await mgr.side_session(home, "andes") for home in homes[:2]]

        started = await asyncio.gather(*(mgr.side_session(home, "andes") for home in homes[2:]))

        assert all(mgr.is_alive(side.session_id) for side in started)
        assert not any(mgr.is_alive(side.session_id) for side in idle)
    finally:
        await mgr.shutdown()
