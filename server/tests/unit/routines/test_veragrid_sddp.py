"""VeraGrid's stochastic dispatch against the whole scenario tree in one linear program."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from scipy.optimize import linprog

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import validate_case_document
from tensa.engines.doc_matpower import write_matpower_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.routines import run_routine
from tensa.engines.veragrid.runtime import veragrid_runtime
from tests._exchange import make_exchange

CASES = Path(__file__).parents[3] / "src/tensa/examples/cases"

# Buses 1, 2 and 3 in a ring of three equal reactances, the one from 1 to 3 rated.
RATED_MW = 45.0
X_PU = 0.1
# What a MWh not served and a MWh over a rating cost when a request gives no price.
NOT_SERVED, OVERLOAD = 1200.0, 120000.0
LOAD_MW = {2: 20.0, 3: 60.0}
FIXED_USD_H = 7.0


@dataclass
class Unit:
    bus: int
    cost: float
    low: float
    high: float


UNITS = {"gen:1-1": Unit(1, 10.0, 5.0, 90.0), "gen:1-2": Unit(1, 25.0, 0.0, 60.0),
         "gen:2-1": Unit(2, 40.0, 0.0, 100.0)}


def _document(**changes: Any) -> dict[str, Any]:
    generators = [
        {"key": key, "bus": unit.bus, "id": key[-1], "p_mw": 30.0, "q_mvar": 0.0, "v_set_pu": 1.0,
         "q_min_mvar": -100.0, "q_max_mvar": 100.0,
         "op": {"p_min_mw": unit.low, "p_max_mw": unit.high, "ramp_up_mw_per_min": 0.2,
                "ramp_down_mw_per_min": 0.2,
                "cost": {"kind": "polynomial", "coefficients": [unit.cost, FIXED_USD_H]}}}
        for key, unit in UNITS.items()
    ]
    # A unit that is out of service, whose cost and power would be the best there is.
    generators.append({**generators[0], "key": "gen:3-1", "bus": 3, "in_service": False,
                       "op": {"p_min_mw": 0.0, "p_max_mw": 500.0,
                              "cost": {"kind": "polynomial", "coefficients": [1.0, 0.0]}}})
    return {
        "name": "ring", "base_mva": 50.0,
        "buses": [{"key": f"bus:{n}", "number": n, "vn_kv": 110.0, "v_pu": 1.0, "angle_deg": 0.0,
                   "type": {1: "ref", 2: "pv"}.get(n, "pq")} for n in (1, 2, 3)],
        "lines": [
            {"key": f"branch:{a}-{b}-1", "from": a, "to": b, "ckt": "1", "r_pu": 0.01,
             "x_pu": X_PU, "b_pu": 0.0, "rate_a_mva": rate}
            for a, b, rate in ((1, 2, 0.0), (2, 3, 0.0), (1, 3, RATED_MW))
        ],
        "generators": generators,
        "loads": [{"key": f"load:{bus}-1", "bus": bus, "id": "1", "p_mw": p, "q_mvar": 1.0}
                  for bus, p in LOAD_MW.items()],
        **changes,
    }


def _state(folder: Path, document: dict[str, Any]) -> Any:
    checked = validate_case_document(document)
    write_matpower_document(checked, folder / "case.m")
    write_raw_document(checked, folder / "case.raw")
    state = veragrid_runtime().make_state(None, "test", None)
    state.load_exchange({
        "document": checked.model_dump(mode="json", by_alias=True), "raw": str(folder / "case.raw"),
        "dyr": None, "matpower": str(folder / "case.m"), "native": None,
        "fingerprint": "test", "notes": [],
    })
    return state


@pytest.fixture(scope="module")
def ring(tmp_path_factory: pytest.TempPathFactory) -> Any:
    return _state(tmp_path_factory.mktemp("sddp"), _document())


STORE = {"name": "store", "bus": "bus:3", "p_max_mw": 25.0, "energy_mwh": 50.0,
         "start_pct": 40.0, "efficiency_pct": 90.0}


def _run(state: Any, profile: list[float], **options: Any) -> dict[str, Any]:
    given = {"load_profile": profile, "storage": [STORE], "iterations": 40, "tolerance_pct": 0.0001}
    return run_routine("veragrid", state, {"routine": "sddp", "options": {**given, **options}})


@dataclass
class Node:
    """One step of one path of the tree; ``loads`` and ``most`` override the case's."""

    parent: int
    chance: float
    load: float
    most: dict[str, float] = field(default_factory=dict)
    stage_start: bool = True


