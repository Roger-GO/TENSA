"""A system built element by element, held to its published results before and after it is saved.

The elements are those the page test ``web/tests/e2e/build-from-scratch.spec.ts`` types in: the
3-machine 9-bus system of Anderson and Fouad, with the costs, limits and ratings of MATPOWER's
case9. Every file TENSA writes of it is opened again and held to the same results.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from tests.published._bench import Bench

pytestmark = pytest.mark.integration

BUILD = Path(__file__).parents[3] / "web" / "tests" / "fixtures" / "wscc9-build.json"
_BOOK = "Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow)"
_MODES = "Anderson and Fouad, Power System Control and Stability, example 3.2 (natural frequencies)"
_CASE9 = "MATPOWER, case9: rundcopf and runopf, objective function value"
_VOLTAGES = [1.04, 1.025, 1.025, 1.026, 0.996, 1.013, 1.026, 1.016, 1.032]
_ANGLES = [0.0, 9.3, 4.7, -2.2, -4.0, -3.7, 3.7, 0.7, 2.0]


def _hold(bench: Bench, *, costs: bool, machines: bool) -> None:
    for engine, tables in bench.run("pflow").items():
        rows = tables["pflow"]["buses"]
        assert rows[0]["key"] == "bus:1"
        base = rows[0]["angle_rad"]
        volts = {row["key"]: row["v_pu"] for row in rows}
        angles = {row["key"]: math.degrees(row["angle_rad"] - base) for row in rows}
        bench.check("pflow", engine, "bus voltages", volts,
                    {f"bus:{n}": v for n, v in enumerate(_VOLTAGES, 1)}, unit="pu", abs=5.1e-4, source=_BOOK)
        bench.check("pflow", engine, "bus angles", angles,
                    {f"bus:{n}": v for n, v in enumerate(_ANGLES, 1)}, unit="deg", abs=0.051, source=_BOOK)
        slack = next(row for row in tables["pflow"]["generators"] if row["key"] == "gen:1-1")
        bench.check("pflow", engine, "output at bus 1", [slack["p_mw"], slack["q_mvar"]], [71.6, 27.0],
                    unit="MW, Mvar", abs=0.051, source=_BOOK)
    if costs:
        for model, cost in (("dc", 5216.03), ("ac", 5296.69)):
            for engine, tables in bench.run("opf", options={"network_model": model}).items():
                bench.check("opf", engine, f"least cost, {model.upper()}", tables["opf"]["objective_usd_h"],
                            cost, unit="$/h", abs=0.2, source=_CASE9)
    if machines:
        for engine, tables in bench.run("eig").items():
            found = sorted(e["im"] for e in tables["eig"]["eigenvalues"] if e["im"] > 0.1)
            bench.check("eig", engine, "natural frequencies", found, [8.7, 13.4], unit="rad/s", abs=0.051,
                        source=_MODES)


def test_a_system_built_and_saved_in_every_format(bench: Bench) -> None:
    bench.blank("WSCC 9-bus, built")
    for element in json.loads(BUILD.read_text(encoding="utf-8"))["elements"]:
        bench.request("POST", "elements", element)
    _hold(bench, costs=True, machines=True)
    for kind in ("xlsx", "json", "raw", "m"):
        bench.request("POST", "save", {"format": kind, "filename": f"built9.{kind}"})
    # A PSS/E file has no costs, a MATPOWER file no machines.
    for name, files, costs, machines in (
        ("xlsx", ["built9.xlsx"], True, True),
        ("json", ["built9.json"], True, True),
        ("raw and dyr", ["built9.raw", "built9.dyr"], False, True),
        ("m", ["built9.m"], True, False),
    ):
        bench.open(f"WSCC 9-bus, built and opened as {name}", *(bench.workspace / f for f in files))
        _hold(bench, costs=costs, machines=machines)
