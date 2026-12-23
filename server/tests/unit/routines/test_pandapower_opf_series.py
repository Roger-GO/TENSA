"""The optimal power flow over a load profile with pandapower, and the single one it repeats."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import validate_case_document
from tensa.engines.pandapower.runtime import pandapower_runtime
from tensa.engines.routines import run_routine
from tests._exchange import make_exchange

CASES = Path(__file__).parents[3] / "src" / "tensa" / "examples" / "cases"


def _state(document: dict[str, Any]) -> Any:
    runtime = pandapower_runtime()
    state = runtime.make_state(None, "test", None)
    exchange = {
        "document": validate_case_document(document).model_dump(mode="json", by_alias=True),
        "raw": None, "dyr": None, "matpower": None, "native": None, "fingerprint": "t", "notes": [],
    }
    runtime.dispatch(state, "load_exchange", exchange, None, None, None)
    return state


def _series(state: Any, profile: list[float], **options: Any) -> dict[str, Any]:
    return run_routine(
        "pandapower", state, {"routine": "opf_series", "options": {"load_profile": profile, **options}}
    )


def _single(state: Any, network_model: str, **options: Any) -> dict[str, Any]:
    args = {"network_model": network_model, **options}
    answer: dict[str, Any] = pandapower_runtime().dispatch(state, "run_opf", args, None, None, 0)
    return answer


def _unit(bus: int, unit: str, cost: list[float], p_max: float, **more: Any) -> dict[str, Any]:
    return {
        "key": f"gen:{bus}-{unit}", "bus": bus, "id": unit, "p_mw": 10.0, "v_set_pu": 1.0,
        "op": {"p_min_mw": 0.0, "p_max_mw": p_max,
               "cost": {"kind": "polynomial", "coefficients": cost}},
        **more,
    }


def _triangle(limited: str = "line") -> dict[str, Any]:
    """Three equal reactances, 100 MW at bus 3 and 60 MW at most on the branch 1-3.

    Bus 1 has a unit that is off, one at 10 $/MWh up to 50 MW and one at 12; bus 2 one at 30.
    """
    def line(first: int, second: int, **more: Any) -> dict[str, Any]:
        return {"key": f"branch:{first}-{second}-1", "from": first, "to": second, "ckt": "1",
                "r_pu": 0.0, "x_pu": 0.1, **more}

    document: dict[str, Any] = {
        "name": "triangle", "base_mva": 100.0,
        "buses": [
            {"key": f"bus:{n}", "number": n, "vn_kv": 110.0, "type": kind, "v_min_pu": 0.9,
             "v_max_pu": 1.1}
            for n, kind in ((1, "ref"), (2, "pv"), (3, "pq"))
        ],
        "lines": [line(1, 2), line(2, 3)],
        "generators": [
            _unit(1, "1", [1.0, 0.0], 200.0, in_service=False),
            _unit(1, "2", [10.0, 5.0], 50.0),
            _unit(1, "3", [12.0, 0.0], 200.0),
            _unit(2, "1", [30.0, 2.0], 200.0),
        ],
        "loads": [
            {"key": "load:3-1", "bus": 3, "id": "1", "p_mw": 70.0, "q_mvar": 0.0},
            {"key": "load:3-2", "bus": 3, "id": "2", "p_mw": 30.0, "q_mvar": 0.0},
        ],
    }
    if limited == "line":
        document["lines"].append(line(1, 3, rate_a_mva=60.0))
    elif limited == "transformer":
        # The same reactance on the transformer's own 250 MVA, which is not its rating.
        document["transformers"] = [line(1, 3, rate_a_mva=60.0) | {"x_pu": 0.25, "rate_mva": 250.0}]
    else:
        document["buses"][2]["vn_kv"] = 115.0
        document["transformers"] = [
            line(2, 3) | {"rate_mva": 100.0, "vn_from_kv": 110.0, "vn_to_kv": 115.0}
        ]
        document["lines"] = [line(1, 2), line(1, 3, rate_a_mva=60.0)]
    return document


@pytest.mark.parametrize("limited", ["line", "transformer", "line between two voltages"])
def test_a_full_branch_by_hand(limited: str) -> None:
    """With A at bus 1 and B at bus 2 the branch 1-3 carries (2 A + B) / 3, so 60 MW leaves
    A = 80 and B = 20: the cheap unit is full at 50 and the next gives 30. One MW more at bus 3
    takes two more from bus 2 and one less from bus 1: 2 * 30 - 12 = 48 $/MWh."""
    answer = _series(_state(_triangle(limited)), [1.0, 0.4, 5.0], step_min=30.0)
    first, second, third = answer["tables"]["steps"]
    lines = answer["curves"]["dispatch"]["lines"]
    assert [lines[key][0] for key in ("gen:1-2", "gen:1-3", "gen:2-1")] == pytest.approx(
        [50.0, 30.0, 20.0], abs=1e-3
    )
    assert "gen:1-1" not in lines  # it is off
    prices = answer["curves"]["price"]["lines"]
    assert [prices[f"bus:{n}"][0] for n in (1, 2, 3)] == pytest.approx([12.0, 30.0, 48.0], abs=1e-3)
    assert first["cost_usd_h"] == pytest.approx(505.0 + 360.0 + 602.0, abs=1e-2)
    assert first["max_loading_key"] == "branch:1-3-1"
    assert first["max_loading_pct"] == pytest.approx(100.0, abs=1e-3)
    # 40 MW are the cheap unit's alone; the units that give nothing cost their constant term.
    assert second["load_mw"] == pytest.approx(40.0)
    assert second["cost_usd_h"] == pytest.approx(405.0 + 0.0 + 2.0, abs=1e-2)
    assert second["max_loading_pct"] == pytest.approx(100.0 * (80.0 / 3.0) / 60.0, abs=1e-3)
    assert prices["bus:3"][1] == pytest.approx(10.0, abs=1e-3)
    # 500 MW are more than the units have.
    assert third == {"step": 2, "solved": False, "load_mw": 500.0, "cost_usd_h": None,
                     "max_loading_pct": None, "max_loading_key": None}
    assert lines["gen:2-1"][2] is None and prices["bus:1"][2] is None
    assert answer["summary"]["not_solved"] == 1
    assert answer["summary"]["cost_usd"] == pytest.approx(
        0.5 * (first["cost_usd_h"] + second["cost_usd_h"])
    )
    assert answer["curves"]["dispatch"]["x"] == [0.0, 0.5, 1.0]


def test_a_profile_no_step_of_which_has_a_solution() -> None:
    answer = _series(_state(_triangle()), [5.0, 6.0])
    assert answer["converged"] is False
    assert answer["summary"] == {"cost_usd": None, "not_solved": 2}


def test_piecewise_costs_beside_linear_ones() -> None:
    """The second unit costs 100 $/h at 10 MW, then 8 $/MWh to 20 MW and 40 beyond. With the
    40 MW of the load it gives 20, the unit at 10 $/MWh the other 20; the unit whose two limits
    are the same stays there."""
    document = _triangle()
    curve = {"kind": "piecewise", "points": [[10.0, 100.0], [20.0, 180.0], [100.0, 3380.0]]}
    document["generators"][2]["op"] = {"p_min_mw": 10.0, "p_max_mw": 100.0, "cost": curve}
    document["generators"][3]["op"].update(p_min_mw=0.0, p_max_mw=0.0)
    state = _state(document)
    answer = _series(state, [0.4])
    lines = answer["curves"]["dispatch"]["lines"]
    assert [lines[key][0] for key in ("gen:1-2", "gen:1-3", "gen:2-1")] == pytest.approx(
        [20.0, 20.0, 0.0], abs=1e-3
    )
    assert answer["summary"]["cost_usd"] == pytest.approx(205.0 + 180.0 + 2.0, abs=1e-2)
    document["loads"] = [{**document["loads"][0], "p_mw": 40.0}]
    assert _single(_state(document), "dc")["objective_usd_h"] == pytest.approx(387.0, abs=1e-2)


def test_the_apparent_power_is_held_to_the_rating() -> None:
    """A unit at 1.1 pu feeds a load of 100 MW and 60 MVAr over a line of 117 MVA. The current
    of the line, at that voltage, would let 128 MVA pass."""
    document = {
        "name": "pair", "base_mva": 100.0,
        "buses": [
            {"key": f"bus:{n}", "number": n, "vn_kv": 110.0, "type": kind, "v_min_pu": low,
             "v_max_pu": 1.1}
            for n, kind, low in ((1, "ref", 1.1), (2, "pq", 0.9))
        ],
        "lines": [{"key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1", "r_pu": 0.01,
                   "x_pu": 0.05, "b_pu": 0.02, "rate_a_mva": 119.0}],
        "generators": [_unit(1, "1", [10.0, 0.0], 500.0), _unit(2, "1", [90.0, 0.0], 500.0,
                       q_min_mvar=0.0, q_max_mvar=0.0)],
        "loads": [{"key": "load:2-1", "bus": 2, "id": "1", "p_mw": 100.0, "q_mvar": 60.0}],
    }
    state = _state(document)
    answer = _series(state, [1.0], network_model="ac")
    step = answer["tables"]["steps"][0]
    assert step["max_loading_pct"] == pytest.approx(100.0, abs=1e-3)
    # What the line takes in is what the cheap unit gives.
    single = _single(state, "ac")
    assert single["generators"][1]["p_mw"] > 0.01
    given = single["generators"][0]
    assert np.hypot(given["p_mw"], given["q_mvar"]) == pytest.approx(119.0, abs=1e-3)


@pytest.fixture(scope="module")
def ieee14(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """The IEEE 14-bus network of the example cases, which has no costs, with made-up ones."""
    folder = tmp_path_factory.mktemp("ieee14")
    document: dict[str, Any] = make_exchange(folder, "ieee14/ieee14.raw")["document"]
    slopes = iter((20.0, 25.0, 40.0, 41.0, 42.0))
    for unit in document["generators"]:
        unit["op"] = {"p_min_mw": 0.0, "p_max_mw": 200.0,
                      "cost": {"kind": "polynomial", "coefficients": [0.04, next(slopes), 1.0]}}
    for branch in [*document["lines"], *document["transformers"]]:
        branch["rate_a_mva"] = 80.0 if {branch["from"], branch["to"]} == {1, 2} else None
    return document


@pytest.mark.parametrize("network_model", ["dc", "ac"])
def test_every_step_is_the_single_study_of_its_loads(
    network_model: str, ieee14: dict[str, Any]
) -> None:
    limits = {"v_min_pu": 0.94, "v_max_pu": 1.06} if network_model == "ac" else {}
    answer = _series(_state(ieee14), [1.0, 0.6], network_model=network_model, **limits)
    for step, factor in enumerate((1.0, 0.6)):
        document = copy.deepcopy(ieee14)
        for load in document["loads"]:
            load["p_mw"] *= factor
            load["q_mvar"] *= factor
        single = _single(_state(document), network_model, **limits)
        row = answer["tables"]["steps"][step]
        assert row["cost_usd_h"] == pytest.approx(single["objective_usd_h"], abs=1e-6)
        assert row["max_loading_pct"] == pytest.approx(
            max(b["loading_pct"] for b in single["branches"] if b["loading_pct"] is not None)
        )
        for unit in single["generators"]:
            line = answer["curves"]["dispatch"]["lines"][unit["key"]]
            assert line[step] == pytest.approx(unit["p_mw"], abs=1e-6)
        for bus in single["buses"]:
            line = answer["curves"]["price"]["lines"][bus["key"]]
            assert line[step] == pytest.approx(bus["price_usd_mwh"], abs=1e-6)


def test_the_dc_dispatch_is_the_optimum_of_a_solver_of_its_own(ieee14: dict[str, Any]) -> None:
    """The same quadratic program, written here from the case and given to scipy."""
    from scipy.optimize import LinearConstraint, minimize

    order = {bus["number"]: i for i, bus in enumerate(ieee14["buses"])}
    size = len(order)
    matrix = np.zeros((size, size))
    limit = np.zeros(size)
    for branch in [*ieee14["lines"], *ieee14["transformers"]]:
        i, j = order[branch["from"]], order[branch["to"]]
        b = 100.0 / (branch["x_pu"] * (branch.get("tap") or 1.0))
        matrix[i, i] += b
        matrix[j, j] += b
        matrix[i, j] -= b
        matrix[j, i] -= b
        if branch["rate_a_mva"]:
            limit[i], limit[j] = limit[i] + b, limit[j] - b
    units = ieee14["generators"]
    at = np.zeros((size, len(units)))
    for k, unit in enumerate(units):
        at[order[unit["bus"]], k] = 1.0
    drawn = np.zeros(size)
    for load in ieee14["loads"]:
        drawn[order[load["bus"]]] += load["p_mw"]
    inverse = np.zeros((size, size))
    inverse[1:, 1:] = np.linalg.inv(matrix[1:, 1:])
    factors = limit @ inverse
    slopes = np.array([unit["op"]["cost"]["coefficients"][1] for unit in units])
    found = minimize(
        lambda p: float(0.04 * p @ p + slopes @ p + len(units)),
        np.full(len(units), drawn.sum() / len(units)),
        jac=lambda p: 0.08 * p + slopes,
        bounds=[(0.0, 200.0)] * len(units),
        constraints=[
            LinearConstraint(np.ones((1, len(units))), drawn.sum(), drawn.sum()),
            LinearConstraint((factors @ at)[None, :], -80.0 + factors @ drawn, 80.0 + factors @ drawn),
        ],
        method="trust-constr", options={"gtol": 1e-10, "xtol": 1e-12, "maxiter": 5000},
    )
    row = _series(_state(ieee14), [1.0])["tables"]["steps"][0]
    assert row["max_loading_pct"] == pytest.approx(100.0, abs=1e-2)  # the limit binds
    assert row["cost_usd_h"] == pytest.approx(found.fun, rel=1e-5)


@pytest.mark.parametrize(
    ("name", "ac_cost"),
    # The AC optima in BASELINE.md of PGLib-OPF v23.07.
    [("pglib_opf_case24_ieee_rts", 6.3352e4), ("pglib_opf_case30_ieee", 8.2085e3)],
)
def test_the_ac_optimum_is_the_published_one(name: str, ac_cost: float, tmp_path: Path) -> None:
    document = make_exchange(tmp_path, str(CASES / f"{name}.m"))["document"]
    answer = _series(_state(document), [1.0], network_model="ac")
    assert answer["summary"]["cost_usd"] == pytest.approx(ac_cost, rel=2e-4)
    assert answer["tables"]["steps"][0]["max_loading_pct"] <= 100.0 + 1e-3


def test_a_part_without_a_reference_is_said(ieee14: dict[str, Any]) -> None:
    document = _triangle()
    document["lines"][1]["in_service"] = False  # 2-3
    document["lines"][0]["in_service"] = False  # 1-2, so bus 2 is alone with its unit
    answer = _series(_state(document), [0.5])
    assert answer["curves"]["dispatch"]["lines"]["gen:2-1"] == [0.0]
    assert answer["curves"]["price"]["lines"]["bus:2"] == [None]
    assert answer["summary"]["cost_usd"] == pytest.approx(505.0)
    assert any("bus:2" in note and "not served" in note for note in answer["notes"])


def test_the_session_is_left_as_it_was() -> None:
    state = _state(_triangle())
    before = copy.deepcopy(state.built.net)
    _series(state, [1.0, 0.5], network_model="ac")
    for table in ("bus", "load", "gen", "sgen", "ext_grid", "line", "trafo", "poly_cost", "res_bus"):
        assert state.built.net[table].equals(before[table])
    assert state.last_run is None


def _edited(field: str, value: Any, unit: int = 3) -> dict[str, Any]:
    document = _triangle()
    target = document["generators"][unit]
    target["q_max_mvar"] = 0.0
    (target if field in target or field.startswith("q_") else target["op"])[field] = value
    return document


@pytest.mark.parametrize(
    ("document", "message"),
    [
        (_edited("cost", None), "missing on gen:2-1"),
        (_edited("p_max_mw", None), "missing on gen:2-1"),
        (_edited("q_min_mvar", 9.0), "above the upper one: gen:2-1"),
        (_edited("cost", {"kind": "polynomial", "coefficients": [1.0, 0.0, 9.0, 0.0]}),
         "gen:2-1.*degree 3"),
        (_edited("cost", {"kind": "polynomial", "coefficients": [-1.0, 9.0, 0.0]}),
         "gen:2-1 falls faster"),
        (_edited("cost", {"kind": "piecewise", "points": [[0, 0], [10, 90], [20, 100]]}),
         "gen:2-1 falls faster"),
    ],
)
def test_refusals_by_name(document: dict[str, Any], message: str) -> None:
    state = _state(document)
    with pytest.raises(ElementValidationError, match=message):
        _series(state, [1.0])


def test_the_other_refusals() -> None:
    mixed = _edited("cost", {"kind": "piecewise", "points": [[0, 0], [10, 90]]})
    mixed["generators"][1]["op"]["cost"]["coefficients"] = [0.1, 1.0, 0.0]
    with pytest.raises(ElementValidationError, match="piecewise: gen:2-1; quadratic: gen:1-2"):
        _series(_state(mixed), [1.0])
    off = _triangle()
    for unit in off["generators"][:3]:
        unit["in_service"] = False
    with pytest.raises(ElementValidationError, match="reference bus with a generator in service"):
        _series(_state(off), [1.0])
    unlimited = _triangle()
    for bus in unlimited["buses"]:
        bus["v_min_pu"] = bus["v_max_pu"] = None
    with pytest.raises(ElementValidationError, match="no voltage limits for bus:1"):
        _series(_state(unlimited), [1.0], network_model="ac")


def test_the_units_of_the_reference_bus_meet_the_load_in_a_power_flow() -> None:
    """The schedule is 10 MW each for the three units that run; the reference bus's two share
    the 70 MW left, and the unit that is off gives nothing."""
    answer = pandapower_runtime().dispatch(
        _state(_triangle()), "run_pflow", {}, None, None, 0
    )
    given = {key: unit["p"] for key, unit in answer["generator_outputs"].items()}
    assert given == pytest.approx(
        {"gen:1-1": 0.0, "gen:1-2": 45.0, "gen:1-3": 45.0, "gen:2-1": 10.0}, abs=1e-5
    )
