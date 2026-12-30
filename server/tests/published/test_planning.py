"""What to build: transmission expansion, investments, candidates and conductors.

The expansion is held to published optima of Garver's system and to a mixed-integer program of
our own. The rest is VeraGrid's scoring of what a power flow finds, held to AC power flows of
our own on a small system.
"""

from __future__ import annotations

import copy
import itertools
import math
from typing import Any

import numpy as np
import pytest

from tests.published import _ac, _dispatch
from tests.published._bench import CASES, Bench

pytestmark = pytest.mark.integration

_OWN = "AC power flows of the test, solved by scipy (tests/published/_ac.py)"
_OWN_INTEGER = "mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py)"
_PLANNING = "planning4.m"
#: Garver's lines: two buses, reactance in pu, rating in MW and cost, which is a circuit's.
_GARVER = [
    (1, 2, 0.40, 100, 40), (1, 3, 0.38, 100, 38), (1, 4, 0.60, 80, 60), (1, 5, 0.20, 100, 20),
    (1, 6, 0.68, 70, 68), (2, 3, 0.20, 100, 20), (2, 4, 0.40, 100, 40), (2, 5, 0.31, 100, 31),
    (2, 6, 0.30, 100, 30), (3, 4, 0.59, 82, 59), (3, 5, 0.20, 100, 20), (3, 6, 0.48, 100, 48),
    (4, 5, 0.63, 75, 63), (4, 6, 0.30, 100, 30), (5, 6, 0.61, 78, 61),
]


def _study(tables: dict[str, Any]) -> dict[str, Any]:
    study: dict[str, Any] = tables["study"]
    assert study["converged"], study["status"]
    return study


def _rows(candidates: list[tuple[int, int, float, float, float]]) -> list[dict[str, Any]]:
    return [
        {"name": f"{chr(97 + i // 26)}{chr(97 + i % 26)} {a}-{b}", "from_key": f"bus:{a}", "to_key": f"bus:{b}",
         "r_pu": 0.0, "x_pu": x, "b_pu": 0.0, "rate_mva": rate, "capex": cost}
        for i, (a, b, x, rate, cost) in enumerate(candidates)
    ]


# -- expansion -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("file", "circuits", "cost", "built", "source"),
    [
        ("garver6.m", 3, 110.0, 4, "Zhang et al., Transmission expansion planning using an AC model, "
         "table VI, the DC model (optimization-online.org/wp-content/uploads/2013/01/3722.pdf)"),
        ("garver6_fixed.m", 4, 200.0, 7, "arXiv 1412.6961, section 3, Garver's system without redispatch"),
    ],
)
def test_the_expansion_of_garvers_system(
    bench: Bench, file: str, circuits: int, cost: float, built: int, source: str
) -> None:
    candidates = [line for line in _GARVER for _ in range(circuits)]
    bench.open(file.removesuffix(".m"), file)
    own = _dispatch.expansion(_dispatch.read(CASES / file), candidates)
    options = {"candidates": _rows(candidates), "time_limit_s": 300.0}
    for engine, tables in bench.run("expansion", options=options).items():
        summary = _study(tables)["summary"]
        assert summary["proven"]
        bench.check("expansion", engine, "cost of the lines", summary["capex"], cost, source=source, unit="M$",
                    abs=1e-3)
        bench.check("expansion", engine, "lines built", summary["built"], built, source=source)
        bench.check("expansion", engine, "cost of the lines, own program", summary["capex"], own,
                    source=_OWN_INTEGER, kind="independent", unit="M$", abs=1e-3)


@pytest.mark.parametrize(("angle", "cost"), [(30.0, 2.0), (60.0, 1.0)])
def test_the_expansion_of_three_buses(bench: Bench, angle: float, cost: float) -> None:
    """PowerModels' own test limits every angle to 30 degrees, which takes a second line."""
    candidates = [(2, 4, 0.62, 9000.0, 1.0), (4, 3, 0.75, 50.0, 1.0), (4, 3, 0.75, 1000.0, 1.0)]
    bench.open("PowerModels case3_tnep", "powermodels3_tnep.m")
    published = angle == 30.0
    if not published:
        case = _dispatch.read(CASES / "powermodels3_tnep.m")
        assert _dispatch.expansion(case, candidates, angle) == pytest.approx(cost)
    options = {"candidates": _rows(candidates), "max_angle_deg": angle}
    for engine, tables in bench.run("expansion", options=options).items():
        bench.check(
            "expansion", engine, f"cost of the lines at {angle:g} degrees", _study(tables)["summary"]["capex"], cost,
            source="PowerModels.jl v0.21.7, test/tnep.jl (github.com/lanl-ansi/PowerModels.jl)"
            if published else _OWN_INTEGER,
            kind="published" if published else "independent", abs=1e-3,
        )


# -- investments -----------------------------------------------------------------------


