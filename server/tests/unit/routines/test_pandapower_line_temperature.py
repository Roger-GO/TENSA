"""The power flow with conductor temperatures, held to a heat balance worked out here."""

from __future__ import annotations

import copy
import math
from typing import Any

import pytest
from scipy.optimize import brentq  # type: ignore[import-untyped]

from tensa.core.errors import ElementValidationError
from tensa.engines.pandapower.runtime import pandapower_runtime
from tensa.engines.routines import run_routine
from tests._engines import need
from tests._exchange import make_exchange

need("pandapower")

_LINE = "branch:1-2-1"
#: The conductor of the worked example of IEEE Std 738-2012, a 795 kcmil 26/7 ACSR.
_DRAKE = {"r_ref_celsius": 25.0, "diameter_mm": 28.14, "alpha": (8.688 / 7.283 - 1.0) / 50.0}
_OHM_PER_M = 7.283e-5
_WEATHER = {"air_celsius": 40.0, "wind_m_s": 0.61, "wind_angle_deg": 90.0, "sun_w_m2": 1000.0}


def _state(document: dict[str, Any]) -> Any:
    runtime = pandapower_runtime()
    state = runtime.make_state(None, "test", None)
    runtime.dispatch(state, "load_exchange", {"document": document}, None, None, None)
    return state


def _case(p_mw: float, *, length_km: float = 40.0, conductors: int = 1, **line: Any) -> dict[str, Any]:
    """A 220 kV line of Drake conductors that feeds one load, and a second one out of service."""
    z_base = 220.0**2 / 100.0
    row = {"from": 1, "to": 2, "r_pu": _OHM_PER_M * 1e3 * length_km / conductors / z_base,
           "x_pu": 0.4 * length_km / z_base, "b_pu": 0.0, "rate_a_mva": 380.0}
    return {
        "name": "one line", "base_mva": 100.0,
        "buses": [{"key": f"bus:{n}", "number": n, "vn_kv": 220.0, "type": "ref" if n == 1 else "pq"}
                  for n in (1, 2)],
        "lines": [{**row, "key": _LINE, "ckt": "1", **line},
                  {**row, "key": "branch:1-2-2", "ckt": "2", "in_service": False}],
        "generators": [{"key": "gen:1-1", "bus": 1, "id": "1", "p_mw": 0.0, "v_set_pu": 1.0}],
        "loads": [{"key": "load:2-1", "bus": 2, "id": "1", "p_mw": p_mw, "q_mvar": 0.0}],
    }


def _run(state: Any, *rows: dict[str, Any], **options: Any) -> dict[str, Any]:
    lines = [{"key": _LINE, "length_km": 40.0, **_DRAKE, **row} for row in rows or ({},)]
    return run_routine("pandapower", state, {
        "routine": "line_temperature", "options": {**_WEATHER, "lines": lines, **options}})


def _balance(amperes: float, *, sun: float = 1000.0, conductors: int = 1, taken: float = 0.5) -> float:
    """The temperature at which one metre of conductor gives off what it takes up: the losses and
    the sun on one side, radiation by the fourth power and the wind on the other."""
    diameter, air = _DRAKE["diameter_mm"] / 1000.0, 40.0
    # Forced convection as pandapower has it: 20.89 K w^0.8 with w the mass flow of the air.
    flow = 101325.0 / (287.058 * (air + 273.0)) * diameter * 0.61
    wind = (0.42 + 0.68) * max(8.74 * flow**0.471, 20.89 * flow**0.8)

    def left(t: float) -> float:
        ohm = _OHM_PER_M * (1.0 + _DRAKE["alpha"] * (t - 25.0))
        radiated = math.pi * diameter * 5.670374e-8 * taken * ((t + 273.0) ** 4 - (air + 273.0) ** 4)
        return (amperes / conductors) ** 2 * ohm + taken * diameter * sun - radiated - wind * (t - air)

    return float(brentq(left, air - 1.0, 600.0))


def _amperes(answer: dict[str, Any], state: Any, conductors: int = 1) -> float:
    """The current that makes the losses of the table in three phases of the hot resistance."""
    row = answer["tables"]["lines"][0]
    ohm = row["r_pu"] * 220.0**2 / 100.0
    return math.sqrt(row["loss_mw"] * 1e6 / (3.0 * ohm))


