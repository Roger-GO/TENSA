"""State estimation with ANDES, held to a hand calculation and to a fit of the tests' own."""

from __future__ import annotations

import math
import shutil
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from tensa.core.errors import ElementValidationError
from tensa.core.wrapper import Wrapper
from tensa.engines.andes.case_doc import build_case_document
from tensa.engines.case_doc import validate_case_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.routines import run_routine
from tests._exchange import andes_case
from tests.unit.routines._estimate import awkward, hold, two_buses


def _state(folder: Path, document: dict[str, Any]) -> Wrapper:
    write_raw_document(validate_case_document(document), folder / "case.raw")
    wrapper = Wrapper(workspace=folder, session_id="test")
    wrapper.load_case(folder / "case.raw")
    return wrapper


def _document(state: Wrapper) -> dict[str, Any]:
    return build_case_document(state).model_dump(mode="json", by_alias=True)


def _run(state: Wrapper, **options: Any) -> dict[str, Any]:
    return run_routine("andes", state, {"routine": "se", "options": options})


def _rows(answer: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {name: row[name] for name in ("type", "key", "end", "value", "sigma")}
        for row in answer["tables"]["measurements"]]


def _meter(kind: str, key: str, value: float, sigma: float, end: str = "") -> dict[str, Any]:
    return {"type": kind, "key": key, "end": end, "value": value, "sigma": sigma}


@pytest.fixture(scope="module")
def ieee14(tmp_path_factory: pytest.TempPathFactory) -> Wrapper:
    folder = tmp_path_factory.mktemp("se")
    wrapper = Wrapper(workspace=folder, session_id="test")
    wrapper.load_case(Path(shutil.copy(andes_case("ieee14/ieee14.raw"), folder)))
    return wrapper


@pytest.fixture(scope="module")
def small(tmp_path_factory: pytest.TempPathFactory) -> Wrapper:
    return _state(tmp_path_factory.mktemp("small"), two_buses())


@pytest.fixture(scope="module")
def crooked(tmp_path_factory: pytest.TempPathFactory) -> Wrapper:
    document = awkward()
    # ANDES solves no power flow with a load nothing feeds: buses 5 and 6 stand alone here.
    document["loads"] = [load for load in document["loads"] if load["bus"] != 5]
    document["lines"] = [line for line in document["lines"] if line["key"] != "branch:5-6-1"]
    return _state(tmp_path_factory.mktemp("crooked"), document)


_THREE = [_meter("v", "bus:1", 1.0, 0.01), _meter("v", "bus:2", 0.99, 0.01),
          _meter("p_flow", "branch:1-2-1", 104.0, 1.0, "from")]


def test_two_meters_of_one_flow_meet_at_their_weighted_mean(small: Wrapper) -> None:
    answer = _run(small, measurements=[*_THREE, _meter("p_inj", "bus:2", -100.0, 2.0)])
    # The line has no losses: both meters read one power P and the voltages fit whatever P is.
    # P = (104 / 1 + 100 / 4) / (1 + 1/4) = 103.2, and the squares are 0.8^2 + (3.2 / 2)^2.
    rows = {row["type"]: row for row in answer["tables"]["measurements"]}
    # ANDES stops when a step is under 1e-4 pu, which is what is left of the last digits.
    assert rows["p_flow"]["estimate"] == pytest.approx(103.2, abs=1e-4)
    summary = answer["summary"]
    assert summary["objective"] == pytest.approx(3.2, abs=1e-5)
    assert summary["degrees_of_freedom"] == 1
    assert summary["chi2_limit"] == pytest.approx(3.8415, abs=1e-4)
    assert summary["bad_data"] is False
    assert rows["p_inj"]["normalised_residual"] == pytest.approx(4 / math.sqrt(5), abs=1e-4)
    assert rows["v"]["normalised_residual"] is None
    bus = {row["key"]: row for row in answer["tables"]["buses"]}["bus:2"]
    assert bus["angle_deg"] == pytest.approx(-math.degrees(math.asin(0.1032 / 0.99)), abs=1e-4)


