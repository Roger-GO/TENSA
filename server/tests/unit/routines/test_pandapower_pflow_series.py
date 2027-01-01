"""Tests of pandapower's power flow over a load profile."""

from __future__ import annotations

import copy
import math
from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import validate_case_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.pandapower.runtime import pandapower_runtime
from tensa.engines.routines import run_routine
from tests._engines import need
from tests._exchange import make_exchange

need("pandapower")


def _small_document() -> dict[str, Any]:
    return {
        "tensa_case": 1,
        "name": "two_bus",
        "base_mva": 100.0,
        "freq_hz": 60.0,
        "buses": [
            {"key": "bus:1", "number": 1, "vn_kv": 110.0, "type": "ref"},
            {"key": "bus:2", "number": 2, "vn_kv": 110.0, "type": "pq"},
        ],
        "lines": [
            {"key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1",
             "r_pu": 0.01, "x_pu": 0.0, "b_pu": 0.0, "rate_a_mva": 200.0}
        ],
        "generators": [
            {"key": "gen:1-1", "bus": 1, "id": "1", "p_mw": 0.0, "q_mvar": 0.0,
             "v_set_pu": 1.0}
        ],
        "loads": [
            {"key": "load:2-1", "bus": 2, "id": "1", "p_mw": 100.0, "q_mvar": 0.0}
        ],
    }


def _state(tmp_path: Path, data: dict[str, Any]) -> Any:
    document = validate_case_document(data)
    write_raw_document(document, tmp_path / "case.raw")
    runtime = pandapower_runtime()
    state = runtime.make_state(None, "test", None)
    runtime.dispatch(
        state,
        "load_exchange",
        {"document": document.model_dump(mode="json", by_alias=True)},
        None,
        None,
        None,
    )
    return state


def _run(state: Any, profile: list[float], **options: Any) -> dict[str, Any]:
    return run_routine(
        "pandapower", state, {"routine": "pflow_series", "options": {"load_profile": profile, **options}}
    )


def test_two_bus_answer_worked_out_by_hand(tmp_path: Path) -> None:
    state = _state(tmp_path, _small_document())
    answer = _run(state, [1.0, 2.0], step_min=30.0, generation_follows=False)

    # With X=B=Q=0, the two bus voltages have the same angle. Writing P in pu,
    # P=(V-V^2)/R, hence V=(1+sqrt(1-4RP))/2 and loss=R(P/V)^2*100 MW.
    expected = []
    for p_mw in (100.0, 200.0):
        voltage = (1.0 + math.sqrt(1.0 - 4.0 * 0.01 * p_mw / 100.0)) / 2.0
        loss = 0.01 * (p_mw / 100.0 / voltage) ** 2 * 100.0
        expected.append((voltage, loss))
    rows = answer["tables"]["steps"]
    for row, (voltage, loss), p_mw in zip(rows, expected, (100.0, 200.0), strict=True):
        # Newton's residual is far below 1e-6, so this tolerance tests the equations,
        # not a rounded copy of the module's output.
        assert row["v_min_pu"] == pytest.approx(voltage, abs=1e-6)
        assert row["v_min_key"] == "bus:2"
        assert row["loss_mw"] == pytest.approx(loss, abs=1e-6)
        assert row["load_mw"] == pytest.approx(p_mw, abs=1e-9)
        assert answer["curves"]["flow"]["lines"]["branch:1-2-1"][row["step"]] == pytest.approx(
            p_mw + loss, abs=1e-6
        )
    assert answer["summary"]["energy_loss_mwh"] == pytest.approx(
        0.5 * sum(loss for _, loss in expected), abs=1e-6
    )
    assert answer["curves"]["voltage"]["x"] == [0.0, 0.5]