def _with(case: _dispatch.Case, *lines: tuple[int, int, float, float, float, float]) -> _dispatch.Case:
    """The case with more lines: two buses, r, x, b and rating."""
    grown = copy.deepcopy(case)
    for first, second, r, x, b, rate in lines:
        row = [first, second, r, x, b, rate, 0.0, 0.0, 0.0, 0.0, 1.0, -360.0, 360.0]
        grown.branch = np.vstack([grown.branch, row])
    return grown


def _outside(v: np.ndarray, low: float, high: float) -> float:
    size = np.abs(v)
    return float((np.maximum(low - size, 0.0) + np.maximum(size - high, 0.0)).sum())


def test_every_combination_of_investments_has_its_score(bench: Bench) -> None:
    lines = [(1, 3, 0.03, 0.12, 0.03, 60.0), (1, 2, 0.02, 0.08, 0.02, 110.0), (2, 4, 0.05, 0.20, 0.04, 50.0)]
    prices = [3.0, 5.0, 1.0]
    case = _dispatch.read(CASES / _PLANNING)
    names = ["second 1-3", "second 1-2", "second 2-4"]
    expected: dict[str, dict[str, float]] = {}
    for built in itertools.product((0, 1), repeat=3):
        chosen = [i for i in range(3) if built[i]]
        grown = _with(case, *(lines[i] for i in chosen))
        flow = _ac.power_flow(grown)
        row = {
            "capex": sum(prices[i] for i in chosen), "loss_mw": flow.loss_mw,
            "overload_score": float(np.maximum(flow.loading(grown) - 100.0, 0.0).sum()),
            "voltage_score": _outside(flow.v, 1.0, 1.02),
        }
        row["total_score"] = sum(row.values())
        expected[", ".join(names[i] for i in chosen) or "none"] = row
    bench.open("four buses", _PLANNING)
    options = {
        "candidates": [
            {"name": name, "from_key": f"bus:{a}", "to_key": f"bus:{b}", "r_pu": r, "x_pu": x, "b_pu": c,
             "rate_mva": rate, "capex": price}
            for name, (a, b, r, x, c, rate), price in zip(names, lines, prices, strict=True)
        ],
        "v_min_pu": 1.0, "v_max_pu": 1.02,
    }
    for engine, tables in bench.run("investments", options=options).items():
        study = _study(tables)
        found = {row["names"]: row for row in study["tables"]["combinations"]}
        assert found.keys() == expected.keys()
        for quantity, unit in (("loss_mw", "MW"), ("overload_score", "%"), ("voltage_score", "pu"), ("total_score", "1")):
            bench.check("investments", engine, f"{quantity} of every combination",
                        {name: row[quantity] for name, row in found.items()},
                        {name: row[quantity] for name, row in expected.items()},
                        source=_OWN, kind="independent", unit=unit, abs=2e-3 if unit in ("%", "1") else 1e-4)
        assert study["summary"]["best"] == min(expected, key=lambda name: expected[name]["total_score"])


# -- candidates against overloads ------------------------------------------------------


def _overloads(case: _dispatch.Case) -> dict[tuple[str, str], float]:
    """The loading in percent of every overload, by branch and branch out.

    An outage moves active power by the DC factors, as the study says it reckons. A branch
    that is past its rating with nothing out has one more entry, for the outage that makes it
    worst.
    """
    flow = _ac.power_flow(case)
    factors = np.nan_to_num(_dispatch.Network.of(case).outage_factors())
    s_from, s_to = flow.s_from * case.base, flow.s_to * case.base
    found = {}
    for i, key in enumerate(case.branches):
        if not np.isfinite(case.rate[i]):
            continue
        by_outage = {"": 100.0 * max(abs(s_from[i]), abs(s_to[i])) / case.rate[i]}
        for k, other in enumerate(case.branches):
            if k != i:
                more = factors[i, k] * s_from[k].real
                by_outage[other] = 100.0 * max(abs(s_from[i] + more), abs(s_to[i] - more)) / case.rate[i]
        over = {name: value for name, value in by_outage.items() if value > 100.0}
        if "" in over:
            worst = max(over, key=lambda name: over[name])
            over = {name: over[name] for name in {"", worst}}
        found.update({(key, name): value for name, value in over.items()})
    return found


