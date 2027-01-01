"""The highest exchange over a load profile, by hand and against the study of one state."""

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


def _unit(bus: int, p_mw: float, low: float, high: float) -> dict[str, Any]:
    return {
        "key": f"gen:{bus}-1", "bus": bus, "id": "1", "p_mw": p_mw, "q_mvar": 0.0,
        "v_set_pu": 1.0, "op": {"p_min_mw": low, "p_max_mw": high},
    }


def _case() -> dict[str, Any]:
    """Two equal lines from bus 10 in area 1 to bus 30 in area 2, where the load is."""
    return {
        "tensa_case": 1, "name": "ties", "base_mva": 100.0, "freq_hz": 50.0,
        "buses": [
            {"key": f"bus:{n}", "number": n, "vn_kv": 110.0, "v_pu": 1.0, "area": area, "type": kind}
            for n, area, kind in ((10, 1, "ref"), (20, 1, "pq"), (30, 2, "pv"))
        ],
        "lines": [
            _line(10, 30, 0.1, 60.0), _line(10, 20, 0.05, 0.0), _line(30, 20, 0.05, 60.0),
        ],
        "transformers": [],
        "generators": [_unit(10, 40.0, 0.0, 100.0), _unit(30, 60.0, 15.0, 90.0)],
        "loads": [{"key": "load:30-1", "bus": 30, "id": "1", "p_mw": 100.0, "q_mvar": 5.0}],
    }


def _state(folder: Path, document: dict[str, Any]) -> Any:
    return loaded_state("veragrid", document_exchange(folder, document))


def _run(state: Any, routine: str = "optimal_transfer_capacity_series", **options: Any) -> dict[str, Any]:
    chosen = {"from_area": 1, "to_area": 2, **options}
    return run_routine("veragrid", state, {"routine": routine, "options": chosen})


def test_each_step_by_hand(tmp_path: Path) -> None:
    # The unit of area 2 goes down to 15 MW and the other one up to 100, over two lines of 60.
    # At 1: 85 MW, all it can go down. At 0.5: 35. At 1.3: 78 of 130 are given by the unit of
    # area 2, and the other one ends at its 100. At 1.8 it starts at 108,
    # past its limit of 90, and comes down to 80. The 200 MW at 2 are more than both can give.
    state = _state(tmp_path, _case())
    answer = _run(state, load_profile=[1.0, 0.5, 1.3, 1.8, 2.0], step_min=30.0)
    rows = answer["tables"]["steps"]
    assert [row["exchange_mw"] for row in rows] == pytest.approx([85.0, 35.0, 100.0, 100.0, None])
    assert [row["limiting_key"] for row in rows] == [None] * 5
    assert answer["summary"] == {"lowest_mw": pytest.approx(35.0), "lowest_step": 1, "not_solved": 1}
    curve = answer["curves"]["dispatch"]
    assert curve["x"] == [0.0, 0.5, 1.0, 1.5, 2.0]
    assert curve["lines"]["gen:10-1"] == pytest.approx([85.0, 35.0, 100.0, 100.0, None])
    assert curve["lines"]["gen:30-1"] == pytest.approx([15.0, 15.0, 30.0, 80.0, None])
    assert any(
        note.startswith("Steps 0, 1, 2, 3: No branch is at its rating") for note in answer["notes"]
    )
    assert any(
        "Step 4: No answer" in note and "10 MW are left over" in note for note in answer["notes"]
    )
    # The session keeps the loads and outputs of the case.
    assert [float(unit.P) for unit in state.grid.generators] == [40.0, 60.0]
    assert float(state.grid.loads[0].P) == 100.0
    # Without one line the other takes all, up to its 60 MVA.
    answer = _run(state, load_profile=[1.0, 0.5, 1.0], consider_contingencies=True)
    rows = answer["tables"]["steps"]
    assert [row["exchange_mw"] for row in rows] == pytest.approx([60.0, 35.0, 60.0], abs=1e-3)
    assert rows[1]["limiting_key"] is None
    assert {rows[0]["limiting_key"], rows[2]["limiting_key"]} <= {"branch:10-30-1", "branch:30-20-1"}


