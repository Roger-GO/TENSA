"""``load_model`` on a time-domain request (spec section 6.3): the request
takes the three values, and the ANDES engine refuses what it does not do
before anything runs."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest
from pydantic import ValidationError

from tensa.api.schemas.tds import TdsRunRequest
from tensa.core import worker
from tensa.core.errors import TdsRequestError
from tensa.core.wrapper import Wrapper

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("value", ["impedance", "power", "as-case", None])
def test_the_request_takes_the_three_load_models(value: str | None) -> None:
    assert TdsRunRequest(tf=1.0, load_model=value).load_model == value


def test_the_request_refuses_another_load_model() -> None:
    with pytest.raises(ValidationError, match="load_model"):
        TdsRunRequest(tf=1.0, load_model="zip")  # type: ignore[arg-type]


@pytest.mark.parametrize("stream", [False, True])
def test_the_andes_engine_refuses_a_load_model_it_does_not_do(
    stream: bool, tmp_path: Path) -> None:
    """Refused first: no case is loaded here, and a run would say that instead."""
    with pytest.raises(TdsRequestError, match="load_model 'as-case' is not available"):
        worker._handle_run_tds(  # noqa: SLF001
            Wrapper(workspace=tmp_path),
            {"tf": 1.0, "load_model": "as-case", "stream": stream},
            threading.Event(),
        )
