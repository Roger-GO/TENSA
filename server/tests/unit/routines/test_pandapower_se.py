"""State estimation with pandapower, held to a hand calculation and to a fit of the tests' own."""

from __future__ import annotations

import copy
import math
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.pandapower.runtime import pandapower_runtime
from tensa.engines.routines import run_routine
from tests._engines import need
from tests._exchange import make_exchange
from tests.unit.routines._estimate import Network, awkward, hold, two_buses

need("pandapower")


def _state(document: dict[str, Any]) -> Any:
    runtime = pandapower_runtime()
    state = runtime.make_state(None, "test", None)
    runtime.dispatch(state, "load_exchange", {"document": document}, None, None, None)
    return state


def _document(state: Any) -> dict[str, Any]:
    return state.require_built().document.model_dump(mode="json", by_alias=True)


def _run(state: Any, **options: Any) -> dict[str, Any]:
    return run_routine("pandapower", state, {"routine": "se", "options": options})


def _rows(answer: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {name: row[name] for name in ("type", "key", "end", "value", "sigma")}
        for row in answer["tables"]["measurements"]]


def _meter(kind: str, key: str, value: float, sigma: float, end: str = "") -> dict[str, Any]:
    return {"type": kind, "key": key, "end": end, "value": value, "sigma": sigma}


