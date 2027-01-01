"""Tests of pandapower's unbalanced short-circuit study."""

from __future__ import annotations

import copy
import itertools
import math
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.pandapower.runtime import pandapower_runtime
from tensa.engines.routines import run_routine
from tests._engines import need
from tests._exchange import make_exchange
from tests._unbalanced import SEQUENCE, fault_document, fault_ka, sequence_matrices

need("pandapower")

FAULTS = ("line_to_ground", "line_to_line", "double_line_to_ground")


def _state(document: dict[str, Any]) -> Any:
    runtime = pandapower_runtime()
    state = runtime.make_state(None, "test", None)
    runtime.dispatch(state, "load_exchange", {"document": document}, None, None, None)
    return state


def _answer(state: Any, **options: Any) -> dict[str, Any]:
    return run_routine(
        "pandapower", state, {"routine": "unbalanced_fault", "options": {**SEQUENCE, **options}}
    )


def _currents(state: Any, **options: Any) -> dict[str, float | None]:
    return {row["key"]: row["ik_ka"] for row in _answer(state, **options)["tables"]["buses"]}


def _kg(unit: dict[str, Any]) -> float:
    """IEC 60909-0, equation 18: the correction of a machine at its rated power factor."""
    sine = math.sqrt(1.0 - (unit["op"]["p_max_mw"] / unit["mbase_mva"]) ** 2)
    return 1.1 / (1.0 + float(unit["x_subtransient_pu"]) * sine)


def _kt(x: float) -> float:
    """IEC 60909-0, equation 12a: the correction of a network transformer."""
    return 0.95 * 1.1 / (1.0 + 0.6 * x)


@pytest.fixture(scope="module")
def state() -> Any:
    return _state(fault_document())


@pytest.mark.parametrize("fault", FAULTS)
@pytest.mark.parametrize("connection", ["YNyn", "Dyn", "YNd"])
def test_largest_currents_are_those_of_the_standard(state: Any, fault: str, connection: str) -> None:
    document = fault_document()
    options = {**SEQUENCE, "transformer_connection": connection}
    matrices = sequence_matrices(document, options, charging=False, kt=_kt, kg=_kg)
    found = _currents(
        state, fault_type=fault, transformer_connection=connection, r_fault_pu=0.02, x_fault_pu=0.05
    )
    assert list(found) == [bus["key"] for bus in document["buses"]]
    for bus in document["buses"]:
        expected = fault_ka(document, matrices, fault, bus["number"], 1.1, complex(0.02, 0.05))
        # Both are direct solutions of linear equations; what is left is the magnetising
        # impedance of 1e8 pu that stands for an open circuit.
        assert found[bus["key"]] == pytest.approx(expected, rel=1e-6), bus["key"]


def test_line_to_ground_by_hand() -> None:
    document = fault_document()
    document["buses"] = document["buses"][1:3]
    document["buses"][0]["type"] = "ref"
    document["lines"] = [{**document["lines"][0], "r_pu": 0.0, "b_pu": 0.0}]
    document["transformers"] = []
    document["generators"] = [
        {"key": "gen:25-1", "bus": 25, "id": "1", "p_mw": 0.0, "q_mvar": 0.0, "mbase_mva": 50.0,
         "x_subtransient_pu": 0.1}
    ]
    found = _currents(_state(document), buses=["bus:31"], rated_power_factor=0.8)
    # On 100 MVA the machine is j0.2, times KG = 1.1/(1 + 0.1 * 0.6). The line is j0.1.
    kg = 1.1 / 1.06
    z1 = 0.2 * kg + 0.1
    z2 = 0.25 * kg + 0.1
    z0 = 0.08 * kg + 0.3
    assert found == {
        "bus:31": pytest.approx(3.0 * 1.1 / (z1 + z2 + z0) * 100.0 / (math.sqrt(3) * 110), rel=1e-8)
    }


def test_smallest_currents_have_warm_conductors_and_no_transformer_correction(state: Any) -> None:
    document = fault_document()
    matrices = sequence_matrices(
        document, SEQUENCE, charging=False, line_r=1.0 + 0.004 * 60.0, kg=_kg
    )
    found = _currents(state, method="iec_min", conductor_end_temperature_c=80.0)
    for bus in document["buses"]:
        expected = fault_ka(document, matrices, "line_to_ground", bus["number"], 1.0)
        assert found[bus["key"]] == pytest.approx(expected, rel=1e-6)
    with pytest.raises(ElementValidationError, match="conductor_end_temperature_c"):
        _answer(state, method="iec_min")


def _two_bus_voltage(document: dict[str, Any]) -> tuple[complex, complex]:
    """The voltages of bus 1 (reference, 1.02 pu) and bus 2 by fixed-point iteration."""
    line, load, shunt = document["lines"][0], document["loads"][0], document["shunts"][0]
    series = 1.0 / complex(line["r_pu"], line["x_pu"])
    own = series + 1j * line["b_pu"] / 2.0 + complex(shunt["g_mw"], shunt["b_mvar"]) / 100.0
    power = complex(load["p_mw"], load["q_mvar"]) / 100.0
    v2 = 1.0 + 0j
    for _ in range(200):
        v2 = (series * 1.02 - (power / v2).conjugate()) / own
    return 1.02 + 0j, v2


