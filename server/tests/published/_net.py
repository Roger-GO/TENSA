"""The equations of a network worked out from its MATPOWER file with numpy alone.

It shares no code with TENSA or with an engine: it reads the tables of the file itself and
follows the MATPOWER manual's branch model (a series impedance with half the charging at
each end, and an ideal transformer with its ratio and shift at the from end). Buses are
numbered by their place in the file.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import numpy as np

BUS_I, TYPE, PD, QD, GS, BS, VM, VA, KV = 0, 1, 2, 3, 4, 5, 7, 8, 9
GEN_BUS, PG, QMAX, QMIN, VG, GEN_ON, PMAX, PMIN = 0, 1, 3, 4, 5, 7, 8, 9
F, T, R, X, B, RATE, RATIO, SHIFT, ON = 0, 1, 2, 3, 4, 5, 8, 9, 10


def table(text: str, name: str) -> Any:
    """One matrix of the file, as an array of its numbers."""
    found = re.search(rf"mpc\.{name}\s*=\s*\[(.*?)\]\s*;", text, re.S)
    assert found, name
    rows = [re.sub(r"%.*", "", line).replace(";", " ").split() for line in found[1].splitlines()]
    width = min(len(row) for row in rows if row)
    return np.array([[float(v) for v in row[:width]] for row in rows if row])


class Net:
    """A network, its matrices and its solutions."""

    def __init__(self, path: Path) -> None:
        text = path.read_text("utf-8")
        found = re.search(r"mpc\.baseMVA\s*=\s*([\d.]+)", text)
        assert found
        self.base = float(found[1])
        self.bus, self.gen, self.branch = (table(text, n) for n in ("bus", "gen", "branch"))
        self.cost = table(text, "gencost") if "mpc.gencost" in text else None
        self.at = {int(number): i for i, number in enumerate(self.bus[:, BUS_I])}
        self.n = len(self.bus)
        self.ref = int(np.flatnonzero(self.bus[:, TYPE] == 3)[0])
        self.f = np.array([self.at[int(b)] for b in self.branch[:, F]])
        self.t = np.array([self.at[int(b)] for b in self.branch[:, T]])
        self.on = self.branch[:, ON] > 0
        self.unit_on = self.gen[:, GEN_ON] > 0
        self.unit_at = np.array([self.at[int(b)] for b in self.gen[:, GEN_BUS]])
        self.load = (self.bus[:, PD] + 1j * self.bus[:, QD]) / self.base
        self.schedule = np.where(self.unit_on, self.gen[:, PG], 0.0) / self.base

    # Names, as TENSA makes them: a circuit is numbered by its turn in the file.
    def bus_keys(self) -> list[str]:
        return [f"bus:{int(b)}" for b in self.bus[:, BUS_I]]

    def branch_keys(self) -> list[str]:
        seen: dict[tuple[int, int], int] = {}
        keys = []
        for one, two in self.branch[:, [F, T]].astype(int):
            pair = min(one, two), max(one, two)
            seen[pair] = seen.get(pair, 0) + 1
            keys.append(f"branch:{one}-{two}-{seen[pair]}")
        return keys

    def two_ports(self, r: Any = None) -> tuple[Any, Any, Any, Any]:
        """Yff, Yft, Ytf and Ytt of every branch, zero for one out of service."""
        r = self.branch[:, R] if r is None else r
        series = self.on / (r + 1j * self.branch[:, X])
        half = 0.5j * self.branch[:, B] * self.on
        ratio = np.where(self.branch[:, RATIO] == 0, 1.0, self.branch[:, RATIO])
        tap = ratio * np.exp(1j * np.radians(self.branch[:, SHIFT]))
        to = series + half
        return to / ratio**2, -series / tap.conj(), -series / tap, to

    def ybus(self, r: Any = None) -> Any:
        ff, ft, tf, tt = self.two_ports(r)
        y = np.diag((self.bus[:, GS] + 1j * self.bus[:, BS]) / self.base).astype(complex)
        np.add.at(y, (self.f, self.f), ff)
        np.add.at(y, (self.f, self.t), ft)
        np.add.at(y, (self.t, self.f), tf)
        np.add.at(y, (self.t, self.t), tt)
        return y

    def flows(self, v: Any, r: Any = None) -> tuple[Any, Any]:
        """The complex power into each branch at its two ends, in MVA."""
        ff, ft, tf, tt = self.two_ports(r)
        one = v[self.f] * (ff * v[self.f] + ft * v[self.t]).conj()
        two = v[self.t] * (tf * v[self.f] + tt * v[self.t]).conj()
        return one * self.base, two * self.base

    def solve(
        self, *, load: float = 1.0, generation: float = 1.0, q_limits: bool = False,
        r: Any = None, start: Any = None, tolerance: float = 1e-11,
        held_at: dict[int, float] | None = None,
    ) -> Any:
        """The bus voltages of the AC power flow by Newton's method, or None without one.

        ``load`` and ``generation`` multiply the loads and the schedules. With ``q_limits`` a
        bus past a limit is held there and the flow solved again; one that is held stays so.
        The reference bus has no limit. ``held_at`` is for a path on which a unit never leaves a
        limit: the buses at one and what they give, taken and added to, the reference among them.
        """
        y = self.ybus(r)
        held = np.zeros(self.n, dtype=bool)
        q_fixed = np.zeros(self.n)
        volts = np.ones(self.n)
        for i, bus in enumerate(self.unit_at):
            if self.unit_on[i]:
                volts[bus] = self.gen[i, VG]
        pv = np.isin(self.bus[:, TYPE], (2, 3))
        pv &= np.isin(np.arange(self.n), self.unit_at[self.unit_on])
        volts = np.where(pv, volts, 1.0)
        v = volts.astype(complex) if start is None else np.where(pv, volts, np.abs(start)) * np.exp(
            1j * np.angle(start)
        )
        p = -self.load.real * load
        np.add.at(p, self.unit_at, self.schedule * generation)
        high, low = np.zeros(self.n), np.zeros(self.n)
        np.add.at(high, self.unit_at, np.where(self.unit_on, self.gen[:, QMAX], 0) / self.base)
        np.add.at(low, self.unit_at, np.where(self.unit_on, self.gen[:, QMIN], 0) / self.base)
        for bus, given in (held_at or {}).items():
            held[bus], q_fixed[bus] = True, given
        while True:
            holds = pv & ~held
            q = -self.load.imag * load + q_fixed
            v = self._newton(y, v, p, q, holds, tolerance)
            if v is None or not q_limits:
                return v
            output = (v * (y @ v).conj()).imag + self.load.imag * load
            over = holds & (output > high + 1e-9)
            under = holds & (output < low - 1e-9)
            if held_at is None:
                over[self.ref] = under[self.ref] = False
            if not (over | under).any():
                return v
            q_fixed = np.where(over, high, np.where(under, low, q_fixed))
            held |= over | under
            if held_at is not None:
                held_at.update({int(i): float(q_fixed[i]) for i in np.flatnonzero(held)})

    def _newton(self, y: Any, v: Any, p: Any, q: Any, holds: Any, tolerance: float) -> Any:
        angle = np.flatnonzero(np.arange(self.n) != self.ref)
        size = np.flatnonzero(~holds)
        for _ in range(60):
            current = y @ v
            power = v * current.conj()
            miss = np.r_[(power.real - p)[angle], (power.imag - q)[size]]
            if np.abs(miss).max(initial=0.0) < tolerance:
                return v
            by_angle = 1j * np.diag(v) @ (np.diag(current) - y @ np.diag(v)).conj()
            unit = v / np.abs(v)
            by_size = np.diag(v) @ (y @ np.diag(unit)).conj() + np.diag(current.conj() * unit)
            jacobian = np.block([
                [by_angle.real[np.ix_(angle, angle)], by_size.real[np.ix_(angle, size)]],
                [by_angle.imag[np.ix_(size, angle)], by_size.imag[np.ix_(size, size)]],
            ])
            step = np.linalg.solve(jacobian, -miss)
            turned, sized = np.angle(v), np.abs(v)
            turned[angle] += step[: len(angle)]
            sized[size] += step[len(angle):]
            if not np.isfinite(step).all() or sized.max() > 10 or sized.min() < 0:
                return None
            v = sized * np.exp(1j * turned)
        return None

    # The DC power flow: flow = (angle from - angle to - shift) / (x * ratio).
    def dc_weights(self) -> Any:
        ratio = np.where(self.branch[:, RATIO] == 0, 1.0, self.branch[:, RATIO])
        return self.on / (self.branch[:, X] * ratio)

    def incidence(self) -> Any:
        a = np.zeros((len(self.branch), self.n))
        a[np.arange(len(a)), self.f] = 1.0
        a[np.arange(len(a)), self.t] = -1.0
        return a

    def ptdf(self, out: int | None = None) -> Any:
        """The flow on each branch for power put in at each bus, with branch ``out`` lost."""
        weights = self.dc_weights()
        if out is not None:
            weights[out] = 0.0
        a = self.incidence()
        flows = weights[:, None] * a
        keep = np.flatnonzero(np.arange(self.n) != self.ref)
        inverse = np.linalg.inv((a.T @ flows)[np.ix_(keep, keep)])
        found = np.zeros_like(a)
        found[:, keep] = flows[:, keep] @ inverse
        return found

    def lodf(self) -> Any:
        """The share of the flow of each branch lost (column) every other one takes over, by
        its definition: a transfer of 1 between the ends of the branch, with it gone."""
        h = self.ptdf()
        between = h[:, self.f] - h[:, self.t]
        found = between / (1.0 - np.diag(between))
        np.fill_diagonal(found, -1.0)
        return found

    def dc(
        self, out: int | None = None, load: float = 1.0, generation: float = 1.0
    ) -> tuple[Any, Any]:
        """The angles in rad and the flows in MW of the DC power flow."""
        weights = self.dc_weights()
        if out is not None:
            weights[out] = 0.0
        a = self.incidence()
        pushed = -weights * np.radians(self.branch[:, SHIFT])
        p = -self.load.real * load - self.bus[:, GS] / self.base
        np.add.at(p, self.unit_at, self.schedule * generation)
        keep = np.flatnonzero(np.arange(self.n) != self.ref)
        angles = np.zeros(self.n)
        matrix = (a.T @ (weights[:, None] * a))[np.ix_(keep, keep)]
        angles[keep] = np.linalg.solve(matrix, (p - a.T @ pushed)[keep])
        return angles, (weights * (a @ angles) + pushed) * self.base
