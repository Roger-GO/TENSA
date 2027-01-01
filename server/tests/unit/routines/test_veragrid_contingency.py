"""Tests of VeraGrid's single-element contingency study."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest

from tensa.engines.case_doc import validate_case_document
from tensa.engines.routines import run_routine
from tensa.engines.veragrid.runtime import veragrid_runtime
from tests._engines import need
from tests._exchange import document_exchange, make_exchange

need("veragrid")


def _small_exchange(folder: Path) -> dict[str, Any]:
    """A triangle, a separate island, two units on one bus and an unrated branch."""
    document = validate_case_document({
        "name": "contingency",
        "base_mva": 100.0,
        "buses": [
            {"key": "bus:1", "number": 1, "vn_kv": 100.0, "type": "ref", "v_pu": 1.0},
            {"key": "bus:2", "number": 2, "vn_kv": 100.0, "type": "pq", "v_pu": 1.0},
            {"key": "bus:3", "number": 3, "vn_kv": 100.0, "type": "pq", "v_pu": 1.0},
            {"key": "bus:4", "number": 4, "vn_kv": 100.0, "type": "ref", "v_pu": 1.0},
            {"key": "bus:5", "number": 5, "vn_kv": 100.0, "type": "pq", "v_pu": 1.0},
        ],
        "lines": [
            {"key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1",
             "r_pu": 0.0, "x_pu": 0.1, "b_pu": 0.0, "rate_a_mva": 50.0},
            {"key": "branch:2-3-1", "from": 2, "to": 3, "ckt": "1",
             "r_pu": 0.0, "x_pu": 0.1, "b_pu": 0.0, "rate_a_mva": 30.0},
            {"key": "branch:1-3-1", "from": 1, "to": 3, "ckt": "1",
             "r_pu": 0.0, "x_pu": 0.2, "b_pu": 0.0, "rate_a_mva": 100.0},
            {"key": "branch:2-3-2", "from": 2, "to": 3, "ckt": "2",
             "r_pu": 0.0, "x_pu": 0.1, "b_pu": 0.0, "rate_a_mva": 30.0,
             "in_service": False},
            {"key": "branch:4-5-1", "from": 4, "to": 5, "ckt": "1",
             "r_pu": 0.0, "x_pu": 0.1, "b_pu": 0.0, "rate_a_mva": 0.0},
        ],
        "generators": [
            {"key": "gen:1-1", "bus": 1, "id": "1", "p_mw": 40.0, "q_mvar": 0.0,
             "v_set_pu": 1.0, "q_min_mvar": -100.0, "q_max_mvar": 100.0},
            {"key": "gen:1-2", "bus": 1, "id": "2", "p_mw": 40.0, "q_mvar": 0.0,
             "v_set_pu": 1.0, "q_min_mvar": -100.0, "q_max_mvar": 100.0},
            {"key": "gen:4-1", "bus": 4, "id": "1", "p_mw": 20.0, "q_mvar": 0.0,
             "v_set_pu": 1.0, "q_min_mvar": -100.0, "q_max_mvar": 100.0},
        ],
        "loads": [
            {"key": "load:2-1", "bus": 2, "id": "1", "p_mw": 40.0, "q_mvar": 0.0},
            {"key": "load:3-1", "bus": 3, "id": "1", "p_mw": 40.0, "q_mvar": 0.0},
            {"key": "load:5-1", "bus": 5, "id": "1", "p_mw": 20.0, "q_mvar": 0.0},
        ],
    })
    return {
        "document": document.model_dump(mode="json", by_alias=True),
    }


def _state(exchange: dict[str, Any]) -> Any:
    state = veragrid_runtime().make_state(None, "test", None)
    state.load_exchange(exchange)
    return state


def _run(state: Any, **options: Any) -> dict[str, Any]:
    return run_routine("veragrid", state, {"routine": "contingency", "options": options})


@pytest.fixture(scope="module")
def small_exchange(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    return _small_exchange(tmp_path_factory.mktemp("small-contingency"))


@pytest.fixture(scope="module")
def ieee14_exchange(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    return make_exchange(tmp_path_factory.mktemp("ieee14-contingency"), "ieee14/ieee14.raw",
                         "ieee14/ieee14.dyr")


def test_dc_outage_matches_hand_calculation(small_exchange: dict[str, Any]) -> None:
    answer = _run(_state(small_exchange), outages=["branch:2-3-1"], method="dc")
    row = answer["tables"]["outages"][0]
    # With 2-3 open, the 40 MW load at bus 2 uses 1-2 and the one at bus 3 uses 1-3.
    # Thus 1-2 is at 40 / 50 = 80 % and nothing violates the 100 % limit. The 1e-6
    # tolerance covers VeraGrid's 1e-9 MVA guard added to a branch rating.
    assert row == {
        "key": "branch:2-3-1", "solved": True,
        "max_loading_pct": pytest.approx(80.0, abs=1e-6),
        "max_loading_key": "branch:1-2-1",
        "v_min_pu": None, "v_min_key": None, "v_max_pu": None, "v_max_key": None,
        "violations": 0, "load_lost_mw": 0.0, "buses_without_supply": 0,
    }
    assert answer["tables"]["violations"] == []
    assert answer["summary"] == {"studied": 1, "with_violations": 0, "not_solved": 0, "with_load_lost": 0}


def test_islands_unrated_and_out_of_service_branches(small_exchange: dict[str, Any]) -> None:
    state = _state(small_exchange)
    answer = _run(state, method="dc", loading_limit_pct=1.0)
    assert answer["summary"]["studied"] == 4
    assert answer["summary"]["not_solved"] == 0
    keys = {row["key"] for row in answer["tables"]["outages"]}
    assert "branch:2-3-2" not in keys
    assert "branch:4-5-1" in keys
    assert all(row["key"] != "branch:4-5-1" for row in answer["tables"]["violations"])
    # Taking one of the two reference-bus units out leaves the other to meet the load.
    generator = _run(state, outages=["gen:1-1"], method="dc")
    assert generator["tables"]["outages"][0]["solved"] is True


def test_ac_voltage_limits(small_exchange: dict[str, Any]) -> None:
    state = _state(small_exchange)
    grid, keys = state.fresh_grid()
    keys.branches["branch:2-3-1"].active = False
    import VeraGridEngine as vg
    result = vg.power_flow(grid, vg.PowerFlowOptions())
    assert result.converged
    places = {id(bus): index for index, bus in enumerate(grid.buses)}
    expected = {
        key: abs(complex(result.voltage[places[id(bus)]])) for key, bus in keys.buses.items()
    }
    # This lossless case stays above 0.996 pu, so 0.999 exercises the low-voltage check.
    answer = _run(state, outages=["branch:2-3-1"], method="ac",
                  v_min_pu=0.999, v_max_pu=1.01)
    row = answer["tables"]["outages"][0]
    assert row["solved"] is True
    # The separate solve uses the same equations, so only floating-point noise is allowed.
    assert row["v_min_pu"] == pytest.approx(min(expected.values()), abs=1e-9)
    assert row["v_max_pu"] == pytest.approx(max(expected.values()), abs=1e-9)
    voltage_rows = [item for item in answer["tables"]["violations"]
                    if item["quantity"] in ("v_min", "v_max")]
    expected_rows = {
        (key, "v_min" if value < 0.999 else "v_max")
        for key, value in expected.items() if value < 0.999 or value > 1.01
    }
    assert {(item["key"], item["quantity"]) for item in voltage_rows} == expected_rows
    for item in voltage_rows:
        assert item["value"] == pytest.approx(expected[item["key"]], abs=1e-9)
        assert item["limit"] == (0.999 if item["quantity"] == "v_min" else 1.01)
    assert row["violations"] == len(answer["tables"]["violations"])


def test_ieee14_matches_a_separate_solve(ieee14_exchange: dict[str, Any]) -> None:
    state = _state(ieee14_exchange)
    outage = next(key for key, branch in state.keys.branches.items()
                  if branch.active and float(branch.rate or 0.0) > 0.0)
    answer = _run(state, outages=[outage], method="dc")

    grid, keys = state.fresh_grid()
    keys.branches[outage].active = False
    import VeraGridEngine as vg
    result = vg.power_flow(grid, vg.PowerFlowOptions(solver_type=vg.SolverType.Linear))
    assert result.converged
    expected = max(abs(float(result.loading[index].real)) * 100.0
                   for index, branch in enumerate(grid.get_branches())
                   if branch.active and float(branch.rate or 0.0) > 0.0)
    # Both runs use the same linear equations, so only floating-point noise is allowed.
    assert answer["tables"]["outages"][0]["max_loading_pct"] == pytest.approx(expected, abs=1e-9)


@pytest.mark.parametrize("key, message", [
    ("branch:99-100-1", "not a branch or generator"),
    ("load:2-1", "not a branch or generator"),
])
def test_refuses_unknown_outages(small_exchange: dict[str, Any], key: str, message: str) -> None:
    with pytest.raises(Exception, match=message):
        _run(_state(small_exchange), outages=[key])


def test_many_dc_outages_answer_as_each_one_alone(small_exchange: dict[str, Any]) -> None:
    """Several outages use VeraGrid's outage factors, one alone a power flow of its own."""
    together = _run(_state(small_exchange), method="dc", loading_limit_pct=1.0)
    rows = {row["key"]: row for row in together["tables"]["outages"]}
    assert len(rows) > 2
    for key, row in rows.items():
        alone = _run(_state(small_exchange), outages=[key], method="dc", loading_limit_pct=1.0)
        single = alone["tables"]["outages"][0]
        assert single["solved"] == row["solved"]
        assert single["max_loading_key"] == row["max_loading_key"]
        assert single["max_loading_pct"] == pytest.approx(row["max_loading_pct"], abs=1e-6)
        assert single["violations"] == row["violations"]


