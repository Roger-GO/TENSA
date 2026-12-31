"""Route tests of ``GET /sessions/{id}/network-matrix`` with a stubbed manager."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import NoCaseLoadedError
from tensa.core.session import SessionExpiredError, WorkerError
from tensa.engines import engine_capabilities, engines_with_op
from tensa.engines.sienna.state import (
    NetworkMatrixKindError,
    NetworkMatrixTooLargeError,
)
from tests._manager import ScriptedManager, client_over


def _ptdf_payload() -> dict[str, Any]:
    return {
        "kind": "ptdf",
        "n_rows": 3,
        "n_cols": 3,
        "n_entries": 9,
        "complex": False,
        "base_mva": 100.0,
        "rows": [
            {"from": 1, "to": 2, "keys": ["branch:1-2-1"]},
            {"from": 2, "to": 3, "keys": ["branch:2-3-1"]},
            {"from": 1, "to": 3, "keys": ["branch:1-3-1"]},
        ],
        "cols": [
            {"bus": 1, "key": "bus:1"},
            {"bus": 2, "key": "bus:2"},
            {"bus": 3, "key": "bus:3"},
        ],
        "ref_buses": ["bus:1"],
        "distributed_slack": False,
        "values": [
            [0.0, -2.0 / 3.0, -1.0 / 3.0],
            [0.0, 1.0 / 3.0, -1.0 / 3.0],
            [0.0, -1.0 / 3.0, -2.0 / 3.0],
        ],
    }


def _ybus_payload() -> dict[str, Any]:
    return {
        "kind": "ybus",
        "n_rows": 3,
        "n_cols": 3,
        "n_entries": 3,
        "complex": True,
        "base_mva": 100.0,
        "rows": [
            {"bus": 1, "key": "bus:1"},
            {"bus": 2, "key": "bus:2"},
            {"bus": 3, "key": "bus:3"},
        ],
        "cols": [
            {"bus": 1, "key": "bus:1"},
            {"bus": 2, "key": "bus:2"},
            {"bus": 3, "key": "bus:3"},
        ],
        "distributed_slack": False,
        "entries": [
            {"row": 0, "col": 0, "re": 2.0, "im": -20.0},
            {"row": 1, "col": 1, "re": 3.0, "im": -30.0},
            {"row": 2, "col": 2, "re": 2.0, "im": -20.0},
        ],
    }


def _worker_error(exc: Exception) -> WorkerError:
    return WorkerError(type(exc).__name__, str(exc))


def test_ptdf_route_200(tmp_path: Path) -> None:
    client = client_over(ScriptedManager(answer=_ptdf_payload()), tmp_path)
    response = client.get("/api/sessions/s1/network-matrix?kind=ptdf")
    assert response.status_code == 200
    body = response.json()
    assert body["kind"] == "ptdf"
    assert body["rows"][0] == {"from": 1, "to": 2, "keys": ["branch:1-2-1"]}
    assert body["cols"] == [
        {"bus": 1, "key": "bus:1"},
        {"bus": 2, "key": "bus:2"},
        {"bus": 3, "key": "bus:3"},
    ]
    assert body["ref_buses"] == ["bus:1"]
    assert body["values"][2][1] == pytest.approx(-1.0 / 3.0, abs=1e-12)
    assert "entries" not in body


def test_default_kind_is_ptdf(tmp_path: Path) -> None:
    manager = ScriptedManager(answer=_ptdf_payload())
    client = client_over(manager, tmp_path)
    response = client.get("/api/sessions/s1/network-matrix")
    assert response.status_code == 200
    assert manager.calls == [("s1", "network_matrix", {"kind": "ptdf"})]


def test_an_engine_without_it_is_a_409_that_names_those_with_it(tmp_path: Path) -> None:
    manager = ScriptedManager()
    client = client_over(manager, tmp_path)
    response = client.get("/api/sessions/s1/network-matrix?kind=ptdf&engine=andes")
    assert response.status_code == 409
    told = response.json()
    assert told["category"] == "engine_unsupported"
    assert "sienna" in told["engines_with_op"] and "andes" not in told["engines_with_op"]
    assert manager.calls == []


def test_no_case_409(tmp_path: Path) -> None:
    client = client_over(ScriptedManager(error=_worker_error(NoCaseLoadedError("no case has been loaded"))), tmp_path)
    response = client.get("/api/sessions/s1/network-matrix?kind=ptdf")
    assert response.status_code == 409


def test_unknown_kind_422(tmp_path: Path) -> None:
    client = client_over(ScriptedManager(error=_worker_error(NetworkMatrixKindError("modf"))), tmp_path)
    response = client.get("/api/sessions/s1/network-matrix?kind=modf")
    assert response.status_code == 422
    assert "unknown network matrix kind: 'modf'" in response.json()["detail"]


def test_too_large_422(tmp_path: Path) -> None:
    client = client_over(
        ScriptedManager(
            error=_worker_error(NetworkMatrixTooLargeError("ptdf", 300000, 250000))
        ),
        tmp_path,
    )
    response = client.get("/api/sessions/s1/network-matrix?kind=ptdf")
    assert response.status_code == 422
    assert "300000" in response.json()["detail"]


def test_session_expired_404(tmp_path: Path) -> None:
    client = client_over(ScriptedManager(error=SessionExpiredError("session s1 is not open")), tmp_path)
    response = client.get("/api/sessions/s1/network-matrix?kind=ptdf")
    assert response.status_code == 404


def test_ybus_route_entries_shape(tmp_path: Path) -> None:
    client = client_over(ScriptedManager(answer=_ybus_payload()), tmp_path)
    response = client.get("/api/sessions/s1/network-matrix?kind=ybus")
    assert response.status_code == 200
    body = response.json()
    assert body["complex"] is True
    assert set(body["entries"][0]) == {"row", "col", "re", "im"}
    assert "values" not in body
    assert "ref_buses" not in body


def test_ops_table() -> None:
    assert set(engines_with_op("network_matrix")) == {"sienna", "pandapower", "veragrid"}
    caps = engine_capabilities("sienna")
    if caps["available"]:
        assert "network_matrix" in caps["ops"]
        assert "matrices" in caps["routines"]
