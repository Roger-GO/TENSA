"""VeraGrid continuation power flow against a hand-solved nose and a real case."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import validate_case_document
from tensa.engines.routines import run_routine
from tensa.engines.veragrid.runtime import veragrid_runtime
from tests._alike import answers, states
from tests._engines import need
from tests._exchange import make_exchange
from tests._whole import whole_system

need("veragrid")


def _two_bus_exchange(folder: Path) -> dict[str, Any]:
    """A lossless 100 MVA two-bus case, with a second, idle unit on the load bus."""
    data: dict[str, Any] = {
        "name": "cpf_two_bus",
        "base_mva": 100.0,
        "freq_hz": 50.0,
        "buses": [
            {"key": "bus:1", "number": 1, "vn_kv": 100.0, "type": "ref", "v_pu": 1.0,
             "angle_deg": 0.0},
            {"key": "bus:2", "number": 2, "vn_kv": 100.0, "type": "pq", "v_pu": 1.0,
             "angle_deg": 0.0},
        ],
        "lines": [{"key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1", "r_pu": 0.0,
                   "x_pu": 0.1, "b_pu": 0.0, "rate_a_mva": 0.0}],
        "generators": [
            {"key": "gen:1-1", "bus": 1, "id": "1", "p_mw": 80.0, "q_mvar": 0.0,
             "v_set_pu": 1.0, "q_min_mvar": -1000.0, "q_max_mvar": 1000.0},
            {"key": "gen:2-1", "bus": 2, "id": "1", "p_mw": 20.0, "q_mvar": 0.0,
             "q_min_mvar": -1000.0, "q_max_mvar": 1000.0},
            {"key": "gen:2-2", "bus": 2, "id": "2", "p_mw": 0.0, "q_mvar": 0.0,
             "q_min_mvar": -1000.0, "q_max_mvar": 1000.0},
        ],
        "loads": [{"key": "load:2-1", "bus": 2, "id": "1", "p_mw": 100.0, "q_mvar": 0.0}],
    }
    document = validate_case_document(data)
    return {"document": document.model_dump(mode="json", by_alias=True)}


def _run(exchange: dict[str, Any], options: dict[str, Any] | None = None) -> dict[str, Any]:
    state = veragrid_runtime().make_state(None, "test", None)
    state.load_exchange(exchange)
    return run_routine("veragrid", state, {"routine": "cpf", "options": options or {}})


def test_two_bus_nose_matches_hand_calculation(tmp_path: Path) -> None:
    answer = _run(_two_bus_exchange(tmp_path), {"direction": "load_and_generation"})

    # With Vslack=1, X=0.1 and no resistance, V^2=(1+sqrt(1-4X^2P^2))/2.
    # The net base load is 0.8 pu, so Pnose=1/(2X)=5 pu gives L=5/0.8-1=5.25,
    # and the nose voltage is sqrt(1/2). The base voltage is sqrt(0.993558...).
    assert answer["converged"] is True
    assert answer["summary"]["nose_found"] is True
    assert answer["summary"]["max_loading"] == pytest.approx(5.25, abs=1e-3)
    assert answer["summary"]["load_margin_mw"] == pytest.approx(525.0, abs=0.1)
    rows = {row["key"]: row for row in answer["tables"]["buses"]}
    assert rows["bus:2"]["v_pu"] == pytest.approx(2**-0.5, abs=0.01)
    expected_base = ((1.0 + (1.0 - 4.0 * 0.1**2 * 0.8**2) ** 0.5) / 2.0) ** 0.5
    assert rows["bus:2"]["v_base_pu"] == pytest.approx(expected_base, abs=1e-7)
    curve = answer["curves"]["voltage"]
    assert curve["x"][0] == 0.0
    assert curve["x"][-1] == answer["summary"]["max_loading"]
    assert all(b > a for a, b in zip(curve["x"], curve["x"][1:], strict=False))
    assert curve["lines"]["bus:2"][0] == pytest.approx(expected_base, abs=1e-7)


def test_load_only_nose_and_margin(tmp_path: Path) -> None:
    answer = _run(_two_bus_exchange(tmp_path), {"direction": "load"})

    # Only the 1.0 pu load rises and the 0.2 pu unit beside it stays, so 0.8 + L = 5 at the
    # nose: L=4.2, a margin of 420 MW.
    assert answer["converged"] is True
    assert answer["summary"]["max_loading"] == pytest.approx(4.2, abs=1e-3)
    assert answer["summary"]["load_margin_mw"] == pytest.approx(420.0, abs=0.1)
    rows = {row["key"]: row for row in answer["tables"]["buses"]}
    assert rows["bus:2"]["v_pu"] == pytest.approx(2**-0.5, abs=0.01)


def test_a_unit_at_its_limit_brings_the_nose_nearer(tmp_path: Path) -> None:
    exchange = _two_bus_exchange(tmp_path)
    document = exchange["document"]
    document["buses"][1]["type"] = "pv"
    for unit in document["generators"][1:]:
        unit.update(v_set_pu=1.0, q_min_mvar=-25.0, q_max_mvar=25.0)
    free = _run(exchange, {"direction": "load"})
    held = _run(exchange, {"direction": "load", "enforce_q_limits": True})

    # Free, bus 2 stays at 1 pu and the angle ends at 90 degrees: P = 1/X = 10, L = 9.2.
    assert free["summary"]["max_loading"] == pytest.approx(9.2, abs=1e-3)
    # Held, the two units give 0.5 pu between them. With u = V^2, u^2 + (2XQ - 1)u + X^2(P^2+Q^2)
    # = 0 for a load P, Q; the nose is where its discriminant is zero, with Q = -0.5:
    # (1.1)^2 = 4 * 0.01 * (P^2 + 0.25), so P = sqrt(30) and L = sqrt(30) - 0.8.
    assert held["summary"]["max_loading"] == pytest.approx(30**0.5 - 0.8, abs=1e-3)
    assert held["summary"]["nose_found"] is True
    curve = held["curves"]["voltage"]
    # The units leave their limit where 2(1 - cos d)/(2X) = 0.5, sin d = X(0.8 + L):
    # cos d = 0.95, L = 10 sin d - 0.8. Up to there the voltage is held.
    switch = 10.0 * (1.0 - 0.95**2) ** 0.5 - 0.8
    for loading, value in zip(curve["x"], curve["lines"]["bus:2"], strict=True):
        if loading < switch:
            assert value == pytest.approx(1.0, abs=1e-9)
        else:
            assert value < 1.0
    assert curve["x"] == sorted(curve["x"])


def test_a_unit_leaves_its_limit_when_the_voltage_is_back(tmp_path: Path) -> None:
    """The units at bus 2 are set to 0.98 pu and may give 0 to 50 MVAr. The light load leaves the
    voltage above that, so they start at 0, take the voltage up on the way and end at 50."""
    exchange = _two_bus_exchange(tmp_path)
    document = exchange["document"]
    document["buses"][1]["type"] = "pv"
    for unit in document["generators"][1:]:
        unit.update(v_set_pu=0.98, q_min_mvar=0.0, q_max_mvar=25.0)
    answer = _run(exchange, {"direction": "load", "enforce_q_limits": True})

    # The end is that of the case above: 0.5 pu at the bus. Held at 0 it would be 5 - 0.8.
    assert answer["summary"]["max_loading"] == pytest.approx(30**0.5 - 0.8, abs=1e-3)
    assert any("left their reactive limit" in note for note in answer["notes"])
    curve = answer["curves"]["voltage"]
    assert curve["x"] == sorted(curve["x"])
    # Without reactive power V = cos d and P = V sin d / X, so V is 0.98 at this loading. It is
    # held until (V^2 - V cos d) / X is 0.5.
    taken = 10.0 * 0.98 * (1.0 - 0.98**2) ** 0.5 - 0.8
    cosine = (0.98**2 - 0.05) / 0.98
    given = 10.0 * 0.98 * (1.0 - cosine**2) ** 0.5 - 0.8
    seen = {"above": 0, "held": 0, "below": 0}
    for loading, value in zip(curve["x"], curve["lines"]["bus:2"], strict=True):
        if loading < taken:
            seen["above"] += 1
            assert value > 0.98
        elif loading < given:
            seen["held"] += 1
            assert value == pytest.approx(0.98, abs=1e-6)
        else:
            seen["below"] += 1
            assert value < 0.98
    assert all(seen.values()), seen


@pytest.fixture(scope="module")
def ieee14_exchange(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    return make_exchange(tmp_path_factory.mktemp("veragrid_cpf_ieee14"),
                         "ieee14/ieee14.raw", "ieee14/ieee14.dyr")


def test_ieee14_base_voltages_match_an_independent_power_flow(
    ieee14_exchange: dict[str, Any],
) -> None:
    answer = _run(ieee14_exchange, {"enforce_q_limits": True})
    assert answer["converged"] is True
    without = _run(ieee14_exchange, {"enforce_q_limits": False})
    assert 0.0 < answer["summary"]["max_loading"] < without["summary"]["max_loading"]

    state = veragrid_runtime().make_state(None, "check", None)
    state.load_exchange(ieee14_exchange)
    grid, keys = state.fresh_grid()
    import VeraGridEngine as vg

    solved = vg.power_flow(grid, vg.PowerFlowOptions(control_q=True, tolerance=1e-10))
    assert solved.converged
    rows = {row["key"]: row for row in answer["tables"]["buses"]}
    # This is a separate solve, not a value produced by the CPF wrapper; identical options
    # make 1e-8 pu an appropriate numerical tolerance.
    for i, bus in enumerate(grid.buses):
        key = next(key for key, device in keys.buses.items() if device is bus)
        assert rows[key]["v_base_pu"] == pytest.approx(abs(complex(solved.voltage[i])), abs=1e-8)
    base_load = sum(load.p_mw or 0.0 for load in validate_case_document(
        ieee14_exchange["document"]).loads if load.in_service)
    assert answer["summary"]["load_margin_mw"] == pytest.approx(
        answer["summary"]["max_loading"] * base_load, rel=1e-12)


def test_unknown_option_is_refused(tmp_path: Path) -> None:
    state = veragrid_runtime().make_state(None, "test", None)
    state.load_exchange(_two_bus_exchange(tmp_path))
    with pytest.raises(ElementValidationError, match="no option 'unknown'"):
        run_routine("veragrid", state, {"routine": "cpf", "options": {"unknown": 1}})


@pytest.mark.parametrize("seed", [0, 1, 4, 5, 8])
def test_the_nose_is_the_one_andes_finds(seed: int, tmp_path: Path) -> None:
    """Systems with parts apart, a bus out of service, loads that follow the voltage and, in the
    first, angles past 180 degrees from the reference."""
    document = whole_system(seed)
    told = answers(states(document, tmp_path), "cpf", {})
    summaries = [told[engine]["summary"] for engine in ("andes", "veragrid")]
    assert all(summary["nose_found"] for summary in summaries)
    for name in ("max_loading", "load_margin_mw"):
        assert summaries[0][name] == pytest.approx(summaries[1][name], rel=1e-4)
    off = {bus.key for bus in document.buses if not bus.in_service}
    for answer in told.values():
        lines = answer["curves"]["voltage"]["lines"]
        assert {key for key, line in lines.items() if line[0] is None} == off


def test_parts_apart_rise_by_one_factor_to_the_nearest_nose(tmp_path: Path) -> None:
    """The second part has its nose at 0.5 pu over 0.2 pu of load, a factor of 1.5 further on,
    before the first, and its curve is the one that ends."""
    exchange = _two_bus_exchange(tmp_path)
    document = exchange["document"]
    document["buses"] += [
        {"key": "bus:8", "number": 8, "vn_kv": 100.0, "type": "ref", "v_pu": 1.0},
        {"key": "bus:9", "number": 9, "vn_kv": 100.0, "type": "pq", "v_pu": 1.0},
    ]
    document["lines"].append({"key": "branch:8-9-1", "from": 8, "to": 9, "ckt": "1", "r_pu": 0.0,
                              "x_pu": 1.0, "b_pu": 0.0})  # fmt: skip
    document["generators"].append({"key": "gen:8-1", "bus": 8, "id": "1", "p_mw": 20.0,
                                   "q_mvar": 0.0, "v_set_pu": 1.0})  # fmt: skip
    document["loads"].append({"key": "load:9-1", "bus": 9, "id": "1", "p_mw": 20.0, "q_mvar": 0.0})
    answer = _run(exchange)
    assert answer["summary"]["max_loading"] == pytest.approx(1.5, abs=1e-3)
    rows = {row["key"]: row["v_pu"] for row in answer["tables"]["buses"]}
    assert rows["bus:9"] == pytest.approx(2**-0.5, abs=0.02)
    # The first part at the same factor: 2.5 pu of load less 0.2 pu given beside it.
    assert rows["bus:2"] == pytest.approx(((1.0 + (1.0 - 0.04 * 2.3**2) ** 0.5) / 2.0) ** 0.5, abs=1e-4)
    assert any("2 parts" in note and "bus:8" in note for note in answer["notes"])


def test_nothing_to_raise_is_said(tmp_path: Path) -> None:
    exchange = _two_bus_exchange(tmp_path)
    exchange["document"]["loads"][0]["bus"] = 1
    with pytest.raises(ElementValidationError, match="nothing to raise"):
        _run(exchange)