def test_islands_outage_two_units_and_unrated_branches(tmp_path: Path) -> None:
    data = _small_document()
    data["buses"] += [
        {"key": "bus:3", "number": 3, "vn_kv": 110.0, "type": "ref"},
        {"key": "bus:4", "number": 4, "vn_kv": 110.0, "type": "pq"},
    ]
    data["lines"] = [
        {"key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1",
         "r_pu": 0.01, "x_pu": 0.1, "b_pu": 0.0, "rate_a_mva": None},
        {"key": "branch:1-2-2", "from": 1, "to": 2, "ckt": "2", "in_service": False,
         "r_pu": 0.01, "x_pu": 0.1, "b_pu": 0.0, "rate_a_mva": 100.0},
        {"key": "branch:3-4-1", "from": 3, "to": 4, "ckt": "1",
         "r_pu": 0.01, "x_pu": 0.1, "b_pu": 0.0, "rate_a_mva": 0.0},
    ]
    data["generators"] += [
        {"key": "gen:1-2", "bus": 1, "id": "2", "p_mw": 10.0, "q_mvar": 0.0},
        {"key": "gen:3-1", "bus": 3, "id": "1", "p_mw": 0.0, "q_mvar": 0.0,
         "v_set_pu": 1.0},
    ]
    data["loads"] += [
        {"key": "load:4-1", "bus": 4, "id": "1", "p_mw": 20.0, "q_mvar": 5.0}
    ]
    state = _state(tmp_path, data)
    answer = _run(state, [1.0, 1.5])

    assert answer["summary"]["not_solved"] == 0
    assert all(row["max_loading_pct"] is None for row in answer["tables"]["steps"])
    assert all(row["max_loading_key"] is None for row in answer["tables"]["steps"])
    assert answer["curves"]["flow"]["lines"]["branch:1-2-2"] == [0.0, 0.0]
    assert all(value is not None for value in answer["curves"]["voltage"]["lines"]["bus:4"])
    # The study works on a copy, including when it scales the second step.
    assert state.require_built().net.load.p_mw.tolist() == [100.0, 20.0]


@pytest.fixture(scope="module")
def ieee14_state(tmp_path_factory: pytest.TempPathFactory) -> Any:
    folder = tmp_path_factory.mktemp("pflow_series_ieee14")
    exchange = make_exchange(folder, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    runtime = pandapower_runtime()
    state = runtime.make_state(None, "test", None)
    runtime.dispatch(state, "load_exchange", {"document": exchange["document"]}, None, None, None)
    return state


def test_ieee14_against_a_separate_solve(ieee14_state: Any) -> None:
    answer = _run(ieee14_state, [1.0, 1.05])
    assert answer["summary"]["steps"] == 2
    assert answer["summary"]["not_solved"] == 0

    import pandapower as pp

    built = ieee14_state.require_built()
    net = copy.deepcopy(built.net)
    for index in net.load.index:
        net.load.at[index, "p_mw"] *= 1.05
        net.load.at[index, "q_mvar"] *= 1.05
    for row in built.generators:
        if not row.is_ref and row.in_service and row.p_mw > 0.0 and row.table in ("gen", "sgen"):
            getattr(net, row.table).at[row.index, "p_mw"] = row.p_mw * 1.05
    pp.runpp(net, calculate_voltage_angles=True, trafo_model="pi", numba=False)
    expected_loss = 0.0
    for row in built.branches:
        if not row.in_service:
            continue
        if row.table == "line":
            expected_loss += float(net.res_line.at[row.index, "p_from_mw"])
            expected_loss += float(net.res_line.at[row.index, "p_to_mw"])
        else:
            expected_loss += float(net.res_trafo.at[row.index, "p_hv_mw"])
            expected_loss += float(net.res_trafo.at[row.index, "p_lv_mw"])
    # This is an independent runpp solve of the same scaled case; 1e-6 MW allows
    # only floating-point summation order to differ.
    assert answer["tables"]["steps"][1]["loss_mw"] == pytest.approx(expected_loss, abs=1e-6)
    assert answer["curves"]["voltage"]["x"] == [0.0, 1.0]
    assert len(answer["curves"]["voltage"]["lines"]) == len(built.buses)


def test_a_failed_step_has_nulls_and_the_series_continues(tmp_path: Path) -> None:
    answer = _run(_state(tmp_path, _small_document()), [1.0, 1.0e6])
    assert answer["converged"] is True
    assert answer["summary"]["not_solved"] == 1
    failed = answer["tables"]["steps"][1]
    assert failed["solved"] is False
    assert failed["loss_mw"] is None
    assert failed["v_min_pu"] is None
    assert answer["curves"]["voltage"]["lines"]["bus:2"][1] is None


def test_no_solved_step_is_a_nonconverged_answer(tmp_path: Path) -> None:
    answer = _run(_state(tmp_path, _small_document()), [1.0e9])
    assert answer["converged"] is False
    assert answer["summary"]["not_solved"] == 1
    assert answer["tables"]["steps"] == []


def test_missing_profile_is_refused(tmp_path: Path) -> None:
    state = _state(tmp_path, _small_document())
    with pytest.raises(ElementValidationError, match="needs load_profile"):
        run_routine("pandapower", state, {"routine": "pflow_series", "options": {}})


def test_network_without_a_reference_is_refused(tmp_path: Path) -> None:
    data = _small_document()
    data["buses"][0]["type"] = "pv"
    state = _state(tmp_path, data)
    with pytest.raises(ElementValidationError, match="reference generator"):
        _run(state, [1.0])
