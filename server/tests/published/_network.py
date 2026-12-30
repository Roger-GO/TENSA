"""A small power system program of the tests' own, in numpy and scipy.

It reads the RAW and DYR files of ``cases`` with a reader of its own and shares no code with
TENSA or any of its engines, so what it answers is an ``independent`` value. It has the power
flow, the bus impedances of the three sequences, and classical machines behind a transient
reactance: their modes and their swing. Loads are constant impedances in the last two.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy.integrate import solve_ivp  # type: ignore[import-untyped]
from scipy.optimize import fsolve  # type: ignore[import-untyped]

Complex = NDArray[np.complex128]
Real = NDArray[np.float64]


@dataclass(frozen=True)
class Branch:
    f: int
    t: int
    ckt: str
    z: complex
    b: float
    ratio: complex
    transformer: bool

    @property
    def key(self) -> str:
        """The key TENSA gives it."""
        return f"branch:{self.f}-{self.t}-{self.ckt}"

    def pi(self, z: complex | None = None, b: float | None = None) -> Complex:
        """The two-port, with the ideal ratio at the from side."""
        y = 1.0 / (self.z if z is None else z)
        half = 0.5j * (self.b if b is None else b)
        n = self.ratio
        return np.array([[(y + half) / abs(n) ** 2, -y / np.conj(n)], [-y / n, y + half]])


@dataclass(frozen=True)
class Machine:
    bus: int
    p: float
    q: float
    v_set: float
    z: complex  # the source impedance on the system base
    h: float  # seconds on the system base
    d: float  # per unit torque per per-unit speed, on the system base


@dataclass(frozen=True)
class Network:
    base: float
    hz: float
    buses: tuple[int, ...]
    kv: dict[int, float]
    kind: dict[int, int]
    angle: dict[int, float]
    loads: dict[int, complex]  # per unit, at the power flow's voltage
    shunts: dict[int, complex]
    machines: tuple[Machine, ...]
    branches: tuple[Branch, ...]
    index: dict[int, int] = field(default_factory=dict)

    # ---- the files ------------------------------------------------------------------------

    @staticmethod
    def read(raw: Path, dyr: Path | None = None) -> Network:
        rows = [line.split("/")[0] for line in raw.read_text(encoding="ascii").splitlines()]
        base, hz = float(rows[0].split(",")[1]), float(rows[0].split(",")[5])
        sections: list[list[list[str]]] = [[]]
        for line in rows[3:]:
            fields = [part.strip().strip("'").strip() for part in line.split(",")]
            if fields[0] in ("0", "Q"):
                sections.append([])
            elif fields != [""]:
                sections[-1].append(fields)
        bus, load, shunt, gen, line_, trafo = sections[:6]
        dynamics: dict[int, tuple[float, float]] = {}
        if dyr is not None:
            for text in dyr.read_text(encoding="ascii").splitlines():
                part = [item.strip() for item in text.split("/")[0].split(",")]
                if part[1] == "'GENCLS'":
                    dynamics[int(part[0])] = float(part[3]), float(part[4])
        loads: dict[int, complex] = {}
        for row in load:
            loads[int(row[0])] = loads.get(int(row[0]), 0j) + complex(float(row[5]), float(row[6])) / base
        machines = []
        for row in gen:
            size = float(row[8]) / base
            h, d = dynamics.get(int(row[0]), (0.0, 0.0))
            machines.append(Machine(int(row[0]), float(row[2]) / base, float(row[3]) / base, float(row[6]),
                                    complex(float(row[9]), float(row[10])) / size, h * size, d * size))
        branches = [
            Branch(int(r[0]), int(r[1]), r[2], complex(float(r[3]), float(r[4])), float(r[5]), 1.0, False)
            for r in line_
        ]
        for i in range(0, len(trafo), 4):
            first, z, one, two = trafo[i : i + 4]
            scale = base / float(z[2])
            ratio = float(one[0]) / float(two[0]) * np.exp(1j * math.radians(float(one[2])))
            branches.append(Branch(int(first[0]), int(first[1]), first[3],
                                   complex(float(z[0]), float(z[1])) * scale, 0.0, complex(ratio), True))
        numbers = tuple(int(row[0]) for row in bus)
        return Network(
            base, hz, numbers,
            {int(r[0]): float(r[2]) for r in bus}, {int(r[0]): int(r[3]) for r in bus},
            {int(r[0]): math.radians(float(r[8])) for r in bus},
            loads, {int(r[0]): complex(float(r[3]), float(r[4])) / base for r in shunt},
            tuple(machines), tuple(branches), {n: i for i, n in enumerate(numbers)},
        )

    def without(self, *keys: str) -> Network:
        """The same with branches out of service."""
        assert set(keys) <= {branch.key for branch in self.branches}, keys
        return replace(self, branches=tuple(b for b in self.branches if b.key not in keys))

    # ---- the network ----------------------------------------------------------------------

    def ybus(self) -> Complex:
        """The admittance matrix of the branches and shunts, with no load and no machine."""
        y = np.zeros((len(self.buses),) * 2, dtype=complex)
        for branch in self.branches:
            ends = [self.index[branch.f], self.index[branch.t]]
            y[np.ix_(ends, ends)] += branch.pi()
        for bus, shunt in self.shunts.items():
            y[self.index[bus], self.index[bus]] += shunt
        return y

    def power_flow(self) -> Complex:
        """The bus voltages: the slack's and the machines' voltages held, the rest solved."""
        y, n = self.ybus(), len(self.buses)
        s = np.zeros(n, dtype=complex)
        v = np.ones(n)
        for machine in self.machines:
            s[self.index[machine.bus]] += machine.p
            v[self.index[machine.bus]] = machine.v_set
        for bus, load in self.loads.items():
            s[self.index[bus]] -= load
        kind = np.array([self.kind[bus] for bus in self.buses])
        turn, free = np.flatnonzero(kind != 3), np.flatnonzero(kind == 1)
        slack = self.angle[self.buses[int(np.flatnonzero(kind == 3)[0])]]

        def voltages(x: Real) -> Complex:
            angle, size = np.full(n, slack), v.copy()
            angle[turn], size[free] = x[: len(turn)], x[len(turn) :]
            return np.asarray(size * np.exp(1j * angle))

        def mismatch(x: Real) -> Real:
            u = voltages(x)
            left = u * np.conj(y @ u) - s
            return np.concatenate([left.real[turn], left.imag[free]])

        x, _, ok, text = fsolve(mismatch, np.concatenate([np.full(len(turn), slack), v[free]]),
                                full_output=True, xtol=1e-13)
        assert ok == 1 or float(np.abs(mismatch(x)).max()) < 1e-10, text
        return voltages(x)

    # ---- faults ---------------------------------------------------------------------------

    def zbus(self, sequence: int = 1, **how: Any) -> Complex:
        """The bus impedance matrix of one sequence; ``how`` as in ``ybus_of``."""
        return np.asarray(np.linalg.inv(self.ybus_of(sequence, **how)))

    def ybus_of(
        self,
        sequence: int = 1,
        *,
        line: complex = 1.0,
        line_b: float = 1.0,
        transformer: float = 1.0,
        machine: float = 1.0,
        connection: str = "YNyn",
        machine_factor: Callable[[Machine], float] | None = None,
        transformer_factor: Callable[[Branch], float] | None = None,
        loads: Complex | None = None,
        shunts: bool = False,
        charging: bool = True,
        nominal: bool = False,
        machines: bool = True,
        order: float = 1.0,
    ) -> Complex:
        """The bus admittance matrix of one sequence, its machines behind their impedance.

        ``line`` is the ratio of the resistance (real part) and of the reactance (imaginary part)
        of a line to its positive-sequence ones; ``transformer`` and ``machine`` those of a
        transformer's impedance and of a machine's reactance. ``loads`` puts the loads in, at
        these voltages, and ``shunts`` the shunts. ``nominal`` takes every ratio as 1. A part of
        the zero sequence that is earthed nowhere is held by 1e-12 per unit at each bus, which
        carries nothing. ``order`` multiplies every reactance and every susceptance, for a harmonic.
        """
        ratio = complex(line) if isinstance(line, complex) else complex(line, line)
        y = np.eye(len(self.buses), dtype=complex) * (0.0 if sequence else 1e-12)
        for branch in self.branches:
            here = replace(branch, ratio=1.0) if nominal else branch
            if sequence == 2:
                here = replace(here, ratio=np.conj(here.ratio))
            ends = [self.index[branch.f], self.index[branch.t]]
            if not branch.transformer:
                z = complex(branch.z.real * ratio.real, branch.z.imag * ratio.imag * order)
                y[np.ix_(ends, ends)] += here.pi(z, branch.b * line_b * order if charging else 0.0)
                continue
            z = branch.z * transformer * (transformer_factor(branch) if transformer_factor else 1.0)
            z = complex(z.real, z.imag * order)
            two_port = here.pi(z, 0.0)
            if sequence != 0:
                y[np.ix_(ends, ends)] += two_port
            elif connection == "YNyn":
                # A star with both neutrals earthed turns the zero sequence through no angle.
                y[np.ix_(ends, ends)] += replace(here, ratio=abs(here.ratio)).pi(z, 0.0)
            elif connection == "Dyn":
                y[ends[1], ends[1]] += two_port[1, 1]
            elif connection == "YNd":
                y[ends[0], ends[0]] += two_port[0, 0]
        for unit in self.machines if machines else ():
            z = complex(unit.z.real, unit.z.imag * machine * order) * (machine_factor(unit) if machine_factor else 1.0)
            y[self.index[unit.bus], self.index[unit.bus]] += 1.0 / z
        if loads is not None:
            for bus, load in self.loads.items():
                i = self.index[bus]
                y[i, i] += np.conj(load) / abs(loads[i]) ** 2
        if shunts:
            for bus, shunt in self.shunts.items():
                y[self.index[bus], self.index[bus]] += shunt
        return y

    def unshifted(self) -> Network:
        """The network with every phase shift at 0, as IEC 60909 is worked out."""
        return replace(self, branches=tuple(replace(b, ratio=abs(b.ratio)) for b in self.branches))

    def kiloamperes(self, bus: int) -> float:
        """One per unit of current at a bus."""
        return self.base / (math.sqrt(3.0) * self.kv[bus])

    # ---- the three phases -----------------------------------------------------------------

    def three_phase(
        self, shares: Mapping[int, tuple[float, float, float]], second: Mapping[str, Any], zero: Mapping[str, Any]
    ) -> tuple[Complex, dict[str, Complex]]:
        """The phase voltages (one row a bus) and the flows into each branch at its from end.

        ``shares`` splits the load of a bus over the phases, from each phase to earth at
        constant power, and a shunt is from each phase to earth. A machine holds the size of its
        bus's positive-sequence voltage and its whole power, and is its impedance to the other two sequences, whose data ``second`` and
        ``zero`` are, as in ``ybus_of``. The unknowns are the voltages of the three sequences.
        """
        n = len(self.buses)
        y1 = self.ybus_of(1, machines=False, shunts=True)
        y2 = self.ybus_of(2, shunts=True, **second)
        y0 = self.ybus_of(0, shunts=True, **zero)
        a = np.exp(2j * math.pi / 3.0)
        phases = np.array([[1, 1, 1], [1, a * a, a], [1, a, a * a]])  # of (zero, first, second)
        load = np.zeros((n, 3), dtype=complex)
        for bus, power in self.loads.items():
            load[self.index[bus]] = 3.0 * power * np.array(shares.get(bus, (1 / 3, 1 / 3, 1 / 3)))
        start = self.power_flow()
        held = {self.index[u.bus]: u for u in self.machines}
        reference = next(i for i, bus in enumerate(self.buses) if self.kind[bus] == 3)
        # What the machines of a bus take in the two sequences they do not feed.
        own2 = y2 - self.ybus_of(2, machines=False, shunts=True, **{k: v for k, v in second.items() if k != "machine"})
        own0 = y0 - self.ybus_of(0, machines=False, shunts=True, **{k: v for k, v in zero.items() if k != "machine"})

        def split(x: Real) -> tuple[Complex, Complex, Complex]:
            whole = (x[: 3 * n] + 1j * x[3 * n :]).reshape(3, n)
            return whole[0], whole[1], whole[2]

        def mismatch(x: Real) -> Real:
            v1, v2, v0 = split(x)
            volts = np.column_stack([v0, v1, v2]) @ phases.T
            drawn = np.conj(load / volts) / 3.0
            i0, i1, i2 = (drawn @ np.conj(phases))[:, :].T
            left1, left2, left0 = y1 @ v1 + i1, y2 @ v2 + i2, y0 @ v0 + i0
            for i, unit in held.items():
                given = v1[i] * np.conj(left1[i])
                if i == reference:
                    left1[i] = v1[i] - unit.v_set * np.exp(1j * self.angle[unit.bus])
                    continue
                taken = own2[i, i].real * abs(v2[i]) ** 2 + own0[i, i].real * abs(v0[i]) ** 2
                left1[i] = complex(given.real - taken - unit.p, abs(v1[i]) - unit.v_set)
            left = np.concatenate([left1, left2, left0])
            return np.concatenate([left.real, left.imag])

        zeros = np.zeros(n)
        first = np.concatenate([start.real, zeros, zeros, start.imag, zeros, zeros])
        x, _, _, text = fsolve(mismatch, first, full_output=True, xtol=1e-13)
        assert float(np.abs(mismatch(x)).max()) < 1e-9, text
        v1, v2, v0 = split(x)
        flows = {}
        for branch in self.branches:
            ends = [self.index[branch.f], self.index[branch.t]]
            alone = replace(self, branches=(branch,), shunts={}, loads={})
            rows = [
                (alone.ybus_of(s, machines=False, **{k: v for k, v in how.items() if k != "machine"})
                 - (0 if s else np.eye(n) * 1e-12))[ends[0]] @ v
                for s, how, v in ((0, zero, v0), (1, {}, v1), (2, second, v2))
            ]
            current = phases @ np.array(rows)
            volts = phases @ np.array([v0[ends[0]], v1[ends[0]], v2[ends[0]]])
            flows[branch.key] = volts * np.conj(current) / 3.0
        return np.column_stack([v0, v1, v2]) @ phases.T, flows

    def series_loss(self, volts: Complex, zero: Mapping[str, Any]) -> float:
        """The active power the branches lose, in MW, at the phase voltages of ``three_phase``."""
        a = np.exp(2j * math.pi / 3.0)
        total = 0.0
        for sequence, turn, how in ((0, (1, 1, 1), zero), (1, (1, a, a * a), {}), (2, (1, a * a, a), {})):
            v = volts @ np.array(turn) / 3.0
            y = self.ybus_of(sequence, machines=False, **{k: x for k, x in how.items() if k != "machine"})
            total += float((v @ np.conj(y @ v)).real)
        return total * self.base

    # ---- classical machines ---------------------------------------------------------------

    def classical(
        self, fault: Mapping[int, complex] | None = None, v: Complex | None = None, out: tuple[int, ...] = ()
    ) -> Classical:
        """The machines alone, the network and the loads reduced to their internal nodes.

        ``v`` is the voltage the loads are impedances at (left out, that of the power flow), and
        ``out`` the buses whose machine is cut off.
        """
        v = self.power_flow() if v is None else v
        n, m = len(self.buses), len(self.machines)
        y = np.zeros((n + m, n + m), dtype=complex)
        y[:n, :n] = self.ybus()
        for bus, load in self.loads.items():
            i = self.index[bus]
            y[i, i] += np.conj(load) / abs(v[i]) ** 2
        for bus, admittance in (fault or {}).items():
            y[self.index[bus], self.index[bus]] += admittance
        for k, unit in enumerate(self.machines):
            i = self.index[unit.bus]
            step = 0.0 if unit.bus in out else 1.0 / unit.z
            y[i, i] += step
            y[n + k, n + k] += step
            y[i, n + k] -= step
            y[n + k, i] -= step
        solve = np.linalg.solve(y[:n, :n], y[:n, n:])
        reduced = y[n:, n:] - y[n:, :n] @ solve
        return Classical(self, reduced, -solve)

    def internal(self, v: Complex | None = None) -> Complex:
        """The voltages behind the machines' reactances, on the power flow."""
        v = self.power_flow() if v is None else v
        current = self.ybus() @ v
        for bus, load in self.loads.items():
            current[self.index[bus]] += np.conj(load / v[self.index[bus]])
        return np.array([v[self.index[u.bus]] + u.z * current[self.index[u.bus]] for u in self.machines])


