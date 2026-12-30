"""Network matrices, single outages and line outage factors against the case data."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from tests.published._bench import CASES, Bench
from tests.published._net import GS, RATE, SHIFT, Net
from tests.published._run import column, outcomes

pytestmark = pytest.mark.integration

SYSTEMS = [("Wood and Wollenberg 6-bus", "ww6.m"), ("7 buses with a phase shifter", "shifter7.m")]
_SOURCE = "worked out from the reactances and ratios of the case with numpy, tests/published/_net.py"


def _dense(matrix: dict[str, Any]) -> Any:
    if matrix["values"] is not None:
        return np.array([[np.nan if v is None else v for v in row] for row in matrix["values"]])
    return np.array(matrix["re"]) + 1j * np.array(matrix["im"])


def _matrices(net: Net) -> dict[str, Any]:
    """Each matrix by its definition, on the order of the file."""
    ff, ft, tf, tt = net.two_ports()
    rows = np.arange(len(net.branch))
    yf, yt = np.zeros((2, len(rows), net.n), complex)
    yf[rows, net.f], yf[rows, net.t] = ff, ft
    yt[rows, net.f], yt[rows, net.t] = tf, tt
    a = net.incidence()
    bf = net.dc_weights()[:, None] * a
    joined = np.abs(a[net.on]).T @ np.abs(a[net.on])
    return {
        "ptdf": net.ptdf(), "ybus": net.ybus(), "yf": yf, "yt": yt,
        "incidence": a, "bf": bf, "bbus": a.T @ bf, "adjacency": joined,
    }


def _circuits(net: Net, row_key: str) -> list[int]:
    """The branches in service one row stands for: Sienna has circuits in parallel as one."""
    keys = net.branch_keys()
    return [m for key in row_key.split("|") if net.on[m := keys.index(key)]]


def _by_pair(engine: str, net: Net, kind: str, matrix: dict[str, Any], expected: Any) -> Any:
    """What the rows of Sienna are held to: the flow factors of a pair together, its ends once,
    and no row for a branch out of service."""
    rows = [_circuits(net, key) for key in matrix["row_keys"]]
    assert sorted(m for row in rows for m in row) == np.flatnonzero(net.on).tolist(), engine
    return np.array([expected[row].sum(0) if kind == "ptdf" else expected[row[0]] for row in rows])


def _bridges(net: Net) -> list[int]:
    """The branches in service that are the only way between their ends."""
    h = net.ptdf()
    return [
        m for m in range(len(net.branch))
        if net.on[m] and abs(1.0 - (h[m, net.f[m]] - h[m, net.t[m]])) < 1e-9
    ]


@pytest.mark.parametrize(("system", "file"), SYSTEMS)
@pytest.mark.parametrize(
    "kind", ["ptdf", "ybus", "yf", "yt", "incidence", "bf", "bbus", "adjacency"]
)
def test_a_matrix_is_what_the_case_data_give(bench: Bench, system: str, file: str, kind: str) -> None:
    bench.open(system, file)
    net = Net(CASES / file)
    expected = _matrices(net)[kind]
    if kind == "incidence":
        expected = expected * net.on[:, None]
    names = {"bus": net.bus_keys(), "branch": net.branch_keys()}
    rows = names["bus" if kind in ("ybus", "bbus", "adjacency") else "branch"]
    from tensa.engines.matrix_answer import KINDS

    engines = [e for e in bench.engines("matrices") if e in KINDS[kind].engines]
    for engine, tables in bench.run("matrices", engines, options={"kind": kind}).items():
        matrix = tables["matrix"]
        assert sorted(matrix["col_keys"]) == sorted(names["bus"])
        got = _dense(matrix)[:, [matrix["col_keys"].index(k) for k in names["bus"]]]
        right, room = expected, 1e-7
        if engine == "sienna" and kind in ("ptdf", "incidence"):
            right = _by_pair(engine, net, kind, matrix, expected)
        else:
            assert sorted(matrix["row_keys"]) == sorted(rows)
            got = got[[matrix["row_keys"].index(k) for k in rows]]
        if engine == "sienna":
            # PowerNetworkMatrices keeps the admittances in single precision, as a note says.
            room = 6e-8 * 8 * max(1.0, float(np.abs(expected).max()))
        for part, take in (("", np.real), (", imaginary part", np.imag)):
            if part and not np.iscomplexobj(expected):
                continue
            bench.check("matrices", engine, f"{kind}{part}", take(got).ravel().tolist(),
                        take(right).ravel().tolist(), abs=room, kind="closed-form",
                        unit="pu", source=_SOURCE)


def _losses_of_pairs(bench: Bench, file: str, net: Net, matrix: dict[str, Any], before: Any) -> None:
    """Sienna's outage factors, whose column is the loss of all the circuits between two buses."""
    rows = [_circuits(net, key) for key in matrix["row_keys"]]
    assert matrix["row_keys"] == matrix["col_keys"]
    factors = _dense(matrix)
    flow = np.array([before[row].sum() for row in rows])
    got, expected = [], []
    for column_of, lost in enumerate(rows):
        gone = Net(CASES / file)
        gone.branch[:, SHIFT] = 0.0
        gone.on[lost] = False
        if lost[0] in _bridges(net):
            assert np.isnan(factors[:, column_of]).any(), matrix["row_keys"][column_of]
            continue
        _angles, after = gone.dc()
        others = [k for k in range(len(rows)) if k != column_of]
        got += (flow + factors[:, column_of] * flow[column_of])[others].tolist()
        expected += [after[rows[k]].sum() for k in others]
    bench.check("matrices", "sienna", "flows after the loss of each pair of buses by the lodf", got,
                expected, unit="MW", abs=1e-3, kind="closed-form", source=_SOURCE)


