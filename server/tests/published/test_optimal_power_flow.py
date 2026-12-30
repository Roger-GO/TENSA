"""The optimal power flow, DC and AC, against published costs, dispatches and prices.

The costs of PGLib-OPF are to five figures, and so are those of MATPOWER to two decimals. The
DC ones come from PowerModels, whose branch has the susceptance of its whole impedance and no
ratio, as Sienna's has; pandapower and VeraGrid have 1 / (x ratio). So Sienna is held to every
published DC cost itself. For the others it is first found again by the solver in ``_opf.py`` with
PowerModels' branch, and they are held to the same solver with their own.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from tests.published._bench import CASES, Bench
from tests.published._net import GS, PMAX, RATIO, SHIFT, Net, R
from tests.published._opf import Dispatch, ac_opf, costs, dc_opf
from tests.published._run import EXAMPLES, andes_case, column, outcomes

pytestmark = pytest.mark.integration

_PGLIB = "PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf"
_MATPOWER = "MATPOWER's AC optimal power flow, C. Coffrin and others, arXiv:1411.0359, table 1"
_SLSQP = "the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py"

#: The file, and the published cost in $/h of the DC and of the AC problem.
PGLIB = {
    "case3_lmbd": (CASES / "pglib3.m", 5.6959e3, 5.8126e3),
    "case5_pjm": (CASES / "pglib5.m", 1.7480e4, 1.7552e4),
    "case14_ieee": (CASES / "pglib14.m", 2.0515e3, 2.1781e3),
    "case24_ieee_rts": (EXAMPLES / "pglib_opf_case24_ieee_rts.m", 6.1001e4, 6.3352e4),
    "case30_ieee": (EXAMPLES / "pglib_opf_case30_ieee.m", 7.4728e3, 8.2085e3),
    "case57_ieee": (EXAMPLES / "pglib_opf_case57_ieee.m", 3.4773e4, 3.7589e4),
}
#: Half of the last of five figures, relative to the smallest number they can write.
_FIVE_FIGURES = 5e-5


def _gen_keys(net: Net) -> list[str]:
    seen: dict[int, int] = {}
    keys = []
    for bus in net.gen[:, 0].astype(int).tolist():
        seen[bus] = seen.get(bus, 0) + 1
        keys.append(f"gen:{bus}-{seen[bus]}")
    return [key for key, on in zip(keys, net.unit_on, strict=True) if on]


def _named(keys: list[str], values: Any) -> dict[str, float]:
    return dict(zip(keys, np.asarray(values, float).tolist(), strict=True))


def _dc_best(engine: str, file: Path, notes: list[str]) -> Dispatch:
    """The least DC cost on the engine's own branch, which Sienna has to say where it differs.
    With a phase shifter in the case its branch is that of the others."""
    net = Net(file)
    if engine != "sienna" or net.branch[net.on][:, SHIFT].any():
        return dc_opf(net)
    other = bool(net.branch[net.on][:, R].any() or (net.branch[net.on][:, RATIO] % 1).any())
    assert any("takes x / (r^2 + x^2) for a branch" in note for note in notes) == other, notes
    return dc_opf(net, series=True)


def _gap_of_pieces(net: Net, notes: list[str]) -> float:
    """What VeraGrid's straight pieces can cost more than the least, in $/h.

    A chord over a width w lies at most c2 w^2 / 4 above its curve. The pieces share the way
    from 0 to the unit's highest output, and their number is in a note.
    """
    c2, _c1, _c0 = costs(net)
    said = [found[1] for note in notes if (found := re.search(r"in (\w+) straight\s+pieces", note))]
    if not said:
        assert not c2.any(), notes
        return 0.0
    width = net.gen[net.unit_on][:, PMAX] / (4 if said[0] == "four" else int(said[0]))
    return float((c2 * width**2 / 4).sum())


@pytest.mark.parametrize("name", PGLIB)
def test_pglib_dc_cost(bench: Bench, name: str) -> None:
    file, published, _ = PGLIB[name]
    assert dc_opf(Net(file), series=True).cost == pytest.approx(published, rel=_FIVE_FIGURES)
    net = Net(file)
    bench.open(f"PGLib-OPF {name}", file)
    for engine, outcome in outcomes(bench, "opf").items():
        assert outcome["ran"], (engine, outcome["problem"])
        cost = outcome["document"]["tables"]["opf"]["objective_usd_h"]
        room = _gap_of_pieces(net, outcome["notes"]) if engine == "veragrid" else 0.0
        least = _dc_best(engine, file, outcome["notes"])
        same = abs(least.cost / published - 1) < _FIVE_FIGURES
        if same and not room:
            bench.check("opf", engine, "cost of the DC dispatch", cost, published,
                        unit="$/h", rel=_FIVE_FIGURES, source=_PGLIB)
        assert cost > least.cost * (1 - 1e-6)
        bench.check("opf", engine, "least cost of the DC dispatch", cost, least.cost,
                    unit="$/h", abs=room, rel=1e-6, kind="independent", source=_SLSQP)


@pytest.mark.parametrize("name", PGLIB)
def test_pglib_ac_cost(bench: Bench, name: str) -> None:
    file, _, published = PGLIB[name]
    bench.open(f"PGLib-OPF {name}", file)
    for engine, tables in bench.run("opf", options={"network_model": "ac"}).items():
        bench.check("opf", engine, "cost of the AC dispatch", tables["opf"]["objective_usd_h"],
                    published, unit="$/h", rel=_FIVE_FIGURES, source=_PGLIB)


@pytest.mark.parametrize(
    ("system", "file", "published"),
    [
        ("MATPOWER case9", CASES / "case9.m", 5296.69),
        ("Wood and Wollenberg 6-bus", CASES / "ww6.m", 3143.97),
        ("MATPOWER case14", andes_case("matpower/case14.m"), 8081.53),
        ("MATPOWER case118", andes_case("matpower/case118.m"), 129660.69),
    ],
)
def test_matpower_ac_cost(bench: Bench, system: str, file: Path, published: float) -> None:
    """One unit of the last decimal printed: the solver of the source stops at a finite step."""
    bench.open(system, file)
    for engine, tables in bench.run("opf", options={"network_model": "ac"}).items():
        bench.check("opf", engine, "cost of the AC dispatch", tables["opf"]["objective_usd_h"],
                    published, unit="$/h", abs=0.01, source=_MATPOWER)


@pytest.mark.parametrize(
    ("system", "file"),
    [("MATPOWER case9", "case9.m"), ("Wood and Wollenberg 6-bus", "ww6.m"),
     ("7 buses with a phase shifter", "shifter7.m")],
)
def test_ac_dispatch_voltages_and_prices(bench: Bench, system: str, file: str) -> None:
    """The whole answer, with voltages at their limits, lines at theirs and a shifter."""
    bench.open(system, file)
    net = Net(CASES / file)
    best = ac_opf(net, prices=True)
    for engine, tables in bench.run("opf", options={"network_model": "ac"}).items():
        opf = tables["opf"]
        for what, got, expected, unit, room in (
            ("AC dispatch", column(opf["generators"], "p_mw"), _named(_gen_keys(net), best.p), "MW", 0.05),
            ("voltages of the AC dispatch", column(opf["buses"], "v_pu"),
             _named(net.bus_keys(), np.abs(best.v)), "pu", 2e-4),
            ("prices of the AC dispatch", column(opf["buses"], "price_usd_mwh"),
             _named(net.bus_keys(), best.prices), "$/MWh", 0.01),
            ("flows of the AC dispatch", column(opf["branches"], "p_from_mw"),
             _named(net.branch_keys(), best.flows), "MW", 0.05),
        ):
            bench.check("opf", engine, what, got, expected, unit=unit, abs=room,
                        kind="independent", source=_SLSQP)


_PJM = "the PJM five-bus system, https://prep-next.github.io/PREP-SHOT/en/latest/PJM5.html, from MATPOWER's case5"


def test_prices_of_the_pjm_five_bus_system(bench: Bench) -> None:
    """One line at its limit and five prices. The dispatch and the prices are published."""
    bench.open("PGLib-OPF case5_pjm", "pglib5.m")
    net = Net(CASES / "pglib5.m")
    dispatch = _named(_gen_keys(net), [40, 170, 323.49, 0, 466.51])
    prices = _named(net.bus_keys(), [16.98, 26.38, 30.0, 39.94, 10.0])
    for engine, tables in bench.run("opf").items():
        opf = tables["opf"]
        bench.check("opf", engine, "cost of the DC dispatch", opf["objective_usd_h"], 17479.89,
                    unit="$/h", abs=0.0101, source=_PJM)
        bench.check("opf", engine, "DC dispatch", column(opf["generators"], "p_mw"), dispatch,
                    unit="MW", abs=0.0051, source=_PJM)
        bench.check("opf", engine, "DC prices", column(opf["buses"], "price_usd_mwh"), prices,
                    unit="$/MWh", abs=0.0051, source=_PJM)
        line = next(row for row in opf["branches"] if row["key"] == "branch:4-5-1")
        bench.check("opf", engine, "flow on the line at its limit", abs(line["p_from_mw"]), 240.0,
                    unit="MW", abs=0.0051, source=_PJM)


_SUN = (
    "J. Sun and L. Tesfatsion, DC Optimal Power Flow Formulation and Solution Using QuadProgJ, "
    "IEEE PES General Meeting 2007, tables III and IV, hour 0"
)


def test_the_five_node_example_of_sun_and_tesfatsion(bench: Bench) -> None:
    """Quadratic costs with a line at its limit: dispatch, prices and flows are published."""
    bench.open("Sun and Tesfatsion 5-node", "sun5.m")
    net = Net(CASES / "sun5.m")
    least = dc_opf(net)
    dispatch = _named(_gen_keys(net), [110.0, 13.87, 332.53, 0.0, 443.59])
    prices = _named(net.bus_keys(), [15.17, 35.50, 31.65, 21.05, 16.21])
    flows = _named(net.branch_keys(), [250.0, 129.65, -255.77, -100.0, -67.47, -187.82])
    np.testing.assert_allclose(least.p, list(dispatch.values()), atol=0.0051)
    np.testing.assert_allclose(least.prices, list(prices.values()), atol=0.0051)
    for engine, outcome in outcomes(bench, "opf").items():
        opf = outcome["document"]["tables"]["opf"]
        if engine == "veragrid":
            bench.check("opf", engine, "cost of the DC dispatch", opf["objective_usd_h"], least.cost,
                        unit="$/h", abs=_gap_of_pieces(net, outcome["notes"]), kind="independent", source=_SLSQP)
            assert opf["objective_usd_h"] >= least.cost - 1e-6
            continue
        bench.check("opf", engine, "DC dispatch", column(opf["generators"], "p_mw"), dispatch,
                    unit="MW", abs=0.0051, source=_SUN)
        bench.check("opf", engine, "DC prices", column(opf["buses"], "price_usd_mwh"), prices,
                    unit="$/MWh", abs=0.0051, source=_SUN)
        bench.check("opf", engine, "DC flows", column(opf["branches"], "p_from_mw"), flows,
                    unit="MW", abs=0.0051, source=_SUN)
        bench.check("opf", engine, "cost of the DC dispatch", opf["objective_usd_h"], least.cost,
                    unit="$/h", abs=0.01, kind="independent", source=_SLSQP)


def test_the_dc_dispatch_with_a_phase_shifter(bench: Bench) -> None:
    """A shifter, a ratio, parallel circuits, shunts and two lines at their limits."""
    bench.open("7 buses with a phase shifter", "shifter7.m")
    for engine, outcome in outcomes(bench, "opf").items():
        net = Net(CASES / "shifter7.m")
        opf = outcome["document"]["tables"]["opf"]
        if engine == "veragrid":
            assert any("leaves out the 1.5 MW the shunts draw" in note for note in outcome["notes"])
            net.bus[:, GS] = 0.0
            least = dc_opf(net).cost
            assert opf["objective_usd_h"] >= least - 1e-6
            bench.check("opf", engine, "cost of the DC dispatch", opf["objective_usd_h"], least,
                        unit="$/h", abs=_gap_of_pieces(net, outcome["notes"]), kind="independent",
                        source=_SLSQP)
            continue
        best = _dc_best(engine, CASES / "shifter7.m", outcome["notes"])
        bench.check("opf", engine, "cost of the DC dispatch", opf["objective_usd_h"], best.cost,
                    unit="$/h", abs=0.05, kind="independent", source=_SLSQP)
        bench.check("opf", engine, "DC dispatch", column(opf["generators"], "p_mw"),
                    _named(_gen_keys(net), best.p), unit="MW", abs=0.01, kind="independent", source=_SLSQP)
        bench.check("opf", engine, "DC prices", column(opf["buses"], "price_usd_mwh"),
                    _named(net.bus_keys(), best.prices), unit="$/MWh", abs=0.01,
                    kind="independent", source=_SLSQP)
        bench.check("opf", engine, "DC flows", column(opf["branches"], "p_from_mw"),
                    _named(net.branch_keys(), best.flows), unit="MW", abs=0.01,
                    kind="independent", source=_SLSQP)
