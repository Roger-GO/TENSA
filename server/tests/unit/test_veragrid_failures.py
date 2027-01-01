"""What a person reads when VeraGrid's program stops where it should not."""

from __future__ import annotations

from typing import Any

import pytest

from tensa.core.errors import AndesAppError, ElementValidationError
from tensa.engines.veragrid import runtime
from tensa.engines.veragrid.runtime import veragrid_runtime


def _asked(monkeypatch: pytest.MonkeyPatch, op: str, args: dict[str, Any], error: Exception) -> str:
    def stop(*_args: Any, **_kwargs: Any) -> None:
        raise error

    monkeypatch.setitem(runtime._HANDLERS, op, stop)
    monkeypatch.setattr(runtime, "_handle_run_tds", stop)
    engine = veragrid_runtime()
    with pytest.raises(AndesAppError) as caught:
        engine.dispatch(engine.make_state(None, "test", None), op, args, None, None, None)
    return str(caught.value)


@pytest.mark.parametrize(
    ("op", "args", "error", "said"),
    [
        ("run_tds", {}, AssertionError(), "did not finish the time-domain run: its program stopped in stop"),
        ("run_eig", {}, KeyError("TmPu"), "did not finish the eigenvalue analysis: its program stopped"),
        ("run_pflow", {}, RuntimeError("the matrix is singular."), "the power flow: the matrix is singular. Look"),
        ("run_routine", {"routine": "cpf"}, IndexError(), "the study 'Continuation power flow': its program"),
    ],
)  # fmt: skip
def test_a_failure_is_one_sentence_and_what_to_try(
    monkeypatch: pytest.MonkeyPatch, op: str, args: dict[str, Any], error: Exception, said: str
) -> None:
    message = _asked(monkeypatch, op, args, error)
    assert said in message
    assert message.endswith("another engine.")
    assert "\\" not in message
    assert "C:" not in message


def test_a_refusal_keeps_its_own_words(monkeypatch: pytest.MonkeyPatch) -> None:
    refusal = ElementValidationError("bus:9 is not in the case")
    assert _asked(monkeypatch, "run_pflow", {}, refusal) == "bus:9 is not in the case"
