"""Buses a closed jumper joins are one bus: a system with one of them split in two behaves as before."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import CaseDocument, validate_case_document
from tensa.engines.joined import join
from tensa.engines.registry import load_runtime
from tests._alike import options_for
from tests._exchange import loaded_state, make_exchange
from tests._whole import whole_system

NEW = 990


def split(document: CaseDocument, bus: str) -> CaseDocument:
    """``document`` with a second bus beside ``bus``, a jumper between them, and every other
    element of ``bus`` moved to the new one."""
    data = document.model_dump(mode="json", by_alias=True)
    record = next(row for row in data["buses"] if row["key"] == bus)
    number = record["number"]
    data["buses"].append({**record, "key": f"bus:{NEW}", "number": NEW, "name": None})
    turn = 0
    moved = set()
    for group, ends in (("lines", ("from", "to")), ("transformers", ("from", "to")),
                        ("generators", ("bus",)), ("loads", ("bus",)), ("shunts", ("bus",))):  # fmt: skip
        for row in data[group]:
            for end in ends:
                if row[end] == number:
                    turn += 1
                    if turn % 2:
                        row[end] = NEW
                        moved.add(row["key"])
    for device in data["devices"]:
        if device["refs"].get("gen") in moved and device["refs"].get("bus") == bus:
            device["refs"]["bus"] = f"bus:{NEW}"
    data["devices"].append(
        {"key": "jumper:1", "kind": "Jumper", "refs": {"bus1": bus, "bus2": f"bus:{NEW}"}}
    )
    assert moved
    return validate_case_document(data)


def _ask(document: CaseDocument, op: str, args: dict[str, Any]) -> dict[str, Any]:
    state = loaded_state("veragrid", {"document": document.model_dump(mode="json", by_alias=True)})
    answer: dict[str, Any] = load_runtime("veragrid").dispatch(state, op, args, None, None, None)
    return answer


@pytest.mark.parametrize("seed", range(12))
def test_a_split_bus_joined_again_is_the_case_it_was(seed: int) -> None:
    document = whole_system(seed)
    for bus in document.buses:
        if not bus.in_service:
            continue
        try:
            apart = split(document, bus.key)
        except AssertionError:
            continue  # nothing is at this bus
        merged, joined = join(apart)
        assert joined is not None
        assert joined.members(bus.key) == [bus.key, f"bus:{NEW}"]
        assert merged.model_dump() == document.model_dump()


def _numbers(row: dict[str, Any]) -> dict[str, float]:
    return {k: v for k, v in row.items() if isinstance(v, int | float) and not isinstance(v, bool)}


@pytest.mark.parametrize(
    "routine",
    ["se", "contingency", "cpf", "unbalanced_fault", "pflow_3ph", "pflow_series", "opf_series",
     "nodal_capacity", "sigma", "protection", "tap_control", "harmonics"],
)  # fmt: skip
def test_a_study_answers_for_both_buses_what_it_did_for_one(routine: str) -> None:
    whole = whole_system(3)
    bus = "bus:20"
    options = options_for(whole, routine)
    asked = {"routine": routine, "options": options}
    before = _ask(whole, "run_routine", asked)
    after = _ask(split(whole, bus), "run_routine", asked)
    assert after["status"] == before["status"]
    for name, rows in before["tables"].items():
        found = after["tables"][name]
        kept = [row for row in found if row.get("key") != f"bus:{NEW}"]
        assert len(kept) == len(rows)
        for row, other in zip(rows, kept, strict=True):
            assert _numbers(row) == pytest.approx(_numbers(other), rel=1e-6, abs=1e-7), (name, row)
        twice = [_numbers(row) for row in found if row.get("key") == f"bus:{NEW}"]
        if name not in ("measurements", "violations"):
            assert twice == [_numbers(row) for row in found if row.get("key") == bus]
    for name, curve in before["curves"].items():
        lines = after["curves"][name]["lines"]
        for key, line in curve["lines"].items():
            # A bus out of service has no values.
            assert [v is None for v in lines[key]] == [v is None for v in line]
            assert [v or 0.0 for v in lines[key]] == pytest.approx([v or 0.0 for v in line], rel=1e-6, abs=1e-7)
            element, bar, phase = key.partition("|")
            if element == bus:
                assert lines[f"bus:{NEW}{bar}{phase}"] == lines[key]


def test_a_power_flow_has_both_buses_and_what_the_jumper_carries() -> None:
    whole = whole_system(3)
    apart = split(whole, "bus:20")
    before, after = _ask(whole, "run_pflow", {}), _ask(apart, "run_pflow", {})
    assert after["bus_voltages"].pop(f"bus:{NEW}") == after["bus_voltages"]["bus:20"]
    assert after["bus_voltages"] == pytest.approx(before["bus_voltages"], abs=1e-9)
    assert after["keys"]["bus"][f"bus:{NEW}"] == f"bus:{NEW}"
    # The ends and the buses are those of the case.
    ends = {row.key: (str(row.from_bus), str(row.to_bus)) for row in (*apart.lines, *apart.transformers)}
    assert {k: (v["from_idx"], v["to_idx"]) for k, v in after["line_flows"].items()} == ends
    assert {k: v["bus"] for k, v in after["load_consumption"].items()} == {
        load.key: load.bus for load in apart.loads
    }
    # What comes to the first bus over its branches and units goes on through the jumper.
    left = 0.0
    for key, flow in after["line_flows"].items():
        left -= flow["p"] * (ends[key][0] == "20") + flow["p_to"] * (ends[key][1] == "20")
    left += sum(row["p"] for row in after["generator_outputs"].values() if row["bus"] == 20)
    left -= sum(row["p"] for row in after["load_consumption"].values() if row["bus"] == 20)
    volts = after["bus_voltages"]["bus:20"]
    left -= sum((s.g_mw or 0.0) * volts**2 for s in apart.shunts if s.bus == 20 and s.in_service)
    said = next(note for note in after["notes"] if note.startswith("jumper:1 carries "))
    assert float(said.split()[2]) == pytest.approx(left, abs=1e-3)
    assert said.endswith(f"from bus:20 to bus:{NEW}.")


def test_the_jumper_of_the_ieee_14_case_joins_its_buses_as_in_andes(tmp_path: Path) -> None:
    from tensa.core.wrapper import Wrapper

    exchange = make_exchange(tmp_path, "ieee14/ieee14_jumper.xlsx")
    document = validate_case_document(exchange["document"])
    wrapper = Wrapper(workspace=tmp_path)
    wrapper.load_document(document)
    reference = wrapper.run_pflow()
    answer = _ask(document, "run_pflow", {})
    for key, value in answer["bus_voltages"].items():
        assert value == pytest.approx(reference.bus_voltages[int(key[4:])], abs=1e-6)
    assert answer["bus_voltages"]["bus:9"] == pytest.approx(1.0203, abs=5e-5)
    assert answer["bus_voltages"]["bus:10"] == answer["bus_voltages"]["bus:9"]
    assert not any("only an engine that has them" in note for note in answer["notes"])


def test_a_request_names_either_bus() -> None:
    document = split(whole_system(3), "bus:20")
    for asked in ([f"bus:{NEW}"], ["bus:20"], ["bus:20", f"bus:{NEW}"]):
        rows = _ask(document, "run_short_circuit", {"buses": asked})["buses"]
        assert [row["key"] for row in rows] == asked
    fault = {"kind": "bus_fault", "bus": f"bus:{NEW}", "t_on": 0.05, "t_clear": 0.1, "r_pu": 0.0, "x_pu": 0.05}
    answer = _ask(document, "run_tds", {"t_end": 0.08, "step": 0.01, "disturbances": [fault]})
    series = {row["name"]: row["values"] for row in answer["traces"]["variables"]}
    assert series[f"voltage|bus:{NEW}"] == series["voltage|bus:20"]
    assert series["voltage|bus:20"][-1] < 0.5


def test_a_matrix_has_a_column_for_each_bus_or_says_which_are_one() -> None:
    whole = whole_system(3)
    document = split(whole, "bus:20")
    before = _ask(whole, "network_matrix", {"kind": "ptdf"})
    after = _ask(document, "network_matrix", {"kind": "ptdf"})
    place = {col["key"]: i for i, col in enumerate(after["cols"])}
    old = {col["key"]: i for i, col in enumerate(before["cols"])}
    assert after["n_cols"] == before["n_cols"] + 1 == len(after["cols"])
    for row, was in zip(after["values"], before["values"], strict=True):
        assert row[place[f"bus:{NEW}"]] == row[place["bus:20"]]
        assert [row[place[key]] for key in old] == pytest.approx(was, abs=1e-9, nan_ok=True)
    nodal = _ask(document, "network_matrix", {"kind": "ybus"})
    assert nodal["n_cols"] == before["n_cols"]
    assert any(f"bus:20 stands for bus:{NEW}" in note for note in nodal["notes"])


def test_the_structure_counts_the_buses_of_the_case() -> None:
    whole = whole_system(3)
    document = split(whole, "bus:20")
    rows = {row["key"]: row for row in _ask(document, "run_routine", {"routine": "topology"})["tables"]["buses"]}
    before = {row["key"]: row for row in _ask(whole, "run_routine", {"routine": "topology"})["tables"]["buses"]}
    one, two = rows["bus:20"], rows[f"bus:{NEW}"]
    assert one["branches"] + two["branches"] == before["bus:20"]["branches"]
    assert one["distance"] == two["distance"] == before["bus:20"]["distance"]


def test_measurements_at_joined_buses_are_taken_together() -> None:
    _merged, joined = join(split(whole_system(3), "bus:20"))
    assert joined is not None
    other = f"bus:{NEW}"

    def row(quantity: str, key: str, value: float, sigma: float) -> dict[str, Any]:
        return {"type": quantity, "key": key, "value": value, "sigma": sigma}

    rows, notes = joined.measured([
        row("v", "bus:20", 1.00, 0.01), row("v", other, 1.03, 0.02), row("v", "bus:30", 0.99, 0.01),
        row("p_inj", "bus:20", 10.0, 3.0), row("p_inj", other, -4.0, 4.0),
        row("q_inj", other, 7.0, 1.0),
    ])  # fmt: skip
    found = {(r["type"], r["key"]): (r["value"], r["sigma"]) for r in rows}
    # Weights of 10000 and 2500.
    assert found["v", "bus:20"] == pytest.approx((1.006, 12500**-0.5))
    assert found["p_inj", "bus:20"] == pytest.approx((6.0, 5.0))
    assert found["v", "bus:30"] == (0.99, 0.01)
    assert len(found) == 3
    assert any(f"not measured: q_inj of {other}" in note for note in notes)


def _pair(**more: Any) -> dict[str, Any]:
    return {
        "tensa_case": 1, "name": "pair", "base_mva": 100.0, "freq_hz": 50.0,
        "buses": [
            {"key": "bus:1", "number": 1, "vn_kv": 110.0, "type": "ref", "v_pu": 1.0, "v_max_pu": 1.1},
            {"key": "bus:2", "number": 2, "vn_kv": 110.0, "type": "pq", "v_pu": 1.0, "v_max_pu": 1.05,
             "area": 2, **more},
        ],
        "lines": [{"key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1", "r_pu": 0.0, "x_pu": 0.1}],
        "generators": [
            {"key": "gen:1-1", "bus": 1, "id": "1", "p_mw": 0.0, "q_mvar": 0.0, "v_set_pu": 1.0},
            {"key": "gen:2-1", "bus": 2, "id": "1", "p_mw": 5.0, "q_mvar": 2.0, "v_set_pu": 1.04},
        ],
        "loads": [{"key": "load:2-1", "bus": 2, "id": "1", "p_mw": 30.0, "q_mvar": 10.0}],
        "devices": [{"key": "jumper:1", "kind": "Jumper", "refs": {"bus1": "bus:1", "bus2": "bus:2"}}],
    }  # fmt: skip


def test_two_buses_as_one_by_hand() -> None:
    document = validate_case_document(_pair())
    merged, joined = join(document)
    assert joined is not None
    (bus,) = merged.buses
    assert (bus.key, bus.type, bus.v_max_pu) == ("bus:1", "ref", 1.05)
    # One id is used once on a bus, and a unit of a bus that holds no voltage goes on holding none.
    assert [unit.id for unit in merged.generators] == ["1", "2"]
    assert [unit.v_set_pu for unit in merged.generators] == [1.0, None]
    assert any("several areas" in note for note in joined.notes)
    answer = _ask(document, "run_pflow", {})
    assert answer["generator_outputs"]["gen:2-1"]["q"] == pytest.approx(2.0)
    assert answer["generator_outputs"]["gen:1-1"]["p"] == pytest.approx(25.0)
    # The branch beside the jumper has no voltage across it.
    assert answer["line_flows"]["branch:1-2-1"]["p"] == pytest.approx(0.0, abs=1e-9)
    assert "jumper:1 carries 25 MW and 8 MVAr from bus:1 to bus:2." in answer["notes"]


def test_what_a_jumper_does_not_join() -> None:
    with pytest.raises(ElementValidationError, match="base voltages are 20, 110 kV"):
        join(validate_case_document(_pair(vn_kv=20.0)))
    for change in ({"in_service": False}, {"type": "isolated"}):
        assert join(validate_case_document(_pair(**change)))[1] is None
    data = _pair()
    data["devices"][0]["in_service"] = False
    assert join(validate_case_document(data))[1] is None
    # Two jumpers beside each other: nothing says how they share.
    data = _pair()
    data["devices"].append({**data["devices"][0], "key": "jumper:2"})
    notes = _ask(validate_case_document(data), "run_pflow", {})["notes"]
    assert any(note.startswith("What these jumpers carry is not known: jumper:1, jumper:2") for note in notes)


def test_a_jumper_is_a_switch_in_the_file_of_veragrid() -> None:
    """The file keeps both buses, and what is read back from it is one bus where the switch is
    closed and two where it is open."""
    pytest.importorskip("VeraGridEngine")
    from tensa.engines.veragrid.grid import build_grid
    from tensa.engines.veragrid.read import document_from_grid

    for closed in (True, False):
        data = _pair()
        data["devices"][0]["in_service"] = closed
        grid = build_grid({"document": data}, for_file=True)[0]
        (switch,) = grid.switch_devices
        assert (switch.bus_from.code, switch.bus_to.code, switch.active) == ("1", "2", closed)
        assert len(document_from_grid(grid, "pair").buses) == (1 if closed else 2)
