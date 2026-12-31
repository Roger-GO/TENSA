"""Unit tests for the Sienna warm-up: it runs at most once per worker, runs a
small case through load, topology and power flow on a throwaway state, never
fails the worker, and is no part of warming ANDES."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any

import pytest

from tensa.engines.sienna import runtime as sienna_runtime_module
from tensa.engines.sienna.state import SiennaState
from tests._sienna import StandInBridge


@pytest.fixture
def bridge(monkeypatch: pytest.MonkeyPatch) -> StandInBridge:
    """The bridge the warm-up starts."""
    made = StandInBridge()
    monkeypatch.setattr(sienna_runtime_module, "JuliaBridge", lambda: made)
    return made


def test_warm_up_loads_topologises_and_solves(bridge: StandInBridge) -> None:
    sienna_runtime_module._warm_up()  # noqa: SLF001
    assert bridge.started
    # The order a user's first requests make: load, topology, power flow.
    calls = [name for name, _, _ in bridge.calls]
    assert calls.index("build_case") < calls.index("topology") < calls.index("pflow")
    (case,) = bridge.documents()
    assert (len(case["buses"]), len(case["lines"]), len(case["generators"]), len(case["loads"])) == (2, 1, 1, 1)


def test_warm_up_says_nothing_of_its_case_to_the_user(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The notice logger is what the worker's capture hands to the first reply,
    so nothing the warm-up case logs there may reach it; and the logger is on
    again afterwards for the user's own case."""
    from tensa.core.messages import NOTICE_LOGGER

    class NotingBridge(StandInBridge):
        def report(self, session: Any) -> dict[str, Any]:
            super().report(session)
            return {
                "unsupported": [],
                "notes": [{"level": "warning", "text": "a note about the warm-up case"}],
            }

    bridge = NotingBridge()
    monkeypatch.setattr(sienna_runtime_module, "JuliaBridge", lambda: bridge)
    with caplog.at_level(logging.DEBUG, logger=NOTICE_LOGGER):
        sienna_runtime_module._warm_up()  # noqa: SLF001
        assert bridge.called("pflow")
        assert [r for r in caplog.records if r.name == NOTICE_LOGGER] == []
        assert logging.getLogger(NOTICE_LOGGER).disabled is False
        logging.getLogger(NOTICE_LOGGER).warning("the user's own case")
    assert [r.getMessage() for r in caplog.records if r.name == NOTICE_LOGGER] == [
        "the user's own case"
    ]


def test_the_warm_up_line_goes_to_the_logger_the_capture_hands_on() -> None:
    """The line that says Julia was warmed is written where the worker's capture
    listens, or it never reaches the session's messages."""
    import inspect

    from tensa.core import worker
    from tensa.core.messages import CAPTURED_LOGGERS, NOTICE_LOGGER

    assert NOTICE_LOGGER in CAPTURED_LOGGERS
    source = inspect.getsource(worker.worker_main)
    assert "The Sienna engine was started and warmed up in" in source
    assert "_notices.info(" in source
    assert worker._notices.name == NOTICE_LOGGER  # noqa: SLF001
    assert 'logging.getLogger("tensa.worker").info(' not in source


def test_the_warm_up_reads_no_case_file(
    monkeypatch: pytest.MonkeyPatch, bridge: StandInBridge
) -> None:
    """Its case is a document it makes, so it needs no other engine and no file of one."""

    def read(*_: Any) -> None:
        raise AssertionError("a file was read")

    monkeypatch.setattr("tensa.engines.open_file.read_case_file", read)
    monkeypatch.setattr("tensa.core.examples._andes_cases_dir", read)
    sienna_runtime_module._warm_up()  # noqa: SLF001
    assert bridge.called("pflow")


def test_warm_up_failure_is_swallowed(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    class Boom:
        def start(self) -> None:
            raise RuntimeError("boom")

    monkeypatch.setattr(sienna_runtime_module, "JuliaBridge", lambda: Boom())
    with caplog.at_level(logging.WARNING, logger="tensa.sienna"):
        sienna_runtime_module._warm_up()  # noqa: SLF001
    assert any(
        "could not warm Julia ahead of the first op" in r.getMessage()
        for r in caplog.records
    )


def test_warmup_failure_after_start_is_swallowed(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    class BadPflow(StandInBridge):
        def pflow(self, session: Any, **options: Any) -> dict[str, Any]:
            raise RuntimeError("no solve")

    bridge = BadPflow()
    monkeypatch.setattr(sienna_runtime_module, "JuliaBridge", lambda: bridge)
    with caplog.at_level(logging.WARNING, logger="tensa.sienna"):
        sienna_runtime_module._warm_up()  # noqa: SLF001
    assert bridge.started
    assert any(
        "could not warm Julia ahead of the first op" in r.getMessage()
        for r in caplog.records
    )


def test_warm_up_releases_the_session(
    monkeypatch: pytest.MonkeyPatch, bridge: StandInBridge
) -> None:
    """The Julia session the warm-up opened is gone with its directory: the
    state the warm-up used holds no case once it returns."""
    states: list[SiennaState] = []
    real_state = sienna_runtime_module.SiennaState

    class NotingState(real_state):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            states.append(self)  # before super().__init__ may raise is fine here
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(sienna_runtime_module, "SiennaState", NotingState)
    sienna_runtime_module._warm_up()  # noqa: SLF001
    assert len(states) == 1
    # The temporary workspace is gone, so the session object cannot be reached
    # again; the state itself is dropped by the warm-up (only the test holds it).
    assert states[0]._workspace is not None  # noqa: SLF001
    assert not Path(states[0]._workspace).exists()  # noqa: SLF001


def test_warming_andes_imports_no_julia() -> None:
    """Creating an ANDES runtime and warming it up imports neither juliacall
    nor the Sienna bridge."""
    from tensa.core.worker import andes_runtime

    sys.modules.pop("juliacall", None)
    sys.modules.pop("tensa.engines.sienna.bridge", None)
    runtime = andes_runtime()
    runtime.warm_up()
    assert "juliacall" not in sys.modules
    assert "tensa.engines.sienna.bridge" not in sys.modules


def test_state_versions_are_cached() -> None:
    class Counting(StandInBridge):
        asked = 0

        def versions(self) -> dict[str, Any]:
            self.asked += 1
            return {"julia": "1.13.4"}

    bridge = Counting()
    state = SiennaState(None, None, None, bridge=bridge)
    first = state.versions()
    second = state.versions()
    assert bridge.asked == 1
    assert first == {"julia": "1.13.4"}
    assert second == first
    # A copy, not the cached dict itself.
    first["julia"] = "changed"
    assert state.versions()["julia"] == "1.13.4"


def test_state_versions_survive_a_bridge_failure(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class NoVersions(StandInBridge):
        def versions(self) -> dict[str, Any]:
            raise RuntimeError("x")

    state = SiennaState(None, None, None, bridge=NoVersions())
    with caplog.at_level(logging.WARNING, logger="tensa.sienna"):
        assert state.versions() == {}
    assert any("could not read the Sienna versions" in r.getMessage() for r in caplog.records)
