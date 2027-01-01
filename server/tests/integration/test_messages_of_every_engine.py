"""Whatever engine runs an analysis, the session's messages say what came of it."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tensa.api.app import make_app
from tensa.core.examples import _andes_cases_dir
from tests._engines import need

pytestmark = pytest.mark.integration

_ENGINES = ["andes", "pandapower", "veragrid"]


@pytest.fixture(scope="module")
def session(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[TestClient, str]]:
    cases = _andes_cases_dir()
    assert cases is not None
    workspace = tmp_path_factory.mktemp("messages") / "workspace"
    workspace.mkdir(mode=0o700)
    (workspace / "ieee14.raw").write_bytes((cases / "ieee14" / "ieee14.raw").read_bytes())
    app = make_app(
        workspace=workspace,
        bind_host="127.0.0.1",
        bind_port=8000,
        extra_allowed_hosts=frozenset({"testserver"}),
        extra_allowed_origins=frozenset({"http://testserver", "http://localhost"}),
    )
    with TestClient(app) as client:
        sid = client.post("/api/sessions").json()["session_id"]
        loaded = client.post(f"/api/sessions/{sid}/case", json={"primary_path": "ieee14.raw"})
        assert loaded.status_code == 200, loaded.text
        yield client, sid


def _said(client: TestClient, sid: str, after: int, level: str = "info") -> dict[str, Any]:
    answer = client.get(f"/api/sessions/{sid}/messages?after={after}&level={level}")
    assert answer.status_code == 200, answer.text
    return dict(answer.json())


def test_an_engine_that_fails_in_an_analysis_says_so(session: tuple[TestClient, str]) -> None:
    client, sid = session
    before = _said(client, sid, 0)["last_seq"]
    body = {"routine": "pflow", "engines": _ENGINES, "options": {"max_iterations": 1}}

    ran = client.post(f"/api/sessions/{sid}/analyses", json=body).json()

    failed = {
        entry["engine"]: entry["problem"]["detail"]
        for entry in ran["outcomes"]
        if entry["problem"] is not None
    }
    assert failed
    errors = _said(client, sid, before, "error")["messages"]
    for engine, why in failed.items():
        assert [m["text"] for m in errors if m["engine"] == engine].count(why) == 1
    assert {m["engine"] for m in errors} <= set(_ENGINES)


@pytest.mark.parametrize("engine", _ENGINES)
def test_a_power_flow_that_does_not_converge_says_so(
    session: tuple[TestClient, str], engine: str
) -> None:
    need(engine)
    client, sid = session
    before = _said(client, sid, 0)["last_seq"]

    answer = client.post(
        f"/api/sessions/{sid}/pflow", json={"engine": engine, "max_iterations": 1}
    )

    assert answer.status_code != 200 or not answer.json()["converged"]
    said = _said(client, sid, before, "warning")["messages"]
    assert engine in {m["engine"] for m in said}, said
