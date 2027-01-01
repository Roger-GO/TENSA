"""The transfer capacity over a load profile, by hand and against the study of one state."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.routines import run_routine
from tests._engines import need
from tests._exchange import document_exchange, loaded_state, make_exchange

need("veragrid")


def _line(first: int, second: int, x_pu: float, rate: float) -> dict[str, Any]:
    return {
        "key": f"branch:{first}-{second}-1", "from": first, "to": second, "ckt": "1",
        "r_pu": 0.01, "x_pu": x_pu, "b_pu": 0.0, "rate_a_mva": rate,
    }


def _unit(bus: int, ident: str, p_mw: float, **more: Any) -> dict[str, Any]:
    return {
        "key": f"gen:{bus}-{ident}", "bus": bus, "id": ident, "p_mw": p_mw, "q_mvar": 0.0,
        "v_set_pu": 1.0, **more,
    }


def _case(rate: float = 45.0) -> dict[str, Any]:
    """A triangle of 10 and 20 in area 1 and 30 in area 2, with 40 of area 3 behind 30.

    20 is half way between 10 and 30, so a MW from 10 to 30 goes half by it and half direct.
    """
    return {
        "tensa_case": 1, "name": "triangle", "base_mva": 100.0, "freq_hz": 50.0,
        "buses": [
            {
                "key": f"bus:{number}", "number": number, "vn_kv": 110.0, "v_pu": 1.0, "area": area,
                "type": "ref" if number == 10 else "pv" if number == 30 else "pq",
            }
            for number, area in ((10, 1), (20, 1), (30, 2), (40, 3))
        ],
        "lines": [
            _line(10, 20, 0.1, 50.0 if rate else 0.0), _line(20, 30, 0.1, 80.0 if rate else 0.0),
            _line(30, 10, 0.2, rate), _line(30, 40, 0.1, 0.0),
        ],
        "transformers": [],
        "generators": [
            _unit(10, "1", 30.0), _unit(10, "2", 10.0), _unit(30, "1", 60.0),
            _unit(30, "2", 500.0, in_service=False),
        ],
        "loads": [{"key": "load:30-1", "bus": 30, "id": "1", "p_mw": 100.0, "q_mvar": 5.0}],
    }


def _state(folder: Path, document: dict[str, Any]) -> Any:
    return loaded_state("veragrid", document_exchange(folder, document))


def _run(state: Any, routine: str = "transfer_capacity_series", **options: Any) -> dict[str, Any]:
    chosen = {"from_area": 1, "to_area": 2, **options}
    return run_routine("veragrid", state, {"routine": routine, "options": chosen})


def test_a_triangle_by_hand(tmp_path: Path) -> None:
    # At 1, 40 MW go from bus 10 to bus 30, 20 on each way; a MW more puts 0.5 on each. The
    # direct line of 45 MVA leaves (45 - 20 k) / 0.5 at a load of k.
    state = _state(tmp_path, _case())
    answer = _run(
        state, load_profile=[1.0, 0.5, 2.0, 0.0, 2.5], step_min=30.0, consider_contingencies=False
    )
    rows = answer["tables"]["steps"]
    assert [row["exchange_mw"] for row in rows] == pytest.approx([40.0, 20.0, 80.0, 0.0, 100.0])
    capacity = [row["capacity_mw"] for row in rows]
    # With nothing to move at 0, there is no capacity to speak of. At 2.5 the line is overloaded.
    assert capacity[:3] == pytest.approx([50.0, 70.0, 10.0])
    assert capacity[3] is None and capacity[4] == pytest.approx(-10.0)
    assert [row["limiting_key"] for row in rows] == [
        "branch:30-10-1", "branch:30-10-1", "branch:30-10-1", None, "branch:30-10-1",
    ]
    assert answer["summary"] == {"lowest_mw": pytest.approx(-10.0), "lowest_step": 4}
    assert any("At step 3 the units of one of the areas" in note for note in answer["notes"])
    assert any("past its rating before anything moves" in note for note in answer["notes"])
    curve = answer["curves"]["capacity"]
    assert curve["x"] == [0.0, 0.5, 1.0, 1.5, 2.0]
    assert curve["lines"]["capacity"] == capacity
    # Without one way the other takes all: 40 k already, and each MW more.
    answer = _run(state, load_profile=[1.0, 0.5])
    rows = answer["tables"]["steps"]
    assert [row["capacity_mw"] for row in rows] == pytest.approx([5.0, 25.0])
    assert rows[1]["contingency_key"] in ("branch:10-20-1", "branch:20-30-1")
    assert [float(unit.P) for unit in state.grid.generators] == [30.0, 10.0, 60.0, 500.0]


def test_ieee14_is_the_study_of_one_state_at_every_step(tmp_path: Path) -> None:
    document = make_exchange(tmp_path / "in", "ieee14/ieee14.raw", "ieee14/ieee14.dyr")["document"]
    for bus in document["buses"]:
        bus["area"] = 1 if bus["number"] <= 2 else 2
    for place, branch in enumerate((*document["lines"], *document["transformers"])):
        branch["rate_a_mva"] = 190.0 + 7.0 * place
    # One that takes in power, which the profile leaves as it is.
    document["generators"][-1]["p_mw"] = -12.0
    reference = {bus["number"] for bus in document["buses"] if bus["type"] == "ref"}
    profile = [1.0, 0.6, 1.3]
    series = _run(_state(tmp_path / "case", document), load_profile=profile)
    for row, factor in zip(series["tables"]["steps"], profile, strict=True):
        scaled = copy.deepcopy(document)
        for load in scaled["loads"]:
            load["p_mw"] *= factor
        for unit in scaled["generators"]:
            if unit["p_mw"] > 0.0 and unit["bus"] not in reference:
                unit["p_mw"] *= factor
        single = _run(_state(tmp_path / str(factor), scaled), "transfer_capacity")["summary"]
        assert row["capacity_mw"] == pytest.approx(single["capacity_mw"], abs=1e-6)
        assert row["exchange_mw"] == pytest.approx(single["base_exchange_mw"], abs=1e-6)
        assert row["limiting_key"] == single["limiting_key"]
        assert row["contingency_key"] == single["contingency_key"]


def test_no_rating_is_no_limit(tmp_path: Path) -> None:
    answer = _run(_state(tmp_path, _case(rate=0.0)), load_profile=[1.0, 0.5])
    assert answer["summary"] == {"lowest_mw": None, "lowest_step": None}
    assert answer["status"] == "no branch with a rating takes part in the transfer"
    assert [row["exchange_mw"] for row in answer["tables"]["steps"]] == pytest.approx([40.0, 20.0])


def test_refusals(tmp_path: Path) -> None:
    state = _state(tmp_path, _case())
    with pytest.raises(ElementValidationError, match="from_area 9 is not an area"):
        _run(state, from_area=9, load_profile=[1.0])
    with pytest.raises(ElementValidationError, match="must be two areas"):
        _run(state, to_area=1, load_profile=[1.0])
    with pytest.raises(ElementValidationError, match="no branch in service joins area 1 to area 3"):
        _run(state, to_area=3, load_profile=[1.0])
    with pytest.raises(ElementValidationError, match="no units with an output in service"):
        _run(state, load_profile=[0.0, 0.0])
