"""The pandapower network of a case, and the file of it, held to the case document.

What is right is worked out from the document alone (``tests/_varied.py``), so that neither
pandapower nor TENSA's builder is asked about itself.
"""

from __future__ import annotations

import cmath
import json
import math
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("pandapower")

from tensa.engines.case_doc import CaseDocument, validate_case_document
from tensa.engines.language.plain import EARTH_NOTE, plain_document
from tensa.engines.pandapower.convert import branch_loadings, pflow_result
from tensa.engines.pandapower.network import build_network, follow_the_case
from tensa.engines.pandapower.read import document_from_network, read_pandapower_file
from tensa.engines.pandapower.runtime import pandapower_runtime
from tensa.engines.pandapower.write import network_for_file
from tests._varied import branch_ends, left_over, varied_document

SEEDS = range(14)
#: Per unit: a solution is held to this, against the 1e-8 asked for.
_CLOSE = 1e-9

BUILDS = ["buses", "lines", "transformers", "generators", "loads", "shunts"]


def _solve(net: Any) -> dict[int, complex]:
    import pandapower as pp

    pp.runpp(net, calculate_voltage_angles=True, tolerance_mva=1e-11, numba=False)
    found = net.res_bus
    return {
        int(number): cmath.rect(found.vm_pu[number], math.radians(found.va_degree[number]))
        for number in found.index
    }


class _Session:
    """The pandapower engine with a case, as a worker holds it."""

    def __init__(self, document: CaseDocument) -> None:
        self.runtime = pandapower_runtime()
        self.state = self.runtime.make_state(None, "test", 0)
        self.loaded = self.ask("load_exchange", document=document.model_dump(mode="json", by_alias=True))

    def ask(self, op: str, **args: Any) -> Any:
        return self.runtime.dispatch(self.state, op, args, None, None, None)


def _written(document: CaseDocument, folder: Path) -> tuple[Any, CaseDocument, list[str]]:
    """The file of a case as pandapower opens it, as TENSA reads it, and what was said."""
    import pandapower as pp

    net, notes = network_for_file(document)
    path = folder / "case.json"
    pp.to_json(net, str(path))
    return pp.from_json(str(path)), read_pandapower_file(path), notes


def _by_key(document: CaseDocument, bucket: str) -> dict[str, Any]:
    return {record.key: record for record in getattr(document, bucket)}


def _case(**parts: Any) -> CaseDocument:
    """Two buses at 110 kV joined by a line, with what a test gives besides."""
    base: dict[str, Any] = {
        "tensa_case": 1,
        "name": "two buses",
        "base_mva": 50.0,
        "freq_hz": 50.0,
        "buses": [
            {"key": "bus:1", "number": 1, "vn_kv": 110.0, "type": "ref", "angle_deg": 3.0},
            {"key": "bus:2", "number": 2, "vn_kv": 110.0, "type": "pq"},
        ],
        "lines": [
            {
                "key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1", "r_pu": 0.01, "x_pu": 0.1,
                "b_pu": 0.02, "in_service": True, "rate_a_mva": 60.0,
            }
        ],
        "transformers": [],
        "generators": [
            {"key": "gen:1-1", "bus": 1, "id": "1", "p_mw": 5.0, "v_set_pu": 1.02, "in_service": True}
        ],
        "loads": [{"key": "load:2-1", "bus": 2, "id": "1", "p_mw": 10.0, "q_mvar": 2.0, "in_service": True}],
        "shunts": [],
    }
    return validate_case_document(base | parts)


