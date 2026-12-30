"""VeraGrid studies checked against ANDES and arithmetic independent of the adapter."""

from __future__ import annotations

import copy
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from tensa.engines.case_doc import validate_case_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.veragrid.runtime import veragrid_runtime
from tests._exchange import andes_power_flow, document_exchange, loaded_state, make_exchange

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


def test_the_ac_optimal_power_flow_is_as_near_as_the_solver_gets(
    rts24: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The nearer tolerance first, the other where the solver does not reach it, which is said.
    A tolerance that was asked for is the only one."""
    import VeraGridEngine as vg

    asked: list[float] = []
    whole = vg.nonlinear_opf

    def solver(grid: Any, *, opf_options: Any, **rest: Any) -> Any:
        asked.append(opf_options.ips_tolerance)
        if opf_options.ips_tolerance < 1e-8:
            opf_options.ips_iterations = 3
        return whole(grid, opf_options=opf_options, **rest)

    found = _dispatch(rts24["state"], "run_opf", {"network_model": "ac"})
    assert not any("no nearer than" in note for note in found["notes"])
    monkeypatch.setattr(vg, "nonlinear_opf", solver)
    loose = _dispatch(rts24["state"], "run_opf", {"network_model": "ac"})
    assert asked == [1e-10, 1e-6]
    assert loose["converged"]
    assert loose["objective_usd_h"] == pytest.approx(found["objective_usd_h"], rel=1e-4)
    assert any("no nearer than 1e-06 pu" in note for note in loose["notes"])
    asked.clear()
    own = _dispatch(rts24["state"], "run_opf", {"network_model": "ac", "tolerance": 1e-9})
    assert asked == [1e-9]
    assert own["converged"] is False


def test_dc_optimal_power_flow_finds_the_least_cost(rts24: dict[str, Any]) -> None:
    """A quadratic curve counts in straight pieces; by its linear part alone the dispatch costs more."""
    answer = _dispatch(rts24["state"], "run_opf", {"network_model": "dc"})
    assert answer["converged"]
    # PGLib-OPF's baseline gives 6.1001e+04 for its DC model.
    assert answer["objective_usd_h"] == pytest.approx(61001.0, rel=1e-5)
    coarse = _dispatch(rts24["state"], "run_opf", {"network_model": "dc", "cost_pieces": 4})
    assert 61005.0 < coarse["objective_usd_h"] < 61030.0
    linear = _dispatch(
        rts24["state"], "run_opf", {"network_model": "dc", "quadratic_costs": False}
    )
    assert answer["objective_usd_h"] < linear["objective_usd_h"] < 61001.0 * 1.005
    assert any("Only the linear part" in note for note in linear["notes"])
    assert any("in 100 straight pieces" in note for note in answer["notes"])


@pytest.mark.parametrize("model", ["dc", "ac"])
def test_an_optimal_power_flow_has_every_load_and_shunt(tmp_path: Path, model: str) -> None:
    """A MATPOWER file has one demand and one shunt a bus, and none that is out of service."""
    def load(ident: str, p_mw: float, q_mvar: float, **more: Any) -> dict[str, Any]:
        return {"key": f"load:2-{ident}", "bus": 2, "id": ident, "p_mw": p_mw, "q_mvar": q_mvar, **more}

    def shunt(ident: str, b_mvar: float, **more: Any) -> dict[str, Any]:
        return {"key": f"shunt:2-{ident}", "bus": 2, "id": ident, "g_mw": 0.0, "b_mvar": b_mvar, **more}

    def case(loads: list[dict[str, Any]], shunts: list[dict[str, Any]]) -> dict[str, Any]:
        return {
            "tensa_case": 1, "name": "shared", "base_mva": 100.0, "freq_hz": 50.0,
            "buses": [
                {"key": "bus:1", "number": 1, "vn_kv": 110.0, "type": "ref", "v_pu": 1.0,
                 "v_min_pu": 0.9, "v_max_pu": 1.1},
                {"key": "bus:2", "number": 2, "vn_kv": 110.0, "type": "pq", "v_pu": 1.0,
                 "v_min_pu": 0.9, "v_max_pu": 1.1},
            ],
            "lines": [{"key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1", "r_pu": 0.02,
                       "x_pu": 0.1, "b_pu": 0.0}],
            "transformers": [], "loads": loads, "shunts": shunts,
            "generators": [{
                "key": "gen:1-1", "bus": 1, "id": "1", "p_mw": 50.0, "q_mvar": 0.0, "v_set_pu": 1.0,
                "q_min_mvar": -90.0, "q_max_mvar": 90.0,
                "op": {"p_min_mw": 0.0, "p_max_mw": 200.0,
                       "cost": {"kind": "polynomial", "coefficients": [10.0, 0.0]}},
            }],
        }

    many = case(
        [load("1", 500.0, 0.0, in_service=False), load("2", 60.0, 20.0),
         load("3", 30.0, 10.0, zip={"p": [0.5, 0.2, 0.3], "q": [0.0, 1.0, 0.0]})],
        [shunt("1", 80.0, in_service=False), shunt("2", 10.0), shunt("3", 5.0)],
    )
    one = case([load("1", 90.0, 30.0)], [shunt("1", 15.0)])
    answers = []
    for name, document in (("many", many), ("one", one)):
        state = loaded_state("veragrid", document_exchange(tmp_path / name, document))
        answers.append(_dispatch(state, "run_opf", {"network_model": model}))
        assert answers[-1]["converged"] is True
        _grid, keys = state.fresh_grid(for_opf=True)
        assert set(keys.loads) == {record["key"] for record in document["loads"]}
        assert set(keys.shunts) == {record["key"] for record in document["shunts"]}
    assert answers[0]["objective_usd_h"] == pytest.approx(answers[1]["objective_usd_h"], rel=1e-7)
    if model == "dc":
        assert answers[0]["objective_usd_h"] == pytest.approx(900.0, rel=1e-7)
    assert any("Loads that depend on the voltage: 1." in note for note in answers[0]["notes"])


@pytest.mark.parametrize("model", ["dc", "ac"])
def test_a_branch_out_of_service_takes_no_part_in_a_dispatch(
    tmp_path: Path, ieee14: dict[str, Any], model: str
) -> None:
    """The answer is that of the case without the branch, which is a way round a full one."""
    document = copy.deepcopy(ieee14["exchange"]["document"])
    for bus in document["buses"]:
        bus["v_min_pu"], bus["v_max_pu"] = 0.9, 1.1
    for record in (*document["lines"], *document["transformers"]):
        record["rate_a_mva"] = 100.0
    for place, unit in enumerate(document["generators"]):
        unit["op"] = {"p_min_mw": 0.0, "p_max_mw": 300.0,
                      "cost": {"kind": "polynomial", "coefficients": [10.0 + 5.0 * place, 0.0]}}
    # One of the two ways out of the bus of the cheapest unit.
    off = next(line for line in document["lines"] if line["key"] == "branch:1-2-1")
    off["in_service"] = False
    without = {**document, "lines": [line for line in document["lines"] if line is not off]}
    answers = []
    for name, case in (("off", document), ("without", without)):
        state = loaded_state("veragrid", document_exchange(tmp_path / name, case))
        answers.append(_dispatch(state, "run_opf", {"network_model": model}))
        assert answers[-1]["converged"] is True
    first, second = answers
    assert first["objective_usd_h"] == pytest.approx(second["objective_usd_h"], rel=1e-6)
    flows = {row["key"]: row for row in first["branches"]}
    assert len(flows) == len(document["lines"]) + len(document["transformers"])
    assert flows.pop("branch:1-2-1") == {"key": "branch:1-2-1", "p_from_mw": 0.0, "loading_pct": 0.0}
    for row in second["branches"]:
        assert flows[row["key"]]["p_from_mw"] == pytest.approx(row["p_from_mw"], abs=1e-2)
    assert first["generators"][0]["p_mw"] <= 100.0 + 1e-4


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


def test_the_warm_up_solves_its_grid(caplog: pytest.LogCaptureFixture) -> None:
    """It catches every error, so one that never works shows in the log alone."""
    with caplog.at_level("WARNING", logger="tensa"):
        veragrid_runtime().warm_up()
    assert [record.getMessage() for record in caplog.records] == []
