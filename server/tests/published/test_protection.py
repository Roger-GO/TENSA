"""Overcurrent relays: the currents they see, the curves of IEC and IEEE, and their order."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pytest

from tests.published._bench import CASES, Bench
from tests.published._network import Network

pytestmark = pytest.mark.integration

_IEC = "IEC 60255-151, annex A: t = TMS k / (M^alpha - 1); k, alpha = {}, {}"
_IEEE = "IEEE C37.112: t = TD (A / (M^p - 1) + B); A, B, p = {}, {}, {}"
_TABLE_IEC = "Schneider Electric ADVC3 Operations Manual, appendix D, IEC 255 inverse time tables, M = {}"
_TABLE_IEEE = "GE B30 instruction manual, IEEE curve trip times, TDM = 1, M = {}; constants of IEEE C37.112"
#: k and alpha by the study's names.
_K = {"standard": (0.14, 0.02), "very": (13.5, 1.0), "extremely": (80.0, 2.0)}


def _branch_currents(network: Network, z: np.ndarray, before: np.ndarray, fault: int, volts: complex) -> dict[
    tuple[str, str], float
]:
    """The current at each branch end in kA during a bolted three-phase fault, by superposition."""
    place = network.index[fault]
    after = before - z[:, place] * volts / z[place, place]
    found = {}
    for branch in network.branches:
        ends = [network.index[branch.f], network.index[branch.t]]
        current = np.abs(branch.pi() @ after[ends])
        for end, bus, value in zip(("from", "to"), (branch.f, branch.t), current, strict=True):
            found[branch.key, end] = float(value) * network.kiloamperes(bus)
    return found


def test_the_currents_and_the_times_of_the_relays(bench: Bench) -> None:
    """The five-bus network carries nothing before the fault, so each relay sees the fault alone."""
    network = Network.read(CASES / "nptel5.raw")
    bench.open("Five buses (NPTEL)", "nptel5.raw", "nptel5.dyr")
    for engine in bench.engines("protection"):
        iec = engine == "pandapower"
        if iec:
            # At a rated power factor of 1, K_G = c. K_T = 0.95 c / (1 + 0.6 x_T).
            z = network.zbus(1, machine_factor=lambda _: 1.1,
                             transformer_factor=lambda b: 1.045 / (1.0 + 0.6 * b.z.imag))
            expected = _iec_branch_currents(network, z, 5, {})
        else:
            expected = _branch_currents(network, network.zbus(), np.ones(5, dtype=complex), 5, 1.0)
        # The line between buses 3 and 4 has the same voltage at both ends and carries nothing.
        expected = {place: value for place, value in expected.items() if value > 1e-9}
        for multiple, published in ((2.0, {"standard": 10.03, "very": 13.50, "extremely": 26.67}),
                                    (5.0, {"standard": 4.28}), (10.0, {"very": 1.50})):
            for curve, (k, alpha) in _K.items():
                rows = [{"key": key, "end": end, "curve": curve, "pickup_ka": value / multiple, "time_multiplier": 1.0}
                        for (key, end), value in expected.items()]
                tables = bench.run("protection", engines=[engine], options={"relays": rows, "fault_bus": "bus:5"},
                                   engine_options={engine: {"rated_power_factor": 1.0}} if iec else {})[engine]
                found = tables["study"]["tables"]["relays"]
                bench.check("protection", engine, "current at each branch end",
                            {(r["key"], r["end"]): r["current_ka"] for r in found}, expected, unit="kA", rel=1e-6,
                            kind="closed-form", source="Zbus of the network by superposition"
                            + (", with the factors of IEC 60909-0" if iec else ""))
                times = [row["trip_time_s"] for row in found]
                bench.check("protection", engine, f"{curve} inverse at {multiple:g} times the pick-up", times,
                            [k / (multiple**alpha - 1.0)] * len(times), unit="s", rel=1e-5, kind="closed-form",
                            source=_IEC.format(k, alpha))
                if curve in published:
                    bench.check("protection", engine, f"{curve} inverse, printed time", times,
                                [published[curve]] * len(times), unit="s", abs=0.005 + 1e-4,
                                source=_TABLE_IEC.format(multiple))


def test_a_relay_below_its_pick_up_does_not_trip_and_the_multiplier_scales_the_time(bench: Bench) -> None:
    """A loaded network with taps: the current before the fault is in what VeraGrid's relays see."""
    network = Network.read(CASES / "mesh6.raw")
    bench.open("Six buses with taps, a shifter and parallel circuits", "mesh6.raw", "mesh6.dyr")
    v = network.power_flow()
    place = network.index[5]
    own, rating = {1: 0.25, 2: 0.20}, {"branch:3-1-1": 2.5, "branch:4-2-1": 1.5}
    sine = math.sqrt(1.0 - 0.85**2)
    # pandapower leaves the phase shifts out, and says so.
    flat = network.unshifted()
    iec = flat.zbus(
        1, charging=False, machine_factor=lambda u: 1.1 / (1.0 + own[u.bus] * sine),
        transformer_factor=lambda b: 1.045 / (1.0 + 0.6 * b.z.imag * rating.get(b.key, 1.0)))
    for engine in bench.engines("protection"):
        if engine == "veragrid":
            expected = _branch_currents(network, network.zbus(1, shunts=True), v, 5, v[place])
        else:
            expected = _iec_branch_currents(flat, iec, 5, rating)
        rows = [{"key": key, "end": end, "curve": "very", "pickup_ka": value * (0.25 if n % 2 else 1.02),
                 "time_multiplier": 0.3} for n, ((key, end), value) in enumerate(expected.items())]
        found = bench.run("protection", engines=[engine], options={"relays": rows, "fault_bus": "bus:5"},
                          engine_options={"pandapower": {"rated_power_factor": 0.85}} if engine == "pandapower" else {}
                          )[engine]["study"]["tables"]["relays"]
        bench.check("protection", engine, "current at each branch end",
                    {(r["key"], r["end"]): r["current_ka"] for r in found}, expected, unit="kA", rel=1e-5,
                    kind="independent", source="superposition on Zbus, tests/published/_network.py")
        assert [row["trips"] for row in found] == [bool(n % 2) for n in range(len(found))]
        times = [row["trip_time_s"] for row in found if row["trips"]]
        bench.check("protection", engine, "very inverse at 4 times the pick-up, multiplier 0.3", times,
                    [0.3 * 13.5 / 3.0] * len(times), unit="s", rel=1e-4, kind="closed-form", source=_IEC.format(13.5, 1))


