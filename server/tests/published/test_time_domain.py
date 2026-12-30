"""Swings after a fault, a line trip, a unit trip and a load step.

The critical clearing time comes from the equal-area criterion, and the curves from the swing
equations integrated by a Runge-Kutta program of order 8 that shares no code with an engine.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pytest

import tensa
from tests.published._bench import CASES, Bench
from tests.published._network import Classical, Network, swing
from tests.published._round_rotor import RoundRotor, with_load

pytestmark = pytest.mark.integration

_KUNDUR = (
    "Kundur, Power System Stability and Control, Example 13.1, as worked in EE549 (IIT Patna), slides 18-23, "
    "https://www.iitp.ac.in/~siva/2022/ee549/Transient_Stability.pdf"
)
_SWING = "swing equations by DOP853, tests/published/_network.py"
_BOLTED = 1e8 + 0j


def _run(bench: Bench, engines: Sequence[str], t_end: float, step: float, disturbances: list[dict[str, Any]],
         load_model: str = "impedance") -> dict[str, tuple[dict[tuple[str, str], tuple[np.ndarray, np.ndarray]], Any]]:
    answer = bench.request("POST", "analyses", {
        "routine": "tds", "engines": list(engines), "options": {"t_end": t_end, "step": step},
        "disturbances": disturbances, "load_model": load_model})
    found = {}
    for outcome in answer["outcomes"]:
        assert outcome["ran"], (outcome["engine"], outcome["problem"])
        series = {(s["quantity"], s["of"]): (np.array(s["t"]), np.array(s["y"], dtype=float))
                  for s in outcome["document"]["series"]}
        found[outcome["engine"]] = (series, outcome["notes"])
    return found


def _spread(series: dict[tuple[str, str], tuple[np.ndarray, np.ndarray]], first: int, second: int) -> tuple[
    np.ndarray, np.ndarray
]:
    """The angle of one machine less that of another, in degrees."""
    t, a = series["rotor_angle", f"gen:{first}-1"]
    _, b = series["rotor_angle", f"gen:{second}-1"]
    return t, np.degrees(a - b)


def test_the_critical_clearing_time_of_kundurs_example(bench: Bench) -> None:
    network = Network.read(CASES / "kundur13_1.raw")
    e = network.internal()
    start = float(np.angle(e[0]) - np.angle(e[1]))
    top = abs(e[0]) * abs(e[1]) / (0.3 + 0.15 + 0.5)
    last = math.pi - math.asin(0.9 / top)
    critical = math.acos(0.9 / top * (last - start) + math.cos(last))
    assert math.degrees(critical) == pytest.approx(52.24, abs=0.05)  # the angle in print
    time = math.sqrt(4.0 * 3.5 * (critical - start) / (2.0 * math.pi * 60.0 * 0.9))
    bench.open("Kundur's Example 13.1", "kundur13_1.raw", "kundur13_1.dyr")
    engines = bench.engines("tds")
    peaks: dict[str, dict[float, float]] = {engine: {} for engine in engines}
    # Cleared 0.08 s after the fault it holds, at 0.09 s it does not (in print). The other two
    # are half a millisecond either side of the critical time.
    for cleared in (0.08, 0.09, round(time - 0.0005, 4), round(time + 0.0005, 4)):
        found = _run(bench, engines, 1.5, 0.001, [
            {"kind": "bus_fault", "bus": "bus:2", "r_pu": 0.0, "x_pu": 0.0, "t_on": 0.1, "t_clear": 0.1 + cleared},
            {"kind": "branch_trip", "target": "branch:2-3-2", "t": 0.1 + cleared}])
        for engine, (series, _notes) in found.items():
            t, spread = _spread(series, 1, 3)
            if cleared == 0.08:
                bench.check("tds", engine, "rotor angle before the fault", float(spread[0]), 41.77, unit="deg",
                            abs=0.01, source=_KUNDUR)
            peaks[engine][cleared] = float(np.nanmax(spread))
    stable = {0.08: True, 0.09: False, round(time - 0.0005, 4): True, round(time + 0.0005, 4): False}
    for engine in engines:
        held = {cleared: float(peak < 180.0) for cleared, peak in peaks[engine].items()}
        bench.check("tds", engine, "keeps in step when cleared at 0.08 s, and not at 0.09 s",
                    {c: held[c] for c in (0.08, 0.09)}, {0.08: 1.0, 0.09: 0.0}, source=_KUNDUR)
        bench.check("tds", engine, f"critical clearing time {time:.4f} s within half a millisecond", held,
                    {c: float(s) for c, s in stable.items()}, kind="closed-form",
                    source="equal-area criterion, t = sqrt(4 H (d_c - d_0) / (w0 P_m))")


def test_the_largest_swing_by_equal_areas(bench: Bench) -> None:
    """After a fault of 0.07 s the angle stops where the areas are equal."""
    network = Network.read(CASES / "kundur13_1.raw")
    e = network.internal()
    start = float(np.angle(e[0]) - np.angle(e[1]))
    top = abs(e[0]) * abs(e[1]) / 0.95
    cleared = start + 2.0 * math.pi * 60.0 * 0.9 * 0.07**2 / (4.0 * 3.5)
    low, high = cleared, math.pi - math.asin(0.9 / top)
    for _ in range(60):
        middle = 0.5 * (low + high)
        gained = 0.9 * (middle - start) + top * (math.cos(middle) - math.cos(cleared))
        low, high = (middle, high) if gained > 0.0 else (low, middle)
    bench.open("Kundur's Example 13.1", "kundur13_1.raw", "kundur13_1.dyr")
    found = _run(bench, bench.engines("tds"), 1.5, 0.001, [
        {"kind": "bus_fault", "bus": "bus:2", "r_pu": 0.0, "x_pu": 0.0, "t_on": 0.1, "t_clear": 0.17},
        {"kind": "branch_trip", "target": "branch:2-3-2", "t": 0.17}])
    for engine, (series, _notes) in found.items():
        bench.check("tds", engine, "largest rotor angle", float(np.nanmax(_spread(series, 1, 3)[1])),
                    math.degrees(low), unit="deg", abs=0.3, kind="closed-form", source="equal-area criterion")


def _stages(network: Network, what: str) -> tuple[list[dict[str, Any]], list[tuple[float, Classical]]]:
    """The disturbances of a run and the networks of the independent one."""
    v = network.power_flow()
    whole = network.classical(v=v)
    if what == "fault":
        line = network.without("branch:5-7-1")
        return ([{"kind": "bus_fault", "bus": "bus:7", "r_pu": 0.0, "x_pu": 0.0, "t_on": 0.1, "t_clear": 0.1 + 5 / 60},
                 {"kind": "branch_trip", "target": "branch:5-7-1", "t": 0.1 + 5 / 60}],
                [(0.0, whole), (0.1, network.classical({7: _BOLTED}, v)), (0.1 + 5 / 60, line.classical(v=v))])
    if what == "line trip":
        return ([{"kind": "branch_trip", "target": "branch:4-6-1", "t": 0.1}],
                [(0.0, whole), (0.1, network.without("branch:4-6-1").classical(v=v))])
    if what == "unit trip":
        return ([{"kind": "gen_trip", "target": "gen:3-1", "t": 0.1}],
                [(0.0, whole), (0.1, network.classical(v=v, out=(3,)))])
    return ([{"kind": "load_step", "target": "load:5-1", "t": 0.1, "p_mw": 160.0, "q_mvar": 60.0}],
            [(0.0, whole), (0.1, with_load(network, 5, 1.60 + 0.60j).classical(v=v))])


@pytest.mark.parametrize("what", ["fault", "line trip", "unit trip", "load step"])
def test_the_swings_of_the_classical_nine_bus_system(bench: Bench, what: str) -> None:
    network = Network.read(CASES / "wscc9_classical.raw", CASES / "wscc9_damped.dyr")
    disturbances, stages = _stages(network, what)
    bench.open("WSCC 9, classical", "wscc9_classical.raw", "wscc9_damped.dyr")
    e = network.internal()
    for engine, (series, _notes) in _run(bench, bench.engines("tds"), 2.0, 1 / 480, disturbances).items():
        t = series["rotor_angle", "gen:1-1"][0]
        _, angles, speeds = swing(stages, e, 2.0, t)
        for second, column in ((2, 1), (3, 2)):
            if what == "unit trip" and second == 3:
                continue
            _, spread = _spread(series, second, 1)
            expected = np.degrees(angles[:, column] - angles[:, 0])
            reach = float(np.ptp(expected))
            bench.check("tds", engine, f"angle of machine {second} against machine 1, {what}", list(spread),
                        [float(x) for x in expected], unit="deg", abs=0.01 * reach + 0.02, kind="independent",
                        source=_SWING)
        for number, column in ((1, 0), (2, 1)):
            found = series["rotor_speed", f"gen:{number}-1"][1]
            expected = 1.0 + speeds[:, column]
            bench.check("tds", engine, f"speed of machine {number}, {what}", list(found), [float(x) for x in expected],
                        unit="pu", abs=0.015 * float(np.ptp(expected)) + 2e-6, kind="independent", source=_SWING)


def test_the_nine_bus_example_case_stays_in_step(bench: Bench) -> None:
    """The case TENSA ships, with the book's fault at bus 7 cleared by opening 5-7, for 10 s.

    Its data are those of ``wscc9_classical`` with no damping. A bus left with no voltage after
    the fault would let machine 2 run away here.
    """
    file = Path(tensa.__file__).parent / "examples" / "cases" / "wscc9.xlsx"
    network = Network.read(CASES / "wscc9_classical.raw", CASES / "wscc9_classical.dyr")
    v, e = network.power_flow(), network.internal()
    line = network.without("branch:5-7-1")
    stages = [(0.0, network.classical(v=v)), (1.0, network.classical({7: 1.0 / 1e-4j}, v)), (1.083, line.classical(v=v))]
    bench.open("WSCC 9, the example case", file)
    found = _run(bench, bench.engines("tds"), 10.0, 1 / 120, [
        {"kind": "bus_fault", "bus": "bus:7", "r_pu": 0.0, "x_pu": 1e-4, "t_on": 1.0, "t_clear": 1.083},
        {"kind": "branch_trip", "target": "branch:5-7-1", "t": 1.083}])
    for engine, (series, _notes) in found.items():
        t = series["rotor_angle", "gen:1-1"][0]
        _, angles, speeds = swing(stages, e, 10.0, t)
        for second, column in ((2, 1), (3, 2)):
            expected = np.degrees(angles[:, column] - angles[:, 0])
            assert expected.max() < 120.0
            bench.check("tds", engine, f"angle of machine {second} against machine 1, 10 s", list(_spread(series, second, 1)[1]),
                        [float(x) for x in expected], unit="deg", abs=0.01 * float(np.ptp(expected)) + 0.02,
                        kind="independent", source=_SWING)
        for number in (1, 2, 3):
            expected = 1.0 + speeds[:, number - 1]
            bench.check("tds", engine, f"speed of machine {number}, 10 s", list(series["rotor_speed", f"gen:{number}-1"][1]),
                        [float(x) for x in expected], unit="pu", abs=0.015 * float(np.ptp(expected)), kind="independent",
                        source=_SWING)


def test_the_swings_of_round_rotor_machines(bench: Bench) -> None:
    """Kundur's two areas: a fault at bus 8 cleared by opening one circuit to bus 9."""
    raw, dyr = CASES / "kundur12_6.raw", CASES / "kundur12_6.dyr"
    program = RoundRotor.read(raw, dyr)
    whole = program.network
    bench.open("Kundur's two areas", raw, dyr)
    found = _run(bench, bench.engines("tds"), 4.0, 1 / 480, [
        {"kind": "bus_fault", "bus": "bus:8", "r_pu": 0.0, "x_pu": 0.0, "t_on": 0.1, "t_clear": 0.15},
        {"kind": "branch_trip", "target": "branch:8-9-2", "t": 0.15}])
    for engine, (series, _notes) in found.items():
        t = series["rotor_angle", "gen:1-1"][0]
        angles, _speeds = program.simulate(
            [(0.0, whole, {}), (0.1, whole, {8: _BOLTED}), (0.15, whole.without("branch:8-9-2"), {})], t)
        for number in (2, 3, 4):
            expected = np.degrees(angles[:, number - 1] - angles[:, 0])
            bench.check("tds", engine, f"angle of machine {number} against machine 1", list(_spread(series, number, 1)[1]),
                        [float(x) for x in expected], unit="deg", abs=0.01 * float(np.ptp(expected)) + 0.02,
                        kind="independent", source="GENROU by DOP853, tests/published/_round_rotor.py")
