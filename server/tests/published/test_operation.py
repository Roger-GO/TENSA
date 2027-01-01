"""Economic dispatch, unit commitment and the optimisations over a load profile.

The published values are the dispatch and commitment examples of Wood and Wollenberg and the
optima of PGLib-OPF and PowerModels. The rest is held to the linear and mixed-integer programs
in ``_dispatch.py``, which share no code with an engine.
"""

from __future__ import annotations

import copy
import math
from collections.abc import Iterator
from typing import Any

import numpy as np
import pytest

from tests.published import _ac, _dispatch
from tests.published._bench import CASES, Bench
from tests.published._net import Net
from tests.published._opf import dc_opf

pytestmark = pytest.mark.integration

_BOOK = "A. J. Wood and B. F. Wollenberg, Power Generation, Operation, and Control"
_PGLIB = "PGLib-OPF v23.07, BASELINE.md (github.com/power-grid-lib/pglib-opf)"
_OWN = "linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py)"
_OWN_INTEGER = "mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py)"
#: The three-bus system made for these tests, and a load that takes its ramps, its ratings and
#: its cheap units to their limits.
_SMALL = "operation3.m"
_PROFILE = [0.5, 0.8, 1.3, 1.6, 1.0, 0.6]
_BATTERY = {"name": "battery", "bus": "bus:3", "p_max_mw": 30.0, "energy_mwh": 60.0, "start_pct": 50.0,
            "efficiency_pct": 90.0}


_OWN_DC = "DC equations of the test, solved by scipy's SLSQP (tests/published/_opf.py)"
_OWN_AC = "AC equations of the test, solved by scipy's SLSQP from several starts (tests/published/_ac.py)"
#: The loads of the hours of the four-unit commitment example, in MW.
_HOURS = [450.0, 530.0, 600.0, 540.0, 400.0, 280.0, 290.0, 500.0]
#: How each engine reads the ramp of a unit that starts or stops, which its notes say.
_RAMPS: dict[str, dict[str, bool]] = {
    "veragrid": {"first_step_ramp": True},
    "sienna": {"first_step_ramp": True, "start_ramp": True},
}
_STATES = ("as_in_case", "all_off")


def _assumed(engine: str, before: str) -> dict[str, bool]:
    return {"on_before": before == "as_in_case", **_RAMPS[engine]}


#: A line of 1 pu at 30 degrees and 100 MVA: 100 (pi / 6) MW without losses in the DC equations,
#: 100 sin(30 degrees) MW at most in the AC ones, where voltages of 1.1 pu make it 121 times
#: a half. The rest of the 100 MW costs 30 instead of 10 $/MWh.
_ANGLE_DC = 3000.0 - 20.0 * 100.0 * math.pi / 6.0
_ANGLE_AC = 3000.0 - 20.0 * 100.0 * 1.1 * 1.1 * math.sin(math.pi / 6.0)
_ANGLE = "the flow of a line without resistance at an angle of 30 degrees, worked out in the test"


def _cost(case: _dispatch.Case, p: np.ndarray) -> float:
    return float(sum(np.polyval(case.curve(i), value) for i, value in enumerate(p)))


def _study(tables: dict[str, Any]) -> dict[str, Any]:
    study: dict[str, Any] = tables["study"]
    assert study["converged"], study["status"]
    return study


def _lines(study: dict[str, Any], curve: str, keys: list[str]) -> dict[str, float]:
    """A curve as one value for each key and step."""
    lines = study["curves"][curve]["lines"]
    return {f"{key} at {t}": value for key in keys for t, value in enumerate(lines[key])}


def _by_step(values: np.ndarray, keys: list[str]) -> dict[str, float]:
    return {f"{key} at {t}": float(values[t, at]) for at, key in enumerate(keys) for t in range(len(values))}


# -- the dispatch route ----------------------------------------------------------------


class _Sienna:
    """The dispatch route, which only Sienna has."""

    def __init__(self, bench: Bench) -> None:
        self.bench = bench
        self.session = str(bench.request("POST", "/sessions")["session_id"])

    def load(self, file: str) -> None:
        (self.bench.workspace / file).write_bytes((CASES / file).read_bytes())
        self.bench.request("POST", f"/sessions/{self.session}/case", {"primary_path": file, "addfiles": None})
        self.bench.system = file.removesuffix(".m")

    def dispatch(self, file: str, **request: Any) -> dict[str, Any]:
        self.load(file)
        found: dict[str, Any] = self.bench.request("POST", f"/sessions/{self.session}/dispatch", request)
        return found


