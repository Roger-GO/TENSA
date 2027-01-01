"""State estimation with VeraGrid, held to a hand calculation and to a fit of the tests' own."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.routines import run_routine
from tensa.engines.veragrid.runtime import veragrid_runtime
from tests._awkward import AWKWARD, opened
from tests._engines import need
from tests._exchange import document_exchange, exchange_of, make_exchange
from tests.unit.routines._estimate import Network, awkward, hold, two_buses

need("veragrid")

_SOLVERS = ("newton", "gauss_newton", "levenberg_marquardt")


def _state(exchange: dict[str, Any]) -> Any:
    state = veragrid_runtime().make_state(None, "test", None)
    state.load_exchange(exchange)
    return state


def _document(state: Any) -> dict[str, Any]:
    return state.require()[1].model_dump(mode="json", by_alias=True)


def _run(state: Any, **options: Any) -> dict[str, Any]:
    return run_routine("veragrid", state, {"routine": "se", "options": options})


def _rows(answer: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {name: row[name] for name in ("type", "key", "end", "value", "sigma")}
        for row in answer["tables"]["measurements"]]


def _meter(kind: str, key: str, value: float, sigma: float, end: str = "") -> dict[str, Any]:
    return {"type": kind, "key": key, "end": end, "value": value, "sigma": sigma}


@pytest.fixture(scope="module")
def ieee14(tmp_path_factory: pytest.TempPathFactory) -> Any:
    return _state(make_exchange(tmp_path_factory.mktemp("se"), "ieee14/ieee14.raw"))


@pytest.fixture(scope="module")
def small(tmp_path_factory: pytest.TempPathFactory) -> Any:
    return _state(document_exchange(tmp_path_factory.mktemp("small"), two_buses()))


@pytest.fixture(scope="module")
def crooked(tmp_path_factory: pytest.TempPathFactory) -> Any:
    return _state(document_exchange(tmp_path_factory.mktemp("crooked"), awkward()))


_THREE = [_meter("v", "bus:1", 1.0, 0.01), _meter("v", "bus:2", 0.99, 0.01),
          _meter("p_flow", "branch:1-2-1", 104.0, 1.0, "from")]
_FOUR = [*_THREE, _meter("p_inj", "bus:2", -100.0, 2.0)]


@pytest.mark.parametrize("solver", _SOLVERS)
def test_two_meters_of_one_flow_meet_at_their_weighted_mean(small: Any, solver: str) -> None:
    answer = _run(small, measurements=_FOUR, solver=solver)
    # The line has no losses: both meters read one power P and the voltages fit whatever P is.
    # P = (104 / 1 + 100 / 4) / (1 + 1/4) = 103.2, and the squares are 0.8^2 + (3.2 / 2)^2.
    rows = {row["type"]: row for row in answer["tables"]["measurements"]}
    assert rows["p_flow"]["estimate"] == pytest.approx(103.2, abs=1e-6)
    assert rows["p_inj"]["estimate"] == pytest.approx(-103.2, abs=1e-6)
    summary = answer["summary"]
    assert summary["objective"] == pytest.approx(3.2, abs=1e-6)
    assert summary["degrees_of_freedom"] == 1
    assert summary["bad_data"] is False
    # The difference of the two readings has the variance 1 + 4: 4 / sqrt(5).
    assert rows["p_flow"]["normalised_residual"] == pytest.approx(4 / math.sqrt(5), abs=1e-6)
    # sin(d) = P x / (V1 V2)
    bus = {row["key"]: row for row in answer["tables"]["buses"]}["bus:2"]
    assert bus["angle_deg"] == pytest.approx(-math.degrees(math.asin(0.1032 / 0.99)), abs=1e-6)


@pytest.mark.parametrize("solver", _SOLVERS)
@pytest.mark.parametrize("flat", [False, True])
def test_every_solver_ends_at_the_least_squares_voltages(
    ieee14: Any, solver: str, flat: bool) -> None:
    hold(_run(ieee14, seed=4, solver=solver, flat_start=flat), _document(ieee14))


@pytest.mark.parametrize("name", list(AWKWARD))
def test_the_awkward_systems(name: str, tmp_path: Path) -> None:
    wrapper = opened(tmp_path, *AWKWARD[name])
    state = _state(exchange_of(wrapper, tmp_path))
    exact = _run(state, noise=False)
    assert exact["converged"], exact["status"]
    assert exact["summary"]["objective"] < 1e-9
    hold(_run(state, seed=2), _document(state))


@pytest.mark.parametrize("solver", _SOLVERS)
def test_a_transformer_with_charging_a_shunt_and_buses_without_supply(
    crooked: Any, solver: str) -> None:
    answer = _run(crooked, seed=3, solver=solver)
    hold(answer, _document(crooked))
    assert {row["key"] for row in answer["tables"]["buses"]} == {f"bus:{n}" for n in (1, 2, 3, 4)}
    assert not {"branch:1-2-2", "branch:5-6-1"} & {
        row["key"] for row in answer["tables"]["measurements"]}
    assert any("2 buses are not supplied" in note for note in answer["notes"])


def test_angles_and_both_ends_are_measured_and_come_back_in_the_order_given(crooked: Any) -> None:
    network = Network(_document(crooked))
    truth = {row["key"]: row for row in _run(crooked, noise=False)["tables"]["buses"]}
    v = np.array([
        truth[f"bus:{n}"]["v_pu"] * np.exp(1j * math.radians(truth[f"bus:{n}"]["angle_deg"]))
        for n in network.numbers])
    rows = [_meter("angle", "bus:4", 0.0, 0.1), *(
        _meter(kind, key, 0.0, 1.0, end) for key in ("branch:1-2-1", "branch:2-3-1", "branch:3-4-1")
        for end in ("to", "from") for kind in ("q_flow", "p_flow"))]
    rows += [_meter("v", f"bus:{n}", 0.0, 0.004) for n in network.numbers]
    for i, row in enumerate(rows):
        row["value"] = network.value(v, row) + row["sigma"] * (-1) ** i * 0.7
    answer = _run(crooked, measurements=rows)
    hold(answer, _document(crooked))
    assert _rows(answer) == rows


def test_two_parts_with_a_reference_each_are_fitted_together(tmp_path: Path) -> None:
    document = two_buses()
    for row in ("buses", "lines", "generators", "loads"):
        for entry in [dict(entry) for entry in document[row]]:
            for name in ("number", "bus", "from", "to"):
                if name in entry:
                    entry[name] += 10
            kind = entry["key"].split(":")[0]
            entry["key"] = {
                "buses": f"bus:{entry.get('number')}", "lines": "branch:11-12-1",
                "generators": f"gen:11-{entry.get('id')}", "loads": "load:12-1"}[row]
            assert entry["key"].startswith(kind)
            document[row].append(entry)
    state = _state(document_exchange(tmp_path, document))
    answer = _run(state, seed=5)
    hold(answer, _document(state))
    assert len(answer["tables"]["buses"]) == 4
    # A part nothing measures is named, not left at its start.
    with pytest.raises(ElementValidationError, match="voltage of bus:12, bus:11"):
        _run(state, measurements=_FOUR)


def test_the_voltage_of_the_reference_can_be_held(small: Any, ieee14: Any) -> None:
    held = _run(small, measurements=_FOUR, hold_reference_voltage=True, flat_start=True)
    free = _run(small, measurements=[{**_FOUR[0], "value": 1.02}, *_FOUR[1:]])
    pinned = _run(small, measurements=[{**_FOUR[0], "value": 1.02}, *_FOUR[1:]],
                  hold_reference_voltage=True)
    assert held["summary"]["degrees_of_freedom"] == 2
    assert free["tables"]["buses"][0]["v_pu"] == pytest.approx(1.02, abs=1e-6)
    # The set point of its units, whatever the meter there says.
    assert pinned["tables"]["buses"][0]["v_pu"] == pytest.approx(1.0, abs=1e-12)
    # From 1 pu elsewhere the reference still has its set point.
    unit = next(u for u in _document(ieee14)["generators"] if u["bus"] == 1)
    far = _run(ieee14, hold_reference_voltage=True, flat_start=True)
    assert far["tables"]["buses"][0]["v_pu"] == pytest.approx(unit["v_set_pu"], abs=1e-9)
    assert far["summary"]["degrees_of_freedom"] == _run(ieee14)["summary"]["degrees_of_freedom"] + 1


def test_the_worst_measurement_is_taken_out_and_the_rest_fitted_again(ieee14: Any) -> None:
    rows = _rows(_run(ieee14, noise=False))
    wrong = next(i for i, row in enumerate(rows) if row["type"] == "p_flow")
    rows[wrong]["value"] += 25.0
    assert _run(ieee14, measurements=rows)["summary"]["bad_data"] is True
    answer = _run(ieee14, measurements=rows, remove_bad_data=True)
    assert answer["summary"]["removed"] == 1 and answer["summary"]["bad_data"] is False
    out = [row for row in answer["tables"]["measurements"] if not row["used"]]
    assert [row["key"] for row in out] == [rows[wrong]["key"]]
    assert out[0]["estimate"] == pytest.approx(rows[wrong]["value"] - 25.0, abs=1e-4)
    hold(answer, _document(ieee14))


@pytest.mark.parametrize("solver", _SOLVERS)
def test_small_and_large_deviations_keep_their_weights(ieee14: Any, solver: str) -> None:
    # VeraGrid's Gauss-Newton counts a deviation under 1e-5 pu as 1e-5 pu.
    hold(_run(ieee14, sigma_v_pu=4e-7, sigma_power_mw=1e-4, solver=solver), _document(ieee14))
    # Only the ratio of the deviations moves the fit, however small the weights are.
    rows = _rows(_run(ieee14))
    wide = [{**row, "sigma": row["sigma"] * 1e4} for row in rows]
    near, far = (
        _run(ieee14, measurements=given, solver=solver)["tables"]["buses"] for given in (rows, wide))
    for one, other in zip(near, far, strict=True):
        assert other["v_pu"] == pytest.approx(one["v_pu"], abs=1e-7)
        assert other["angle_deg"] == pytest.approx(one["angle_deg"], abs=1e-5)


def test_no_measurements_can_be_made_without_a_power_flow(tmp_path: Path) -> None:
    document = two_buses()
    document["loads"][0]["p_mw"] = 5000.0  # the line carries 1000 MW at most
    state = _state(document_exchange(tmp_path, document))
    answer = _run(state)
    assert not answer["converged"] and "power flow" in answer["status"]
    given = _run(state, measurements=_FOUR)
    assert given["summary"]["objective"] == pytest.approx(3.2, abs=1e-6)
    assert any("the start is 1 pu" in note for note in given["notes"])


def test_too_few_iterations_are_said(ieee14: Any) -> None:
    answer = _run(ieee14, max_iterations=1, flat_start=True)
    assert not answer["converged"] and "did not settle to 1e-08 pu in 1 iter" in answer["status"]


def test_what_it_cannot_use_is_refused(small: Any, crooked: Any, tmp_path: Path) -> None:
    with pytest.raises(ElementValidationError, match="q_flow for VeraGrid, got 'i_flow'"):
        _run(small, measurements=[_meter("i_flow", "branch:1-2-1", 0.5, 0.01, "from")])
    with pytest.raises(ElementValidationError, match="bus:5, which is not supplied"):
        _run(crooked, measurements=[_meter("v", "bus:5", 1.0, 0.01)])
    with pytest.raises(ElementValidationError, match="do not settle the voltage of bus:2;"):
        _run(small, measurements=_THREE[:2])
    document = two_buses()
    for unit in document["generators"]:
        unit["in_service"] = False
    with pytest.raises(ElementValidationError, match="reference bus"):
        _run(_state(document_exchange(tmp_path, document)))