def _whole_tree(
    nodes: list[Node], hours: float = 1.0, *, network: bool = True, end_value: float = 0.0,
    keep: bool = False, ramp_mw: float | None = None, overload: float = OVERLOAD,
) -> float:
    """The least expected cost of the tree, as one linear program written from the case."""
    names = [*UNITS, "charge", "discharge", "energy", "shed2", "shed3", "over", "a2", "a3"]
    n = len(names)
    at = {name: i for i, name in enumerate(names)}
    leaves = set(range(len(nodes))) - {node.parent for node in nodes}
    cost, bounds = np.zeros(n * len(nodes)), []
    fixed = 0.0
    eq, eq_rhs, ub, ub_rhs = [], [], [], []
    share, start = STORE["efficiency_pct"] / 100, STORE["energy_mwh"] * STORE["start_pct"] / 100
    for i, node in enumerate(nodes):
        weight = node.chance
        for key, unit in UNITS.items():
            cost[i * n + at[key]] = weight * unit.cost * hours
            bounds.append((unit.low, node.most.get(key, unit.high)))
        fixed += weight * FIXED_USD_H * len(UNITS) * hours
        loads = {bus: p * node.load for bus, p in LOAD_MW.items()}
        cost[i * n + at["shed2"]] = cost[i * n + at["shed3"]] = weight * NOT_SERVED * hours
        bounds += [(0, STORE["p_max_mw"])] * 2 + [(0, STORE["energy_mwh"])]
        cost[i * n + at["over"]] = weight * overload * hours
        bounds += [(0, loads[2]), (0, loads[3]), (0, None), (None, None), (None, None)]
        if i in leaves:
            cost[i * n + at["energy"]] -= weight * end_value
            fixed += weight * end_value * start

        def row(**values: float) -> Any:
            line = np.zeros(n * len(nodes))
            for name, value in values.items():
                line[i * n + at[name]] = value  # noqa: B023
            return line

        store = row(energy=1.0, charge=-share * hours, discharge=hours / share)
        if node.parent >= 0:
            store[node.parent * n + at["energy"]] = -1.0
        eq.append(store)
        eq_rhs.append(start if node.parent < 0 else 0.0)
        b = 50.0 / X_PU if network else 0.0
        balance = {1: row(a2=b, a3=b), 2: row(shed2=1.0, a2=-2 * b, a3=b),
                   3: row(shed3=1.0, discharge=1.0, charge=-1.0, a2=b, a3=-2 * b)}
        for key, unit in UNITS.items():
            balance[unit.bus][i * n + at[key]] = 1.0
        if network:
            eq += balance.values()
            eq_rhs += [0.0, loads[2], loads[3]]
            for sign in (1.0, -1.0):
                ub.append(row(a3=-sign * b, over=-1.0))
                ub_rhs.append(RATED_MW)
        else:
            eq.append(sum(balance.values()))
            eq_rhs.append(loads[2] + loads[3])
        if ramp_mw is not None and not node.stage_start:
            for key in UNITS:
                for sign in (1.0, -1.0):
                    line = sign * row(**{key: 1.0})
                    line[node.parent * n + at[key]] = -sign
                    ub.append(line)
                    ub_rhs.append(ramp_mw)
        if keep and i in leaves:
            ub.append(row(energy=-1.0))
            ub_rhs.append(-start)
    done = linprog(cost, A_ub=ub or None, b_ub=ub_rhs or None, A_eq=eq, b_eq=eq_rhs, bounds=bounds)
    assert done.status == 0
    return float(done.fun + fixed)


def _chain(profile: list[float]) -> list[Node]:
    return [Node(i - 1, 1.0, load) for i, load in enumerate(profile)]