@pytest.fixture(scope="module")
def ieee14(tmp_path_factory: pytest.TempPathFactory) -> Any:
    folder = tmp_path_factory.mktemp("se")
    return _state(make_exchange(folder, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")["document"])


@pytest.fixture(scope="module")
def small() -> Any:
    return _state(two_buses())


@pytest.fixture(scope="module")
def crooked() -> Any:
    return _state(awkward())


_THREE = [_meter("v", "bus:1", 1.0, 0.01), _meter("v", "bus:2", 0.99, 0.01),
          _meter("p_flow", "branch:1-2-1", 104.0, 1.0, "from")]


def test_two_meters_of_one_flow_meet_at_their_weighted_mean(small: Any) -> None:
    answer = _run(small, measurements=[*_THREE, _meter("p_inj", "bus:2", -100.0, 2.0)])
    # The line has no losses: both meters read one power P and the voltages fit whatever P is.
    # P = (104 / 1 + 100 / 4) / (1 + 1/4) = 103.2, and the squares are 0.8^2 + (3.2 / 2)^2.
    rows = {row["type"]: row for row in answer["tables"]["measurements"]}
    assert rows["p_flow"]["estimate"] == pytest.approx(103.2, abs=1e-6)
    assert rows["p_inj"]["estimate"] == pytest.approx(-103.2, abs=1e-6)
    summary = answer["summary"]
    assert summary["objective"] == pytest.approx(3.2, abs=1e-6)
    # Three unknowns, two voltages and an angle; 3.8415 is the 95 % point for one degree.
    assert summary["degrees_of_freedom"] == 1
    assert summary["chi2_limit"] == pytest.approx(3.8415, abs=1e-4)
    assert summary["bad_data"] is False and summary["removed"] == 0
    # The difference of the two readings has the variance 1 + 4: 4 / sqrt(5).
    assert rows["p_flow"]["normalised_residual"] == pytest.approx(4 / math.sqrt(5), abs=1e-6)
    assert rows["p_inj"]["weighted_residual"] == pytest.approx(1.6, abs=1e-6)
    # Nothing checks a voltage here.
    assert rows["v"]["normalised_residual"] is None
    # sin(d) = P x / (V1 V2)
    bus = {row["key"]: row for row in answer["tables"]["buses"]}["bus:2"]
    assert bus["angle_deg"] == pytest.approx(-math.degrees(math.asin(0.1032 / 0.99)), abs=1e-6)


def test_a_worse_pair_of_meters_is_bad_data(small: Any) -> None:
    # (105 - 100)^2 / (1 + 4) = 5 is over 3.8415.
    rows = [*_THREE[:2], {**_THREE[2], "value": 105.0}, _meter("p_inj", "bus:2", -100.0, 2.0)]
    answer = _run(small, measurements=rows)
    assert answer["summary"]["objective"] == pytest.approx(5.0, abs=1e-6)
    assert answer["summary"]["bad_data"] is True


@pytest.mark.parametrize("noise", [False, True])
def test_ieee14_has_the_least_squares_voltages(ieee14: Any, noise: bool) -> None:
    answer = _run(ieee14, noise=noise, seed=4)
    hold(answer, _document(ieee14))
    if not noise:
        assert answer["summary"]["objective"] < 1e-9
        # 14 buses with three readings and 20 branches with two.
        assert len(answer["tables"]["measurements"]) == 14 * 3 + 20 * 2


def test_the_noise_is_one_draw_for_each_measurement_in_the_order_of_the_case(ieee14: Any) -> None:
    import numpy as np

    plain, noisy = _rows(_run(ieee14, noise=False)), _rows(_run(ieee14, seed=7))
    assert [row["type"] for row in plain[:3]] == ["v", "p_inj", "q_inj"]
    draw = np.random.default_rng(7)
    for before, after in zip(plain, noisy, strict=True):
        expected = before["value"] + draw.normal(0.0, before["sigma"])
        assert after["value"] == pytest.approx(expected, abs=1e-9)


def test_a_transformer_with_charging_a_shunt_and_buses_without_supply(crooked: Any) -> None:
    answer = _run(crooked, seed=3)
    hold(answer, _document(crooked))
    assert {row["key"] for row in answer["tables"]["buses"]} == {f"bus:{n}" for n in (1, 2, 3, 4)}
    # One of the two is out of service and the other joins buses without supply.
    assert not {"branch:1-2-2", "branch:5-6-1"} & {
        row["key"] for row in answer["tables"]["measurements"]}
    assert any("2 buses are not supplied" in note for note in answer["notes"])


def test_angles_currents_and_both_ends_are_measured(crooked: Any) -> None:
    network = Network(_document(crooked))
    truth = {row["key"]: row for row in _run(crooked, noise=False)["tables"]["buses"]}
    import numpy as np

    v = np.array([
        truth[f"bus:{n}"]["v_pu"] * np.exp(1j * math.radians(truth[f"bus:{n}"]["angle_deg"]))
        for n in network.numbers])
    wanted = [("angle", "bus:4", "", 0.1), *(
        (kind, key, end, sigma) for key in ("branch:1-2-1", "branch:2-3-1", "branch:3-4-1")
        for end in ("from", "to") for kind, sigma in (("p_flow", 1.0), ("q_flow", 1.0),
                                                      ("i_flow", 0.002)))]
    wanted += [("v", f"bus:{n}", "", 0.004) for n in network.numbers]
    rows = [_meter(kind, key, 0.0, sigma, end) for kind, key, end, sigma in wanted]
    for i, row in enumerate(rows):
        row["value"] = network.value(v, row) + row["sigma"] * (-1) ** i * 0.7
    hold(_run(crooked, measurements=rows), _document(crooked), tight=5.0)


def test_the_worst_measurement_is_taken_out_and_the_rest_fitted_again(ieee14: Any) -> None:
    rows = _rows(_run(ieee14, noise=False))
    wrong = next(i for i, row in enumerate(rows) if row["type"] == "p_flow")
    rows[wrong]["value"] += 25.0
    seen = _run(ieee14, measurements=rows)
    assert seen["summary"]["bad_data"] is True and seen["summary"]["removed"] == 0
    answer = _run(ieee14, measurements=rows, remove_bad_data=True)
    assert answer["summary"]["removed"] == 1 and answer["summary"]["bad_data"] is False
    out = [row for row in answer["tables"]["measurements"] if not row["used"]]
    assert [row["key"] for row in out] == [rows[wrong]["key"]]
    assert out[0]["normalised_residual"] is None
    # The others were exact, so what is left gives back the value before the error.
    assert out[0]["estimate"] == pytest.approx(rows[wrong]["value"] - 25.0, abs=1e-4)
    hold(answer, _document(ieee14))


def test_deviations_too_small_for_the_package_keep_their_weights(ieee14: Any) -> None:
    # pandapower counts a deviation under 1e-5 pu as 1e-5 pu; these are 1e-6 and 4e-8.
    hold(_run(ieee14, sigma_v_pu=4e-8, sigma_power_mw=1e-4), _document(ieee14))


def test_an_injection_known_to_be_zero(ieee14: Any) -> None:
    # Bus 7 of IEEE 14 has neither a unit nor a load.
    rows = [row for row in _rows(_run(ieee14)) if row["key"] != "bus:7"]
    plain = _run(ieee14, measurements=rows)["summary"]["degrees_of_freedom"]
    added = _run(ieee14, measurements=rows, zero_injection="measured")
    assert added["summary"]["degrees_of_freedom"] == plain + 2
    hold(added, _document(ieee14))
    exact = _run(ieee14, measurements=rows, zero_injection="exact")
    assert exact["summary"]["degrees_of_freedom"] == plain + 2
    # The limit of a measurement with a deviation that goes to zero.
    pinned = [*rows, *(_meter(kind, "bus:7", 0.0, 1e-3) for kind in ("p_inj", "q_inj"))]
    limit = _run(ieee14, measurements=pinned)
    by_key = {row["key"]: row for row in limit["tables"]["buses"]}
    for row in exact["tables"]["buses"]:
        assert row["v_pu"] == pytest.approx(by_key[row["key"]]["v_pu"], abs=1e-7)
    near = {(row["type"], row["key"], row["end"]): row for row in limit["tables"]["measurements"]}
    for row in exact["tables"]["measurements"]:
        other = near[row["type"], row["key"], row["end"]]["normalised_residual"]
        assert row["normalised_residual"] == pytest.approx(other, abs=1e-3)


@pytest.mark.parametrize(
    "estimator", ["least_absolute", "huber", "quadratic_constant", "quadratic_linear"])
def test_the_other_estimators_give_a_bad_measurement_less_of_a_say(
    small: Any, estimator: str) -> None:
    # Three meters of one power on a line without losses, 100, 100 and 160: the mean is 120.
    rows = [
        *_THREE[:2], _meter("p_flow", "branch:1-2-1", 100.0, 1.0, "from"),
        _meter("p_flow", "branch:1-2-1", -100.0, 1.0, "to"), _meter("p_inj", "bus:1", 160.0, 1.0)]
    mean = _run(small, measurements=rows)
    assert mean["tables"]["measurements"][2]["estimate"] == pytest.approx(120.0, abs=1e-5)
    answer = _run(small, measurements=rows, estimator=estimator, tolerance=1e-4)
    assert answer["converged"], answer["status"]
    assert abs(answer["tables"]["measurements"][2]["estimate"] - 100.0) < 10.0
    summary = answer["summary"]
    assert summary["chi2_limit"] is None and summary["bad_data"] is None


def test_a_flat_start_ends_in_the_same_place(ieee14: Any) -> None:
    near, far = _run(ieee14), _run(ieee14, flat_start=True)
    assert far["summary"]["objective"] == pytest.approx(near["summary"]["objective"], rel=1e-6)


def test_no_measurements_can_be_made_without_a_power_flow() -> None:
    document = two_buses()
    document["loads"][0]["p_mw"] = 5000.0  # the line carries 1000 MW at most
    state = _state(document)
    answer = _run(state)
    assert not answer["converged"] and "power flow" in answer["status"]
    # Given ones are estimated all the same.
    given = _run(state, measurements=[*_THREE, _meter("p_inj", "bus:2", -100.0, 2.0)])
    assert given["converged"]
    assert given["summary"]["objective"] == pytest.approx(3.2, abs=1e-6)


def test_the_case_is_left_as_it_was(small: Any) -> None:
    before = copy.deepcopy(small.require_built().net)
    _run(small)
    after = small.require_built().net
    for table in ("measurement", "shunt", "line", "res_bus"):
        assert after[table].equals(before[table])


@pytest.mark.parametrize(("change", "message"), [
    ({"type": "power"}, "type in row 1 of measurements must be one of v, angle"),
    ({"key": "bus:9"}, "names 'bus:9', which is not a bus"),
    ({"end": "from"}, "end in row 1 of measurements must be left out for a bus"),
    ({"value": None}, "row 1 of measurements has no value"),
    ({"sigma": 0.0}, "sigma in row 1 of measurements must be greater than zero"),
    ({"key": "bus:5"}, "row 1 of measurements is at bus:5, which is not supplied"),
    ({"type": "p_flow", "key": "branch:9-9-1", "end": "to"}, "which is not a branch"),
    ({"type": "p_flow", "key": "branch:1-2-1"}, "end in row 1 of measurements must be from or to"),
    ({"type": "p_flow", "key": "branch:1-2-2", "end": "to"}, "branch:1-2-2, which is out of service"),
])
def test_a_measurement_it_cannot_use_is_refused(
    crooked: Any, change: dict[str, Any], message: str) -> None:
    with pytest.raises(ElementValidationError, match=message):
        _run(crooked, measurements=[{**_meter("v", "bus:1", 1.0, 0.01), **change}])


def test_too_few_and_repeated_measurements_are_refused(small: Any, ieee14: Any) -> None:
    with pytest.raises(ElementValidationError, match="at least one row"):
        _run(small, measurements=[])
    with pytest.raises(ElementValidationError, match="do not settle the voltage of bus:2;"):
        _run(small, measurements=_THREE[:2])
    with pytest.raises(ElementValidationError, match="a second time"):
        _run(small, measurements=[*_THREE, _THREE[0]])
    # Enough readings in number, and none that involves bus 8, which hangs off bus 7.
    document = _document(ieee14)
    silent = {"bus:7", "bus:8"} | {
        branch["key"] for branch in [*document["lines"], *document["transformers"]]
        if 8 in (branch["from"], branch["to"])}
    rows = [row for row in _rows(_run(ieee14)) if row["key"] not in silent]
    with pytest.raises(ElementValidationError, match="do not settle the voltage of bus:8;"):
        _run(ieee14, measurements=rows)


def test_options_that_do_not_go_together_are_refused(small: Any) -> None:
    with pytest.raises(ElementValidationError, match="with least_squares alone"):
        _run(small, zero_injection="exact", estimator="huber")
    with pytest.raises(ElementValidationError, match="residuals of least squares"):
        _run(small, remove_bad_data=True, estimator="least_absolute")
    document = two_buses()
    for unit in document["generators"]:
        unit["in_service"] = False
    with pytest.raises(ElementValidationError, match="reference bus"):
        _run(_state(document))
