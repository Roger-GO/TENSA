"""A refusal says what to send instead: the names there are, what is missing, where a value
belongs. Each case here answered with a bare name, an answer from the wrong layer, or was
taken and failed later inside an engine."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tensa.api.app import make_app
from tests._exchange import andes_case

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    workspace = tmp_path_factory.mktemp("refusals") / "ws"
    workspace.mkdir(mode=0o700)
    (workspace / "ieee14.xlsx").write_bytes(andes_case("ieee14/ieee14_full.xlsx").read_bytes())
    app = make_app(
        workspace=workspace, bind_host="127.0.0.1", bind_port=8000,
        extra_allowed_hosts=frozenset({"testserver"}),
        extra_allowed_origins=frozenset({"http://testserver"}),
    )
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def session(client: TestClient) -> str:
    name: str = client.post("/api/sessions", json={}).json()["session_id"]
    loaded = client.post(f"/api/sessions/{name}/case", json={"primary_path": "ieee14.xlsx"})
    assert loaded.status_code == 200, loaded.text
    return name


def _refused(response: Any, status: int, *words: str) -> None:
    assert response.status_code == status, response.text
    detail = response.json()["detail"]
    assert isinstance(detail, str)
    for word in words:
        assert word in detail, detail


_FAULT = {"kind": "bus_fault", "bus": "bus:4", "t_on": 0.1, "t_clear": 0.2, "r_pu": 0, "x_pu": 0.1}


@pytest.mark.parametrize(
    ("body", "words"),
    [
        ({"routine": "powerflow", "engines": ["andes"]},
         ("did you mean 'pflow'?", "The analyses are pflow, dcpf")),
        ({"routine": "pflow", "engines": ["psse"]}, ("psse", "andes, sienna, pandapower, veragrid")),
        ({"routine": "cpf", "engines": ["pandapower"]}, ("pandapower has no", "andes, ")),
        ({"routine": "pflow"}, ("engines is required",)),
        ({"routine": "tds", "engines": ["andes"], "options": {"tf": 5}}, ("'tf'", "t_end, step")),
        ({"routine": "short_circuit", "engines": ["pandapower"], "options": {"buses": ["bus:99"]}},
         ("bus:99", "bus:1")),
        ({"routine": "short_circuit", "engines": ["pandapower"], "options": {"buses": ["4"]}},
         ("bus:4",)),
        ({"routine": "short_circuit", "engines": ["pandapower"],
          "options": {"buses": ["branch:1-2-1"]}}, ("branch:1-2-1", "bus")),
        ({"routine": "pflow", "engines": ["pandapower"], "options": {"method": "iwamoto"}},
         ("engine_options", '{"pandapower": {"method": ...}}')),
        ({"routine": "tds", "engines": ["andes"], "engine_options": {"andes": {"t_end": 1}}},
         ("send it in options",)),
        ({"routine": "pflow", "engines": ["andes"], "disturbances": [_FAULT]},
         ("takes no disturbances; tds does",)),
        ({"routine": "tds", "engines": ["andes"], "disturbances": [{**_FAULT, "bus": "bus:99"}]},
         ("disturbance 1 (bus_fault)", "bus:99")),
        ({"routine": "tds", "engines": ["andes"],
          "disturbances": [{"kind": "bus_fault", "bus": "bus:4"}]}, ("t_on", "t_clear", "x_pu")),
    ],
)
def test_a_run_is_refused_before_an_engine_starts(
    client: TestClient, session: str, body: dict[str, Any], words: tuple[str, ...]
) -> None:
    _refused(client.post(f"/api/sessions/{session}/analyses", json=body), 422, *words)
    jobs = client.get(f"/api/sessions/{session}/jobs?kind=analysis").json()
    assert jobs == []


def test_the_listing_says_what_the_options_can_name(client: TestClient, session: str) -> None:
    listing = client.get(f"/api/sessions/{session}/analyses").json()
    assert listing["elements"]["bus"]["count"] == 14
    assert listing["elements"]["bus"]["first"][0] == "bus:1"
    assert {row["kind"] for row in listing["disturbances"]} >= {"bus_fault", "branch_trip"}
    assert all(row["result"] for row in listing["analyses"])


def test_a_device_on_nothing_is_refused_and_leaves_the_case_as_it_was(
    client: TestClient, session: str
) -> None:
    """It was added, and the next run failed for good with a message of ANDES's setup."""
    base = f"/api/sessions/{session}"
    _refused(
        client.post(f"{base}/elements", json={"model": "PQ", "params": {"bus": 77, "p0": 1, "q0": 0}}),
        422, "PQ.bus: the case has no bus 77", "It has 1, 2,",
    )
    _refused(client.put(f"{base}/elements/PQ/PQ_1", json={"params": {"bus": 77}}), 422, "77")
    _refused(
        client.post(f"{base}/disturbances", json={"disturbances": [
            {"kind": "fault", "bus_idx": "77", "tf": 1.0, "tc": 1.1}
        ]}),
        422, "no Bus with idx '77'",
    )
    _refused(
        client.post(f"{base}/disturbances", json={"disturbances": [
            {"kind": "alter", "model": "PQ", "dev_idx": "PQ_1", "src": "power", "t": 1.0,
             "method": "+", "amount": 0.1}
        ]}),
        422, "PQ has no parameter 'power'", "Ppf",
    )
    solved = client.post(f"{base}/pflow", json={})
    assert solved.status_code == 200 and solved.json()["converged"], solved.text


def test_what_is_not_there_says_how_to_find_what_is(client: TestClient, session: str) -> None:
    _refused(client.get("/api/sessions/gone/analyses"), 404, "Create a session and load the case again")
    _refused(
        client.post(f"/api/sessions/{session}/case", json={"primary_path": "none.raw"}),
        400, "GET /api/workspace/files",
    )
    _refused(
        client.post(f"/api/sessions/{session}/case", json={"path": "ieee14.xlsx"}),
        422, "primary_path is required",
    )
