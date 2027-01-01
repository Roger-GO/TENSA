"""Loss of load from random outages, and cascading outages, against exact answers.

The reliability study draws its outages at random, so it is held to the exact expectation of
the same chain of whole hours, within four standard errors, which are worked out exactly too.
The cascade is followed with AC power flows of our own.
"""

from __future__ import annotations

import copy
import math
from collections.abc import Callable
from itertools import product
from typing import Any

import numpy as np
import pytest

from tests.published import _ac, _dispatch
from tests.published._bench import CASES, Bench

pytestmark = pytest.mark.integration

_YEAR = 8760
_RATES = {"generator_mttf_h": 980.0, "generator_mttr_h": 20.0, "branch_mttf_h": 480.0, "branch_mttr_h": 20.0}
_CHAIN = (
    "expectation and standard error of the two-state chain of each element in whole hours, worked "
    "out in the test over all the states"
)
_OWN = "AC power flows of the test, solved by scipy after every stage (tests/published/_ac.py)"


def _study(tables: dict[str, Any]) -> dict[str, Any]:
    study: dict[str, Any] = tables["study"]
    assert study["converged"], study["status"]
    return study


def _expected(
    times: list[tuple[float, float]], short: Callable[[tuple[int, ...]], float]
) -> dict[str, tuple[float, float]]:
    """The mean of a year and its variance: hours short, MWh short and times it begins.

    ``times`` holds the mean time to failure and to repair of each element, and ``short`` the MW
    not served with the elements that work.
    """
    states = list(product((0, 1), repeat=len(times)))
    chance, step = np.ones(1), np.ones((1, 1))
    for up, down in times:
        chance = np.kron(chance, [down / (up + down), up / (up + down)])
        step = np.kron(step, [[1.0 - 1.0 / down, 1.0 / down], [1.0 / up, 1.0 - 1.0 / up]])
    assert np.allclose(chance @ step, chance)
    power = np.array([short(state) for state in states])
    lost = power > 0.0
    found = {}
    for name, value in {
        # What an hour adds, by the state of the hour before and its own.
        "lole_h": np.tile(lost.astype(float), (len(states), 1)),
        "ens_mwh": np.tile(power, (len(states), 1)),
        "lolf": np.outer(~lost, lost).astype(float),
    }.items():
        weight = chance[:, None] * step
        mean = float((weight * value).sum())
        variance = float((weight * value**2).sum()) - mean**2
        ahead, after = (step * value).sum(axis=1), (weight * value).sum(axis=0)
        for lag in range(1, 1000):
            variance += 2.0 * (1.0 - lag / _YEAR) * (float(after @ ahead) - mean**2)
            after = after @ step
        found[name] = (_YEAR * mean, _YEAR * variance)
    return found


def _adequacy(state: tuple[int, ...]) -> float:
    return max(7.0 - float(np.dot(state, (3.0, 3.0, 5.0))), 0.0)


def _connected(state: tuple[int, ...]) -> float:
    return 0.0 if any(state[:3]) and any(state[3:]) else 7.0


@pytest.mark.parametrize("mode", ["generation_adequacy", "grid"])
def test_the_load_not_served_is_the_exact_expectation(bench: Bench, mode: str) -> None:
    bench.open("three units and two circuits", "reliability2.m")
    units = [(_RATES["generator_mttf_h"], _RATES["generator_mttr_h"])] * 3
    circuits = [(_RATES["branch_mttf_h"], _RATES["branch_mttr_h"])] * 2
    exact = _expected(units, _adequacy) if mode == "generation_adequacy" else _expected(units + circuits, _connected)
    samples = 20000
    options = {"mode": mode, "samples": samples, "seed": 7, **_RATES}
    for engine, tables in bench.run("reliability", options=options).items():
        summary = _study(tables)["summary"]
        for name, unit in (("lole_h", "h"), ("ens_mwh", "MWh"), ("lolf", "1/a")):
            mean, variance = exact[name]
            bench.check("reliability", engine, f"{name} of a year, {mode}", summary[name], mean, unit=unit,
                        source=_CHAIN, kind="closed-form", abs=4.0 * math.sqrt(variance / samples))


