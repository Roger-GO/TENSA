"""Operation and planning problems solved without an engine, for ``kind="independent"`` checks.

It reads a MATPOWER file by itself and writes the DC equations, the dispatch and the
commitment as linear and mixed-integer programs for scipy. Nothing of TENSA is imported, and
none of the engines.
"""

from __future__ import annotations

import copy
import itertools
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, linprog, milp


@dataclass
class Case:
    """A MATPOWER case as arrays, with the keys TENSA gives its elements."""

    base: float
    bus: np.ndarray
    gen: np.ndarray
    branch: np.ndarray
    cost: np.ndarray
    buses: list[str] = field(default_factory=list)
    gens: list[str] = field(default_factory=list)
    branches: list[str] = field(default_factory=list)

    @property
    def load(self) -> np.ndarray:
        return self.bus[:, 2].copy()

    @property
    def rate(self) -> np.ndarray:
        """The rating of each branch in MW, infinite where the file gives none."""
        return np.where(self.branch[:, 5] > 0.0, self.branch[:, 5], np.inf)

    @property
    def at(self) -> np.ndarray:
        """The row of the bus of each generator."""
        place = {int(number): i for i, number in enumerate(self.bus[:, 0])}
        return np.array([place[int(number)] for number in self.gen[:, 0]])

    def area(self, number: int) -> np.ndarray:
        return self.bus[:, 6] == number

    def curve(self, unit: int) -> tuple[float, float, float]:
        """The cost of a unit in $/h: of its square, of its MW, and of running at all."""
        row = self.cost[unit]
        assert row[0] == 2
        values = [0.0, 0.0, 0.0, *row[4 : 4 + int(row[3])]]
        return values[-3], values[-2], values[-1]


def read(path: Path) -> Case:
    text = re.sub(r"%[^\n]*", "", path.read_text(encoding="utf-8"))

    def matrix(name: str) -> np.ndarray:
        found = re.search(rf"mpc\.{name}\s*=\s*\[(.*?)\]", text, re.S)
        if found is None:
            return np.zeros((0, 0))
        rows = [[float(v) for v in row.split()] for row in re.split(r"[;\n]", found[1]) if row.strip()]
        width = max(len(row) for row in rows)
        return np.array([row + [0.0] * (width - len(row)) for row in rows])

    base = re.search(r"mpc\.baseMVA\s*=\s*([\d.]+)", text)
    assert base is not None
    case = Case(float(base[1]), matrix("bus"), matrix("gen"), matrix("branch"), matrix("gencost"))
    case.buses = [f"bus:{int(number)}" for number in case.bus[:, 0]]
    seen: Counter[Any] = Counter()
    for row in case.gen:
        seen[int(row[0])] += 1
        case.gens.append(f"gen:{int(row[0])}-{seen[int(row[0])]}")
    seen.clear()
    for row in case.branch:
        first, second = int(row[0]), int(row[1])
        pair = (min(first, second), max(first, second))
        seen[pair] += 1
        case.branches.append(f"branch:{first}-{second}-{seen[pair]}")
    return case


@dataclass
class Network:
    """``flows = b (A angles - shift)`` in MW, with one angle of each island held at zero."""

    incidence: np.ndarray
    slope: np.ndarray
    shift: np.ndarray

    @classmethod
    def of(cls, case: Case, closed: Sequence[bool] | None = None) -> Network:
        place = {int(number): i for i, number in enumerate(case.bus[:, 0])}
        incidence = np.zeros((len(case.branch), len(case.bus)))
        slope, shift = np.zeros(len(case.branch)), np.zeros(len(case.branch))
        for i, row in enumerate(case.branch):
            incidence[i, place[int(row[0])]] = 1.0
            incidence[i, place[int(row[1])]] = -1.0
            if row[10] > 0 and (closed is None or closed[i]):
                slope[i] = case.base / (row[3] * (row[8] or 1.0))
            shift[i] = np.radians(row[9])
        return cls(incidence, slope, shift)

    def factors(self) -> np.ndarray:
        """The flow of each branch for a MW put in at each bus, taken out evenly everywhere."""
        return self.slope[:, None] * self.incidence @ np.linalg.pinv(
            self.incidence.T @ (self.slope[:, None] * self.incidence)
        )

    def flows(self, injection: np.ndarray) -> np.ndarray:
        """The DC flows in MW for what each bus gives, which adds up to nothing."""
        moved = self.incidence.T @ (self.slope * self.shift)
        return self.factors() @ (injection + moved) - self.slope * self.shift

    def outage_factors(self) -> np.ndarray:
        """By branch and branch lost, the part of the lost flow it takes over; none where the
        loss splits the network."""
        across = self.factors() @ self.incidence.T
        with np.errstate(divide="ignore", invalid="ignore"):
            answer = across / (1.0 - np.diag(across))
        answer[:, np.diag(across) > 1.0 - 1e-6] = np.nan
        np.fill_diagonal(answer, np.nan)
        return answer


