"""Tests of VeraGrid's unit commitment."""

from __future__ import annotations

import itertools
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import validate_case_document
from tensa.engines.routines import compare_answers, run_routine
from tests._engines import need
from tests._exchange import document_exchange, loaded_state, make_exchange

need("veragrid")


def _unit(key: str, limits: tuple[float, float], cost: list[float], **more: Any) -> dict[str, Any]:
    """A unit in the form of the case document; ``more`` goes to its operations data."""
    _kind, rest = key.split(":")
    bus, name = rest.split("-")
    starts = {name: more.pop(name) for name in ("startup_usd", "shutdown_usd") if name in more}
    p_mw = more.pop("p_mw", 0.0)
    return {
        "key": key, "bus": int(bus), "id": name, "p_mw": p_mw, "q_mvar": 0.0, "v_set_pu": 1.0,
        "in_service": more.pop("in_service", True),
        "op": {
            "p_min_mw": limits[0], "p_max_mw": limits[1],
            "cost": {"kind": "polynomial", "coefficients": cost, **starts}, **more,
        },
    }


def _document(units: list[dict[str, Any]], load_mw: float = 100.0, **line: Any) -> dict[str, Any]:
    """Two buses and a line; the load is at the second bus."""
    return {
        "tensa_case": 1, "name": "commit", "base_mva": 100.0, "freq_hz": 60.0,
        "buses": [
            {"key": "bus:1", "number": 1, "vn_kv": 110.0, "type": "ref", "v_pu": 1.0},
            {"key": "bus:2", "number": 2, "vn_kv": 110.0, "type": "pv", "v_pu": 1.0},
        ],
        "lines": [{"key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1", "r_pu": 0.02,
                   "x_pu": 0.1, **line}],
        "transformers": [],
        "generators": units,
        "loads": [{"key": "load:2-1", "bus": 2, "id": "1", "p_mw": load_mw, "q_mvar": 10.0}],
    }


def _run(folder: Path, document: dict[str, Any], **options: Any) -> dict[str, Any]:
    state = loaded_state("veragrid", document_exchange(folder, document))
    return run_routine("veragrid", state, {"routine": "uc", "options": options})


def _lines(answer: dict[str, Any]) -> dict[str, list[float]]:
    lines: dict[str, list[float]] = answer["curves"]["dispatch"]["lines"]
    return lines


def _on(answer: dict[str, Any]) -> dict[str, list[bool]]:
    found: dict[str, list[bool]] = {}
    for row in answer["tables"]["units"]:
        assert row["step"] == len(found.setdefault(row["key"], []))
        found[row["key"]].append(row["on"])
    return found


def _cheapest(
    document: dict[str, Any], profile: list[float], step_h: float
) -> tuple[float, dict[str, tuple[bool, ...]]]:
    """The least cost on one node by trying every commitment, with a dispatch for each."""
    from scipy.optimize import linprog

    load = document["loads"][0]["p_mw"]
    units = [unit for unit in document["generators"] if unit["in_service"]]
    steps = len(profile)
    n = len(units) * steps
    best = (np.inf, {})
    plans = list(itertools.product((False, True), repeat=steps))
    for chosen in itertools.product(plans, repeat=len(units)):
        fixed, bounds, slopes = 0.0, [], []
        allowed = True
        for unit, plan in zip(units, chosen, strict=True):
            op = unit["op"]
            _slope, idle = op["cost"]["coefficients"][-2:]
            before = op.get("initial_status") != "off"
            for step, on in enumerate(plan):
                fixed += idle * step_h * on
                if on != before:
                    fixed += op["cost"].get("startup_usd" if on else "shutdown_usd", 0.0)
                    held = op.get("min_up_h" if on else "min_down_h") or 0.0
                    later = [plan[i] for i in range(step, steps) if (i - step) * step_h < held - 1e-9]
                    allowed = allowed and all(state == on for state in later)
                before = on
                bounds.append((op["p_min_mw"] * on, op["p_max_mw"] * on))
                slopes.append(_slope * step_h)
        if not allowed or fixed >= best[0]:
            continue
        rows, right = [], []
        for place, unit in enumerate(units):
            op = unit["op"]
            for name, sign in (("ramp_up_mw_per_min", 1.0), ("ramp_down_mw_per_min", -1.0)):
                if not op.get(name):
                    continue
                for step in range(steps):
                    row = np.zeros(n)
                    row[place * steps + step] = sign
                    limit = op[name] * 60.0 * step_h
                    if step:
                        row[place * steps + step - 1] = -sign
                    else:
                        start = 0.0 if op.get("initial_status") == "off" else unit["p_mw"]
                        limit += sign * start
                    rows.append(row)
                    right.append(limit)
        balance = np.array([[float(i % steps == step) for i in range(n)] for step in range(steps)])
        found = linprog(
            slopes, A_ub=np.array(rows) if rows else None, b_ub=right or None,
            A_eq=balance, b_eq=[load * factor for factor in profile], bounds=bounds,
        )
        if found.status == 0 and fixed + found.fun < best[0]:
            best = (fixed + found.fun, {u["key"]: p for u, p in zip(units, chosen, strict=True)})
    return best