def test_the_expectation_agrees_with_the_binomial_table() -> None:
    """The chain of the test itself, against the capacity outage table of the three units."""
    out, works = 0.02, 0.98
    table = {  # MW short: how likely
        1.0: out * works**2, 2.0: out**2 * works, 4.0: 2.0 * out**2 * works, 7.0: out**3,
    }
    found = _expected([(980.0, 20.0)] * 3, _adequacy)
    assert found["lole_h"][0] == pytest.approx(_YEAR * sum(table.values()))
    assert found["ens_mwh"][0] == pytest.approx(_YEAR * sum(mw * chance for mw, chance in table.items()))


# -- cascade ---------------------------------------------------------------------------


def _islands(case: _dispatch.Case) -> list[np.ndarray]:
    """The rows of the buses of each part of the network."""
    place = {int(number): i for i, number in enumerate(case.bus[:, 0])}
    part = np.arange(len(case.bus))
    for row in case.branch[case.branch[:, 10] > 0]:
        a, b = part[place[int(row[0])]], part[place[int(row[1])]]
        part[part == b] = a
    return [np.flatnonzero(part == one) for one in np.unique(part)]


def _loadings(case: _dispatch.Case) -> tuple[np.ndarray, float]:
    """The loading of each branch in percent, and the MW of load without a source."""
    loading, unfed = np.zeros(len(case.branch)), 0.0
    for part in _islands(case):
        numbers = case.bus[part, 0]
        units = np.isin(case.gen[:, 0], numbers) & (case.gen[:, 7] > 0)
        if not units.any():
            unfed += case.bus[part, 2].sum()
            continue
        inside = np.isin(case.branch[:, 0], numbers) & (case.branch[:, 10] > 0)
        if not inside.any():
            continue
        own = _dispatch.Case(case.base, case.bus[part].copy(), case.gen[units], case.branch[inside], case.cost)
        if not ((own.bus[:, 1] == 3) & np.isin(own.bus[:, 0], own.gen[:, 0])).any():
            own.bus[own.at[0], 1] = 3
        loading[inside] = _ac.power_flow(own).loading(own)
    return loading, unfed


def _cascade(case: _dispatch.Case, first: str, threshold: float) -> tuple[dict[tuple[int, str], float], float, int]:
    """What trips at each stage with its loading before, the load lost and the parts at the end."""
    case = copy.deepcopy(case)
    loading, _ = _loadings(case)
    tripping, trips, stage = [case.branches.index(first)], {}, 0
    while tripping:
        stage += 1
        for i in tripping:
            trips[stage, case.branches[i]] = float(loading[i])
            case.branch[i, 10] = 0
        loading, unfed = _loadings(case)
        tripping = [int(i) for i in np.flatnonzero(loading > threshold)]
    return trips, unfed, len(_islands(case))


@pytest.mark.parametrize("first", ["branch:3-4-1", "branch:2-3-1"])
def test_the_cascade_follows_the_power_flow(bench: Bench, first: str) -> None:
    case = _dispatch.read(CASES / "planning4.m")
    bench.open("four buses", "planning4.m")
    trips, unfed, parts = _cascade(case, first, 100.0)
    assert parts > 1 and unfed > 0.0, "the cascade does not go far enough to test anything"
    options = {"outages": [first], "trip_loading_pct": 100.0}
    for engine, tables in bench.run("cascade", options=options).items():
        study = _study(tables)
        rows = {(row["stage"], row["key"]): row["loading_pct"] or 0.0 for row in study["tables"]["trips"]}
        assert rows.keys() == trips.keys()
        bench.check("cascade", engine, f"loading of what trips after {first}", rows, trips, unit="%",
                    source=_OWN, kind="independent", abs=0.01)
        bench.check("cascade", engine, f"stages, load lost and islands after {first}", study["summary"],
                    {"stages": max(stage for stage, _ in trips), "load_lost_mw": unfed, "islands": parts},
                    source=_OWN, kind="independent", abs=1e-6)
