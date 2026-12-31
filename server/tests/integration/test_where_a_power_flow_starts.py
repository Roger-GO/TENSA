"""Every engine finds the state of a network whose stored voltages say nothing of it.

A transformer turns the phase by 150 degrees. Behind it are a load and a line that is open at its
far end. By hand, with ``E`` at the source, ``X`` between it and the load and ``P`` drawn at
unity power factor, the voltage at the load is the larger root of ``V^4 - E^2 V^2 + X^2 P^2 = 0``,
and a line that carries nothing has the voltage of its other end.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tensa.api.app import make_app
from tensa.engines.sienna.environment import sienna_unavailable_reason

pytestmark = pytest.mark.integration

_E, _X, _P, _TURN = 1.0, 0.2, 0.5, 150.0
_V = math.sqrt((_E**2 + math.sqrt(_E**4 - 4.0 * (_X * _P) ** 2)) / 2.0)
_ANGLE = -_TURN - math.degrees(math.asin(_P * _X / (_E * _V)))

_LOW = [3, 4, 5]
#: What the case stores for the buses behind the transformer.
_STORED: dict[str, dict[int, dict[str, float]]] = {
    "nothing": {},
    "all_but_the_open_end": {n: {"v_pu": _V, "angle_deg": _ANGLE} for n in (3, 4)},
    "one_and_zero_everywhere": {n: {"v_pu": 1.0, "angle_deg": 0.0} for n in _LOW},
}


def _document(stored: dict[int, dict[str, float]]) -> dict[str, Any]:
    line = {"ckt": "1", "x_pu": 0.05, "r_pu": 0.0}
    return {
        "tensa_case": 1, "name": "turned", "base_mva": 100.0, "freq_hz": 50.0,
        "buses": [
            {"key": f"bus:{n}", "number": n, "name": f"B{n}", "vn_kv": 110.0 if n == 1 else 20.0,
             "type": "ref" if n == 1 else "pq", **stored.get(n, {})}
            for n in (1, *_LOW)
        ],
        "transformers": [{"key": "branch:1-3-1", "from": 1, "to": 3, "ckt": "1", "r_pu": 0.0,
                          "x_pu": _X - 0.05, "rate_mva": 100.0, "tap": 1.0, "shift_deg": _TURN}],
        "lines": [{"key": "branch:3-4-1", "from": 3, "to": 4, **line},
                  {"key": "branch:4-5-1", "from": 4, "to": 5, **line}],
        "generators": [{"key": "gen:1-1", "bus": 1, "id": "1", "v_set_pu": _E, "angle_set_deg": 0.0}],
        "loads": [{"key": "load:4-1", "bus": 4, "id": "1", "p_mw": 100.0 * _P, "q_mvar": 0.0}],
    }  # fmt: skip


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    workspace = tmp_path_factory.mktemp("start") / "workspace"
    workspace.mkdir(mode=0o700)
    for name, stored in _STORED.items():
        (workspace / f"{name}.json").write_text(json.dumps(_document(stored)), encoding="utf-8")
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


def _holds(client: TestClient, session: str, engine: str, name: str) -> None:
    loaded = client.post(f"/api/sessions/{session}/case", json={"primary_path": f"{name}.json"})
    assert loaded.status_code == 200, loaded.text
    answer = client.post(
        f"/api/sessions/{session}/analyses", json={"routine": "pflow", "engines": [engine]}
    )
    assert answer.status_code == 200, answer.text
    [outcome] = answer.json()["outcomes"]
    assert outcome["ran"], outcome["problem"]
    # Asked again it starts from the case again, not from where the last one started or ended.
    [again] = client.post(
        f"/api/sessions/{session}/analyses", json={"routine": "pflow", "engines": [engine]}
    ).json()["outcomes"]
    assert again["notes"] == outcome["notes"]
    assert again["document"]["tables"] == outcome["document"]["tables"]
    buses = {row["key"]: row for row in outcome["document"]["tables"]["pflow"]["buses"]}
    for key in ("bus:4", "bus:5"):
        assert buses[key]["v_pu"] == pytest.approx(_V, abs=1e-5)
        turned = math.degrees(buses[key]["angle_rad"]) - _ANGLE
        assert math.remainder(turned, 360.0) == pytest.approx(0.0, abs=1e-3)


@pytest.mark.parametrize("name", _STORED)
@pytest.mark.parametrize("engine", ["andes", "pandapower", "veragrid"])
def test_the_state_by_hand_is_found(client: TestClient, session: str, engine: str, name: str) -> None:
    _holds(client, session, engine, name)


@pytest.mark.sienna
@pytest.mark.skipif(sienna_unavailable_reason() is not None, reason="Sienna is not set up here")
@pytest.mark.parametrize("name", _STORED)
def test_the_state_by_hand_is_found_in_sienna(client: TestClient, session: str, name: str) -> None:
    _holds(client, session, "sienna", name)