def test_a_step_with_no_answer(tmp_path: Path) -> None:
    # At 1.6 the reference unit starts at 64 MW, 32 on each way, past ratings of 30. It can only
    # go up, so nothing brings the lines back.
    document = _case()
    document["lines"][0]["rate_a_mva"] = document["lines"][2]["rate_a_mva"] = 30.0
    answer = _run(_state(tmp_path, document), load_profile=[1.6, 1.0])
    first, second = answer["tables"]["steps"]
    assert first == {"step": 0, "solved": False, "exchange_mw": None, "limiting_key": None}
    assert second["exchange_mw"] == pytest.approx(60.0, abs=1e-6)
    assert second["limiting_key"] in ("branch:10-30-1", "branch:30-20-1")
    assert answer["converged"] is True and answer["status"] == "1 of 2 steps solved"
    assert answer["summary"]["not_solved"] == 1 and answer["summary"]["lowest_step"] == 1
    assert answer["curves"]["dispatch"]["lines"]["gen:10-1"][0] is None
    assert any(note.startswith("Step 0: No answer, because no dispatch keeps") for note in answer["notes"])
    none = _run(_state(tmp_path / "none", document), load_profile=[1.6])
    assert none["converged"] is False and none["summary"]["lowest_mw"] is None


def test_ieee14_is_the_study_of_one_state_at_every_step(tmp_path: Path) -> None:
    document = make_exchange(tmp_path / "in", "ieee14/ieee14.raw", "ieee14/ieee14.dyr")["document"]
    for bus in document["buses"]:
        sending, receiving = bus["number"] in (1, 2, 5), bus["number"] in (3, 4, 7, 8, 9)
        bus["area"] = 1 if sending else 2 if receiving else 3
    near = {"branch:1-2-1": 130.0, "branch:1-5-1": 100.0}
    for record in (*document["lines"], *document["transformers"]):
        record["rate_a_mva"] = near.get(record["key"], 60.0)
    reference = {bus["number"] for bus in document["buses"] if bus["type"] == "ref"}
    profile = [1.0, 0.7, 1.1]
    series = _run(
        _state(tmp_path / "case", document), load_profile=profile, consider_contingencies=True
    )
    found = set()
    for step, (row, factor) in enumerate(zip(series["tables"]["steps"], profile, strict=True)):
        scaled = copy.deepcopy(document)
        for load in scaled["loads"]:
            load["p_mw"] *= factor
        for unit in scaled["generators"]:
            if unit["p_mw"] > 0.0 and unit["bus"] not in reference:
                unit["p_mw"] *= factor
        single = _run(
            _state(tmp_path / str(factor), scaled), "optimal_transfer_capacity",
            consider_contingencies=True,
        )
        assert row["solved"] is single["converged"]
        if row["solved"]:
            assert row["exchange_mw"] == pytest.approx(single["summary"]["exchange_mw"], abs=1e-4)
            assert row["limiting_key"] == single["summary"]["limiting_key"]
            total = sum(line[step] for line in series["curves"]["dispatch"]["lines"].values())
            assert total == pytest.approx(sum(load["p_mw"] for load in scaled["loads"]), abs=1e-4)
            found.add(round(row["exchange_mw"], 3))
    assert len(found) >= 2


def test_refusals(tmp_path: Path) -> None:
    state = _state(tmp_path / "case", _case())
    with pytest.raises(ElementValidationError, match="from_area 9 is not an area"):
        _run(state, from_area=9, load_profile=[1.0])
    with pytest.raises(ElementValidationError, match="must be two areas"):
        _run(state, to_area=1, load_profile=[1.0])
    document = _case()
    document["generators"][1]["op"] = None
    with pytest.raises(ElementValidationError, match="gen:30-1 has no active power limits"):
        _run(_state(tmp_path / "bare", document), load_profile=[1.0])
