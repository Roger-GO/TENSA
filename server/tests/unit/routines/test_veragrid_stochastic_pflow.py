"""VeraGrid's probabilistic power flow against the spread that follows from formulas.

A load of f times its value, with f normal around 1, moves the voltage and the flow of a line
one way only. So the 5 % point of the one is its value at the 5 % or the 95 % point of f, and
the chance of an overload is that of f being past the value where the rating is met.
"""

from __future__ import annotations

import math
from pathlib import Path
from statistics import NormalDist
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import validate_case_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.routines import run_routine
from tensa.engines.veragrid.runtime import veragrid_runtime
from tensa.engines.veragrid.static import run_pflow
from tests._exchange import make_exchange

_X = 0.2


def _state(folder: Path, data: dict[str, Any]) -> Any:
    document = validate_case_document(data)
    folder.mkdir(parents=True, exist_ok=True)
    write_raw_document(document, folder / "case.raw")
    state = veragrid_runtime().make_state(None, "test", None)
    state.load_exchange({
        "document": document.model_dump(mode="json", by_alias=True),
        "raw": str(folder / "case.raw"), "dyr": None, "matpower": None, "native": None,
        "fingerprint": "test", "notes": [],
    })
    return state


def _load(bus: int, ident: str, p_mw: float, q_mvar: float, **more: Any) -> dict[str, Any]:
    return {
        "key": f"load:{bus}-{ident}", "bus": bus, "id": ident, "p_mw": p_mw, "q_mvar": q_mvar, **more,
    }


def _case(loads: list[dict[str, Any]], rate: float = 0.0) -> dict[str, Any]:
    """Bus 20 behind a line of 0.2 pu without losses, written towards the source, and bus 30
    with a load and no way to one."""
    return {
        "tensa_case": 1, "name": "spread", "base_mva": 100.0, "freq_hz": 50.0,
        "buses": [
            {"key": f"bus:{n}", "number": n, "vn_kv": 110.0, "type": kind, "v_pu": 1.0}
            for n, kind in ((10, "ref"), (20, "pq"), (30, "pq"))
        ],
        "lines": [{
            "key": "branch:20-10-1", "from": 20, "to": 10, "ckt": "1", "r_pu": 0.0, "x_pu": _X,
            "b_pu": 0.0, "rate_a_mva": rate,
        }],
        "generators": [{
            "key": "gen:10-1", "bus": 10, "id": "1", "p_mw": 0.0, "q_mvar": 0.0, "v_set_pu": 1.0,
        }],
        "loads": [*loads, _load(30, "1", 5.0, 1.0)],
    }


def _run(state: Any, **options: Any) -> dict[str, Any]:
    return run_routine("veragrid", state, {
        "routine": "stochastic_pflow", "options": {"load_sigma_pct": 10.0, "samples": 400, **options},
    })


def _row(answer: dict[str, Any], table: str, key: str) -> dict[str, Any]:
    return next(row for row in answer["tables"][table] if row["key"] == key)


def _voltage(power: complex) -> float:
    """At the end of the line, for a load of that power in pu: the upper root of the quadratic."""
    half = 0.5 - _X * power.imag
    return math.sqrt(half + math.sqrt(half**2 - (_X * abs(power)) ** 2))


def _sent(power: complex) -> float:
    """The apparent power at the source's end, which has the line's reactive power on top."""
    return abs(power + 1j * _X * (abs(power) / _voltage(power)) ** 2)


@pytest.mark.parametrize("method", ["latin_hypercube", "monte_carlo"])
def test_one_load_against_the_formula(tmp_path: Path, method: str) -> None:
    power = 0.8 + 0.3j
    state = _state(tmp_path, _case([_load(20, "1", 80.0, 30.0)], 100.0 * _sent(1.05 * power)))
    answer = _run(state, method=method)
    assert answer["converged"] is True and answer["summary"]["samples"] == 400
    spread = NormalDist(1.0, 0.1)
    bus, line = _row(answer, "buses", "bus:20"), _row(answer, "branches", "branch:20-10-1")
    # In factors of the load: how far the mean and deviation, the 5 % points and the chance of an
    # overload may be off. The hypercube has one draw in each 1/400 of the chances, which is
    # 0.0024 in the factor at the 5 % point; plain draws get four standard errors.
    whole, tail, chance = {
        "latin_hypercube": (0.001, 0.003, 0.005), "monte_carlo": (0.02, 0.043, 0.093),
    }[method]
    # The voltage changes by at most this for each unit of the factor, in the range looked at.
    slope = 0.14
    high, low = _voltage(spread.inv_cdf(0.05) * power), _voltage(spread.inv_cdf(0.95) * power)
    assert bus["v_p95_pu"] == pytest.approx(high, abs=tail * slope)
    assert bus["v_p05_pu"] == pytest.approx(low, abs=tail * slope)
    # The line is written from bus 20, so what the load takes goes against it.
    assert line["p_mean_mw"] == pytest.approx(-80.0, abs=80.0 * whole)
    assert line["p_std_mw"] == pytest.approx(8.0, abs=80.0 * whole)
    assert line["p_p05_mw"] == pytest.approx(-80.0 * spread.inv_cdf(0.95), abs=80.0 * tail)
    # The rating is met at the source's end with 1.05 of the load, sooner than at the other.
    assert line["overload_probability"] == pytest.approx(1.0 - spread.cdf(1.05), abs=chance)
    assert abs(power) * 1.05 < 0.97 * _sent(1.05 * power)
    # The bus at the source is held, and the one with no source has no voltage.
    assert _row(answer, "buses", "bus:10")["v_std_pu"] == pytest.approx(0.0, abs=1e-12)
    assert _row(answer, "buses", "bus:30")["v_mean_pu"] is None
    # The same seed gives the same samples, and the session's loads are what they were.
    few = _run(state, method=method, samples=20)
    assert _run(state, method=method, samples=20) == few
    assert _run(state, method=method, samples=20, seed=2) != few
    assert [float(load.P) for load in state.grid.loads] == [80.0, 5.0]