def test_the_heat_balance_of_a_loaded_line() -> None:
    state = _state(_case(300.0))
    answer = _run(state)
    row = answer["tables"]["lines"][0]
    current = _amperes(answer, state)
    # 300 MW at 220 kV are 787 A, and a little more at the lower voltage of the far end.
    assert 787.0 < current < 850.0
    # pandapower's quadratic is within 1 K of the balance at this temperature.
    assert row["celsius"] == pytest.approx(_balance(current), abs=1.0)
    assert row["celsius"] > 70.0
    assert row["r_pu"] == pytest.approx(
        row["r_before_pu"] * (1.0 + _DRAKE["alpha"] * (row["celsius"] - 25.0)), rel=1e-12)
    summary = answer["summary"]
    assert summary["hottest_key"] == _LINE and summary["hottest_celsius"] == row["celsius"]
    assert summary["loss_mw"] == pytest.approx(row["loss_mw"], rel=1e-12)
    # Close to R I^2 at both resistances: the current hardly moves.
    assert summary["loss_mw"] / summary["loss_before_mw"] == pytest.approx(
        row["r_pu"] / row["r_before_pu"], rel=0.01)


def test_a_loaded_line_out_of_the_sun() -> None:
    state = _state(_case(300.0))
    answer = _run(state, sun_w_m2=0.0)
    assert answer["summary"]["hottest_celsius"] == pytest.approx(
        _balance(_amperes(answer, state), sun=0.0), abs=1.0)


def test_the_voltages_are_those_of_the_hot_resistance() -> None:
    answer = _run(_state(_case(300.0)))
    hot = answer["tables"]["lines"][0]["r_pu"]
    # The same case with that resistance written into it, in an ordinary power flow.
    again = _run(_state(_case(300.0, r_pu=hot)))
    assert again["summary"]["loss_before_mw"] == pytest.approx(answer["summary"]["loss_mw"], rel=1e-7)


def test_the_example_of_ieee_738() -> None:
    # The standard: 1025 A bring this conductor to 100 degC at 40 degC air, 0.61 m/s across the
    # line, 0.8 for both surface factors and 22.44 W/m from the sun. Its own wind formula differs.
    p_mw = math.sqrt(3.0) * 220.0 * 1.025 * 0.97
    sun = 22.44 / 0.8 / (_DRAKE["diameter_mm"] / 1000.0)
    state = _state(_case(p_mw))
    answer = _run(state, sun_w_m2=sun, absorptivity=0.8, emissivity=0.8)
    assert _amperes(answer, state) == pytest.approx(1025.0, rel=0.03)
    assert answer["summary"]["hottest_celsius"] == pytest.approx(100.0, abs=6.0)


def test_the_temperature_goes_by_the_length_of_the_line() -> None:
    # The same impedance on ten times the length has a tenth of the resistance in each metre.
    short, long = (
        _run(_state(_case(300.0)), {"length_km": km})["summary"]["hottest_celsius"] for km in (40.0, 400.0))
    assert long < short - 20.0


def test_a_bundle_shares_the_current() -> None:
    state = _state(_case(600.0, conductors=2))
    answer = _run(state, {"conductors": 2})
    current = _amperes(answer, state)
    assert current > 1500.0
    assert answer["summary"]["hottest_celsius"] == pytest.approx(
        _balance(current, conductors=2), abs=1.0)


def test_a_line_without_current_has_the_temperature_of_air_and_sun() -> None:
    state = _state(_case(0.0))
    dark = _run(state, {}, {"key": "branch:1-2-2"}, sun_w_m2=0.0)
    for row in dark["tables"]["lines"]:
        assert row["celsius"] == pytest.approx(40.0, abs=1e-6)
        # R = R_ref (1 + alpha (T - T_ref))
        assert row["r_pu"] == pytest.approx(row["r_before_pu"] * (1.0 + _DRAKE["alpha"] * 15.0), rel=1e-9)
        assert row["loss_mw"] == pytest.approx(0.0, abs=1e-9)
    bright = _run(state, {}, {"key": "branch:1-2-2"})
    for row in bright["tables"]["lines"]:
        assert row["celsius"] == pytest.approx(_balance(0.0), abs=0.2)
        assert row["celsius"] > 45.0


