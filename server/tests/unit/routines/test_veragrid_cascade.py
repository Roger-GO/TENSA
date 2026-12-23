"""VeraGrid's cascading outages against flows worked out by hand and ANDES's power flow."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import validate_case_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.routines import run_routine
from tensa.engines.veragrid.runtime import veragrid_runtime
from tests._exchange import andes_power_flow, make_exchange


def _line(ends: tuple[int, int], ckt: str, rate: float, **more: Any) -> dict[str, Any]:
    first, second = ends
    return {
        "key": f"branch:{first}-{second}-{ckt}", "from": first, "to": second, "ckt": ckt,
        "r_pu": 0.0, "x_pu": 0.1, "b_pu": 0.0, "rate_a_mva": rate, **more,
    }


def _unit(bus: int, ident: str, p_mw: float) -> dict[str, Any]:
    return {
        "key": f"gen:{bus}-{ident}", "bus": bus, "id": ident, "p_mw": p_mw, "q_mvar": 0.0,
        "v_set_pu": 1.0, "q_min_mvar": -200.0, "q_max_mvar": 200.0, "mbase_mva": 100.0,
    }


def _state(folder: Path, lines: list[dict[str, Any]], units: list[dict[str, Any]]) -> Any:
    """Bus 10 feeds bus 20 over the given lines; bus 20 holds its voltage when it has a unit.

    Load of 80 MW at bus 30, and 10 MW at bus 20 that partly follow the voltage. Bus 40 has 5 MW and no line in service.
    """
    holds = {unit["bus"] for unit in units}
    document = validate_case_document({
        "tensa_case": 1, "name": "cascade", "base_mva": 100.0, "freq_hz": 50.0,
        "buses": [
            {
                "key": f"bus:{n}", "number": n, "vn_kv": 110.0, "v_pu": 1.0,
                "type": "ref" if n == 10 else "pv" if n in holds else "pq",
            }
            for n in (10, 20, 30, 40)
        ],
        "lines": lines,
        "generators": units,
        "loads": [
            {
                "key": "load:20-1", "bus": 20, "id": "1", "p_mw": 10.0, "q_mvar": 0.0,
                "zip": {"p": [0.2, 0.3, 0.5], "q": [0.0, 0.0, 1.0]},
            },
            {"key": "load:30-1", "bus": 30, "id": "1", "p_mw": 80.0, "q_mvar": 0.0},
            {"key": "load:30-2", "bus": 30, "id": "2", "p_mw": -5.0, "q_mvar": 0.0},
            {"key": "load:40-1", "bus": 40, "id": "1", "p_mw": 5.0, "q_mvar": 0.0},
        ],
    })
    folder.mkdir()
    write_raw_document(document, folder / "case.raw")
    state = veragrid_runtime().make_state(None, "test", None)
    state.load_exchange({
        "document": document.model_dump(mode="json", by_alias=True),
        "raw": str(folder / "case.raw"), "dyr": None, "matpower": None, "native": None,
        "fingerprint": "test", "notes": [],
    })
    return state


def _run(state: Any, outages: list[str], **options: Any) -> dict[str, Any]:
    return run_routine(
        "veragrid", state, {"routine": "cascade", "options": {"outages": outages, **options}}
    )


def _trips(answer: dict[str, Any]) -> dict[str, tuple[int, float | None]]:
    return {row["key"]: (row["stage"], row["loading_pct"]) for row in answer["tables"]["trips"]}


def _two_circuit_mva(p_mw: float, x_pu: float) -> float:
    """What a lossless line between two buses at 1 pu carries at either end, in MVA.

    P = sin(d) / X and Q = (1 - cos(d)) / X at both ends, on 100 MVA.
    """
    angle = math.asin(p_mw / 100.0 * x_pu)
    return 100.0 * math.hypot(math.sin(angle), 1.0 - math.cos(angle)) / x_pu


@pytest.fixture(scope="module")
def held(tmp_path_factory: pytest.TempPathFactory) -> Any:
    """Both ends of three parallel circuits hold 1 pu, so their flows have a closed form.

    Bus 20 needs 10 + 80 - 5 = 85 MW less the 15 MW of its own unit: 70 MW over the
    circuits. The line on to bus 30 has no rating. A line to bus 40 is out of service.
    """
    lines = [
        _line((10, 20), "1", 80.0),
        _line((10, 20), "2", 30.0),
        _line((10, 20), "3", 60.0),
        _line((20, 30), "1", 0.0),
        _line((10, 40), "1", 1.0, in_service=False),
    ]
    units = [_unit(10, "1", 40.0), _unit(10, "2", 0.0), _unit(20, "1", 15.0)]
    return _state(tmp_path_factory.mktemp("held") / "case", lines, units)


def test_parallel_circuits_trip_one_after_the_other(held: Any) -> None:
    # 70/3 MW each at first; 35 MW on two after the outage (circuit 2 is past its 30 MVA);
    # then 70 MW on circuit 3 alone, past its 60. Bus 20 keeps its own unit, which VeraGrid
    # takes as the reference there, so no load is lost. Bus 40 was a part of its own before:
    # {10}, {20, 30} and {40} at the end.
    answer = _run(held, ["branch:10-20-1"])
    assert answer["converged"] is True
    trips = _trips(answer)
    assert {key: stage for key, (stage, _loading) in trips.items()} == {
        "branch:10-20-1": 1, "branch:10-20-2": 2, "branch:10-20-3": 3,
    }
    # The power flow is solved to 1e-6 pu, a ten thousandth of an MVA.
    for key, p_mw, rate in (
        ("branch:10-20-1", 70.0 / 3.0, 80.0),
        ("branch:10-20-2", 35.0, 30.0),
        ("branch:10-20-3", 70.0, 60.0),
    ):
        assert trips[key][1] == pytest.approx(100.0 * _two_circuit_mva(p_mw, 0.1) / rate, abs=1e-3)
    assert answer["summary"] == {"stages": 3, "load_lost_mw": 0.0, "islands": 3}
    assert any("not counted: load:40-1" in note for note in answer["notes"])


def test_the_threshold_is_the_one_asked_for(held: Any) -> None:
    # After the outage circuit 2 is at 117 % and circuit 3 at 58 %; 70 MW on one circuit
    # would be 117 % of circuit 3. So 120 % stops after the outage and 110 % does not.
    assert _run(held, ["branch:10-20-1"], trip_loading_pct=120.0)["summary"]["stages"] == 1
    assert _run(held, ["branch:10-20-1"], trip_loading_pct=110.0)["summary"]["stages"] == 3
    # At 50 % circuits 2 and 3 are both past it at once, and circuit 2 was from the start.
    answer = _run(held, ["branch:10-20-1"], trip_loading_pct=50.0)
    assert [row["stage"] for row in answer["tables"]["trips"]] == [1, 2, 2]
    assert any("before the first outage: branch:10-20-2" in note for note in answer["notes"])


def test_a_part_without_a_source_loses_its_load(tmp_path: Path) -> None:
    # With no unit at bus 20 the loss of both circuits leaves 20 and 30 without a source:
    # 10 + 80 MW are lost, and the 5 MW a negative load gives is no load.
    lines = [_line((10, 20), "1", 100.0), _line((10, 20), "2", 70.0), _line((20, 30), "1", 0.0)]
    state = _state(tmp_path / "case", lines, [_unit(10, "1", 85.0)])
    answer = _run(state, ["branch:10-20-1"])
    assert {key: stage for key, (stage, _loading) in _trips(answer).items()} == {
        "branch:10-20-1": 1, "branch:10-20-2": 2,
    }
    assert answer["summary"] == {"stages": 2, "load_lost_mw": 90.0, "islands": 3}


def test_a_line_overloaded_at_its_far_end_alone_trips(tmp_path: Path) -> None:
    """The line is written from the load to the source, so its to end carries the more."""
    import VeraGridEngine as vg

    # Bus 10 feeds the reactive losses of the line, so more apparent power is at its end.
    lines = [_line((10, 20), "1", 0.0), _line((20, 10), "2", 90.0), _line((20, 30), "1", 0.0)]
    state = _state(tmp_path / "case", lines, [_unit(10, "1", 85.0)])
    grid, keys = state.fresh_grid()
    keys.branches["branch:10-20-1"].active = False
    solved = vg.power_flow(grid, vg.PowerFlowOptions())
    place = [id(branch) for branch in grid.get_branches()].index(id(keys.branches["branch:20-10-2"]))
    near, far = abs(solved.Sf[place]), abs(solved.St[place])
    assert far > near + 0.5
    middle = 100.0 * (near + far) / 2.0 / 90.0
    answer = _run(state, ["branch:10-20-1"], trip_loading_pct=middle)
    assert _trips(answer)["branch:20-10-2"] == (2, pytest.approx(100.0 * far / 90.0, abs=1e-6))


def test_the_reference_bus_gives_nothing_without_a_unit(tmp_path: Path) -> None:
    # With both units of the reference bus out, the unit at bus 20 feeds the 85 MW and the
    # circuits carry nothing. Were bus 10 still a source, they would carry 35 MW each.
    lines = [_line((10, 20), "1", 40.0), _line((10, 20), "2", 40.0), _line((20, 30), "1", 80.0)]
    units = [_unit(10, "1", 40.0), _unit(10, "2", 30.0), _unit(20, "1", 15.0)]
    state = _state(tmp_path / "case", lines, units)
    answer = _run(state, ["gen:10-1", "gen:10-2"], trip_loading_pct=50.0)
    # 35 MW is 87 % of 40 MVA, but the generators go first and nothing flows after that;
    # the line to bus 30 carries its 75 MW whatever happens.
    assert _trips(answer) == {
        "gen:10-1": (1, None),
        "gen:10-2": (1, None),
        "branch:20-30-1": (2, pytest.approx(100.0 * 75.0 / 80.0, rel=0.02)),
    }
    assert answer["summary"]["load_lost_mw"] == 80.0
    # One unit of the two is enough to keep the bus a source.
    one = _run(state, ["gen:10-1"], trip_loading_pct=50.0)
    assert _trips(one)["branch:10-20-1"][0] == 2


def test_a_stage_without_a_solution_says_so(tmp_path: Path) -> None:
    # A lossless line of 1.0 pu can bring a load at unity power factor at most
    # V^2 / (2 X) = 50 MW, and 85 MW are asked of it once the strong circuit is out.
    lines = [
        _line((10, 20), "1", 200.0), _line((10, 20), "2", 200.0, x_pu=1.0),
        _line((20, 30), "1", 0.0),
    ]
    state = _state(tmp_path / "case", lines, [_unit(10, "1", 85.0)])
    answer = _run(state, ["branch:10-20-1"])
    assert answer["converged"] is False
    assert "after stage 1 has no solution" in answer["status"]
    assert answer["summary"]["load_lost_mw"] is None
    assert list(_trips(answer)) == ["branch:10-20-1"]


def test_an_element_out_already_does_not_trip(held: Any) -> None:
    answer = _run(held, ["branch:10-40-1"])
    assert answer["tables"]["trips"] == []
    assert any("not tripped: branch:10-40-1" in note for note in answer["notes"])


def test_ieee14_agrees_with_andes_and_leaves_the_session_alone(tmp_path: Path) -> None:
    names = ("ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    exchange = make_exchange(tmp_path / "case", *names)
    # Line 1-2 gets a rating that ANDES's flow is 110 % of; the others keep the case's.
    flows = andes_power_flow(tmp_path / "check", *names)["branch"]
    mva = {
        key: max(math.hypot(p, q), math.hypot(p_to, q_to))
        for key, (p, q, p_to, q_to) in flows.items()
    }
    key = "branch:1-2-1"
    records = {line["key"]: line for line in exchange["document"]["lines"]}
    records[key]["rate_a_mva"] = mva[key] / 1.1
    other = "branch:13-14-1"
    state = veragrid_runtime().make_state(None, "test", None)
    state.load_exchange(exchange)
    answer = _run(state, [other, key])
    trips = _trips(answer)
    # Two solvers of one model; the bound is their tolerance and the file's rounding.
    assert trips[key] == (1, pytest.approx(110.0, abs=0.01))
    expected = 100.0 * mva[other] / records[other]["rate_a_mva"]
    assert trips[other] == (1, pytest.approx(expected, abs=0.01))
    assert answer["summary"]["islands"] == 1
    assert state.keys.branches[key].active and state.grid.buses[0].is_slack


@pytest.mark.parametrize(
    ("key", "reason"),
    [("branch:99-98-1", "not in the case"), ("bus:10", "not a branch or a generator")],
)
def test_other_outages_are_refused(held: Any, key: str, reason: str) -> None:
    with pytest.raises(ElementValidationError, match=f"{key}.*{reason}"):
        _run(held, [key])
