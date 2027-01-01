"""What shunts and loads that follow the voltage draw in VeraGrid's DC studies: as much as at 1 pu."""

from __future__ import annotations

from typing import Any

import pytest

from tensa.engines.routines import run_routine
from tests._alike import RUNTIMES
from tests._engines import need
from tests._whole import whole_system

need("veragrid")


def _unit(bus: int, most: float, cost: list[float], area: float) -> dict[str, Any]:
    return {
        "key": f"gen:{bus}-1", "bus": bus, "id": "1", "p_mw": area, "q_mvar": 0.0, "v_set_pu": 1.0,
        "q_min_mvar": -90.0, "q_max_mvar": 90.0,
        "op": {"p_min_mw": 0.0, "p_max_mw": most, "cost": {"kind": "polynomial", "coefficients": cost}},
    }  # fmt: skip


def _state(engine: str = "veragrid", document: dict[str, Any] | None = None) -> Any:
    """Two areas of one bus each. At 1 pu the second draws 40 MW at constant power, 20 MW that
    follow the voltage and 10 MW in a shunt."""
    document = document or {
        "tensa_case": 1, "name": "draw", "base_mva": 50.0, "freq_hz": 60.0,
        "buses": [
            {"key": "bus:1", "number": 1, "vn_kv": 110.0, "type": "ref", "v_pu": 1.0, "area": 1},
            {"key": "bus:2", "number": 2, "vn_kv": 110.0, "type": "pv", "v_pu": 1.0, "area": 2},
        ],
        "lines": [{"key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1", "r_pu": 0.0, "x_pu": 0.1,
                   "rate_a_mva": 60.0}],
        "generators": [_unit(1, 100.0, [0.05, 10.0, 0.0], 30.0), _unit(2, 100.0, [0.1, 11.0, 0.0], 40.0)],
        "loads": [
            {"key": "load:2-1", "bus": 2, "id": "1", "p_mw": 40.0, "q_mvar": 5.0},
            {"key": "load:2-2", "bus": 2, "id": "2", "p_mw": 20.0, "q_mvar": 5.0,
             "zip": {"p": [0.5, 0.3, 0.2], "q": [0.5, 0.3, 0.2]}},
        ],
        "shunts": [{"key": "shunt:2-1", "bus": 2, "id": "1", "g_mw": 10.0, "b_mvar": 7.0}],
    }  # fmt: skip
    runtime = RUNTIMES[engine]()
    state = runtime.make_state(None, None, None)
    runtime.dispatch(state, "load_exchange", {"document": document}, None, None, None)
    return state


def _op(state: Any, op: str, engine: str = "veragrid", **args: Any) -> dict[str, Any]:
    answer: dict[str, Any] = RUNTIMES[engine]().dispatch(state, op, args, None, None, None)
    return answer


def test_a_dc_power_flow_by_hand_leaves_the_ac_one_as_it_was() -> None:
    state = _state()
    before = _op(state, "run_pflow")
    answer = _op(state, "run_dcpf")
    # 70 MW drawn and 40 MW given at the second bus.
    assert answer["line_flows"]["branch:1-2-1"]["p"] == pytest.approx(30.0, abs=1e-9)
    assert answer["generator_outputs"]["gen:1-1"]["p"] == pytest.approx(30.0, abs=1e-9)
    assert answer["summary"]["shunt_p"] == 10.0
    assert answer["summary"]["load_p"] == pytest.approx(60.0)
    after = _op(state, "run_pflow")
    assert after["line_flows"] == before["line_flows"]
    assert not any("shunts draw" in note for note in state.notes)


@pytest.mark.parametrize(
    ("routine", "options"),
    [
        ("opf_series", {}),
        ("opf_series", {"ramps": True}),
        ("uc", {"network_model": "dc"}),
        ("uc", {"network_model": "copper_plate"}),
    ],
)
def test_a_shunt_draws_the_same_at_every_step(routine: str, options: dict[str, Any]) -> None:
    """The loads follow the profile, and the 10 MW of the shunt do not."""
    answer = run_routine(
        "veragrid", _state(), {"routine": routine, "options": {"load_profile": [0.5, 1.0], **options}}
    )
    lines = answer["curves"]["dispatch"]["lines"].values()
    assert [sum(line[step] for line in lines) for step in (0, 1)] == pytest.approx([40.0, 70.0], abs=1e-4)