@pytest.mark.parametrize("seed", SEEDS)
def test_the_solution_is_that_of_the_case(seed: int) -> None:
    document = varied_document(seed)
    built = build_network(document)
    voltages = _solve(built.net)
    assert left_over(document, voltages) < _CLOSE

    result = pflow_result(built)
    base = built.base_mva
    for branch in (*document.lines, *document.transformers):
        flow = result.line_flows[branch.key]
        if not branch.in_service:
            assert flow.p == flow.q == flow.p_to == flow.q_to == 0.0
            continue
        ff, ft, tf, tt = branch_ends(document, branch)
        start, end = voltages[branch.from_bus], voltages[branch.to_bus]
        sent = start * (ff * start + ft * end).conjugate() * base
        arrived = end * (tf * start + tt * end).conjugate() * base
        assert flow.p == pytest.approx(sent.real, abs=1e-7)
        assert flow.q == pytest.approx(sent.imag, abs=1e-7)
        assert flow.p_to == pytest.approx(arrived.real, abs=1e-7)
        assert flow.q_to == pytest.approx(arrived.imag, abs=1e-7)
        if branch.rate_a_mva:
            loading = 100.0 * max(abs(sent), abs(arrived)) / branch.rate_a_mva
            assert flow.loading_pct == pytest.approx(loading, abs=1e-6)
            assert branch_loadings(built.net, built, dc=False)[branch.key] == pytest.approx(loading, abs=1e-6)
    for load in document.loads:
        drawn = result.load_consumption[load.key]
        v = abs(voltages[load.bus])
        z, i, p = load.zip.p if load.zip else (0.0, 0.0, 1.0)
        want = (load.p_mw or 0.0) * (z * v * v + i * v + p) if load.in_service else 0.0
        assert drawn.p == pytest.approx(want, abs=1e-9)
    # What the units of a bus give is what leaves it, where the loads follow the voltage too.
    given = dict.fromkeys(voltages, 0j)
    for flow, ends in ((result.line_flows[b.key], (b.from_bus, b.to_bus)) for b in (*document.lines, *document.transformers)):
        given[ends[0]] += complex(flow.p, flow.q)
        given[ends[1]] += complex(flow.p_to, flow.q_to)
    for load in document.loads:
        given[load.bus] += complex(result.load_consumption[load.key].p, result.load_consumption[load.key].q)
    for shunt in document.shunts:
        if shunt.in_service:
            admittance = complex(shunt.g_mw or 0.0, -(shunt.b_mvar or 0.0))
            given[shunt.bus] += admittance * abs(voltages[shunt.bus]) ** 2
    for unit in document.generators:
        output = result.generator_outputs[unit.key]
        given[unit.bus] -= complex(output.p, output.q)
    live = [bus.number for bus in document.buses if bus.in_service and bus.type != "isolated"]
    assert max(abs(given[number]) for number in live) < 1e-6


@pytest.mark.parametrize("seed", SEEDS)
def test_a_file_solves_as_the_case_and_reads_back_as_it(seed: int, tmp_path: Path) -> None:
    document = varied_document(seed)
    net, back, _notes = _written(document, tmp_path)
    voltages = _solve(net)
    assert left_over(document, voltages) < _CLOSE
    assert left_over(back, voltages) < _CLOSE

    for bucket in BUILDS:
        given, found = _by_key(document, bucket), _by_key(back, bucket)
        assert given.keys() == found.keys()
        for key, record in given.items():
            other = found[key]
            assert other.name == record.name, key
            assert other.in_service == record.in_service, key
            assert getattr(other, "ckt", None) == getattr(record, "ckt", None)
            assert getattr(other, "id", None) == getattr(record, "id", None)
    fields = {
        "buses": ("vn_kv", "type", "v_pu", "angle_deg", "v_max_pu", "v_min_pu", "zone"),
        "lines": ("r_pu", "x_pu"),
        "transformers": ("r_pu", "x_pu", "rate_mva", "vn_from_kv", "vn_to_kv", "tap", "shift_deg"),
        "generators": (
            "p_mw", "q_mvar", "v_set_pu", "q_min_mvar", "q_max_mvar", "mbase_mva", "r_source_pu",
            "x_subtransient_pu",
        ),
        "loads": ("p_mw", "q_mvar"),
        "shunts": ("g_mw", "b_mvar"),
    }
    for bucket, names in fields.items():
        for key, record in _by_key(document, bucket).items():
            other = _by_key(back, bucket)[key]
            for name in names:
                want, got = getattr(record, name), getattr(other, name)
                if isinstance(want, str) or (want is None and bucket == "buses"):
                    assert got == want, (key, name)
                elif want is not None:
                    assert got == pytest.approx(want, rel=1e-9, abs=1e-10), (key, name)
    for branch in (*document.lines, *document.transformers):
        other = {**_by_key(back, "lines"), **_by_key(back, "transformers")}[branch.key]
        assert (other.from_bus, other.to_bus) == (branch.from_bus, branch.to_bus)
        assert other.rate_a_mva == pytest.approx(branch.rate_a_mva or None)
        for want, got in zip(branch_ends(document, branch), branch_ends(back, other), strict=True):
            assert got == pytest.approx(want, rel=1e-9)


