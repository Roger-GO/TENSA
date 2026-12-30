"""Power flow and DC power flow against solved examples of textbooks and archives."""

from __future__ import annotations

import json
import math
from typing import Any

import numpy as np
import pytest

from tests.published._bench import CASES, Bench
from tests.published._net import VA, VM, Net
from tests.published._run import EXAMPLES, andes_case, column, outcomes

pytestmark = pytest.mark.integration

_WW = (
    "Wood and Wollenberg, Power Generation, Operation, and Control, 2nd ed., chapter 4, "
    "the three-bus DC power flow example"
)
_GLOVER = (
    "Glover, Overbye and Sarma, Power System Analysis and Design, 6th ed., example 6.9, as solved in "
    "T. J. Overbye's lecture 4 of ECEN 615, 2020, slides 39 to 47 "
    "(https://overbye.engr.tamu.edu/wp-content/uploads/sites/146/2020/09/ECEN615_Fall2020_Lect4.pdf)"
)
_ANDERSON = (
    "Anderson and Fouad, Power System Control and Stability, 2nd ed., chapter 2, the nine-bus power "
    "flow solution (page 38), as quoted in table 1 of ETAP's validation case TCS-LF-008"
)
_ARCHIVE = (
    "IEEE 14-bus test case of the University of Washington archive (ieee14cdf.txt), its final "
    "voltages and angles, as MATPOWER's case14.m carries them"
)
_NEWTON = "Newton's method on the MATPOWER branch model, tests/published/_net.py"


def _angles(tables: dict[str, Any]) -> dict[str, float]:
    return {row["key"]: math.degrees(row["angle_rad"]) for row in tables["pflow"]["buses"]}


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


def test_the_five_bus_example_of_glover(bench: Bench) -> None:
    """A long line that leaves bus 2 at 0.834 pu, with two transformers."""
    bench.open("Glover 5-bus", "glover5.m")
    for engine, tables in bench.run("pflow").items():
        flow = tables["pflow"]
        bench.check("pflow", engine, "bus voltages", column(flow["buses"], "v_pu"),
                    {"bus:1": 1.0, "bus:2": 0.834, "bus:3": 1.05, "bus:4": 1.019, "bus:5": 0.974},
                    unit="pu", abs=0.0005, source=_GLOVER)
        bench.check("pflow", engine, "bus angles", _angles(tables),
                    {"bus:1": 0.0, "bus:2": -22.406, "bus:3": -0.597, "bus:4": -2.834, "bus:5": -4.548},
                    unit="deg", abs=0.0006, source=_GLOVER)
        units = {row["key"]: row for row in flow["generators"]}
        got = [units["gen:1-1"]["p_mw"], units["gen:1-1"]["q_mvar"], units["gen:3-1"]["q_mvar"]]
        bench.check("pflow", engine, "slack output, and reactive output at bus 3", got,
                    [395.0, 114.0, 337.0], unit="MW or MVAr", abs=0.5, source=_GLOVER)


def test_the_nine_bus_system_of_anderson_and_fouad(bench: Bench) -> None:
    bench.open("WSCC 9-bus", EXAMPLES / "wscc9.xlsx")
    for engine, tables in bench.run("pflow").items():
        flow = tables["pflow"]
        bench.check(
            "pflow", engine, "bus voltages", column(flow["buses"], "v_pu"),
            {f"bus:{n}": v for n, v in enumerate(
                (1.04, 1.025, 1.025, 1.026, 0.996, 1.013, 1.026, 1.016, 1.032), start=1)},
            unit="pu", abs=0.0006, source=_ANDERSON,
        )
        bench.check("pflow", engine, "machine bus angles", _angles(tables), {"bus:2": 9.3, "bus:3": 4.7},
                    unit="deg", abs=0.06, source=_ANDERSON)
        slack = next(row["p_mw"] for row in flow["generators"] if row["key"] == "gen:1-1")
        bench.check("pflow", engine, "slack output", slack, 71.6, unit="MW", abs=0.1, source=_ANDERSON)


