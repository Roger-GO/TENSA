"""Tests of VeraGrid's unbalanced short-circuit study."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.routines import compare_answers, run_routine
from tests._engines import need
from tests._exchange import document_exchange, loaded_state, make_exchange
from tests._unbalanced import SEQUENCE, fault_document, fault_ka, sequence_matrices

need("veragrid")

FAULTS = ("line_to_ground", "line_to_line", "double_line_to_ground")


def _answer(state: Any, engine: str = "veragrid", **options: Any) -> dict[str, Any]:
    return run_routine(
        engine, state, {"routine": "unbalanced_fault", "options": {**SEQUENCE, **options}}
    )


def _currents(state: Any, **options: Any) -> dict[str, float | None]:
    answer = _answer(state, **options)
    assert answer["converged"], answer["status"]
    return {row["key"]: row["ik_ka"] for row in answer["tables"]["buses"]}


@pytest.fixture(scope="module")
def exchange(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    return document_exchange(tmp_path_factory.mktemp("faults"), fault_document())


@pytest.fixture(scope="module")
def state(exchange: dict[str, Any]) -> Any:
    return loaded_state("veragrid", exchange)


@pytest.fixture(scope="module")
def voltages(state: Any) -> dict[int, float]:
    from tensa.engines.veragrid.runtime import veragrid_runtime

    answer = veragrid_runtime().dispatch(
        state, "run_pflow", {"tolerance": 1e-10}, None, None, None
    )
    return {int(key.split(":")[1]): value for key, value in answer["bus_voltages"].items()}


@pytest.mark.parametrize("fault", FAULTS)
@pytest.mark.parametrize("connection", ["YNyn", "Dyn", "YNd"])
def test_currents_are_those_of_an_independent_solution(
    state: Any, voltages: dict[int, float], fault: str, connection: str
) -> None:
    document = fault_document()
    options = {**SEQUENCE, "transformer_connection": connection}
    matrices = sequence_matrices(document, options)
    found = _currents(
        state, fault_type=fault, transformer_connection=connection, r_fault_pu=0.02, x_fault_pu=0.05
    )
    assert list(found) == [bus["key"] for bus in document["buses"]]
    for bus in document["buses"]:
        number = bus["number"]
        expected = fault_ka(
            document, matrices, fault, number, voltages[number], complex(0.02, 0.05)
        )
        # Both are direct solutions on the same voltages before the fault.
        assert found[bus["key"]] == pytest.approx(expected, rel=1e-7), bus["key"]


@pytest.mark.parametrize("engine", ["veragrid", "pandapower"])
@pytest.mark.parametrize("fault", FAULTS)
def test_a_phase_shifter_in_a_loop_turns_two_sequences_and_not_the_zero_one(
    tmp_path: Path, fault: str, engine: str
) -> None:
    from tensa.engines.veragrid.runtime import veragrid_runtime

    document = fault_document()
    document["transformers"].append({
        "key": "branch:25-31-9", "from": 25, "to": 31, "ckt": "9", "r_pu": 0.004, "x_pu": 0.08,
        "rate_mva": 100.0, "tap": 1.0, "shift_deg": 20.0,
    })
    options = {**SEQUENCE, "transformer_connection": "YNyn"}
    matrices = sequence_matrices(document, options)
    case = document_exchange(tmp_path, document)
    held = loaded_state("veragrid", case)
    before = veragrid_runtime().dispatch(held, "run_pflow", {"tolerance": 1e-10}, None, None, None)["bus_voltages"]
    asked = {"fault_type": fault, "transformer_connection": "YNyn"}
    if engine == "pandapower":
        answer = _answer(loaded_state(engine, case), engine, method="power_flow", **asked)
        found = {row["key"]: row["ik_ka"] for row in answer["tables"]["buses"]}
    else:
        found = _currents(held, **asked)
    for bus in document["buses"]:
        expected = fault_ka(document, matrices, fault, bus["number"], before[bus["key"]])
        assert found[bus["key"]] == pytest.approx(expected, rel=1e-7), bus["key"]


def test_line_to_ground_by_hand(tmp_path: Path) -> None:
    document = fault_document()
    document["buses"] = [{**bus, "type": kind, "v_pu": 1.0} for bus, kind in
                         zip(document["buses"][1:3], ("ref", "pq"), strict=True)]
    document["lines"] = [{**document["lines"][0], "r_pu": 0.0, "b_pu": 0.0}]
    document["transformers"] = []
    document["generators"] = [
        {"key": "gen:25-1", "bus": 25, "id": "1", "p_mw": 0.0, "q_mvar": 0.0, "v_set_pu": 1.0,
         "mbase_mva": 50.0, "x_subtransient_pu": 0.1}
    ]
    found = _currents(loaded_state("veragrid", document_exchange(tmp_path, document)))
    # On 100 MVA the machine is j0.2, j0.25 and j0.08; the line is j0.1, j0.1 and j0.3. With
    # nothing flowing before the fault the voltage is 1: I = 3 / (0.3 + 0.35 + 0.38).
    assert found["bus:31"] == pytest.approx(3 / 1.03 * 100 / (math.sqrt(3) * 110), rel=1e-7)


@pytest.mark.parametrize("fault", FAULTS)
def test_pandapower_gives_the_same_on_the_same_voltages(
    state: Any, exchange: dict[str, Any], fault: str
) -> None:
    pytest.importorskip("pandapower")
    options = {"fault_type": fault, "r_fault_pu": 0.01}
    mine = _answer(state, **options)
    other = _answer(
        loaded_state("pandapower", exchange), "pandapower", method="power_flow", **options
    )
    # The case has neither load nor shunt, the one thing the two model differently.
    compared = compare_answers(mine, other)
    assert compared["only"] == {"reference": [], "other": []}
    assert compared["disagreements"] == []
    (current,) = compared["quantities"]
    assert current["compared"] == 4
    assert abs(current["largest"]) < 1e-5 * min(
        row["ik_ka"] for row in mine["tables"]["buses"]
    )


def test_a_part_with_no_earth_carries_no_current_to_earth(tmp_path: Path) -> None:
    document = fault_document()
    for line in document["lines"]:
        line["b_pu"] = 0.0
    document["generators"] = [unit for unit in document["generators"] if unit["bus"] == 10]
    document["buses"][3]["type"] = "pq"
    state = loaded_state("veragrid", document_exchange(tmp_path, document))
    to_earth = _currents(state, transformer_connection="Yy")
    assert to_earth["bus:10"] is not None and to_earth["bus:10"] > 1.0
    assert [to_earth[key] for key in ("bus:25", "bus:31", "bus:7")] == [0.0, 0.0, 0.0]
    double = _currents(
        state, transformer_connection="Yy", fault_type="double_line_to_ground", x_fault_pu=0.1
    )
    between = _currents(
        state, transformer_connection="Yy", fault_type="line_to_line", x_fault_pu=0.2
    )
    assert double["bus:31"] == pytest.approx(between["bus:31"], rel=1e-7)


def test_islands_and_buses_without_a_source(tmp_path: Path) -> None:
    document = fault_document()
    document["buses"] += [
        {"key": "bus:50", "number": 50, "vn_kv": 0.4, "type": "ref", "v_pu": 1.02},
        {"key": "bus:51", "number": 51, "vn_kv": 110.0, "type": "pq"},
    ]
    document["generators"].append(
        {"key": "gen:50-1", "bus": 50, "id": "1", "p_mw": 0.0, "q_mvar": 0.0, "v_set_pu": 1.02,
         "mbase_mva": 2.0, "x_subtransient_pu": 0.15}
    )
    found = _currents(loaded_state("veragrid", document_exchange(tmp_path, document)))
    rated = 2.0 / (math.sqrt(3) * 0.4)
    # Alone on its bus: Z1, Z2 and Z0 are j0.15 * (1, 1.25, 0.4) on its own rating.
    assert found["bus:50"] == pytest.approx(3.0 * 1.02 / (0.15 * 2.65) * rated, rel=1e-6)
    assert found["bus:51"] is None
    whole = _currents(loaded_state("veragrid", document_exchange(tmp_path / "w", fault_document())))
    for key, current in whole.items():
        assert found[key] == pytest.approx(current, rel=1e-9)


def test_ieee14_against_the_independent_solution(tmp_path: Path) -> None:
    exchange = make_exchange(tmp_path, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    document = exchange["document"]
    state = loaded_state("veragrid", exchange)
    options = {**SEQUENCE, "transformer_connection": "YNd"}
    held = dict(state.keys.branches)
    found = _currents(state, transformer_connection="YNd", fault_type="double_line_to_ground")
    assert state.keys.branches == held
    from tensa.engines.veragrid.runtime import veragrid_runtime

    flow = veragrid_runtime().dispatch(state, "run_pflow", {"tolerance": 1e-10}, None, None, None)
    place, (y1, y2, y0) = sequence_matrices(document, options)
    for shunt in document["shunts"]:
        # VeraGrid has the shunts in the positive sequence alone.
        y1[place[shunt["bus"]], place[shunt["bus"]]] += (
            complex(shunt["g_mw"] or 0.0, shunt["b_mvar"] or 0.0) / document["base_mva"]
        )
    for bus in document["buses"]:
        expected = fault_ka(
            document, (place, [y1, y2, y0]), "double_line_to_ground", bus["number"],
            flow["bus_voltages"][bus["key"]],
        )
        assert found[bus["key"]] == pytest.approx(expected, rel=1e-6), bus["key"]


def test_refusals(state: Any, tmp_path: Path) -> None:
    with pytest.raises(ElementValidationError, match="bus:99"):
        _answer(state, buses=["bus:99"])
    document = fault_document()
    for unit in document["generators"]:
        unit["x_subtransient_pu"] = None
    with pytest.raises(ElementValidationError, match="no generator in service has a subtransient"):
        _answer(loaded_state("veragrid", document_exchange(tmp_path, document)))
    with pytest.raises(ElementValidationError, match="machine_x0_x1"):
        _answer(state, machine_x0_x1=0.0)


@pytest.mark.parametrize("fault", FAULTS)
@pytest.mark.parametrize("connection", ["YNyn", "YNd"])
def test_a_unit_without_a_reactance_feeds_no_fault(
    tmp_path: Path, voltages: dict[int, float], fault: str, connection: str
) -> None:
    """A converter, or a machine the case has no data of: the current is that of the others.

    With it the one machine of its side gone, the delta of a YNd leaves that side unearthed.
    """
    document = fault_document()
    document["generators"][2]["x_subtransient_pu"] = None
    state = loaded_state("veragrid", document_exchange(tmp_path, document))
    options = {"fault_type": fault, "transformer_connection": connection}
    answer = _answer(state, **options)
    assert any("no fault current: gen:7-1." in note for note in answer["notes"])
    others = fault_document()
    del others["generators"][2]
    matrices = sequence_matrices(others, {**SEQUENCE, **options})
    for row in answer["tables"]["buses"]:
        number = int(row["key"].split(":")[1])
        expected = fault_ka(others, matrices, fault, number, voltages[number])
        assert row["ik_ka"] == pytest.approx(expected, rel=1e-6), row["key"]


def test_a_power_flow_with_no_solution_is_an_answer(tmp_path: Path) -> None:
    document = fault_document()
    document["loads"] = [{"key": "load:31-1", "bus": 31, "id": "1", "p_mw": 9e3, "q_mvar": 9e3}]
    answer = _answer(loaded_state("veragrid", document_exchange(tmp_path, document)))
    assert answer["converged"] is False
    assert "power flow before the fault" in answer["status"]