@pytest.mark.parametrize("method", ["ac", "dc"])
def test_what_carries_nothing_is_no_outage(method: str, small_exchange: dict[str, Any]) -> None:
    """A line in service to a bus that is out of service. Asked for, it leaves the intact case."""
    exchange = copy.deepcopy(small_exchange)
    document = exchange["document"]
    document["buses"].append(
        {"key": "bus:9", "number": 9, "vn_kv": 100.0, "type": "pq", "v_pu": 1.0, "in_service": False}
    )
    document["lines"].append(
        {"key": "branch:2-9-1", "from": 2, "to": 9, "ckt": "1", "r_pu": 0.0, "x_pu": 0.1}
    )
    without = _run(_state(small_exchange), method=method)["tables"]["outages"]
    beside = _run(_state(exchange), method=method)["tables"]["outages"]
    assert [row["key"] for row in beside] == [row["key"] for row in without]
    for name in ("max_loading_pct", "v_min_pu", "v_max_pu"):
        assert [row[name] for row in beside] == pytest.approx([row[name] for row in without], nan_ok=True)
    asked = _run(_state(exchange), method=method, outages=["branch:2-9-1"])["tables"]["outages"]
    assert asked[0]["solved"] and asked[0]["max_loading_pct"] > 0.0
    study = {"routine": "contingency_series", "options": {"load_profile": [1.0], "method": method}}
    with_it, plain = (
        run_routine("veragrid", _state(case), study)["tables"]["steps"]
        for case in (exchange, small_exchange)
    )
    for name in ("outage", "max_loading_key", "violations"):
        assert [row[name] for row in with_it] == [row[name] for row in plain]


