"""The three-phase power flow over a profile, held to repeated substitution and to the ordinary
power flow over the same profile."""

from __future__ import annotations

import copy
from typing import Any

import numpy as np
import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.pandapower.runtime import pandapower_runtime
from tensa.engines.routines import run_routine
from tests._engines import need
from tests._exchange import make_exchange
from tests._unbalanced import SEQUENCE, phase_voltages

need("pandapower")

_SHARES = {"load:3-1": (0.5, 0.3, 0.2)}


def _document() -> dict[str, Any]:
    """A transformer and a line behind the reference, a second line out of service, two loads of
    which one is unbalanced, one more that is off, and a bus nothing feeds."""
    def bus(number: int, kind: str, kv: float) -> dict[str, Any]:
        return {"key": f"bus:{number}", "number": number, "vn_kv": kv, "type": kind, "v_pu": 1.02}

    def load(bus: int, ident: str, p: float, q: float, on: bool = True) -> dict[str, Any]:
        return {"key": f"load:{bus}-{ident}", "bus": bus, "id": ident, "p_mw": p, "q_mvar": q,
                "in_service": on}

    line = {"from": 2, "to": 3, "r_pu": 0.02, "x_pu": 0.1, "b_pu": 0.04, "rate_a_mva": None}
    return {
        "name": "phases", "base_mva": 100.0, "freq_hz": 60.0,
        "buses": [bus(1, "ref", 20.0), bus(2, "pq", 110.0), bus(3, "pq", 110.0), bus(9, "pq", 110.0)],
        "lines": [{**line, "key": "branch:2-3-1", "ckt": "1"},
                  {**line, "key": "branch:2-3-2", "ckt": "2", "in_service": False}],
        "transformers": [{"key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1", "r_pu": 0.004,
                          "x_pu": 0.12, "rate_mva": 150.0, "vn_from_kv": 20.0, "vn_to_kv": 110.0,
                          "tap": 1.03}],
        "generators": [{"key": "gen:1-1", "bus": 1, "id": "1", "p_mw": 0.0, "q_mvar": 0.0,
                        "v_set_pu": 1.02, "mbase_mva": 120.0, "r_source_pu": 0.0,
                        "x_subtransient_pu": 0.2}],
        "loads": [load(2, "1", 20.0, 5.0), load(3, "1", 30.0, 8.0), load(3, "2", 40.0, 9.0, False)],
    }


def _state(document: dict[str, Any]) -> Any:
    runtime = pandapower_runtime()
    state = runtime.make_state(None, "test", None)
    runtime.dispatch(state, "load_exchange", {"document": document}, None, None, None)
    return state


def _rows(shares: dict[str, tuple[float, float, float]]) -> list[dict[str, Any]]:
    return [{"key": key, **dict(zip("abc", parts, strict=True))} for key, parts in shares.items()]


def _run(state: Any, shares: dict[str, Any], **options: Any) -> dict[str, Any]:
    return run_routine("pandapower", state, {"routine": "pflow_3ph_series", "options": {
        **SEQUENCE, "load_shares": _rows(shares), **options}})


def test_each_step_is_the_solution_of_the_scaled_case() -> None:
    document = _document()
    answer = _run(_state(document), _SHARES, load_profile=[0.5, 1.0, 0.8], step_min=30.0)
    curve = answer["curves"]["unbalance"]
    assert curve["x"] == [0.0, 0.5, 1.0]
    a = np.exp(2j * np.pi / 3.0)
    # The bus nothing feeds is left out of the calculation, which would have no solution there.
    own = {**document, "buses": document["buses"][:3]}
    losses = []
    for step, factor in enumerate((0.5, 1.0, 0.8)):
        scaled = copy.deepcopy(own)
        for load in scaled["loads"]:
            load["p_mw"], load["q_mvar"] = factor * load["p_mw"], factor * load["q_mvar"]
        phases = phase_voltages(scaled, SEQUENCE, _SHARES)
        ratio = {
            f"bus:{number}": 100.0 * abs(v @ [1, a * a, a]) / abs(v @ [1, a, a * a])
            for number, v in phases.items()}
        for key, value in ratio.items():
            assert curve["lines"][key][step] == pytest.approx(value, abs=1e-5), (key, step)
        assert curve["lines"]["bus:9"][step] is None
        row = answer["tables"]["steps"][step]
        assert row["solved"] and row["step"] == step
        lowest = min(phases, key=lambda number: float(np.min(np.abs(phases[number]))))
        assert row["v_min_key"] == f"bus:{lowest}"
        assert row["v_min_pu"] == pytest.approx(float(np.min(np.abs(phases[lowest]))), abs=1e-7)
        assert row["max_unbalance_pct"] == pytest.approx(max(ratio.values()), abs=1e-5)
        assert row["max_unbalance_key"] == max(ratio, key=ratio.__getitem__)
        losses.append(row["loss_mw"])
    summary = answer["summary"]
    assert summary["not_solved"] == 0
    assert summary["max_unbalance_pct"] == pytest.approx(max(max(v) for k, v in curve["lines"].items()
                                                             if k != "bus:9"))
    # Half an hour each.
    assert summary["energy_loss_mwh"] == pytest.approx(0.5 * sum(losses), rel=1e-12)
    assert losses[0] < losses[2] < losses[1]