def test_power_flow_method_takes_loads_and_shunts_as_impedances() -> None:
    document = fault_document()
    document["buses"] = [
        {"key": "bus:1", "number": 1, "vn_kv": 110.0, "type": "ref", "v_pu": 1.02},
        {"key": "bus:2", "number": 2, "vn_kv": 110.0, "type": "pq"},
    ]
    document["lines"] = [{"key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1", "r_pu": 0.02,
                          "x_pu": 0.1, "b_pu": 0.04}]
    document["transformers"] = []
    document["generators"] = [{"key": "gen:1-1", "bus": 1, "id": "1", "v_set_pu": 1.02,
                               "mbase_mva": 100.0, "r_source_pu": 0.01, "x_subtransient_pu": 0.2}]
    document["loads"] = [{"key": "load:2-1", "bus": 2, "id": "1", "p_mw": 60.0, "q_mvar": 20.0}]
    document["shunts"] = [{"key": "shunt:2-1", "bus": 2, "id": "1", "g_mw": 3.0, "b_mvar": 15.0}]
    voltages = _two_bus_voltage(document)
    load = complex(60.0, -20.0) / 100.0 / abs(voltages[1]) ** 2 + complex(3.0, 15.0) / 100.0
    matrices = sequence_matrices(document, SEQUENCE, extra={2: load})
    for fault in FAULTS:
        found = _currents(_state(document), fault_type=fault, method="power_flow")
        for number, voltage in enumerate(voltages, start=1):
            expected = fault_ka(document, matrices, fault, number, abs(voltage))
            assert found[f"bus:{number}"] == pytest.approx(expected, rel=1e-6)


def test_a_part_with_no_earth_carries_no_current_to_earth() -> None:
    document = fault_document()
    for line in document["lines"]:
        line["b_pu"] = 0.0
    document["generators"] = [unit for unit in document["generators"] if unit["bus"] == 10]
    document["buses"][3]["type"] = "pq"
    state = _state(document)
    to_earth = _currents(state, transformer_connection="Yy")
    assert to_earth["bus:10"] is not None and to_earth["bus:10"] > 1.0
    assert [to_earth[key] for key in ("bus:25", "bus:31", "bus:7")] == [0.0, 0.0, 0.0]
    # Two phases to earth are then a fault between the two, through both impedances.
    double = _currents(
        state, transformer_connection="Yy", fault_type="double_line_to_ground", x_fault_pu=0.1
    )
    between = _currents(
        state, transformer_connection="Yy", fault_type="line_to_line", x_fault_pu=0.2
    )
    assert double["bus:31"] == pytest.approx(between["bus:31"], rel=1e-9)


def test_islands_buses_out_of_service_and_a_unit_on_a_load_bus() -> None:
    document = fault_document()
    document["buses"] += [
        {"key": "bus:50", "number": 50, "vn_kv": 0.4, "type": "ref"},
        {"key": "bus:51", "number": 51, "vn_kv": 110.0, "type": "pq"},
        {"key": "bus:52", "number": 52, "vn_kv": 110.0, "type": "pq", "in_service": False},
    ]
    document["generators"].append(
        {"key": "gen:50-1", "bus": 50, "id": "1", "p_mw": 0.0, "mbase_mva": 2.0,
         "x_subtransient_pu": 0.15, "op": {"p_max_mw": 2.0}}
    )
    document["buses"][3]["type"] = "pq"
    whole = _currents(_state(fault_document()))
    found = _currents(_state(document))
    # The unit at bus 7 feeds the fault whether or not its bus holds a voltage.
    for key, current in whole.items():
        assert found[key] == pytest.approx(current, rel=1e-9)
    assert found["bus:51"] is None and found["bus:52"] is None
    # Alone on its bus, a power factor of 1: Z1, Z2 and Z0 are 1.1 * j0.15 * (1, 1.25, 0.4).
    rated = 2.0 / (math.sqrt(3) * 0.4)
    assert found["bus:50"] == pytest.approx(3.0 / (0.15 * 2.65) * rated, rel=1e-6)


def test_every_ratio_reaches_the_answer(tmp_path: Any) -> None:
    exchange = make_exchange(tmp_path, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    document = exchange["document"]
    state = _state(document)
    before = copy.deepcopy(state.built.net)
    settings = {"buses": ["bus:14"], "rated_power_factor": 0.9, "transformer_connection": "YNyn"}
    base = _currents(state, **settings)["bus:14"]
    assert base is not None
    for name, ratio in itertools.product(SEQUENCE, (1.1,)):
        if name != "transformer_connection":
            changed = _currents(state, **{**settings, name: SEQUENCE[name] * ratio})["bus:14"]
            assert changed != pytest.approx(base, rel=1e-7), name
    assert set(before.gen.columns) == set(state.built.net.gen.columns)
    assert before.line.equals(state.built.net.line)


def test_refusals(state: Any) -> None:
    with pytest.raises(ElementValidationError, match="bus:99"):
        _answer(state, buses=["bus:99"])
    document = fault_document()
    document["generators"][1]["op"] = None
    with pytest.raises(ElementValidationError, match="gen:10-2.*rated_power_factor"):
        _answer(_state(document))
    for unit in document["generators"]:
        unit["x_subtransient_pu"] = None
    with pytest.raises(ElementValidationError, match="subtransient reactance"):
        _answer(_state(document))
    document = fault_document()
    document["generators"][1]["x_subtransient_pu"] = 0.3
    with pytest.raises(ElementValidationError, match="machine_x0_x1"):
        _answer(_state(document), machine_x0_x1=0.0)


def test_a_power_flow_with_no_solution_is_an_answer() -> None:
    document = fault_document()
    document["loads"] = [{"key": "load:31-1", "bus": 31, "id": "1", "p_mw": 9e3, "q_mvar": 9e3}]
    answer = _answer(_state(document), method="power_flow")
    assert answer["converged"] is False
    assert answer["tables"]["buses"] == []