@pytest.mark.parametrize(("system", "file"), SYSTEMS)
def test_outage_factors_give_the_flows_with_the_branch_gone(bench: Bench, system: str, file: str) -> None:
    """The LODF column of a branch, times its flow, is what every other branch takes over when
    the DC power flow is solved again without it. A bridge has no factors."""
    bench.open(system, file)
    net = Net(CASES / file)
    net.branch[:, SHIFT] = 0.0
    keys = net.branch_keys()
    bridges = _bridges(net)
    _angles, before = net.dc()
    for engine, tables in bench.run("matrices", options={"kind": "lodf"}).items():
        matrix = tables["matrix"]
        if engine == "sienna":
            _losses_of_pairs(bench, file, net, matrix, before)
            continue
        order = [matrix["row_keys"].index(k) for k in keys]
        across = [matrix["col_keys"].index(k) for k in keys]
        factors = _dense(matrix)[np.ix_(order, across)]
        got, expected = [], []
        for m in range(len(keys)):
            if m in bridges:
                assert np.isnan(factors[:, m]).any(), (engine, keys[m])
                continue
            if not net.on[m]:
                continue
            _angles, after = net.dc(out=m)
            others = [k for k in range(len(keys)) if k != m]
            got += (before + factors[:, m] * before[m])[others].tolist()
            expected += after[others].tolist()
        bench.check("matrices", engine, "flows after each outage by the lodf", got, expected,
                    unit="MW", abs=1e-5, kind="closed-form", source=_SOURCE)


def test_the_factors_of_a_transfer_with_a_branch_lost(bench: Bench) -> None:
    bench.open(*SYSTEMS[0])
    net = Net(CASES / "ww6.m")
    keys = net.branch_keys()
    lost = keys.index("branch:2-4-1")
    outcome = outcomes(bench, "matrices", ["pandapower"], options={"kind": "otdf"},
                       engine_options={"pandapower": {"outage": keys[lost]}})["pandapower"]
    matrix = outcome["document"]["tables"]["matrix"]
    got = _dense(matrix)[[matrix["row_keys"].index(k) for k in keys]]
    bench.check("matrices", "pandapower", "otdf without branch 2-4", got.ravel().tolist(),
                net.ptdf(out=lost).ravel().tolist(), abs=1e-7, unit="pu", kind="closed-form",
                source=_SOURCE)


@pytest.mark.parametrize(("system", "file"), SYSTEMS)
@pytest.mark.parametrize("method", ["dc", "ac"])
def test_every_outage_is_the_power_flow_without_the_branch(
    bench: Bench, system: str, file: str, method: str
) -> None:
    """Each branch lost in turn: the highest loading, where, the voltages and the count of
    what goes past a limit, by a power flow of the case with that branch gone."""
    bench.open(system, file)
    whole = Net(CASES / file)
    keys = whole.branch_keys()
    bridges = _bridges(whole)
    options: dict[str, Any] = {"method": method}
    dc = method == "dc"
    found = outcomes(bench, "contingency", options=options)
    source = f"the {method.upper()} power flow of each outage, tests/published/_net.py"
    for engine, outcome in found.items():
        assert outcome["ran"], (engine, outcome["problem"])
        study = outcome["document"]["tables"]["study"]
        rows = {row["key"]: row for row in study["tables"]["outages"]}
        net = Net(CASES / file)
        if dc and any("leaves out" in note and "the shunts draw" in note for note in outcome["notes"]):
            net.bus[:, GS] = 0.0
        loading, volts, over = {}, {}, {}
        for m, key in enumerate(keys):
            if not whole.on[m]:
                assert key not in rows
                continue
            if m in bridges:
                continue
            one = Net(CASES / file)
            one.bus = net.bus
            one.on[m] = False
            if dc:
                _angles, flows = one.dc()
                used = np.abs(flows)
            else:
                v = one.solve()
                sent, received = one.flows(v)
                used = np.maximum(np.abs(sent), np.abs(received))
                volts[key] = float(np.abs(v).min())
            shares = 100.0 * used / one.branch[:, RATE]
            loading[key] = float(shares.max())
            over[key] = float((shares > 100.0 + 1e-6).sum())
            assert rows[key]["solved"], (engine, key)
            assert keys.index(rows[key]["max_loading_key"]) in np.flatnonzero(shares > shares.max() - 1e-3)
        assert len(rows) == int(whole.on.sum())
        bench.check("contingency", engine, f"highest loading of each outage, {method.upper()}",
                    column(list(rows.values()), "max_loading_pct"), loading,
                    unit="%", abs=1e-3, kind="independent", source=source)
        if dc:
            bench.check("contingency", engine, "branches over their rating in each outage",
                        column(list(rows.values()), "violations"), over,
                        kind="independent", source=source)
        else:
            bench.check("contingency", engine, "lowest voltage of each outage",
                        column(list(rows.values()), "v_min_pu"), volts,
                        unit="pu", abs=1e-5, kind="independent", source=source)


def test_the_loss_of_a_unit(bench: Bench) -> None:
    """The reference unit makes up what a lost one gave."""
    bench.open(*SYSTEMS[0])
    net = Net(CASES / "ww6.m")
    net.schedule[1] = 0.0
    _angles, flows = net.dc()
    expected = float((100.0 * np.abs(flows) / net.branch[:, RATE]).max())
    for engine, tables in bench.run("contingency", options={"outages": ["gen:2-1"]}).items():
        row = tables["study"]["tables"]["outages"][0]
        bench.check("contingency", engine, "highest loading with the unit at bus 2 lost",
                    row["max_loading_pct"], expected, unit="%", abs=1e-3, kind="independent",
                    source="the DC power flow without the unit, tests/published/_net.py")
