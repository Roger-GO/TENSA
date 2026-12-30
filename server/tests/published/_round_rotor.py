"""Round-rotor machines (PSS/E's GENROU) in the network of ``_network.py``, for the tests.

Two circuits on each axis, one subtransient reactance for both, and the saturation of PSS/E.
The field voltage and the mechanical torque stand still. A load is a current of the bus's
voltage by two exponents: 0 is constant power, 1 constant current, 2 constant impedance.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
from scipy.integrate import solve_ivp  # type: ignore[import-untyped]

from tests.published._network import Complex, Network, Real

_FIELDS = ["td1", "td2", "tq1", "tq2", "h", "d", "xd", "xq", "xd1", "xq1", "x2", "xl", "s10", "s12"]


@dataclass(frozen=True)
class RoundRotor:
    """The network, its machines' data on the system base, and the state it starts from."""

    network: Network
    data: dict[str, Real]
    ra: Real
    alpha: float  # exponent of the active power of a load
    beta: float  # and of the reactive power

    @staticmethod
    def read(raw: Path, dyr: Path, alpha: float = 2.0, beta: float = 2.0) -> RoundRotor:
        network = Network.read(raw)
        rows = {}
        for text in dyr.read_text(encoding="ascii").splitlines():
            part = [item.strip() for item in text.split("/")[0].split(",")]
            assert part[1] == "'GENROU'"
            rows[int(part[0])] = [float(value) for value in part[3:]]
        size = {}
        for line in raw.read_text(encoding="ascii").split("BEGIN GENERATOR DATA\n")[1].split("0 /")[0].splitlines():
            fields = line.split(",")
            size[int(fields[0])] = float(fields[8]) / network.base
        data = {}
        for place, name in enumerate(_FIELDS):
            values = np.array([rows[u.bus][place] for u in network.machines])
            scale = np.array([size[u.bus] for u in network.machines])
            data[name] = values * scale if name in ("h", "d") else values / scale if name[0] == "x" else values
        return RoundRotor(network, data, np.array([u.z.real for u in network.machines]), alpha, beta)

    # The states of each machine: angle, speed, e'q, e'd, psi 1d, psi 2q.

    def _saturation(self, eq: Real, ed: Real) -> Real:
        """S of the flux behind the subtransient reactance: B (E - A)^2 / E."""
        low, high = self.data["s10"], self.data["s12"] * 1.2
        flux = np.hypot(eq, ed)
        root = np.sqrt(np.divide(high, low, out=np.ones_like(low), where=low > 0))
        a = np.where(low > 0, (root - 1.2) / np.where(low > 0, root - 1.0, 1.0), 9.0)
        b = np.where(low > 0, low / (1.0 - a) ** 2, 0.0)
        return np.where(flux > a, b * (flux - a) ** 2 / flux, 0.0)

    def _behind(self, x: Real) -> tuple[Real, Real]:
        p = self.data
        _, _, e1q, e1d, psi1, psi2 = x
        eq = e1q * (p["x2"] - p["xl"]) / (p["xd1"] - p["xl"]) + psi1 * (p["xd1"] - p["x2"]) / (p["xd1"] - p["xl"])
        ed = e1d * (p["x2"] - p["xl"]) / (p["xq1"] - p["xl"]) + psi2 * (p["xq1"] - p["x2"]) / (p["xq1"] - p["xl"])
        return eq, ed

    def _currents(self, x: Real, v: Complex) -> tuple[Real, Real, Complex]:
        """Id and Iq out of each machine, and the same in the network's frame."""
        eq, ed = self._behind(x)
        turn = np.exp(1j * (x[0] - math.pi / 2.0))
        at = v[[self.network.index[u.bus] for u in self.network.machines]]
        i = ((ed + 1j * eq) * turn - at) / (self.ra + 1j * self.data["x2"])
        own = i / turn
        return own.real, own.imag, i

    def rate(self, x: Real, v: Complex, field: Real, torque: Real) -> Real:
        p = self.data
        _, speed, e1q, e1d, psi1, psi2 = x
        i_d, i_q, _ = self._currents(x, v)
        eq, ed = self._behind(x)
        s = self._saturation(eq, ed)
        torque_e = eq * i_q + ed * i_d
        slip_d = psi1 - e1q + (p["xd1"] - p["xl"]) * i_d
        slip_q = -psi2 + e1d + (p["xq1"] - p["xl"]) * i_q
        return np.array([
            2.0 * math.pi * self.network.hz * speed,
            (torque - torque_e - p["d"] * speed) / (2.0 * p["h"]),
            (field - e1q - (p["xd"] - p["xd1"]) * (i_d - (p["xd1"] - p["x2"]) / (p["xd1"] - p["xl"]) ** 2 * slip_d)
             - s * eq) / p["td1"],
            (-e1d + (p["xq"] - p["xq1"]) * (i_q - (p["xq1"] - p["x2"]) / (p["xq1"] - p["xl"]) ** 2 * slip_q)
             - s * ed * (p["xq"] - p["xl"]) / (p["xd"] - p["xl"])) / p["tq1"],
            -slip_d / p["td2"],
            slip_q / p["tq2"],
        ])

    def start(self) -> tuple[Real, Complex, Real, Real]:
        """The states, the voltages, the field voltages and the torques of the power flow."""
        n, p = self.network, self.data
        v = n.power_flow()
        into = n.ybus() @ v
        for bus, load in n.loads.items():
            into[n.index[bus]] += np.conj(load / v[n.index[bus]])
        at = [n.index[u.bus] for u in n.machines]
        i, terminal = into[at], v[at]
        behind = terminal + (self.ra + 1j * p["x2"]) * i
        flux = np.abs(behind)
        s = self._saturation(flux, np.zeros_like(flux))
        # On the rotor's q axis: E'' + j (Xq - X'') I / (1 + S (Xq - Xl) / (Xd - Xl)).
        k = 1.0 + s * (p["xq"] - p["xl"]) / (p["xd"] - p["xl"])
        delta = np.angle(behind + 1j * (p["xq"] - p["x2"]) / k * i)
        turn = np.exp(-1j * (delta - math.pi / 2.0))
        own, inner = i * turn, behind * turn
        i_d, i_q, ed, eq = own.real, own.imag, inner.real, inner.imag
        e1q = eq + (p["xd1"] - p["x2"]) * i_d
        e1d = ed - (p["xq1"] - p["x2"]) * i_q
        psi1, psi2 = e1q - (p["xd1"] - p["xl"]) * i_d, e1d + (p["xq1"] - p["xl"]) * i_q
        field = e1q + (p["xd"] - p["xd1"]) * i_d + s * eq
        x = np.array([delta, np.zeros_like(delta), e1q, e1d, psi1, psi2])
        torque = eq * i_q + ed * i_d
        assert float(np.abs(self.rate(x, v, field, torque)).max()) < 1e-9
        return x, v, field, torque

    def _load(self, v: Complex, v0: Complex) -> Complex:
        """The current the loads draw."""
        i = np.zeros(len(v), dtype=complex)
        for bus, s in self.network.loads.items():
            k = self.network.index[bus]
            r = abs(v[k]) / abs(v0[k])
            i[k] = np.conj(complex(s.real * r**self.alpha, s.imag * r**self.beta) / v[k])
        return i

    def modes(self) -> Complex:
        """The eigenvalues, from differences of the machines' and the network's equations."""
        x0, v0, field, torque = self.start()
        y, n, m = self.network.ybus(), len(v0), x0.size
        at = [self.network.index[u.bus] for u in self.network.machines]

        def both(z: Real) -> Real:
            x, v = z[:m].reshape(x0.shape), z[m : m + n] + 1j * z[m + n :]
            left = y @ v + self._load(v, v0)
            np.subtract.at(left, at, self._currents(x, v)[2])
            return np.concatenate([self.rate(x, v, field, torque).ravel(), left.real, left.imag])

        z0 = np.concatenate([x0.ravel(), v0.real, v0.imag])
        j = np.empty((len(z0), len(z0)))
        for k in range(len(z0)):
            step = np.zeros(len(z0))
            step[k] = 1e-5
            j[:, k] = (both(z0 + step) - both(z0 - step)) / 2e-5
        a = j[:m, :m] - j[:m, m:] @ np.linalg.solve(j[m:, m:], j[m:, :m])
        return np.linalg.eigvals(a)

    def simulate(self, stages: Sequence[tuple[float, Network, dict[int, complex]]], times: Real) -> tuple[Real, Real]:
        """Angles and speeds at ``times``; each stage is when it starts, its network and its faults.

        The loads are impedances, so the voltages follow from the states by one linear solve.
        """
        assert self.alpha == self.beta == 2.0
        x0, v0, field, torque = self.start()
        at = [self.network.index[u.bus] for u in self.network.machines]
        state, found = x0.ravel(), np.empty((len(times), 2, x0.shape[1]))
        for k, (begin, network, faults) in enumerate(stages):
            stop = stages[k + 1][0] if k + 1 < len(stages) else float(times[-1])
            y = network.ybus()
            for bus, s in network.loads.items():
                i = network.index[bus]
                y[i, i] += np.conj(s) / abs(v0[i]) ** 2
            for bus, admittance in faults.items():
                y[network.index[bus], network.index[bus]] += admittance
            inner = 1.0 / (self.ra + 1j * self.data["x2"])
            np.add.at(y, (at, at), inner)
            z = np.linalg.inv(y)

            def rate(_: float, flat: Real, z: Complex = z, inner: Complex = inner) -> Real:
                x = flat.reshape(x0.shape)
                eq, ed = self._behind(x)
                source = np.zeros(len(v0), dtype=complex)
                np.add.at(source, at, (ed + 1j * eq) * np.exp(1j * (x[0] - math.pi / 2.0)) * inner)
                return self.rate(x, z @ source, field, torque).ravel()

            run = solve_ivp(rate, (begin, stop), state, method="DOP853", rtol=1e-9, atol=1e-11, dense_output=True)
            assert run.success, run.message
            inside = (times >= begin) & (times <= stop)
            found[inside] = run.sol(times[inside]).T.reshape(-1, *x0.shape)[:, :2]
            state = run.y[:, -1]
        return found[:, 0], found[:, 1]


def with_load(network: Network, bus: int, power: complex) -> Network:
    """The network with another load at a bus, per unit."""
    return replace(network, loads={**network.loads, bus: power})
