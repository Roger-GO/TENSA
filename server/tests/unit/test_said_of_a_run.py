"""What a run of an engine leaves in the messages of the session."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from tensa.api.analysis_runs import EngineAnalysisOutcome, said_of_a_run
from tensa.core.messages import MessageLog
from tensa.core.session.calculate import _say
from tensa.core.session.registry import _said_by


def _outcome(**given: Any) -> EngineAnalysisOutcome:
    values: dict[str, Any] = {
        "engine": "veragrid",
        "ran": True,
        "seconds": 1.0,
        "document": SimpleNamespace(status="completed"),
        "problem": None,
        "notes": [],
    }
    return EngineAnalysisOutcome(**{**values, **given})


def test_a_run_that_failed_says_why_as_an_error() -> None:
    failed = _outcome(ran=False, document=None, problem={"detail": "did not converge"})

    assert said_of_a_run(failed) == [("error", "did not converge")]


def test_what_was_assumed_is_information_and_a_model_left_out_a_warning() -> None:
    ran = _outcome(notes=["taken as 1 pu", "goes without the PSS"], model_notes=["goes without the PSS"])

    assert said_of_a_run(ran) == [("info", "taken as 1 pu"), ("warning", "goes without the PSS")]


@pytest.mark.parametrize(
    "early",
    [{"document": SimpleNamespace(status="failed")}, {"out_of_step": SimpleNamespace()}],
)
def test_a_run_that_ended_early_warns_of_it(early: dict[str, Any]) -> None:
    ran = _outcome(notes=["stopped at 2 s", "taken as 1 pu"], **early)

    assert said_of_a_run(ran) == [("warning", "stopped at 2 s"), ("info", "taken as 1 pu")]


def test_a_run_is_not_told_twice_what_the_engine_said_itself() -> None:
    sess: Any = SimpleNamespace(messages=MessageLog())
    _say(sess, "andes", "pflow", [("error", "an earlier run")], 0)
    before = sess.messages.last()
    sess.messages.extend([{"time": 1.0, "logger": "andes", "source": "run_pflow", "level": "error", "engine": "andes", "text": "did not converge"}])

    _say(sess, "andes", "pflow", [("error", "did not converge"), ("info", "an earlier run")], before)

    told = [(m.engine, m.source, m.text) for m in sess.messages.page().messages]
    assert told == [
        ("andes", "pflow", "an earlier run"),
        ("andes", "run_pflow", "did not converge"),
        ("andes", "pflow", "an earlier run"),
    ]


@pytest.mark.parametrize(
    ("owner", "logger", "source", "said_by"),
    [
        (None, "tensa.notice", "load_case", ""),
        (None, "tensa.notice", "run_pflow", "andes"),
        (None, "andes.system", "load_case", "andes"),
        ("home", "tensa.notice", "load_exchange", "andes"),
    ],
)
def test_what_is_said_outside_a_run_of_an_engine_is_tensas(
    owner: str | None, logger: str, source: str, said_by: str
) -> None:
    sess: Any = SimpleNamespace(owner_id=owner, engine="andes")

    assert _said_by(sess, {"logger": logger, "source": source}) == said_by
