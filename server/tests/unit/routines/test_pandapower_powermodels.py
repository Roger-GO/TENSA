"""The studies pandapower gives to PowerModels, as far as they go without Julia: the data
they send, and every refusal."""

from __future__ import annotations

import json
import math
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.pandapower import powermodels
from tests._engines import need
from tests._powermodels_cases import (
    braess,
    bus,
    case,
    line,
    load,
    open_case,
    study,
    two_units,
    unit,
)

need("pandapower")

_LIMITS = {"v_min_pu": 0.9, "v_max_pu": 1.1}


@pytest.fixture(autouse=True)
def _no_julia(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(request: dict[str, Any]) -> dict[str, Any]:
        raise AssertionError("the study went to Julia")

    monkeypatch.setattr(powermodels, "solve", refuse)


def _capture(monkeypatch: pytest.MonkeyPatch, ending: str = "infeasible") -> list[dict[str, Any]]:
    """Every request a study sends, as JSON has it, answered with no solution."""
    sent: list[dict[str, Any]] = []

    def answer(request: dict[str, Any]) -> dict[str, Any]:
        sent.append(json.loads(json.dumps(request, allow_nan=False, default=powermodels._number)))
        return {"ending": ending, "ending_closed": ending, "ending_without": ending, "objective": None,
                "solution": None, "closed": None, "without": None, "proven": False}

    monkeypatch.setattr(powermodels, "solve", answer)
    return sent


# -- the data -------------------------------------------------------------------------


def test_the_data_is_per_unit_on_the_cases_base() -> None:
    # A base of 50 MVA, which the converter alone does not scale by. The transformer's r, x
    # and charging are on its own 200 MVA, so on 50 they are r/4, x/4 and 4 b.
    document = case(
        [bus(10, "ref", angle_deg=12.0), bus(20), bus(35, vn_kv=220.0)],
        [line(10, 20, 80.0, r_pu=0.02, x_pu=0.2, b_pu=0.06)],
        [unit(10, 300.0, 10.0)],
        [load(20, 40.0, 10.0), load(20, 30.0, 0.0, "2", in_service=False), load(35, 25.0, 5.0)],
        base_mva=50.0,
        transformers=[{
            "key": "branch:20-35-1", "from": 20, "to": 35, "ckt": "1", "r_pu": 0.01, "x_pu": 0.16,
            "b_pu": 0.02, "rate_mva": 200.0, "vn_from_kv": 110.0, "vn_to_kv": 220.0, "tap": 1.05,
            "shift_deg": 30.0, "rate_a_mva": 150.0,
        }],
        shunts=[{"key": "shunt:35-1", "bus": 35, "id": "1", "g_mw": 2.0, "b_mvar": 15.0}],
    )
    problem = powermodels.build_problem(open_case(document).built, dc=False, costs=True, **_LIMITS)
    data = problem.data
    straight = data["branch"][str(problem.branches["branch:10-20-1"])]
    assert (straight["br_r"], straight["br_x"], straight["rate_a"]) == pytest.approx((0.02, 0.2, 1.6))
    assert (straight["b_fr"], straight["b_to"]) == pytest.approx((0.03, 0.03))
    assert (straight["angmin"], straight["angmax"]) == pytest.approx((-math.pi / 3, math.pi / 3))
    turned = data["branch"][str(problem.branches["branch:20-35-1"])]
    assert (turned["br_r"], turned["br_x"], turned["tap"]) == pytest.approx((0.0025, 0.04, 1.05))
    assert (turned["b_fr"], turned["b_to"]) == pytest.approx((0.04, 0.04))
    assert turned["shift"] == pytest.approx(math.radians(30.0))
    assert (turned["angmin"], turned["angmax"]) == pytest.approx((math.radians(-30.0), math.radians(90.0)))
    # The load out of service is no load, and does not take from the one beside it.
    draws = {}
    for item in data["load"].values():
        draws[item["load_bus"]] = draws.get(item["load_bus"], 0.0) + item["pd"]
    assert draws == {problem.buses["bus:20"]: pytest.approx(0.8), problem.buses["bus:35"]: pytest.approx(0.5)}
    (shunt,) = data["shunt"].values()
    assert (shunt["gs"], shunt["bs"]) == pytest.approx((0.04, 0.3))
    (only,) = data["gen"].values()
    assert (only["pmax"], only["qmax"]) == pytest.approx((6.0, 6.0))
    assert only["cost"] == pytest.approx([0.0, 500.0, 0.0])
    assert {b["bus_type"] for i, b in data["bus"].items() if int(i) == problem.buses["bus:10"]} == {3}
    assert set(problem.angle_offset.values()) == {12.0}


def test_equations_that_take_no_right_angle_get_none() -> None:
    document = two_units(None)
    document["transformers"] = [{
        "key": "branch:1-2-9", "from": 1, "to": 2, "ckt": "9", "r_pu": 0.0, "x_pu": 0.1, "b_pu": 0.0,
        "rate_mva": 100.0, "tap": 1.0, "shift_deg": 30.0,
    }]
    built = open_case(document).built
    problem = powermodels.build_problem(built, dc=False, costs=False, short_angles=True, **_LIMITS)
    turned = problem.data["branch"][str(problem.branches["branch:1-2-9"])]
    assert (turned["angmin"], turned["angmax"]) == pytest.approx((math.radians(-29.0), math.radians(89.0)))
    assert "rate_a" not in turned
    document["transformers"][0]["shift_deg"] = 120.0
    with pytest.raises(ElementValidationError, match="shifts the angle by 120 degrees"):
        study(open_case(document), "opf_aims", formulation="soc", **_LIMITS)


def test_the_cases_own_angle_limits_hold_and_the_assumed_one_fills_in() -> None:
    document = two_units(None)
    (given,) = document["lines"]
    document["lines"] = [
        {**given, "key": f"branch:1-2-{at}", "ckt": str(at), "angle_min_deg": low, "angle_max_deg": high}
        for at, (low, high) in enumerate(((-20.0, 30.0), (None, 10.0), (75.0, None), (-120.0, 95.0)), 1)
    ]

    def windows(**more: Any) -> list[tuple[float, float]]:
        problem = powermodels.build_problem(open_case(document).built, costs=False, **more)
        branches = [problem.data["branch"][str(index)] for index in problem.branches.values()]
        return [(math.degrees(b["angmin"]), math.degrees(b["angmax"])) for b in branches]

    assert windows(dc=True) == [
        pytest.approx(pair) for pair in ((-20.0, 30.0), (-60.0, 10.0), (75.0, 75.0), (-120.0, 95.0))
    ]
    # An angle of 90 degrees or more is none in these equations, so the assumed one is taken.
    assert windows(dc=False, short_angles=True, assumed_deg=50.0, **_LIMITS) == [
        pytest.approx(pair) for pair in ((-20.0, 30.0), (-50.0, 10.0), (75.0, 75.0), (-50.0, 50.0))
    ]
    document["lines"][0]["angle_min_deg"] = 31.0
    with pytest.raises(ElementValidationError, match="least angle across branch:1-2-1 is 31 degrees"):
        windows(dc=True)


def test_a_note_names_the_branches_an_angle_limit_holds() -> None:
    document = two_units(None)
    (given,) = document["lines"]
    document["lines"] = [
        {**given, "key": f"branch:1-2-{at}", "ckt": str(at), "angle_max_deg": high}
        for at, high in enumerate((30.0, None, 45.0), 1)
    ]
    problem = powermodels.build_problem(
        open_case(document).built, dc=True, costs=False, assumed_deg=30.0
    )

    def told(across_deg: float, *, open_first: bool = False) -> list[str]:
        problem.notes.clear()
        solution = {
            "bus": {str(problem.buses["bus:1"]): {"va": math.radians(across_deg)},
                    str(problem.buses["bus:2"]): {"va": 0.0}},
            "branch": {str(index): {"br_status": 0.0 if open_first and key.endswith("-1") else 1.0}
                       for key, index in problem.branches.items()},
        }
        powermodels.note_angles(problem, solution)
        return list(problem.notes)

    assert told(29.0) == []
    of_the_case, assumed = told(30.0)
    assert of_the_case.startswith("The case's limit") and "branch:1-2-1." in of_the_case
    assert "30 degrees or less was taken" in assumed and "branch:1-2-2." in assumed
    assert len(told(30.0, open_first=True)) == 1


def test_every_island_with_a_generator_has_one_reference() -> None:
    document = case(
        [bus(1, "ref"), bus(2), bus(5, "pv"), bus(6, "pv"), bus(8), bus(9, "pv")],
        [line(1, 2), line(5, 6)],
        [unit(1, 100.0), unit(5, 50.0), unit(6, 90.0), unit(9, 20.0)],
        [load(2, 10.0), load(5, 10.0), load(8, 5.0), load(9, 7.0)],
    )
    problem = powermodels.build_problem(open_case(document).built, dc=True, costs=False)
    references = {key for key, i in problem.buses.items() if problem.data["bus"][str(i)]["bus_type"] == 3}
    # The case's own reference, and the bus with the most capacity where there is none.
    assert references == {"bus:1", "bus:6", "bus:9"}
    assert "bus:8" not in problem.buses
    assert any("bus:8" in note for note in problem.notes)
    # A bus with a unit and a load of its own is an island as well, which no branch says.
    assert set(problem.buses) == {"bus:1", "bus:2", "bus:5", "bus:6", "bus:9"}
    lone = problem.buses["bus:9"]
    assert [item["pd"] for item in problem.data["load"].values() if item["load_bus"] == lone] == [
        pytest.approx(0.07)
    ]
    assert problem.data["gen"][str(problem.generators["gen:9-1"])]["gen_bus"] == lone
    assert len(problem.data["branch"]) == 2
    assert powermodels.island_count(problem, set()) == 3
    assert powermodels.island_count(problem, {problem.branches["branch:5-6-1"]}) == 4


def test_reactive_limits_a_case_lacks_are_sent_as_none(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = _capture(monkeypatch)
    document = two_units(50.0)
    document["generators"][0]["q_max_mvar"] = None
    answer = study(open_case(document), "opf_aims", aim="losses", **_LIMITS)
    assert answer["converged"] is False
    assert answer["status"] == "no dispatch keeps every limit of the case"
    assert [g["qmax"] for g in sent[0]["data"]["gen"].values()] == [None, 3.0]


def test_the_ratings_are_no_limit_where_the_loading_is_the_aim(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = _capture(monkeypatch)
    study(open_case(two_units(50.0)), "opf_aims", aim="loading", formulation="dc")
    assert sent[0]["ratings"] == {"1": 0.5}
    assert "rate_a" not in sent[0]["data"]["branch"]["1"]


@pytest.mark.parametrize("formulation", ["dc", "ac_polar"])
def test_a_unit_without_a_plan_keeps_to_what_the_power_flow_gives_it(
    monkeypatch: pytest.MonkeyPatch, formulation: str
) -> None:
    """The unit of a reference bus often has no active power in a case. Taken as a plan of 0,
    the least change of schedule moved every other unit to take its place."""
    sent = _capture(monkeypatch)
    document = two_units(None)
    demand = math.fsum(one["p_mw"] for one in document["loads"])
    first, second = document["generators"]
    first["p_mw"], second["p_mw"] = None, 0.3 * demand
    asked = {"aim": "redispatch", "formulation": formulation}
    answer = study(open_case(document), "opf_aims", **asked, **_LIMITS)
    planned = [value * document["base_mva"] for value in sent[0]["schedule"].values()]
    assert planned[1] == pytest.approx(0.3 * demand)
    # What the other unit leaves of the load, and with the AC equations the losses.
    assert planned[0] == pytest.approx(0.7 * demand, rel=1e-9 if formulation == "dc" else 0.05)
    assert any("plans no output for gen:1-1" in note for note in answer["notes"])
    first["p_mw"] = 5.0
    answer = study(open_case(document), "opf_aims", **asked, **_LIMITS)
    assert list(sent[1]["schedule"].values())[0] * document["base_mva"] == pytest.approx(5.0)
    assert not any("plans no output" in note for note in answer["notes"])


def test_switching_bounds_the_angles_by_the_ratings(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = _capture(monkeypatch)
    document = braess()
    document["lines"][0]["rate_a_mva"] = None
    study(open_case(document), "switching", switchable=["branch:1-3-1"])
    rated, unrated = (sent[0]["data"]["branch"][i] for i in ("3", "1"))
    # 50 MVA over X = 0.1 pu is 0.05 rad; 60 degrees over it is 10.47 pu.
    assert rated["angmax"] == pytest.approx(0.05)
    assert unrated["rate_a"] == pytest.approx(math.pi / 3 / 0.1)
    assert sent[0]["switchable"] == [3]


# -- refusals -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"aim": "losses", "formulation": "dc"}, "no losses to make least"),
        ({"aim": "voltage_error", "formulation": "dc"}, "every voltage as 1 pu"),
        ({"aim": "voltage_error", "formulation": "dc_losses"}, "every voltage as 1 pu"),
        ({"aim": "losses"}, "no voltage limits.*bus:1, bus:2"),
        ({"aim": "losses", "v_min_pu": 1.1, "v_max_pu": 0.9}, "voltage limits of bus:1"),
        ({"aim": "voltage_error", "v_target_pu": 0.0, **_LIMITS}, "v_target_pu must be above 0"),
    ],
)
def test_an_aim_that_makes_no_sense_is_refused(options: dict[str, Any], message: str) -> None:
    with pytest.raises(ElementValidationError, match=message):
        study(open_case(two_units()), "opf_aims", **options)


def test_the_loading_needs_a_rating_and_the_voltage_error_a_set_point() -> None:
    with pytest.raises(ElementValidationError, match="no branch in service has a rating"):
        study(open_case(two_units(None)), "opf_aims", aim="loading", formulation="dc")
    document = two_units()
    for generator in document["generators"]:
        generator["v_set_pu"] = None
    with pytest.raises(ElementValidationError, match="no generator of the case has a voltage set point"):
        study(open_case(document), "opf_aims", aim="voltage_error", **_LIMITS)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"op": None}, "no active-power limits.*gen:2-1"),
        ({"q_min_mvar": 50.0, "q_max_mvar": 20.0}, "lower reactive limit of these generators.*gen:2-1"),
        ({"op": {"p_min_mw": 0.0, "p_max_mw": 20.0}}, "gen:2-1 has no cost curve"),
        ({"op": {"p_min_mw": 0.0, "p_max_mw": 20.0,
                 "cost": {"kind": "polynomial", "coefficients": [-0.1, 20.0, 0.0]}}},
         "cost of gen:2-1 falls faster"),
        ({"op": {"p_min_mw": 0.0, "p_max_mw": 20.0,
                 "cost": {"kind": "piecewise", "points": [[0.0, 0.0], [10.0, 200.0], [20.0, 300.0]]}}},
         "cost of gen:2-1 falls faster"),
    ],
)
def test_a_unit_that_cannot_be_dispatched_is_named(change: dict[str, Any], message: str) -> None:
    document = two_units()
    document["generators"][1].update(change)
    with pytest.raises(ElementValidationError, match=message):
        study(open_case(document), "opf_aims", aim="cost", formulation="dc")


