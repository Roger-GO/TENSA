"""Tests of the Sienna power-flow series study without starting Julia."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tensa.core.disturbance import FaultSpec
from tensa.core.errors import ElementValidationError, EngineUnavailableError
from tensa.engines.keys import KeyBook, KeyEntry
from tensa.engines.routines import run_routine


def _entry(key: str, kind: str, **params: Any) -> Any:
    return SimpleNamespace(key=key, kind=kind, params=params)


class _Bridge:
    """Apply the neutral edits to the stand-in system's scale."""

    def __init__(self, state: _State) -> None:
        self.state = state

    def apply_edits(self, session: Any, edits_json: str) -> dict[str, Any]:
        del session
        edits = json.loads(edits_json)
        self.state.edits.append(edits)
        for edit in edits:
            if edit["key"] == "load:2-1" and edit["field"] == "p_mw":
                self.state.scale = float(edit["value"]) / 100.0
        return {"applied": edits, "refused": []}


class _State:
    """The SiennaState methods the study uses, with recorded result shapes."""

    def __init__(self, fail_at: float | None = None) -> None:
        self.scale = 1.0
        self.fail_at = fail_at
        self.copies = 0
        self.edits: list[list[dict[str, Any]]] = []
        self.book = KeyBook()
        for key, bucket, model, idx in (
            ("bus:1", "bus", "Bus", 1),
            ("bus:2", "bus", "Bus", 2),
            ("branch:1-2-1", "line", "Line", "1-2-i_1"),
            ("branch:1-2-2", "line", "Line", "1-2-i_2"),
            ("gen:1-1", "generator", "Slack", "generator-1-1"),
            ("gen:2-1", "generator", "PV", "generator-2-1"),
            ("gen:2-2", "generator", "PV", "generator-2-2"),
            ("load:2-1", "load", "PQ", "load2-1"),
        ):
            self.book.assign(KeyEntry(key, bucket, model, idx, "test"))
        self._bridge = _Bridge(self)

    def base_mva(self) -> float:
        return 100.0

    def study_copy(self) -> _State:
        self.copies += 1
        return self

    def topology(self) -> Any:
        return SimpleNamespace(
            base_mva=100.0,
            buses=[_entry("bus:1", "Bus"), _entry("bus:2", "Bus")],
            lines=[
                _entry("branch:1-2-1", "Line", rate_a=100.0, u=1),
                _entry("branch:1-2-2", "Line", rate_a=0.0, u=0),
            ],
            transformers=[],
            generators=[
                _entry("gen:1-1", "Slack", p0=0.8, u=1),
                _entry("gen:2-1", "PV", p0=0.2, u=1),
                _entry("gen:2-2", "PV", p0=0.0, u=1),
            ],
            loads=[_entry("load:2-1", "PQ", p0=1.0, q0=0.4, u=1)],
        )

    def keys(self) -> KeyBook:
        return self.book

    def _require_session(self) -> object:
        return object()

    def _require_bridge(self) -> _Bridge:
        return self._bridge

    def run_pflow(self) -> Any:
        if self.fail_at is not None and self.scale == self.fail_at:
            return SimpleNamespace(converged=False)
        scale = self.scale
        flow = SimpleNamespace(loss=2.0 * scale, p=100.0 * scale, loading_pct=100.0 * scale)
        return SimpleNamespace(
            converged=True,
            bus_voltages={1: 1.02, 2: 1.0 - 0.01 * scale},
            line_flows={"1-2-i_1": flow},
            keys={
                "bus": {"1": "bus:1", "2": "bus:2"},
                "line": {"1-2-i_1": "branch:1-2-1"},
            },
        )


def _run(state: _State, **options: Any) -> dict[str, Any]:
    given = {"load_profile": [1.0, 1.5], "step_min": 30.0, **options}
    return run_routine("sienna", state, {"routine": "pflow_series", "options": given})


