"""VeraGrid's candidates against overloads, by hand and against the network solved again."""

from __future__ import annotations

import copy
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import CaseDocument, validate_case_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.routines import run_routine
from tensa.engines.veragrid.runtime import veragrid_runtime
from tensa.engines.veragrid.static import run_pflow
from tests._exchange import make_exchange

# Not 100, so that a power in pu and one in MW are never mistaken for each other.
_BASE = 250.0
_PRICES = {
    "max_injection_mw": 50.0, "line_cost_per_mva": 10.0, "generator_cost_per_mw": 20.0,
    "battery_cost_per_mwh": 30.0, "battery_hours": 2.0,
}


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


def _line(first: int, second: int, rate: float, **more: Any) -> dict[str, Any]:
    return {
        "key": f"branch:{first}-{second}-1", "from": first, "to": second, "ckt": "1",
        "r_pu": 0.0, "x_pu": 0.1, "b_pu": 0.0, "rate_a_mva": rate, **more,
    }


def _case(direct: float, load: float = 120.0) -> dict[str, Any]:
    """120 MW from 10 to 30, directly and by 20, which is twice as far; 40 hangs on 30.

    Both ends hold 1 pu, so the flows have a closed form. The line from 10 to 20 has no rating.
    """
    return {
        "tensa_case": 1, "name": "overloads", "base_mva": _BASE, "freq_hz": 50.0,
        "buses": [
            {"key": f"bus:{n}", "number": n, "vn_kv": 110.0, "type": kind, "v_pu": 1.0}
            for n, kind in ((10, "ref"), (20, "pq"), (30, "pv"), (40, "pq"))
        ],
        "lines": [
            _line(10, 20, 0.0), _line(20, 30, 200.0), _line(30, 10, direct),
            _line(30, 40, 100.0),
            _line(20, 30, 1.0, key="branch:20-30-2", ckt="2", in_service=False),
        ],
        "generators": [
            {"key": f"gen:{n}-1", "bus": n, "id": "1", "p_mw": 0.0, "q_mvar": 0.0, "v_set_pu": 1.0}
            for n in (10, 30)
        ],
        "loads": [{"key": "load:30-1", "bus": 30, "id": "1", "p_mw": load, "q_mvar": 7.0}],
    }


def _run(state: Any, **options: Any) -> dict[str, Any]:
    return run_routine(
        "veragrid", state, {"routine": "candidate_investments", "options": {**_PRICES, **options}}
    )


def _overloads(answer: dict[str, Any]) -> dict[tuple[str, str | None], float]:
    return {(row["key"], row["outage"]): row["loading_pct"] for row in answer["tables"]["overloads"]}