@pytest.mark.parametrize("step_min", [60.0, 30.0])
def test_the_commitment_is_the_cheapest_of_all(tmp_path: Path, step_min: float) -> None:
    # Two units on one bus, one that is off at first, one out of service. Costs of a start and
    # of running, minimum times and ramps all bind in one of the two step lengths.
    document = _document([
        _unit("gen:1-1", (30.0, 80.0), [12.0, 150.0], p_mw=60.0, startup_usd=900.0,
              ramp_up_mw_per_min=0.4, ramp_down_mw_per_min=0.6),
        _unit("gen:1-2", (10.0, 60.0), [25.0, 90.0], p_mw=20.0, startup_usd=250.0,
              shutdown_usd=60.0, min_down_h=2.0),
        _unit("gen:2-1", (5.0, 40.0), [41.0, 20.0], initial_status="off", startup_usd=80.0,
              min_up_h=1.5),
        _unit("gen:2-2", (0.0, 500.0), [1.0, 0.0], in_service=False),
    ])
    profile = [0.8, 0.45, 1.3, 0.7]
    cost, plan = _cheapest(document, profile, step_min / 60.0)
    answer = _run(
        tmp_path, document, load_profile=profile, step_min=step_min, network_model="copper_plate"
    )
    assert answer["converged"], answer["status"]
    # HiGHS ends within 0.01 % of the least.
    assert answer["summary"]["cost_usd"] == pytest.approx(cost, rel=2e-4)
    assert answer["summary"]["unserved_mwh"] == 0.0
    on = _on(answer)
    assert {key: tuple(on[key]) for key in plan} == plan
    assert on["gen:2-2"] == [False] * 4 and _lines(answer)["gen:2-2"] == [0.0] * 4
    totals = np.sum(list(_lines(answer).values()), axis=0)
    assert list(totals) == pytest.approx([100.0 * factor for factor in profile], abs=1e-6)
    assert answer["curves"]["dispatch"]["x"] == [i * step_min / 60.0 for i in range(4)]


def test_a_full_line_and_the_price_of_load_not_served(tmp_path: Path) -> None:
    units = [
        _unit("gen:1-1", (0.0, 100.0), [10.0, 0.0]),
        _unit("gen:2-1", (0.0, 25.0), [300.0, 0.0]),
    ]
    document = _document(units, 50.0, rate_a_mva=30.0)
    # The line brings 30 MW of the cheap unit and no more, however dear the other one is.
    answer = _run(tmp_path / "a", document, load_profile=[0.4, 1.0, 1.2], network_model="dc")
    assert _lines(answer)["gen:1-1"] == pytest.approx([20.0, 30.0, 30.0], abs=1e-6)
    assert _lines(answer)["gen:2-1"] == pytest.approx([0.0, 20.0, 25.0], abs=1e-6)
    assert answer["summary"]["unserved_mwh"] == pytest.approx(5.0, abs=1e-6)
    assert answer["summary"]["cost_usd"] == pytest.approx(800.0 + 300.0 * 45.0, rel=1e-6)
    assert any("5 MWh of load are not served at bus:2 at hour 2, at 3000 $/MWh" in note for note in answer["notes"])
    plate = _run(
        tmp_path / "b", document, load_profile=[0.4, 1.0, 1.2], network_model="copper_plate"
    )
    assert _lines(plate)["gen:1-1"] == pytest.approx([20.0, 50.0, 60.0], abs=1e-6)
    # Load that is worth less than the dear unit is left out.
    cheap = _run(tmp_path / "c", document, load_profile=[1.0], unserved_usd_mwh=200.0)
    assert cheap["summary"]["unserved_mwh"] == pytest.approx(20.0, abs=1e-6)


