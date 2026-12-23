"""Every advertised VeraGrid power-flow method, checked against independent answers."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.analyses import ENGINE_OPTIONS
from tensa.engines.case_doc import validate_case_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.veragrid.runtime import veragrid_runtime
from tests._awkward import opened
from tests._exchange import exchange_of, make_exchange


def _dispatch(state: Any, op: str, args: dict[str, Any] | None = None) -> Any:
    return veragrid_runtime().dispatch(state, op, args or {}, None, None, None)


def _loaded(exchange: dict[str, Any]) -> Any:
    state = veragrid_runtime().make_state(None, "test", None)
    _dispatch(state, "load_exchange", exchange)
    return state


def _methods() -> tuple[str, ...]:
    option = ENGINE_OPTIONS[("veragrid", "pflow")][0]
    assert option.choices is not None
    return tuple(option.choices)


@pytest.fixture(scope="module")
def ieee14(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    folder = tmp_path_factory.mktemp("veragrid-methods")
    exchange = make_exchange(folder, "ieee14/ieee14.raw")
    state = _loaded(exchange)
    answers = {
        method: _dispatch(
            state,
            "run_pflow",
            {"method": method, "tolerance": 1e-10, "max_iterations": 1000},
        )
        for method in _methods()
    }
    return {"state": state, "answers": answers}


@pytest.mark.parametrize("method", [name for name in _methods() if name != "linear_ac"])
@pytest.mark.parametrize("limits", [False, True])
def test_every_method_finds_the_solution_newton_finds(
    ieee14: dict[str, Any], method: str, limits: bool
) -> None:
    options = {"tolerance": 1e-10, "max_iterations": 1000, "enforce_q_limits": limits}
    newton = _dispatch(ieee14["state"], "run_pflow", {**options, "method": "newton"})
    answer = _dispatch(ieee14["state"], "run_pflow", {**options, "method": method})
    assert newton["converged"] and answer["converged"], answer.get("message")
    for key, voltage in newton["bus_voltages"].items():
        assert answer["bus_voltages"][key] == pytest.approx(voltage, abs=1e-5), key
        assert answer["bus_angles"][key] == pytest.approx(newton["bus_angles"][key], abs=1e-5), key


def test_the_linear_method_says_what_it_is(ieee14: dict[str, Any]) -> None:
    answer = ieee14["answers"]["linear_ac"]
    newton = ieee14["answers"]["newton"]
    assert any("approximation" in note for note in answer["notes"])
    apart = [abs(answer["bus_voltages"][k] - v) for k, v in newton["bus_voltages"].items()]
    assert 1e-4 < max(apart) < 0.1


def test_iteration_record_shows_gauss_seidel_ran(ieee14: dict[str, Any]) -> None:
    """Gauss-Seidel needs many more iterations than Newton on this mesh."""
    answers = ieee14["answers"]
    assert answers["gauss_seidel"]["iterations"] > answers["newton"]["iterations"]


def _radial_exchange(folder: Path) -> dict[str, Any]:
    document = validate_case_document(
        {
            "tensa_case": 1,
            "name": "radial_two_bus",
            "base_mva": 100.0,
            "freq_hz": 60.0,
            "buses": [
                {"key": "bus:1", "number": 1, "vn_kv": 110.0, "type": "ref", "v_pu": 1.0},
                {"key": "bus:2", "number": 2, "vn_kv": 110.0, "type": "pq", "v_pu": 1.0},
            ],
            "lines": [
                {
                    "key": "branch:1-2-1",
                    "from": 1,
                    "to": 2,
                    "ckt": "1",
                    "r_pu": 0.0,
                    "x_pu": 0.1,
                    "b_pu": 0.0,
                }
            ],
            "generators": [
                {
                    "key": "gen:1-1",
                    "bus": 1,
                    "id": "1",
                    "p_mw": 50.0,
                    "v_set_pu": 1.0,
                }
            ],
            "loads": [
                {"key": "load:2-1", "bus": 2, "id": "1", "p_mw": 50.0, "q_mvar": 10.0}
            ],
        }
    )
    write_raw_document(document, folder / "radial.raw")
    return {
        "document": document.model_dump(mode="json", by_alias=True),
        "raw": str(folder / "radial.raw"),
        "dyr": None,
        "matpower": None,
        "native": None,
        "fingerprint": "test",
        "notes": [],
    }


def test_gauss_seidel_matches_hand_solved_radial_case(tmp_path: Path) -> None:
    """Solve V2 from S2 = 0.5 + j0.1 pu behind j0.1 pu, without solver arithmetic."""
    answer = _dispatch(
        _loaded(_radial_exchange(tmp_path)),
        "run_pflow",
        {"method": "gauss_seidel", "tolerance": 1e-12, "max_iterations": 10000},
    )
    assert answer["converged"]
    # With V2 = x + jy, the receiving-end equations give y = -0.05 and
    # x - (x*x + y*y) = 0.01. The high-voltage root is the physical one.
    x = (1.0 + math.sqrt(0.95)) / 2.0
    expected_voltage = math.sqrt(x * x + 0.05 * 0.05)
    expected_angle = math.atan2(-0.05, x)
    assert answer["bus_voltages"]["bus:2"] == pytest.approx(expected_voltage, abs=1e-9)
    assert answer["bus_angles"]["bus:2"] == pytest.approx(expected_angle, abs=1e-9)


def test_unknown_method_is_refused(ieee14: dict[str, Any]) -> None:
    with pytest.raises(ElementValidationError, match="unknown VeraGrid power-flow method"):
        _dispatch(ieee14["state"], "run_pflow", {"method": "not-a-solver"})


def test_method_without_reactive_limits_is_refused(ieee14: dict[str, Any]) -> None:
    with pytest.raises(ElementValidationError, match="linear AC.*enforce_q_limits"):
        _dispatch(
            ieee14["state"],
            "run_pflow",
            {"method": "linear_ac", "enforce_q_limits": True},
        )


@pytest.mark.parametrize("op", ["run_pflow", "run_dcpf"])
def test_a_reference_bus_whose_unit_is_off_supplies_nothing(tmp_path: Path, op: str) -> None:
    def off(system: Any) -> None:
        system.Slack.u.v[0] = 0

    exchange = exchange_of(opened(tmp_path, change=off), tmp_path)
    document = validate_case_document(exchange["document"])
    reference = next(bus for bus in document.buses if bus.type == "ref")
    state = _loaded(exchange)
    answer = _dispatch(state, op)
    assert answer["converged"]
    assert answer["generator_outputs"][f"gen:{reference.number}-1"]["p"] == 0.0
    # What leaves the bus is what its loads and shunts would give, which is nothing here.
    leaving = sum(
        flow["p"] if flow["from_idx"] == str(reference.number) else flow["p_to"]
        for flow in answer["line_flows"].values()
        if str(reference.number) in (flow["from_idx"], flow["to_idx"])
    )
    assert leaving == pytest.approx(0.0, abs=1e-4)
    if op == "run_pflow":
        assert any("no reference bus with a unit in service" in note for note in answer["notes"])
