"""The AC equations of a MATPOWER case and what can be found with them, without an engine.

A power flow is a root of the bus balances and an optimum a minimum under them, both found by
scipy from the arrays of ``_dispatch.Case``. Nothing of TENSA is imported.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from scipy.optimize import minimize, root

from tests.published._dispatch import Case


@dataclass
class Equations:
    """What each branch and each bus draws, in per unit, for the complex voltages of the buses."""

    first: np.ndarray
    second: np.ndarray
    ends: np.ndarray
    shunt: np.ndarray

    @classmethod
    def of(cls, case: Case) -> Equations:
        place = {int(number): i for i, number in enumerate(case.bus[:, 0])}
        on = case.branch[:, 10] > 0
        series = on / (case.branch[:, 2] + 1j * case.branch[:, 3])
        charging = on * 0.5j * case.branch[:, 4]
        tap = np.where(case.branch[:, 8] == 0.0, 1.0, case.branch[:, 8]) * np.exp(
            1j * np.radians(case.branch[:, 9])
        )
        ends = np.array([
            [(series + charging) / abs(tap) ** 2, -series / tap.conj()],
            [-series / tap, series + charging],
        ])
        return cls(
            np.array([place[int(number)] for number in case.branch[:, 0]], dtype=int),
            np.array([place[int(number)] for number in case.branch[:, 1]], dtype=int),
            ends,
            (case.bus[:, 4] + 1j * case.bus[:, 5]) / case.base,
        )

    def flows(self, v: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """The power into each branch at its first and at its second end."""
        a, b = v[self.first], v[self.second]
        return (
            a * (self.ends[0, 0] * a + self.ends[0, 1] * b).conj(),
            b * (self.ends[1, 0] * a + self.ends[1, 1] * b).conj(),
        )

    def drawn(self, v: np.ndarray) -> np.ndarray:
        """What the branches and the shunts take out of each bus."""
        total = np.abs(v) ** 2 * self.shunt.conj()
        for bus, power in zip((self.first, self.second), self.flows(v), strict=True):
            np.add.at(total, bus, power)
        return np.asarray(total)


@dataclass
class Flow:
    v: np.ndarray
    s_from: np.ndarray
    s_to: np.ndarray
    base: float

    @property
    def loss_mw(self) -> float:
        return float((self.s_from + self.s_to).real.sum()) * self.base

    def loading(self, case: Case) -> np.ndarray:
        """In percent of the rating, at the more loaded end; 0 without a rating."""
        size = np.maximum(np.abs(self.s_from), np.abs(self.s_to)) * self.base
        return np.asarray(100.0 * size / case.rate)


def power_flow(case: Case) -> Flow:
    """The AC power flow with the voltages of the units held and the reference bus making up."""
    net = Equations.of(case)
    n = len(case.bus)
    held = np.zeros(n, dtype=bool)
    size = np.ones(n)
    running = case.gen[:, 7] > 0
    held[case.at[running]] = True
    size[case.at[running]] = case.gen[running, 5]
    reference = case.bus[:, 1] == 3
    given = -(case.bus[:, 2] + 1j * case.bus[:, 3]) / case.base
    np.add.at(given, case.at, running * case.gen[:, 1] / case.base)

    def voltage(x: np.ndarray) -> np.ndarray:
        angle, magnitude = np.zeros(n), size.copy()
        angle[~reference] = x[: n - reference.sum()]
        magnitude[~held] = x[n - reference.sum() :]
        return np.asarray(magnitude * np.exp(1j * angle))

    def short(x: np.ndarray) -> np.ndarray:
        gap = given - net.drawn(voltage(x))
        return np.concatenate([gap.real[~reference], gap.imag[~held]])

    start = np.concatenate([np.zeros(n - reference.sum()), np.ones((~held).sum())])
    found = root(short, start, tol=1e-12)
    assert found.success or np.abs(short(found.x)).max() < 1e-9, found.message
    v = voltage(found.x)
    return Flow(v, *net.flows(v), case.base)


@dataclass
class Optimum:
    value: float
    p: np.ndarray
    v: np.ndarray


def optimum(
    case: Case,
    aim: Callable[[np.ndarray, np.ndarray, Flow], float] | None,
    *,
    starts: int = 4,
) -> Optimum:
    """The least ``aim(p in MW, v, flow)`` over outputs and voltages within the case's limits.

    The best of a few starts, the first of them flat: the equations are not convex. Without an
    ``aim`` it is the highest loading that is made least, in percent, and no rating is a limit.
    """
    net = Equations.of(case)
    n, units = len(case.bus), len(case.gen)
    load = (case.bus[:, 2] + 1j * case.bus[:, 3]) / case.base
    limited = np.flatnonzero(np.isfinite(case.rate))
    turned = np.flatnonzero((case.branch[:, 11] > -360.0) | (case.branch[:, 12] < 360.0))
    reference = int(np.flatnonzero(case.bus[:, 1] == 3)[0])

    def parts(x: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        angle, magnitude, p, q, _part = np.split(x, [n, 2 * n, 2 * n + units, 2 * (n + units)])
        return magnitude * np.exp(1j * angle), p, q

    def flow(v: np.ndarray) -> Flow:
        return Flow(v, *net.flows(v), case.base)

    def short(x: np.ndarray) -> np.ndarray:
        v, p, q = parts(x)
        gap = -load - net.drawn(v)
        np.add.at(gap, case.at, p + 1j * q)
        return np.concatenate([gap.real, gap.imag])

    def spare(x: np.ndarray) -> np.ndarray:
        found = flow(parts(x)[0])
        # The last variable is the part of the ratings that can be used.
        limit = (x[-1] * case.rate[limited] / case.base) ** 2
        across = x[: n][net.first] - x[: n][net.second]
        return np.concatenate([
            *(limit - np.abs(end[limited]) ** 2 for end in (found.s_from, found.s_to)),
            np.radians(case.branch[turned, 12]) - across[turned],
            across[turned] - np.radians(case.branch[turned, 11]),
        ])

    angle_limit = [(0.0, 0.0) if i == reference else (-1.5, 1.5) for i in range(n)]
    bounds = [
        *angle_limit,
        *zip(case.bus[:, 12], case.bus[:, 11], strict=True),
        *zip(case.gen[:, 9] / case.base, case.gen[:, 8] / case.base, strict=True),
        *zip(case.gen[:, 4] / case.base, case.gen[:, 3] / case.base, strict=True),
        (0.0, 10.0) if aim is None else (1.0, 1.0),
    ]
    held = [{"type": "eq", "fun": short}, {"type": "ineq", "fun": spare}]

    def value(x: np.ndarray) -> float:
        v, p, _q = parts(x)
        return 100.0 * x[-1] if aim is None else aim(p * case.base, v, flow(v))

    low, high = np.array(bounds).T
    chance = np.random.default_rng(1)
    best: Optimum | None = None
    for attempt in range(starts):
        start = np.concatenate([np.zeros(n), np.ones(n), case.gen[:, 1] / case.base, np.zeros(units), [1.0]])
        if attempt:
            start[n:] += chance.uniform(-0.05, 0.05, len(start) - n) * (high - low)[n:]
        found = minimize(
            value, np.clip(start, low, high), method="SLSQP", bounds=bounds, constraints=held,
            options={"maxiter": 1000, "ftol": 1e-13},
        )
        if np.abs(short(found.x)).max() < 1e-7 and (best is None or found.fun < best.value):
            v, p, _q = parts(found.x)
            best = Optimum(float(found.fun), p * case.base, v)
    assert best is not None, "no start ended at a point that serves the load"
    return best