def test_loads_that_differ_beside_a_unit_that_gives_more_than_they_take(tmp_path: Path) -> None:
    """The bus takes less than nothing, where no share of it is what follows the voltage."""
    loads = [
        {
            "key": f"load:2-{ident}", "bus": 2, "id": ident, "p_mw": p, "q_mvar": q, "in_service": True,
            "zip": None if split is None else {"p": split, "q": split},
        }
        for ident, p, q, split in (("1", 10.0, 2.0, [0.3, 0.5, 0.2]), ("2", 4.0, 1.0, None))
    ]
    unit = {"key": "gen:2-1", "bus": 2, "id": "1", "p_mw": 11.0, "q_mvar": 2.5, "in_service": True}
    document = _case(loads=loads, generators=[*_case().model_dump(by_alias=True)["generators"], unit])
    built = build_network(document)
    voltages = _solve(built.net)
    assert abs(voltages[2]) != pytest.approx(1.0, abs=1e-3)
    assert left_over(document, voltages) < _CLOSE
    result = pflow_result(built)
    assert result.generator_outputs["gen:2-1"].p == pytest.approx(11.0)
    assert set(result.generator_outputs) == {"gen:1-1", "gen:2-1"}

    # A study that changes the powers has the dependence of the loads follow.
    built.net.load["p_mw"] *= 0.5
    follow_the_case(built, built.net)
    changed = document.model_copy(
        update={"loads": [load.model_copy(update={"p_mw": (load.p_mw or 0.0) / 2.0}) for load in document.loads]}
    )
    assert left_over(changed, _solve(built.net)) < _CLOSE

    net, back, notes = _written(document, tmp_path)
    assert left_over(document, _solve(net)) < _CLOSE
    assert left_over(back, _solve(net)) < _CLOSE
    assert [unit.key for unit in back.generators] == ["gen:1-1", "gen:2-1"]
    assert back.shunts == []
    assert any("cancel at 1 pu" in note for note in notes)
    assert any("follow the voltage each in its own way" in note for note in notes)


def test_an_outage_takes_what_a_branch_has_to_earth_with_it() -> None:
    lines = _case().model_dump(by_alias=True)["lines"]
    second = lines[0] | {"key": "branch:1-2-2", "ckt": "2", "more": {"g2": 0.05, "b1": 0.2}}
    document = _case(lines=[lines[0], second])
    built = build_network(document)
    built.net.line.at[built.branches[1].index, "in_service"] = False
    follow_the_case(built, built.net)
    without = document.model_copy(
        update={"lines": [document.lines[0], document.lines[1].model_copy(update={"in_service": False})]}
    )
    voltages = _solve(built.net)
    assert left_over(without, voltages) < _CLOSE
    assert left_over(document, voltages) > 1e-3


def test_what_a_branch_loses_to_earth_is_no_part_of_a_dc_power_flow() -> None:
    lines = _case().model_dump(by_alias=True)["lines"]
    document = _case(lines=[lines[0] | {"more": {"g2": 0.05}}])
    session = _Session(document)
    flow = session.ask("run_dcpf")["line_flows"]["branch:1-2-1"]
    assert (flow["p"], flow["p_to"]) == (pytest.approx(10.0), pytest.approx(-10.0))
    # The next AC power flow has it again.
    ac = session.ask("run_pflow")["line_flows"]["branch:1-2-1"]
    assert ac["loss"] > 0.05 * 50.0 * 0.9