def _candidates(answer: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {row["name"]: row for row in answer["tables"]["candidates"]}


def _reactive(p_mw: float) -> float:
    """What a line of 0.1 pu between two buses at 1 pu takes in at each end, in MVAr."""
    return _BASE * (1.0 - math.cos(math.asin(p_mw / _BASE * 0.1))) / 0.1


def test_a_branch_past_its_rating_by_hand(tmp_path: Path) -> None:
    # The direct line carries 80 MW, and 120 MW without either of the other two.
    state = _state(tmp_path, _case(50.0))
    answer = _run(state)
    q = _reactive(80.0)
    rows = _overloads(answer)
    assert rows.pop(("branch:30-10-1", None)) == pytest.approx(100.0 * math.hypot(80.0, q) / 50.0)
    ((key, outage), loading), = rows.items()
    assert key == "branch:30-10-1" and outage in ("branch:10-20-1", "branch:20-30-1")
    assert loading == pytest.approx(100.0 * math.hypot(120.0, q) / 50.0)
    assert any("any of 1 branches would split" in note for note in answer["notes"])

    found = _candidates(answer)
    assert answer["summary"] == {"overloads": 2, "candidates": 4}
    assert all(row["relieves"] == "branch:30-10-1" for row in found.values())
    # The upgrade is to the next whole MVA past 120.01, and nothing is left to do.
    upgrade = found["upgrade branch:30-10-1"]
    assert (upgrade["size"], upgrade["cost_usd"], upgrade["overloads_left"]) == (121.0, 1210.0, 0)
    # A second line makes it 48 MW on each. Without a third of the way there are 60 MW on each,
    # and without one of the two 80 on the other: each has three outages that overload it.
    line = found["line bus:30 to bus:10"]
    assert (line["size"], line["cost_usd"], line["overloads_left"]) == (50.0, 500.0, 6)
    # 50 MW at bus 30 leave 70, or 47 on the direct line: too much with either way round out.
    for name, cost in (("generator bus:30", 1000.0), ("battery bus:30", 3000.0)):
        assert found[name]["size"] == 50.0 and found[name]["to_bus"] is None
        assert found[name]["cost_usd"] == pytest.approx(cost)
        assert found[name]["overloads_left"] == 2
    # As much as it takes: two thirds of what is given at bus 30 come off the direct line.
    unit = _candidates(_run(state, max_injection_mw=500.0))["generator bus:30"]
    assert unit["size"] == pytest.approx((math.hypot(120.0, q) - 50.0) * 1.5, rel=1e-6)
    assert unit["overloads_left"] == 0
    # The session's grid is as it was.
    assert [float(branch.rate) for branch in state.grid.get_branches()][2] == 50.0


def test_overloads_after_an_outage_only(tmp_path: Path) -> None:
    # Also after the loss of the line that has no rating of its own.
    answer = _run(_state(tmp_path, _case(100.0)))
    loading = pytest.approx(math.hypot(120.0, _reactive(80.0)))
    assert _overloads(answer) == {
        ("branch:30-10-1", "branch:10-20-1"): loading,
        ("branch:30-10-1", "branch:20-30-1"): loading,
    }


def test_nothing_to_build_and_nothing_solved(tmp_path: Path) -> None:
    answer = _run(_state(tmp_path / "well", _case(150.0)))
    assert answer["converged"] is True and answer["summary"] == {"overloads": 0, "candidates": 0}
    assert answer["status"].startswith("no branch is past its rating")
    answer = _run(_state(tmp_path / "past", _case(150.0, load=9000.0)))
    assert answer["converged"] is False


def _factor(document: CaseDocument, lost: Any) -> dict[str, float]:
    """The MW each branch takes over of a MW that ``lost`` carried, from a DC network without it."""
    place = {bus.number: i for i, bus in enumerate(document.buses)}
    matrix, ends = np.zeros((len(place), len(place))), {}
    for branch in (*document.lines, *document.transformers):
        if branch.key != lost.key:
            first, second = place[branch.from_bus], place[branch.to_bus]
            b = 1.0 / (branch.x_pu * (getattr(branch, "tap", None) or 1.0))
            ends[branch.key] = (first, second, b)
            matrix[[first, second], [first, second]] += b
            matrix[[first, second], [second, first]] -= b
    given = np.zeros(len(place))
    given[place[lost.from_bus]], given[place[lost.to_bus]] = 1.0, -1.0
    angles = np.zeros(len(place))
    angles[1:] = np.linalg.solve(matrix[1:, 1:], given[1:])
    return {key: b * (angles[first] - angles[second]) for key, (first, second, b) in ends.items()}


def test_ieee14_against_the_network_solved_again(tmp_path: Path) -> None:
    data = make_exchange(tmp_path / "in", "ieee14/ieee14.raw", "ieee14/ieee14.dyr")["document"]
    rates = [150.0, 80.0, 65.0, 50.0, 30.0, 25.0, 45.0, 15.0, 20.0, 12.0]
    for i, line in enumerate((*data["lines"], *data["transformers"])):
        line["rate_a_mva"] = rates[i % len(rates)]
    state = _state(tmp_path / "case", data)
    _exchange, document, grid, keys = state.require()
    flows = run_pflow(grid, keys, document)["line_flows"]
    branches = {row.key: row for row in (*document.lines, *document.transformers)}
    expected: dict[tuple[str, str | None], float] = {}
    after: dict[str, dict[str | None, float]] = {
        key: {None: math.hypot(flow["p"], flow["q"])} for key, flow in flows.items()
    }
    for key, flow in flows.items():
        after[key][None] = max(after[key][None], math.hypot(flow["p_to"], flow["q_to"]))
    for lost, branch in branches.items():
        if 8 in (branch.from_bus, branch.to_bus):
            continue  # The only branch whose loss splits the network.
        for key, share in _factor(document, branch).items():
            more, flow = share * flows[lost]["p"], flows[key]
            after[key][lost] = max(
                math.hypot(flow["p"] + more, flow["q"]), math.hypot(flow["p_to"] - more, flow["q_to"])
            )
    for key, sizes in after.items():
        rate = branches[key].rate_a_mva or 0.0
        over = {out: 100.0 * size / rate for out, size in sizes.items() if size > rate}
        if None in over:
            worst = max(over, key=lambda out: over[out])
            # More than what the rounding of a factor of zero gives.
            listed = {None, worst} if over[worst] > over[None] + 1e-3 else {None}
            over = {out: over[out] for out in listed}
        expected.update({(key, out): value for out, value in over.items()})
    assert len(expected) > 5

    answer = _run(state, corridors=2, max_injection_mw=80.0)
    found = _overloads(answer)
    assert set(found) == set(expected)
    for mark, value in expected.items():
        assert found[mark] == pytest.approx(value, rel=1e-4), mark
    assert any("for the 2 most overloaded of" in note for note in answer["notes"])
    assert len({row["relieves"] for row in answer["tables"]["candidates"]}) <= 2

    # What is left with a new unit is what the study finds in a case that has one.
    unit = next(row for row in answer["tables"]["candidates"] if row["kind"] == "generator")
    built = copy.deepcopy(data)
    built["loads"].append({
        "key": "load:new", "bus": int(unit["bus"].split(":")[1]), "id": "N",
        "p_mw": -unit["size"], "q_mvar": 0.0,
    })
    again = _run(_state(tmp_path / "built", built))
    assert unit["overloads_left"] == again["summary"]["overloads"] != answer["summary"]["overloads"]


@pytest.mark.parametrize("missing", list(_PRICES))
def test_prices_are_asked_for(missing: str) -> None:
    with pytest.raises(ElementValidationError, match=f"needs {missing}"):
        _run(None, **{missing: None})
