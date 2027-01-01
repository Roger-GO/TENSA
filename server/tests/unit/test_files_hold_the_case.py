"""What a RAW and a MATPOWER file have of a case beside its power flow, and what is said of the
rest. That the files solve as the case is in ``integration/test_exports_reopen.py``."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import CaseLoadError
from tensa.core.examples import _andes_cases_dir
from tensa.engines.case_doc import CaseDocument, validate_case_document
from tensa.engines.case_facts import read_case_facts
from tensa.engines.doc_matpower import write_matpower_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.language.held import open_case
from tensa.engines.language.psse import write_records
from tensa.engines.language.saved import save_workbook
from tensa.engines.left_out import dynamic_kinds
from tensa.engines.open_file import read_case_file


def _case(**parts: Any) -> CaseDocument:
    """Two buses, a line, a unit and a load, with ``parts`` in place of what they name."""
    whole: dict[str, Any] = {
        "tensa_case": 1,
        "name": "small",
        "base_mva": 50.0,
        "freq_hz": 50.0,
        "buses": [
            {"key": "bus:1", "number": 1, "name": "North", "vn_kv": 110.0, "type": "ref", "area": 3, "zone": 7},
            {"key": "bus:2", "number": 2, "name": "South", "vn_kv": 110.0, "type": "pq", "area": 4, "zone": 8},
        ],
        "lines": [{"key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1", "r_pu": 0.01, "x_pu": 0.1}],
        "generators": [{"key": "gen:1-1", "bus": 1, "id": "1", "p_mw": 10.0, "v_set_pu": 1.01}],
        "loads": [{"key": "load:2-1", "bus": 2, "id": "1", "p_mw": 12.0, "q_mvar": 4.0}],
    }
    return validate_case_document(whole | parts)


def _section(path: Path, name: str) -> list[list[str]]:
    """The records of one section of a RAW file, each as its fields."""
    lines = path.read_text(encoding="utf-8").splitlines()
    start = next(at for at, line in enumerate(lines) if f"BEGIN {name} DATA" in line)
    end = next(at for at, line in enumerate(lines) if at > start and line.startswith("0 /"))
    return [[field.strip() for field in line.split(",")] for line in lines[start + 1 : end]]


def _written(document: CaseDocument, folder: Path) -> tuple[Path, list[str]]:
    path = folder / "case.raw"
    return path, write_raw_document(document, path)


def test_the_areas_have_their_names_and_their_swing_bus(tmp_path: Path) -> None:
    document = _case(
        devices=[
            {"key": "area:4", "kind": "Area", "name": "South side"},
            {"key": "area:3", "kind": "Area", "name": "North side"},
            {"key": "area:west", "kind": "Area", "name": "West"},
        ]
    )
    document.buses[0].area_slack = True
    path, notes = _written(document, tmp_path)
    assert _section(path, "AREA") == [
        ["3", "1", "0.0", "0.0", "'North side'"], ["4", "0", "0.0", "0.0", "'South side'"],
    ]
    assert any("area:west" in note for note in notes)
    read = read_case_file(path).held.document
    assert {device.key: device.name for device in read.devices if device.kind == "Area"} == {
        "area:3": "North side", "area:4": "South side",
    }
    assert [bus.area_slack for bus in read.buses] == [True, None]


def test_owners_and_the_area_of_a_load(tmp_path: Path) -> None:
    document = _case()
    document.buses[0].owner = 5
    document.lines[0].more["owner"] = 6
    document.loads[0].more["owner"] = 9
    path, notes = _written(document, tmp_path)
    first = path.read_text(encoding="utf-8").splitlines()[3].split(", ")
    assert first[4:7] == ["3", "7", "5"]
    load = _section(path, "LOAD")[0]
    assert load[3:5] == ["4", "8"]
    assert load[11] == "9"
    assert _section(path, "BRANCH")[0][16] == "6"
    assert not any("owner" in note for note in notes)


def test_a_longer_id_gets_one_of_two_characters_which_the_dynamics_use_too(tmp_path: Path) -> None:
    """The first two characters of both were the same, so two units had one id."""
    document = _case(
        generators=[
            {"key": "gen:1-GT1A", "bus": 1, "id": "GT1A", "p_mw": 5.0, "v_set_pu": 1.0},
            {"key": "gen:1-GT1B", "bus": 1, "id": "GT1B", "p_mw": 5.0, "v_set_pu": 1.0},
            {"key": "gen:1-1", "bus": 1, "id": "1", "p_mw": 5.0, "v_set_pu": 1.0},
        ],
        devices=[
            {
                "key": f"gen:1-{ident}/machine", "kind": "GENCLS", "refs": {"bus": "bus:1", "gen": f"gen:1-{ident}"},
                "params": {"M": 6.0 + at, "D": 0.0, "xd1": 0.3},
            }
            for at, ident in enumerate(("GT1A", "GT1B", "1"))
        ],
    )
    path, notes = _written(document, tmp_path)
    ids = [row[1] for row in _section(path, "GENERATOR")]
    assert ids == ["'2'", "'3'", "'1'"]
    assert any("gen:1-GT1A is '2'" in note and "gen:1-GT1B is '3'" in note for note in notes)
    records = write_records(document).text.split("/")
    assert [record.split()[2].strip("'") for record in records if record.strip()] == ["2", "3", "1"]


def test_a_transformer_has_its_name_and_not_its_key(tmp_path: Path) -> None:
    document = _case(
        transformers=[
            {
                "key": "branch:1-2-2", "from": 1, "to": 2, "ckt": "2", "name": "Tie", "x_pu": 0.1, "tap": 1.02,
                "vn_from_kv": 110.0, "vn_to_kv": 110.0,
            }
        ]
    )
    path, _ = _written(document, tmp_path)
    assert _section(path, "TRANSFORMER")[0][10] == "'Tie'"
    assert "branch:" not in path.read_text(encoding="utf-8")


def _switched(**params: Any) -> CaseDocument:
    return _case(
        shunts=[{"key": "shunt:2-1", "bus": 2, "id": "1", "g_mw": 0.0, "b_mvar": 5.0}],
        devices=[
            {
                "key": "shunt:2-1", "kind": "ShuntSw", "refs": {"bus": "bus:2"},
                "params": {"Sn": 50.0, "Vn": 110.0, "vref": 1.0, "dv": 0.05, "gs": [0.0, 0.0],
                           "bs": [0.1, 0.02], "ns": [2, 3]} | params,
            }
        ],
    )


def test_a_switched_shunt_has_its_steps_for_a_person_and_is_fixed_for_an_engine(tmp_path: Path) -> None:
    path, notes = _written(_switched(), tmp_path)
    row = _section(path, "SWITCHED SHUNT")[0]
    assert (row[0], float(row[4]), float(row[5]), float(row[9])) == ("2", 1.05, 0.95, 5.0)
    assert [float(value) for value in row[10:]] == [2.0, 5.0, 3.0, 1.0]
    assert _section(path, "FIXED SHUNT") == []
    assert any("shunt:2-1 have their steps in the file" in note for note in notes)


def test_a_switched_shunt_with_a_conductance_is_fixed_and_said_so(tmp_path: Path) -> None:
    path, notes = _written(_switched(gs=[0.01, 0.0]), tmp_path)
    assert _section(path, "SWITCHED SHUNT") == []
    assert len(_section(path, "FIXED SHUNT")) == 1
    assert any("shunt:2-1 are fixed ones in the file" in note for note in notes)


def test_what_a_line_has_to_earth_at_one_end_goes_and_comes_back(tmp_path: Path) -> None:
    document = _case()
    document.lines[0].more |= {"g1": 0.002, "b2": 0.004}
    path, _ = _written(document, tmp_path)
    assert [float(value) for value in _section(path, "BRANCH")[0][9:13]] == [0.002, 0.0, 0.0, 0.004]
    line = read_case_file(path).held.document.lines[0]
    assert (line.more["g1"], line.more["b2"]) == (0.002, 0.004)


def test_a_load_that_follows_the_voltage_goes_and_comes_back(tmp_path: Path) -> None:
    document = _case()
    document.loads[0] = document.loads[0].model_copy(
        update={"zip": {"p": [0.25, 0.25, 0.5], "q": [0.5, 0.0, 0.5]}}
    )
    document = validate_case_document(document.model_dump(mode="json", by_alias=True, warnings=False))
    path, _ = _written(document, tmp_path)
    # The reactive power at constant impedance is negative in PSS/E where the load draws it.
    assert [float(value) for value in _section(path, "LOAD")[0][5:11]] == [6.0, 2.0, 3.0, 0.0, 3.0, -2.0]
    load = read_case_file(path).held.document.loads[0]
    assert load.zip is not None
    assert load.zip.p == pytest.approx([0.25, 0.25, 0.5])
    assert load.zip.q == pytest.approx([0.5, 0.0, 0.5])
    assert (load.p_mw, load.q_mvar) == pytest.approx((12.0, 4.0))


def _with_a_unit_of_fixed_power() -> CaseDocument:
    return _case(
        generators=[
            {"key": "gen:1-1", "bus": 1, "id": "1", "p_mw": 10.0, "v_set_pu": 1.01},
            {"key": "gen:2-1", "bus": 2, "id": "1", "p_mw": 3.0, "q_mvar": 1.0},
        ]
    )


@pytest.mark.parametrize("ending", ["raw", "m"])
def test_a_unit_that_holds_no_voltage_does_not_come_to_hold_one(ending: str, tmp_path: Path) -> None:
    path = tmp_path / f"case.{ending}"
    write = write_raw_document if ending == "raw" else write_matpower_document
    write(_with_a_unit_of_fixed_power(), path)
    assert read_case_facts(path).load_buses == {2}
    assert [bus.type for bus in read_case_file(path).held.document.buses] == ["ref", "pq"]


def test_units_of_a_bus_are_written_with_one_set_point(tmp_path: Path) -> None:
    """The one that gives none was written with 1 pu, beside another at 1.03."""
    document = _case(
        generators=[
            {"key": "gen:1-1", "bus": 1, "id": "1", "p_mw": 5.0},
            {"key": "gen:1-2", "bus": 1, "id": "2", "p_mw": 5.0, "v_set_pu": 1.03},
        ]
    )
    path, notes = _written(document, tmp_path)
    assert [row[6] for row in _section(path, "GENERATOR")] == ["1.03", "1.03"]
    assert not any("set-point" in note for note in notes)


def test_a_file_with_two_set_points_on_a_bus_is_read(tmp_path: Path) -> None:
    document = _case(
        generators=[
            {"key": "gen:1-1", "bus": 1, "id": "1", "p_mw": 5.0, "v_set_pu": 1.01},
            {"key": "gen:1-2", "bus": 1, "id": "2", "p_mw": 5.0, "v_set_pu": 1.03},
        ]
    )
    document.buses[0].v_max_pu, document.buses[0].v_min_pu = 1.07, 0.95
    path, _ = _written(document, tmp_path)
    # What ANDES's reader leaves out still comes from the file.
    assert read_case_file(path).held.document.buses[0].v_max_pu == 1.07
    assert read_case_facts(path, one_of_two=True).v_setpoints == {1: 1.01}
    with pytest.raises(ValueError, match="1"):
        read_case_facts(path)


def test_the_voltage_limits_of_a_raw_file_come_back(tmp_path: Path) -> None:
    document = _case()
    document.buses[0].v_max_pu, document.buses[0].v_min_pu = 1.07, 0.95
    path, _ = _written(document, tmp_path)
    bus = read_case_file(path).held.document.buses[0]
    assert (bus.v_max_pu, bus.v_min_pu) == (1.07, 0.95)


def test_a_file_whose_facts_cannot_be_read_is_opened_with_a_notice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from tensa.engines import open_file

    path, _ = _written(_case(), tmp_path)

    def broken(*args: Any, **options: Any) -> Any:
        raise open_file.CaseFactsError("line 4")

    monkeypatch.setattr(open_file, "read_case_facts", broken)
    with caplog.at_level(logging.WARNING, logger="tensa.notice"):
        assert len(read_case_file(path).held.document.buses) == 2
    assert "line 4" in caplog.text


def test_a_branch_with_a_ratio_of_0_and_a_phase_shift_is_a_phase_shifter(
    tmp_path: Path,
) -> None:
    path = tmp_path / "case.m"
    write_matpower_document(_case(), path)
    text = path.read_text(encoding="utf-8")
    start = text.index("mpc.branch = [")
    row = next(line for line in text[start:].splitlines()[1:] if line.strip())
    fields = row.strip().rstrip(";").split()
    fields[8:10] = ["0", "3"]
    path.write_text(text.replace(row, " ".join(fields) + ";"), encoding="utf-8")
    document = read_case_file(path).held.document
    shifter = next(one for one in document.transformers if one.key == "branch:1-2-1")
    assert (shifter.tap, shifter.shift_deg) == (1.0, 3.0)
    assert "branch:1-2-1" not in {line.key for line in document.lines}


def test_a_matpower_file_has_the_names_of_the_buses(tmp_path: Path) -> None:
    document = _case()
    document.buses[1].name = "Süd's; two"
    path = tmp_path / "case.m"
    write_matpower_document(document, path)
    assert "'Süd''s, two';" in path.read_text(encoding="utf-8")
    assert len(read_case_file(path).held.document.buses) == 2


def test_what_the_case_does_not_give_and_what_a_file_leaves_out_is_said(tmp_path: Path) -> None:
    document = _case()
    document.lines[0].name = "Long line"
    document.lines[0].r_pu = None
    _, raw = _written(document, tmp_path)
    matpower = write_matpower_document(document, tmp_path / "case.m")
    for notes in (raw, matpower):
        assert any("0 in the file" in note and "branch:1-2-1" in note for note in notes)
        assert any("names of lines: branch:1-2-1" in note for note in notes)
        assert any("smallest active power" in note and "gen:1-1" in note for note in notes)
    assert any("frequency of the case: 50 Hz" in note for note in matpower)
    assert not any("frequency" in note for note in raw)


def test_a_case_document_is_opened_from_its_file(tmp_path: Path) -> None:
    document = _case()
    path = tmp_path / "small.tensa.json"
    path.write_text(json.dumps(document.model_dump(mode="json", by_alias=True)), encoding="utf-8")
    read = read_case_file(path).held
    assert read.document == document
    assert read.handles["bus:1"] == ("Bus", 1)


@pytest.mark.parametrize("ending", ["workbook of TENSA", "xlsx", "json", "m"])
def test_a_dynamic_data_file_goes_with_a_raw_file_only(ending: str, tmp_path: Path) -> None:
    """The other formats have the models of the case in the one file. A second set of them beside
    it was taken by some and left out without a word by others."""
    andes = _andes_cases_dir()
    dyr = andes / "kundur" / "kundur_full.dyr"
    if ending == "workbook of TENSA":
        case = tmp_path / "small.xlsx"
        save_workbook(open_case(_case()), case)
    else:
        name = {"xlsx": "kundur/kundur_full.xlsx", "json": "kundur/kundur_full.json"}
        case = andes / name.get(ending, "matpower/case14.m")
    assert read_case_file(case).held.document.buses
    with pytest.raises(CaseLoadError, match=r"a dynamic data file goes with a PSS/E \.raw file only"):
        read_case_file(case, [dyr])


def test_a_raw_file_has_the_reactance_of_a_unit_in_a_fault(tmp_path: Path) -> None:
    unit = {"key": "gen:1-1", "bus": 1, "id": "1", "p_mw": 10.0, "v_set_pu": 1.01}
    path, _notes = _written(_case(generators=[unit | {"x_subtransient_pu": 0.21}]), tmp_path)
    assert read_case_file(path).held.document.generators[0].x_subtransient_pu == 0.21
    # 1 pu is what the format has for a unit nothing was given of.
    path, _notes = _written(_case(generators=[unit]), tmp_path)
    assert read_case_file(path).held.document.generators[0].x_subtransient_pu is None


def test_an_owner_that_is_no_number_and_a_slack_of_no_area_are_named(tmp_path: Path) -> None:
    document = _case()
    document.buses[0].owner = "Avista"
    document.buses[0].area_slack = True
    document.buses[0].area = None
    path, notes = _written(document, tmp_path)
    assert any("owner" in note and "bus:1" in note for note in notes)
    assert any("interchange slack" in note and "bus:1" in note for note in notes)
    assert path.read_text(encoding="utf-8").splitlines()[3].split(", ")[6] == "1"


def test_the_name_of_a_transformer_and_a_bus_held_from_afar_come_back(tmp_path: Path) -> None:
    whole = _case().model_dump(mode="json", by_alias=True)
    line = whole["lines"].pop()
    whole["transformers"] = [line | {"name": "Oak T1", "vn_from_kv": 110.0, "vn_to_kv": 110.0}]
    whole["generators"][0]["regulated_bus"] = 2
    path, notes = _written(validate_case_document(whole), tmp_path)
    read = read_case_file(path).held.document
    assert [transformer.name for transformer in read.transformers] == ["Oak T1"]
    assert [unit.regulated_bus for unit in read.generators] == [2]


def test_the_models_of_a_case_that_is_held_count_whether_they_run_or_not(tmp_path: Path) -> None:
    """The case itself has its models among the devices and none in ``dynamics``."""
    machine = {
        "key": "gen:1-1/machine", "kind": "GENCLS", "refs": {"bus": "bus:1", "gen": "gen:1-1"},
        "params": {"M": 6.0, "D": 0.0, "xd1": 0.3}, "in_service": False,
    }
    document = _case(devices=[machine])
    assert document.dynamics == []
    assert dynamic_kinds(document) == {"GENCLS": 1}
    assert any("GENCLS" in note for note in write_matpower_document(document, tmp_path / "case.m"))