PROFILE = [0.5, 1.2, 1.6, 0.8]
SCENARIOS = {"low": (0.3, 0.6), "mean": (0.5, 1.0), "high": (0.2, 1.5)}
SCENARIO_ROWS = [
    {"name": name, "probability": p, "load_factor": f} for name, (p, f) in SCENARIOS.items()
]


def _tree(
    profile: list[float], chances: dict[str, dict[str, float]] | None = None, per_stage: int = 1,
) -> list[Node]:
    """Every path of the scenarios, a new one drawn at the first step of each stage."""
    nodes: list[Node] = []
    ends: list[tuple[int, float, str]] = [(-1, 1.0, "")]
    for step, load in enumerate(profile):
        fresh, new = step % per_stage == 0, []
        for parent, chance, last in ends:
            for name, (p, factor) in SCENARIOS.items():
                if not fresh:
                    p = float(name == last)
                elif last and chances is not None:
                    p = chances[last][name]
                if p:
                    nodes.append(Node(parent, chance * p, load * factor, stage_start=fresh))
                    new.append((len(nodes) - 1, chance * p, name))
        ends = new
    return nodes


def test_a_dispatch_worked_out_by_hand(tmp_path: Path) -> None:
    document = _document(lines=[
        {"key": "branch:1-3-1", "from": 1, "to": 3, "ckt": "1", "r_pu": 0.0, "x_pu": 0.1,
         "b_pu": 0.0, "rate_a_mva": 0.0},
        {"key": "branch:2-3-1", "from": 2, "to": 3, "ckt": "1", "r_pu": 0.0, "x_pu": 0.1,
         "b_pu": 0.0, "rate_a_mva": 0.0}])
    answer = _run(_state(tmp_path, document), [0.5, 1.5], step_min=30.0)
    # 40 MW then 120 MW for half an hour each. The 10 $/MWh unit has 90 MW, the next one costs
    # 25. The store holds 20 MWh and gives at most 25 MW * 0.5 h / 0.9 = 13.889 MWh of it, so
    # it needs no charging, and what it could hold back is worth nothing. It saves the most in
    # the second step: 25 MW, which leaves 95 MW, 5 of them at 25 $/MWh. In the first step it
    # has 6.111 MWh, that is 11 MW, for the 10 $/MWh unit. The three units have 7 $/h each.
    first = 0.5 * 10.0 * (40.0 - 11.0)
    second = 0.5 * (10.0 * 90.0 + 25.0 * 5.0)
    assert answer["converged"], answer["status"]
    assert answer["summary"]["cost_usd"] == pytest.approx(first + second + 21.0, abs=1e-6)
    assert answer["summary"]["lower_bound_usd"] == pytest.approx(first + second + 21.0, abs=1e-6)
    assert answer["summary"]["gap_pct"] == pytest.approx(0.0, abs=1e-6)
    assert answer["summary"]["cost_low_usd"] is None
    dispatch = answer["curves"]["dispatch"]
    assert dispatch["x"] == [0.0, 0.5]
    assert dispatch["lines"]["gen:1-1"] == pytest.approx([29.0, 90.0], abs=1e-6)
    assert dispatch["lines"]["gen:1-2"] == pytest.approx([0.0, 5.0], abs=1e-6)
    assert dispatch["lines"]["gen:3-1"] == [0.0, 0.0]
    energy = answer["curves"]["energy"]
    assert energy["x"] == [0.5, 1.0]
    assert energy["lines"]["store"] == pytest.approx([0.5 * 25.0 / 0.9, 0.0], abs=1e-6)
    # A MWh more in the store at the start gives 0.9 MWh for 10 $/MWh energy.
    assert answer["curves"]["energy_value"]["lines"]["store"][0] == pytest.approx(9.0, abs=1e-6)


