"""Numerical checks of the pandapower analysis engine against independent arithmetic."""

from __future__ import annotations

import copy
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from tensa.core.errors import ElementValidationError, NoCaseLoadedError
from tensa.engines.case_doc import validate_case_document
from tests._engines import need
from tests._exchange import andes_power_flow, make_exchange

need("pandapower")


def _dispatch(runtime: Any, op: str, args: dict[str, Any] | None = None) -> Any:
    state = runtime.make_state(None, "test", None)
    return runtime.dispatch(state, op, args or {}, None, None, None)


def _loaded(exchange: dict[str, Any]) -> tuple[Any, Any]:
    from tensa.engines.pandapower.runtime import pandapower_runtime

    runtime = pandapower_runtime()
    state = runtime.make_state(None, "test", None)
    runtime.dispatch(state, "load_exchange", exchange, None, None, None)
    return runtime, state


def _run(runtime: Any, state: Any, op: str, args: dict[str, Any] | None = None) -> Any:
    return runtime.dispatch(state, op, args or {}, None, None, None)


@pytest.fixture(scope="module", params=["ieee14", "kundur", "npcc"])
def case_exchange(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    folder = tmp_path_factory.mktemp(str(request.param))
    if request.param == "ieee14":
        names = ("ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    elif request.param == "kundur":
        names = ("kundur/kundur.raw", "kundur/kundur_gencls.dyr")
    else:
        names = ("npcc/npcc.raw",)
    return {**make_exchange(folder, *names), "names": names}


def test_power_flow_matches_andes_for_every_key(
    case_exchange: dict[str, Any], tmp_path: Path
) -> None:
    runtime, state = _loaded(case_exchange)
    answer = _run(runtime, state, "run_pflow")
    assert answer["converged"]
    expected = andes_power_flow(tmp_path, *case_exchange["names"])
    assert set(answer["bus_voltages"]) == set(expected["bus"])
    for key, (voltage, angle) in expected["bus"].items():
        assert answer["bus_voltages"][key] == pytest.approx(voltage, abs=1e-5)
        difference = answer["bus_angles"][key] - angle
        assert (difference + math.pi) % (2.0 * math.pi) - math.pi == pytest.approx(0.0, abs=1e-5)
    assert set(answer["line_flows"]) == set(expected["branch"])
    for key, flows in expected["branch"].items():
        found = answer["line_flows"][key]
        ends = (found["p"], found["q"], found["p_to"], found["q_to"])
        assert ends == pytest.approx(flows, abs=1e-2), key
    assert set(answer["generator_outputs"]) == set(expected["gen"])
    for key, (p, q) in expected["gen"].items():
        found = answer["generator_outputs"][key]
        assert (found["p"], found["q"]) == pytest.approx((p, q), abs=1e-2), key


def test_off_nominal_transformer_keeps_tap_on_low_voltage_from_side(case_exchange: dict[str, Any]) -> None:
    if case_exchange["document"]["name"] != "ieee14":
        pytest.skip("the off-nominal low-side example is IEEE 14")
    runtime, state = _loaded(case_exchange)
    document = validate_case_document(case_exchange["document"])
    transformer = next(row for row in document.transformers if row.tap not in (None, 1.0))
    from_vn = next(bus.vn_kv for bus in document.buses if bus.number == transformer.from_bus)
    to_vn = next(bus.vn_kv for bus in document.buses if bus.number == transformer.to_bus)
    assert from_vn < to_vn
    row = next(row for row in state.built.branches if row.key == transformer.key)
    net_row = state.built.net.trafo.loc[row.index]
    assert net_row.hv_bus == transformer.from_bus
    assert net_row.vn_hv_kv == pytest.approx(from_vn * transformer.tap)
    assert net_row.vn_lv_kv == pytest.approx(to_vn)


def test_a_case_without_base_voltages_has_the_same_power_flow(case_exchange: dict[str, Any]) -> None:
    """MATPOWER's own IEEE cases give none. Per unit nothing depends on them; a current in kA
    does, so a short circuit is refused."""
    runtime, state = _loaded(case_exchange)
    expected = _run(runtime, state, "run_pflow")
    bare = copy.deepcopy(case_exchange)
    for bus in bare["document"]["buses"]:
        bus["vn_kv"] = None
    for transformer in bare["document"]["transformers"]:
        transformer["vn_from_kv"] = transformer["vn_to_kv"] = None
    runtime, state = _loaded(bare)
    answer = _run(runtime, state, "run_pflow")
    assert answer["bus_voltages"] == pytest.approx(expected["bus_voltages"], abs=1e-9)
    assert answer["bus_angles"] == pytest.approx(expected["bus_angles"], abs=1e-9)
    for key, flow in expected["line_flows"].items():
        assert answer["line_flows"][key]["q_to"] == pytest.approx(flow["q_to"], abs=1e-6)
    assert any("gives no base voltage at bus:1, bus:2" in note for note in state.notes)
    with pytest.raises(ElementValidationError, match="kA needs the base voltage of every bus"):
        _run(runtime, state, "run_short_circuit", {"rated_power_factor": 0.9})


def _bus_axis(axis: list[dict[str, Any]]) -> list[str]:
    return [entry["key"] for entry in axis]


def _branch_axis(axis: list[dict[str, Any]]) -> list[str]:
    return [entry["keys"][0] for entry in axis]


def test_dc_flow_is_ptdf_times_injections_and_lodf_predicts_outage(tmp_path: Path) -> None:
    exchange = make_exchange(tmp_path, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    runtime, state = _loaded(exchange)
    dc = _run(runtime, state, "run_dcpf")
    ptdf_answer = _run(runtime, state, "network_matrix", {"kind": "ptdf"})
    lodf_answer = _run(runtime, state, "network_matrix", {"kind": "lodf"})
    document = validate_case_document(exchange["document"])
    injections = {bus.key: 0.0 for bus in document.buses}
    for key, output in dc["generator_outputs"].items():
        bus = next(generator.bus for generator in document.generators if generator.key == key)
        injections[f"bus:{bus}"] += output["p"]
    for key, load in dc["load_consumption"].items():
        bus = next(record.bus for record in document.loads if record.key == key)
        injections[f"bus:{bus}"] -= load["p"]
    vector = np.array([injections[key] for key in _bus_axis(ptdf_answer["cols"])])
    predicted = np.asarray(ptdf_answer["values"]) @ vector
    actual = np.array([dc["line_flows"][key]["p"] for key in _branch_axis(ptdf_answer["rows"])])
    np.testing.assert_allclose(actual, predicted, atol=1e-7, rtol=0.0)

    outage_position = next(
        i for i, key in enumerate(_branch_axis(lodf_answer["rows"])) if key == "branch:1-2-1"
    )
    changed = copy.deepcopy(exchange)
    for line in changed["document"]["lines"]:
        if line["key"] == "branch:1-2-1":
            line["in_service"] = False
    other_runtime, other_state = _loaded(changed)
    outage = _run(other_runtime, other_state, "run_dcpf")
    base_flow = actual[outage_position]
    column = np.asarray(lodf_answer["values"], dtype=float)[:, outage_position]
    for i, key in enumerate(_branch_axis(lodf_answer["rows"])):
        if key == "branch:1-2-1":
            assert outage["line_flows"][key]["p"] == 0.0
        else:
            expected = actual[i] + column[i] * base_flow
            assert outage["line_flows"][key]["p"] == pytest.approx(expected, abs=1e-7)


def test_non_convergence_is_an_answer_not_an_exception(tmp_path: Path) -> None:
    exchange = make_exchange(tmp_path, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    runtime, state = _loaded(exchange)
    answer = _run(runtime, state, "run_pflow", {"max_iterations": 1})
    assert answer["converged"] is False
    assert answer["bus_voltages"] == {}
    assert answer["iterations"] >= 0


def _two_bus_document() -> dict[str, Any]:
    return {
        "tensa_case": 1,
        "name": "two-bus",
        "base_mva": 100.0,
        "freq_hz": 60.0,
        "buses": [
            {"key": "bus:1", "number": 1, "vn_kv": 110.0, "type": "ref", "v_pu": 1.0},
            {"key": "bus:2", "number": 2, "vn_kv": 110.0, "type": "pq", "v_pu": 1.0},
        ],
        "lines": [
            {"key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1", "r_pu": 0.0, "x_pu": 0.1, "b_pu": 0.0, "rate_a_mva": 0.0}
        ],
        "transformers": [],
        "generators": [
            {"key": "gen:1-1", "bus": 1, "id": "1", "p_mw": 0.0, "q_mvar": 0.0, "v_set_pu": 1.0, "mbase_mva": 100.0, "r_source_pu": 0.0, "x_subtransient_pu": 0.2}
        ],
        "loads": [],
        "shunts": [],
        "dynamics": [],
        "events": [],
        "notes": [],
        "ext": {},
    }


def test_short_circuit_against_iec_formula() -> None:
    exchange = {"document": _two_bus_document()}
    answer = _dispatch_from_exchange(
        exchange, "run_short_circuit", {"rated_power_factor": 0.85}
    )
    row = answer["buses"][0]
    # IEC 60909, a fault at the terminals: Ik = c Un / (sqrt(3) KG Xd''), with the
    # correction KG = c / (1 + xd'' sin(phi)) at the request's power factor of 0.85.
    generator = exchange["document"]["generators"][0]
    x_pu = generator["x_subtransient_pu"]
    correction = 1.1 / (1.0 + x_pu * math.sqrt(1.0 - 0.85**2))
    ohms = correction * x_pu * 110.0**2 / generator["mbase_mva"]
    expected_ka = 1.1 * 110.0 / (math.sqrt(3.0) * ohms)
    assert row["ik_ka"] == pytest.approx(expected_ka, rel=1e-8)
    assert row["sk_mva"] == pytest.approx(math.sqrt(3.0) * 110.0 * expected_ka, rel=1e-8)
    assert answer["method"] == "IEC 60909 initial symmetrical current, voltage factor c"


def _dispatch_from_exchange(exchange: dict[str, Any], op: str, args: dict[str, Any] | None = None) -> Any:
    runtime, state = _loaded(exchange)
    return _run(runtime, state, op, args)


def test_economic_dispatch_hand_optimum_and_price_sign() -> None:
    document = _two_bus_document()
    document["loads"] = [
        {"key": "load:2-1", "bus": 2, "id": "1", "p_mw": 100.0, "q_mvar": 0.0}
    ]
    document["generators"] = [
        {
            **document["generators"][0],
            "op": {"p_min_mw": 0.0, "p_max_mw": 60.0, "cost": {"kind": "polynomial", "coefficients": [10.0, 0.0]}},
        },
        {
            "key": "gen:2-1", "bus": 2, "id": "1", "p_mw": 40.0, "q_mvar": 0.0,
            "v_set_pu": 1.0, "op": {"p_min_mw": 0.0, "p_max_mw": 100.0, "cost": {"kind": "polynomial", "coefficients": [20.0, 0.0]}},
        },
    ]
    document["buses"][1]["type"] = "pv"
    answer = _dispatch_from_exchange({"document": document}, "run_opf", {"network_model": "dc"})
    assert answer["converged"]
    outputs = {row["key"]: row["p_mw"] for row in answer["generators"]}
    # The cheap unit supplies its 60 MW cap; the 20 $/MWh unit supplies the rest.
    assert outputs["gen:1-1"] == pytest.approx(60.0, abs=1e-6)
    assert outputs["gen:2-1"] == pytest.approx(40.0, abs=1e-6)
    assert answer["objective_usd_h"] == pytest.approx(60.0 * 10.0 + 40.0 * 20.0, abs=1e-5)
    prices = {row["key"]: row["price_usd_mwh"] for row in answer["buses"]}
    assert prices["bus:2"] == pytest.approx(20.0, abs=1e-6)
    assert prices["bus:1"] > 0.0


def test_every_op_dispatches_and_no_case_is_refused(tmp_path: Path) -> None:
    from tensa.engines.pandapower.runtime import pandapower_runtime

    runtime = pandapower_runtime()
    empty = runtime.make_state(None, "test", None)
    with pytest.raises(NoCaseLoadedError):
        runtime.dispatch(empty, "run_pflow", {}, None, None, None)
    exchange = {"document": _two_bus_document()}
    state = runtime.make_state(None, "test", None)
    assert "notes" in runtime.dispatch(state, "load_exchange", exchange, None, None, None)
    keys = runtime.dispatch(state, "list_keys", {}, None, None, None)
    assert {entry["key"] for entry in keys["keys"]} >= {"bus:1", "branch:1-2-1", "gen:1-1"}
    target = tmp_path / "case.json"
    runtime.dispatch(state, "export_case", {"path": str(target)}, None, None, None)
    assert target.is_file()