def test_the_archive_solution_of_ieee_14(bench: Bench) -> None:
    """Taps off nominal, a shunt and reactive support, with the state the archive publishes.

    That state is not quite a solution of its own data: Newton's method on them ends up to
    0.0013 pu and 0.05 degrees away. So much is left open, and the solution itself is held to
    more closely.
    """
    case = andes_case("matpower/case14.m")
    bench.open("IEEE 14-bus", case)
    net = Net(case)
    v = net.solve()
    open_v = float(np.abs(np.abs(v) - net.bus[:, VM]).max())
    open_angle = float(np.abs(np.degrees(np.angle(v)) - net.bus[:, VA]).max())
    assert open_v < 0.0014 and open_angle < 0.06
    for engine, tables in bench.run("pflow").items():
        volts, angles = column(tables["pflow"]["buses"], "v_pu"), _angles(tables)
        bench.check("pflow", engine, "bus voltages of the archive", volts,
                    dict(zip(net.bus_keys(), net.bus[:, VM].tolist(), strict=True)),
                    unit="pu", abs=open_v + 1e-5, source=_ARCHIVE)
        bench.check("pflow", engine, "bus angles of the archive", angles,
                    dict(zip(net.bus_keys(), net.bus[:, VA].tolist(), strict=True)),
                    unit="deg", abs=open_angle + 1e-3, source=_ARCHIVE)
        bench.check("pflow", engine, "bus voltages", volts,
                    dict(zip(net.bus_keys(), np.abs(v).tolist(), strict=True)),
                    unit="pu", abs=1e-5, kind="independent", source=_NEWTON)
        bench.check("pflow", engine, "bus angles", angles,
                    dict(zip(net.bus_keys(), np.degrees(np.angle(v)).tolist(), strict=True)),
                    unit="deg", abs=1e-3, kind="independent", source=_NEWTON)


def test_the_psse_solution_of_rts_gmlc(bench: Bench) -> None:
    """73 buses, parallel circuits and units, with the units held to their reactive limits."""
    bench.open("RTS-GMLC", EXAMPLES / "RTS-GMLC.RAW")
    checks = json.loads((EXAMPLES.parent / "references" / "rts_gmlc.json").read_text("utf-8"))["checks"]
    held = {
        check["quantity"]: check for check in checks
        if check["kind"] == "published" and check.get("pflow") == {"enforce_q_limits": True}
    }
    volts, angles = held["pf.bus_voltage_pu"], held["pf.bus_angle_deg"]
    source = "PSS/E 33 load flow report RTSOP_PSSE_Hooman.txt of https://github.com/GridMod/RTS-GMLC"
    for engine, tables in bench.run("pflow", options={"enforce_q_limits": True}).items():
        bench.check("pflow", engine, "bus voltages with reactive limits",
                    column(tables["pflow"]["buses"], "v_pu"),
                    {f"bus:{n}": v for n, v in volts["expected"].items()},
                    unit="pu", abs=volts["tolerance"]["abs"], source=source)
        bench.check("pflow", engine, "bus angles with reactive limits", _angles(tables),
                    {f"bus:{n}": v for n, v in angles["expected"].items()},
                    unit="deg", abs=angles["tolerance"]["abs"], source=source)


