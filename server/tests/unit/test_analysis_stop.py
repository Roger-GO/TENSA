"""Stopping an analysis that runs on several engines, with engines that answer a stop or do not."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

from tensa.api.routes import analyses

pytestmark = pytest.mark.unit


class _Manager:
    """Engines that end when they are asked to (``polite``) or only with their worker."""

    def __init__(self, polite: set[str]) -> None:
        self.polite = polite
        self.ended = {engine: asyncio.Event() for engine in ("andes", "sienna", "veragrid")}
        self.stops: list[tuple[str, bool]] = []
        self.record = SimpleNamespace(status="running")

    def session_job_registry(self, _home: str) -> Any:
        return SimpleNamespace(get_job=lambda _job: self.record, update_progress=lambda *_: None)

    def last_message(self, _home: str) -> int:
        return 0

    def say(self, *_: Any) -> None:
        pass

    def broadcast_job_event(self, *_: Any) -> None:
        pass

    async def stop_side_session(self, _home: str, engine: str, *, cooperative: bool) -> None:
        self.stops.append((engine, cooperative))
        if not cooperative or engine in self.polite:
            self.ended[engine].set()


async def _stopped(monkeypatch: pytest.MonkeyPatch, routine: str, polite: set[str]) -> _Manager:
    manager = _Manager(polite)

    async def run(_manager: Any, _home: str, engine: str, *_: Any) -> str:
        if engine != "andes":  # which is done before the stop
            await manager.ended[engine].wait()
        return engine

    async def connected() -> bool:
        return False

    monkeypatch.setattr(analyses, "run_on_engine", run)
    monkeypatch.setattr(analyses, "said_of_a_run", lambda _outcome: [])
    monkeypatch.setattr(analyses, "STOP_GRACE_SECONDS", 0.6)
    body = SimpleNamespace(engines=["andes", "sienna", "veragrid"], routine=routine)
    going = SimpleNamespace(done={})
    running = asyncio.ensure_future(
        analyses._run_engines(manager, "home", body, {}, SimpleNamespace(is_disconnected=connected), "job", going)  # type: ignore[arg-type]
    )
    await asyncio.sleep(0.05)
    manager.record.status = "cancelled"
    assert await asyncio.wait_for(running, 10.0) == ["andes", "sienna", "veragrid"]
    return manager


async def test_a_run_that_looks_at_no_flag_is_ended_with_its_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    """Julia compiles for minutes before the first step of a run, and a stop would wait for it."""
    manager = await _stopped(monkeypatch, "tds", polite={"veragrid"})
    assert ("sienna", True) in manager.stops and manager.stops[-1] == ("sienna", False)
    # One that answers keeps its worker and its case, and one that was done is left alone.
    assert ("veragrid", True) in manager.stops and ("veragrid", False) not in manager.stops
    assert not [stop for stop in manager.stops if stop[0] == "andes"]


async def test_another_analysis_is_ended_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    manager = await _stopped(monkeypatch, "opf", polite=set())
    assert manager.stops == [("sienna", False), ("veragrid", False)]
