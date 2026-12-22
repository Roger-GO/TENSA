"""VeraGrid's available transfer capacity by hand, and against the network solved again.

``_solved`` is a DC power flow written from the records of the case with numpy alone. The
capacities are held to it by moving the generation they allow and solving each outage anew.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import CaseDocument, validate_case_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.routines import run_routine
from tensa.engines.veragrid.runtime import veragrid_runtime
from tests._exchange import make_exchange


def _state(folder: Path, data: dict[str, Any]) -> Any:
    document = validate_case_document(data)
    folder.mkdir(parents=True, exist_ok=True)
    write_raw_document(document, folder / "case.raw")
    state = veragrid_runtime().make_state(None, "test", None)
    state.load_exchange({
        "document": document.model_dump(mode="json", by_alias=True),
        "raw": str(folder / "case.raw"), "dyr": None, "matpower": None, "native": None,
        "fingerprint": "test", "notes": [],
    })
    return state


def _line(first: int, second: int, x_pu: float, rate: float, **more: Any) -> dict[str, Any]:
    return {
        "key": f"branch:{first}-{second}-1", "from": first, "to": second, "ckt": "1",
        "r_pu": 0.01, "x_pu": x_pu, "b_pu": 0.0, "rate_a_mva": rate, **more,
    }


def _unit(bus: int, ident: str, p_mw: float, **more: Any) -> dict[str, Any]:
    return {
        "key": f"gen:{bus}-{ident}", "bus": bus, "id": ident, "p_mw": p_mw, "q_mvar": 0.0,
        "v_set_pu": 1.0, **more,
    }


def _case(**changes: Any) -> dict[str, Any]:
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
            # 10-30 is written the other way round.
            _line(10, 20, 0.1, 50.0), _line(20, 30, 0.1, 80.0), _line(30, 10, 0.2, 45.0),
            _line(30, 40, 0.1, 5.0), _line(10, 30, 0.05, 1.0, in_service=False, ckt="2",
                                           key="branch:10-30-2"),
        ],
        "generators": [
            _unit(10, "1", 30.0), _unit(10, "2", 10.0), _unit(30, "1", 60.0),
            _unit(30, "2", 500.0, in_service=False),
        ],
        "loads": [
            {"key": "load:30-1", "bus": 30, "id": "1", "p_mw": 100.0, "q_mvar": 5.0},
        ],
        **changes,
    }


def _run(state: Any, sending: int = 1, receiving: int = 2, **options: Any) -> dict[str, Any]:
    return run_routine("veragrid", state, {
        "routine": "transfer_capacity",
        "options": {"from_area": sending, "to_area": receiving, **options},
    })


def _rows(answer: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    return {(row["key"], row["contingency"]): row for row in answer["tables"]["limits"]}


def test_a_triangle_by_hand(tmp_path: Path) -> None:
    # 40 MW go from area 1 to area 2, 20 on each way. Of a MW more, half goes on each.
    state = _state(tmp_path, _case())
    answer = _run(state, consider_contingencies=False)
    assert answer["summary"] == {
        "base_exchange_mw": pytest.approx(40.0), "capacity_mw": pytest.approx(50.0),
        "limiting_key": "branch:30-10-1", "contingency_key": None,
    }
    rows = _rows(answer)
    # The dead end to 40 has nothing to do with the transfer, nor has the line out of service.
    assert set(rows) == {("branch:10-20-1", ""), ("branch:20-30-1", ""), ("branch:30-10-1", "")}
    assert rows["branch:30-10-1", ""]["alpha"] == pytest.approx(-0.5)
    assert rows["branch:10-20-1", ""]["capacity_mw"] == pytest.approx((50.0 - 20.0) / 0.5)
    # Without one way the other takes all: 40 MW already, and each MW more.
    answer = _run(state)
    assert answer["summary"]["capacity_mw"] == pytest.approx(45.0 - 40.0)
    assert answer["summary"]["limiting_key"] == "branch:30-10-1"
    assert answer["summary"]["contingency_key"] in ("branch:10-20-1", "branch:20-30-1")
    rows = _rows(answer)
    assert rows["branch:10-20-1", "branch:30-10-1"]["capacity_mw"] == pytest.approx(10.0)
    assert rows["branch:10-20-1", "branch:30-10-1"]["alpha"] == pytest.approx(1.0)
    assert any("loss of any of 1 branches would split" in note for note in answer["notes"])
    # The other way round, the flow there is gives way first.
    back = _run(state, 2, 1, consider_contingencies=False)
    assert back["summary"]["base_exchange_mw"] == pytest.approx(-40.0)
    assert back["summary"]["capacity_mw"] == pytest.approx((45.0 + 20.0) / 0.5)
    # The session's grid is as it was.
    assert [float(unit.P) for unit in state.grid.generators] == [30.0, 10.0, 60.0, 500.0]


def test_a_branch_past_its_rating_and_none_with_one(tmp_path: Path) -> None:
    case = _case()
    case["lines"][0]["rate_a_mva"] = 15.0
    answer = _run(_state(tmp_path / "full", case), consider_contingencies=False)
    assert answer["summary"]["capacity_mw"] == pytest.approx((15.0 - 20.0) / 0.5)
    assert any("past its rating before anything moves" in note for note in answer["notes"])
    for line in case["lines"]:
        line["rate_a_mva"] = 0.0
    answer = _run(_state(tmp_path / "none", case))
    assert answer["summary"]["capacity_mw"] is None and answer["tables"]["limits"] == []
    assert answer["status"] == "no branch with a rating takes part in the transfer"


def _solved(document: CaseDocument, output: dict[str, float], without: str | None) -> dict[str, float]:
    """The active power of each branch in MW, from the susceptances of the records."""
    place = {bus.number: i for i, bus in enumerate(document.buses)}
    slack = next(place[bus.number] for bus in document.buses if bus.type == "ref")
    matrix, given = np.zeros((len(place), len(place))), np.zeros(len(place))
    ends: dict[str, tuple[int, int, float]] = {}
    for branch in (*document.lines, *document.transformers):
        if branch.in_service and branch.key != without:
            tap = getattr(branch, "tap_ratio", None) or 1.0
            first, second = place[branch.from_bus], place[branch.to_bus]
            b = 1.0 / (branch.x_pu * tap)
            ends[branch.key] = (first, second, b)
            matrix[[first, second], [first, second]] += b
            matrix[[first, second], [second, first]] -= b
    for unit in document.generators:
        given[place[unit.bus]] += output[unit.key]
    for load in document.loads:
        given[place[load.bus]] -= load.p_mw or 0.0
    rest = [i for i in range(len(place)) if i != slack]
    angles = np.zeros(len(place))
    angles[rest] = np.linalg.solve(matrix[np.ix_(rest, rest)], given[rest])
    return {key: b * (angles[first] - angles[second]) for key, (first, second, b) in ends.items()}


@pytest.mark.parametrize("outages", [False, True])
def test_ieee14_against_the_network_solved_again(tmp_path: Path, outages: bool) -> None:
    data = make_exchange(tmp_path / "in", "ieee14/ieee14.raw", "ieee14/ieee14.dyr")["document"]
    area = {bus["number"]: 1 if bus["number"] <= 2 else 2 for bus in data["buses"]}
    for bus in data["buses"]:
        bus["area"] = area[bus["number"]]
    for i, line in enumerate((*data["lines"], *data["transformers"])):
        line["rate_a_mva"] = 190.0 + 7.0 * i
    state = _state(tmp_path / "case", data)
    document = state.require()[1]
    answer = _run(state, consider_contingencies=outages)
    limit = answer["summary"]

    outputs = {unit.key: float(unit.p_mw or 0.0) for unit in document.generators}
    load = sum(row.p_mw or 0.0 for row in document.loads)
    reference = next(bus.number for bus in document.buses if bus.type == "ref")
    slack = next(unit.key for unit in document.generators if unit.bus == reference)
    outputs[slack] += load - sum(outputs.values())
    side = {unit.key: area[unit.bus] for unit in document.generators}
    total = {n: sum(p for key, p in outputs.items() if side[key] == n) for n in (1, 2)}

    def moved(amount: float) -> dict[str, float]:
        return {
            key: p + (amount if side[key] == 1 else -amount) * p / total[side[key]]
            for key, p in outputs.items()
        }

    rates = {row.key: row.rate_a_mva for row in (*document.lines, *document.transformers)}
    # The branch to bus 8 is the one whose loss splits this network.
    rows = (*document.lines, *document.transformers)
    single = [row.key for row in rows if 8 in (row.from_bus, row.to_bus)]
    assert len(single) == 1
    cases = [None, *(key for key in rates if outages and key not in single)]

    def fullest(amount: float) -> tuple[float, str, str | None]:
        return max(
            (abs(flow) / rates[key], key, without)
            for without in cases
            for key, flow in _solved(document, moved(amount), without).items()
        )

    before = _solved(document, outputs, None)
    ties = [row for row in (*document.lines, *document.transformers)
            if area[row.from_bus] != area[row.to_bus]]
    exchange = sum(before[row.key] * (1 if area[row.from_bus] == 1 else -1) for row in ties)
    assert limit["base_exchange_mw"] == pytest.approx(exchange, abs=1e-3)
    # At the capacity one branch is at its rating and none is past it.
    share, key, without = fullest(limit["capacity_mw"])
    assert share == pytest.approx(1.0, abs=1e-5)
    assert (key, without) == (limit["limiting_key"], limit["contingency_key"])


def test_refusals(tmp_path: Path) -> None:
    state = _state(tmp_path / "all", _case())
    with pytest.raises(ElementValidationError, match="from_area 9 is not an area"):
        _run(state, 9, 1)
    with pytest.raises(ElementValidationError, match="must be two areas"):
        _run(state, 1, 1)
    with pytest.raises(ElementValidationError, match="no branch in service joins area 1 to area 3"):
        _run(state, 1, 3)
    with pytest.raises(ElementValidationError, match="no units with an output in service"):
        _run(state, 2, 3)
