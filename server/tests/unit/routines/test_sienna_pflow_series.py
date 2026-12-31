"""Tests of the Sienna power-flow series study without starting Julia."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tensa.core.disturbance import FaultSpec
from tensa.core.errors import ElementValidationError, EngineUnavailableError
from tensa.engines.case_doc import validate_case_document
from tensa.engines.routines import run_routine
from tensa.engines.sienna.state import SiennaState
from tests._sienna import StandInBridge, document_of, open_session


class _Bridge(StandInBridge):
    """A System whose voltages, losses and flow follow the power of its load.

    The load draws nine tenths of the power it is set to, as one that falls with the voltage.
    """

    def __init__(self, fail_at: float | None = None) -> None:
        super().__init__()
        self.fail_at = fail_at
        self.set_to = 100.0
        self.edits: list[list[dict[str, Any]]] = []

    def set_fields(self, session: Any, rows_json: str) -> dict[str, Any]:
        self.edits.append(json.loads(rows_json))
        for row in self.edits[-1]:
            if (row["key"], row["field"]) == ("load:2-1", "p_mw"):
                self.set_to = float(row["value"])
        return super().set_fields(session, rows_json)

    def pflow(self, session: Any, **options: Any) -> dict[str, Any]:
        answer = super().pflow(session, **options)
        scale = self.set_to / 100.0
        answer["converged"] = scale != self.fail_at
        answer["buses"][0]["v_pu"], answer["buses"][1]["v_pu"] = 1.02, 1.0 - 0.01 * scale
        answer["branches"][0].update(p_from_mw=100.0 * scale, p_to_mw=-98.0 * scale)
        answer["loads"][0]["p_mw"] = 90.0 * scale
        return answer


def _session(folder: Path, bridge: _Bridge) -> SiennaState:
    """Two circuits, one of them out of service, to a load beside two units."""
    case = document_of(
        "ref pv", [(1, 2), (1, 2)], [(1, {"p_mw": 80.0}), (2, {"p_mw": 20.0}), (2, {})],
        [(2, {"p_mw": 100.0, "q_mvar": 40.0})],
    )
    case["lines"][0]["rate_a_mva"], case["lines"][1]["in_service"] = 100.0, False
    return open_session(folder, case, bridge)


def _run(folder: Path, bridge: _Bridge, **options: Any) -> dict[str, Any]:
    given = {"load_profile": [1.0, 1.5], "step_min": 30.0, **options}
    state = _session(folder, bridge)
    return run_routine("sienna", state, {"routine": "pflow_series", "options": given})


def test_profile_arithmetic_and_generation_scaling(tmp_path: Path) -> None:
    bridge = _Bridge()
    answer = _run(tmp_path, bridge)

    # The recorded solve has loss 2*s MW, flow 100*s MW and lowest voltage
    # 1-0.01*s pu. Half-hour steps therefore lose (2 + 3)*0.5 = 2.5 MWh.
    assert answer["summary"] == {"steps": 2, "not_solved": 0, "energy_loss_mwh": pytest.approx(2.5)}
    first, second = answer["tables"]["steps"]
    # What the load draws in the solution, not the 100 MW it was set to.
    assert first == {
        "step": 0,
        "solved": True,
        "load_mw": 90.0,
        "loss_mw": pytest.approx(2.0),
        "v_min_pu": 0.99,
        "v_min_key": "bus:2",
        "max_loading_pct": 100.0,
        "max_loading_key": "branch:1-2-1",
    }
    assert second["load_mw"] == 135.0
    assert second["loss_mw"] == pytest.approx(3.0)
    assert second["v_min_pu"] == pytest.approx(0.985)
    assert answer["curves"]["voltage"] == {
        "x": [0.0, 0.5],
        "lines": {"bus:1": [1.02, 1.02], "bus:2": [0.99, 0.985]},
    }
    assert answer["curves"]["flow"]["lines"] == {
        "branch:1-2-1": [100.0, 150.0],
        "branch:1-2-2": [0.0, 0.0],
    }
    second_step = bridge.edits[-1]
    assert {
        (edit["key"], edit["field"]): edit["value"]
        for edit in second_step
        if edit["key"] == "load:2-1"
    } == {("load:2-1", "p_mw"): 150.0, ("load:2-1", "q_mvar"): 60.0}
    generator_edits = [edit for edit in second_step if edit["key"].startswith("gen:")]
    assert [(edit["key"], edit["value"]) for edit in generator_edits] == [("gen:2-1", 30.0)]


def test_reference_alone_meets_change_when_generation_does_not_follow(tmp_path: Path) -> None:
    bridge = _Bridge()
    answer = _run(tmp_path, bridge, generation_follows=False)
    assert answer["converged"]
    assert all(not edit["key"].startswith("gen:") for step in bridge.edits for edit in step)


def test_unsolved_step_has_gaps_and_energy_only_from_solved_steps(tmp_path: Path) -> None:
    answer = _run(tmp_path, _Bridge(fail_at=1.5))
    assert answer["converged"]
    assert answer["status"] == "1 of 2 steps solved"
    assert answer["summary"]["not_solved"] == 1
    assert answer["summary"]["energy_loss_mwh"] == pytest.approx(1.0)
    # A step without a solution has the load it was asked for.
    assert answer["tables"]["steps"][1]["load_mw"] == 150.0
    assert answer["tables"]["steps"][1]["loss_mw"] is None
    assert answer["curves"]["flow"]["lines"]["branch:1-2-1"] == [100.0, None]


def test_no_solved_step_is_a_failed_answer(tmp_path: Path) -> None:
    answer = _run(tmp_path, _Bridge(fail_at=1.0), load_profile=[1.0])
    assert not answer["converged"]
    assert answer["summary"] == {"steps": 1, "not_solved": 1, "energy_loss_mwh": None}
    assert answer["tables"]["steps"] == []


def test_profile_is_required_and_unknown_options_are_refused(tmp_path: Path) -> None:
    state = _session(tmp_path, _Bridge())
    with pytest.raises(ElementValidationError, match="needs load_profile"):
        run_routine("sienna", state, {"routine": "pflow_series", "options": {}})
    with pytest.raises(ElementValidationError, match="no option 'unknown'"):
        run_routine(
            "sienna",
            state,
            {"routine": "pflow_series", "options": {"load_profile": [1.0], "unknown": 1}},
        )


@pytest.mark.sienna
def test_ieee14_real_engine(tmp_path_factory: pytest.TempPathFactory) -> None:
    """Two half-hour steps on IEEE 14 through the real Julia engine."""
    from tests._exchange import make_exchange

    folder = tmp_path_factory.mktemp("sienna-pflow-series")
    exchange = make_exchange(folder, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    state = SiennaState(workspace=str(folder), session_id="pflow-series", owner_pid=None)
    try:
        state.load_document(validate_case_document(exchange["document"]), "drop")
    except EngineUnavailableError as exc:
        pytest.skip(str(exc))
    state.run_pflow()
    before = state.operating_point()
    state.add_disturbance(FaultSpec(bus_idx=2, tf=1.0, tc=1.1))
    scheduled = [spec.model_dump() for spec in state.list_disturbances()]
    answer = run_routine(
        "sienna",
        state,
        {
            "routine": "pflow_series",
            "options": {"load_profile": [1.0, 1.05], "step_min": 30.0},
        },
    )
    # The study worked on a copy: the session's own power flow and its scheduled
    # fault are the ones it had.
    assert state.operating_point().bus_voltages == before.bus_voltages
    assert state.operating_point().converged
    assert [spec.model_dump() for spec in state.list_disturbances()] == scheduled
    assert answer["converged"]
    assert answer["summary"]["steps"] == 2
    assert answer["summary"]["not_solved"] == 0
    # Independent arithmetic on the step losses; exact equality is appropriate
    # because both sides use the same half-hour factor and IEEE binary addition.
    assert answer["summary"]["energy_loss_mwh"] == sum(
        row["loss_mw"] * 0.5 for row in answer["tables"]["steps"]
    )
    assert answer["curves"]["voltage"]["x"] == [0.0, 0.5]
    assert answer["curves"]["flow"]["lines"]


@pytest.mark.sienna
def test_loads_that_fall_with_the_voltage_do_so_at_every_step(tmp_path: Path) -> None:
    """A system with loads of every kind, held to the same steps solved by pandapower."""
    from tests._exchange import document_exchange, loaded_state
    from tests._whole import whole_system

    document = whole_system(3)
    assert any(load.zip is not None for load in document.loads)
    exchange = document_exchange(tmp_path, document.model_dump(mode="json", by_alias=True))
    state = SiennaState(workspace=str(tmp_path), session_id="zip-series", owner_pid=None)
    try:
        state.load_document(validate_case_document(exchange["document"]), "drop")
    except EngineUnavailableError as exc:
        pytest.skip(str(exc))
    request = {"routine": "pflow_series", "options": {"load_profile": [0.6, 0.8, 1.0, 0.9]}}
    ours = run_routine("sienna", state, request)
    theirs = run_routine("pandapower", loaded_state("pandapower", exchange), request)
    rows = zip(ours["tables"]["steps"], theirs["tables"]["steps"], strict=True)
    for mine, other in rows:
        assert mine["solved"] and other["solved"]
        assert mine["load_mw"] == pytest.approx(other["load_mw"], abs=1e-3)
        assert mine["loss_mw"] == pytest.approx(other["loss_mw"], abs=1e-3)
        assert mine["v_min_pu"] == pytest.approx(other["v_min_pu"], abs=1e-6)