@pytest.fixture(scope="module")
def sienna(bench: Bench) -> Iterator[_Sienna]:
    rows = bench.request("GET", "/engines")["engines"]
    if not next(row for row in rows if row["name"] == "sienna")["available"]:
        pytest.skip("the Sienna engine cannot start here")
    own = _Sienna(bench)
    yield own
    bench.request("DELETE", f"/sessions/{own.session}")


@pytest.mark.parametrize(
    ("file", "example", "outputs", "price"),
    [
        ("ww_dispatch_a.m", "3A", [393.2, 334.6, 122.2], 9.148),
        ("ww_dispatch_b.m", "3B", [600.0, 187.1, 62.9], 8.576),
    ],
)
@pytest.mark.parametrize("network", ["copper_plate", "dc", "ptdf"])
def test_the_economic_dispatch_of_the_book(
    sienna: _Sienna, network: str, file: str, example: str, outputs: list[float], price: float
) -> None:
    found = sienna.dispatch(file, network_model=network, duals=True)
    source = f"{_BOOK}, chapter 3, example {example}"
    # The book prints a tenth of a MW and three decimals of the incremental cost.
    sienna.bench.check(
        "dispatch", "sienna", f"output of the units, {network}",
        {key: row["p_mw"] for key, row in found["generators"].items()},
        dict(zip(("gen:1-1", "gen:1-2", "gen:1-3"), outputs, strict=True)),
        source=source, unit="MW", abs=0.06,
    )
    if network != "ptdf":
        prices = found["prices_usd_mwh"]
        assert prices
        sienna.bench.check(
            "dispatch", "sienna", f"price, {network}", prices, dict.fromkeys(prices, price),
            source=source, unit="$/MWh", abs=0.0006,
        )


@pytest.mark.parametrize(
    ("file", "network", "cost"),
    [
        ("pglib5.m", "dc", 1.7480e4), ("pglib5.m", "ptdf", 1.7480e4),
        ("pglib5.m", "ac", 1.7552e4), ("pglib3.m", "ac", 5.8126e3),
    ],
)
def test_the_dispatch_reaches_the_optimum_of_the_library(
    sienna: _Sienna, file: str, network: str, cost: float
) -> None:
    found = sienna.dispatch(file, network_model=network)
    # The library prints five digits.
    sienna.bench.check(
        "dispatch", "sienna", f"cost, {network}", found["objective_check_per_h"], cost,
        source=_PGLIB, unit="$/h", rel=5e-5,
    )
    if network == "ac":
        case = _dispatch.read(CASES / file)
        own = _ac.optimum(case, lambda p, _v, _flow: _cost(case, p) / 1000.0)
        sienna.bench.check(
            "dispatch", "sienna", "output of the units, ac",
            {key: row["p_mw"] for key, row in found["generators"].items()},
            dict(zip(case.gens, own.p.tolist(), strict=True)),
            source=_OWN_AC, kind="independent", unit="MW", abs=0.05,
        )


def test_the_dc_network_takes_the_reactance_alone(sienna: _Sienna) -> None:
    """The library's 5695.9 $/h for this case is with x / (r^2 + x^2). TENSA's DC equations have
    MATPOWER's 1 / x in every engine, with which the least cost is 5693.8."""
    found = sienna.dispatch("pglib3.m", network_model="dc")
    sienna.bench.check(
        "dispatch", "sienna", "cost, dc", found["objective_check_per_h"],
        dc_opf(Net(CASES / "pglib3.m")).cost, source=_OWN_DC,
        kind="independent", unit="$/h", rel=1e-6,
    )


@pytest.mark.parametrize(("network", "cost"), [("dc", _ANGLE_DC), ("ac", _ANGLE_AC)])
def test_the_dispatch_holds_the_angle_limits_of_the_case(
    sienna: _Sienna, network: str, cost: float
) -> None:
    found = sienna.dispatch("angle2.m", network_model=network)
    sienna.bench.check(
        "dispatch", "sienna", f"cost with the angle at its limit, {network}",
        found["objective_check_per_h"], cost, source=_ANGLE, kind="closed-form", unit="$/h", abs=0.01,
    )


