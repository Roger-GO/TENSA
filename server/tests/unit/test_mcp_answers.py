"""What the MCP server does to an answer before an agent reads it: it is held to a length,
what was left out is named, and the rest can be read."""

from __future__ import annotations

import io
import json
import re
import urllib.error
from collections.abc import Iterator
from email.message import Message
from typing import Any

import pytest

pytest.importorskip("mcp")

from tensa import mcp_server
from tensa.mcp_server import (
    _MOST_CHARACTERS,
    _KeptOpen,
    _problem_text,
    _Run,
    _run_answer,
    _sized,
    _ToolError,
    read_result,
)


@pytest.fixture(autouse=True)
def _nothing_kept() -> Iterator[None]:
    mcp_server._RESULTS.clear()
    yield
    mcp_server._RESULTS.clear()


def _tool(answer: Any) -> Any:
    return _sized(lambda: answer)()


_TABLES: dict[str, Any] = {
    "a long list of records": {"buses": [{"key": f"bus:{i}", "v": 1.0} for i in range(20_000)]},
    "a list of lists": [[float(i * j) for i in range(300)] for j in range(300)],
    "a dictionary with a line for each element": {f"bus:{i}": {"v": 1.0} for i in range(20_000)},
    "a long text": {"xml": "<bus/>" * 50_000},
    "many series": {"series": [{"of": f"gen:{i}", "y": [0.1] * 5000} for i in range(400)]},
    "deep": {"a": {"b": {"c": [{"d": ["x" * 50] * 900}] * 90}}},
}


@pytest.mark.parametrize("name", _TABLES)
def test_no_answer_is_longer_than_an_agent_can_read(name: str) -> None:
    shown = _tool(_TABLES[name])
    assert len(json.dumps(shown, ensure_ascii=False)) <= _MOST_CHARACTERS
    assert shown["cut"] and shown["result_id"]


def test_what_a_run_found_is_shortened_once_whatever_its_length(monkeypatch: pytest.MonkeyPatch) -> None:
    """What the answer holds beside the result counts: an answer just over the length was
    wrapped again, with its state and its outcomes a level down and a second result_id."""
    run = _Run("r1", "s", {"routine": "tds", "engines": ["andes"]}, 40)
    run.ended.set()
    going = _Run("r2", "s", run.body, 40)
    # Around the length where the result alone fits and the answer does not.
    for spare in range(-40, 400, 20):
        found = {"outcomes": [{"engine": "andes", "said": "x" * (_MOST_CHARACTERS - 60 - spare)}]}
        mcp_server._keep(found, "r1")
        shown = _sized(lambda: _run_answer(run, 0))()
        assert (shown["result_id"], shown["state"]) == ("r1", "ended"), spare
        monkeypatch.setattr(mcp_server, "_api", lambda *_: found)  # noqa: B023
        shown = _sized(lambda: _run_answer(going, 0, True))()
        assert (shown["result_id"], shown["state"]) == ("r2", "running"), spare


def test_a_short_answer_is_given_as_it_is() -> None:
    answer = {"buses": [1, 2, 3]}
    assert _tool(answer) is answer
    assert not mcp_server._RESULTS


@pytest.mark.parametrize("name", ["a long list of records", "a dictionary with a line for each element"])
def test_everything_that_was_cut_can_be_read(name: str) -> None:
    shown = _tool(_TABLES[name])
    (place, length), = shown["cut"].items()
    whole: Any = _TABLES[name] if place == "" else _TABLES[name][place]
    assert length == len(whole)
    read: list[Any] = []
    offset: int | None = 0
    while offset is not None:
        part = read_result(shown["result_id"], place, offset, 5000)
        assert len(json.dumps(part)) <= _MOST_CHARACTERS + 1000
        read += list(part["value"].items() if isinstance(whole, dict) else part["value"])
        offset = part.get("next_offset")
    assert read == (list(whole.items()) if isinstance(whole, dict) else whole)


def test_a_shortened_curve_keeps_its_first_and_its_last_sample() -> None:
    curve = [float(i) for i in range(9001)]
    shown = _tool({"series": {"t": curve, "y": curve}})["answer"]["series"]
    assert shown["t"][0] == 0.0 and shown["t"][-1] == 9000.0
    assert shown["t"] == shown["y"]


def test_a_key_with_a_point_or_a_bracket_is_a_place_like_any_other() -> None:
    odd = {"a.b[0]": ["x" * 90] * 900, 'q"': 1}
    shown = _tool(odd)
    (place, _), = shown["cut"].items()
    assert read_result(shown["result_id"], place)["length"] == 900
    with pytest.raises(_ToolError, match=re.escape("the answer has a.b[0], q")):
        read_result(shown["result_id"], "nothing")


def test_a_result_that_is_gone_says_what_to_do() -> None:
    with pytest.raises(_ToolError, match="run the analysis again"):
        read_result("0123")


def test_a_refusal_keeps_what_the_server_said_beside_its_sentence() -> None:
    missing = [{"need": "dynamics", "detail": "The case has no dynamic models."}]
    said = _problem_text(
        {"title": "Unprocessable Entity", "status": 422, "detail": "not ready", "missing": missing}, 422
    )
    assert "not ready" in said and "The case has no dynamic models." in said


def test_a_session_is_kept_open_until_it_is_closed_or_left(monkeypatch: pytest.MonkeyPatch) -> None:
    """The server closes one that sends nothing for three minutes, which an agent that
    thinks or talks with its user does."""
    asked: list[str] = []

    def answers(request: Any, timeout: float) -> Any:
        asked.append(request.full_url.rpartition("/")[2])
        if asked[-1] == "gone":
            raise urllib.error.HTTPError(request.full_url, 404, "Not Found", Message(), None)
        return io.BytesIO(b"{}")

    monkeypatch.setattr(mcp_server.urllib.request, "urlopen", answers)
    monkeypatch.setattr(_KeptOpen, "_keep", lambda self: None)  # looked at by hand here
    kept = _KeptOpen()
    for name in ("abc", "gone", "left", "closed"):
        kept.add(name)
    kept._used["left"] -= _KeptOpen.AT_MOST_S + 1
    kept.drop("closed")
    kept.look()
    assert asked == ["abc", "gone"]
    kept.look()
    assert asked == ["abc", "gone", "abc"]
    # A tool that names the session starts its hour again.
    kept._used["abc"] -= _KeptOpen.AT_MOST_S + 1
    kept.touch("/sessions/abc/analyses")
    kept.look()
    assert asked[-1] == "abc" and len(asked) == 4