def test_the_angle_a_reference_holds_is_its_own_where_it_has_one() -> None:
    units = _case().model_dump(by_alias=True)["generators"]
    document = _case(generators=[units[0] | {"angle_set_deg": -12.0}])
    angle = math.degrees(cmath.phase(_solve(build_network(document).net)[1]))
    assert angle == pytest.approx(-12.0)


def test_only_a_unit_that_holds_a_voltage_is_told_of_a_missing_set_point() -> None:
    base = _case().model_dump(by_alias=True)
    free = {"key": "gen:2-1", "bus": 2, "id": "1", "p_mw": 1.0, "in_service": True}
    assert build_network(_case(generators=[*base["generators"], free])).notes == []
    held = [base["buses"][0], base["buses"][1] | {"type": "pv"}]
    notes = build_network(_case(buses=held, generators=[*base["generators"], free])).notes
    assert notes == ["Generator gen:2-1 has no voltage set-point; 1 pu is taken."]


def test_units_of_a_bus_that_disagree_and_a_unit_that_controls_another_bus() -> None:
    base = _case().model_dump(by_alias=True)
    held = [base["buses"][0], base["buses"][1] | {"type": "pv"}]
    units = [
        {"key": f"gen:2-{n}", "bus": 2, "id": str(n), "p_mw": 1.0, "v_set_pu": v, "in_service": True}
        for n, v in ((1, 1.01), (2, 1.03))
    ]
    units[0]["regulated_bus"] = 1
    built = build_network(_case(buses=held, generators=[*base["generators"], *units]))
    assert abs(_solve(built.net)[2]) == pytest.approx(1.01)
    assert len(built.notes) == 2
    assert "controls the voltage of bus 1" in built.notes[0]
    assert "gen:2-2 is set to 1.03 pu" in built.notes[1]


def test_the_plain_view_does_not_count_equal_ends_twice() -> None:
    lines = _case().model_dump(by_alias=True)["lines"]
    document = _case(lines=[lines[0] | {"more": {"b1": 0.03, "b2": 0.03, "g": 0.01}}])
    plain = plain_document(document)
    assert plain.lines[0].b_pu == pytest.approx(0.08)
    assert left_over(document, _solve(build_network(plain).net)) < _CLOSE
    # Its note that a conductance is left out is not true of pandapower.
    assert any(note.startswith(EARTH_NOTE) for note in plain.notes)
    assert _Session(plain).loaded["notes"] == [note for note in plain.notes if not note.startswith(EARTH_NOTE)]


def test_a_bus_without_a_voltage_limit_gets_none_from_its_neighbour() -> None:
    base = _case().model_dump(by_alias=True)
    buses = [base["buses"][0] | {"v_max_pu": 1.05}, base["buses"][1]]
    bus = build_network(_case(buses=buses)).net.bus
    assert bus.max_vm_pu[1] == 1.05
    assert math.isnan(bus.max_vm_pu[2]) and bus.min_vm_pu.isna().all()


def test_a_transformer_is_written_with_its_ratings_and_a_tap_changer() -> None:
    transformer = {
        "key": "branch:1-2-T", "from": 1, "to": 2, "ckt": "T", "name": "Unit 'A'", "r_pu": 0.01,
        "x_pu": 0.12, "rate_mva": 40.0, "vn_from_kv": 115.0, "vn_to_kv": 108.0, "tap": 0.975,
        "in_service": True,
    }
    row = network_for_file(_case(transformers=[transformer]))[0].trafo.iloc[0]
    assert (row.vn_hv_kv, row.vn_lv_kv, row.sn_mva) == (115.0, 108.0, 40.0)
    assert (row.tap_side, row.tap_neutral, row.tap_pos, row.tap_changer_type) == ("hv", 0, 1, "Ratio")
    assert row.tap_step_percent == pytest.approx(-2.5)
    assert row["name"] == "Unit 'A'" and row.tensa_key == "branch:1-2-T"