def _iec_branch_currents(
    network: Network, z: np.ndarray, fault: int, rating: dict[str, float]
) -> dict[tuple[str, str], float]:
    """What each branch carries of the current of IEC 60909: the source at the fault alone."""
    place = network.index[fault]
    volts = z[:, place] * 1.1 / z[place, place]
    found = {}
    for branch in network.branches:
        ends = [network.index[branch.f], network.index[branch.t]]
        factor = 1.045 / (1.0 + 0.6 * branch.z.imag * rating.get(branch.key, 1.0)) if branch.transformer else 1.0
        current = np.abs(branch.pi(branch.z * factor, 0.0) @ volts[ends])
        for end, bus, value in zip(("from", "to"), (branch.f, branch.t), current, strict=True):
            found[branch.key, end] = float(value) * network.kiloamperes(bus)
    return found


# ---- the order of operations ------------------------------------------------------------------

_CURVES: dict[str, tuple[float, float, float]] = {
    # A or k, B, p or alpha
    "IEC standard inverse": (0.14, 0.0, 0.02), "IEC very inverse": (13.5, 0.0, 1.0),
    "IEC extremely inverse": (80.0, 0.0, 2.0), "IEC long-time inverse": (120.0, 0.0, 1.0),
    "IEC short-time inverse": (0.05, 0.0, 0.04), "IEEE moderately inverse": (0.0515, 0.114, 0.02),
    "IEEE very inverse": (19.61, 0.491, 2.0), "IEEE extremely inverse": (28.2, 0.1217, 2.0),
}
#: Printed at twice the pick-up with a dial of 1.
_PRINTED = {"IEC standard inverse": 10.03, "IEC very inverse": 13.50, "IEC extremely inverse": 26.67,
            "IEEE moderately inverse": 3.803, "IEEE very inverse": 7.028, "IEEE extremely inverse": 9.522}


def _relay(name: str, branch: str, end: str, pickup: float, **more: Any) -> dict[str, Any]:
    return {"name": name, "branch": branch, "end": end, "pickup_ka": pickup, "time_dial": 1.0,
            "curve": "IEC standard inverse", "breaker_s": 0.05, **more}


def _events(tables: dict[str, Any], kind: str) -> dict[str, float]:
    return {row["relay"]: row["t_s"] for row in tables["study"]["tables"]["events"] if row["event"] == kind}


