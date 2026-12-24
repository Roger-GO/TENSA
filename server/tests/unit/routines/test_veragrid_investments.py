"""VeraGrid's investment evaluation against power flows worked out by hand and by scipy."""

from __future__ import annotations

import copy
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import validate_case_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.routines import run_routine
from tensa.engines.veragrid.runtime import veragrid_runtime
from tensa.engines.veragrid.static import run_pflow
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


def _bus(number: int, kind: str = "pq", **more: Any) -> dict[str, Any]:
    return {
        "key": f"bus:{number}", "number": number, "vn_kv": 110.0, "type": kind, "v_pu": 1.0, **more,
    }


def _line(first: int, second: int, r_pu: float, x_pu: float, rate: float) -> dict[str, Any]:
    return {
        "key": f"branch:{first}-{second}-1", "from": first, "to": second, "ckt": "1",
        "r_pu": r_pu, "x_pu": x_pu, "b_pu": 0.04, "rate_a_mva": rate,
    }


def _load(bus: int, p_mw: float, q_mvar: float) -> dict[str, Any]:
    return {"key": f"load:{bus}-1", "bus": bus, "id": "1", "p_mw": p_mw, "q_mvar": q_mvar}


def _case(**changes: Any) -> dict[str, Any]:
    """A feeder 10-20-30, whose second line has no rating, and bus 40 with a load by itself."""
    return {
        "tensa_case": 1, "name": "plan", "base_mva": 100.0, "freq_hz": 50.0,
        "buses": [_bus(10, "ref"), _bus(20), _bus(30), _bus(40), _bus(50, "isolated")],
        "lines": [_line(10, 20, 0.02, 0.1, 60.0), _line(20, 30, 0.03, 0.12, 0.0)],
        "generators": [{
            "key": "gen:10-1", "bus": 10, "id": "1", "p_mw": 90.0, "q_mvar": 0.0, "v_set_pu": 1.0,
        }],
        "loads": [_load(20, 30.0, 10.0), _load(30, 55.0, 25.0), _load(40, 8.0, 2.0)],
        **changes,
    }


def _new(name: str, first: int, second: int, **more: Any) -> dict[str, Any]:
    return {
        "name": name, "from_key": f"bus:{first}", "to_key": f"bus:{second}", "r_pu": 0.02,
        "x_pu": 0.1, "b_pu": 0.02, "rate_mva": 40.0, "capex": 3.0, **more,
    }


def _run(state: Any, candidates: list[dict[str, Any]], **options: Any) -> dict[str, Any]:
    return run_routine("veragrid", state, {
        "routine": "investments", "options": {"candidates": candidates, **options},
    })