def test_the_stages_of_a_storage_study_have_the_shunt() -> None:
    options = {
        "load_profile": [0.5, 1.0],
        "storage": [{"name": "store", "bus": "bus:2", "p_max_mw": 1.0, "energy_mwh": 0.001,
                     "efficiency_pct": 100.0, "start_pct": 0.0}],
    }  # fmt: skip
    answer = run_routine("veragrid", _state(), {"routine": "sddp", "options": options})
    lines = answer["curves"]["dispatch"]["lines"]
    given = [sum(line[step] for key, line in lines.items() if key.startswith("gen:")) for step in (0, 1)]
    assert given == pytest.approx([40.0, 70.0], abs=0.01)


def test_the_least_cost_of_the_curves_themselves() -> None:
    """Equal marginal costs: 0.1 a + 10 = 0.2 (70 - a) + 11 gives a = 50 MW at 15 $/MWh."""
    answer = _op(_state(), "run_opf", network_model="dc")
    given = {row["key"]: row["p_mw"] for row in answer["generators"]}
    assert given == {
        "gen:1-1": pytest.approx(50.0, abs=1e-3), "gen:2-1": pytest.approx(20.0, abs=1e-3),
    }  # fmt: skip
    assert [row["price_usd_mwh"] for row in answer["buses"]] == pytest.approx([15.0, 15.0], abs=1e-3)
    assert answer["objective_usd_h"] == pytest.approx(125.0 + 500.0 + 40.0 + 220.0, rel=1e-7)


def test_loads_beyond_the_units_are_no_solution() -> None:
    held = _state()
    answer = run_routine(
        "veragrid", held, {"routine": "opf_series", "options": {"load_profile": [1.0, 3.2]}}
    )
    # 3.2 times 60 MW and the shunt are 202 MW, of which 100 come from the unit there and 60 through the line.
    assert [row["solved"] for row in answer["tables"]["steps"]] == [True, False]
    assert any(
        note == "Step 1 has no solution within the limits: 42 MW of load cannot be served."
        for note in answer["notes"]
    )


def test_a_transfer_begins_with_what_the_shunt_draws() -> None:
    options = {"from_area": 1, "to_area": 2}
    answer = run_routine(
        "veragrid", _state(), {"routine": "optimal_transfer_capacity", "options": options}
    )
    assert any("the exchange is 30 MW" in note for note in answer["notes"])
    assert sum(row["p_mw"] for row in answer["tables"]["generators"]) == pytest.approx(70.0)


@pytest.mark.parametrize("seed", [1, 3, 6])
def test_dc_answers_are_those_of_pandapower(seed: int) -> None:
    """Every branch flow and unit of the DC power flow, and the dispatch of least cost."""
    document = whole_system(seed).model_dump(mode="json", by_alias=True)
    states = {engine: _state(engine, document) for engine in RUNTIMES}
    flows = {engine: _op(held, "run_dcpf", engine) for engine, held in states.items()}
    for table in ("line_flows", "generator_outputs"):
        one, other = (flows[engine][table] for engine in ("pandapower", "veragrid"))
        assert {key: row["p"] for key, row in one.items()} == pytest.approx(
            {key: row["p"] for key, row in other.items()}, abs=1e-8
        )
    best = {engine: _op(held, "run_opf", engine, network_model="dc") for engine, held in states.items()}
    one, other = best["pandapower"], best["veragrid"]
    assert one["objective_usd_h"] == pytest.approx(other["objective_usd_h"], rel=1e-6)
    assert [row["p_mw"] for row in one["generators"]] == pytest.approx(
        [row["p_mw"] for row in other["generators"]], abs=1e-3
    )