def test_the_temperature_on_its_way() -> None:
    state = _state(_case(300.0))
    given = {"heat_capacity_j_m_k": 1309.0, "start_celsius": 50.0}
    settled = _run(state)["summary"]["hottest_celsius"]
    start, early, late = (
        _run(state, given, after_s=after)["summary"]["hottest_celsius"] for after in (0.0, 300.0, 60000.0))
    assert start == pytest.approx(50.0, abs=1e-6)
    assert late == pytest.approx(settled, abs=1e-3)
    # The heat of the first minutes: what is taken up less what is given off at 50 degC goes
    # into 1309 J/(m K). The time constant is some ten minutes, so 300 s make under half the way.
    assert 0.25 < (early - 50.0) / (settled - 50.0) < 0.5
    # A line that is out cools or warms to the air and the sun by the same time constant.
    off = _run(state, {**given, "key": "branch:1-2-2"}, after_s=300.0)["summary"]["hottest_celsius"]
    still = _balance(0.0)
    assert (off - 50.0) / (still - 50.0) == pytest.approx((early - 50.0) / (settled - 50.0), abs=0.05)


@pytest.mark.parametrize("rise", [30.0, 100.0, 200.0])
def test_the_rise_in_proportion_to_the_losses(rise: float) -> None:
    # At its rating of 380 MVA the line is ``rise`` over the air. The losses go with the square of the
    # current and with the resistance: dT / rise = (I / I_rated)^2 R(T) / R(40 + rise).
    state = _state(_case(300.0))
    no_weather = {"wind_m_s": None, "wind_angle_deg": None, "sun_w_m2": None}
    options = {name: value for name, value in _WEATHER.items() if name not in no_weather}
    answer = run_routine("pandapower", state, {"routine": "line_temperature", "options": {
        **options, "model": "rated_rise",
        "lines": [{"key": _LINE, "r_ref_celsius": 25.0, "alpha": _DRAKE["alpha"], "rated_rise_k": rise}]}})
    row = answer["tables"]["lines"][0]
    share = _amperes(answer, state) / (380.0 / math.sqrt(3.0) / 0.22)
    hot = row["r_pu"] / (row["r_before_pu"] * (1.0 + _DRAKE["alpha"] * (15.0 + rise)))
    assert row["celsius"] == pytest.approx(40.0 + rise * share**2 * hot, abs=1e-4)


def test_pandapower_s_own_solution_where_it_has_one() -> None:
    import pandapower as pp

    state = _state(_case(300.0))
    answer = _run(state)
    net = copy.deepcopy(state.require_built().net)
    at = net.line.index[net.line["in_service"]]
    for column in ("r_ohm_per_km", "x_ohm_per_km"):
        net.line[column] /= 40.0
    net.line["length_km"], net.line["tdpf"] = 40.0, False
    net.line.loc[at, "tdpf"] = True
    for name, value in {
        "alpha": _DRAKE["alpha"], "reference_temperature_degree_celsius": 25.0,
        "air_temperature_degree_celsius": 40.0, "temperature_degree_celsius": 40.0,
        "conductor_outer_diameter_m": 0.02814, "wind_speed_m_per_s": 0.61,
        "wind_angle_degree": 90.0, "solar_radiation_w_per_sq_m": 1000.0,
        "solar_absorptivity": 0.5, "emissivity": 0.5,
    }.items():
        net.line[name] = value
    pp.runpp(net, tdpf=True, init="flat", max_iteration=100, tolerance_mva=1e-9, numba=False)
    assert answer["summary"]["hottest_celsius"] == pytest.approx(
        net.res_line.at[at[0], "temperature_degree_celsius"], abs=1e-4)
    assert answer["summary"]["loss_mw"] == pytest.approx(net.res_line["pl_mw"].sum(), rel=1e-7)


