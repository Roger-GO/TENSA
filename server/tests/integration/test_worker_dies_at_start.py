"""A worker that dies before it takes its pipes ends the request that waits for it."""

from __future__ import annotations

import asyncio
import multiprocessing
from pathlib import Path

import pytest

from tensa.core.errors import WorkerDiedError
from tensa.core.session import SessionManager
from tensa.core.worker_spawn import AnswerPipe


def _never() -> None:
    raise AssertionError("killed before it runs")


def test_a_read_says_that_the_worker_is_gone() -> None:
    context = multiprocessing.get_context("spawn")
    ours, theirs = context.Pipe(duplex=True)
    process = context.Process(target=_never, args=())
    process.start()
    process.kill()
    process.join()
    # ``theirs`` stays open, as the copy a worker never took does.
    answers = AnswerPipe(ours, process)
    with pytest.raises(EOFError):
        answers.recv()
    theirs.send("last words")
    assert answers.recv() == "last words"


@pytest.mark.parametrize("size", [10, 100_000])
async def test_a_request_to_a_session_whose_worker_died_as_it_started_ends(tmp_path: Path, size: int) -> None:
    manager = SessionManager(workspace=tmp_path)
    try:
        sid = await manager.create_session()
        manager._sessions[sid].process.kill()
        with pytest.raises(WorkerDiedError):
            await asyncio.wait_for(manager.invoke(sid, "ping", {"long": "x" * size}), 30.0)
    finally:
        await manager.shutdown()