@pytest.mark.parametrize("method", ["ac", "dc"])
def test_a_part_without_a_reference_has_no_supply(method: str, tmp_path: Path) -> None:
    """Two buses behind one line, with a unit that holds a voltage: the line lost, nothing says
    who meets their balance, and none of their branches is loaded."""
    document = {
        "tensa_case": 1, "name": "cut", "base_mva": 100.0, "freq_hz": 50.0,
        "buses": [
            {"key": f"bus:{n}", "number": n, "vn_kv": 100.0, "type": kind, "v_pu": 1.0}
            for n, kind in ((1, "ref"), (2, "pq"), (3, "pv"))
        ],
        "lines": [
            {"key": f"branch:{a}-{b}-1", "from": a, "to": b, "ckt": "1", "r_pu": 0.0, "x_pu": 0.1,
             "rate_a_mva": 100.0}
            for a, b in ((1, 2), (2, 3))
        ],
        "generators": [
            {"key": f"gen:{n}-1", "bus": n, "id": "1", "p_mw": 20.0, "q_mvar": 0.0, "v_set_pu": 1.0}
            for n in (1, 3)
        ],
        "loads": [{"key": "load:2-1", "bus": 2, "id": "1", "p_mw": 50.0, "q_mvar": 10.0}],
    }  # fmt: skip
    answer = _run(_state(document_exchange(tmp_path, document)), method=method)
    first, second = answer["tables"]["outages"]
    assert (first["key"], first["solved"], first["max_loading_pct"]) == ("branch:1-2-1", True, None)
    assert second["max_loading_key"] == "branch:1-2-1"
    assert second["max_loading_pct"] == pytest.approx(50.0 if method == "dc" else 51.0, abs=2.0)
    assert any("without a reference have no supply" in note for note in answer["notes"])