@pytest.mark.parametrize("noise", [False, True])
def test_ieee14_has_the_least_squares_voltages(ieee14: Wrapper, noise: bool) -> None:
    answer = _run(ieee14, noise=noise, seed=4, tolerance=1e-9)
    hold(answer, _document(ieee14))
    if not noise:
        assert answer["summary"]["objective"] < 1e-9
        assert len(answer["tables"]["measurements"]) == 14 * 3 + 20 * 2


def test_the_noise_is_one_draw_for_each_measurement_in_the_order_of_the_case(
    ieee14: Wrapper) -> None:
    plain, noisy = _rows(_run(ieee14, noise=False)), _rows(_run(ieee14, seed=7))
    draw = np.random.default_rng(7)
    for before, after in zip(plain, noisy, strict=True):
        expected = before["value"] + draw.normal(0.0, before["sigma"])
        assert after["value"] == pytest.approx(expected, abs=1e-9)


def test_a_transformer_with_charging_a_shunt_and_buses_that_stand_alone(crooked: Wrapper) -> None:
    answer = _run(crooked, seed=3, tolerance=1e-9)
    hold(answer, _document(crooked))
    assert {row["key"] for row in answer["tables"]["buses"]} == {f"bus:{n}" for n in (1, 2, 3, 4)}
    assert any("2 buses are not supplied" in note for note in answer["notes"])


def test_a_measured_angle_is_one_more_reading_and_frees_the_reference(ieee14: Wrapper) -> None:
    made = _run(ieee14, noise=False)
    angle = {row["key"]: row["angle_deg"] for row in made["tables"]["buses"]}
    turned = [_meter("angle", key, angle[key] + 3.0, 0.1) for key in ("bus:1", "bus:9")]
    answer = _run(ieee14, measurements=[*_rows(made), *turned], tolerance=1e-9)
    # Two more readings, one more unknown; every angle follows the meters.
    assert (answer["summary"]["degrees_of_freedom"]
            == made["summary"]["degrees_of_freedom"] + 1)
    assert answer["summary"]["objective"] < 1e-9
    for row in answer["tables"]["buses"]:
        assert row["angle_deg"] == pytest.approx(angle[row["key"]] + 3.0, abs=1e-5)


def test_the_worst_measurement_is_taken_out_and_the_rest_fitted_again(ieee14: Wrapper) -> None:
    rows = _rows(_run(ieee14, noise=False))
    wrong = next(i for i, row in enumerate(rows) if row["type"] == "p_flow")
    rows[wrong]["value"] += 25.0
    assert _run(ieee14, measurements=rows)["summary"]["bad_data"] is True
    answer = _run(ieee14, measurements=rows, remove_bad_data=True, tolerance=1e-9)
    assert answer["summary"]["removed"] == 1 and answer["summary"]["bad_data"] is False
    out = [row for row in answer["tables"]["measurements"] if not row["used"]]
    assert [row["key"] for row in out] == [rows[wrong]["key"]]
    assert out[0]["estimate"] == pytest.approx(rows[wrong]["value"] - 25.0, abs=1e-4)


def test_least_absolute_values_leave_a_bad_measurement_out_of_account(ieee14: Wrapper) -> None:
    rows = _rows(_run(ieee14, noise=False))
    true = {row["key"]: row["v_pu"] for row in _run(ieee14, noise=False)["tables"]["buses"]}
    for row in rows:
        if (row["type"], row["key"]) == ("q_inj", "bus:9"):
            row["value"] += 60.0

    def error(**options: Any) -> float:
        answer = _run(ieee14, measurements=rows, **options)
        assert answer["converged"], answer["status"]
        return max(abs(row["v_pu"] - true[row["key"]]) for row in answer["tables"]["buses"])

    assert error(estimator="least_absolute", max_iterations=1000) < 0.1 * error()
    answer = _run(ieee14, estimator="least_absolute")
    assert answer["summary"]["chi2_limit"] is None and answer["summary"]["bad_data"] is None


