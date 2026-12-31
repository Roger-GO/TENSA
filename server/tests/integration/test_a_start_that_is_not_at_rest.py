"""A dynamic analysis whose models cannot take up the power flow says which, and what to change.

The system has a battery whose unit has to take in more reactive power than it can.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tensa.api.app import make_app

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    workspace = tmp_path_factory.mktemp("rest") / "workspace"
    workspace.mkdir(mode=0o700)
    app = make_app(
        workspace=workspace,
        bind_host="127.0.0.1",
        bind_port=8000,
        extra_allowed_hosts=frozenset({"testserver"}),
        extra_allowed_origins=frozenset({"http://testserver", "http://localhost"}),
    )
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def session(client: TestClient) -> Iterator[str]:
    session: str = client.post("/api/sessions").json()["session_id"]
    yield session
    client.delete(f"/api/sessions/{session}")


def _built(client: TestClient, session: str, *, volts: float, q_min: float) -> None:
    """A machine on bus 1 and a battery on bus 2, set to ``volts`` and with ``q_min`` MVAr."""

    def add(model: str, **params: Any) -> None:
        answer = client.post(f"/api/sessions/{session}/elements", json={"model": model, "params": params})
        assert answer.status_code == 201, answer.text

    started = client.post(f"/api/sessions/{session}/blank", json={"base_mva": 10.0, "replace": True})
    assert started.status_code == 201, started.text
    add("Bus", idx=1, name="Plant", Vn=11.0)
    add("Bus", idx=2, name="Field", Vn=11.0)
    add("Line", idx="L", bus1=1, bus2=2, r=0.01, x=0.1, b=0.0, Vn1=11.0, Vn2=11.0)
    add("Slack", idx="S", bus=1, v0=1.02, Vn=11.0, Sn=5.0)
    add("PV", idx="B", name="Storage", bus=2, p0=0.05, v0=volts, Vn=11.0, Sn=2.0, qmin=q_min / 10, qmax=0.08)
    add("PQ", idx="P", bus=2, p0=0.2, q0=0.0, Vn=11.0)
    add("GENCLS", idx="G", bus=1, gen="S", Sn=5.0, Vn=11.0, M=6.0, D=1.0, xd1=0.3)
    add("ESD1", idx="E", name="Battery", bus=2, gen="B", Sn=2.0, En=4.0, pqflag=1)


def _notes(client: TestClient, session: str, routine: str) -> tuple[str, list[str]]:
    options = {"t_end": 0.5} if routine == "tds" else {}
    answer = client.post(
        f"/api/sessions/{session}/analyses",
        json={"routine": routine, "engines": ["andes"], "options": options},
    )
    assert answer.status_code == 200, answer.text
    [outcome] = answer.json()["outcomes"]
    assert outcome["ran"], outcome["problem"]
    return outcome["document"]["status"], [note for note in outcome["notes"] if "at rest" in note]


@pytest.mark.parametrize(
    ("volts", "who"),
    [
        # Every equation of the battery holds, and what it gives is not what its bus takes.
        (1.0, "Storage (gen:2-1)"),
        # The current it would need is more than it can carry.
        (0.98, "the ESD1 Battery (gen:2-1/renewable)"),
    ],
)
def test_the_unit_that_is_past_its_limit_is_named(
    client: TestClient, session: str, volts: float, who: str
) -> None:
    _built(client, session, volts=volts, q_min=-0.5)
    status, run = _notes(client, session, "tds")
    assert status == "failed"
    assert _notes(client, session, "eig")[1] == run
    [said] = run
    assert f"relied on: {who} cannot take up" in said
    assert "The power flow has Storage (gen:2-1) give -" in said
    assert "its limit is -0.5 MVAr: change its voltage set point or the limit." in said


def test_a_start_at_rest_says_nothing(client: TestClient, session: str) -> None:
    _built(client, session, volts=1.0185, q_min=-0.5)
    for routine, status in (("tds", "completed"), ("eig", "completed")):
        assert _notes(client, session, routine) == (status, [])