def test_the_dc_equations_refuse_a_branch_without_reactance() -> None:
    document = two_units(50.0, r_pu=0.01, x_pu=0.0)
    with pytest.raises(ElementValidationError, match="branch:1-2-1 has no reactance"):
        study(open_case(document), "opf_aims", aim="cost", formulation="dc")


def test_switching_refuses_a_branch_it_cannot_open() -> None:
    document = braess()
    document["lines"].append(line(1, 2, 50.0, "2", in_service=False))
    state = open_case(document)
    with pytest.raises(ElementValidationError, match="no branch 'branch:9-9-1'"):
        study(state, "switching", switchable=["branch:9-9-1"])
    with pytest.raises(ElementValidationError, match="out of service already"):
        study(state, "switching", switchable=["branch:1-2-2"])


_CANDIDATE = {"name": "new", "from_key": "bus:1", "to_key": "bus:2", "x_pu": 0.1, "rate_mva": 50.0, "capex": 1.0}


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"name": None}, "row 1 of candidates has no name"),
        ({"to_key": "bus:7"}, "to_key 'bus:7', which is no bus"),
        ({"to_key": "bus:3"}, "ends at bus:3, which is out of service"),
        ({"to_key": "bus:1"}, "same bus at both ends"),
        ({"x_pu": 0.0}, "reactance above 0"),
        ({"x_pu": None}, "has no x_pu"),
        ({"rate_mva": 0.0}, "rating above 0"),
        ({"rate_mva": None}, "has no rate_mva"),
        ({"capex": -1.0}, "cost of 0 or more"),
        ({"capex": None}, "has no capex"),
    ],
)
def test_a_candidate_with_a_gap_is_refused(change: dict[str, Any], message: str) -> None:
    document = two_units()
    document["buses"].append(bus(3, in_service=False))
    with pytest.raises(ElementValidationError, match=message):
        study(open_case(document), "expansion", candidates=[{**_CANDIDATE, **change}])


