"""Unit tests of the Sienna unit commitment: the request validation, the
conversion of the uc JSON and ``SiennaState.run_uc`` with a fake bridge.
No Julia."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError, SiennaError
from tensa.engines.keys import KeyBook, KeyEntry
from tensa.engines.sienna.state import SiennaState
from tensa.engines.sienna.uc import (
    UcRequestError,
    UcResult,
    check_uc_overrides,
    check_uc_request,
    uc_result,
)
from tests._sienna import StandInBridge, document_of, open_session, with_cost

pytestmark = pytest.mark.unit

# The hand-worked optimum of the Julia test, as the recorded payload:
# generator A (generator-1-1) 10 $/MWh, PMIN 50, start-up 500 $; generator B (generator-2-1)
# 30 $/MWh; load 40, 120, 150, 40 MW. A on in hours 2 and 3, one start-up:
# energy 10*270 + 30*80 = 5100 $, start-up 500 $, fixed 0 $, total 5600 $.
def _payload() -> dict[str, Any]:
    return {
        "status": "completed",
        "network_model": "copper_plate",
        "horizon_h": 4,
        "resolution_min": 60,
        "periods": [
            "2026-01-01T01:00:00",
            "2026-01-01T02:00:00",
            "2026-01-01T03:00:00",
            "2026-01-01T04:00:00",
        ],
        "base_mva": 100.0,
        "objective": 5600.0,
        "objective_check": 5600.0,
        "cost": {"energy": 5100.0, "startup": 500.0, "shutdown": 0.0, "fixed": 0.0, "total": 5600.0},
        "total_load_mw": [40.0, 120.0, 150.0, 40.0],
        "generators": [
            {
                "name": "generator-1-1",
                "bus": 1,
                "id": "1",
                "on": [False, True, True, False],
                "p_mw": [0.0, 120.0, 150.0, 0.0],
                "energy": 2700.0,
                "startup": 500.0,
                "shutdown": 0.0,
                "fixed": 0.0,
            },
            {
                "name": "generator-2-1",
                "bus": 2,
                "id": "1",
                "on": [True, False, False, True],
                "p_mw": [40.0, 0.0, 0.0, 40.0],
                "energy": 2400.0,
                "startup": 0.0,
                "shutdown": 0.0,
                "fixed": 0.0,
            },
        ],
        "slacks": [],
        "parameters": ["ActivePowerTimeSeriesParameter__PowerLoad"],
        "expressions": ["ProductionCostExpression__ThermalStandard"],
        "notes": [],
    }


def _book() -> KeyBook:
    book = KeyBook()
    book.assign(KeyEntry("gen:1-1", "generator", "PV", "generator-1-1", "file"))
    book.assign(KeyEntry("gen:2-1", "generator", "PV", "generator-2-1", "file"))
    return book


def test_check_uc_request_accepts_the_hand_case() -> None:
    assert check_uc_request("copper_plate", 4, 60, [0.5, 0.7, 1.0, 0.6]) is None


def test_unknown_network_model() -> None:
    with pytest.raises(UcRequestError) as excinfo:
        check_uc_request("ac", 4, 60, [1.0, 1.0, 1.0, 1.0])
    assert str(excinfo.value) == (
        "network_model must be copper_plate, dc or ptdf, got 'ac'"
    )


def test_horizon_bounds() -> None:
    for bad in (0, 169, 2.5, True):
        with pytest.raises(UcRequestError) as excinfo:
            check_uc_request("dc", bad, 60, [1.0, 1.0, 1.0, 1.0])
        assert str(excinfo.value).startswith(
            "horizon_h must be a whole number of hours from 1 to 168, got "
        )


def test_resolution() -> None:
    with pytest.raises(UcRequestError) as excinfo:
        check_uc_request("dc", 4, 45, [1.0, 1.0, 1.0, 1.0])
    assert str(excinfo.value) == "resolution_min must be 15, 30 or 60, got 45"


def test_series_length() -> None:
    with pytest.raises(UcRequestError) as excinfo:
        check_uc_request("dc", 4, 60, [1.0, 1.0, 1.0])
    assert str(excinfo.value) == (
        "series must give one factor per period: 4 periods of 60 minutes "
        "over 4 hours, got [1.0, 1.0, 1.0]"
    )


def test_series_factor_not_positive() -> None:
    with pytest.raises(UcRequestError) as excinfo:
        check_uc_request("dc", 4, 60, [0.5, 0.0, 1.0, 0.6])
    assert str(excinfo.value) == (
        "series factors must be finite numbers above 0, got 0.0 at period 2"
    )
    with pytest.raises(UcRequestError, match="got nan at period 3"):
        check_uc_request("dc", 4, 60, [0.5, 0.7, float("nan"), 0.6])
    with pytest.raises(UcRequestError, match="got True at period 1"):
        check_uc_request("dc", 4, 60, [True, 0.7, 1.0, 0.6])


def test_overrides_unknown_key() -> None:
    with pytest.raises(UcRequestError) as excinfo:
        check_uc_overrides({"gen:9-1": {"startup_cost": 100.0}}, _book())
    assert str(excinfo.value) == "no generator with key 'gen:9-1'"


def test_overrides_unknown_field() -> None:
    with pytest.raises(UcRequestError) as excinfo:
        check_uc_overrides({"gen:1-1": {"ramp": 5.0}}, _book())
    assert str(excinfo.value) == (
        "unknown override field 'ramp' for gen:1-1; the fields are "
        "startup_cost, min_up_h, min_down_h, must_run"
    )


def test_overrides_keyed_to_names() -> None:
    named = check_uc_overrides(
        {"gen:1-1": {"startup_cost": 100.0, "min_up_h": 2.0}}, _book()
    )
    assert named == {"generator-1-1": {"startup_cost": 100.0, "min_up_h": 2.0}}


def test_overrides_value_shapes() -> None:
    with pytest.raises(UcRequestError, match="must_run must be true or false"):
        check_uc_overrides({"gen:1-1": {"must_run": 1}}, _book())
    with pytest.raises(UcRequestError, match="startup_cost must be"):
        check_uc_overrides({"gen:1-1": {"startup_cost": -1.0}}, _book())


class FakeBridge(StandInBridge):
    """A bridge with a recorded uc payload; records its calls."""

    def __init__(self, error: Exception | None = None) -> None:
        super().__init__()
        self.error = error
        self.asked: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    def uc(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        self.asked.append((args, kwargs))
        if self.error is not None:
            raise self.error
        return _payload()


def _loaded_state(workspace: Path, bridge: FakeBridge) -> SiennaState:
    case = document_of(
        "ref pv", [(1, 2)], [(1, with_cost(10.0, startup_usd=500.0)), (2, with_cost(30.0))],
        [(2, {"p_mw": 150.0})],
    )
    return open_session(workspace, case, bridge)


def test_run_uc_calls_the_bridge(tmp_path: Path) -> None:
    bridge = FakeBridge()
    state = _loaded_state(tmp_path, bridge)
    result = state.run_uc(
        "copper_plate",
        4,
        60,
        [0.5, 0.7, 1.0, 0.6],
        {"gen:1-1": {"startup_cost": 100.0}},
    )
    assert isinstance(result, UcResult)
    named = {"generator-1-1": {"startup_cost": 100.0}}
    given = (state._system(), "copper_plate", 4, 60, [0.5, 0.7, 1.0, 0.6], named)  # noqa: SLF001
    assert bridge.asked == [(given, {})]
    # The answer goes by the ids of the case, and not by the names in the System.
    assert result.generators["Slack_1"].on == [False, True, True, False]
    assert result.keys == {"generator": {"Slack_1": "gen:1-1", "PV_1": "gen:2-1"}}


def test_run_uc_refuses_a_case_without_costs(tmp_path: Path) -> None:
    bridge = FakeBridge()
    case = document_of("ref pv", [(1, 2)], [(1, with_cost()), (2, {})], [(2, {"p_mw": 1.0})])
    with pytest.raises(ElementValidationError, match="gen:2-1"):
        open_session(tmp_path, case, bridge).run_uc("copper_plate", 4, 60, [0.5, 0.7, 1.0, 0.6])
    assert bridge.asked == []


def test_run_uc_refuses_before_julia(tmp_path: Path) -> None:
    class GuardBridge(FakeBridge):
        def uc(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
            raise AssertionError("the bridge must not be called")

    state = _loaded_state(tmp_path, GuardBridge())
    with pytest.raises(UcRequestError, match="series must give one factor per period"):
        state.run_uc("copper_plate", 4, 60, [1.0])


def test_uc_result_keys() -> None:
    result = uc_result(_payload(), _book())
    assert result.keys == {"generator": {"generator-1-1": "gen:1-1", "generator-2-1": "gen:2-1"}}
    assert result.cost.total == pytest.approx(
        result.cost.energy + result.cost.startup + result.cost.shutdown + result.cost.fixed
    )


def test_uc_result_has_the_shut_down_cost() -> None:
    payload = _payload()
    payload["cost"].update(shutdown=200.0, total=5800.0)
    payload["generators"][0]["shutdown"] = 200.0
    result = uc_result(payload, _book())
    assert (result.cost.shutdown, result.generators["generator-1-1"].shutdown) == (200.0, 200.0)


def test_uc_result_notes_flattened() -> None:
    payload = _payload()
    payload["notes"] = [{"level": "warning", "text": "w"}, "s"]
    result = uc_result(payload, _book())
    assert result.notes == ["w", "s"]


def test_sienna_error_propagates(tmp_path: Path) -> None:
    bridge = FakeBridge(error=SiennaError("unit commitment did not solve: kHighs"))
    state = _loaded_state(tmp_path, bridge)
    with pytest.raises(SiennaError) as excinfo:
        state.run_uc("copper_plate", 4, 60, [0.5, 0.7, 1.0, 0.6])
    assert str(excinfo.value) == "unit commitment did not solve: kHighs"