def outputs(case: Case) -> np.ndarray:
    """The outputs of the file, with the reference units taking up what is missing."""
    given = case.gen[:, 1] * (case.gen[:, 7] > 0)
    slack = np.flatnonzero((case.bus[case.at, 1] == 3) & (case.gen[:, 7] > 0))
    given[slack] += (case.load.sum() - given.sum()) / len(slack)
    return given


def injection(case: Case, given: np.ndarray, load: np.ndarray | None = None) -> np.ndarray:
    answer = -(case.load if load is None else load)
    np.add.at(answer, case.at, given)
    return answer


@dataclass
class Dispatch:
    """The least cost, with the output of each unit and the flow of each branch by step."""

    cost: float
    p: np.ndarray
    flow: np.ndarray
    price: np.ndarray


@dataclass
class Storage:
    bus: int
    power: float
    energy: float
    start: float
    efficiency: float
    end: float | None = None

    @property
    def least_at_the_end(self) -> float:
        return self.start if self.end is None else self.end


def dispatch(
    case: Case,
    profile: Sequence[float] = (1.0,),
    *,
    network: bool = True,
    step_h: float = 1.0,
    ramps: bool = False,
    storage: Sequence[Storage] = (),
    pieces: int = 0,
) -> Dispatch:
    """The cheapest dispatch of every step at once, as one linear program.

    A quadratic cost is taken as ``pieces`` straight pieces between the limits of the unit.
    ``ramps`` holds the units to the rate of ``RAMP_AGC`` from one step to the next. A storage
    ends with at least the energy it starts with, unless it has an ``end`` of its own.
    """
    net, steps = Network.of(case), len(profile)
    units, buses, stores = len(case.gen), len(case.bus), len(storage)
    # By step: outputs, costs, angles, charge, discharge, energy at the end of the step.
    width = 2 * units + buses + 3 * stores
    size = width * steps
    price = np.zeros(size)
    bounds: list[tuple[float | None, float | None]] = []
    equal, equals, under, unders = [], [], [], []
    minutes = 60.0 * step_h
    for t, factor in enumerate(profile):
        at = t * width
        price[at + units : at + 2 * units] = step_h
        bounds += [(row[9], row[8]) if row[7] > 0 else (0.0, 0.0) for row in case.gen]
        bounds += [(None, None)] * (units + buses)
        for store in storage:
            bounds += [(0.0, store.power)]
        for store in storage:
            bounds += [(0.0, store.power)]
        for store in storage:
            bounds += [(store.least_at_the_end if t == steps - 1 else 0.0, store.energy)]
        for unit in range(units):
            c2, c1, c0 = case.curve(unit)
            low, high = case.gen[unit, 9], case.gen[unit, 8]
            ends = np.linspace(low, high, pieces + 1) if c2 else np.array([low, max(high, low + 1.0)])
            assert not c2 or pieces, "a quadratic cost needs a number of pieces"
            for a, b in zip(ends[:-1], ends[1:], strict=True):
                if b <= a:
                    continue
                slope = c2 * (a + b) + c1
                row = np.zeros(size)
                row[at + unit], row[at + units + unit] = slope, -1.0
                under.append(row)
                unders.append(slope * a - (c2 * a * a + c1 * a + c0))
            if t and ramps and case.gen.shape[1] > 16 and case.gen[unit, 16] > 0.0:
                for sign in (1.0, -1.0):
                    row = np.zeros(size)
                    row[at + unit], row[at - width + unit] = sign, -sign
                    under.append(row)
                    unders.append(case.gen[unit, 16] * minutes)
        angles, first = at + 2 * units, at + 2 * units + buses
        balance = np.zeros((buses, size))
        balance[case.at, at + np.arange(units)] = 1.0
        if network:
            balance[:, angles : angles + buses] = -net.incidence.T @ (net.slope[:, None] * net.incidence)
            for i, rate in enumerate(case.rate):
                if net.slope[i] and np.isfinite(rate):
                    row = np.zeros(size)
                    row[angles : angles + buses] = net.slope[i] * net.incidence[i]
                    under += [row, -row]
                    unders += [rate + net.slope[i] * net.shift[i], rate - net.slope[i] * net.shift[i]]
        for i, store in enumerate(storage):
            balance[store.bus, [first + i, first + stores + i]] = -1.0, 1.0
            row = np.zeros(size)
            row[first + 2 * stores + i] = 1.0
            row[first + i], row[first + stores + i] = -store.efficiency * step_h, step_h / store.efficiency
            if t:
                row[first - width + 2 * stores + i] = -1.0
            equal.append(row)
            equals.append(0.0 if t else store.start)
        wanted = case.load * factor - net.incidence.T @ (net.slope * net.shift) * float(network)
        if network:
            equal += list(balance)
            equals += list(wanted)
        else:
            equal.append(balance.sum(axis=0))
            equals.append(wanted.sum())
    found = linprog(
        price, A_ub=np.array(under), b_ub=unders, A_eq=np.array(equal), b_eq=equals, bounds=bounds
    )
    assert found.status == 0, found.message
    values = found.x.reshape(steps, width)
    p, angle = values[:, :units], values[:, 2 * units : 2 * units + buses]
    return Dispatch(
        cost=float(found.fun),
        p=p,
        flow=net.slope * (angle @ net.incidence.T - net.shift),
        price=np.asarray(found.eqlin.marginals) / step_h,
    )


