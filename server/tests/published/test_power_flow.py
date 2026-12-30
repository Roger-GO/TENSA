"""Power flow and DC power flow against solved examples of textbooks."""

from __future__ import annotations

import pytest

from tests.published._bench import Bench

pytestmark = pytest.mark.integration

_WW = (
    "Wood and Wollenberg, Power Generation, Operation, and Control, 2nd ed., chapter 4, "
    "the three-bus DC power flow example"
)


def test_the_three_bus_example_of_wood_and_wollenberg(bench: Bench) -> None:
    bench.open("Wood and Wollenberg 3-bus", "ww3.m")
    found = bench.run("dcpf")
    for engine, tables in found.items():
        flow = tables["pflow"]
        angles = {row["key"]: row["angle_rad"] for row in flow["buses"]}
        bench.check("dcpf", engine, "bus angles", angles,
                    {"bus:1": 0.02, "bus:2": -0.1, "bus:3": 0.0}, unit="rad", abs=1e-6, source=_WW)
        flows = {row["key"]: row["p_from_mw"] for row in flow["branches"]}
        bench.check("dcpf", engine, "branch flows", flows,
                    {"branch:1-2-1": 60.0, "branch:1-3-1": 5.0, "branch:2-3-1": -40.0},
                    unit="MW", abs=1e-4, source=_WW)