def test_a_flat_start_ends_in_the_same_place(ieee14: Wrapper) -> None:
    near, far = _run(ieee14), _run(ieee14, flat_start=True)
    assert far["summary"]["objective"] == pytest.approx(near["summary"]["objective"], rel=1e-5)
    stopped = _run(ieee14, flat_start=True, max_iterations=1)
    assert not stopped["converged"] and "did not converge after 1" in stopped["status"]


def test_the_session_keeps_its_own_measurements_and_settings(ieee14: Wrapper) -> None:
    ieee14.generate_measurements_from_pflow(noise_seed=3)
    held = ieee14._se_measurements
    config = ieee14._require_loaded().SE.config
    before = config.tol, config.max_iter, config.flat_start
    _run(ieee14, flat_start=True, tolerance=1e-6, max_iterations=30)
    assert ieee14._se_measurements is held
    assert (config.tol, config.max_iter, config.flat_start) == before


def test_without_a_power_flow_there_is_no_estimate(tmp_path: Path) -> None:
    document = two_buses()
    # The line carries 1000 MW at most, and a unit of bus 2 is to send 5000 MW through it.
    unit = document["generators"][1]
    unit.update(key="gen:2-1", bus=2, id="1", p_mw=5000.0)
    document["buses"][1]["type"] = "pv"
    answer = _run(_state(tmp_path, document))
    assert not answer["converged"] and "power flow did not converge" in answer["status"]


def test_a_part_without_a_reference_ends_the_study_with_its_buses(tmp_path: Path) -> None:
    # ANDES calls the power flow of this case converged and has no number for any voltage.
    answer = _run(_state(tmp_path, awkward()))
    assert not answer["converged"]
    assert "2 buses are joined to no reference (bus:5, bus:6)" in answer["status"]


@pytest.mark.parametrize(("row", "message"), [
    (_meter("i_flow", "branch:1-2-1", 1.0, 0.1, "from"), "for ANDES, got 'i_flow'"),
    (_meter("p_flow", "branch:1-2-1", 1.0, 0.1, "to"), "must be from for ANDES, got 'to'"),
    (_meter("v", "bus:5", 1.0, 0.1), "bus:5, which is not supplied"),
])
def test_what_andes_cannot_measure_is_refused(
    crooked: Wrapper, row: dict[str, Any], message: str) -> None:
    with pytest.raises(ElementValidationError, match=message):
        _run(crooked, measurements=[row])


def test_measurements_that_leave_a_bus_open_are_refused(small: Wrapper) -> None:
    with pytest.raises(ElementValidationError, match="do not settle the voltage of bus:2;"):
        _run(small, measurements=_THREE[:2])


def test_andes_and_pandapower_find_the_same_state(ieee14: Wrapper) -> None:
    from tensa.engines.pandapower.runtime import pandapower_runtime

    runtime = pandapower_runtime()
    other = runtime.make_state(None, "test", None)
    runtime.dispatch(other, "load_exchange", {"document": _document(ieee14)}, None, None, None)
    options = {"seed": 11, "tolerance": 1e-9}
    ours = _run(ieee14, **options)
    theirs = run_routine("pandapower", other, {"routine": "se", "options": options})
    for name in ("objective", "degrees_of_freedom", "chi2_limit"):
        assert ours["summary"][name] == pytest.approx(theirs["summary"][name], rel=1e-5)
    for a, b in zip(ours["tables"]["buses"], theirs["tables"]["buses"], strict=True):
        assert a["key"] == b["key"]
        assert a["v_pu"] == pytest.approx(b["v_pu"], abs=1e-6)
        assert a["angle_deg"] == pytest.approx(b["angle_deg"], abs=1e-4)