def test_a_start_is_weighed_against_the_length_of_the_step(tmp_path: Path) -> None:
    # 10 MW are left over for half an hour, worth 10 x 0.5 x 100 = 500 $. The unit that could
    # give them is off: a start and 5 MWh of 10 $ cost 450 $ in the one case and 650 $ in the other.
    for startup, runs in ((400.0, True), (600.0, False)):
        units = [
            _unit("gen:1-1", (0.0, 60.0), [10.0, 0.0]),
            _unit("gen:2-1", (0.0, 40.0), [10.0, 0.0], initial_status="off", startup_usd=startup),
        ]
        answer = _run(tmp_path / str(startup), _document(units, 70.0), load_profile=[1.0],
                      step_min=30.0, unserved_usd_mwh=100.0)
        assert _on(answer)["gen:2-1"] == [runs]
        assert answer["summary"]["cost_usd"] == pytest.approx(300.0 + (50.0 + startup if runs else 0.0))


def test_a_reserve_brings_in_another_unit(tmp_path: Path) -> None:
    units = [
        _unit("gen:1-1", (0.0, 100.0), [10.0, 0.0]),
        _unit("gen:2-1", (10.0, 60.0), [30.0, 50.0], initial_status="off"),
    ]
    document = _document(units, 80.0)
    # 20 MW are free on the first unit: enough for 20 % of the load, not for 50 %.
    little = _run(tmp_path / "a", document, load_profile=[1.0], reserve_pct=20.0)
    assert _on(little) == {"gen:1-1": [True], "gen:2-1": [False]}
    much = _run(tmp_path / "b", document, load_profile=[1.0], reserve_pct=50.0)
    assert _on(much) == {"gen:1-1": [True], "gen:2-1": [True]}
    assert _lines(much)["gen:1-1"] == pytest.approx([70.0], abs=1e-6)
    assert much["summary"]["cost_usd"] == pytest.approx(700.0 + 300.0 + 50.0, rel=1e-6)


def test_losses_by_hand(tmp_path: Path) -> None:
    document = _document([_unit("gen:1-1", (0.0, 100.0), [10.0, 0.0])], 50.0, rate_a_mva=100.0)
    answer = _run(tmp_path, document, load_profile=[1.0], losses=True)
    # A flow f loses 0.02 f, half of it at each end, so 0.99 f = 50 and 1.01 f is generated.
    assert _lines(answer)["gen:1-1"] == pytest.approx([50.0 * 1.01 / 0.99], abs=1e-6)