def test_every_curve_at_twice_its_pick_up(bench: Bench) -> None:
    network = Network.read(CASES / "nptel5.raw")
    bench.open("Five buses (NPTEL)", "nptel5.raw", "nptel5.dyr")
    # From bus 3 the line to bus 5 carries half of 1 / 0.175 pu.
    current = 0.5 / 0.175 * network.kiloamperes(5)
    for curve, (k, b, p) in _CURVES.items():
        for engine, tables in bench.run("protection_sequence", options={
            "relays": [_relay("R", "branch:3-5-1", "from", current / 2.0, curve=curve)], "fault_bus": "bus:5",
        }).items():
            time = _events(tables, "relay trips")["R"]
            source = (_IEEE.format(k, b, p) if curve.startswith("IEEE") else _IEC.format(k, p))
            bench.check("protection_sequence", engine, f"{curve} at twice the pick-up", time,
                        k / (2.0**p - 1.0) + b, unit="s", rel=1e-5, kind="closed-form", source=source)
            if curve in _PRINTED:
                printed = _PRINTED[curve]
                table = _TABLE_IEEE if curve.startswith("IEEE") else _TABLE_IEC
                bench.check("protection_sequence", engine, f"{curve}, printed time", time, printed, unit="s",
                            abs=0.0006 if curve.startswith("IEEE") else 0.0051, source=table.format(2))


def test_the_second_relay_goes_on_with_the_current_the_first_breaker_leaves(bench: Bench) -> None:
    """Two lines feed bus 5. Once one has opened the other carries more, and its disc runs faster.

    Before: each 0.5 / 0.175 pu. After line 3-5 is open: 1 / Z, with the network of the four
    branches left. A disc turns by dt / t(I), and trips when the turns add up to 1.
    """
    network = Network.read(CASES / "nptel5.raw")
    bench.open("Five buses (NPTEL)", "nptel5.raw", "nptel5.dyr")
    base = network.kiloamperes(5)
    before = 0.5 / 0.175 * base
    z = network.without("branch:3-5-1").zbus()[4, 4]
    after = float(1.0 / abs(z)) * base

    def standard(current: float, dial: float) -> float:
        return dial * 0.14 / ((current / 1.0) ** 0.02 - 1.0) if current > 1.0 else math.inf

    pickup = before / 3.0
    fast, slow = 0.1, 0.25
    first = standard(3.0, fast)
    opens = first + 0.05
    second = opens + (1.0 - opens / standard(3.0, slow)) * standard(after / pickup, slow)
    for engine, tables in bench.run("protection_sequence", options={"fault_bus": "bus:5", "relays": [
        _relay("A", "branch:3-5-1", "from", pickup, time_dial=fast),
        _relay("B", "branch:4-5-1", "from", pickup, time_dial=slow),
    ]}).items():
        bench.check("protection_sequence", engine, "trip times of the two relays", _events(tables, "relay trips"),
                    {"A": first, "B": second}, unit="s", rel=1e-5, kind="closed-form",
                    source="travel of an inverse-time disc by sum of dt / t(I), IEC 60255-151 standard inverse")
        rows = [r for r in tables["study"]["tables"]["events"] if r["event"] == "breaker opens"]
        bench.check("protection_sequence", engine, "fault current after each breaker",
                    [row["fault_ka"] for row in rows], [after, 0.0], unit="kA", rel=1e-6, abs=1e-9,
                    kind="closed-form", source="Zbus of the network without the open lines")
        bench.check("protection_sequence", engine, "time the fault is cleared",
                    tables["study"]["summary"]["clearing_s"], second + 0.05, unit="s", rel=1e-5,
                    kind="closed-form", source="the second trip and its breaker time")


def test_definite_time_and_reclosing(bench: Bench) -> None:
    """A fault that goes away while the breaker is open: it closes again and stays closed."""
    bench.open("Five buses (NPTEL)", "nptel5.raw", "nptel5.dyr")
    shared = {"curve": "Definite time", "time_dial": None}
    for engine, tables in bench.run("protection_sequence", options={"fault_bus": "bus:5", "fault_clears_s": 0.6, "relays": [
        _relay("A", "branch:3-5-1", "from", 0.1, delay_s=0.3, recloses=1, dead_time_s=0.5, reclaim_s=5.0, **shared),
        _relay("B", "branch:4-5-1", "from", 0.1, delay_s=0.4, **shared),
    ]}).items():
        for kind, expected in (("relay trips", {"A": 0.3, "B": 0.4}), ("breaker opens", {"A": 0.35, "B": 0.45}),
                               ("breaker closes", {"A": 0.85})):
            bench.check("protection_sequence", engine, kind, _events(tables, kind), expected, unit="s", abs=1e-9,
                        kind="closed-form", source="sum of the delay, the breaker time and the dead time given")