def test_costs_go_with_the_file(tmp_path: Path) -> None:
    unit = _case().model_dump(by_alias=True)["generators"][0]
    costs = {
        "gen:1-1": {"kind": "polynomial", "coefficients": [0.01, 9.0, 4.0], "startup_usd": 70.0},
        "gen:2-1": {"kind": "piecewise", "points": [[0.0, 0.0], [5.0, 40.0], [9.0, 100.0]]},
        "gen:2-2": {"kind": "piecewise", "points": [[2.0, 50.0], [5.0, 80.0]]},
        "gen:2-3": {"kind": "polynomial", "coefficients": [0.001, 0.0, 1.0, 2.0]},
    }
    units = [
        unit | {"key": key, "bus": int(key[4]), "id": key[6], "op": {"cost": cost}, "in_service": key != "gen:2-2"}
        for key, cost in costs.items()
    ]
    _net, back, notes = _written(_case(generators=units), tmp_path)
    found = {unit.key: unit.op.cost for unit in back.generators if unit.op is not None}
    assert found["gen:1-1"].coefficients == [0.01, 9.0, 4.0]
    assert found["gen:2-1"].points == [[0.0, 0.0], [5.0, 40.0], [9.0, 100.0]]
    assert found["gen:2-2"].points == [[2.0, 20.0], [5.0, 50.0]]
    assert "gen:2-3" not in found
    assert any("gen:2-3 is a curve pandapower cannot hold" in note for note in notes)
    assert any("piecewise cost of gen:2-2 pandapower holds the slopes" in note for note in notes)
    assert any("starting and stopping generators costs: gen:1-1" in note for note in notes)


def test_a_battery_that_holds_no_voltage_is_a_storage(tmp_path: Path) -> None:
    unit = {
        "key": "gen:2-B", "bus": 2, "id": "B", "p_mw": 3.0, "q_mvar": 0.5, "in_service": True,
        "q_min_mvar": -2.0, "q_max_mvar": 4.0,
        "op": {"p_min_mw": -6.0, "p_max_mw": 8.0, "cost": {"kind": "polynomial", "coefficients": [5.0, 0.0]}},
    }
    battery = {
        "key": "esd1:2-1", "kind": "ESD1", "refs": {"gen": "gen:2-B"}, "in_service": True,
        "params": {"En": 20.0, "SOCinit": 0.4, "SOCmin": 0.1, "pqflag": 1},
    }
    base = _case().model_dump(by_alias=True)
    document = _case(generators=[*base["generators"], unit], devices=[battery])
    net, back, notes = _written(document, tmp_path)
    row = net.storage.iloc[0]
    assert (row.p_mw, row.q_mvar, row.min_p_mw, row.max_p_mw) == (-3.0, -0.5, -8.0, 6.0)
    assert (row.max_e_mwh, row.soc_percent, row.min_e_mwh) == (20.0, pytest.approx(40.0), 2.0)
    assert net.sgen.empty
    assert left_over(document, _solve(net)) < _CLOSE
    found = _by_key(back, "generators")["gen:2-B"]
    assert (found.p_mw, found.q_min_mvar, found.q_max_mvar) == (3.0, -2.0, 4.0)
    assert (found.op.p_min_mw, found.op.p_max_mw, found.op.cost.coefficients) == (-6.0, 8.0, [5.0, 0.0])
    assert any("gen:2-B are storages" in note for note in notes)


def test_a_switched_shunt_keeps_its_steps(tmp_path: Path) -> None:
    """The blocks of ANDES's ShuntSw: 4 MVAr fixed, two steps of 6 and one of 10 at 1 pu."""
    device = {
        "key": "shunt:2-1", "kind": "ShuntSw", "refs": {"bus": "bus:2"}, "in_service": True,
        "params": {"b": 0.04, "g": 0.0, "bs": [0.06, 0.1], "gs": [0.0, 0.0], "ns": [2, 1], "Sn": 100.0, "Vn": 110.0},
    }
    plain = plain_document(_case(devices=[device]), blocks={"shunt:2-1": (0.0, 16.0)})
    net, back, notes = _written(plain, tmp_path)
    row = net.shunt.iloc[0]
    assert (row.step, row.max_step, bool(row.step_dependency_table)) == (2, 3, True)
    assert net.shunt_characteristic_table.q_mvar.tolist() == pytest.approx([-4.0, -10.0, -16.0, -26.0])
    assert left_over(plain, _solve(net)) < _CLOSE
    assert _by_key(back, "shunts")["shunt:2-1"].b_mvar == pytest.approx(16.0)
    assert any("shunt:2-1 have their steps" in note for note in notes)
    assert not any("devices of the case: ShuntSw" in note for note in notes)


