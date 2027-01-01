"""The outages of a case at every step of a load profile, with each engine that studies them."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import validate_case_document
from tensa.engines.outage_series import extremes
from tensa.engines.pandapower.runtime import pandapower_runtime
from tensa.engines.routines import run_routine
from tensa.engines.veragrid.runtime import veragrid_runtime
from tests._engines import need
from tests._exchange import make_exchange

ENGINES = ("pandapower", "veragrid")
RUNTIMES = {"pandapower": pandapower_runtime, "veragrid": veragrid_runtime}


def _state(engine: str, exchange: dict[str, Any]) -> Any:
    need(engine)
    runtime = RUNTIMES[engine]()
    state = runtime.make_state(None, "test", None)
    runtime.dispatch(state, "load_exchange", copy.deepcopy(exchange), None, None, None)
    return state


def _run(engine: str, state: Any, routine: str, **options: Any) -> dict[str, Any]:
    return run_routine(engine, state, {"routine": routine, "options": options})


def _exchange(folder: Path, document: dict[str, Any]) -> dict[str, Any]:
    checked = validate_case_document(document)
    del folder
    return {
        "document": checked.model_dump(mode="json", by_alias=True),
    }


def _line(first: int, second: int, x: float, rate: float | None, ckt: str = "1", **more: Any) -> Any:
    return {"key": f"branch:{first}-{second}-{ckt}", "from": first, "to": second, "ckt": ckt,
            "r_pu": 0.0, "x_pu": x, "b_pu": 0.0, "rate_a_mva": rate, **more}


def _unit(bus: int, p: float, unit: str = "1", **more: Any) -> dict[str, Any]:
    return {"key": f"gen:{bus}-{unit}", "bus": bus, "id": unit, "p_mw": p, "q_mvar": 0.0,
            "v_set_pu": 1.0, "q_min_mvar": -500.0, "q_max_mvar": 500.0, **more}


def _load(bus: int, p: float, unit: str = "1") -> dict[str, Any]:
    return {"key": f"load:{bus}-{unit}", "bus": bus, "id": unit, "p_mw": p, "q_mvar": 0.0}


def _awkward() -> dict[str, Any]:
    """Two parts, each with its reference: a mesh whose branch 30-12 alone feeds bus 12, with
    parallel lines, a phase shifter, a line without a rating and one that is off, a unit that
    follows the load, one with a negative output that does not and a load that gives power;
    and one line with a load at its end."""
    return {
        "name": "awkward",
        "base_mva": 100.0,
        "buses": [
            {"key": f"bus:{number}", "number": number, "vn_kv": 110.0, "type": kind, "v_pu": 1.0}
            for number, kind in (
                (30, "ref"), (7, "pv"), (12, "pq"), (150, "pq"), (4, "ref"), (5, "pq"),
            )
        ],
        "lines": [
            _line(30, 7, 0.1, 60.0),
            _line(30, 7, 0.2, 40.0, "2"),
            _line(7, 150, 0.1, None),
            _line(30, 12, 0.1, 25.0),
            _line(7, 150, 0.05, 90.0, "2", in_service=False),
            _line(4, 5, 0.1, 30.0),
        ],
        "transformers": [
            {**_line(150, 30, 0.12, 70.0), "tap": 1.03, "shift_deg": 4.0},
        ],
        "generators": [
            _unit(30, 40.0), _unit(30, 20.0, "2"), _unit(7, 30.0), _unit(7, -5.0, "2"), _unit(4, 20.0),
        ],
        "loads": [_load(150, 80.0), _load(150, -10.0, "2"), _load(12, 20.0), _load(5, 20.0)],
    }


@pytest.fixture(scope="module")
def awkward(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    return _exchange(tmp_path_factory.mktemp("outages-awkward"), _awkward())


@pytest.fixture(scope="module")
def ieee14(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    return make_exchange(
        tmp_path_factory.mktemp("outages-ieee14"), "ieee14/ieee14.raw", "ieee14/ieee14.dyr"
    )


def _triangle() -> dict[str, Any]:
    """Three equal lines, the reference at 1 and 90 MW at bus 3."""
    return {
        "name": "triangle",
        "base_mva": 100.0,
        "buses": [
            {"key": f"bus:{number}", "number": number, "vn_kv": 110.0, "type": kind, "v_pu": 1.0}
            for number, kind in ((1, "ref"), (2, "pq"), (3, "pq"))
        ],
        "lines": [_line(1, 2, 0.1, 100.0), _line(2, 3, 0.1, 50.0), _line(1, 3, 0.1, 80.0)],
        "generators": [_unit(1, 90.0)],
        "loads": [_load(3, 90.0)],
    }


@pytest.mark.parametrize("engine", ENGINES)
def test_a_triangle_by_hand(engine: str, tmp_path: Path) -> None:
    """With 1-3 out all of the load goes over 1-2-3, with either of the others out all of it
    over 1-3. At 90 MW that is 90, 180 and 112.5 %, and at half of it 45, 90 and 56.25 %."""
    state = _state(engine, _exchange(tmp_path, _triangle()))
    answer = _run(engine, state, "contingency_series", load_profile=[0.5, 1.0], step_min=30.0)

    assert answer["summary"] == {"steps": 2, "steps_with_violations": 1, "not_solved": 0}
    lines = answer["curves"]["loading"]
    assert lines["x"] == [0.0, 0.5]
    assert lines["lines"]["branch:1-2-1"] == pytest.approx([45.0, 90.0], abs=1e-6)
    assert lines["lines"]["branch:2-3-1"] == pytest.approx([90.0, 180.0], abs=1e-6)
    assert lines["lines"]["branch:1-3-1"] == pytest.approx([56.25, 112.5], abs=1e-6)
    assert answer["tables"]["steps"] == [
        {"step": 0, "outage": "branch:1-3-1", "max_loading_pct": pytest.approx(90.0, abs=1e-6),
         "max_loading_key": "branch:2-3-1", "violations": 0},
        {"step": 1, "outage": "branch:1-3-1", "max_loading_pct": pytest.approx(180.0, abs=1e-6),
         "max_loading_key": "branch:2-3-1", "violations": 1},
    ]
    rows = {row["key"]: row for row in answer["tables"]["branches"]}
    # 1-3 is past its limit with either of the two others out; the first of them is named.
    assert rows["branch:1-3-1"] == {
        "key": "branch:1-3-1", "max_loading_pct": pytest.approx(112.5, abs=1e-6),
        "outage": "branch:1-2-1", "step": 1, "times_over": 2,
    }
    assert [rows[f"branch:{ends}-1"]["times_over"] for ends in ("1-2", "2-3")] == [0, 1]


@pytest.mark.parametrize("engine", ["pandapower", "veragrid"])
@pytest.mark.parametrize("method", ["dc", "ac"])
def test_a_value_at_its_limit_is_not_past_it(engine: str, method: str, tmp_path: Path) -> None:
    """A dispatch that ends on a limit gives a loading a rounding error to either side of it."""
    state = _state(engine, _exchange(tmp_path, _triangle()))
    found = _run(engine, state, "contingency", method=method)["tables"]["outages"]
    loading = max(row["max_loading_pct"] for row in found)
    low = [row["v_min_pu"] for row in found if row["v_min_pu"] is not None]
    lowest = min(low) if low else None
    limits = {"loading_limit_pct": loading * (1 - 1e-9)}
    if lowest is not None:
        limits["v_min_pu"] = lowest + 1e-9
    at = _run(engine, state, "contingency", method=method, **limits)
    assert at["summary"]["with_violations"] == 0
    limits = {"loading_limit_pct": loading * (1 - 1e-4)}
    if lowest is not None:
        limits["v_min_pu"] = lowest + 1e-4
    past = _run(engine, state, "contingency", method=method, **limits)
    kinds = {row["quantity"] for row in past["tables"]["violations"]}
    assert kinds == ({"loading"} if lowest is None else {"loading", "v_min"})
    profile = _run(engine, state, "contingency_series", method=method, load_profile=[1.0],
                   loading_limit_pct=loading * (1 - 1e-9))
    assert profile["tables"]["steps"][0]["violations"] == 0


def _all_elements(exchange: dict[str, Any]) -> list[str]:
    document = exchange["document"]
    return [
        element["key"]
        for part in ("lines", "transformers", "generators")
        for element in document[part]
    ]


def _scaled(exchange: dict[str, Any], factor: float, folder: Path, follows: bool) -> dict[str, Any]:
    """The case as one step has it, written as a case of its own."""
    document = copy.deepcopy(exchange["document"])
    reference = {bus["number"] for bus in document["buses"] if bus["type"] == "ref"}
    for load in document["loads"]:
        load["p_mw"] *= factor
        load["q_mvar"] *= factor
    for unit in document["generators"]:
        if follows and unit["bus"] not in reference and unit["p_mw"] > 0.0:
            unit["p_mw"] *= factor
    document["name"] = f"step{factor:g}"
    return _exchange(folder, document)


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("method", ["dc", "ac"])
@pytest.mark.parametrize("follows", [True, False])
@pytest.mark.parametrize("case", ["awkward", "ieee14"])
def test_each_step_is_the_contingency_study_of_its_case(
    engine: str, method: str, follows: bool, case: str, request: pytest.FixtureRequest,
    tmp_path: Path,
) -> None:
    """Every outage of branches and units, against the study of one operating point on a case
    file with the loads of the step. A limit of 1 % makes that study list every loading."""
    exchange = request.getfixturevalue(case)
    outages = _all_elements(exchange)
    profile = [1.0, 0.6]
    series = _run(engine, _state(engine, exchange), "contingency_series", method=method,
                  outages=outages, load_profile=profile, generation_follows=follows,
                  loading_limit_pct=1.0)
    lines = series["curves"]["loading"]["lines"]
    times: dict[str, int] = {}
    unsolved = 0
    for step, factor in enumerate(profile):
        alone = _run(engine, _state(engine, _scaled(exchange, factor, tmp_path, follows)),
                     "contingency", method=method, outages=outages, loading_limit_pct=1.0)
        unsolved += alone["summary"]["not_solved"]
        highest: dict[str, float] = {}
        for row in alone["tables"]["violations"]:
            if row["quantity"] == "loading":
                highest[row["key"]] = max(highest.get(row["key"], 0.0), row["value"])
                times[row["key"]] = times.get(row["key"], 0) + 1
        for key, line in lines.items():
            if key in highest:
                # The awkward case's own factors and the case file round in the tenth digit.
                assert line[step] == pytest.approx(highest[key], rel=1e-7), key
            else:
                assert line[step] is None or line[step] <= 1.0
        assert set(highest) <= set(lines)
        rows = [row for row in alone["tables"]["outages"] if row["max_loading_pct"] is not None]
        worst = max(rows, key=lambda row: row["max_loading_pct"])
        found = series["tables"]["steps"][step]
        assert found["max_loading_pct"] == pytest.approx(worst["max_loading_pct"], rel=1e-7)
        assert found["max_loading_key"] == worst["max_loading_key"]
        by_outage = {row["key"]: row for row in rows}
        # Of outages with the same loading each study may name another.
        named = by_outage[found["outage"]]
        assert named["max_loading_pct"] == pytest.approx(worst["max_loading_pct"], rel=1e-7)
    assert series["summary"]["not_solved"] == unsolved
    assert {row["key"]: row["times_over"] for row in series["tables"]["branches"]} == {
        key: times.get(key, 0) for key in lines
    }


@pytest.mark.parametrize("method", ["dc", "ac"])
def test_the_engines_agree_on_the_branch_outages(
    method: str, awkward: dict[str, Any], ieee14: dict[str, Any]
) -> None:
    """Two packages that solve the same equations. In neither case does the loss of a branch
    leave a unit alone with load, which the packages would treat each its own way."""
    for exchange in (awkward, ieee14):
        found = [
            _run(engine, _state(engine, exchange), "contingency_series", method=method,
                 load_profile=[1.0, 0.8, 1.1])
            for engine in ENGINES
        ]
        first, second = (answer["curves"]["loading"]["lines"] for answer in found)
        assert first.keys() == second.keys()
        for key, line in first.items():
            assert line == pytest.approx(second[key], abs=1e-4), key
        assert found[0]["tables"]["steps"] == [
            {**row, "max_loading_pct": pytest.approx(row["max_loading_pct"], abs=1e-4)}
            for row in found[1]["tables"]["steps"]
        ]


@pytest.mark.parametrize("engine", ENGINES)
def test_an_unrated_branch_and_one_that_is_off_have_no_line(
    engine: str, awkward: dict[str, Any]
) -> None:
    answer = _run(engine, _state(engine, awkward), "contingency_series", load_profile=[1.0])
    keys = {row["key"] for row in answer["tables"]["branches"]}
    assert keys == set(answer["curves"]["loading"]["lines"])
    assert not keys & {"branch:7-150-1", "branch:7-150-2"}
    assert "1 branch(es) in service have no rating and so no loading." in answer["notes"]
    # The loss of 30-12 leaves bus 12 without supply and the rest of the network solved.
    assert answer["summary"]["not_solved"] == 0


@pytest.mark.parametrize("engine", ENGINES)
def test_a_step_without_a_solution_is_counted(engine: str, tmp_path: Path) -> None:
    """The triangle carries far less than twenty times its load over lines of 0.1 pu."""
    state = _state(engine, _exchange(tmp_path, _triangle()))
    answer = _run(engine, state, "contingency_series", load_profile=[1.0, 20.0], method="ac")
    assert answer["converged"] is True
    assert answer["summary"]["not_solved"] == 3
    assert answer["tables"]["steps"][1]["outage"] is None
    assert answer["curves"]["loading"]["lines"]["branch:1-3-1"][1] is None

    nothing = _run(engine, state, "contingency_series", load_profile=[20.0], method="ac")
    assert nothing["converged"] is False


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("method", ["dc", "ac"])
def test_a_unit_beside_another_on_the_reference_bus_changes_no_flow(
    engine: str, method: str, awkward: dict[str, Any]
) -> None:
    """The unit that is left holds the voltage and meets the balance. The line 7-150-2 is off,
    so taking it out leaves the case as it is."""
    state = _state(engine, awkward)
    found = [
        _run(engine, state, "contingency_series", method=method, load_profile=[1.0, 0.5],
             outages=[out])["curves"]["loading"]["lines"]
        for out in ("branch:7-150-2", "gen:30-1", "gen:30-2")
    ]
    for key, line in found[0].items():
        assert found[1][key] == pytest.approx(line, abs=1e-6)
        assert found[2][key] == pytest.approx(line, abs=1e-6)


@pytest.mark.parametrize("engine", ENGINES)
def test_the_session_is_left_as_it_was(engine: str, awkward: dict[str, Any]) -> None:
    state = _state(engine, awkward)
    before = _run(engine, state, "contingency", loading_limit_pct=1.0)
    _run(engine, state, "contingency_series", load_profile=[0.3, 1.7],
         outages=_all_elements(awkward))
    assert _run(engine, state, "contingency", loading_limit_pct=1.0) == before


@pytest.mark.parametrize("engine", ENGINES)
def test_refusals(engine: str, awkward: dict[str, Any]) -> None:
    state = _state(engine, awkward)
    with pytest.raises(ElementValidationError, match="load:12-1"):
        _run(engine, state, "contingency_series", load_profile=[1.0], outages=["load:12-1"])
    with pytest.raises(ElementValidationError, match="no branch or generator to take out"):
        _run(engine, state, "contingency_series", load_profile=[1.0], outages=[])


def test_of_two_buses_held_at_one_voltage_every_engine_names_the_first() -> None:
    nan = float("nan")
    for rounding in (2.2e-16, -2.2e-16):
        found = extremes(
            ["a", "b", "c"], [nan, 80.0, 80.0 + rounding * 1e6],
            ["bus:1", "bus:2", "bus:3", "bus:4"], [1.02, 1.02 + rounding, 0.97, nan],
        )
        assert (found["max_loading_key"], found["v_max_key"], found["v_min_key"]) == (
            "b", "bus:1", "bus:3",
        )
    assert found["v_min_pu"] == 0.97
    assert extremes(["a"], [nan], [], []) == {}
