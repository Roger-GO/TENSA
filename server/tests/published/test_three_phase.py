"""The power flow of the three phases against a solver of the sequences written for the tests.

No published feeder fits: they have unlike phases in their lines and no machine, where a case
here gives the lines as ratios of the zero to the positive sequence. So the values are
``independent``: the voltages of the three sequences are the unknowns, the loads draw constant
power from each phase to earth, and a machine is its impedance to the negative and zero sequence.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import numpy as np
import pytest

from tests.published._bench import CASES, Bench
from tests.published._network import Network

pytestmark = pytest.mark.integration

_SOURCE = "sequence voltages solved by scipy's fsolve, tests/published/_network.py"
_OPTIONS = {"line_r0_r1": 2.0, "line_x0_x1": 3.0, "line_b0_b1": 0.6, "transformer_connection": "YNyn",
            "transformer_x0_x1": 0.9, "machine_x2_x1": 1.2, "machine_x0_x1": 0.5}
_ZERO: dict[str, Any] = {"line": complex(2.0, 3.0), "line_b": 0.6, "transformer": 0.9, "machine": 0.5}
_NINE = {5: (0.45, 0.30, 0.25), 6: (0.30, 0.40, 0.30), 8: (0.2, 0.35, 0.45)}
#: So near to balance that an iteration watching the positive sequence alone ends too soon.
_EVEN = {5: (0.34, 0.33, 0.33)}
_MESH = {5: (0.42, 0.33, 0.25), 6: (0.25, 0.30, 0.45)}
_BOTH = ("pandapower", "veragrid")
#: The system, the connection of its transformers, the load of each bus by phase and the engines.
#: Behind a delta the medium-voltage bus of the mesh has no way to earth, so its load is even
#: there. pandapower has no YNd and no Yy (it says so), and does not settle where the zero
#: sequence of the high-voltage network has no way to earth but the charging of its lines, which
#: is what Dyn and Yy leave in the nine-bus system: it answers that it found no solution.
_CASES = [
    ("wscc9_classical", "YNyn", _NINE, _BOTH), ("wscc9_classical", "YNyn", _EVEN, _BOTH),
    ("wscc9_classical", "Dyn", _NINE, ("veragrid",)),
    ("wscc9_classical", "YNd", _NINE, ("veragrid",)), ("wscc9_classical", "Yy", _NINE, ("veragrid",)),
    ("mesh6", "YNyn", _MESH, _BOTH), ("mesh6", "YNd", {5: _MESH[5]}, ("veragrid",)),
]


def _hold(bench: Bench, analysis: str, engine: str, tables: dict[str, Any], network: Network,
          volts: np.ndarray, flows: dict[str, np.ndarray], what: str) -> None:
    a = np.exp(2j * np.pi / 3.0)
    first, second = volts @ np.array([1, a, a * a]) / 3.0, volts @ np.array([1, a * a, a]) / 3.0
    rows = {row["key"]: row for row in tables["buses"]}
    bench.check(analysis, engine, f"phase voltages, {what}",
                [rows[f"bus:{b}"][f"v{p}_pu"] for b in network.buses for p in "abc"],
                [float(x) for x in np.abs(volts).ravel()], unit="pu", abs=1e-6, kind="independent", source=_SOURCE)
    bench.check(analysis, engine, f"voltage unbalance, {what}",
                {key: row["unbalance_pct"] for key, row in rows.items()},
                {f"bus:{b}": 100.0 * float(abs(second[i] / first[i])) for b, i in network.index.items()},
                unit="%", abs=1e-6, kind="independent", source=_SOURCE)
    if "branches" in tables:
        found = {row["key"]: row for row in tables["branches"]}
        bench.check(analysis, engine, f"phase flows at the from end, {what}",
                    [found[key][f"{q}{p}_{u}"] for key in flows for q, u in (("p", "mw"), ("q", "mvar")) for p in "abc"],
                    [float(x) * network.base for flow in flows.values() for x in [*flow.real, *flow.imag]],
                    unit="MW", abs=2e-3, kind="independent", source=_SOURCE)


@pytest.mark.parametrize(("system", "connection", "shares", "engines"), _CASES)
def test_unlike_loads_on_the_phases(
    bench: Bench, system: str, connection: str, shares: dict[int, tuple[float, float, float]], engines: tuple[str, ...]
) -> None:
    network = Network.read(CASES / f"{system}.raw")
    bench.open(system, f"{system}.raw", f"{system}.dyr")
    volts, flows = network.three_phase(shares, {"machine": 1.2}, {**_ZERO, "connection": connection})
    rows = [{"key": f"load:{bus}-1", "a": s[0], "b": s[1], "c": s[2]} for bus, s in shares.items()]
    options = {**_OPTIONS, "transformer_connection": connection, "load_shares": rows}
    for engine, tables in bench.run("pflow_3ph", engines, options=options).items():
        _hold(bench, "pflow_3ph", engine, tables["study"]["tables"], network, volts, flows, connection)


def test_a_day_of_unlike_loads(bench: Bench) -> None:
    """Every step is the power flow of the case with its loads and its scheduled unit scaled."""
    network = Network.read(CASES / "mesh6.raw")
    bench.open("mesh6", "mesh6.raw", "mesh6.dyr")
    profile = [0.4, 1.0, 1.3]
    rows = [{"key": f"load:{bus}-1", "a": s[0], "b": s[1], "c": s[2]} for bus, s in _MESH.items()]
    a = np.exp(2j * np.pi / 3.0)
    lowest, unbalance, losses = [], [], []
    for factor in profile:
        scaled = replace(
            network, loads={bus: factor * power for bus, power in network.loads.items()},
            machines=tuple(replace(unit, p=unit.p * factor) for unit in network.machines),
        )
        volts, _ = scaled.three_phase(_MESH, {"machine": 1.2}, {**_ZERO, "connection": "YNyn"})
        lowest.append(float(np.abs(volts).min()))
        unbalance.append(100.0 * float(np.max(np.abs(volts @ [1, a * a, a]) / np.abs(volts @ [1, a, a * a]))))
        losses.append(scaled.series_loss(volts, _ZERO))
    options = {**_OPTIONS, "load_shares": rows, "load_profile": profile, "step_min": 30.0}
    for engine, tables in bench.run("pflow_3ph_series", options=options).items():
        steps = tables["study"]["tables"]["steps"]
        for name, unit, wanted, least in (("v_min_pu", "pu", lowest, 1e-6), ("max_unbalance_pct", "%", unbalance, 1e-4),
                                          ("loss_mw", "MW", losses, 2e-3)):
            bench.check("pflow_3ph_series", engine, f"{name} at each step", [row[name] for row in steps], wanted,
                        unit=unit, abs=least, kind="independent", source=_SOURCE)
        bench.check("pflow_3ph_series", engine, "energy lost", tables["study"]["summary"]["energy_loss_mwh"],
                    0.5 * sum(losses), unit="MWh", abs=2e-3, kind="independent", source=_SOURCE)