def test_balanced_loads_are_the_ordinary_power_flow_over_time(tmp_path: Any) -> None:
    document = make_exchange(tmp_path, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")["document"]
    for load in document["loads"]:
        load["zip"] = None  # the three-phase solver has constant power alone
    for unit in document["generators"]:
        unit["x_subtransient_pu"] = unit["x_subtransient_pu"] or 0.2
    state = _state(document)
    profile = {"load_profile": [1.0, 0.7], "step_min": 60.0}
    # IEEE 14 has a unit at bus 2 with a positive output, which follows the load in both.
    even = {document["loads"][0]["key"]: (1 / 3, 1 / 3, 1 / 3)}
    ours = _run(state, even, transformer_connection="YNyn", **profile)
    plain = run_routine("pandapower", state, {
        "routine": "pflow_series", "options": {**profile, "generation_follows": True}})
    for a, b in zip(ours["tables"]["steps"], plain["tables"]["steps"], strict=True):
        assert a["loss_mw"] == pytest.approx(b["loss_mw"], abs=1e-5)
        assert a["v_min_pu"] == pytest.approx(b["v_min_pu"], abs=1e-7)
        assert a["max_unbalance_pct"] == pytest.approx(0.0, abs=1e-6)
    assert ours["summary"]["energy_loss_mwh"] == pytest.approx(
        plain["summary"]["energy_loss_mwh"], abs=1e-5)
    # The study worked on a copy.
    net = state.require_built().net
    assert net.asymmetric_load.empty and net.load["p_mw"].sum() == pytest.approx(
        sum(load["p_mw"] for load in document["loads"]))


@pytest.mark.parametrize("p_mw", [12.0, -6.0])
def test_an_unbalanced_load_beside_a_unit_that_holds_its_bus(p_mw: float) -> None:
    document = _document()
    document["buses"] = [bus for bus in document["buses"] if bus["number"] != 9]
    document["buses"][2]["type"] = "pv"
    # pandapower gives a machine that is not the reference no path for the negative sequence,
    # so this one gets a reactance that is next to none for the calculation by hand as well.
    document["generators"].append({
        "key": "gen:3-1", "bus": 3, "id": "1", "p_mw": p_mw, "q_mvar": 0.0, "v_set_pu": 1.02,
        "mbase_mva": 100.0, "r_source_pu": 0.0, "x_subtransient_pu": 1.0e5})
    answer = _run(_state(document), _SHARES, load_profile=[1.0, 0.5])
    a = np.exp(2j * np.pi / 3.0)
    for step, factor in enumerate((1.0, 0.5)):
        scaled = copy.deepcopy(document)
        for load in scaled["loads"]:
            load["p_mw"], load["q_mvar"] = factor * load["p_mw"], factor * load["q_mvar"]
        # A unit that draws power is no part of what follows the profile.
        given = scaled["generators"][1]["p_mw"] = p_mw * (factor if p_mw > 0.0 else 1.0)
        phases = phase_voltages(scaled, SEQUENCE, _SHARES)
        for number, v in phases.items():
            assert answer["curves"]["unbalance"]["lines"][f"bus:{number}"][step] == pytest.approx(
                100.0 * abs(v @ [1, a * a, a]) / abs(v @ [1, a, a * a]), abs=1e-4)
        row = answer["tables"]["steps"][step]
        assert row["v_min_pu"] == pytest.approx(
            min(float(np.min(np.abs(v))) for v in phases.values()), abs=1e-6)
        # What the reference sends, the unit and the loads make the losses: by hand from the
        # voltage across the transformer.
        tap, z = 1.03, complex(0.004, 0.12) / 1.5
        turn = np.array([[1, 1, 1], [1, a * a, a], [1, a, a * a]])
        one, two = (np.linalg.solve(turn, phases[n]) for n in (1, 2))
        sent = 100.0 * (one[1] * np.conj((one[1] / tap - two[1]) / z / tap)).real
        sent += 100.0 * (one[2] * np.conj((one[2] / tap - two[2]) / z / tap)).real
        assert row["loss_mw"] == pytest.approx(sent + given - factor * 50.0, abs=2e-3)


def test_a_step_past_the_limit_is_told_and_left_out() -> None:
    state = _state(_document())
    answer = _run(state, _SHARES, load_profile=[1.0, 40.0, 1.0], step_min=60.0)
    first, lost, last = answer["tables"]["steps"]
    assert (first["solved"], lost["solved"], last["solved"]) == (True, False, True)
    assert lost["loss_mw"] is None and lost["v_min_key"] is None
    # The step after it is solved as if it had not been.
    assert last["loss_mw"] == pytest.approx(first["loss_mw"], rel=1e-9)
    assert answer["curves"]["unbalance"]["lines"]["bus:3"][1] is None
    assert answer["summary"]["not_solved"] == 1
    assert answer["summary"]["energy_loss_mwh"] == pytest.approx(2.0 * first["loss_mw"], rel=1e-9)
    none = _run(state, _SHARES, load_profile=[40.0])
    assert not none["converged"] and "no step has a solution" in none["status"]


@pytest.mark.parametrize(("shares", "options", "message"), [
    ({"load:3-1": (0.5, 0.3, 0.3)}, {}, "sum to 1.1, not 1"),
    ({"load:9-9": (0.5, 0.3, 0.2)}, {}, "unknown load 'load:9-9'"),
    (_SHARES, {"transformer_connection": "YNd"}, "has no YNd transformers"),
    (_SHARES, {"load_profile": []}, "load_profile"),
])
def test_what_it_cannot_use_is_refused(
    shares: dict[str, Any], options: dict[str, Any], message: str) -> None:
    with pytest.raises(ElementValidationError, match=message):
        _run(_state(_document()), shares, **{"load_profile": [1.0], **options})