@pytest.mark.parametrize(
    ("options", "given"),
    [
        ({}, {}),
        ({"step_min": 30.0}, {"hours": 0.5}),
        ({"network": "no_limits"}, {"network": False}),
        ({"end_value_usd_mwh": 33.0}, {"end_value": 33.0}),
        ({"steps_per_stage": 3}, {}),
        ({"overload_usd_mwh": 5.0}, {"overload": 5.0}),
    ],
)
def test_a_known_load_costs_what_one_program_of_all_steps_does(
    ring: Any, options: dict[str, Any], given: dict[str, Any]
) -> None:
    answer = _run(ring, PROFILE, **options)
    nodes = [Node(step - 1, 1.0, load) for step, load in enumerate(PROFILE)]
    cost = _whole_tree(nodes, **given)
    assert answer["status"] == "converged"
    assert answer["summary"]["cost_usd"] == pytest.approx(cost, rel=1e-6)
    assert answer["summary"]["lower_bound_usd"] == pytest.approx(cost, rel=1e-6)


def test_one_step_has_the_length_asked_for(ring: Any) -> None:
    answer = _run(ring, [1.6], step_min=30.0)
    assert answer["summary"]["cost_usd"] == pytest.approx(
        _whole_tree([Node(-1, 1.0, 1.6)], 0.5), rel=1e-6
    )


def test_ramps_hold_within_a_stage(ring: Any) -> None:
    answer = _run(ring, PROFILE, steps_per_stage=2, ramps=True)
    nodes = [Node(i - 1, 1.0, load, stage_start=i % 2 == 0) for i, load in enumerate(PROFILE)]
    # 0.2 MW in a minute is 12 MW in an hour.
    expected = _whole_tree(nodes, ramp_mw=12.0)
    assert expected > _whole_tree(nodes) + 1.0
    assert answer["summary"]["cost_usd"] == pytest.approx(expected, rel=1e-6)


def test_load_that_cannot_be_served(ring: Any) -> None:
    answer = _run(ring, [5.0], not_served_usd_mwh=400.0, network="no_limits")
    # 400 MW of load; the units have 250 MW and the store 20 * 0.9 = 18 MW for an hour.
    assert answer["summary"]["not_served_mwh"] == pytest.approx(400.0 - 268.0, abs=1e-6)
    units = 90 * 10.0 + 60 * 25.0 + 100 * 40.0 + 21.0
    assert answer["summary"]["cost_usd"] == pytest.approx(units + 400.0 * 132.0, rel=1e-9)
    assert any("not served" in note for note in answer["notes"])


@pytest.mark.parametrize("options", [{}, {"cuts": "level1", "cuts_per_stage": 3}])
def test_the_bound_of_an_uncertain_load_is_the_cost_of_the_whole_tree(
    ring: Any, options: dict[str, Any]
) -> None:
    answer = _run(ring, PROFILE, scenarios=SCENARIO_ROWS, policy_paths=300, **options)
    expected = _whole_tree(_tree(PROFILE))
    summary = answer["summary"]
    assert answer["status"] == "converged"
    assert summary["lower_bound_usd"] == pytest.approx(expected, rel=1e-6)
    # The policy is tried on drawn paths, whose mean is near the cost and not equal to it.
    assert summary["cost_low_usd"] < summary["cost_usd"] < summary["cost_high_usd"]
    assert summary["cost_usd"] == pytest.approx(expected, rel=0.1)
    assert any("mean of 300 drawn paths" in note for note in answer["notes"])


def test_a_scenario_holds_for_its_whole_stage(ring: Any) -> None:
    answer = _run(ring, PROFILE, scenarios=SCENARIO_ROWS, steps_per_stage=2)
    whole, single = _whole_tree(_tree(PROFILE, per_stage=2)), _whole_tree(_tree(PROFILE))
    assert abs(whole - single) > 1.0
    assert answer["summary"]["lower_bound_usd"] == pytest.approx(whole, rel=1e-6)


def test_scenarios_that_follow_one_another(ring: Any) -> None:
    chances = {
        "low": {"low": 0.8, "mean": 0.2, "high": 0.0},
        "mean": {"low": 0.1, "mean": 0.8, "high": 0.1},
        "high": {"low": 0.0, "mean": 0.3, "high": 0.7},
    }
    rows = [
        {"from_scenario": first, "to_scenario": second, "probability": p}
        for first, row in chances.items() for second, p in row.items() if p
    ]
    answer = _run(ring, PROFILE, scenarios=SCENARIO_ROWS, transitions=rows)
    expected = _whole_tree(_tree(PROFILE, chances))
    assert answer["summary"]["lower_bound_usd"] == pytest.approx(expected, rel=1e-6)


