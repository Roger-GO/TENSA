"""The choice of conductors against a line solved in ohms by hand, and against pandapower."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.routines import run_routine
from tests._engines import need
from tests._exchange import document_exchange, loaded_state, make_exchange

need("veragrid")


def _conductor(name: str, r: float, rate: float, cost: float, **more: Any) -> dict[str, Any]:
    return {
        "name": name, "vn_kv": 110.0, "r_ohm_km": r, "x_ohm_km": 0.4, "b_us_km": 2.8,
        "rate_ka": rate, "cost_usd_km": cost, **more,
    }


THIN = _conductor("thin", 0.30, 0.25, 50e3)
THICK = _conductor("thick", 0.08, 0.60, 90e3)


def _line(first: int, second: int, **more: Any) -> dict[str, Any]:
    return {
        "key": f"branch:{first}-{second}-1", "from": first, "to": second, "ckt": "1",
        "r_pu": 0.02, "x_pu": 0.08, "b_pu": 0.01, "rate_a_mva": 60.0, **more,
    }


def _case(load_mw: float = 40.0) -> dict[str, Any]:
    """110 kV from bus 1 to 2, where the load is, on to 3 out of service, and 20 kV from 4 to 5."""
    def bus(number: int, vn_kv: float, kind: str = "pq", **more: Any) -> dict[str, Any]:
        return {"key": f"bus:{number}", "number": number, "vn_kv": vn_kv, "type": kind, "v_pu": 1.0, **more}

    return {
        "tensa_case": 1, "name": "conductors", "base_mva": 100.0, "freq_hz": 50.0,
        "buses": [
            bus(1, 110.0, "ref"), bus(2, 110.0, v_min_pu=0.9, v_max_pu=1.1), bus(3, 110.0),
            bus(4, 20.0), bus(5, 20.0),
        ],
        "lines": [_line(1, 2), _line(2, 3, in_service=False), _line(4, 5, b_pu=0.0, rate_a_mva=None)],
        "transformers": [
            {"key": "branch:1-4-1", "from": 1, "to": 4, "ckt": "1", "r_pu": 0.0, "x_pu": 0.2,
             "rate_a_mva": None},
        ],
        "generators": [
            {"key": "gen:1-1", "bus": 1, "id": "1", "p_mw": 0.0, "q_mvar": 0.0, "v_set_pu": 1.0},
        ],
        "loads": [{"key": "load:2-1", "bus": 2, "id": "1", "p_mw": load_mw, "q_mvar": 10.0}],
    }


def _state(folder: Path, document: dict[str, Any]) -> Any:
    return loaded_state("veragrid", document_exchange(folder, document))


def _run(state: Any, conductors: Any = (THIN, THICK), km: Any = None, **options: Any) -> dict[str, Any]:
    km = {"branch:1-2-1": 50.0} if km is None else km
    lengths = [{"key": key, "km": value} for key, value in km.items()]
    return run_routine("veragrid", state, {
        "routine": "conductor_choice",
        "options": {"conductors": list(conductors), "lengths": lengths, **options},
    })


def _by_hand(conductor: dict[str, Any], km: float, load: complex) -> tuple[float, float]:
    """Losses in MW and loading in percent of one line of 110 kV, in kV, ohm and siemens."""
    impedance = complex(conductor["r_ohm_km"], conductor["x_ohm_km"]) * km
    half = 0.5j * conductor["b_us_km"] * 1e-6 * km
    sending, receiving = 110.0 + 0j, 110.0 + 0j
    for _ in range(200):
        series = (load / receiving).conjugate() + half * receiving
        receiving = sending - impedance * series
    given = sending * (series + half * sending).conjugate()
    rate = 3**0.5 * 110.0 * conductor["rate_ka"]
    return (given - load).real, 100.0 * max(abs(given), abs(load)) / rate


@pytest.fixture(scope="module")
def state(tmp_path_factory: pytest.TempPathFactory) -> Any:
    return _state(tmp_path_factory.mktemp("conductors"), _case())


def test_two_conductors_by_hand(state: Any) -> None:
    answer = _run(state)
    thin, full = _by_hand(THIN, 50.0, 40 + 10j)
    thick, _ = _by_hand(THICK, 50.0, 40 + 10j)
    assert full < 100.0
    # Neither is overloaded, so the cheap one is the best while losses count nothing.
    assert answer["summary"]["capex_usd"] == pytest.approx(50.0 * 50e3)
    assert answer["summary"]["loss_mw"] == pytest.approx(thin, abs=1e-6)
    before = {"r_ohm_km": 2.42, "x_ohm_km": 9.68, "b_us_km": 0.01 / 121.0 * 1e6, "rate_ka": 1.0}
    assert answer["summary"]["loss_before_mw"] == pytest.approx(_by_hand(before, 1.0, 40 + 10j)[0], abs=1e-6)
    assert answer["tables"]["lines"] == [
        {"key": "branch:1-2-1", "conductor": "thin", "cost_usd": pytest.approx(2.5e6)},
    ]
    choices = answer["tables"]["choices"]
    assert [row["capex_usd"] for row in choices] == pytest.approx([2.5e6, 4.5e6])
    assert [row["loss_mw"] for row in choices] == pytest.approx([thin, thick], abs=1e-6)
    assert [row["overload_score"] for row in choices] == [0.0, 0.0]
    assert any("2 of 3 lines have no length" in note for note in answer["notes"])
    assert "every possible choice" in answer["method"]
    # The thick one costs 2 million more, which its losses are worth above this much a MW.
    even = 2.0e6 / (thin - thick)
    for worth, name in ((0.99 * even, "thin"), (1.01 * even, "thick")):
        found = _run(state, loss_value_usd_mw=worth)["tables"]["lines"][0]["conductor"]
        assert found == name
    assert float(state.keys.branches["branch:1-2-1"].R) == pytest.approx(0.02)


def test_an_overload_and_a_voltage_come_before_the_cost(tmp_path: Path) -> None:
    answer = _run(_state(tmp_path / "load", _case(55.0)))
    _, over = _by_hand(THIN, 50.0, 55 + 10j)
    assert over > 100.0
    assert answer["tables"]["lines"][0]["conductor"] == "thick"
    assert answer["tables"]["choices"][1]["overload_score"] == pytest.approx(over - 100.0, abs=1e-6)
    case = _case()
    # Between the voltages the two conductors leave at the load.
    case["buses"][1]["v_min_pu"] = 0.93
    answer = _run(_state(tmp_path / "voltage", case))
    assert answer["tables"]["lines"][0]["conductor"] == "thick"
    scores = [row["voltage_score"] for row in answer["tables"]["choices"]]
    assert scores[0] == 0.0 and 0.0 < scores[1] < 0.1


def test_a_short_line_keeps_its_resistance(tmp_path: Path) -> None:
    # 2 m of the thick one are 1.3e-6 pu, of which six decimals would leave 1e-6.
    answer = _run(_state(tmp_path, _case()), [THICK], {"branch:1-2-1": 0.002})
    assert answer["summary"]["loss_mw"] == pytest.approx(_by_hand(THICK, 0.002, 40 + 10j)[0], rel=1e-3)


def test_what_cannot_change_stays_and_is_named(state: Any) -> None:
    answer = _run(state, km={"branch:4-5-1": 3.0, "branch:1-2-1": 50.0, "branch:2-3-1": 9.0})
    assert [row["key"] for row in answer["tables"]["lines"]] == ["branch:1-2-1"]
    assert any("voltage of branch:4-5-1 (20 kV)" in note for note in answer["notes"])
    assert any("Out of service, so left as they are: branch:2-3-1" in note for note in answer["notes"])
    # One conductor for a line is taken without a search.
    low = {**THIN, "name": "low", "vn_kv": 20.0}
    answer = _run(state, [low, THICK], {"branch:4-5-1": 3.0, "branch:1-2-1": 50.0})
    assert {row["key"]: row["conductor"] for row in answer["tables"]["lines"]} == {
        "branch:4-5-1": "low", "branch:1-2-1": "thick",
    }
    assert answer["summary"]["capex_usd"] == pytest.approx(3.0 * 50e3 + 50.0 * 90e3)
    assert len(answer["tables"]["choices"]) == 1


def test_no_power_flow_is_an_answer(tmp_path: Path) -> None:
    answer = _run(_state(tmp_path, _case(4000.0)))
    assert answer["converged"] is False
    assert answer["summary"] == {"capex_usd": None, "loss_mw": None, "loss_before_mw": None}
    assert "no choice of conductors tried has a power flow solution" in answer["status"]


def test_a_search_on_ieee14_is_held_to_pandapower(tmp_path: Path) -> None:
    pytest.importorskip("pandapower")
    document = make_exchange(tmp_path / "in", "ieee14/ieee14.raw", "ieee14/ieee14.dyr")["document"]
    volts = {bus["number"]: bus["vn_kv"] for bus in document["buses"]}
    lines = [line for line in document["lines"] if volts[line["from"]] == volts[1]][:5]
    conductors = [
        _conductor("c" + str(i), r, 3.0, cost, vn_kv=volts[1], x_ohm_km=0.35, b_us_km=3.0)
        for i, (r, cost) in enumerate(((0.10, 80e3), (0.20, 60e3), (0.05, 120e3)))
    ]
    km = {line["key"]: 8.0 + i for i, line in enumerate(lines)}
    state = _state(tmp_path / "case", document)
    np.random.seed(7)
    drawn = np.random.random()
    np.random.seed(7)
    answer = _run(state, conductors, km, evaluations=40, loss_value_usd_mw=1.0e6)
    # The search has a seed of its own and gives the numbers of the process back.
    assert np.random.random() == drawn
    # 243 choices, of which the search makes 40 at most; the same ones every time.
    assert 10 < len(answer["tables"]["choices"]) <= 40
    assert "a better one can exist" in answer["method"]
    again = _run(state, conductors, km, evaluations=40, loss_value_usd_mw=1.0e6)
    assert again["tables"] == answer["tables"]
    changed = copy.deepcopy(document)
    named = {one["name"]: one for one in conductors}
    chosen = {row["key"]: named[row["conductor"]] for row in answer["tables"]["lines"]}
    ohm = volts[1] ** 2 / document["base_mva"]
    for line in changed["lines"]:
        if line["key"] in chosen:
            one, length = chosen[line["key"]], km[line["key"]]
            line["r_pu"] = one["r_ohm_km"] * length / ohm
            line["x_pu"] = one["x_ohm_km"] * length / ohm
            line["b_pu"] = one["b_us_km"] * 1e-6 * length * ohm
    held = loaded_state("pandapower", document_exchange(tmp_path / "other", changed))
    solved = run_routine(
        "pandapower", held, {"routine": "pflow_series", "options": {"load_profile": [1.0]}}
    )
    loss = solved["tables"]["steps"][0]["loss_mw"]
    assert answer["summary"]["loss_mw"] == pytest.approx(loss, abs=1e-4)
    cost = sum(chosen[key]["cost_usd_km"] * length for key, length in km.items())
    assert answer["summary"]["capex_usd"] == pytest.approx(cost)


def test_refusals(state: Any) -> None:
    refused: list[tuple[str, dict[str, Any]]] = [
        ("no conductor|has none for the voltage of branch:4-5-1", {"km": {"branch:4-5-1": 1.0}}),
        ("out of service: branch:2-3-1", {"km": {"branch:2-3-1": 1.0}}),
        ("'branch:7-9-1' of the line lengths is not a line", {"km": {"branch:7-9-1": 1.0}}),
        ("branch:1-4-1 is a transformer", {"km": {"branch:1-4-1": 1.0}}),
        ("length of line branch:1-2-1 must be above zero", {"km": {"branch:1-2-1": 0.0}}),
        ("two conductors of the list are named 'thin'", {"conductors": [THIN, THIN]}),
        ("row 1 of conductors has no name", {"conductors": [{**THIN, "name": " "}]}),
        ("row 1 of conductors has no x_ohm_km", {"conductors": [{**THIN, "x_ohm_km": None}]}),
        ("rate_ka of conductor 'thin' must be above zero", {"conductors": [{**THIN, "rate_ka": 0.0}]}),
        ("needs conductors", {"conductors": []}),
        ("needs lengths", {"km": {}}),
    ]
    for match, options in refused:
        with pytest.raises(ElementValidationError, match=match):
            _run(state, **options)


def test_the_best_of_a_full_search_is_the_best_there_is(state: Any) -> None:
    middle = _conductor("middle", 0.15, 0.40, 70e3)
    answer = _run(state, [THICK, middle, THIN], loss_value_usd_mw=2.0e6)
    costs = {
        one["name"]: 50.0 * one["cost_usd_km"] + 2.0e6 * _by_hand(one, 50.0, 40 + 10j)[0]
        for one in (THIN, middle, THICK)
    }
    assert answer["tables"]["lines"][0]["conductor"] == min(costs, key=costs.__getitem__)