# -- commitment ------------------------------------------------------------------------


@pytest.mark.parametrize("before", _STATES)
@pytest.mark.parametrize("network", ["copper_plate", "dc"])
def test_the_commitment_is_the_cheapest_one(bench: Bench, network: str, before: str) -> None:
    case = _dispatch.read(CASES / _SMALL)
    bench.open("three buses", _SMALL)
    options = {"load_profile": _PROFILE, "network_model": network, "units_before": before}
    for engine, tables in bench.run("uc", options=options).items():
        study = _study(tables)
        own = _dispatch.commitment(case, _PROFILE, network=network == "dc", **_assumed(engine, before))
        bench.check("uc", engine, f"cost of the horizon, {network}, {before}", study["summary"]["cost_usd"], own.cost,
                    source=_OWN_INTEGER, kind="independent", unit="$", rel=1e-5)
        rows = study["tables"]["units"]
        first = min(row["step"] for row in rows)
        bench.check("uc", engine, f"output of the units, {network}, {before}",
                    {f"{row['key']} at {row['step'] - first}": row["p_mw"] for row in rows},
                    _by_step(own.p, case.gens), source=_OWN_INTEGER, kind="independent", unit="MW", abs=0.01)
        assert not own.on.all(), "a commitment in which no unit is ever off tests nothing"


def test_the_first_step_ramps_from_the_output_in_the_case(bench: Bench) -> None:
    case, profile = _dispatch.read(CASES / _SMALL), [1.5, 1.0]
    bench.open("three buses", _SMALL)
    options = {"load_profile": profile, "network_model": "copper_plate", "units_before": "as_in_case"}
    for engine, tables in bench.run("uc", options=options).items():
        assumed = _assumed(engine, "as_in_case")
        own = _dispatch.commitment(case, profile, **assumed)
        free = _dispatch.commitment(case, profile, **{**assumed, "first_step_ramp": False})
        assert own.cost > free.cost + 1.0, "no ramp binds in the first step"
        bench.check("uc", engine, "cost with a first step at its ramp", _study(tables)["summary"]["cost_usd"],
                    own.cost, source=_OWN_INTEGER, kind="independent", unit="$", rel=1e-5)


def test_the_commitment_example_of_the_book(bench: Bench) -> None:
    """The hours in which the least-cost states are those of the book: units 2 and 3."""
    printed = {1: 9208.0, 2: 10648.0, 4: 10828.0, 5: 8308.0, 8: 10108.0}
    case = _dispatch.read(CASES / "ww_commitment.m")
    bench.open("Wood and Wollenberg, four units", "ww_commitment.m")
    profile = [load / 450.0 for load in _HOURS]
    options = {"load_profile": profile, "network_model": "copper_plate"}
    for engine, tables in bench.run("uc", options=options).items():
        study = _study(tables)
        own = _dispatch.commitment(case, profile, **_assumed(engine, "as_in_case"))
        bench.check("uc", engine, "cost of the horizon", study["summary"]["cost_usd"], own.cost,
                    source=_OWN_INTEGER, kind="independent", unit="$", rel=1e-5)
        rows = study["tables"]["units"]
        first = min(row["step"] for row in rows)
        hourly = dict.fromkeys(range(1, 9), 0.0)
        for row in rows:
            _square, slope, running = case.curve(case.gens.index(row["key"]))
            hourly[row["step"] - first + 1] += running * bool(row["on"]) + slope * row["p_mw"]
        bench.check(
            "uc", engine, "production cost of hours 1, 2, 4, 5 and 8", hourly, printed, unit="$", abs=0.6,
            source=f"{_BOOK}, 2nd ed., the four-unit example of chapter 5, as printed in "
            "scirp.org/html/58014_58014.htm",
        )