def test_profile_arithmetic_and_generation_scaling() -> None:
    state = _State()
    answer = _run(state)

    # The recorded solve has loss 2*s MW, flow 100*s MW and lowest voltage
    # 1-0.01*s pu. Half-hour steps therefore lose (2 + 3)*0.5 = 2.5 MWh.
    assert answer["summary"] == {"steps": 2, "not_solved": 0, "energy_loss_mwh": 2.5}
    first, second = answer["tables"]["steps"]
    assert first == {
        "step": 0,
        "solved": True,
        "load_mw": 100.0,
        "loss_mw": 2.0,
        "v_min_pu": 0.99,
        "v_min_key": "bus:2",
        "max_loading_pct": 100.0,
        "max_loading_key": "branch:1-2-1",
    }
    assert second["load_mw"] == 150.0
    assert second["loss_mw"] == pytest.approx(3.0)
    assert second["v_min_pu"] == pytest.approx(0.985)
    assert answer["curves"]["voltage"] == {
        "x": [0.0, 0.5],
        "lines": {"bus:1": [1.02, 1.02], "bus:2": [0.99, 0.985]},
    }
    assert answer["curves"]["flow"]["lines"] == {
        "branch:1-2-1": [100.0, 150.0],
        "branch:1-2-2": [None, None],
    }
    second_step = state.edits[-1]
    assert {
        (edit["key"], edit["field"]): edit["value"]
        for edit in second_step
        if edit["key"] == "load:2-1"
    } == {("load:2-1", "p_mw"): 150.0, ("load:2-1", "q_mvar"): 60.0}
    generator_edits = [edit for edit in second_step if edit["key"].startswith("gen:")]
    assert [(edit["key"], edit["value"]) for edit in generator_edits] == [("gen:2-1", 30.0)]


def test_reference_alone_meets_change_when_generation_does_not_follow() -> None:
    state = _State()
    answer = _run(state, generation_follows=False)
    assert answer["converged"]
    assert all(not edit["key"].startswith("gen:") for step in state.edits for edit in step)


def test_unsolved_step_has_gaps_and_energy_only_from_solved_steps() -> None:
    answer = _run(_State(fail_at=1.5))
    assert answer["converged"]
    assert answer["status"] == "1 of 2 steps solved"
    assert answer["summary"]["not_solved"] == 1
    assert answer["summary"]["energy_loss_mwh"] == 1.0
    assert answer["tables"]["steps"][1]["loss_mw"] is None
    assert answer["curves"]["flow"]["lines"]["branch:1-2-1"] == [100.0, None]


def test_no_solved_step_is_a_failed_answer() -> None:
    answer = _run(_State(fail_at=1.0), load_profile=[1.0])
    assert not answer["converged"]
    assert answer["summary"] == {"steps": 1, "not_solved": 1, "energy_loss_mwh": None}
    assert answer["tables"]["steps"] == []


def test_profile_is_required_and_unknown_options_are_refused() -> None:
    with pytest.raises(ElementValidationError, match="needs load_profile"):
        run_routine("sienna", _State(), {"routine": "pflow_series", "options": {}})
    with pytest.raises(ElementValidationError, match="no option 'unknown'"):
        run_routine(
            "sienna",
            _State(),
            {"routine": "pflow_series", "options": {"load_profile": [1.0], "unknown": 1}},
        )


@pytest.mark.sienna
def test_ieee14_real_engine(tmp_path_factory: pytest.TempPathFactory) -> None:
    """Two half-hour steps on IEEE 14 through the real Julia engine."""
    from tensa.engines.sienna.state import SiennaState
    from tests._exchange import make_exchange

    folder = tmp_path_factory.mktemp("sienna-pflow-series")
    exchange = make_exchange(folder, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    state = SiennaState(workspace=str(folder), session_id="pflow-series", owner_pid=None)
    try:
        state.load_case(
            Path(exchange["raw"]),
            addfiles=[Path(exchange["dyr"])] if exchange["dyr"] else None,
            on_unsupported="drop",
        )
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
