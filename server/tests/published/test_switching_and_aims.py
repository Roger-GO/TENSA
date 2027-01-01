"""Optimal power flow with the aims and the equations of PowerModels, and transmission switching.

The published values are those of PGLib-OPF and of the tests of PowerModels itself, which hold
the way TENSA hands a case over: PowerModels is what solves these studies. The programs in
``_ac.py`` and ``_dispatch.py`` share nothing with it.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from tests.published import _ac, _dispatch
from tests.published._bench import CASES, Bench

pytestmark = pytest.mark.integration

_PGLIB = "PGLib-OPF v23.07, BASELINE.md (github.com/power-grid-lib/pglib-opf)"
_TESTS = "PowerModels.jl v0.21.7, test/{} (github.com/lanl-ansi/PowerModels.jl)"
_OWN_AC = "AC equations of the test, solved by scipy's SLSQP from several starts (tests/published/_ac.py)"
_OWN_DC = "DC dispatch of the test for every set of open branches, scipy's HiGHS (tests/published/_dispatch.py)"


def _study(tables: dict[str, Any]) -> dict[str, Any]:
    study: dict[str, Any] = tables["study"]
    assert study["converged"], study["status"]
    return study


def _cost(case: _dispatch.Case, p: np.ndarray) -> float:
    return float(sum(np.polyval(case.curve(i), value) for i, value in enumerate(p)))


@pytest.mark.parametrize(
    ("file", "formulation", "cost", "tolerance"),
    [
        # Five digits are printed. The relaxations are printed as the gap below the AC cost, to a
        # hundredth of a percent, and which way that is rounded is not said.
        ("pglib5.m", "ac_polar", 1.7552e4, 0.5), ("pglib5.m", "ac_rectangular", 1.7552e4, 0.5),
        ("pglib5.m", "dc", 1.7480e4, 0.5),
        ("pglib5.m", "soc", 1.7552e4 * (1 - 0.1455), 1.8), ("pglib5.m", "qc", 1.7552e4 * (1 - 0.1455), 1.8),
        ("pglib3.m", "ac_polar", 5.8126e3, 0.05), ("pglib3.m", "ac_rectangular", 5.8126e3, 0.05),
        ("pglib3.m", "soc", 5.8126e3 * (1 - 0.0132), 0.6), ("pglib3.m", "qc", 5.8126e3 * (1 - 0.0122), 0.6),
    ],
)
def test_the_least_cost_of_the_library(
    bench: Bench, file: str, formulation: str, cost: float, tolerance: float
) -> None:
    bench.open(file.removesuffix(".m"), file)
    options = {"aim": "cost", "formulation": formulation}
    for engine, tables in bench.run("opf_aims", options=options).items():
        bench.check("opf_aims", engine, f"least cost, {formulation}", _study(tables)["summary"]["objective"],
                    cost, source=_PGLIB, unit="$/h", abs=tolerance)


@pytest.mark.parametrize(
    ("formulation", "cost"), [("ac_polar", 11625.3), ("lpac", 11615.1), ("soc", 11472.3)]
)
def test_the_least_cost_of_two_islands(bench: Bench, formulation: str, cost: float) -> None:
    bench.open("PowerModels case6, two islands", "powermodels6.m")
    options = {"aim": "cost", "formulation": formulation}
    for engine, tables in bench.run("opf_aims", options=options).items():
        # The tests of PowerModels hold these to 1 $/h.
        bench.check("opf_aims", engine, f"least cost, {formulation}", _study(tables)["summary"]["objective"],
                    cost, source=_TESTS.format("opf.jl"), unit="$/h", abs=1.0)


def test_the_dc_equations_take_the_reactance_alone(bench: Bench) -> None:
    """The library's DC cost of this case is 5695.9 $/h with x / (r^2 + x^2), and MATPOWER's
    1 / x, which TENSA's DC equations have, gives 5693.8."""
    case = _dispatch.read(CASES / "pglib3.m")
    bench.open("pglib3", "pglib3.m")
    # Two units and one rating that binds: the outputs follow from two equations.
    factors = _dispatch.Network.of(case).factors()
    share, loads = factors[1], -case.load
    lines = np.array([[1.0, 1.0], [share[0], share[1]]])
    p = np.linalg.solve(lines, [case.load.sum(), -50.0 - float(share @ loads)])
    for engine, tables in bench.run("opf_aims", options={"aim": "cost", "formulation": "dc"}).items():
        bench.check("opf_aims", engine, "least cost, dc", _study(tables)["summary"]["objective"],
                    _cost(case, np.array([*p, 0.0])), kind="closed-form", unit="$/h", abs=0.01,
                    source="energy balance and the rating of the line from bus 3 to bus 2 at its limit")


