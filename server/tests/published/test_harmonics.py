"""Harmonic voltages against the network of each order worked out in the test.

A balanced load draws harmonic currents whose phases turn by the order: the 7th is of the
positive sequence, the 5th of the negative one and the 3rd of the zero sequence. So each order
is one linear network, with every reactance and susceptance times the order, and a voltage of
nothing at the reference bus, which VeraGrid holds with an ideal source and says so.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pytest

from tests.published._bench import CASES, Bench
from tests.published._network import Network

pytestmark = pytest.mark.integration

_SOURCE = "harmonic bus impedances of the sequence of each order, tests/published/_network.py"
_OPTIONS = {"line_r0_r1": 2.0, "line_x0_x1": 3.0, "line_b0_b1": 0.6, "transformer_connection": "YNyn",
            "transformer_x0_x1": 0.9, "machine_x2_x1": 1.2, "machine_x0_x1": 0.5}
_ZERO: dict[str, Any] = {"line": complex(2.0, 3.0), "line_b": 0.6, "transformer": 0.9, "machine": 0.5}
#: Load bus, order, percent and angle in degrees.
_ROWS = {
    "wscc9_classical": [(5, 5, 20.0, 0.0), (5, 7, 14.0, 30.0), (6, 5, 10.0, 60.0), (8, 11, 9.0, 0.0), (8, 3, 5.0, 0.0)],
    "mesh6": [(5, 5, 20.0, 10.0), (6, 5, 15.0, -40.0), (5, 7, 12.0, 0.0), (6, 7, 6.0, 90.0), (5, 3, 4.0, 0.0)],
}


@pytest.mark.parametrize("system", _ROWS)
@pytest.mark.parametrize("connection", ["YNyn", "YNd"])
def test_harmonic_voltages_of_balanced_loads(bench: Bench, system: str, connection: str) -> None:
    network = Network.read(CASES / f"{system}.raw")
    bench.open(system, f"{system}.raw", f"{system}.dyr")
    v = network.power_flow()
    others = [i for b, i in network.index.items() if network.kind[b] != 3]
    volts: dict[int, np.ndarray] = {}
    for order in sorted({row[1] for row in _ROWS[system]}):
        current = np.zeros(len(v), dtype=complex)
        for bus, at, percent, angle in _ROWS[system]:
            if at == order:
                i = network.index[bus]
                first = np.conj(network.loads[bus] / v[i])
                current[i] -= abs(first) * percent / 100.0 * np.exp(1j * (order * np.angle(first) + math.radians(angle)))
        sequence = order % 3
        how = {**_ZERO, "connection": connection} if sequence == 0 else {"machine": 1.2} if sequence == 2 else {}
        y = network.ybus_of(sequence, order=float(order), **how)
        for bus, shunt in network.shunts.items():
            y[network.index[bus], network.index[bus]] += complex(shunt.real, shunt.imag * order)
        found = np.zeros(len(v), dtype=complex)
        found[others] = np.linalg.solve(y[np.ix_(others, others)], current[others])
        volts[order] = found
    rows = [{"key": f"load:{b}-1", "order": h, "percent": p, "angle_deg": a} for b, h, p, a in _ROWS[system]]
    options = {**_OPTIONS, "transformer_connection": connection, "sources": rows}
    for engine, tables in bench.run("harmonics", options=options).items():
        study = tables["study"]["tables"]
        for order, found in volts.items():
            bench.check("harmonics", engine, f"voltages of order {order}, {connection}",
                        [row[f"v{p}_pct"] for row in study["voltages"] if row["order"] == order for p in "abc"],
                        [100.0 * float(abs(found[i] / v[i])) for i in network.index.values() for _ in "abc"],
                        unit="%", abs=1e-5, rel=1e-5, kind="independent", source=_SOURCE)
        bench.check("harmonics", engine, f"total distortion, {connection}",
                    [row[f"thd_{p}_pct"] for row in study["distortion"] for p in "abc"],
                    [100.0 * math.sqrt(sum(float(abs(f[i] / v[i])) ** 2 for f in volts.values()))
                     for i in network.index.values() for _ in "abc"],
                    unit="%", abs=1e-5, rel=1e-5, kind="independent", source=_SOURCE)