@pytest.mark.parametrize("held", [False, True], ids=["free", "reactive limits"])
def test_a_network_with_a_shifter_taps_and_parallel_circuits(bench: Bench, held: bool) -> None:
    """The two units at bus 3 ask for less reactive power than they can give, so the limits
    change the answer."""
    bench.open("7 buses with a phase shifter", "shifter7.m")
    net = Net(CASES / "shifter7.m")
    v = net.solve(q_limits=held)
    assert held == (abs(abs(v[2]) - 1.02) > 1e-3)
    sent, received = net.flows(v)
    what = ", with reactive limits" if held else ""
    for engine, tables in bench.run(
        "pflow", options={"enforce_q_limits": held, "tolerance": 1e-9}
    ).items():
        flow = tables["pflow"]
        bench.check("pflow", engine, f"bus voltages{what}", column(flow["buses"], "v_pu"),
                    dict(zip(net.bus_keys(), np.abs(v), strict=True)),
                    unit="pu", abs=1e-6, kind="independent", source=_NEWTON)
        bench.check("pflow", engine, f"bus angles{what}", _angles(tables),
                    dict(zip(net.bus_keys(), np.degrees(np.angle(v)), strict=True)),
                    unit="deg", abs=1e-4, kind="independent", source=_NEWTON)
        for name, values in (("p_from_mw", sent.real), ("q_from_mvar", sent.imag),
                             ("p_to_mw", received.real), ("q_to_mvar", received.imag)):
            bench.check("pflow", engine, f"branch {name}{what}", column(flow["branches"], name),
                        dict(zip(net.branch_keys(), values, strict=True)),
                        unit="MW or MVAr", abs=1e-3, kind="independent", source=_NEWTON)


@pytest.mark.parametrize(
    ("system", "file"), [("7 buses with a phase shifter", "shifter7.m"), ("Glover 5-bus", "glover5.m")]
)
def test_every_solution_method_ends_at_the_same_voltages(bench: Bench, system: str, file: str) -> None:
    """Each method an engine offers. A linear method answers something else by what it is, and
    says so in a note; a sweep is for radial networks and says so of these."""
    bench.open(system, file)
    net = Net(CASES / file)
    v = net.solve()
    expected = dict(zip(net.bus_keys(), np.abs(v), strict=True))
    rows = bench.request("GET", "analyses")["analyses"]
    engines = next(row for row in rows if row["routine"] == "pflow")["engines"]
    for row in engines:
        if not row["available"]:
            continue
        methods = next(option for option in row["options"] if option["name"] == "method")["choices"]
        for method in methods:
            outcome = outcomes(bench, "pflow", [row["engine"]], options={"max_iterations": 10000},
                               engine_options={row["engine"]: {"method": method}})[row["engine"]]
            if not outcome["ran"] and method == "backward_forward_sweep":
                said = " ".join([outcome["problem"]["detail"], *outcome["notes"]])
                assert "cannot tell parallel branches apart" in said or "for radial networks" in said
                continue
            assert outcome["ran"], (row["engine"], method, outcome["problem"])
            flow = outcome["document"]["tables"]["pflow"]
            if method == "linear_ac":
                assert any("linearised" in note for note in outcome["notes"])
                continue
            assert flow["converged"], (row["engine"], method, outcome["notes"])
            bench.check("pflow", row["engine"], f"bus voltages by {method}", column(flow["buses"], "v_pu"),
                        expected, unit="pu", abs=1e-4, kind="independent", source=_NEWTON)


def test_the_dc_power_flow_with_a_shifter_and_a_shunt(bench: Bench) -> None:
    """The shunt draws 1.5 MW. VeraGrid's DC equations leave it out, which its note says."""
    bench.open("7 buses with a phase shifter", "shifter7.m")
    source = "flow = (angle from - angle to - shift) / (x ratio), solved in tests/published/_net.py"
    for engine, outcome in outcomes(bench, "dcpf").items():
        net = Net(CASES / "shifter7.m")
        what = ""
        if any("leaves out the 1.5 MW the shunts draw" in note for note in outcome["notes"]):
            net.bus[:, 4] = 0.0
            what = ", without the shunt"
        angles, flows = net.dc()
        flow = outcome["document"]["tables"]["pflow"]
        bench.check("dcpf", engine, f"bus angles{what}", column(flow["buses"], "angle_rad"),
                    dict(zip(net.bus_keys(), angles, strict=True)),
                    unit="rad", abs=1e-8, kind="closed-form", source=source)
        bench.check("dcpf", engine, f"branch flows{what}", column(flow["branches"], "p_from_mw"),
                    dict(zip(net.branch_keys(), flows, strict=True)),
                    unit="MW", abs=1e-6, kind="closed-form", source=source)