def test_what_a_file_does_not_hold_is_said(tmp_path: Path) -> None:
    base = _case().model_dump(by_alias=True)
    document = _case(
        lines=[base["lines"][0] | {"rate_b_mva": 70.0, "angle_max_deg": 30.0}],
        buses=[base["buses"][0] | {"area": 4}, base["buses"][1]],
        dynamics=[{"key": "d", "unit": "gen:1-1", "role": "machine", "model": "GENCLS"}],
        devices=[{"key": "area:4", "kind": "Area", "name": "West", "refs": {}, "params": {}, "in_service": True}],
        ext={"another": {"x": 1}},
    )
    _net, notes = network_for_file(document)
    said = "\n".join(notes)
    for part in (
        "the areas of buses: bus:1",
        "the emergency ratings of branches (rates B and C): branch:1-2-1",
        "the limits of the angle across branches: branch:1-2-1",
        "these devices of the case: Area (1)",
        "no dynamic models; those of the case are not in it: GENCLS (1)",
        "keeps from another program (another)",
    ):
        assert part in said
    # The handler of the engine hands the same on, and leaves the session's network alone.
    session = _Session(document)
    assert session.ask("export_case", path=str(tmp_path / "out.json"))["notes"] == notes
    assert session.state.built.net.line["name"].tolist() == ["branch:1-2-1"]
    assert json.loads((tmp_path / "out.json").read_text())["_class"] == "pandapowerNet"


def test_an_element_moved_in_pandapower_gets_a_key_of_its_own(tmp_path: Path) -> None:
    import pandapower as pp

    document = _case()
    net, _notes = network_for_file(document)
    net.load.at[0, "bus"] = 1
    pp.create_load(net, 2, p_mw=1.0, q_mvar=0.0)
    copied = net.gen if len(net.gen) else net.ext_grid
    assert copied.tensa_key.tolist() == ["gen:1-1"]
    back = document_from_network(net, "moved")
    assert [(load.key, load.bus) for load in back.loads] == [("load:1-1", 1), ("load:2-2", 2)]


def test_columns_of_a_pandapower_network_go_back_into_its_file(tmp_path: Path) -> None:
    import pandapower as pp

    net = pp.create_empty_network(sn_mva=10.0)
    for name in ("a", "b", "c"):
        pp.create_bus(net, vn_kv=20.0, name=name)
    pp.create_ext_grid(net, 0)
    pp.create_line(net, 0, 1, length_km=3.5, std_type="NAYY 4x150 SE", name="cable")
    pp.create_line(net, 1, 2, length_km=2.0, std_type="NAYY 4x150 SE")
    net.line["note"] = ["old", "new"]
    pp.create_storage(net, 2, p_mw=0.1, max_e_mwh=2.0, soc_percent=55.0)
    pp.create_load(net, 2, p_mw=0.3, q_mvar=0.1)
    want = _solve(net)
    document = document_from_network(net, "cables")
    again, back, _notes = _written(document, tmp_path)
    assert again.line.length_km.tolist() == [3.5, 2.0]
    assert again.line.r_ohm_per_km.tolist() == pytest.approx(net.line.r_ohm_per_km.tolist())
    assert again.line.std_type.tolist() == net.line.std_type.tolist()
    assert again.line.note.tolist() == ["old", "new"]
    assert (again.storage.max_e_mwh[0], again.storage.soc_percent[0]) == (2.0, 55.0)
    for number, voltage in _solve(again).items():
        assert voltage == pytest.approx(want[number], abs=1e-9)
    assert [unit.p_mw for unit in back.generators][1] == pytest.approx(-0.1)