def _rows(answer: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {row["names"]: row for row in answer["tables"]["combinations"]}


def _power_flow(state: Any) -> dict[str, Any]:
    _exchange, document, grid, keys = state.require()
    return run_pflow(grid, keys, document)


def _by_itself(data: dict[str, Any], built: list[dict[str, Any]], low: float) -> dict[str, float]:
    """The scores from the node equations, solved with scipy; bus 10 holds 1 pu."""
    from scipy.optimize import fsolve

    branches = [
        (b["from"], b["to"], b["r_pu"], b["x_pu"], b["b_pu"], b["rate_a_mva"]) for b in data["lines"]
    ] + [
        (int(c["from_key"][4:]), int(c["to_key"][4:]), c["r_pu"], c["x_pu"], c["b_pu"], c["rate_mva"] or 0.0)
        for c in built
    ]
    live = sorted({bus for branch in branches for bus in branch[:2]})
    place = {bus: i for i, bus in enumerate(live)}
    power = np.zeros(len(live), dtype=complex)
    for load in data["loads"]:
        if load["bus"] in place:
            power[place[load["bus"]]] -= complex(load["p_mw"], load["q_mvar"]) / 100.0

    def flows(voltage: Any) -> list[tuple[int, int, complex, complex, float]]:
        answer = []
        for first, second, r, x, b, rate in branches:
            i, j = place[first], place[second]
            through = (voltage[i] - voltage[j]) / complex(r, x)
            answer.append((
                i, j, voltage[i] * np.conj(through + 0.5j * b * voltage[i]),
                voltage[j] * np.conj(-through + 0.5j * b * voltage[j]), rate,
            ))
        return answer

    def mismatch(parts: Any) -> Any:
        voltage = np.concatenate([[1.0], parts[: len(live) - 1] + 1j * parts[len(live) - 1 :]])
        left = power.copy()
        for i, j, sent, received, _rate in flows(voltage):
            left[i] -= sent
            left[j] -= received
        return np.concatenate([left[1:].real, left[1:].imag])

    start = np.concatenate([np.ones(len(live) - 1), np.zeros(len(live) - 1)])
    parts = fsolve(mismatch, start, xtol=1e-13)
    assert np.max(np.abs(mismatch(parts))) < 1e-10
    voltage = np.concatenate([[1.0], parts[: len(live) - 1] + 1j * parts[len(live) - 1 :]])
    solved = flows(voltage)
    past = [
        100.0 * max(abs(sent), abs(received)) / rate - 1.0
        for _i, _j, sent, received, rate in solved if rate > 0.0
    ]
    # Buses 10 to 40 are in service; one with no line has no voltage, all of the limit short.
    short = [max(low - abs(value), 0.0) for value in voltage] + [low] * (4 - len(live))
    return {
        "loss_mw": 100.0 * sum((sent + received).real for _i, _j, sent, received, _r in solved),
        "overload_score": sum(100.0 * value for value in past if value > 0.0),
        "voltage_score": sum(short),
    }


def test_every_combination_of_a_small_network(tmp_path: Path) -> None:
    data = _case()
    candidates = [
        _new("tie", 40, 30, capex=2.0), _new("second", 30, 10, capex=5.0),
        _new("free", 20, 10, rate_mva=None, capex=30.0),
    ]
    state = _state(tmp_path, data)
    answer = _run(state, candidates, v_min_pu=0.98)
    assert answer["converged"] is True and answer["status"] == "solved"
    rows = _rows(answer)
    assert len(rows) == 8
    for names, row in rows.items():
        built = [c for c in candidates if c["name"] in names.split(", ")]
        assert (names == "none") == (not built)
        expected = _by_itself(data, built, 0.98)
        assert row["capex"] == pytest.approx(sum(c["capex"] for c in built))
        for column, value in expected.items():
            assert row[column] == pytest.approx(value, abs=1e-4), (names, column)
        assert row["total_score"] == pytest.approx(row["capex"] + sum(expected.values()), abs=1e-3)
    # The feeder is far past its rating, and a second way to bus 30 takes half of that away.
    assert rows["none"]["overload_score"] > 50.0
    assert rows["second"]["overload_score"] < rows["none"]["overload_score"] / 2.0
    best = min(rows.values(), key=lambda row: float(row["total_score"]))
    assert answer["summary"]["best"] == best["names"] == answer["tables"]["combinations"][0]["names"]
    assert any("Without supply" in note and "load:40-1" in note for note in answer["notes"])
    # The session's own grid has none of the candidates.
    assert len(state.grid.get_branches()) == 2


def test_the_fuller_end_counts_and_no_limits_give_no_voltage_score(tmp_path: Path) -> None:
    # A lossless line of 0.1 pu with 100 MW at bus 20 and no reactive power there: sin 2d = 0.2
    # and V = cos d. The end at bus 20 carries 100 MVA and the other one takes up the reactive
    # power of the line as well, 100 sin2(d) / 0.1 MVAr. The line is written from bus 20, so
    # its first end is the emptier one. Its rating is 100 MVA.
    line = {**_line(20, 10, 0.0, 0.1, 100.0), "b_pu": 0.0}
    state = _state(tmp_path, _case(lines=[line], loads=[_load(20, 100.0, 0.0)]))
    answer = _run(state, [_new("twin", 10, 20, r_pu=0.0, b_pu=0.0, rate_mva=60.0, capex=0.2)])
    angle = 0.5 * math.asin(0.2)
    row = _rows(answer)["none"]
    full = math.hypot(100.0, 1000.0 * math.sin(angle) ** 2)
    assert row["overload_score"] == pytest.approx(full - 100.0, abs=1e-5)
    assert row["loss_mw"] == pytest.approx(0.0, abs=1e-6)
    assert row["voltage_score"] is None
    assert row["total_score"] == pytest.approx(full - 100.0, abs=1e-5)
    assert any("No voltage limits" in note for note in answer["notes"])
    # The twin costs less than the overload it takes away: half of 100 MW is within 60 MVA.
    assert answer["summary"]["best"] == "twin"
    assert _rows(answer)["twin"]["total_score"] == pytest.approx(0.2, abs=1e-6)
    assert _run(state, [_new("twin", 10, 20, capex=9.0)])["summary"]["best"] == "none"


def test_a_ranked_choice_when_there_are_too_many_combinations(tmp_path: Path) -> None:
    # Four candidates have 16 combinations. None, all, each alone, all but each and the first
    # two of the ranking are 11.
    candidates = [
        _new("a", 30, 10, capex=4.0), _new("b", 30, 20, capex=50.0),
        _new("c", 20, 10, capex=3.0), _new("d", 40, 20, capex=80.0),
    ]
    state = _state(tmp_path, _case())
    every = _rows(_run(state, candidates))
    assert len(every) == 16
    answer = _run(state, candidates, evaluations=11)
    some = _rows(answer)
    assert len(some) == 11
    for names, row in some.items():
        assert row == pytest.approx(every[names])
    assert any("11 of the 16 combinations" in note for note in answer["notes"])
    # Benefit over cost puts the two cheap ways to the loads first, so both are in together.
    assert "a, c" in some
    assert answer["summary"]["best"] == min(some, key=lambda n: float(some[n]["total_score"]))
    with pytest.raises(ElementValidationError, match="at least 11 evaluations, got 10"):
        _run(state, candidates, evaluations=10)


def test_a_combination_without_a_solution_is_said_to_have_none(tmp_path: Path) -> None:
    # 30 has no power flow over the feeder with this load; over a second line it has one.
    loads = [_load(20, 30.0, 10.0), _load(30, 190.0, 80.0)]
    state = _state(tmp_path, _case(loads=loads))
    strong = _new("strong", 30, 10, r_pu=0.001, x_pu=0.02, rate_mva=400.0)
    answer = _run(state, [strong])
    assert answer["converged"] is True
    assert answer["status"] == "1 combination(s) have no power flow solution"
    assert answer["summary"]["best"] == "strong"
    row = _rows(answer)["none"]
    assert row["capex"] == 0.0 and row["total_score"] is None and row["loss_mw"] is None
    assert answer["tables"]["combinations"][-1] is not None
    assert any("no solution with: none" in note for note in answer["notes"])
    weak = _run(state, [_new("weak", 40, 30, x_pu=0.5)])
    assert weak["converged"] is False and weak["summary"]["best"] is None


def test_ieee14_agrees_with_the_case_that_has_the_line(tmp_path: Path) -> None:
    data = make_exchange(tmp_path / "in", "ieee14/ieee14.raw", "ieee14/ieee14.dyr")["document"]
    candidate = _new("new", 1, 3, x_pu=0.15, rate_mva=70.0, capex=1.5)
    data["buses"][0]["vn_kv"] = data["buses"][2]["vn_kv"]
    answer = _run(_state(tmp_path / "study", data), [candidate], v_min_pu=1.02, v_max_pu=1.05)
    built = copy.deepcopy(data)
    built["lines"].append({**_line(1, 3, 0.02, 0.15, 70.0), "b_pu": 0.02})
    for names, case in (("none", data), ("new", built)):
        flow = _power_flow(_state(tmp_path / names, case))
        lines = flow["line_flows"].values()
        row = _rows(answer)[names]
        assert row["loss_mw"] == pytest.approx(sum(line["loss"] for line in lines), abs=1e-4)
        past = [line["loading_pct"] - 100.0 for line in lines if line["loading_pct"] is not None]
        assert row["overload_score"] == pytest.approx(sum(p for p in past if p > 0.0), abs=1e-4)
        outside = [max(1.02 - v, v - 1.05, 0.0) for v in flow["bus_voltages"].values()]
        assert row["voltage_score"] == pytest.approx(sum(outside), abs=1e-6)


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"from_key": "bus:404"}, "unknown bus key 'bus:404'"),
        ({"from_key": "bus:50"}, "bus:50 is out of service"),
        ({"to_key": "bus:10"}, "the same bus at both ends"),
        ({"to_key": "bus:40"}, "joins 110 kV to 20 kV"),
        ({"x_pu": 0.0}, "x_pu must not be zero"),
        ({"capex": None}, "capex in row . of candidates is missing"),
        ({"capex": -1.0}, "capex must not be negative"),
        ({"rate_mva": -1.0}, "rate_mva must not be negative"),
        ({"name": " "}, "needs a name"),
        ({"name": "a, b"}, "without a comma"),
        ({"name": "other"}, "other is used more than once"),
    ],
)
def test_refusals(tmp_path: Path, change: dict[str, Any], reason: str) -> None:
    data = _case()
    data["buses"][3]["vn_kv"] = 20.0
    with pytest.raises(ElementValidationError, match=reason):
        _run(_state(tmp_path, data), [_new("other", 20, 30), {**_new("new", 10, 20), **change}])
