"""Tests of the Sienna unit-commitment routine with recorded engine results."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tensa.engines.case_doc import CaseDocument, validate_case_document
from tensa.engines.routines import run_routine


class StandInState:
    """The one state method the study calls, with Sienna's own signature."""

    def __init__(self, result: Any) -> None:
        self.result = result
        self.calls: list[dict[str, Any]] = []

    def run_uc(
        self,
        network_model: Any,
        horizon_h: Any,
        resolution_min: Any,
        series: Any,
        overrides: Any = None,
    ) -> Any:
        self.calls.append(
            {
                "network_model": network_model,
                "horizon_h": horizon_h,
                "resolution_min": resolution_min,
                "series": series,
                "overrides": overrides,
            }
        )
        return self.result


def _document(*, cost: bool = True, limits: bool = True) -> CaseDocument:
    """Two units on one bus and one out of service, with no network constraint."""
    generators: list[dict[str, Any]] = []
    for key, ident, marginal in (("gen:7-1", "1", 10.0), ("gen:7-2", "2", 25.0)):
        generators.append(
            {
                "key": key,
                "bus": 7,
                "id": ident,
                "p_mw": 0.0,
                "op": {
                    "p_min_mw": 0.0,
                    "p_max_mw": 100.0 if limits else None,
                    "cost": {"kind": "polynomial", "coefficients": [0.0, marginal]}
                    if cost
                    else None,
                },
            }
        )
    generators.append({"key": "gen:7-3", "bus": 7, "id": "3", "in_service": False})
    return validate_case_document(
        {
            "name": "two-unit",
            "base_mva": 100.0,
            "buses": [{"key": "bus:7", "number": 7, "type": "ref"}],
            "generators": generators,
            "loads": [{"key": "load:7-1", "bus": 7, "id": "1", "p_mw": 100.0}],
        }
    )


def _result(
    document: CaseDocument,
    dispatch: dict[str, tuple[bool, float]],
    load_mw: float,
    *,
    status: str = "optimal",
) -> Any:
    """A UcResult in exactly the shape SiennaState.run_uc answers."""
    from tensa.engines.sienna.uc import UcCost, UcGenerator, UcResult

    records = {record.key: record for record in document.generators}
    generators = {
        key: UcGenerator(
            bus=records[key].bus,
            id=records[key].id,
            on=[values[0]],
            p_mw=[values[1]],
            energy=10.0 * values[1],
            startup=0.0,
            fixed=0.0,
        )
        for key, values in dispatch.items()
    }
    energy = sum(generator.energy for generator in generators.values())
    return UcResult(
        status=status,
        network_model="copper_plate",
        horizon_h=1,
        resolution_min=60,
        periods=["one"],
        base_mva=100.0,
        objective=energy,
        objective_check=energy,
        cost=UcCost(energy=energy, startup=0.0, fixed=0.0, total=energy),
        total_load_mw=[load_mw],
        generators=generators,
        slacks=[],
        parameters=[],
        expressions=[],
        keys={"generator": {key: key for key in dispatch}},
        notes=[],
    )


def _invoke(
    monkeypatch: pytest.MonkeyPatch,
    document: CaseDocument,
    result: Any,
    options: dict[str, Any],
) -> tuple[dict[str, Any], StandInState]:
    from tensa.engines.sienna.routines import uc

    monkeypatch.setattr(uc, "_case_document", lambda state: document)
    state = StandInState(result)
    answer = run_routine("sienna", state, {"routine": "uc", "options": options})
    return answer, state


def test_hand_dispatch_and_missing_data_notes(monkeypatch: pytest.MonkeyPatch) -> None:
    document = _document()
    result = _result(document, {"gen:7-1": (True, 100.0), "gen:7-2": (False, 0.0)}, 100.0)
    answer, state = _invoke(
        monkeypatch, document, result, {"load_profile": [1.0], "network_model": "copper_plate"}
    )
    # By hand, the $10/MWh unit serves 100 MWh for $1000; the $25/MWh unit stays off.
    assert answer["summary"] == {"cost_usd": 1000.0, "unserved_mwh": 0.0}
    rows = {(row["key"], row["step"]): row for row in answer["tables"]["units"]}
    assert rows["gen:7-1", 0]["p_mw"] == 100.0
    assert rows["gen:7-2", 0]["on"] is False
    assert rows["gen:7-3", 0] == {"key": "gen:7-3", "step": 0, "on": False, "p_mw": 0.0}
    assert answer["curves"]["dispatch"]["x"] == [0.0]
    assert state.calls[0]["horizon_h"] == 1
    assert any("gen:7-1" in note and "not a constraint" in note for note in answer["notes"])