@dataclass(frozen=True)
class Classical:
    """The network seen from the internal nodes of the machines."""

    network: Network
    y: Complex
    to_buses: Complex

    def power(self, e: Complex) -> Real:
        return np.asarray((e * np.conj(self.y @ e)).real)

    def state_matrix(self, e: Complex) -> Real:
        """Of the angles in rad and the speeds in per unit, about the internal voltages ``e``."""
        units, m = self.network.machines, len(e)
        k = (e[:, None] * np.conj(self.y * e[None, :])).imag
        slope = np.array(k)  # dP_i/d(delta_j) for j != i
        np.fill_diagonal(slope, 0.0)
        np.fill_diagonal(slope, -slope.sum(axis=1))
        two_h = np.array([2.0 * unit.h for unit in units])
        a = np.zeros((2 * m, 2 * m))
        a[:m, m:] = np.eye(m) * 2.0 * math.pi * self.network.hz
        a[m:, :m] = -slope / two_h[:, None]
        a[m:, m:] = -np.diag([unit.d for unit in units]) / two_h[:, None]
        return a


def swing(
    stages: Sequence[tuple[float, Classical]], e: Complex, t_end: float, times: Real | None = None
) -> tuple[Real, Real, Real]:
    """Times, rotor angles in rad and speeds in per unit, one column a machine.

    ``stages`` are the networks with the time each comes in, the first at 0. The mechanical
    powers are those of the first at the voltages ``e``.
    """
    units = stages[0][1].network.machines
    m, size = len(units), np.abs(e)
    mechanical = stages[0][1].power(e)
    omega = 2.0 * math.pi * stages[0][1].network.hz
    two_h, damping = np.array([2.0 * u.h for u in units]), np.array([u.d for u in units])
    grid = np.linspace(0.0, t_end, 2001) if times is None else times
    state = np.concatenate([np.angle(e), np.zeros(m)])
    found = np.empty((len(grid), 2 * m))
    for k, (start, reduced) in enumerate(stages):
        stop = stages[k + 1][0] if k + 1 < len(stages) else max(t_end, float(grid[-1]))

        def rate(_: float, x: Real, reduced: Classical = reduced) -> Real:
            electric = reduced.power(size * np.exp(1j * x[:m]))
            speed = x[m:]
            return np.concatenate([omega * speed, (mechanical - electric - damping * speed) / two_h])

        run = solve_ivp(rate, (start, stop), state, method="DOP853", rtol=1e-10, atol=1e-12, dense_output=True)
        assert run.success, run.message
        inside = (grid >= start) & (grid <= stop)
        found[inside] = run.sol(grid[inside]).T
        state = run.y[:, -1]
    return grid, found[:, :m], found[:, m:]


def fault_currents(z1: complex, z2: complex, z0: complex, v: complex = 1.0, zf: complex = 0.0) -> dict[str, float]:
    """The current of a faulted phase for the four faults, per unit (Fortescue's networks).

    ``zf`` is from each faulted phase to earth, or between the two phases.
    """
    a = np.exp(2j * math.pi / 3.0)
    second, zero = z2 + zf, z0 + zf
    i1 = v / (z1 + zf + second * zero / (second + zero))
    i2, i0 = -i1 * zero / (second + zero), -i1 * second / (second + zero)
    return {
        "three_phase": abs(v / (z1 + zf)),
        "line_to_ground": abs(3.0 * v / (z1 + z2 + z0 + 3.0 * zf)),
        "line_to_line": abs(math.sqrt(3.0) * v / (z1 + z2 + zf)),
        "double_line_to_ground": max(abs(i0 + a * a * i1 + a * i2), abs(i0 + a * i1 + a * a * i2)),
    }