def test_a_unit_that_loses_output_in_a_scenario(ring: Any) -> None:
    rows = [{"name": name, "probability": 0.5, "load_factor": 1.0} for name in ("calm", "wind")]
    steps = [{"scenario": "calm", "key": "gen:1-1", "step": 1, "factor": 0.2},
             {"scenario": "wind", "key": "", "step": 0, "factor": 0.9}]
    answer = _run(ring, [1.0, 1.0], scenarios=rows, scenario_steps=steps)
    nodes = [Node(-1, 0.5, 1.0), Node(-1, 0.5, 0.9)]
    nodes += [
        Node(parent, 0.25, 1.0, {"gen:1-1": 18.0} if calm else {})
        for parent in (0, 1) for calm in (True, False)
    ]
    assert answer["summary"]["lower_bound_usd"] == pytest.approx(_whole_tree(nodes), rel=1e-6)


def test_the_worst_cases_weigh_as_asked(ring: Any) -> None:
    answer = _run(ring, [1.0], scenarios=SCENARIO_ROWS, risk_weight=0.5, risk_tail_pct=40.0)
    cost = {name: _whole_tree([Node(-1, 1.0, f)]) for name, (_p, f) in SCENARIOS.items()}
    mean = sum(p * cost[name] for name, (p, _f) in SCENARIOS.items())
    # The worst 40 % are all of the high load, 20 %, and as much of the mean one.
    worst = 0.5 * cost["high"] + 0.5 * cost["mean"]
    summary = answer["summary"]
    assert summary["lower_bound_usd"] == pytest.approx(0.5 * mean + 0.5 * worst, rel=1e-6)
    assert summary["gap_pct"] is None


def test_a_discount_applies_to_the_stages_after_the_first(ring: Any) -> None:
    # Nothing ties the two steps with a store that starts empty and never pays its losses.
    store = [{**STORE, "start_pct": 0.0}]
    full = _run(ring, [0.5, 0.5], storage=store)["summary"]["cost_usd"]
    less = _run(ring, [0.5, 0.5], storage=store, discount_factor=0.8)["summary"]
    assert less["cost_usd"] == pytest.approx(full * 0.9, rel=1e-6)
    assert less["lower_bound_usd"] == pytest.approx(full * 0.9, rel=1e-6)
    # What is left at the end is worth what was asked, with nothing after it to discount.
    last = _run(ring, [0.5], end_value_usd_mwh=33.0, discount_factor=0.5)["summary"]
    expected = _whole_tree([Node(-1, 1.0, 0.5)], end_value=33.0)
    assert last["cost_usd"] == pytest.approx(expected, rel=1e-6)


def test_a_horizon_that_repeats_pays_for_what_is_missing_at_the_end(ring: Any) -> None:
    answer = _run(ring, PROFILE, cyclic=True)
    nodes = [Node(step - 1, 1.0, load) for step, load in enumerate(PROFILE)]
    # The bound is the cost of ending with the charge of the start.
    assert answer["status"] == "converged"
    assert answer["summary"]["lower_bound_usd"] == pytest.approx(
        _whole_tree(nodes, keep=True), rel=1e-6
    )
    assert answer["summary"]["gap_pct"] is None
    assert any("does not ask for the charge" in note for note in answer["notes"])


def test_storage_stands_on_the_bus_of_a_unit(ring: Any, tmp_path: Path) -> None:
    """VeraGrid refuses two voltage set points on one bus, and a battery comes with 1 pu."""
    document = _document()
    for unit in document["generators"]:
        unit["v_set_pu"] = 1.04
    bus = f"bus:{document['generators'][0]['bus']}"
    held = _run(_state(tmp_path, document), [1.0, 0.7], storage=[{**STORE, "bus": bus}])
    assert held["converged"], held["status"]
    free = _run(ring, [1.0, 0.7], storage=[{**STORE, "bus": bus}])
    assert held["summary"]["cost_usd"] == pytest.approx(free["summary"]["cost_usd"], rel=1e-6)


