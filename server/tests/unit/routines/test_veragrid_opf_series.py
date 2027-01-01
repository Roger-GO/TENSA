"""Tests of VeraGrid's optimal power flow over a load profile."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.registry import load_runtime
from tensa.engines.routines import run_routine
from tests._engines import need
from tests._exchange import document_exchange, loaded_state, make_exchange

need("veragrid")


def _unit(
    key: str, limits: tuple[float, float], cost: list[float], p_mw: float = 0.0, **op: Any
) -> dict[str, Any]:
    bus, name = key.split(":")[1].split("-")
    return {
        "key": key, "bus": int(bus), "id": name, "p_mw": p_mw, "q_mvar": 0.0, "v_set_pu": 1.0,
        "q_min_mvar": -50.0, "q_max_mvar": 50.0,
        "op": {"p_min_mw": limits[0], "p_max_mw": limits[1],
               "cost": {"kind": "polynomial", "coefficients": cost}, **op},
    }


def _document() -> dict[str, Any]:
    """Two units on the first bus, a dear one on the second, and a line of 60 MVA between."""
    return {
        "tensa_case": 1, "name": "series", "base_mva": 100.0, "freq_hz": 60.0,
        "buses": [
            {"key": "bus:1", "number": 1, "vn_kv": 110.0, "type": "ref", "v_pu": 1.0},
            {"key": "bus:2", "number": 2, "vn_kv": 110.0, "type": "pv", "v_pu": 1.0},
        ],
        "lines": [
            {"key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1", "r_pu": 0.01, "x_pu": 0.1,
             "rate_a_mva": 60.0},
        ],
        "transformers": [],
        "generators": [
            _unit("gen:1-1", (5.0, 40.0), [10.0, 7.0], 40.0),
            _unit("gen:1-2", (0.0, 50.0), [20.0, 0.0]),
            _unit("gen:2-1", (0.0, 90.0), [55.0, 0.0]),
            {**_unit("gen:2-2", (0.0, 90.0), [1.0, 0.0]), "in_service": False},
        ],
        "loads": [
            {"key": "load:2-1", "bus": 2, "id": "1", "p_mw": 60.0, "q_mvar": 10.0},
            {"key": "load:1-1", "bus": 1, "id": "1", "p_mw": 20.0, "q_mvar": 0.0},
        ],
    }


def _run(state: Any, **options: Any) -> dict[str, Any]:
    return run_routine("veragrid", state, {"routine": "opf_series", "options": options})


def _opf(engine: str, state: Any, **args: Any) -> dict[str, Any]:
    answer: dict[str, Any] = load_runtime(engine).dispatch(state, "run_opf", args, None, None, None)
    assert answer["converged"], answer["status"]
    return answer


@pytest.fixture(scope="module")
def state(tmp_path_factory: pytest.TempPathFactory) -> Any:
    return loaded_state(
        "veragrid", document_exchange(tmp_path_factory.mktemp("series"), _document())
    )


def test_the_dispatch_and_the_prices_by_hand(state: Any) -> None:
    answer = _run(state, load_profile=[0.4, 1.0, 1.25, 0.05], step_min=30.0)
    # 32 MW: the first unit. 80 MW: it is full and the second one gives 40. 100 MW: the 75 MW
    # of the second bus do not fit through the line, which leaves 15 to the dear unit there.
    # 4 MW are under the least output of the first unit, and every unit runs.
    lines = answer["curves"]["dispatch"]["lines"]
    assert lines["gen:1-1"] == [pytest.approx(32.0), pytest.approx(40.0), pytest.approx(40.0), None]
    assert lines["gen:1-2"][:3] == pytest.approx([0.0, 40.0, 45.0], abs=1e-6)
    assert lines["gen:2-1"][:3] == pytest.approx([0.0, 0.0, 15.0], abs=1e-6)
    assert set(lines) == {"gen:1-1", "gen:1-2", "gen:2-1"}
    prices = answer["curves"]["price"]["lines"]
    assert prices["bus:2"][0] == pytest.approx(10.0)
    assert [prices["bus:1"][2], prices["bus:2"][2]] == pytest.approx([20.0, 55.0])
    rows = answer["tables"]["steps"]
    assert [row["cost_usd_h"] for row in rows[:3]] == pytest.approx([327.0, 1207.0, 2132.0])
    assert [row["load_mw"] for row in rows] == pytest.approx([32.0, 80.0, 100.0, 4.0])
    assert rows[0]["max_loading_pct"] == pytest.approx(40.0)
    assert rows[2]["max_loading_key"] == "branch:1-2-1"
    assert rows[3] == {
        "step": 3, "solved": False, "load_mw": pytest.approx(4.0), "cost_usd_h": None,
        "max_loading_pct": None, "max_loading_key": None,
    }
    assert answer["summary"]["not_solved"] == 1
    assert answer["summary"]["cost_usd"] == pytest.approx((327.0 + 1207.0 + 2132.0) / 2.0)
    assert answer["status"] == "3 of 4 steps solved"
    assert answer["curves"]["price"]["x"] == [0.0, 0.5, 1.0, 1.5]


def test_ramp_limits_tie_the_steps(tmp_path: Path) -> None:
    document = _document()
    # The second unit comes from nothing by 12 MW in half an hour, the first is not limited.
    document["generators"][1]["op"]["ramp_up_mw_per_min"] = 0.4
    held = loaded_state("veragrid", document_exchange(tmp_path, document))
    answer = _run(held, load_profile=[0.5, 1.0, 1.0], step_min=30.0, ramps=True)
    lines = answer["curves"]["dispatch"]["lines"]
    # 40 MW at first. The unit could stay at nothing, but 12 MW early save the dear one later.
    assert lines["gen:1-2"] == pytest.approx([12.0, 24.0, 36.0], abs=1e-6)
    assert lines["gen:2-1"] == pytest.approx([0.0, 16.0, 4.0], abs=1e-6)
    rows = answer["tables"]["steps"]
    assert rows[0]["cost_usd_h"] == pytest.approx(280.0 + 7.0 + 240.0)
    assert rows[1]["max_loading_pct"] == pytest.approx(100.0 * 44.0 / 60.0)
    assert any("has no ramp-down limit for any unit" in note for note in answer["notes"])
    assert any("2 of 3 units have no ramp-up limit" in note for note in answer["notes"])
    free = _run(held, load_profile=[0.5, 1.0, 1.0], step_min=30.0)
    assert free["curves"]["dispatch"]["lines"]["gen:1-2"] == pytest.approx([0.0, 40.0, 40.0], abs=1e-6)
    assert free["summary"]["cost_usd"] < answer["summary"]["cost_usd"]


@pytest.fixture(scope="module")
def ieee14(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """IEEE 14, whose file has no costs, with quadratic ones and a rating on one branch."""
    folder = tmp_path_factory.mktemp("ieee14")
    document = make_exchange(folder, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")["document"]
    for place, unit in enumerate(document["generators"]):
        unit["op"] = {
            "p_min_mw": 0.0, "p_max_mw": 150.0,
            "cost": {"kind": "polynomial", "coefficients": [0.03 + 0.01 * place, 15.0 + place, 5.0]},
        }
    document["lines"][0]["rate_a_mva"] = 45.0
    checked: dict[str, Any] = document
    return checked


@pytest.mark.parametrize("network_model", ["ac", "dc"])
def test_each_step_is_the_single_study_and_agrees_with_pandapower(
    ieee14: dict[str, Any], tmp_path: Path, network_model: str
) -> None:
    pytest.importorskip("pandapower")
    document = copy.deepcopy(ieee14)
    # The limit of one line binds in the DC study. In the AC one pandapower holds a line to a
    # current and VeraGrid to a power, which differ off nominal voltage, so none binds there.
    for branch in document["transformers"]:
        branch["rate_a_mva"] = None
    if network_model == "ac":
        document["lines"][0]["rate_a_mva"] = 100.0
    if network_model == "dc":
        # VeraGrid's DC study takes a curve in straight pieces; a straight one is the same in both.
        for unit in document["generators"]:
            unit["op"]["cost"]["coefficients"][0] = 0.0
    limits = {"v_min_pu": 0.95, "v_max_pu": 1.07}
    own = loaded_state("veragrid", document_exchange(tmp_path / "case", document))
    answer = _run(own, load_profile=[1.0, 0.7], network_model=network_model, **limits)
    assert answer["summary"]["not_solved"] == 0, answer["notes"]
    lines = answer["curves"]
    single = _opf("veragrid", own, network_model=network_model, **limits)
    assert answer["tables"]["steps"][0]["cost_usd_h"] == pytest.approx(single["objective_usd_h"])
    for step, factor in enumerate((1.0, 0.7)):
        scaled = copy.deepcopy(document)
        for load in scaled["loads"]:
            load["p_mw"], load["q_mvar"] = load["p_mw"] * factor, load["q_mvar"] * factor
        other = _opf(
            "pandapower",
            loaded_state("pandapower", document_exchange(tmp_path / f"{step}", scaled)),
            network_model=network_model, **limits,
        )
        row = answer["tables"]["steps"][step]
        assert row["cost_usd_h"] == pytest.approx(other["objective_usd_h"], rel=1e-5)
        assert row["load_mw"] == pytest.approx(sum(load["p_mw"] for load in scaled["loads"]))
        for unit in other["generators"]:
            found = lines["dispatch"]["lines"][unit["key"]][step]
            assert found == pytest.approx(unit["p_mw"], abs=0.05), unit["key"]
        for bus in other["buses"]:
            found = lines["price"]["lines"][bus["key"]][step]
            assert found == pytest.approx(bus["price_usd_mwh"], abs=0.02), bus["key"]
        loading = {
            item["key"]: item["loading_pct"] for item in other["branches"] if item["loading_pct"]
        }
        assert row["max_loading_key"] == max(loading, key=loading.__getitem__)
        assert row["max_loading_pct"] == pytest.approx(max(loading.values()), abs=0.05)


def test_losses_by_hand(state: Any) -> None:
    # 48 MW over a line of 0.01 pu and 60 MVA lose 48 x 0.01 x 60 / 100 MW, by the second unit.
    for more in ({}, {"ramps": True}):
        answer = _run(state, load_profile=[0.8], losses=True, **more)
        given = {key: line[0] for key, line in answer["curves"]["dispatch"]["lines"].items()}
        assert sum(given.values()) == pytest.approx(64.0 + 0.288, abs=0.005)
        assert given["gen:1-2"] == pytest.approx(24.288, abs=0.005)


def test_a_dear_unit_runs_rather_than_a_branch_being_overloaded(tmp_path: Path) -> None:
    document = _document()
    document["generators"][2]["op"]["cost"]["coefficients"] = [2500.0, 0.0]
    held = loaded_state("veragrid", document_exchange(tmp_path, document))
    answer = _run(held, load_profile=[1.25, 2.6])
    assert answer["curves"]["dispatch"]["lines"]["gen:2-1"] == [pytest.approx(15.0, abs=1e-6), None]
    assert answer["tables"]["steps"][0]["max_loading_pct"] == pytest.approx(100.0)
    # 156 MW at the second bus, of which the line brings 38 and the unit there 90.
    assert [row["solved"] for row in answer["tables"]["steps"]] == [True, False]
    said = "Step 1 has no solution within the limits: 28 MW of load cannot be served."
    assert said in answer["notes"]


def test_what_cannot_be_asked_is_refused(state: Any, tmp_path: Path) -> None:
    with pytest.raises(ElementValidationError, match="ramps needs network_model dc"):
        _run(state, load_profile=[1.0], network_model="ac", ramps=True)
    with pytest.raises(ElementValidationError, match="losses needs network_model dc"):
        _run(state, load_profile=[1.0], network_model="ac", losses=True)
    with pytest.raises(ElementValidationError, match="no voltage limits for bus:1, bus:2"):
        _run(state, load_profile=[1.0], network_model="ac")
    document = _document()
    document["generators"][1]["op"]["cost"] = None
    with pytest.raises(ElementValidationError, match="gen:1-2 is in service but has no cost"):
        _run(loaded_state("veragrid", document_exchange(tmp_path, document)), load_profile=[1.0])


def test_the_iterations_of_the_ac_study_are_the_users(state: Any) -> None:
    limits = {"v_min_pu": 0.9, "v_max_pu": 1.1, "network_model": "ac"}
    assert _run(state, load_profile=[1.0], **limits)["converged"]
    assert not _run(state, load_profile=[1.0], max_iterations=2, **limits)["converged"]


def test_no_step_with_a_solution_is_an_answer(state: Any) -> None:
    for more in ({}, {"ramps": True}):
        answer = _run(state, load_profile=[0.01, 0.02], **more)
        assert answer["converged"] is False
        assert answer["summary"] == {"cost_usd": None, "not_solved": 2}
        assert answer["status"] == "0 of 2 steps solved"
