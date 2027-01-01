"""Electromagnetic transients of small circuits whose waveforms and modes have a formula."""

from __future__ import annotations

import cmath
import math

import numpy as np
import pytest

from tests.published._bench import CASES, Bench
from tests.published._network import Network

pytestmark = pytest.mark.integration

_RATIOS = {"line_r0_r1": 1.0, "line_x0_x1": 1.0, "line_b0_b1": 1.0, "transformer_connection": "YNyn",
           "transformer_x0_x1": 1.0, "machine_x2_x1": 1.0, "machine_x0_x1": 1.0}
_FAULT_PU = 1e-4  # the resistance of the fault, which the answer states


def test_the_offset_current_of_a_fault_at_the_end_of_a_line(bench: Bench) -> None:
    """A source behind R and L, a line of another R and L, and a fault at its far end.

    The current is the power-frequency one less what it would have been at the instant of the
    fault, which dies out with L / R. The voltage between source and line is the line's R i + L
    di/dt, and keeps a part of the offset because the two time constants differ.
    """
    network = Network.read(CASES / "rl2.raw")
    omega = 2.0 * math.pi * network.hz
    source, line = network.machines[0].z, network.branches[0].z
    bench.open("A source and a line, 50 Hz", "rl2.raw", "rl2.dyr")
    start, end = 0.02, 0.2
    rest = 1.05 * cmath.exp(1j * math.radians(20.0))
    through = line + _FAULT_PU
    phasor = rest / (source + through)
    decay = (source + through).real * omega / (source + through).imag
    short = bench.run("short_circuit", engines=["veragrid"], options={"buses": ["bus:2"]})["veragrid"]
    ik = short["short_circuit"]["buses"][0]["ik_ka"] / network.kiloamperes(2)
    for engine in bench.engines("emt"):
        answer = bench.request("POST", "analyses", {"routine": "emt", "engines": [engine], "options": {
            **_RATIOS, "t_end": end, "step": 2e-5, "fault_bus": "bus:2", "fault_start": start, "fault_end": 1.0,
            "record_buses": ["bus:1"]}})
        outcome = answer["outcomes"][0]
        assert outcome["ran"], outcome["problem"]
        curves = outcome["document"]["tables"]["study"]["curves"]["voltage"]
        times = np.array(curves["x"])
        inside = times > start + 1e-4
        last = times > end - 0.04 - 1e-9
        for k, phase in enumerate("abc"):
            # A phase starts at |V| sin(angle), which is the imaginary part of its phasor.
            here = phasor * cmath.exp(-2j * math.pi * k / 3.0)
            offset = -(here * cmath.exp(1j * omega * start)).imag * np.exp(-decay * (times - start))
            tail = (through.real - through.imag / omega * decay) * offset
            expected = (through * here * np.exp(1j * omega * times)).imag + tail
            found = np.array(curves["lines"][f"bus:1|{phase}"])
            bench.check("emt", engine, f"voltage at the head of the faulted line, phase {phase}",
                        [float(x) for x in found[inside]], [float(x) for x in expected[inside]], unit="pu", abs=5e-4,
                        kind="closed-form",
                        source="i(t) = Im(I e^jwt) - Im(I e^jwt0) e^(-R/L (t - t0)), v = R i + L di/dt")
            # Two whole cycles, once the offset is taken off, give the size of the wave alone.
            size = 2.0 * abs(np.mean((found - tail)[last] * np.exp(-1j * omega * times[last])))
            bench.check("emt", engine, f"power-frequency voltage, phase {phase}, from the short circuit", float(size),
                        ik * abs(line), unit="pu", rel=2e-3, kind="closed-form",
                        source="initial current of the short_circuit study times the impedance of the line")


@pytest.mark.parametrize("zero", [1.0, 2.5])
def test_the_modes_of_a_line_and_a_capacitor(bench: Bench, zero: float) -> None:
    """One loop of R, L and C in each phase: s^2 + s R / L + 1 / (L C) = 0.

    With another reactance to the zero sequence, one of the three loops has that one's R and L.
    """
    network = Network.read(CASES / "rlc2.raw")
    omega = 2.0 * math.pi * network.hz
    z = network.machines[0].z + network.branches[0].z
    c = network.shunts[2].imag / omega
    bench.open("A source, a line and a capacitor, 50 Hz", "rlc2.raw", "rlc2.dyr")
    modes: list[complex] = []
    for x in (z.imag, z.imag, z.imag * zero):
        inductance = x / omega
        half = z.real / (2.0 * inductance)
        ring = math.sqrt(1.0 / (inductance * c) - half**2)
        modes += [complex(-half, ring), complex(-half, -ring)]
    modes.sort(key=lambda m: (m.real, m.imag))
    options = {**_RATIOS, "line_x0_x1": zero, "machine_x0_x1": zero}
    for engine, tables in bench.run("emt_eig", options=options).items():
        rows = tables["study"]["tables"]["modes"]
        found = sorted((complex(r["real"], r["imag"]) for r in rows if r["imag"]), key=lambda m: (round(m.real, 6), m.imag))
        for part in ("real", "imag"):
            bench.check("emt_eig", engine, f"{part} parts of the modes, X0/X1 = {zero}",
                        [getattr(m, part) for m in found], [getattr(m, part) for m in modes],
                        unit="1/s", abs=1e-3, rel=1e-5, kind="closed-form", source="s^2 + s R/L + 1/(L C) = 0")
        ring = [r for r in rows if r["imag"] > 0]
        bench.check("emt_eig", engine, f"damping of the modes, X0/X1 = {zero}", sorted(r["damping_pct"] for r in ring),
                    sorted(-100.0 * m.real / abs(m) for m in modes if m.imag > 0), unit="%", rel=1e-4,
                    kind="closed-form", source="-Re(s) / |s|")
