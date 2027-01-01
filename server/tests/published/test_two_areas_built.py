"""Kundur's two areas built element by element, with every excitation of Example 12.6.

Each is held to the modes the book prints and, more closely, to the program of
``_round_rotor.py`` with the loads the engines have, then saved and opened again.
"""

from __future__ import annotations

import math
from typing import Any

import pytest

from tests.published._bench import CASES, Bench
from tests.published._round_rotor import DcExciter, RoundRotor
from tests.published._two_areas import EXCITATION, machines, network

pytestmark = pytest.mark.integration

_LOAD_FLOW = "Kundur, Power System Stability and Control, Example 12.6 (operating condition)"
_BOOK = (
    "Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's "
    "Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System"
)
_OWN = "GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py"
#: The mode between the areas and those within each, in 1/s and Hz, as the book rounds them.
_PRINTED = {
    "manual": [(-0.111, 0.545), (-0.492, 1.087), (-0.506, 1.117)],
    "dc": [(-0.018, 0.52), (-0.485, 1.08), (-0.500, 1.11)],
    "thyristor": [(0.031, 0.61), (-0.490, 1.14), (-0.496, 1.17)],
    "reduction": [(0.123, 0.55), (-0.450, 1.09), (-0.462, 1.12)],
    "stabiliser": [(-0.501, 0.60), (-1.826, 1.28), (-1.895, 1.33)],
}


def _swings(modes: list[complex]) -> list[complex]:
    """The three modes of the four rotors: the exciters' are slower or far better damped."""
    return sorted((z for z in modes if z.imag > 2.0 * math.pi * 0.4 and z.real > -5.0), key=lambda z: z.imag)


def _found(tables: dict[str, Any]) -> list[complex]:
    return _swings([complex(row["re"], row["im"]) for row in tables["eig"]["eigenvalues"]])


def _program(excitation: str, alpha: float = 2.0, beta: float = 2.0) -> RoundRotor:
    return RoundRotor.read(CASES / "kundur12_6.raw", CASES / "kundur12_6.dyr", alpha, beta, EXCITATION[excitation])


def _hold_modes(bench: Bench, excitation: str, engines: list[str]) -> None:
    own = _swings(list(_program(excitation).modes()))
    # The loads of the book draw a constant active current, those of the engines are impedances.
    by_loads = max(abs(a.imag - b.imag) for a, b in zip(own, _swings(list(_program(excitation, 1.0, 2.0).modes())),
                                                        strict=True)) / (2.0 * math.pi)
    for engine, tables in bench.run("eig", engines).items():
        found = _found(tables)
        for part, unit in (("imag", "rad/s"), ("real", "1/s")):
            bench.check("eig", engine, f"{part} parts of the swing modes, {excitation}", [getattr(z, part) for z in found],
                        [getattr(z, part) for z in own], unit=unit, abs=2e-3, kind="independent", source=_OWN)
        # What the program is from the book with the book's loads, and what the other loads do.
        bench.check("eig", engine, f"frequencies of the swing modes, {excitation}",
                    [z.imag / (2.0 * math.pi) for z in found], [hz for _, hz in _PRINTED[excitation]], unit="Hz",
                    abs=0.018 + by_loads, source=_BOOK)


@pytest.mark.parametrize("excitation", list(EXCITATION))
def test_the_program_of_the_tests_has_the_modes_in_print(excitation: str) -> None:
    """With the loads of the book. Its curve of saturation moves the damping of the local modes."""
    own = _swings(list(_program(excitation, 1.0, 2.0).modes()))
    printed = _PRINTED[excitation]
    assert [z.imag / (2.0 * math.pi) for z in own] == pytest.approx([hz for _, hz in printed], abs=0.018)
    assert own[0].real == pytest.approx(printed[0][0], abs=0.032)
    assert [z.real for z in own[1:]] == pytest.approx([real for real, _ in printed[1:]], abs=0.17)


@pytest.mark.parametrize("excitation", list(EXCITATION))
def test_built_and_saved_with_every_excitation(bench: Bench, excitation: str) -> None:
    bench.blank("Kundur's two areas, built")
    for model, params in [*network(), *machines(excitation)]:
        bench.request("POST", "elements", {"model": model, "params": params})
    if excitation == "manual":
        for engine, tables in bench.run("pflow").items():
            rows = {row["key"]: row for row in tables["pflow"]["buses"]}
            bench.check("pflow", engine, "angles of the generators", {
                f"bus:{n}": math.degrees(rows[f"bus:{n}"]["angle_rad"] - rows["bus:3"]["angle_rad"]) - 6.8 for n in (1, 2, 4)
            }, {"bus:1": 20.2, "bus:2": 10.5, "bus:4": -17.0}, unit="deg", abs=0.1, source=_LOAD_FLOW)
            units = {row["key"]: row for row in tables["pflow"]["generators"]}
            bench.check("pflow", engine, "reactive outputs", {n: units[f"gen:{n}-1"]["q_mvar"] for n in (1, 2, 3, 4)},
                        {1: 185.0, 2: 235.0, 3: 176.0, 4: 202.0}, unit="Mvar", abs=1.0, source=_LOAD_FLOW)
            bench.check("pflow", engine, "output at bus 3", units["gen:3-1"]["p_mw"], 719.0, unit="MW", abs=0.6,
                        source=_LOAD_FLOW)
    # Sienna has no model of the DC exciter.
    engines = [e for e in bench.engines("eig") if e != "sienna" or not isinstance(EXCITATION[excitation], DcExciter)]
    _hold_modes(bench, excitation, engines)
    names = {"xlsx": [f"built_{excitation}.xlsx"], "json": [f"built_{excitation}.json"],
             "raw": [f"built_{excitation}.raw", f"built_{excitation}.dyr"]}
    for kind, files in names.items():
        bench.request("POST", "save", {"format": kind, "filename": files[0]})
    for kind, files in names.items():
        bench.open(f"Kundur's two areas, built and opened as {kind}", *(bench.workspace / name for name in files))
        _hold_modes(bench, excitation, engines)
