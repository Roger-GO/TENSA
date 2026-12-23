"""VeraGrid studies checked against ANDES and arithmetic independent of the adapter."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from tensa.engines.case_doc import validate_case_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.veragrid.runtime import veragrid_runtime
from tests._exchange import andes_power_flow, make_exchange

CASES = Path(__file__).parents[2] / "src" / "tensa" / "examples" / "cases"


def _dispatch(state: Any, op: str, args: dict[str, Any] | None = None) -> Any:
    return veragrid_runtime().dispatch(state, op, args or {}, None, None, None)


def _loaded(exchange: dict[str, Any]) -> Any:
    state = veragrid_runtime().make_state(None, "test", None)
    _dispatch(state, "load_exchange", exchange)
    return state


def _case(folder: Path, *names: str) -> dict[str, Any]:
    exchange = make_exchange(folder, *names)
    state = _loaded(exchange)
    return {
        "exchange": exchange,
        "state": state,
        "pf": _dispatch(state, "run_pflow", {"tolerance": 1e-8}),
        "andes": andes_power_flow(folder, *names),
    }


@pytest.fixture(scope="module")
def ieee14(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    folder = tmp_path_factory.mktemp("veragrid-ieee14")
    return _case(folder, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")


@pytest.mark.parametrize(
    "names",
    [
        ("ieee14/ieee14.raw", "ieee14/ieee14.dyr"),
        # Its units have equal reactive limits, which VeraGrid reads as a fixed output.
        ("kundur/kundur_full.xlsx",),
        # Two units hold one bus, and shunts stand beside generators.
        ("npcc/npcc.raw",),
    ],
    ids=["ieee14", "kundur", "npcc"],
)
def test_power_flow_matches_andes_for_every_key(names: tuple[str, ...], tmp_path: Path) -> None:
    case = _case(tmp_path, *names)
    answer, expected = case["pf"], case["andes"]
    assert answer["converged"]
    assert set(answer["bus_voltages"]) == set(expected["bus"])
    for key, (voltage, angle) in expected["bus"].items():
        assert answer["bus_voltages"][key] == pytest.approx(voltage, abs=1e-5)
        difference = answer["bus_angles"][key] - angle
        assert (difference + math.pi) % (2.0 * math.pi) - math.pi == pytest.approx(0.0, abs=1e-5)
    assert set(answer["line_flows"]) == set(expected["branch"])
    for key, flows in expected["branch"].items():
        found = answer["line_flows"][key]
        ends = (found["p"], found["q"], found["p_to"], found["q_to"])
        assert ends == pytest.approx(flows, abs=2e-2), key
    assert set(answer["generator_outputs"]) == set(expected["gen"])
    for key, output in expected["gen"].items():
        found = answer["generator_outputs"][key]
        assert (found["p"], found["q"]) == pytest.approx(output, abs=2e-2), key
    summary = answer["summary"]
    for part in ("p", "q"):
        taken = summary[f"load_{part}"] + summary[f"shunt_{part}"] + summary[f"loss_{part}"]
        assert summary[f"generation_{part}"] == pytest.approx(taken, abs=1e-2)


def test_dc_flow_is_ptdf_times_injections(ieee14: dict[str, Any]) -> None:
    state = ieee14["state"]
    dc = _dispatch(state, "run_dcpf")
    ptdf = _dispatch(state, "network_matrix", {"kind": "ptdf"})
    injections = np.array([
        sum(g["p"] for g in dc["generator_outputs"].values() if g["bus"] == axis["bus"])
        - sum(load["p"] for load in dc["load_consumption"].values() if load["bus"] == axis["bus"])
        for axis in ptdf["cols"]
    ])
    expected = np.asarray(ptdf["values"]) @ injections
    actual = np.array([dc["line_flows"][axis["keys"][0]]["p"] for axis in ptdf["rows"]])
    assert np.max(np.abs(actual)) > 10.0
    np.testing.assert_allclose(actual, expected, atol=1e-7)


def test_lodf_predicts_an_outage(ieee14: dict[str, Any]) -> None:
    state = ieee14["state"]
    dc = _dispatch(state, "run_dcpf")
    lodf = _dispatch(state, "network_matrix", {"kind": "lodf"})
    branches = [axis["keys"][0] for axis in lodf["rows"]]
    base = np.array([dc["line_flows"][key]["p"] for key in branches])
    column = [row[0] for row in lodf["values"]]
    branch = state.keys.branches[branches[0]]
    branch.active = False
    try:
        interrupted = _dispatch(state, "run_dcpf")
    finally:
        branch.active = True
    for i, key in enumerate(branches[1:], start=1):
        predicted = base[i] + column[i] * base[0]
        assert interrupted["line_flows"][key]["p"] == pytest.approx(predicted, abs=1e-7)


def test_ybus_is_the_one_pandapower_builds(ieee14: dict[str, Any]) -> None:
    pytest.importorskip("pandapower")
    from tensa.engines.pandapower.runtime import pandapower_runtime

    runtime = pandapower_runtime()
    other = runtime.make_state(None, "test", None)
    runtime.dispatch(other, "load_exchange", ieee14["exchange"], None, None, None)
    answers = [
        _dispatch(ieee14["state"], "network_matrix", {"kind": "ybus"}),
        runtime.dispatch(other, "network_matrix", {"kind": "ybus"}, None, None, None),
    ]
    by_key = [
        {
            (a["rows"][e["row"]]["key"], a["cols"][e["col"]]["key"]): complex(e["re"], e["im"])
            for e in a["entries"]
        }
        for a in answers
    ]
    assert len(by_key[0]) >= 14
    for pair in set(by_key[0]) | set(by_key[1]):
        assert by_key[0].get(pair, 0j) == pytest.approx(by_key[1].get(pair, 0j), abs=1e-6), pair


@pytest.fixture(scope="module")
def rts24(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    case = CASES / "pglib_opf_case24_ieee_rts.m"
    exchange = make_exchange(tmp_path_factory.mktemp("veragrid-rts"), str(case))
    return {"exchange": exchange, "state": _loaded(exchange)}


def test_ac_optimal_power_flow_costs_what_pglib_publishes(rts24: dict[str, Any]) -> None:
    answer = _dispatch(rts24["state"], "run_opf", {"network_model": "ac"})
    assert answer["converged"]
    # PGLib-OPF's baseline for pglib_opf_case24_ieee_rts: AC 6.3352e+04 $/h.
    assert answer["objective_usd_h"] == pytest.approx(63352.0, rel=1e-3)
    load = sum(record["p_mw"] for record in rts24["exchange"]["document"]["loads"])
    served = sum(row["p_mw"] for row in answer["generators"])
    assert load < served < 1.05 * load


def test_dc_optimal_power_flow_finds_the_least_cost(rts24: dict[str, Any]) -> None:
    """A quadratic curve counts in four pieces; by its linear part alone the dispatch costs more."""
    answer = _dispatch(rts24["state"], "run_opf", {"network_model": "dc"})
    assert answer["converged"]
    # PGLib-OPF's baseline gives 6.1001e+04 for its DC model.
    assert answer["objective_usd_h"] == pytest.approx(61001.0, rel=5e-4)
    linear = _dispatch(
        rts24["state"], "run_opf", {"network_model": "dc", "quadratic_costs": False}
    )
    assert answer["objective_usd_h"] < linear["objective_usd_h"] < 61001.0 * 1.005
    assert any("Only the linear part" in note for note in linear["notes"])
    assert any("four straight" in note for note in answer["notes"])


def test_dc_optimal_power_flow_with_losses_serves_them(rts24: dict[str, Any]) -> None:
    load = sum(record["p_mw"] for record in rts24["exchange"]["document"]["loads"])
    without, with_losses = (
        sum(
            row["p_mw"]
            for row in _dispatch(
                rts24["state"], "run_opf", {"network_model": "dc", "losses": losses}
            )["generators"]
        )
        for losses in (False, True)
    )
    assert without == pytest.approx(load, abs=1e-3)
    assert with_losses > load + 1.0


def _two_bus_exchange(folder: Path) -> dict[str, Any]:
    """A machine on a base of its own behind one line, with nothing on the network."""
    document = validate_case_document({
        "tensa_case": 1,
        "name": "two_bus",
        "base_mva": 100.0,
        "freq_hz": 60.0,
        "buses": [
            {"key": "bus:1", "number": 1, "vn_kv": 110.0, "type": "ref", "v_pu": 1.0},
            {"key": "bus:2", "number": 2, "vn_kv": 110.0, "type": "pq", "v_pu": 1.0},
        ],
        "lines": [
            {"key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1",
             "r_pu": 0.0, "x_pu": 0.1, "b_pu": 0.0}
        ],
        "generators": [
            {"key": "gen:1-1", "bus": 1, "id": "1", "p_mw": 0.0, "v_set_pu": 1.0,
             "mbase_mva": 250.0, "r_source_pu": 0.0, "x_subtransient_pu": 0.5}
        ],
    })
    write_raw_document(document, folder / "two_bus.raw")
    return {
        "document": document.model_dump(mode="json", by_alias=True),
        "raw": str(folder / "two_bus.raw"),
        "dyr": None,
        "matpower": None,
        "native": None,
        "fingerprint": "test",
        "notes": [],
    }


def test_short_circuit_against_series_impedance(tmp_path: Path) -> None:
    state = _loaded(_two_bus_exchange(tmp_path))
    # 0.5 on 250 MVA is 0.2 on the system's 100 MVA, and the line adds 0.1 to bus 2.
    base_current_ka = 100.0 / (math.sqrt(3.0) * 110.0)
    for fault_x, expected in ((0.0, (1 / 0.2, 1 / 0.3)), (0.1, (1 / 0.3, 1 / 0.4))):
        result = _dispatch(state, "run_short_circuit", {"x_fault_pu": fault_x})
        assert [row["key"] for row in result["buses"]] == ["bus:1", "bus:2"]
        for row, current_pu in zip(result["buses"], expected, strict=True):
            assert row["ik_ka"] == pytest.approx(current_pu * base_current_ka, rel=1e-4)
            assert row["sk_mva"] == pytest.approx(current_pu * 100.0, rel=1e-4)
    assert result["method"] == "three-phase fault on the solved power flow"


def test_nonconvergent_power_flow_says_so(ieee14: dict[str, Any]) -> None:
    result = _dispatch(
        ieee14["state"], "run_pflow", {"tolerance": 1e-14, "max_iterations": 0}
    )
    assert not result["converged"]
    assert "did not converge" in result["message"]