def test_unserved_energy_is_the_balance_deficit(monkeypatch: pytest.MonkeyPatch) -> None:
    document = _document()
    result = _result(document, {"gen:7-1": (True, 60.0)}, 100.0)
    answer, _ = _invoke(monkeypatch, document, result, {"load_profile": [1.0]})
    # The recorded result serves 60 MWh of 100 MWh, independently of its reported cost.
    assert answer["summary"]["unserved_mwh"] == pytest.approx(40.0, abs=1e-12)


def test_no_solution_is_an_unconverged_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    document = _document()
    result = _result(document, {}, 100.0, status="infeasible")
    answer, _ = _invoke(monkeypatch, document, result, {"load_profile": [1.0]})
    assert answer["converged"] is False
    assert "infeasible" in answer["status"]
    assert answer["tables"]["units"] == []


@pytest.mark.parametrize("missing", ["cost", "limits"])
def test_refuses_a_unit_without_cost_or_limits(
    monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    document = _document(cost=missing != "cost", limits=missing != "limits")
    result = _result(document, {}, 100.0)
    with pytest.raises(Exception, match=missing):
        _invoke(monkeypatch, document, result, {"load_profile": [1.0]})


def test_refuses_a_zero_profile_factor(monkeypatch: pytest.MonkeyPatch) -> None:
    document = _document()
    with pytest.raises(Exception, match="zero factor"):
        _invoke(monkeypatch, document, _result(document, {}, 0.0), {"load_profile": [0.0]})


def test_refuses_a_step_sienna_does_not_have(monkeypatch: pytest.MonkeyPatch) -> None:
    document = _document()
    with pytest.raises(Exception, match="step_min"):
        _invoke(
            monkeypatch,
            document,
            _result(document, {}, 100.0),
            {"load_profile": [1.0], "step_min": 20.0},
        )


def test_refuses_a_fractional_hour_horizon(monkeypatch: pytest.MonkeyPatch) -> None:
    document = _document()
    with pytest.raises(Exception, match="whole-hour horizon"):
        _invoke(
            monkeypatch,
            document,
            _result(document, {}, 100.0),
            {"load_profile": [1.0], "step_min": 30.0},
        )


@pytest.fixture(scope="module")
def ieee14_document(tmp_path_factory: pytest.TempPathFactory) -> CaseDocument:
    from tests._exchange import make_exchange

    folder = tmp_path_factory.mktemp("sienna-uc-ieee14")
    exchange = make_exchange(folder, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    data = exchange["document"]
    # A .raw has no operations data; give the real network simple costs and ample limits.
    for generator in data["generators"]:
        generator["op"] = {
            "p_min_mw": 0.0,
            "p_max_mw": 1000.0,
            "cost": {"kind": "polynomial", "coefficients": [0.0, 10.0]},
        }
    return validate_case_document(data)


def test_real_ieee14_network_with_recorded_result(
    monkeypatch: pytest.MonkeyPatch, ieee14_document: CaseDocument
) -> None:
    load = sum(load.p_mw or 0.0 for load in ieee14_document.loads if load.in_service)
    first = next(generator for generator in ieee14_document.generators if generator.in_service)
    dispatch = {
        generator.key: (generator.key == first.key, load if generator.key == first.key else 0.0)
        for generator in ieee14_document.generators
        if generator.in_service
    }
    result = _result(ieee14_document, dispatch, load)
    answer, _ = _invoke(monkeypatch, ieee14_document, result, {"load_profile": [1.0]})
    # The expected cost is load times $10/MWh, not a number copied from the result object.
    assert answer["summary"]["cost_usd"] == pytest.approx(10.0 * load, abs=1e-9)
    assert answer["summary"]["unserved_mwh"] == pytest.approx(0.0, abs=1e-12)
    assert len(answer["tables"]["units"]) == len(ieee14_document.generators)


@pytest.mark.sienna
def test_real_sienna_engine(tmp_path: Path) -> None:
    from tensa.engines.registry import engine_unavailable_reason
    from tensa.engines.sienna.state import SiennaState
    from tests._exchange import make_exchange

    reason = engine_unavailable_reason("sienna")
    if reason is not None:
        pytest.skip(reason)
    exchange = make_exchange(tmp_path, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    state = SiennaState(workspace=str(tmp_path), session_id="uc", owner_pid=None)
    state.load_case(Path(exchange["matpower"]))
    answer = run_routine(
        "sienna", state, {"routine": "uc", "options": {"load_profile": [1.0]}}
    )
    assert answer["converged"] is True
    assert answer["summary"]["cost_usd"] >= 0.0
    assert answer["tables"]["units"]