def test_the_candidates_relieve_what_they_say(bench: Bench) -> None:
    case = _dispatch.read(CASES / _PLANNING)
    expected = _overloads(case)
    assert any(outage for _, outage in expected) and any(not outage for _, outage in expected)
    bench.open("four buses", _PLANNING)
    price = {"line": 1000.0, "upgrade": 1000.0, "generator": 2000.0, "battery": 300.0 * 4.0}
    options = {
        "max_injection_mw": 80.0, "line_cost_per_mva": 1000.0, "generator_cost_per_mw": 2000.0,
        "battery_cost_per_mwh": 300.0, "battery_hours": 4.0,
    }
    for engine, tables in bench.run("candidate_investments", options=options).items():
        study = _study(tables)
        bench.check("candidate_investments", engine, "loading of every overload",
                    {(row["key"], row["outage"] or ""): row["loading_pct"] for row in study["tables"]["overloads"]},
                    expected, source=_OWN, kind="independent", unit="%", abs=0.01)
        bench.check("candidate_investments", engine, "overloads found", study["summary"]["overloads"],
                    len(expected), source=_OWN, kind="independent")
        rows = {row["name"]: row for row in study["tables"]["candidates"]}
        assert {row["kind"] for row in rows.values()} >= {"line", "upgrade"}
        bench.check("candidate_investments", engine, "cost of every candidate",
                    {name: row["cost_usd"] for name, row in rows.items()},
                    {name: row["size"] * price[row["kind"]] for name, row in rows.items()},
                    source="size times the price asked for", kind="closed-form", unit="$", rel=1e-6)
        left = {}
        for name, row in rows.items():
            grown = copy.deepcopy(case)
            if row["kind"] in ("generator", "battery"):
                # A unit that gives active power only is a load below zero.
                grown.bus[grown.buses.index(row["bus"]), 2] -= row["size"]
            elif row["kind"] == "upgrade":
                grown.branch[grown.branches.index(row["relieves"]), 5] = row["size"]
            else:
                like = grown.branch[grown.branches.index(row["relieves"])].copy()
                like[5] = row["size"]
                grown.branch = np.vstack([grown.branch, like])
                grown.branches.append("new")
            left[name] = len(_overloads(grown))
        bench.check("candidate_investments", engine, "overloads left with every candidate",
                    {name: row["overloads_left"] for name, row in rows.items()}, left,
                    source=_OWN, kind="independent")


# -- conductors ------------------------------------------------------------------------


@pytest.mark.parametrize("worth", [0.0, 2.0e6])
def test_the_conductors_of_the_least_cost(bench: Bench, worth: float) -> None:
    # Ohm, ohm and microsiemens per km, kA and $ per km.
    conductors = {
        "light": (0.12, 0.40, 2.8, 0.40, 90_000.0), "middle": (0.08, 0.39, 2.9, 0.65, 120_000.0),
        "heavy": (0.05, 0.37, 3.0, 0.90, 200_000.0),
    }
    lengths = {"branch:1-2-1": 20.0, "branch:1-3-1": 30.0}
    case = _dispatch.read(CASES / _PLANNING)
    impedance = 110.0**2 / case.base
    choices = {}
    for chosen in itertools.product(conductors, repeat=2):
        changed, cost = copy.deepcopy(case), 0.0
        for name, (key, km) in zip(chosen, lengths.items(), strict=True):
            r, x, b, rate, price = conductors[name]
            row = changed.branch[changed.branches.index(key)]
            row[2:6] = r * km / impedance, x * km / impedance, b * km * 1e-6 * impedance, math.sqrt(3) * 110.0 * rate
            cost += price * km
        flow = _ac.power_flow(changed)
        choices[chosen] = (float(np.maximum(flow.loading(changed) - 100.0, 0.0).sum()), cost, flow.loss_mw)
    # The least past the ratings first, then the cost with the losses at their worth.
    best = min(choices, key=lambda name: (round(choices[name][0], 6), choices[name][1] + worth * choices[name][2]))
    assert any(row[0] > 0.0 for row in choices.values()), "no conductor is ever too light"
    bench.open("four buses", _PLANNING)
    options = {
        "conductors": [
            {"name": name, "vn_kv": 110.0, "r_ohm_km": r, "x_ohm_km": x, "b_us_km": b, "rate_ka": rate,
             "cost_usd_km": price}
            for name, (r, x, b, rate, price) in conductors.items()
        ],
        "lengths": [{"key": key, "km": km} for key, km in lengths.items()],
        "loss_value_usd_mw": worth,
    }
    for engine, tables in bench.run("conductor_choice", options=options).items():
        study = _study(tables)
        rows = study["tables"]["choices"]
        assert len(rows) == len(choices)
        # Every choice has a cost of its own but the ones that swap two conductors of one length.
        for quantity, place, unit in (("overload_score", 0, "%"), ("capex_usd", 1, "$"), ("loss_mw", 2, "MW")):
            bench.check("conductor_choice", engine, f"{quantity} of every choice, losses at {worth:g} $/MW",
                        sorted(row[quantity] for row in rows), sorted(row[place] for row in choices.values()),
                        source=_OWN, kind="independent", unit=unit, abs={"%": 2e-3, "$": 0.01, "MW": 1e-4}[unit])
        assert {row["key"]: row["conductor"] for row in study["tables"]["lines"]} == dict(
            zip(lengths, best, strict=True)
        )
        bench.check("conductor_choice", engine, f"losses of the best, at {worth:g} $/MW", study["summary"]["loss_mw"],
                    choices[best][2], source=_OWN, kind="independent", unit="MW", abs=1e-4)
        bench.check("conductor_choice", engine, "losses before", study["summary"]["loss_before_mw"],
                    _ac.power_flow(case).loss_mw, source=_OWN, kind="independent", unit="MW", abs=1e-4)