def test_ieee14_heats_only_what_is_listed(tmp_path: Any) -> None:
    exchange = make_exchange(tmp_path, "ieee14/ieee14.raw")
    state = _state(exchange["document"])
    lines = [line for line in exchange["document"]["lines"] if line["r_pu"]]
    first = [{"key": line["key"], "length_km": 60.0} for line in lines[:4]]
    answer = _run(state, *first)
    assert answer["converged"], answer["status"]
    table = answer["tables"]["lines"]
    assert [row["key"] for row in table] == [line["key"] for line in lines[:4]]
    document = {**exchange["document"], "lines": [
        {**line, "r_pu": next((row["r_pu"] for row in table if row["key"] == line["key"]), line["r_pu"])}
        for line in exchange["document"]["lines"]]}
    # An ordinary power flow of the case with those resistances loses the same.
    assert _run(_state(document), *first)["summary"]["loss_before_mw"] == pytest.approx(
        answer["summary"]["loss_mw"], rel=1e-6)
    before = state.require_built().net.line
    assert "tdpf" not in before.columns and (before["length_km"] == 1.0).all()


def test_no_common_solution_and_a_conductor_that_burns() -> None:
    assert "did not converge" in _run(_state(_case(9000.0)))["status"]
    state = _state(_case(350.0))
    burnt = _run(state, {"diameter_mm": 2.0})
    assert not burnt["converged"] and "no longer holds" in burnt["status"]
    # 5000 K at the rating: each kelvin more adds more heat than the air takes for it.
    endless = run_routine("pandapower", state, {"routine": "line_temperature", "options": {
        "air_celsius": 40.0, "model": "rated_rise", "lines": [
            {"key": _LINE, "r_ref_celsius": 25.0, "alpha": 0.004, "rated_rise_k": 5000.0}]}})
    assert not endless["converged"] and "heats without end" in endless["status"]
    # At 800 MW the line has a solution cold and none once it is warm.
    collapsed = _run(_state(_case(800.0)))
    assert not collapsed["converged"] and "as warm as they get" in collapsed["status"]


@pytest.mark.parametrize(("row", "options", "message"), [
    ({"key": "bus:1"}, {}, "names 'bus:1', which is not a line"),
    ({"diameter_mm": None}, {}, "diameter_mm in row 1 of lines must be a number greater than 0"),
    ({"length_km": 0.0}, {}, "length_km in row 1"),
    ({"alpha": None}, {}, "row 1 of lines has no alpha"),
    ({"conductors": 1.5}, {}, "conductors in row 1 of lines must be a whole number"),
    ({}, {"after_s": 5.0}, "heat_capacity_j_m_k in row 1"),
    ({}, {"lines": []}, "needs lines"),
    ({}, {"model": "rated_rise"}, "wind_m_s, wind_angle_deg, sun_w_m2 has no part"),
])
def test_what_it_is_not_given_is_refused(
    row: dict[str, Any], options: dict[str, Any], message: str) -> None:
    with pytest.raises(ElementValidationError, match=message):
        _run(_state(_case(100.0)), row, **options)


def test_lines_the_model_cannot_take_are_refused(tmp_path: Any) -> None:
    with pytest.raises(ElementValidationError, match="a second time"):
        _run(_state(_case(100.0)), {}, {})
    with pytest.raises(ElementValidationError, match="needs wind_m_s"):
        run_routine("pandapower", _state(_case(1.0)), {"routine": "line_temperature", "options": {
            "air_celsius": 20.0, "lines": [{"key": _LINE, "length_km": 40.0, **_DRAKE}]}})
    with pytest.raises(ElementValidationError, match="no resistance"):
        _run(_state(_case(100.0, r_pu=0.0)))
    case = _case(100.0)
    case["buses"][1]["vn_kv"] = 110.0
    with pytest.raises(ElementValidationError, match="different base voltages"):
        _run(_state(case))
    case = _case(100.0, rate_a_mva=None)
    rows = [{"key": _LINE, "r_ref_celsius": 25.0, "alpha": 0.004, "rated_rise_k": 30.0}]
    with pytest.raises(ElementValidationError, match="no rating"):
        run_routine("pandapower", _state(case), {"routine": "line_temperature", "options": {
            "air_celsius": 20.0, "model": "rated_rise", "lines": rows}})
    ieee14 = make_exchange(tmp_path, "ieee14/ieee14.raw")["document"]
    with pytest.raises(ElementValidationError, match="a transformer and no overhead line"):
        _run(_state(ieee14), {"key": ieee14["transformers"][0]["key"]})