@pytest.fixture(scope="module")
def ieee14(tmp_path_factory: pytest.TempPathFactory) -> Any:
    """IEEE 14, whose file has no costs, with a quadratic cost for each unit."""
    folder = tmp_path_factory.mktemp("ieee14")
    document = make_exchange(folder, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")["document"]
    for place, unit in enumerate(document["generators"]):
        unit["op"] = {
            "p_min_mw": 0.0, "p_max_mw": 120.0,
            "cost": {"kind": "polynomial", "coefficients": [0.02 * (place + 1), 15.0 + place, 0.0]},
        }
    return loaded_state("veragrid", document_exchange(folder / "priced", document))


def test_ieee14_with_nothing_to_commit_is_the_optimal_power_flow(ieee14: Any) -> None:
    from tensa.engines.veragrid.runtime import veragrid_runtime

    # The unit commitment has its costs in a given number of pieces, and so has this one.
    asked = {"network_model": "dc", "cost_pieces": 100}
    opf = veragrid_runtime().dispatch(ieee14, "run_opf", asked, None, None, None)
    answer = run_routine(
        "veragrid", ieee14, {"routine": "uc", "options": {"load_profile": [1.0, 0.5, 1.0],
                                                            "cost_pieces": 100}}
    )
    # No start costs anything and no unit has a least output, so nothing ties the steps.
    lines = _lines(answer)
    for unit in opf["generators"]:
        assert lines[unit["key"]][0] == pytest.approx(unit["p_mw"], abs=0.05), unit["key"]
        assert lines[unit["key"]][2] == pytest.approx(unit["p_mw"], abs=0.05), unit["key"]
    assert any("in 100 straight pieces" in note for note in answer["notes"])
    assert any("no minimum up time" in note for note in answer["notes"])
    assert not any("one step of its ramp" in note for note in answer["notes"])
    # The session still has the case as it was loaded.
    assert veragrid_runtime().dispatch(ieee14, "run_opf", asked, None, None, None) == opf


def test_a_bus_that_nothing_feeds_is_not_served(tmp_path: Path) -> None:
    document = _document([_unit("gen:1-1", (0.0, 100.0), [10.0, 0.0])], 50.0)
    document["buses"].append({"key": "bus:9", "number": 9, "vn_kv": 110.0, "type": "pq"})
    document["loads"].append({"key": "load:9-1", "bus": 9, "id": "1", "p_mw": 4.0, "q_mvar": 0.0})
    answer = _run(tmp_path, document, load_profile=[1.0, 1.0], step_min=30.0)
    assert _lines(answer)["gen:1-1"] == pytest.approx([50.0, 50.0], abs=1e-6)
    assert answer["summary"]["unserved_mwh"] == pytest.approx(4.0, abs=1e-6)


def test_how_far_a_start_can_go_is_said(tmp_path: Path) -> None:
    unit = _unit("gen:1-1", (20.0, 100.0), [10.0, 0.0], p_mw=50.0, ramp_up_mw_per_min=0.5)
    answer = _run(tmp_path, _document([unit], 50.0), load_profile=[1.0])
    assert any("one step of its ramp within the step, counted from zero" in n for n in answer["notes"])


def test_no_commitment_is_an_answer(tmp_path: Path) -> None:
    # It can come down by 6 MW in the hour, and so neither to the load nor to a stop.
    unit = _unit("gen:1-1", (20.0, 100.0), [10.0, 0.0], p_mw=90.0, ramp_down_mw_per_min=0.1)
    answer = _run(tmp_path, _document([unit], 30.0), load_profile=[1.0])
    assert answer["converged"] is False
    assert answer["status"] == "no commitment meets the limits of the units at every step"
    assert answer["tables"]["units"] == []
    assert any("cannot start or stop within a step of 1 h: gen:1-1" in n for n in answer["notes"])


def test_a_case_without_the_data_is_refused(tmp_path: Path) -> None:
    whole = _unit("gen:1-1", (0.0, 100.0), [10.0, 0.0])
    unpriced = _unit("gen:2-1", (0.0, 100.0), [10.0, 0.0])
    unpriced["op"]["cost"] = None
    with pytest.raises(ElementValidationError, match="gen:2-1 is in service but has no cost"):
        _run(tmp_path / "a", _document([whole, unpriced]), load_profile=[1.0])
    unpriced["in_service"] = False
    assert _run(tmp_path / "b", _document([whole, unpriced]), load_profile=[1.0])["converged"]
    unlimited = _unit("gen:2-1", (0.0, 100.0), [10.0, 0.0])
    unlimited["op"]["p_max_mw"] = None
    with pytest.raises(ElementValidationError, match="gen:2-1 is in service without both"):
        _run(tmp_path / "c", _document([whole, unlimited]), load_profile=[1.0])
    with pytest.raises(ElementValidationError, match="losses needs network_model dc"):
        _run(tmp_path / "d", _document([whole]), load_profile=[1.0], losses=True,
             network_model="copper_plate")


def test_every_unit_can_be_off_before_the_first_step(tmp_path: Path) -> None:
    """At 60 MW for two hours the unit costs 20 $/MWh, and its start 700 where it was off."""
    document = _document([_unit("gen:1-1", (0.0, 100.0), [20.0, 0.0], startup_usd=700.0, p_mw=60.0)])
    profile = [60.0 / 100.0] * 2
    costs = [
        _run(tmp_path / before, document, load_profile=profile, network_model="copper_plate",
             units_before=before)["summary"]["cost_usd"]
        for before in ("as_in_case", "all_off")
    ]
    assert costs[1] - costs[0] == pytest.approx(700.0, abs=1e-6)


@pytest.mark.sienna
@pytest.mark.parametrize("before", ["as_in_case", "all_off"])
def test_sienna_commits_the_same(tmp_path: Path, before: str) -> None:
    from tensa.engines.registry import engine_unavailable_reason
    from tensa.engines.sienna.state import SiennaState

    reason = engine_unavailable_reason("sienna")
    if reason is not None:
        pytest.skip(reason)
    document = _document([
        _unit("gen:1-1", (30.0, 80.0), [12.0, 150.0], p_mw=60.0, startup_usd=900.0,
              shutdown_usd=40.0),
        _unit("gen:1-2", (10.0, 60.0), [25.0, 90.0], p_mw=20.0, startup_usd=300.0,
              shutdown_usd=25.0),
    ])
    exchange = document_exchange(tmp_path, document)
    options = {"load_profile": [0.8, 0.45, 1.3, 0.7], "network_model": "dc", "units_before": before}
    mine = run_routine(
        "veragrid", loaded_state("veragrid", exchange), {"routine": "uc", "options": options}
    )
    sienna = SiennaState(workspace=str(tmp_path), session_id="uc", owner_pid=None)
    sienna.load_document(validate_case_document(exchange["document"]))
    other = run_routine("sienna", sienna, {"routine": "uc", "options": options})
    compared = compare_answers(mine, other)
    assert not any(compared["only"].values()), compared["only"]
    assert compared["disagreements"] == []
    largest = {item["quantity"]: abs(item["largest"]) for item in compared["quantities"]}
    assert largest["units.p_mw"] < 0.1
    assert largest["summary.cost_usd"] < 2.0
