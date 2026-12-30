"""Kundur's two-area system as a list of elements to add to an empty one, for the tests.

The data are those of Example 12.6 of Kundur, Power System Stability and Control: two areas of
two machines of 900 MVA each, 400 MW between them over two circuits of 220 km, and the four
kinds of excitation of its part (b), with manual excitation for part (a).
"""

from __future__ import annotations

import math
from typing import Any, Final

from tests.published._round_rotor import DcExciter, Excitation, Manual, Thyristor

Element = tuple[str, dict[str, Any]]


def _se(e: float) -> float:
    """The book's saturation of the DC exciter, V_X = 0.0056 exp(1.075 E), as S(E) = V_X / E."""
    return 0.0056 * math.exp(1.075 * e) / e


#: The saturation is quadratic in the engines: it goes through the book's curve on both sides of
#: the field voltage of the case, which is 2.05 to 2.13.
_SATURATED: Final = ((1.5, _se(1.5)), (2.5, _se(2.5)))

EXCITATION: Final[dict[str, Excitation]] = {
    "manual": Manual(),
    "dc": DcExciter(20.0, 0.055, 0.36, 0.125, 1.8, 0.05, *_SATURATED),
    "thyristor": Thyristor(200.0, 0.01),
    "reduction": Thyristor(200.0, 0.01, tc=1.0, tb=10.0),
    "stabiliser": Thyristor(200.0, 0.01, ks=20.0),
}

_DISTANCE = {(5, 6): 25, (6, 7): 10, (7, 8): 110, (8, 9): 110, (9, 10): 10, (10, 11): 25}
_CIRCUITS = {(7, 8): 2, (8, 9): 2}
_UNITS = {1: (700.0, 1.03, 6.5), 2: (700.0, 1.01, 6.5), 3: (719.0, 1.03, 6.175), 4: (700.0, 1.01, 6.175)}
_STEP_UP = {1: 5, 2: 6, 3: 11, 4: 10}


def network() -> list[Element]:
    """Buses, generators, lines, transformers, loads and capacitors, on 100 MVA."""
    found: list[Element] = [
        ("Bus", {"idx": n, "name": f"BUS {n}", "Vn": 20.0 if n < 5 else 230.0, "vmax": 1.1, "vmin": 0.9})
        for n in range(1, 12)
    ]
    for n, (p, v, _) in _UNITS.items():
        unit = {"idx": n, "name": f"G{n}", "bus": n, "Sn": 900.0, "Vn": 20.0, "p0": p / 100.0, "v0": v,
                "pmax": 9.0, "pmin": 0.0, "qmax": 9.0, "qmin": -9.0}
        found.append(("Slack", {**unit, "a0": math.radians(-6.8)}) if n == 3 else ("PV", unit))
    for (f, t), km in _DISTANCE.items():
        for circuit in range(1, _CIRCUITS.get((f, t), 1) + 1):
            found.append(("Line", {"idx": f"L{f}-{t}-{circuit}", "name": f"Line {f}-{t} {circuit}", "bus1": f,
                                   "bus2": t, "r": 1e-4 * km, "x": 1e-3 * km, "b": 1.75e-3 * km}))
    for n, high in _STEP_UP.items():
        found.append(("Line", {"idx": f"T{n}", "name": f"Step-up {n}", "bus1": n, "bus2": high, "r": 0.0,
                               "x": 0.15 * 100.0 / 900.0, "b": 0.0, "tap": 1.0}))
    for bus, (p, q, capacitor) in {7: (9.67, 1.0, 2.0), 9: (17.67, 1.0, 3.5)}.items():
        found.append(("PQ", {"idx": f"D{bus}", "name": f"Load {bus}", "bus": bus, "Vn": 230.0, "p0": p, "q0": q}))
        found.append(("Shunt", {"idx": f"C{bus}", "name": f"Capacitor {bus}", "bus": bus, "Vn": 230.0,
                                "g": 0.0, "b": capacitor}))
    return found


def machines(excitation: str) -> list[Element]:
    """The machines, and what ``EXCITATION`` says they have. No output is limited near the case."""
    found: list[Element] = []
    for n, (_, _, h) in _UNITS.items():
        found.append(("GENROU", {
            "idx": f"M{n}", "name": f"M{n}", "bus": n, "gen": n, "Sn": 900.0, "Vn": 20.0, "M": 2.0 * h, "D": 0.0,
            "ra": 0.0025, "xl": 0.2, "xd": 1.8, "xq": 1.7, "xd1": 0.3, "xq1": 0.55, "xd2": 0.25, "xq2": 0.25,
            "Td10": 8.0, "Tq10": 0.4, "Td20": 0.03, "Tq20": 0.05, "S10": 0.039175, "S12": 0.222678,
        }))
    kind = EXCITATION[excitation]
    for n in _UNITS:
        if isinstance(kind, DcExciter):
            (e1, se1), (e2, se2) = kind.first, kind.second
            found.append(("IEEET1", {
                "idx": f"E{n}", "syn": f"M{n}", "TR": kind.tr, "KA": kind.ka, "TA": kind.ta, "KE": kind.ke,
                "TE": kind.te, "KF": kind.kf, "TF": kind.tf, "E1": e1, "SE1": se1, "E2": e2, "SE2": se2,
                "VRMAX": 40.0, "VRMIN": -40.0,
            }))
        if isinstance(kind, Thyristor):
            found.append(("ESST1A", {
                "idx": f"E{n}", "syn": f"M{n}", "TR": kind.tr, "KA": kind.ka, "TA": 0.0, "TB": kind.tb,
                "TC": kind.tc, "TB1": 1.0, "TC1": 1.0, "KF": 0.0, "TF": 1.0, "KC": 0.0, "KLR": 0.0, "ILR": 0.0,
                "VIMAX": 99.0, "VIMIN": -99.0, "VAMAX": 99.0, "VAMIN": -99.0, "VRMAX": 99.0, "VRMIN": -99.0,
                "UELc": 1, "VOSc": 1,
            }))
            if kind.ks:
                # KS T5 s / (1 + T6 s), after two leads; no filter (A1 to A6).
                found.append(("IEEEST", {
                    "idx": f"P{n}", "avr": f"E{n}", "MODE": 1, **{f"A{k}": 0.0 for k in range(1, 7)},
                    "T1": kind.leads[0], "T2": kind.lags[0], "T3": kind.leads[1], "T4": kind.lags[1],
                    "T5": kind.tw, "T6": kind.tw, "KS": kind.ks, "LSMAX": 0.2, "LSMIN": -0.2,
                }))
    return found