def test_the_reliability_test_system_costs_what_pglib_publishes(tmp_path: Path) -> None:
    case = CASES / "pglib_opf_case24_ieee_rts.m"
    state = veragrid_runtime().make_state(None, "test", None)
    state.load_exchange(make_exchange(tmp_path, str(case)))
    store = {**STORE, "bus": "bus:18", "start_pct": 0.0}
    answer = _run(state, [1.0, 1.0], storage=[store], tolerance_pct=0.01)
    assert answer["converged"], answer["status"]
    # PGLib-OPF's DC value is 6.1001e+04 $/h, and a store has nothing to do under a load that
    # does not change. Straight pieces come out slightly above the curve.
    assert 2 * 61000.0 < answer["summary"]["cost_usd"] < 2 * 61000.0 * 1.001
    assert any("in 10 straight pieces" in note for note in answer["notes"])


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"storage": [{**STORE, "bus": "bus:9"}]}, "bus:9"),
        ({"storage": [STORE, STORE]}, "two storages"),
        ({"storage": [{**STORE, "name": " "}]}, "has no name"),
        ({"storage": [{**STORE, "p_max_mw": 0.0}]}, "p_max_mw"),
        ({"storage": [{**STORE, "energy_mwh": -1.0}]}, "energy_mwh"),
        ({"storage": [{**STORE, "start_pct": 101.0}]}, "start_pct"),
        ({"storage": [{**STORE, "efficiency_pct": 0.0}]}, "efficiency_pct"),
        ({"scenarios": SCENARIO_ROWS[:2]}, "do not add up to 1"),
        ({"scenarios": [SCENARIO_ROWS[0]] * 2}, "name of its own"),
        ({"scenarios": [{**SCENARIO_ROWS[0], "probability": -1.0}]}, "negative"),
        ({"transitions": [{"from_scenario": "a", "to_scenario": "a", "probability": 1.0}]},
         "need scenarios"),
        ({"end_value_usd_mwh": 5.0, "cyclic": True}, "give one"),
    ],
)
def test_refusals(ring: Any, options: dict[str, Any], message: str) -> None:
    with pytest.raises(ElementValidationError, match=message):
        _run(ring, [1.0, 1.0], **options)


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ({"scenario": "none"}, "unknown scenario"),
        ({"step": 2}, "steps 0 to 1"),
        ({"step": -1}, "steps 0 to 1"),
        ({"factor": -1.0}, "negative"),
        ({"key": "bus:1"}, "no load or unit"),
        ({"key": "gen:1-1", "factor": 0.01}, "below its lowest"),
    ],
)
def test_refused_values_of_a_scenario(ring: Any, row: dict[str, Any], message: str) -> None:
    given = {"scenario": "low", "key": "load:3-1", "step": 0, "factor": 1.0, **row}
    with pytest.raises(ElementValidationError, match=message):
        _run(ring, [1.0, 1.0], scenarios=SCENARIO_ROWS, scenario_steps=[given])


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ([("low", "none", 1.0)], "unknown scenario"),
        ([("low", "low", 0.5), ("low", "low", 0.5)], "twice"),
        ([("low", "low", 1.5)], "from 0 to 1"),
        ([("low", "low", 1.0)], "add up to 0"),
    ],
)
def test_refused_transitions(ring: Any, rows: list[tuple[str, str, float]], message: str) -> None:
    given = [{"from_scenario": a, "to_scenario": b, "probability": p} for a, b, p in rows]
    with pytest.raises(ElementValidationError, match=message):
        _run(ring, [1.0], scenarios=SCENARIO_ROWS, transitions=given)


def test_what_veragrid_cannot_hold_is_refused(tmp_path: Path) -> None:
    lines = _document()["lines"]
    lines[0]["x_pu"] = 0.0
    with pytest.raises(ElementValidationError, match="branch:1-2-1 has no reactance"):
        _run(_state(tmp_path, _document(lines=lines)), [1.0])
    generators = _document()["generators"]
    generators[1]["op"].update(
        p_min_mw=-10.0, cost={"kind": "polynomial", "coefficients": [0.1, 5.0, 0.0]}
    )
    with pytest.raises(ElementValidationError, match="gen:1-2 has a quadratic cost"):
        _run(_state(tmp_path, _document(generators=generators)), [1.0])
