"""Modes of the WSCC nine-bus system, of one machine on an infinite bus and of two areas."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pytest

from tests.published._bench import CASES, Bench
from tests.published._network import Network
from tests.published._round_rotor import RoundRotor

pytestmark = pytest.mark.integration

_NPTEL = (
    "NPTEL 108107028 Computer Aided Power System Analysis (IIT Roorkee), module 6, lecture 8, table {}, "
    "https://archive.nptel.ac.in/content/storage2/courses/108107028/module6/lecture8/lecture8.pdf"
)
_KUNDUR = (
    "Kundur, Power System Stability and Control, Example 12.6 with manual excitation, as given in table 1 of "
    "arXiv 1909.02227"
)
_KUNDUR_DATA = "machine and network data of https://colib.net/testCases/kundur_two_area_system/index.html"


def _modes(tables: dict[str, Any], least: float = 0.5) -> list[complex]:
    """The modes that swing, one of each pair, from the slowest up."""
    rows = tables["eig"]["eigenvalues"]
    return sorted((complex(r["re"], r["im"]) for r in rows if r["im"] > least), key=lambda z: z.imag)


def test_the_classical_nine_bus_system(bench: Bench) -> None:
    """The source gives four decimals of the undamped pair and of the damped one."""
    for files, table, modes in (
        ("wscc9_classical", "6.26", [8.6898j, 13.3602j]),
        ("wscc9_damped", "6.27", [-0.0970 + 8.6893j, -0.0844 + 13.3599j]),
    ):
        bench.open("WSCC 9, classical", "wscc9_classical.raw", f"{files}.dyr")
        for engine, tables in bench.run("eig").items():
            found = _modes(tables)
            bench.check("eig", engine, "frequencies of the swing modes", [z.imag for z in found],
                        [z.imag for z in modes], unit="rad/s", abs=2e-3, source=_NPTEL.format(table))
            bench.check("eig", engine, "real parts of the swing modes", [z.real for z in found],
                        [z.real for z in modes], unit="1/s", abs=1e-4, source=_NPTEL.format(table))


def test_one_machine_on_an_infinite_bus(bench: Bench) -> None:
    """The undamped frequency is sqrt(K_S w0 / 2H), with K_S = E' E_B cos(delta) / X."""
    network = Network.read(CASES / "kundur13_1.raw")
    e = network.internal()
    x = 0.3 + 0.15 + 1.0 / (1.0 / 0.5 + 1.0 / 0.93)
    stiffness = abs(e[0]) * abs(e[1]) * math.cos(float(np.angle(e[0]) - np.angle(e[1]))) / x
    bench.open("Kundur's Example 13.1", "kundur13_1.raw", "kundur13_1.dyr")
    for engine, tables in bench.run("eig").items():
        bench.check("eig", engine, "swing of the machine", [z.imag for z in _modes(tables)],
                    [math.sqrt(stiffness * 2.0 * math.pi * 60.0 / 7.0)], unit="rad/s", rel=2e-4, kind="closed-form",
                    source="sqrt(K_S w0 / 2H), K_S = E' E_B cos(delta) / X")


@pytest.mark.parametrize("load_model", ["impedance", "power"])
def test_the_two_areas_of_kundur(bench: Bench, load_model: str) -> None:
    """The book's loads draw a constant active current, which the engines do not offer.

    The independent program is held to the book with the book's loads, and the engines to the
    program with theirs. The book works saturation out by a curve of its own on both axes, which
    moves the damping of the two local modes; the slow mode between the areas is hardly touched.
    """
    raw, dyr = CASES / "kundur12_6.raw", CASES / "kundur12_6.dyr"
    book = [-0.111 + 3.43j, -0.492 + 6.82j, -0.506 + 7.02j]
    own = [z for z in sorted(RoundRotor.read(raw, dyr, 1.0, 2.0).modes(), key=lambda z: z.imag) if z.imag > 0.5]
    assert [z.imag for z in own] == pytest.approx([z.imag for z in book], rel=0.013)
    assert own[0].real == pytest.approx(book[0].real, abs=0.01)
    exponent = 2.0 if load_model == "impedance" else 0.0
    modes = [z for z in sorted(RoundRotor.read(raw, dyr, exponent, exponent).modes(), key=lambda z: z.imag)
             if z.imag > 0.5]
    bench.open("Kundur's two areas", raw, dyr)
    for engine, tables in bench.run("eig", load_model=load_model).items():
        found = _modes(tables)
        for part, unit in (("imag", "rad/s"), ("real", "1/s")):
            bench.check("eig", engine, f"{part} parts of the swing modes, {load_model} loads",
                        [getattr(z, part) for z in found], [getattr(z, part) for z in modes], unit=unit, abs=2e-3,
                        kind="independent", source=f"GENROU linearised in tests/published/_round_rotor.py; {_KUNDUR_DATA}")
        if load_model == "impedance":
            bench.check("eig", engine, "frequencies of the swing modes", [z.imag / (2.0 * math.pi) for z in found],
                        [0.545, 1.087, 1.117], unit="Hz", rel=0.013, source=_KUNDUR)


def test_the_ring_down_of_the_nine_bus_system(bench: Bench) -> None:
    """The modes read off a simulated load step are those of the eigenvalues in print."""
    bench.open("WSCC 9, classical", "wscc9_classical.raw", "wscc9_damped.dyr")
    for engine, tables in bench.run("ring_down", options={"load": "load:5-1", "t_end": 10.0, "load_step_pct": 0.5}).items():
        rows = sorted(tables["study"]["tables"]["modes"], key=lambda r: r["imag"])
        rows = [row for row in rows if row["energy_pct"] > 0.1]
        bench.check("ring_down", engine, "frequencies of the swing modes", [row["imag"] for row in rows],
                    [8.6893, 13.3599], unit="rad/s", rel=1e-3, source=_NPTEL.format("6.27"))
        bench.check("ring_down", engine, "real parts of the swing modes", [row["real"] for row in rows],
                    [-0.0970, -0.0844], unit="1/s", abs=2e-3, source=_NPTEL.format("6.27"))