@dataclass
class Commitment:
    cost: float
    on: np.ndarray
    p: np.ndarray


def commitment(
    case: Case,
    profile: Sequence[float],
    *,
    on_before: bool,
    network: bool = False,
    step_h: float = 1.0,
    startup: Sequence[float] | None = None,
    min_up: Sequence[int] | None = None,
    min_down: Sequence[int] | None = None,
    reserve: float = 0.0,
    first_step_ramp: bool = False,
    start_ramp: bool = False,
    stop_cost: bool = True,
) -> Commitment:
    """The cheapest commitment, as a mixed-integer program over states, starts and outputs.

    ``on_before`` says whether the units run before the first step, at their output in the
    case. Costs are linear. The
    minimum times are in steps and count inside the horizon only. With ``start_ramp`` a unit
    that starts may reach its least output and one step of its ramp above it, and may stop from
    as much; without it the ramp counts from and to zero. Without ``stop_cost`` stopping is free.
    """
    steps, units, buses = len(profile), len(case.gen), len(case.bus)
    net = Network.of(case)
    start_cost = case.cost[:, 1] if startup is None else np.asarray(startup, dtype=float)
    # By step: on, start, stop, output, angle.
    width = 4 * units + buses
    size = width * steps
    aim, low, high, whole = np.zeros(size), np.zeros(size), np.zeros(size), np.zeros(size)
    rows, least, most = [], [], []

    def hold(row: np.ndarray, lower: float, upper: float) -> None:
        rows.append(row)
        least.append(lower)
        most.append(upper)

    for t, factor in enumerate(profile):
        at = t * width
        for u in range(units):
            c2, c1, c0 = case.curve(u)
            assert c2 == 0.0
            works = float(case.gen[u, 7] > 0)
            on, up, down, p = (at + part * units + u for part in range(4))
            aim[[on, up, down, p]] = c0 * step_h, start_cost[u], case.cost[u, 2] * stop_cost, c1 * step_h
            high[[on, up, down, p]] = works, 1.0, 1.0, case.gen[u, 8] * works
            whole[[on, up, down]] = 1.0
            row = np.zeros(size)
            row[[on, up, down]] = 1.0, -1.0, 1.0
            if t:
                row[on - width] = -1.0
            before_on = float(on_before) * works
            before = 0.0 if t else before_on
            hold(row, before, before)
            row = np.zeros(size)
            row[[up, down]] = 1.0
            hold(row, 0.0, 1.0)
            for limit, lower, upper in ((case.gen[u, 9], 0.0, np.inf), (case.gen[u, 8], -np.inf, 0.0)):
                row = np.zeros(size)
                row[p], row[on] = 1.0, -limit
                hold(row, lower, upper)
            for times, change, other in ((min_up, up, 0), (min_down, down, 1)):
                for later in range(t + 1, min(steps, t + int(times[u]))) if times is not None else ():
                    row = np.zeros(size)
                    row[later * width + u], row[change] = 1.0, 1.0 if other else -1.0
                    hold(row, -np.inf if other else 0.0, 1.0 if other else np.inf)
            rate = case.gen[u, 16] * 60.0 * step_h if case.gen.shape[1] > 16 else 0.0
            for sign, change in ((1.0, up), (-1.0, down)):
                if not rate or not (t or first_step_ramp):
                    continue
                row = np.zeros(size)
                row[p] = sign
                if t:
                    row[p - width] = -sign
                if start_ramp:
                    row[change] = -case.gen[u, 9]
                hold(row, -np.inf, rate + (0.0 if t else sign * case.gen[u, 1] * before_on))
        low[at + 4 * units : at + width], high[at + 4 * units : at + width] = -np.inf, np.inf
        balance = np.zeros((buses, size))
        balance[case.at, at + 3 * units + np.arange(units)] = 1.0
        if network:
            angles = slice(at + 4 * units, at + width)
            balance[:, angles] = -net.incidence.T @ (net.slope[:, None] * net.incidence)
            for i, rate_mw in enumerate(case.rate):
                row = np.zeros(size)
                row[angles] = net.slope[i] * net.incidence[i]
                hold(row, -rate_mw, rate_mw)
            for row, value in zip(balance, case.load * factor, strict=True):
                hold(row, value, value)
        else:
            hold(balance.sum(axis=0), case.load.sum() * factor, case.load.sum() * factor)
        if reserve:
            row = np.zeros(size)
            row[at : at + units] = case.gen[:, 8]
            hold(row, case.load.sum() * factor * (1.0 + reserve), np.inf)
    found = milp(
        aim, integrality=whole, bounds=Bounds(low, high),
        constraints=LinearConstraint(np.array(rows), least, most), options={"mip_rel_gap": 1e-9},
    )
    assert found.status == 0, found.message
    values = found.x.reshape(steps, width)
    return Commitment(
        float(found.fun), values[:, :units] > 0.5, values[:, 3 * units : 4 * units]
    )


