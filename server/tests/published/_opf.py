"""The least cost of a dispatch, by scipy's SLSQP on the equations of ``_net.Net``.

The DC problem is written in the outputs alone, with the flows by the shift factors; the AC one
in the voltages, angles and outputs, with the power balance of every bus as equations. A price is
the slope of the cost by the load of a bus: the DC ones from the multipliers of the limits that
bind, the AC ones by solving again with a little more load.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.optimize import minimize

from tests.published._net import GS, PMAX, PMIN, QMAX, QMIN, RATE, RATIO, SHIFT, Net, R, X


@dataclass
class Dispatch:
    """One solution: outputs in MW, flows in MW and prices in $/MWh."""

    cost: float
    p: Any
    prices: Any
    flows: Any
    v: Any = None


def costs(net: Net) -> tuple[Any, Any, Any]:
    """The quadratic, linear and constant term of each unit in service."""
    assert net.cost is not None and (net.cost[:, 0] == 2).all() and (net.cost[:, 3] == 3).all()
    return tuple(net.cost[net.unit_on][:, 4:7].T)  # type: ignore[return-value]


def dc_opf(net: Net, *, series: bool = False) -> Dispatch:
    """The DC optimal power flow. With ``series`` the susceptance of a branch is that of its
    whole impedance, x / (r^2 + x^2), and its ratio is left out, as PowerModels has it, and not
    1 / (x ratio)."""
    if series:
        net.branch[:, RATIO] = 0.0
        net.branch[:, X] = (net.branch[:, R] ** 2 + net.branch[:, X] ** 2) / net.branch[:, X]
    c2, c1, c0 = costs(net)
    at = net.unit_at[net.unit_on]
    low, high = net.gen[net.unit_on][:, PMIN], net.gen[net.unit_on][:, PMAX]
    shift = net.ptdf()
    pushed = -net.dc_weights() * np.radians(net.branch[:, SHIFT]) * net.base
    drawn = net.load.real * net.base + net.bus[:, GS]
    fixed = shift @ (-drawn - net.incidence().T @ pushed) + pushed
    by_unit = shift[:, at]
    rate = np.where(net.branch[:, RATE] > 0, net.branch[:, RATE], np.inf)
    held = np.flatnonzero(np.isfinite(rate) & net.on)
    scale = max(1.0, float(c1.max()) * drawn.sum())
    found = minimize(
        lambda p: float((c2 * p**2 + c1 * p).sum()) / scale,
        np.clip(low + (high - low) * (drawn.sum() - low.sum()) / (high - low).sum(), low, high),
        jac=lambda p: (2 * c2 * p + c1) / scale,
        bounds=list(zip(low, high, strict=True)),
        constraints=[
            {"type": "eq", "fun": lambda p: (p.sum() - drawn.sum()) / net.base,
             "jac": lambda p: np.ones(len(p)) / net.base},
            {"type": "ineq", "fun": lambda p: (rate - by_unit @ p - fixed)[held] / net.base,
             "jac": lambda p: -by_unit[held] / net.base},
            {"type": "ineq", "fun": lambda p: (rate + by_unit @ p + fixed)[held] / net.base,
             "jac": lambda p: by_unit[held] / net.base},
        ],
        method="SLSQP", options={"ftol": 1e-15, "maxiter": 1000},
    )
    p = found.x
    flows = by_unit @ p + fixed
    assert abs(p.sum() - drawn.sum()) < 1e-6 and (np.abs(flows[held]) < rate[held] + 1e-6).all()
    # The slope of the cost of every unit between its limits is the price at its bus, which is
    # one price for all less what the lines at their limit add.
    free = (p > low + 1e-4) & (p < high - 1e-4)
    full = held[np.abs(flows[held]) > rate[held] - 1e-4]
    slope = 2 * c2 * p + c1
    known = np.c_[np.ones(free.sum()), shift[np.ix_(full, at[free])].T]
    parts, *_ = np.linalg.lstsq(known, slope[free], rcond=None)
    assert np.allclose(known @ parts, slope[free], atol=1e-3), "not the least cost"
    prices = parts[0] + shift[full].T @ parts[1:]
    moves = high > low + 1e-4
    assert (slope >= prices[at] - 1e-3)[moves & (p <= low + 1e-4)].all(), "not the least cost"
    assert (slope <= prices[at] + 1e-3)[moves & (p >= high - 1e-4)].all(), "not the least cost"
    return Dispatch(float((c2 * p**2 + c1 * p + c0).sum()), p, prices, flows)


def ac_opf(net: Net, *, prices: bool = False) -> Dispatch:
    """The AC optimal power flow, with the limit of a branch on the MVA at both its ends."""
    c2, c1, c0 = costs(net)
    on = net.unit_on
    at, units, n, base = net.unit_at[on], int(on.sum()), net.n, net.base
    y, rate = net.ybus(), net.branch[:, RATE] / base
    held = np.flatnonzero((rate > 0) & net.on)
    ff, ft, tf, tt = net.two_ports()
    lines = np.arange(len(net.branch))
    yf, yt = np.zeros((2, len(lines), n), complex)
    yf[lines, net.f], yf[lines, net.t], yt[lines, net.f], yt[lines, net.t] = ff, ft, tf, tt
    gen, bus = net.gen[on], net.bus
    reach = np.zeros((n, units))
    reach[at, np.arange(units)] = 1.0

    def split(x: Any) -> tuple[Any, Any, Any]:
        return x[n : 2 * n] * np.exp(1j * x[:n]), x[2 * n : 2 * n + units], x[2 * n + units :]

    def balance(x: Any) -> Any:
        v, p, q = split(x)
        left = v * (y @ v).conj() + net.load - reach @ (p + 1j * q)
        return np.r_[left.real, left.imag, x[net.ref]]

    def slopes(v: Any, ends: Any, rows: Any) -> tuple[Any, Any]:
        """The derivative of v[ends] * conj(rows @ v) by the angles and the sizes."""
        current = rows @ v
        pick = np.zeros((len(ends), n))
        pick[np.arange(len(ends)), ends] = 1.0
        unit = v / np.abs(v)
        turn = 1j * (pick * (v[ends] * current.conj())[:, None] - v[ends][:, None] * (rows * v).conj())
        size = pick * (unit[ends] * current.conj())[:, None] + v[ends][:, None] * (rows * unit).conj()
        return turn, size

    def balance_slope(x: Any) -> Any:
        v, _p, _q = split(x)
        turn, size = slopes(v, np.arange(n), y)
        none = np.zeros_like(reach)
        pinned = np.zeros((1, len(x)))
        pinned[0, net.ref] = 1.0
        return np.r_[np.c_[turn.real, size.real, -reach, none],
                     np.c_[turn.imag, size.imag, none, -reach], pinned]

    def spare(x: Any) -> Any:
        v, _p, _q = split(x)
        ends = np.r_[v[net.f] * (yf @ v).conj(), v[net.t] * (yt @ v).conj()]
        return np.r_[rate, rate][both] ** 2 - np.abs(ends[both]) ** 2

    def spare_slope(x: Any) -> Any:
        v, _p, _q = split(x)
        out = []
        for ends, rows in ((net.f, yf), (net.t, yt)):
            power = v[ends] * (rows @ v).conj()
            turn, size = slopes(v, ends, rows)
            both_ways = np.c_[turn, size]
            out.append(-2 * (power.conj()[:, None] * both_ways).real)
        return np.c_[np.r_[out[0], out[1]][both], np.zeros((len(both), 2 * units))]

    both = np.r_[held, held + len(lines)]
    limits = [
        *[(-np.pi, np.pi)] * n, *zip(bus[:, 12], bus[:, 11], strict=True),
        *zip(gen[:, PMIN] / base, gen[:, PMAX] / base, strict=True),
        *zip(gen[:, QMIN] / base, gen[:, QMAX] / base, strict=True),
    ]
    scale = max(1.0, float(c1.max()) * net.load.real.sum() * base)

    def solve(start: Any) -> tuple[Any, float]:
        found = minimize(
            lambda x: float((c2 * (split(x)[1] * base) ** 2 + c1 * split(x)[1] * base).sum()) / scale,
            start,
            jac=lambda x: np.r_[np.zeros(2 * n), (2 * c2 * split(x)[1] * base + c1) * base,
                                np.zeros(units)] / scale,
            bounds=limits,
            constraints=[{"type": "eq", "fun": balance, "jac": balance_slope},
                         {"type": "ineq", "fun": spare, "jac": spare_slope}],
            method="SLSQP", options={"ftol": 1e-14, "maxiter": 500},
        )
        assert np.abs(balance(found.x)).max() < 1e-8 and spare(found.x).min(initial=0) > -1e-8
        return found.x, float(found.fun) * scale + float(c0.sum())

    middle = np.array([(low + high) / 2 for low, high in limits[n:]])
    x, cost = solve(np.r_[np.zeros(n), middle])
    v, p, _q = split(x)
    found = np.zeros(n)
    if prices:
        load, step = net.load.copy(), 0.5 / base
        for i in range(n):
            around = []
            for sign in (1, -1):
                net.load = load.copy()
                net.load[i] += sign * step
                around.append(solve(x)[1])
            found[i] = (around[0] - around[1]) / (2 * step * base)
        net.load = load
    return Dispatch(cost, p * base, found, net.flows(v)[0].real, v)


__all__ = ["Dispatch", "ac_opf", "costs", "dc_opf"]
