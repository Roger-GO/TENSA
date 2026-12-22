"""VeraGrid's transfer between two areas against hand calculation and a linear program.

The linear program of ``_highest_exchange`` is written from the records of the case with numpy
and scipy alone, and solves the network again without a branch for each outage.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import CaseDocument, validate_case_document
from tensa.engines.doc_matpower import write_matpower_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.routines import run_routine
from tensa.engines.veragrid.runtime import veragrid_runtime
from tests._exchange import make_exchange


def _state(folder: Path, data: dict[str, Any]) -> Any:
    document = validate_case_document(data)
    folder.mkdir(parents=True, exist_ok=True)
    write_raw_document(document, folder / "case.raw")
    write_matpower_document(document, folder / "case.m")
    state = veragrid_runtime().make_state(None, "test", None)
    state.load_exchange({
        "document": document.model_dump(mode="json", by_alias=True),
        "raw": str(folder / "case.raw"), "dyr": None, "matpower": str(folder / "case.m"),
        "native": None, "fingerprint": "test", "notes": [],
    })
    return state


def _line(first: int, second: int, x_pu: float, rate: float, **more: Any) -> dict[str, Any]:
    return {
        "key": f"branch:{first}-{second}-1", "from": first, "to": second, "ckt": "1",
        "r_pu": 0.01, "x_pu": x_pu, "b_pu": 0.0, "rate_a_mva": rate, **more,
    }


def _unit(bus: int, ident: str, p_mw: float, low: float, high: float) -> dict[str, Any]:
    return {
        "key": f"gen:{bus}-{ident}", "bus": bus, "id": ident, "p_mw": p_mw, "q_mvar": 0.0,
        "v_set_pu": 1.0, "op": {"p_min_mw": low, "p_max_mw": high},
    }


def _load(bus: int, p_mw: float, **more: Any) -> dict[str, Any]:
    return {"key": f"load:{bus}-1", "bus": bus, "id": "1", "p_mw": p_mw, "q_mvar": 5.0, **more}


def _case(**changes: Any) -> dict[str, Any]:
    """Buses 10 and 20 in area 1, 30 and 40 in area 2, 50 in area 3 behind bus 40.

    The ties are 10-30 (60 MVA) and 30-20 (100 MVA, written the other way round).
    """
    areas = {10: 1, 20: 1, 30: 2, 40: 2, 50: 3}
    return {
        "tensa_case": 1, "name": "areas", "base_mva": 100.0, "freq_hz": 50.0,
        "buses": [
            {
                "key": f"bus:{number}", "number": number, "vn_kv": 110.0, "v_pu": 1.0,
                "area": area, "type": "ref" if number == 10 else "pq" if number == 40 else "pv",
            }
            for number, area in areas.items()
        ],
        "lines": [
            _line(10, 20, 0.1, 0.0), _line(10, 30, 0.1, 60.0), _line(30, 20, 0.2, 100.0),
            _line(30, 40, 0.1, 100.0), _line(40, 50, 0.1, 100.0),
        ],
        "generators": [
            _unit(10, "1", 45.0, 0.0, 70.0), _unit(20, "1", 20.0, 5.0, 60.0),
            _unit(30, "1", 40.0, 10.0, 100.0), _unit(50, "1", 8.0, 0.0, 50.0),
        ],
        "loads": [_load(20, 30.0), _load(30, 10.0), _load(40, 78.0)],
        **changes,
    }


def _run(state: Any, sending: int = 1, receiving: int = 2, **options: Any) -> dict[str, Any]:
    return run_routine("veragrid", state, {
        "routine": "optimal_transfer_capacity",
        "options": {"from_area": sending, "to_area": receiving, **options},
    })


def _by_key(answer: dict[str, Any], table: str, column: str) -> dict[str, float]:
    return {row["key"]: row[column] for row in answer["tables"][table]}


def test_the_limits_of_the_units_end_the_exchange(tmp_path: Path) -> None:
    # The case gives 113 MW for 118 MW of load, so the reference unit starts at 50 MW.
    # Area 1 sends 50 + 20 - 30 = 40 MW. The unit at bus 30 can go down 30 MW, which area 1
    # has room for (20 at bus 10 and 40 at bus 20): 70 MW. The unit of area 3 does not move.
    # The net output of bus 20 is held to nothing: its unit reaches 60 and no more.
    answer = _run(_state(tmp_path, _case()))
    assert answer["converged"] is True
    assert answer["summary"] == {"exchange_mw": pytest.approx(70.0, abs=1e-6), "limiting_key": None}
    assert "Before anything moves, the exchange is 40 MW." in answer["notes"]
    output = _by_key(answer, "generators", "p_mw")
    assert output["gen:30-1"] == pytest.approx(10.0, abs=1e-6)
    assert output["gen:50-1"] == pytest.approx(8.0, abs=1e-6)
    assert output["gen:10-1"] <= 70.0 + 1e-6 and output["gen:20-1"] <= 60.0 + 1e-6
    assert output["gen:10-1"] + output["gen:20-1"] == pytest.approx(100.0, abs=1e-6)
    change = _by_key(answer, "generators", "change_mw")
    assert sum(change.values()) == pytest.approx(0.0, abs=1e-6)
    assert change["gen:30-1"] == pytest.approx(-30.0, abs=1e-6)
    flows = _by_key(answer, "branches", "p_mw")
    assert flows["branch:10-30-1"] - flows["branch:30-20-1"] == pytest.approx(70.0, abs=1e-6)
    loading = _by_key(answer, "branches", "loading_pct")
    assert loading["branch:10-20-1"] is None
    assert loading["branch:30-40-1"] == pytest.approx(70.0, abs=1e-6)


def test_the_loss_of_a_tie_leaves_the_rating_of_the_other(tmp_path: Path) -> None:
    # Without 30-20 all of the exchange is on 10-30, so 60 MW is the most; the loss of 10-30
    # would allow 100. The lines to buses 40 and 50 split the network and are not taken out.
    answer = _run(_state(tmp_path, _case()), consider_contingencies=True)
    assert answer["summary"]["exchange_mw"] == pytest.approx(60.0, abs=1e-3)
    assert answer["summary"]["limiting_key"] == "branch:10-30-1"
    assert any("after the loss of branch:30-20-1" in note for note in answer["notes"])
    assert any("any of 2 branches would split" in note for note in answer["notes"])
    # Nothing is at its rating with the network whole.
    assert max(v for v in _by_key(answer, "branches", "loading_pct").values() if v) < 80.0


def test_a_rating_ends_the_exchange_and_the_best_unit_is_moved(tmp_path: Path) -> None:
    # With 30 MW on 10-30: 1 MW from bus 10 to bus 30 puts 0.75 on it, one from bus 20 0.5,
    # so bus 20 is raised first. At the start 50 MW leave bus 10 and 10 are taken at bus 20:
    # 0.75 * 50 - 0.5 * 10 = 32.5 MW, past the rating, and the unit at bus 10 cannot go down.
    lines = _case()["lines"]
    lines[1]["rate_a_mva"] = 30.0
    answer = _run(_state(tmp_path / "over", _case(lines=lines)))
    assert answer["converged"] is False
    assert "branch:10-30-1 stays 2.5 MW past its own" in answer["status"]
    assert answer["summary"]["exchange_mw"] is None
    # With 40 MVA there are 7.5 MW left, which are 15 MW from bus 20: 40 + 15 = 55.
    lines[1]["rate_a_mva"] = 40.0
    answer = _run(_state(tmp_path / "at", _case(lines=lines)))
    assert answer["summary"] == {
        "exchange_mw": pytest.approx(55.0, abs=1e-6), "limiting_key": "branch:10-30-1",
    }
    change = _by_key(answer, "generators", "change_mw")
    assert change["gen:10-1"] == pytest.approx(0.0, abs=1e-6)
    assert change["gen:20-1"] == pytest.approx(15.0, abs=1e-6)


def test_units_on_one_bus_past_their_limits_and_a_dead_bus(tmp_path: Path) -> None:
    # The unit at bus 20 gives 63 MW with a limit of 60: it stays, and the answer says so. Bus
    # 60 has no line in service, so its load is not served before or after.
    case = _case()
    case["buses"].append({
        "key": "bus:60", "number": 60, "vn_kv": 110.0, "v_pu": 1.0, "area": 2, "type": "pq",
    })
    case["lines"].append(_line(40, 60, 0.1, 50.0, in_service=False))
    case["loads"].append(_load(60, 12.0))
    case["generators"][1] = _unit(20, "1", 63.0, 5.0, 60.0)
    case["generators"].append(_unit(10, "2", 30.0, 0.0, 100.0))
    # The case gives 45 + 30 + 63 + 40 + 8 = 186 MW for 118, so the two units of the reference
    # bus start at 75 - 68 = 7 MW together. The unit at bus 30 goes down 30, which they give.
    answer = _run(_state(tmp_path, case))
    assert answer["converged"] is True
    assert any("gen:20-1 (63 MW)" in note for note in answer["notes"])
    output = _by_key(answer, "generators", "p_mw")
    assert output["gen:20-1"] == pytest.approx(63.0, abs=1e-6)
    assert output["gen:10-1"] + output["gen:10-2"] == pytest.approx(37.0, abs=1e-6)
    assert answer["summary"]["exchange_mw"] == pytest.approx(70.0, abs=1e-6)


def _highest_exchange(document: CaseDocument, sending: int, receiving: int, outages: bool) -> float:
    """The same question as a linear program over the changes of the units, by itself."""
    from scipy.optimize import linprog

    buses = [bus.number for bus in document.buses]
    place = {number: i for i, number in enumerate(buses)}
    area = {bus.number: bus.area for bus in document.buses}
    reference = next(place[bus.number] for bus in document.buses if bus.type == "ref")
    branches = [
        (place[b.from_bus], place[b.to_bus], 1.0 / (b.x_pu * (getattr(b, "tap", None) or 1.0)), b)
        for b in [*document.lines, *document.transformers]
        if b.in_service
    ]

    def factors(without: int | None) -> Any | None:
        """Flows over injections, with one branch out; None where that splits the network."""
        incidence = np.zeros((len(branches), len(buses)))
        weight = np.zeros(len(branches))
        for row, (first, second, b_pu, _record) in enumerate(branches):
            incidence[row, first], incidence[row, second] = 1.0, -1.0
            weight[row] = 0.0 if row == without else b_pu
        matrix = incidence.T @ (weight[:, None] * incidence)
        keep = [i for i in range(len(buses)) if i != reference]
        reduced = matrix[np.ix_(keep, keep)]
        if np.linalg.cond(reduced) > 1e10:
            return None
        answer = np.zeros((len(branches), len(buses)))
        answer[:, keep] = weight[:, None] * incidence[:, keep] @ np.linalg.inv(reduced)
        return answer

    injection = np.zeros(len(buses))
    for load in document.loads:
        injection[place[load.bus]] -= load.p_mw or 0.0
    for unit in document.generators:
        injection[place[unit.bus]] += unit.p_mw or 0.0
    residual = -float(injection.sum())
    injection[reference] += residual
    moving, bounds = [], []
    for unit in document.generators:
        assert unit.op is not None and unit.op.p_max_mw is not None and unit.op.p_min_mw is not None
        output = (unit.p_mw or 0.0) + (residual if place[unit.bus] == reference else 0.0)
        if area[unit.bus] == sending:
            bounds.append((max(0.0, unit.op.p_min_mw - output), unit.op.p_max_mw - output))
        elif area[unit.bus] == receiving:
            bounds.append((unit.op.p_min_mw - output, min(0.0, unit.op.p_max_mw - output)))
        else:
            continue
        moving.append(place[unit.bus])
    rows, limits = [], []
    for without in [None, *range(len(branches))] if outages else [None]:
        table = factors(without)
        if table is None:
            continue
        for row, (_first, _second, _b, record) in enumerate(branches):
            if record.rate_a_mva:
                flow = float(table[row] @ injection)
                rows += [table[row][moving], -table[row][moving]]
                limits += [record.rate_a_mva - flow, record.rate_a_mva + flow]
    whole = factors(None)
    tie = np.zeros(len(branches))
    for row, (first, second, _b, _record) in enumerate(branches):
        ends = (area[buses[first]], area[buses[second]])
        tie[row] = {(sending, receiving): 1.0, (receiving, sending): -1.0}.get(ends, 0.0)
    worth = tie @ whole
    found = linprog(
        -worth[moving], A_ub=np.array(rows), b_ub=limits,
        A_eq=np.ones((1, len(moving))), b_eq=[0.0], bounds=bounds,
    )
    assert found.status == 0, found.message
    return float(worth @ injection - found.fun)


@pytest.fixture(scope="module")
def ieee14(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """IEEE 14 in three areas. The third is fixed, and part of the transfer goes through it."""
    folder = tmp_path_factory.mktemp("transfer-ieee14")
    data: dict[str, Any] = make_exchange(folder, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")["document"]
    for bus in data["buses"]:
        sending, receiving = bus["number"] in (1, 2, 5), bus["number"] in (3, 4, 7, 8, 9)
        bus["area"] = 1 if sending else 2 if receiving else 3
    return data


@pytest.mark.parametrize(
    ("outages", "rating", "limiting"),
    [(False, 60.0, None), (False, 40.0, "branch:4-5-1"), (True, 60.0, "branch:4-5-1")],
)
def test_ieee14_agrees_with_a_linear_program(
    tmp_path: Path, ieee14: dict[str, Any], outages: bool, rating: float, limiting: str | None
) -> None:
    data = copy.deepcopy(ieee14)
    near = {"branch:1-2-1": 110.0, "branch:1-5-1": 100.0}
    for record in [*data["lines"], *data["transformers"]]:
        record["rate_a_mva"] = near.get(record["key"], rating)
    data["transformers"][0]["rate_a_mva"] = 0.0
    state = _state(tmp_path / "case", data)
    answer = _run(state, consider_contingencies=outages)
    assert answer["converged"] is True, answer["status"]
    # Two solvers of one linear program, whose optimum they agree on to 1e-6 MW.
    expected = _highest_exchange(validate_case_document(data), 1, 2, outages)
    assert answer["summary"]["exchange_mw"] == pytest.approx(expected, abs=1e-4)
    assert answer["summary"]["limiting_key"] == limiting
    assert not state.grid.get_contingency_groups()


def test_refusals(tmp_path: Path) -> None:
    state = _state(tmp_path / "case", _case())
    for sending, receiving, reason in (
        (9, 2, "from_area 9 is not an area"),
        (1, 9, "to_area 9 is not an area"),
        (1, 1, "must be two areas"),
        (1, 3, "no branch in service joins area 1 to area 3"),
    ):
        with pytest.raises(ElementValidationError, match=reason):
            _run(state, sending, receiving)
    units = _case()["generators"]
    units[2]["op"] = None
    with pytest.raises(ElementValidationError, match="gen:30-1 has no active power limits"):
        _run(_state(tmp_path / "bare", _case(generators=units)))