@pytest.mark.parametrize("network", ["copper_plate", "dc", "ptdf"])
def test_the_commitment_route_holds_minimum_times(sienna: _Sienna, network: str) -> None:
    """The minimum times and start-up costs of the request, on the units of the book."""
    up, down, start = [4, 5, 5, 1], [2, 3, 4, 1], [350.0, 400.0, 1100.0, 0.02]
    case = _dispatch.read(CASES / "ww_commitment.m")
    profile = [load / 450.0 for load in _HOURS]
    sienna.load("ww_commitment.m")
    found = sienna.bench.request("POST", f"/sessions/{sienna.session}/uc", {
        "network_model": network, "horizon_h": len(profile), "resolution_min": 60, "series": profile,
        "overrides": {
            key: {"startup_cost": start[i], "min_up_h": up[i], "min_down_h": down[i]}
            for i, key in enumerate(case.gens)
        },
    })
    own = _dispatch.commitment(case, profile, startup=start, min_up=up, min_down=down, **_assumed("sienna", "all_off"))
    free = _dispatch.commitment(case, profile, startup=start, **_assumed("sienna", "all_off"))
    assert own.cost > free.cost + 1.0, "the minimum times have to cost something here"
    sienna.bench.check("uc", "sienna", f"cost with minimum times, {network}", found["cost"]["total"], own.cost,
                       source=_OWN_INTEGER, kind="independent", unit="$", rel=1e-5)


# -- the day-ahead and real-time simulation --------------------------------------------


