"""``POST /tds`` says why a run could not begin, and names no step that would lose work.

A setup that failed leaves the case as it was, and the next run builds another System from it,
so there is nothing to reload. A refused request value (``TdsRequestError``) has nothing to
recover from either.
"""

from __future__ import annotations

import pytest

from tensa.api.error_mapping import map_worker_error
from tensa.core.errors import SetupFailedError, TdsRequestError
from tensa.core.session import WorkerError


def _rest_message(detail: str) -> str:
    """The text a REST caller gets for ``SetupFailedError(detail)``, built the
    way the worker reports it: the error's ``str`` over the Pipe."""
    error = map_worker_error(WorkerError("SetupFailedError", str(SetupFailedError(detail))))
    assert error.status_code == 422
    body = error.detail
    assert isinstance(body, dict)
    message = body["detail"]
    assert isinstance(message, str)
    return message


@pytest.mark.unit
@pytest.mark.parametrize(
    "detail",
    [
        "QNDF cannot replace the trapezoidal integrator of a System that has "
        "already taken time-domain steps, in a run or in a snapshot taken after one",
        "power flow did not converge; TDS cannot begin",
    ],
)
def test_a_setup_failure_is_its_reason_and_no_reload(detail: str) -> None:
    message = _rest_message(detail)
    assert message == f"ANDES setup() failed: {detail}"
    assert "reload" not in message.lower()


@pytest.mark.unit
def test_other_categories_are_not_given_a_reload_hint() -> None:
    error = map_worker_error(WorkerError("no-case-loaded", "no case is loaded"))
    assert error.status_code == 409
    assert isinstance(error.detail, dict)
    assert error.detail["detail"] == "no case is loaded"


@pytest.mark.unit
@pytest.mark.parametrize(
    "detail",
    [
        "step size 'h' must be a finite number greater than 0, got 0.0",
        "TDS override 'fixt' must be 0 (variable step) or 1 (fixed step), got 3.0",
        "unknown TDS override key 'bogus'; expected a wrapper-canonical alias",
    ],
)
def test_a_refused_request_value_is_a_plain_422_with_no_reload_to_offer(detail: str) -> None:
    """Nothing was written to the System, so the response is the refusal alone:
    no ``setup()`` prefix, no hint to reload, and no ``recovery`` action for the
    web UI to turn into a Reload button."""
    error = map_worker_error(WorkerError("TdsRequestError", str(TdsRequestError(detail))))
    assert error.status_code == 422
    body = error.detail
    assert isinstance(body, dict)
    assert body["detail"] == detail
    assert body["recovery"] is None
    assert "reload" not in body["detail"].lower()