def test_each_load_is_drawn_by_itself(tmp_path: Path) -> None:
    # Two loads on a bus: the deviations add up as squares, 3 and 4 MW to 5 and not to 7. The
    # one below zero is generation, and moves by as much either way.
    state = _state(tmp_path, _case([_load(20, "1", 40.0, 0.0), _load(20, "2", -30.0, 0.0)]))
    line = _row(_run(state, samples=500), "branches", "branch:20-10-1")
    assert line["p_mean_mw"] == pytest.approx(-10.0, abs=0.05)
    assert line["p_std_mw"] == pytest.approx(5.0, abs=0.5)
    assert line["overload_probability"] is None


def test_a_load_that_goes_with_the_voltage(tmp_path: Path) -> None:
    # An admittance: V = 1 / |1 + jx f y|, which a constant power would not give.
    load = _load(20, "1", 80.0, 30.0, zip={"p": [1.0, 0.0, 0.0], "q": [1.0, 0.0, 0.0]})
    bus = _row(_run(_state(tmp_path, _case([load]))), "buses", "bus:20")

    def voltage(factor: float) -> float:
        return 1.0 / abs(1.0 + 1j * _X * factor * complex(0.8, -0.3))

    spread = NormalDist(1.0, 0.1)
    assert bus["v_p95_pu"] == pytest.approx(voltage(spread.inv_cdf(0.05)), abs=3e-4)
    assert bus["v_p05_pu"] == pytest.approx(voltage(spread.inv_cdf(0.95)), abs=3e-4)
    assert abs(voltage(1.0) - _voltage(0.8 + 0.3j)) > 5e-3


def test_samples_past_the_limit_are_left_out(tmp_path: Path) -> None:
    # Without reactive power the line carries 1 / (2 x) = 2.5 pu at most, 1.25 of this load.
    state = _state(tmp_path, _case([_load(20, "1", 200.0, 0.0)]))
    answer = _run(state, load_sigma_pct=25.0, samples=100)
    expected = 100 * NormalDist(1.0, 0.25).cdf(1.25)
    assert answer["converged"] is True
    assert answer["summary"]["samples"] == pytest.approx(expected, abs=2)
    left = 100 - answer["summary"]["samples"]
    assert answer["status"] == f"{left} of 100 samples have no power flow solution"
    assert any(f"other {left} are likely past" in note for note in answer["notes"])
    none = _run(_state(tmp_path / "far", _case([_load(20, "1", 900.0, 0.0)])), samples=10)
    assert none["converged"] is False and none["summary"]["samples"] == 0


def test_ieee14_without_a_spread_is_its_power_flow(tmp_path: Path) -> None:
    data = make_exchange(tmp_path / "in", "ieee14/ieee14.raw", "ieee14/ieee14.dyr")["document"]
    data["loads"][2]["in_service"] = False
    state = _state(tmp_path / "case", data)
    _exchange, document, grid, keys = state.require()
    flow = run_pflow(grid, keys, document)
    answer = _run(state, load_sigma_pct=0.0, samples=10)
    for row in answer["tables"]["buses"]:
        assert row["v_mean_pu"] == pytest.approx(flow["bus_voltages"][row["key"]], abs=1e-8)
        assert row["v_std_pu"] == pytest.approx(0.0, abs=1e-10)
    for row in answer["tables"]["branches"]:
        line = flow["line_flows"][row["key"]]
        assert row["p_mean_mw"] == pytest.approx(line["p"], abs=1e-5)
        if line["loading_pct"] is not None:
            assert row["overload_probability"] == float(line["loading_pct"] > 100.0)


@pytest.mark.parametrize(
    ("options", "reason"),
    [
        ({"load_sigma_pct": None}, "needs load_sigma_pct"),
        ({"method": "sobol"}, "method must be one of"),
        ({"samples": 9}, "samples must be 10 or more"),
    ],
)
def test_refusals(tmp_path: Path, options: dict[str, Any], reason: str) -> None:
    with pytest.raises(ElementValidationError, match=reason):
        _run(_state(tmp_path, _case([_load(20, "1", 80.0, 30.0)])), **options)