@pytest.mark.parametrize("before", _STATES)
@pytest.mark.parametrize("network", ["copper_plate", "dc"])
def test_the_simulated_day_is_a_commitment_and_its_dispatch(
    bench: Bench, network: str, before: str
) -> None:
    case = _dispatch.read(CASES / _SMALL)
    bench.open("three buses", _SMALL)
    # Every hour starts below its mean and ends above it, so that the two stages differ.
    hours = [_PROFILE[(hour // 4) % 6] for hour in range(24)]
    quarters = [hour * (0.97 + 0.02 * part) for hour in hours for part in range(4)]
    means = np.reshape(quarters, (24, 4)).mean(axis=1).tolist()
    options = {"load_profile": quarters, "network_model": network, "units_before": before}
    for engine, tables in bench.run("sim", options=options).items():
        study = _study(tables)
        ahead = _dispatch.commitment(case, means, network=network == "dc", **_assumed(engine, before))
        bench.check("sim", engine, f"cost of the day ahead, {network}, {before}", study["summary"]["day_ahead_cost_usd"],
                    ahead.cost, source=_OWN_INTEGER, kind="independent", unit="$", rel=1e-5)
        rows = study["tables"]["commitment"]
        first = min(row["hour"] for row in rows)
        on = np.zeros((24, len(case.gens)), dtype=bool)
        for row in rows:
            on[row["hour"] - first, case.gens.index(row["key"])] = bool(row["on"])
        cost, p = 0.0, np.zeros((96, len(case.gens)))
        for step, factor in enumerate(quarters):
            held = copy.deepcopy(case)
            held.gen[:, 7] = on[step // 4]
            held.cost[:, 5] = 0.0
            real = _dispatch.dispatch(held, [factor], network=network == "dc", step_h=0.25)
            cost, p[step] = cost + real.cost, real.p[0]
        bench.check("sim", engine, f"energy cost of the real time, {network}, {before}",
                    study["summary"]["real_time_cost_usd"], cost, source=_OWN, kind="independent", unit="$",
                    rel=1e-5)
        bench.check("sim", engine, f"output in real time, {network}, {before}",
                    _lines(study, "real_time", case.gens), _by_step(p, case.gens), source=_OWN,
                    kind="independent", unit="MW", abs=0.01)


# -- optimal power flow over a profile -------------------------------------------------


def test_the_series_of_optima_over_a_load_profile(bench: Bench) -> None:
    case = _dispatch.read(CASES / _SMALL)
    bench.open("three buses", _SMALL)
    own = _dispatch.dispatch(case, _PROFILE)
    assert np.isclose(np.abs(own.flow), case.rate).any(), "no rating binds"
    for engine, tables in bench.run("opf_series", options={"load_profile": _PROFILE}).items():
        study = _study(tables)
        bench.check("opf_series", engine, "cost of the horizon", study["summary"]["cost_usd"], own.cost,
                    source=_OWN, kind="independent", unit="$", rel=1e-5)
        bench.check("opf_series", engine, "output of the units", _lines(study, "dispatch", case.gens),
                    _by_step(own.p, case.gens), source=_OWN, kind="independent", unit="MW", abs=0.01)


def test_the_ramps_couple_the_steps_of_the_series(bench: Bench) -> None:
    case = _dispatch.read(CASES / _SMALL)
    bench.open("three buses", _SMALL)
    own = _dispatch.dispatch(case, _PROFILE, ramps=True)
    assert own.cost > _dispatch.dispatch(case, _PROFILE).cost + 1.0, "no ramp binds"
    found = bench.run("opf_series", ["veragrid"], options={"load_profile": _PROFILE},
                      engine_options={"veragrid": {"ramps": True}})
    study = _study(found["veragrid"])
    bench.check("opf_series", "veragrid", "cost of the horizon with ramps", study["summary"]["cost_usd"],
                own.cost, source=_OWN, kind="independent", unit="$", rel=1e-5)
    bench.check("opf_series", "veragrid", "output of the units with ramps",
                _lines(study, "dispatch", case.gens), _by_step(own.p, case.gens), source=_OWN,
                kind="independent", unit="MW", abs=0.01)


def test_each_step_of_a_series_is_the_optimum_of_the_library(bench: Bench) -> None:
    bench.open("pglib_opf_case5_pjm", "pglib5.m")
    for engine, tables in bench.run("opf_series", options={"load_profile": [1.0, 1.0]}).items():
        steps = [row["cost_usd_h"] for row in _study(tables)["tables"]["steps"]]
        bench.check("opf_series", engine, "DC cost of each step", steps, [1.7480e4] * 2, source=_PGLIB,
                    unit="$/h", rel=5e-5)


def test_a_series_that_does_not_hold_the_angle_limits_says_so(bench: Bench) -> None:
    bench.open("two buses with an angle limit", "angle2.m")
    engines = bench.engines("opf_series")
    answer = bench.request("POST", "analyses", {
        "routine": "opf_series", "engines": engines, "options": {"load_profile": [1.0]},
    })
    for row in answer["outcomes"]:
        cost = row["document"]["tables"]["study"]["summary"]["cost_usd"]
        told = any("does not hold that limit: branch:1-2-1" in note for note in row["notes"])
        held = row["engine"] in ("sienna", "veragrid")
        assert told is not held, row["notes"]
        bench.check("opf_series", row["engine"], "cost with the angle limit" if held else "cost without the "
                    "angle limit, as the note says", cost, _ANGLE_DC if held else 1000.0, source=_ANGLE,
                    kind="closed-form", unit="$", abs=0.01)


@pytest.mark.parametrize(
    ("what", "rows"),
    [
        ("a transformer", ["\t1\t2\t0\t1\t0\t900\t0\t0\t0.98\t0\t1\t-30\t30;"]),
        ("two circuits", ["\t1\t2\t0\t2\t0\t900\t0\t0\t0\t0\t1\t-30\t30;"] * 2),
    ],
)
def test_an_angle_limit_an_engine_does_not_hold_is_named(bench: Bench, what: str, rows: list[str]) -> None:
    text = (CASES / "angle2.m").read_text(encoding="utf-8")
    line = "\t1\t2\t0\t1\t0\t900\t0\t0\t0\t0\t1\t-30\t30;"
    assert text.count(line) == 1
    (bench.workspace / "angle2_other.m").write_text(text.replace(line, "\n".join(rows)), encoding="utf-8")
    bench.request("POST", "case", {"primary_path": "angle2_other.m", "addfiles": None})
    bench.system = f"two buses with an angle limit across {what}"
    answer = bench.request("POST", "analyses", {
        "routine": "opf_series", "engines": bench.engines("opf_series"), "options": {"load_profile": [1.0]},
    })
    for row in answer["outcomes"]:
        told = any("does not hold that limit: branch:1-2-1" in note for note in row["notes"])
        # Two circuits of 2 pu are the line of 1 pu, and these two hold the limit across them.
        held = row["engine"] in ("sienna", "veragrid") and what == "two circuits"
        assert told is not held, row["notes"]
        bench.check("opf_series", row["engine"], f"cost {'with' if held else 'without'} the angle limit "
                    f"across {what}", row["document"]["tables"]["study"]["summary"]["cost_usd"],
                    _ANGLE_DC if held else 1000.0, unit="$", abs=0.01, kind="closed-form",
                    source=_ANGLE if held else "the whole load from the unit at 10 $/MWh")


@pytest.mark.parametrize("ratio", ["0", "0.98"], ids=["a line", "a transformer"])
@pytest.mark.parametrize("routine", ["opf", "opf_series", "uc"])
def test_no_engine_holds_an_angle_the_case_does_not_limit(bench: Bench, routine: str, ratio: str) -> None:
    """100 MW over 7 pu is 7 rad: PowerSimulations stops a transformer at 90 degrees of its own,
    and VeraGrid a bus at one turn."""
    text = (CASES / "angle2.m").read_text(encoding="utf-8")
    line = "\t1\t2\t0\t1\t0\t900\t0\t0\t0\t0\t1\t-30\t30;"
    assert text.count(line) == 1
    far = f"\t1\t2\t0\t7\t0\t900\t0\t0\t{ratio}\t0\t1\t0\t0;"
    (bench.workspace / "angle2_far.m").write_text(text.replace(line, far), encoding="utf-8")
    bench.request("POST", "case", {"primary_path": "angle2_far.m", "addfiles": None})
    bench.system = f"two buses 7 pu apart, ratio {ratio}"
    answer = bench.request("POST", "analyses", {
        "routine": routine, "engines": bench.engines(routine),
        "options": {"network_model": "dc"} | ({} if routine == "opf" else {"load_profile": [1.0]}),
    })
    assert answer["outcomes"]
    for row in answer["outcomes"]:
        tables = row["document"]["tables"]
        cost = tables["opf"]["objective_usd_h"] if routine == "opf" else tables["study"]["summary"]["cost_usd"]
        bench.check(routine, row["engine"], "cost with 7 rad across the branch", cost, 1000.0, unit="$",
                    abs=0.01, kind="closed-form", source="the whole load from the unit at 10 $/MWh")


# -- storage ---------------------------------------------------------------------------


def _battery(end: float | None) -> _dispatch.Storage:
    return _dispatch.Storage(bus=2, power=30.0, energy=60.0, start=30.0, efficiency=0.9, end=end)


@pytest.mark.parametrize("network", ["dc", "no_limits"])
def test_the_stochastic_dispatch_of_one_future_is_a_linear_program(bench: Bench, network: str) -> None:
    case = _dispatch.read(CASES / _SMALL)
    bench.open("three buses", _SMALL)
    # Nothing is asked of the energy at the end, so the battery may end empty.
    own = _dispatch.dispatch(case, _PROFILE, storage=[_battery(0.0)], network=network == "dc")
    found = bench.run("sddp", options={"load_profile": _PROFILE, "storage": [_BATTERY]},
                      engine_options={"veragrid": {"network": network}})
    for engine, tables in found.items():
        study = _study(tables)
        for quantity in ("cost_usd", "lower_bound_usd"):
            bench.check("sddp", engine, f"{quantity.removesuffix('_usd')}, {network}", study["summary"][quantity],
                        own.cost, source=_OWN, kind="independent", unit="$", rel=1e-4)


def test_the_storage_dispatch_of_the_optimiser(bench: Bench) -> None:
    case = _dispatch.read(CASES / _SMALL)
    bench.open("three buses", _SMALL)
    own = _dispatch.dispatch(case, _PROFILE, storage=[_battery(None)])
    alone = _dispatch.dispatch(case, _PROFILE)
    assert own.cost < alone.cost - 1.0, "the battery does nothing"
    options = {"load_profile": _PROFILE, "storage": [_BATTERY]}
    for engine, tables in bench.run("storage_dispatch", options=options).items():
        study = _study(tables)
        for quantity, value in (("cost_usd", own.cost), ("cost_without_usd", alone.cost)):
            bench.check("storage_dispatch", engine, quantity.removesuffix("_usd"), study["summary"][quantity],
                        value, source=_OWN, kind="independent", unit="$", rel=1e-4)
        energy = [row["energy_mwh"] for row in study["tables"]["storage"]]
        assert max(energy) == pytest.approx(60.0, abs=0.01), "the battery is never full"