@pytest.mark.parametrize("file", ["pglib5.m", "pglib3.m"])
@pytest.mark.parametrize("aim", ["losses", "loading", "redispatch", "voltage_error", "cost"])
def test_every_aim_is_the_least_there_is(bench: Bench, file: str, aim: str) -> None:
    case = _dispatch.read(CASES / file)
    # In numbers near one, which the solver of the test wants.
    unit, scale, value = {
        "losses": ("MW", 1.0, lambda _p, _v, flow: flow.loss_mw),
        "loading": ("%", 1.0, None),
        "redispatch": ("MW^2", 1e4, lambda p, _v, _flow: float(((p - case.gen[:, 1]) ** 2).sum()) / 1e4),
        "voltage_error": ("pu^2", 1e-2, lambda _p, v, _flow: float(((np.abs(v) - 1.05) ** 2).sum()) * 1e2),
        "cost": ("$/h", 1e3, lambda p, _v, _flow: _cost(case, p) / 1e3),
    }[aim]
    own = _ac.optimum(case, value).value * scale
    bench.open(file.removesuffix(".m"), file)
    options: dict[str, Any] = {"aim": aim, "formulation": "ac_polar"}
    if aim == "voltage_error":
        options["v_target_pu"] = 1.05
    for engine, tables in bench.run("opf_aims", options=options).items():
        bench.check("opf_aims", engine, f"least {aim}, ac_polar", _study(tables)["summary"]["objective"], own,
                    source=_OWN_AC, kind="independent", unit=unit, rel=1e-5, abs=1e-6)


def test_the_angle_limits_of_the_case_are_held(bench: Bench) -> None:
    bench.open("two buses with an angle limit", "angle2.m")
    source = "a line without resistance at an angle of 30 degrees, worked out in the test"
    costs = {"dc": 3000.0 - 20.0 * 100.0 * np.pi / 6.0, "ac_polar": 3000.0 - 20.0 * 121.0 * 0.5}
    for formulation, cost in costs.items():
        for engine, tables in bench.run("opf_aims", options={"aim": "cost", "formulation": formulation}).items():
            study = _study(tables)
            bench.check("opf_aims", engine, f"least cost at the angle limit, {formulation}",
                        study["summary"]["objective"], cost, source=source, kind="closed-form", unit="$/h", abs=0.01)
            assert any("angle" in note and "branch:1-2-1" in note for note in study["notes"])
    for engine, tables in bench.run("switching", options={}).items():
        bench.check("switching", engine, "least cost at the angle limit", _study(tables)["summary"]["cost_usd_h"],
                    costs["dc"], source=source, kind="closed-form", unit="$/h", abs=0.01)


def test_the_switching_of_the_five_bus_system(bench: Bench) -> None:
    bench.open("PowerModels case5", "powermodels5.m")
    case = _dispatch.read(CASES / "powermodels5.m")
    for engine, tables in bench.run("switching", options={}).items():
        study = _study(tables)
        assert study["summary"]["proven"]
        bench.check("switching", engine, "least cost", study["summary"]["cost_usd_h"], 14991.3,
                    source=_TESTS.format("ots.jl"), unit="$/h", abs=0.06)
        # The test of PowerModels holds how many stay closed: five of seven.
        closed = [row["closed"] for row in study["tables"]["branches"]]
        bench.check("switching", engine, "branches closed", sum(closed), 5, source=_TESTS.format("ots.jl"))
        bench.check("switching", engine, "cost with none open", study["summary"]["cost_all_closed_usd_h"],
                    _dispatch.dispatch(case).cost, source=_OWN_DC, kind="independent", unit="$/h", abs=0.01)


@pytest.mark.parametrize("file", ["pglib5.m", "powermodels5.m"])
def test_no_other_set_of_open_branches_costs_less(bench: Bench, file: str) -> None:
    case = _dispatch.read(CASES / file)
    own, closed = _dispatch.switching(case)
    bench.open(file.removesuffix(".m"), file)
    for engine, tables in bench.run("switching", options={}).items():
        study = _study(tables)
        bench.check("switching", engine, "least cost of every set of open branches",
                    study["summary"]["cost_usd_h"], own, source=_OWN_DC, kind="independent", unit="$/h", rel=1e-6)
        assert study["summary"]["opened"] <= closed.count(False)
