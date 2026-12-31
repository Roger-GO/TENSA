"""A unit whose lower limit is below zero, a grid connection that exports or a battery that
charges, in the dispatches of every engine.

The unit at the works makes power for 30 $/MWh and the grid buys and sells at 60, so the works
runs at its limit of 25 MW and what its load of 10 MW leaves goes to the grid.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tensa.api.app import make_app
from tensa.engines.analyses import analysis
from tensa.engines.registry import engine_unavailable_reason

pytestmark = pytest.mark.integration

_PROFILE = [1.0, 0.5, 1.4]


def _document() -> dict[str, Any]:
    def unit(bus: int, name: str, low: float, high: float, price: float) -> dict[str, Any]:
        return {
            "key": f"gen:{bus}-1", "bus": bus, "id": "1", "name": name, "in_service": True,
            "p_mw": 5.0, "v_set_pu": 1.0, "mbase_mva": 50.0, "q_min_mvar": -30.0, "q_max_mvar": 30.0,
            "op": {
                "p_min_mw": low, "p_max_mw": high, "ramp_up_mw_per_min": 10.0,
                "ramp_down_mw_per_min": 10.0, "min_up_h": 1.0, "min_down_h": 1.0,
                "cost": {"kind": "polynomial", "coefficients": [price, 0.0]},
            },
        }  # fmt: skip

    return {
        "tensa_case": 1,
        "name": "works that sell power",
        "base_mva": 20.0,
        "freq_hz": 50.0,
        "buses": [
            {"key": f"bus:{n}", "number": n, "name": name, "vn_kv": 20.0, "type": kind,
             "v_min_pu": 0.9, "v_max_pu": 1.1, "in_service": True}
            for n, name, kind in ((1, "Grid", "ref"), (2, "Works", "pv"))
        ],
        "lines": [
            {"key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1", "r_pu": 0.0, "x_pu": 0.05,
             "b_pu": 0.0, "rate_a_mva": 100.0, "in_service": True}
        ],
        "transformers": [],
        "generators": [unit(1, "Grid", -40.0, 40.0, 60.0), unit(2, "Works", 0.0, 25.0, 30.0)],
        "loads": [{"key": "load:2-1", "bus": 2, "id": "1", "p_mw": 10.0, "q_mvar": 0.0, "in_service": True}],
        "shunts": [],
    }  # fmt: skip


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Any:
    folder: Path = tmp_path_factory.mktemp("sold")
    (folder / "sold.tensa.json").write_text(json.dumps(_document()), encoding="utf-8")
    yield from opened_case(folder, "sold.tensa.json")


def opened_case(folder: Path, name: str) -> Any:
    """What runs an analysis on the case, in one session, so Julia starts once."""
    app = make_app(
        workspace=folder,
        bind_host="127.0.0.1",
        bind_port=8000,
        extra_allowed_hosts=frozenset({"testserver"}),
        extra_allowed_origins=frozenset({"http://testserver"}),
    )
    with TestClient(app) as test_client:
        at = f"/api/sessions/{test_client.post('/api/sessions').json()['session_id']}"
        opened = test_client.post(f"{at}/case", json={"primary_path": name})
        assert opened.is_success, opened.text
        yield lambda body: test_client.post(f"{at}/analyses", json=body, timeout=1200.0)


def _outcomes(client: Any, routine: str, options: dict[str, Any]) -> list[dict[str, Any]]:
    engines = [one for one in analysis(routine).engines if engine_unavailable_reason(one) is None]
    if not engines:
        pytest.skip(f"no engine of {routine} is installed")
    answer = client({"routine": routine, "engines": engines, "options": options})
    assert answer.is_success, answer.text
    outcomes = answer.json()["outcomes"]
    assert [one["problem"] for one in outcomes] == [None] * len(engines)
    return list(outcomes)


def test_a_dispatch_sells_what_is_left(client: Any) -> None:
    for one in _outcomes(client, "opf", {"network_model": "dc"}):
        table = one["document"]["tables"]["opf"]
        given = {row["key"]: row["p_mw"] for row in table["generators"]}
        assert given == pytest.approx({"gen:1-1": -15.0, "gen:2-1": 25.0}, abs=1e-3), one["engine"]
        assert table["objective_usd_h"] == pytest.approx(25 * 30 - 15 * 60, abs=0.05), one["engine"]


@pytest.mark.parametrize("routine", ["opf_series", "uc"])
def test_so_does_every_step_of_a_day(client: Any, routine: str) -> None:
    left = sum(25.0 - 10.0 * factor for factor in _PROFILE)
    for one in _outcomes(client, routine, {"load_profile": _PROFILE}):
        study = one["document"]["tables"]["study"]
        cost = study["summary"]["cost_usd"]
        assert cost == pytest.approx(3 * 25 * 30 - 60 * left, abs=0.5), one["engine"]