def test_two_candidates_of_one_name_are_refused() -> None:
    with pytest.raises(ElementValidationError, match="two candidates are named 'new'"):
        study(open_case(two_units()), "expansion", candidates=[_CANDIDATE, _CANDIDATE])


_BATTERY = {"name": "battery", "bus": "bus:2", "p_max_mw": 10.0, "energy_mwh": 20.0, "start_pct": 50.0,
            "efficiency_pct": 90.0}


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"name": ""}, "row 1 of storage has no name"),
        ({"name": "gen:1-1"}, "'gen:1-1' of a storage is taken"),
        ({"bus": "bus:7"}, "which is no bus"),
        ({"bus": "bus:3"}, "which no generator supplies"),
        ({"p_max_mw": 0.0}, "a power above 0"),
        ({"energy_mwh": 0.0}, "an energy above 0"),
        ({"energy_mwh": None}, "has no energy_mwh"),
        ({"start_pct": 120.0}, "start_pct"),
        ({"start_pct": None}, "start_pct"),
        ({"efficiency_pct": 0.0}, "efficiency_pct"),
    ],
)
def test_a_storage_with_a_gap_is_refused(change: dict[str, Any], message: str) -> None:
    document = two_units()
    document["buses"].append(bus(3))
    with pytest.raises(ElementValidationError, match=message):
        study(open_case(document), "storage_dispatch", load_profile=[1.0], storage=[{**_BATTERY, **change}])


@pytest.mark.parametrize(
    ("ending", "status"),
    [("time_limit", "the time ran out before a dispatch was found"),
     ("failed", "the solver stopped without a dispatch"),
     ("unbounded", "the limits of the case leave the aim without a best dispatch")],
)
def test_an_ending_without_an_answer_is_a_sentence(
    monkeypatch: pytest.MonkeyPatch, ending: str, status: str
) -> None:
    _capture(monkeypatch, ending)
    answer = study(open_case(braess()), "switching")
    assert (answer["converged"], answer["status"]) == (False, status)
