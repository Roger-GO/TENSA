"""The time an engine takes to start is told apart from the time it calculates."""

from __future__ import annotations

import asyncio
import multiprocessing
import threading
from types import SimpleNamespace
from typing import Any

import pytest

from tensa.core import worker
from tensa.core.session import SessionManager
from tensa.core.session.side import SideSession
from tensa.engines.base import EngineRuntime


@pytest.mark.parametrize("warm", [False, True])
def test_a_worker_warms_up_when_asked_to_be_ready_and_only_once(
    warm: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    done: list[str] = []
    runtime = EngineRuntime(
        name="andes",
        make_state=lambda *_which: SimpleNamespace(),
        dispatch=lambda *_what: None,
        warm_up=lambda: done.append("warmed"),
    )
    monkeypatch.setattr(worker, "load_runtime", lambda _engine: runtime)
    ctrl, ctrl_there = multiprocessing.Pipe()
    data, data_there = multiprocessing.Pipe()
    loop = threading.Thread(
        target=worker._serve_commands,
        args=(ctrl_there, data_there, threading.Event(), None, None, None, "andes"),
        kwargs={"warm": warm},
    )
    loop.start()
    for seq, op in enumerate(["get_ready", "get_ready", "shutdown"]):
        ctrl.send({"op": op, "args": {}, "seq": seq})
        assert data.poll(10)
        assert data.recv() == {"type": "result", "seq": seq, "payload": None}
    loop.join(10)
    assert done == ([] if warm else ["warmed"])


def test_an_engine_is_waited_for_once() -> None:
    manager = SessionManager()
    asked: list[str] = []

    async def invoke(_session_id: str, op: str, _args: dict[str, Any], **_waits: Any) -> None:
        asked.append(op)
        await asyncio.sleep(0.05)

    manager.invoke = invoke  # type: ignore[method-assign]
    side = SideSession(session_id="s", engine="veragrid")

    async def twice() -> tuple[float, float]:
        return await manager.get_ready(side), await manager.get_ready(side)

    first, then = asyncio.run(twice())
    assert first > 0.0 and then == 0.0
    assert asked == ["get_ready"]
