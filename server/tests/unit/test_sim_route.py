"""Route tests of ``POST /sessions/{id}/sim`` with a stubbed manager."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import NoCaseLoadedError, SiennaError
from tensa.core.session import SessionExpiredError, WorkerError
from tensa.engines.sienna.dispatch import NO_COST_DATA_MESSAGE
from tensa.engines.sienna.sim import SimRequestError
from tests._manager import ScriptedManager, client_over

pytestmark = pytest.mark.unit


def _payload() -> dict[str, Any]:
    """A recorded worker payload: the stages keyed by the PowerSystems name,
    the keys lookup covering the two generators."""
    return {
        "status": "completed",
        "network_model": "copper_plate",
        "base_mva": 100.0,
        "interval_minutes": 60,
        "stages": [
            {
                "name": "DA",
                "kind": "uc",
                "resolution_minutes": 60,
                "steps": 24,
                "horizon_hours": 24,
                "objective": 29600.0,
                "commitment": {
                    "gen-1": {"bus": 1, "id": "1", "values": [0.0, 1.0, 1.0] + [0.0] * 21},
                    "gen-2": {"bus": 2, "id": "1", "values": [1.0] * 24},
                },
                "dispatch": {
                    "gen-1": {"bus": 1, "id": "1", "values": [0.0, 120.0, 150.0] + [0.0] * 21},
                    "gen-2": {"bus": 2, "id": "1", "values": [40.0, 0.0, 0.0] + [40.0] * 21},
                },
            },
            {
                "name": "RT",
                "kind": "dispatch",
                "resolution_minutes": 15,
                "steps": 96,
                "horizon_hours": 1,
                "objective": 29100.0,
                "commitment": {},
                "dispatch": {
                    "gen-1": {"bus": 1, "id": "1", "values": [0.0] * 96},
                    "gen-2": {"bus": 2, "id": "1", "values": [40.0] * 96},
                },
            },
        ],
        "slacks": [],
        "store_dir": "sim-20260101-000000",
        "keys": {"generator": {"gen-1": "gen:1-1", "gen-2": "gen:2-1"}},
        "notes": [],
    }


def _worker_error(exc: Exception) -> WorkerError:
    return WorkerError(type(exc).__name__, str(exc))


def _body() -> dict[str, Any]:
    return {"load_profile": [0.5] * 96, "network_model": "copper_plate"}


def test_sim_200_keyed_by_neutral_key(tmp_path: Path) -> None:
    manager = ScriptedManager(answer=_payload())
    client = client_over(manager, tmp_path)
    response = client.post("/api/sessions/s1/sim", json=_body())
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["engine"] == "sienna"
    assert body["interval_minutes"] == 60
    assert manager.calls == [("s1", "run_sim", _body())]
    da, rt = body["stages"]
    # The response model keys the generators by their neutral key, with the
    # idx inside each entry and the id from the key.
    assert set(da["commitment"]) == {"gen:1-1", "gen:2-1"}
    assert da["commitment"]["gen:1-1"]["idx"] == "gen-1"
    assert da["commitment"]["gen:1-1"]["id"] == "1"
    assert da["commitment"]["gen:1-1"]["values"][:4] == [0.0, 1.0, 1.0, 0.0]
    assert da["dispatch"]["gen:2-1"]["values"][:4] == [40.0, 0.0, 0.0, 40.0]
    assert rt["commitment"] == {}
    assert rt["dispatch"]["gen:1-1"]["values"] == [0.0] * 96
    assert da["objective"] == 29600.0
    assert rt["objective"] == 29100.0
    # The store folder is the session's own and is not part of the answer.
    assert "store_dir" not in body


def test_sim_an_unkeyed_generator_keeps_its_name(tmp_path: Path) -> None:
    payload = _payload()
    payload["stages"][1]["dispatch"]["gen-9"] = {
        "bus": 9, "id": "9", "values": [1.0] * 96,
    }
    client = client_over(ScriptedManager(answer=payload), tmp_path)
    response = client.post("/api/sessions/s1/sim", json=_body())
    assert response.status_code == 200, response.text
    dispatch = response.json()["stages"][1]["dispatch"]
    assert dispatch["gen-9"] == {"bus": 9, "id": "9", "idx": "gen-9", "values": [1.0] * 96}


def test_sim_rejects_a_short_profile_422(tmp_path: Path) -> None:
    manager = ScriptedManager(answer=_payload())
    client = client_over(manager, tmp_path)
    response = client.post("/api/sessions/s1/sim", json={"load_profile": [1.0] * 95})
    assert response.status_code == 422
    assert manager.calls == []


def test_sim_rejects_an_extra_field_422(tmp_path: Path) -> None:
    manager = ScriptedManager(answer=_payload())
    client = client_over(manager, tmp_path)
    response = client.post("/api/sessions/s1/sim", json={**_body(), "stages": 2})
    assert response.status_code == 422
    assert manager.calls == []


def test_sim_rejects_a_bad_network_model_422(tmp_path: Path) -> None:
    manager = ScriptedManager(answer=_payload())
    client = client_over(manager, tmp_path)
    response = client.post("/api/sessions/s1/sim", json={"load_profile": [1.0] * 96, "network_model": "ac"})
    assert response.status_code == 422
    assert manager.calls == []


def test_no_cost_data_maps_to_422(tmp_path: Path) -> None:
    """The verbatim-message contract the route and the Julia module share: a
    SiennaError whose detail is exactly NO_COST_DATA_MESSAGE is a 422 with
    that detail. The two copies are pinned together by this test, which sends
    this exact text through the worker."""
    error = _worker_error(SiennaError(NO_COST_DATA_MESSAGE))
    client = client_over(ScriptedManager(error=error), tmp_path)
    response = client.post("/api/sessions/s1/sim", json=_body())
    assert response.status_code == 422
    assert response.json()["detail"] == NO_COST_DATA_MESSAGE


def test_an_engine_without_it_is_a_409_that_names_those_with_it(tmp_path: Path) -> None:
    manager = ScriptedManager()
    client = client_over(manager, tmp_path)
    response = client.post("/api/sessions/s1/sim", json={**_body(), "engine": "andes"})
    assert response.status_code == 409
    told = response.json()
    assert told["category"] == "engine_unsupported"
    assert "sienna" in told["engines_with_op"] and "andes" not in told["engines_with_op"]
    assert manager.calls == []


def test_sim_request_error_is_422(tmp_path: Path) -> None:
    error = _worker_error(
        SimRequestError("load_profile is all zero; the day has no load to serve")
    )
    client = client_over(ScriptedManager(error=error), tmp_path)
    response = client.post("/api/sessions/s1/sim", json=_body())
    assert response.status_code == 422
    assert response.json()["detail"] == "load_profile is all zero; the day has no load to serve"


def test_unknown_session_404(tmp_path: Path) -> None:
    client = client_over(ScriptedManager(error=SessionExpiredError("session s1 is not open")), tmp_path)
    response = client.post("/api/sessions/s1/sim", json=_body())
    assert response.status_code == 404


def test_no_case_409(tmp_path: Path) -> None:
    client = client_over(ScriptedManager(error=_worker_error(NoCaseLoadedError("no case has been loaded"))), tmp_path)
    response = client.post("/api/sessions/s1/sim", json=_body())
    assert response.status_code == 409


def test_a_solve_failure_is_502(tmp_path: Path) -> None:
    error = _worker_error(SiennaError("the simulation did not solve: NUMERICAL_ERROR"))
    client = client_over(ScriptedManager(error=error), tmp_path)
    response = client.post("/api/sessions/s1/sim", json=_body())
    assert response.status_code == 502
    assert response.json()["detail"] == "the simulation did not solve: NUMERICAL_ERROR"
