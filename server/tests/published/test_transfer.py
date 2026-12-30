"""The transfer and hosting capacities against a published example and a program of our own.

The five-bus example gives the flow factors of its lines and the transfer from bus 2 to bus 3
that is left. The rest is held to the DC equations and a linear program in ``_dispatch.py``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest
from scipy.optimize import linprog

import tensa
from tests.published import _dispatch
from tests.published._bench import CASES, Bench

pytestmark = pytest.mark.integration

_FIVE = "overbye5.m"
_LECTURE = (
    "T. J. Overbye, ECEN 615, Texas A&M University, fall 2020, lecture 13, the five-bus example "
    "(overbye.engr.tamu.edu, ECEN615_Fall2020_Lect13.pdf)"
)
_OWN = "DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py)"
_RTS = Path(tensa.__file__).parent / "examples" / "cases" / "pglib_opf_case24_ieee_rts.m"
_PROFILE = [1.0, 0.6, 0.85]


def _study(tables: dict[str, Any]) -> dict[str, Any]:
    study: dict[str, Any] = tables["study"]
    assert study["converged"], study["status"]
    return study


def _shares(case: _dispatch.Case, sending: int, receiving: int, given: np.ndarray) -> np.ndarray:
    """What each branch takes of a MW moved, each unit moving in proportion to its output."""
    moved = np.zeros(len(case.bus))
    for area, sign in ((sending, 1.0), (receiving, -1.0)):
        inside = case.area(area)[case.at]
        np.add.at(moved, case.at[inside], sign * given[inside] / given[inside].sum())
    return np.asarray(_dispatch.Network.of(case).factors() @ moved)


def _limits(
    case: _dispatch.Case, sending: int, receiving: int, outages: bool, factor: float = 1.0
) -> dict[tuple[str, str], tuple[float, float]]:
    """The share and the MW left of every branch, intact and after each outage."""
    net = _dispatch.Network.of(case)
    given = case.gen[:, 1] * factor
    slack = np.flatnonzero(case.bus[case.at, 1] == 3)
    given[slack] += (case.load.sum() * factor - given.sum()) * given[slack] / given[slack].sum()
    flow = net.flows(_dispatch.injection(case, given, case.load * factor))
    share = _shares(case, sending, receiving, given)
    after = net.outage_factors()
    found = {}
    for i, key in enumerate(case.branches):
        for k in (None, *range(len(case.branches))) if outages else (None,):
            if k is not None and not np.isfinite(after[i, k]):
                continue
            f, a = flow[i], share[i]
            if k is not None:
                f, a = f + after[i, k] * flow[k], a + after[i, k] * share[k]
            if abs(a) >= 0.02:
                found[key, "" if k is None else case.branches[k]] = (
                    a, (case.rate[i] - np.sign(a) * f) / abs(a)
                )
    return found


def test_the_five_bus_transfer_of_the_lecture(bench: Bench) -> None:
    bench.open("Overbye 5-bus", _FIVE)
    # The slide gives the factor of each line for bus 2 and bus 3 with bus 1 taking the MW out.
    # The transfer from 2 to 3 is the difference of the two.
    to_two = {"1-2": -0.4545, "1-3": -0.3636, "1-4": -0.1818, "2-3": 0.5455, "3-4": 0.1818}
    to_three = {"1-2": -0.1818, "1-3": -0.5455, "1-4": -0.2727, "2-3": -0.1818, "3-4": 0.2727}
    options = {"from_area": 2, "to_area": 3, "consider_contingencies": False}
    for engine, tables in bench.run("transfer_capacity", options=options).items():
        study = _study(tables)
        rows = {row["key"]: row for row in study["tables"]["limits"]}
        bench.check(
            "transfer_capacity", engine, "share of the transfer on each line",
            {key: row["alpha"] for key, row in rows.items()},
            {f"branch:{name}-1": to_two[name] - to_three[name] for name in to_two},
            unit="1", abs=1.01e-4, source=_LECTURE,
        )
        assert study["summary"]["limiting_key"] == "branch:2-3-1"
        # The lecture raises the transfer by hand in whole MW, with the AC equations.
        bench.check("transfer_capacity", engine, "capacity from bus 2 to bus 3",
                    study["summary"]["capacity_mw"], 45.0, unit="MW", abs=1.0, source=_LECTURE)
        # 160 and -118 MW at buses 2 and 3, -100 MW at bus 5: 117.818 MW on the line of 150 MW.
        flow = (6.0 * 160.0 + 2.0 * 118.0 + 100.0) / 11.0
        bench.check("transfer_capacity", engine, "capacity from bus 2 to bus 3, DC",
                    study["summary"]["capacity_mw"], (150.0 - flow) / (8.0 / 11.0),
                    unit="MW", abs=1e-6, kind="closed-form",
                    source="flow factors 6/11, -2/11 and -1/11 of line 2-3 for buses 2, 3 and 5")


@pytest.mark.parametrize(
    ("system", "file", "areas"),
    [("Overbye 5-bus", CASES / _FIVE, (2, 3)), ("PGLib IEEE RTS 24-bus", _RTS, (3, 1))],
)
def test_transfer_capacity_with_every_outage(
    bench: Bench, system: str, file: Path, areas: tuple[int, int]
) -> None:
    bench.open(system, file)
    case = _dispatch.read(file)
    options = {"from_area": areas[0], "to_area": areas[1]}
    want = _limits(case, *areas, outages=True)
    least = min(want, key=lambda name: want[name][1])
    for engine, tables in bench.run("transfer_capacity", options=options).items():
        study = _study(tables)
        rows = {(row["key"], row["contingency"]): row for row in study["tables"]["limits"]}
        bench.check("transfer_capacity", engine, "MW left by line and outage",
                    {name: row["capacity_mw"] for name, row in rows.items()},
                    {name: want[name][1] for name in rows}, unit="MW", abs=1e-4, rel=1e-6,
                    kind="independent", source=_OWN)
        bench.check("transfer_capacity", engine, "capacity after any outage",
                    study["summary"]["capacity_mw"], want[least][1], unit="MW", abs=1e-4,
                    kind="independent", source=_OWN)
    options |= {"load_profile": _PROFILE, "consider_contingencies": True}
    steps = [min(value[1] for value in _limits(case, *areas, True, f).values()) for f in _PROFILE]
    for engine, tables in bench.run("transfer_capacity_series", options=options).items():
        rows = _study(tables)["tables"]["steps"]
        bench.check("transfer_capacity_series", engine, "capacity by step",
                    [row["capacity_mw"] for row in rows], steps, unit="MW", abs=1e-4,
                    kind="independent", source=_OWN)


def _highest(case: _dispatch.Case, sending: int, receiving: int, outages: bool, factor: float) -> float:
    """The highest flow from one area to the other, over the outputs of their units."""
    net = _dispatch.Network.of(case)
    given = case.gen[:, 1] * factor
    slack = np.flatnonzero(case.bus[case.at, 1] == 3)
    given[slack] += (case.load.sum() * factor - given.sum()) * given[slack] / given[slack].sum()
    area = case.bus[:, 6][case.at]
    # A unit of the one area goes up and one of the other down, to within its limits. The
    # reference units of a file can start past theirs, which then have to come back.
    low, high = case.gen[:, 9], case.gen[:, 8]
    up, down = np.zeros(len(given)), np.zeros(len(given))
    rise, fall = area == sending, area == receiving
    up[rise] = np.maximum(high - given, 0.0)[rise]
    down[rise] = np.maximum(low - given, 0.0)[rise]
    up[fall] = np.minimum(high - given, 0.0)[fall]
    down[fall] = np.minimum(low - given, 0.0)[fall]
    flow = net.flows(_dispatch.injection(case, given, case.load * factor))
    per_unit = net.factors()[:, case.at]
    after = net.outage_factors()
    rows, room = [], []
    for i, rate in enumerate(case.rate):
        for k in (None, *range(len(case.rate))) if outages else (None,):
            if k is not None and not np.isfinite(after[i, k]):
                continue
            f, row = flow[i], per_unit[i]
            if k is not None:
                f, row = f + after[i, k] * flow[k], row + after[i, k] * per_unit[k]
            rows += [row, -row]
            room += [rate - f, rate + f]
    ends = [
        (case.bus[np.argmax(net.incidence[i] > 0), 6], case.bus[np.argmax(net.incidence[i] < 0), 6])
        for i in range(len(case.branch))
    ]
    way = np.array([float(e == (sending, receiving)) - float(e == (receiving, sending)) for e in ends])
    found = linprog(
        -(way @ per_unit), A_ub=np.array(rows), b_ub=room, A_eq=np.ones((1, len(given))), b_eq=[0.0],
        bounds=list(zip(down, up, strict=True)),
    )
    assert found.status == 0, found.message
    return float(way @ flow - found.fun)


@pytest.mark.parametrize(
    ("system", "file", "areas", "outages"),
    [
        ("Overbye 5-bus", CASES / _FIVE, (2, 3), False),
        ("PGLib IEEE RTS 24-bus", _RTS, (3, 1), False),
        ("PGLib IEEE RTS 24-bus", _RTS, (4, 3), True),
    ],
)
def test_the_highest_exchange(
    bench: Bench, system: str, file: Path, areas: tuple[int, int], outages: bool
) -> None:
    bench.open(system, file)
    case = _dispatch.read(file)
    what = "highest exchange" + (" that every outage leaves in the ratings" if outages else "")
    options: dict[str, Any] = {
        "from_area": areas[0], "to_area": areas[1], "consider_contingencies": outages
    }
    for engine, tables in bench.run("optimal_transfer_capacity", options=options).items():
        bench.check("optimal_transfer_capacity", engine, what, _study(tables)["summary"]["exchange_mw"],
                    _highest(case, *areas, outages, 1.0), unit="MW", abs=0.02,
                    kind="independent", source=_OWN)
    options["load_profile"] = _PROFILE
    for engine, tables in bench.run("optimal_transfer_capacity_series", options=options).items():
        rows = _study(tables)["tables"]["steps"]
        bench.check("optimal_transfer_capacity_series", engine, f"{what} by step",
                    [row["exchange_mw"] for row in rows],
                    [_highest(case, *areas, outages, factor) for factor in _PROFILE],
                    unit="MW", abs=0.02, kind="independent", source=_OWN)


def _most(case: _dispatch.Case, buses: list[int], sign: float) -> float:
    """The most that can be put in (or, with -1, taken out) at the buses in all."""
    net = _dispatch.Network.of(case)
    units, size = len(case.gen), len(case.bus)
    balance = np.zeros((size, units + len(buses) + size))
    balance[case.at, np.arange(units)] = 1.0
    for place, bus in enumerate(buses):
        balance[bus, units + place] = sign
    balance[:, units + len(buses) :] = -net.incidence.T @ (net.slope[:, None] * net.incidence)
    rated = np.isfinite(case.rate)
    angle = (net.slope[:, None] * net.incidence)[rated]
    rows = np.hstack([np.zeros((rated.sum(), units + len(buses))), angle])
    aim = np.zeros(balance.shape[1])
    aim[units : units + len(buses)] = -1.0
    found = linprog(
        aim, A_ub=np.vstack([rows, -rows]), b_ub=np.tile(case.rate[rated], 2), A_eq=balance, b_eq=case.load,
        bounds=[*((row[9], row[8]) for row in case.gen), *[(0.0, None)] * len(buses), *[(None, None)] * size],
    )
    assert found.status == 0, found.message
    return -float(found.fun)


@pytest.mark.parametrize("kind", ["generation", "load"])
@pytest.mark.parametrize(
    ("system", "file", "chosen"),
    [("Overbye 5-bus", CASES / _FIVE, None), ("PGLib IEEE RTS 24-bus", _RTS, [3, 7, 13, 18])],
)
def test_hosting_capacity(
    bench: Bench, system: str, file: Path, chosen: list[int] | None, kind: str
) -> None:
    bench.open(system, file)
    case = _dispatch.read(file)
    sign = 1.0 if kind == "generation" else -1.0
    buses = [f"bus:{number}" for number in chosen] if chosen else case.buses
    places = [case.buses.index(key) for key in buses]
    for engine, tables in bench.run("nodal_capacity", options={"kind": kind, "buses": buses}).items():
        rows = {row["key"]: row["capacity_mw"] for row in _study(tables)["tables"]["buses"]}
        bench.check("nodal_capacity", engine, f"{kind} each bus can take", rows,
                    {key: _most(case, [place], sign) for key, place in zip(buses, places, strict=True)},
                    unit="MW", abs=0.02, kind="independent", source=_OWN)
    options = {"kind": kind, "buses": buses, "together": True}
    for engine, tables in bench.run("nodal_capacity", options=options).items():
        rows = {row["key"]: row["capacity_mw"] for row in _study(tables)["tables"]["buses"]}
        bench.check("nodal_capacity", engine, f"{kind} the buses can take together", sum(rows.values()),
                    _most(case, places, sign), unit="MW", abs=0.02, kind="independent", source=_OWN)
