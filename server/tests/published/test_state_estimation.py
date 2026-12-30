"""State estimation: the book example, a network of our own, and a planted bad measurement."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest
from scipy.optimize import least_squares
from scipy.stats import chi2

from tests.published._bench import CASES, Bench
from tests.published._net import Net
from tests.published._run import column, outcomes

pytestmark = pytest.mark.integration

_ABUR = (
    "A. Abur and A. Gomez Exposito, Power System State Estimation (Marcel Dekker, 2004), the "
    "3-bus example, as pandapower's tutorial state_estimation.ipynb (v2.7.0) quotes its result"
)
_WLS = "weighted least squares by scipy on the network's own equations, in the test"
Row = dict[str, Any]


def _row(kind: str, key: str, value: float, sigma: float, end: str | None = None) -> Row:
    return {"type": kind, "key": key, "value": value, "sigma": sigma, **({"end": end} if end else {})}


def test_the_book_example(bench: Bench) -> None:
    bench.open("Abur and Exposito 3-bus", "abur3.m")
    measured = [
        _row("v", "bus:1", 1.006, 0.004), _row("v", "bus:2", 0.968, 0.004),
        _row("p_inj", "bus:2", -50.1, 1.0), _row("q_inj", "bus:2", -28.6, 1.0),
        _row("p_flow", "branch:1-2-1", 88.8, 0.8, "from"), _row("p_flow", "branch:1-3-1", 117.3, 0.8, "from"),
        _row("q_flow", "branch:1-2-1", 56.8, 0.8, "from"), _row("q_flow", "branch:1-3-1", 66.3, 0.8, "from"),
    ]
    volts = {"bus:1": 0.9996, "bus:2": 0.9742, "bus:3": 0.9439}
    angles = {"bus:1": 0.0, "bus:2": -1.2475, "bus:3": -2.7457}
    for engine, tables in bench.run("se", options={"measurements": measured}).items():
        rows = tables["study"]["tables"]["buses"]
        bench.check("se", engine, "estimated voltages", column(rows, "v_pu"), volts, unit="pu",
                    abs=5.1e-5, source=_ABUR)
        bench.check("se", engine, "estimated angles", column(rows, "angle_deg"), angles, unit="deg",
                    abs=5.1e-5, source=_ABUR)


def _values(net: Net, v: Any, rows: list[Row]) -> Any:
    power = v * (net.ybus() @ v).conj() * net.base
    ends = dict(zip(("from", "to"), net.flows(v), strict=True))
    buses, branches = net.bus_keys(), net.branch_keys()
    found = []
    for row in rows:
        kind = row["type"]
        if kind in ("v", "angle"):
            one = v[buses.index(row["key"])]
            found.append(abs(one) if kind == "v" else np.degrees(np.angle(one)))
            continue
        full = (ends[row["end"]][branches.index(row["key"])] if "flow" in kind
                else power[buses.index(row["key"])])
        found.append(full.real if kind[0] == "p" else full.imag)
    return np.array(found)


def _estimate(net: Net, rows: list[Row]) -> tuple[Any, float]:
    """The voltages of the best fit and its weighted sum of squares, with the reference at 0."""
    free = [i for i in range(net.n) if i != net.ref]
    value, sigma = (np.array([row[name] for row in rows]) for name in ("value", "sigma"))

    def volts(x: Any) -> Any:
        turned = np.zeros(net.n)
        turned[free] = x[net.n:]
        return x[: net.n] * np.exp(1j * turned)

    fit = least_squares(lambda x: (_values(net, volts(x), rows) - value) / sigma,
                        np.r_[np.ones(net.n), np.zeros(len(free))], xtol=1e-14, ftol=1e-14, gtol=1e-12)
    return volts(fit.x), 2.0 * float(fit.cost)


def _measured(net: Net, ends: tuple[str, ...] = ("from",)) -> list[Row]:
    """Every voltage, injection and flow of the solved case, each off by a fixed share of its
    sigma, so that the best fit goes through none of them."""
    rows = [_row("v", key, 0.0, 0.004) for key in net.bus_keys()]
    rows += [_row(kind, key, 0.0, 1.0) for key in net.bus_keys() for kind in ("p_inj", "q_inj")]
    rows += [_row(kind, key, 0.0, 0.8, end) for key, on in zip(net.branch_keys(), net.on, strict=True)
             if on for kind in ("p_flow", "q_flow") for end in ends]
    off = np.random.default_rng(7).normal(size=len(rows))
    for row, value, share in zip(rows, _values(net, net.solve(), rows), off, strict=True):
        row["value"] = round(float(value + share * row["sigma"]), 6)
    return rows


@pytest.mark.parametrize(
    ("ends", "engines"),
    [(("from",), None), (("from", "to"), ["pandapower", "veragrid"])],
    ids=["one end", "both ends"],
)
def test_a_network_with_a_shifter_against_a_program_of_its_own(
    bench: Bench, ends: tuple[str, ...], engines: list[str] | None
) -> None:
    """ANDES takes a flow at the from end only, and says so."""
    bench.open("7 buses with a phase shifter", "shifter7.m")
    net = Net(CASES / "shifter7.m")
    rows = _measured(net, ends)
    if engines is not None:
        refused = outcomes(bench, "se", engines=["andes"], options={"measurements": rows})["andes"]
        assert not refused["ran"] and "from" in str(refused["problem"])
    v, objective = _estimate(net, rows)
    spare = len(rows) - (2 * net.n - 1)
    options = {"measurements": rows, "tolerance": 1e-9}
    for engine, tables in bench.run("se", engines=engines, options=options).items():
        study = tables["study"]
        found = study["tables"]["buses"]
        bench.check("se", engine, "estimated voltages", column(found, "v_pu"),
                    dict(zip(net.bus_keys(), np.abs(v).tolist(), strict=True)), unit="pu", abs=1e-6,
                    kind="independent", source=_WLS)
        bench.check("se", engine, "estimated angles", column(found, "angle_deg"),
                    dict(zip(net.bus_keys(), np.degrees(np.angle(v)).tolist(), strict=True)),
                    unit="deg", abs=1e-4, kind="independent", source=_WLS)
        summary = study["summary"]
        bench.check("se", engine, "weighted sum of squares", summary["objective"], objective,
                    rel=1e-5, unit="1", kind="independent", source=_WLS)
        assert summary["degrees_of_freedom"] == spare
        bench.check("se", engine, "chi-square limit", summary["chi2_limit"], float(chi2.ppf(0.95, spare)),
                    rel=1e-6, unit="1", kind="closed-form",
                    source="the 95 % quantile of the chi-square distribution, scipy.stats")
        assert summary["bad_data"] is False


def test_a_planted_bad_measurement_is_named_and_taken_out(bench: Bench) -> None:
    """A flow with the wrong sign. The estimate without it is the best fit of the others."""
    bench.open("7 buses with a phase shifter", "shifter7.m")
    net = Net(CASES / "shifter7.m")
    rows = _measured(net)
    wrong = next(i for i, row in enumerate(rows)
                 if (row["type"], row["key"], row.get("end")) == ("p_flow", "branch:3-4-1", "from"))
    rows[wrong]["value"] *= -1
    v, objective = _estimate(net, rows[:wrong] + rows[wrong + 1:])
    options = {"measurements": rows, "tolerance": 1e-9}
    for engine, tables in bench.run("se", options=options).items():
        study = tables["study"]
        assert study["summary"]["bad_data"] is True, engine
        worst = max(study["tables"]["measurements"], key=lambda row: abs(row["normalised_residual"] or 0))
        assert (worst["type"], worst["key"], worst["end"]) == ("p_flow", "branch:3-4-1", "from")
    for engine, tables in bench.run("se", options={**options, "remove_bad_data": True}).items():
        study = tables["study"]
        assert study["summary"]["removed"] == 1, engine
        assert [row["key"] for row in study["tables"]["measurements"] if not row["used"]] == ["branch:3-4-1"]
        bench.check("se", engine, "voltages with the bad measurement taken out",
                    column(study["tables"]["buses"], "v_pu"),
                    dict(zip(net.bus_keys(), np.abs(v).tolist(), strict=True)), unit="pu", abs=1e-6,
                    kind="independent", source=_WLS)
        bench.check("se", engine, "weighted sum of squares without it", study["summary"]["objective"],
                    objective, rel=1e-5, unit="1", kind="independent", source=_WLS)