def switching(case: Case) -> tuple[float, list[bool]]:
    """The least cost with any set of branches open, by a dispatch for every set, and its set."""
    best: tuple[float, list[bool]] = (np.inf, [])
    for closed in itertools.product((True, False), repeat=len(case.branch)):
        tried = copy.deepcopy(case)
        tried.branch[:, 10] = closed
        try:
            cost = dispatch(tried).cost
        except AssertionError:
            continue
        # The first of several that cost the same is the one with the fewest open.
        if cost < best[0] - 1e-6:
            best = cost, list(closed)
    return best


def expansion(
    case: Case, candidates: Sequence[tuple[int, int, float, float, float]], angle_deg: float = 60.0
) -> float:
    """The least cost of the lines to build so that some dispatch serves the load.

    A candidate is its two bus numbers, its reactance, its rating and its cost. The angle
    across every branch in service and across every line that is built is at most ``angle_deg``.
    """
    place = {int(number): i for i, number in enumerate(case.bus[:, 0])}
    net, widest = Network.of(case), np.radians(angle_deg)
    units, buses, count = len(case.gen), len(case.bus), len(candidates)
    # Outputs, angles, flows of the candidates, and whether each is built.
    size = units + buses + 2 * count
    aim, whole = np.zeros(size), np.zeros(size)
    aim[units + buses + count :] = [row[4] for row in candidates]
    whole[units + buses + count :] = 1.0
    low, high = np.full(size, -np.inf), np.full(size, np.inf)
    low[:units], high[:units] = case.gen[:, 9], case.gen[:, 8]
    low[units + buses + count :], high[units + buses + count :] = 0.0, 1.0
    rows, least, most = [], [], []
    balance = np.zeros((buses, size))
    balance[case.at, np.arange(units)] = 1.0
    balance[:, units : units + buses] = -net.incidence.T @ (net.slope[:, None] * net.incidence)
    for i, rate in enumerate(case.rate):
        row = np.zeros(size)
        row[units : units + buses] = net.incidence[i]
        rows.append(row)
        limit = min(widest, rate / net.slope[i])
        least.append(-limit)
        most.append(limit)
    # The angle across a line that is not built is free: no two buses are further apart than
    # every branch at its widest.
    apart = widest * buses
    for i, (first, second, x, rate, _cost) in enumerate(candidates):
        flow, built = units + buses + i, units + buses + count + i
        a, b = place[first], place[second]
        balance[[a, b], flow] = -1.0, 1.0
        across = np.zeros(size)
        across[[units + a, units + b]] = 1.0, -1.0
        for sign in (1.0, -1.0):
            row = np.zeros(size)
            row[flow], row[built] = sign, -rate
            rows.append(row)
            least.append(-np.inf)
            most.append(0.0)
            row = -sign * across * case.base / x
            row[flow], row[built] = sign, apart * case.base / x
            rows.append(row)
            least.append(-np.inf)
            most.append(apart * case.base / x)
            row = sign * across
            row[built] = apart - widest
            rows.append(row)
            least.append(-np.inf)
            most.append(apart)
    found = milp(
        aim, integrality=whole, bounds=Bounds(low, high),
        constraints=LinearConstraint(
            np.vstack([rows, balance]), [*least, *case.load], [*most, *case.load]
        ),
    )
    assert found.status == 0, found.message
    return float(found.fun)
