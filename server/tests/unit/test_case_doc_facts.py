"""Costs, source impedances and event facts of the neutral case document."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

from tensa.core.wrapper import Wrapper
from tensa.engines.andes.case_doc import build_case_document
from tensa.engines.case_facts import SourceImpedanceFact, read_psse_raw_facts
from tensa.engines.identity import read_identity
from tensa.engines.keys import KeyBook
from tensa.engines.sienna.case_doc import build_case_document as build_sienna_document
from tensa.engines.sienna.keys import assign_sienna_keys


def _andes_case(name: str) -> Path:
    spec = importlib.util.find_spec("andes")
    assert spec is not None and spec.origin is not None
    path = Path(spec.origin).parent / "cases" / name
    assert path.is_file(), path
    return path


def _wrapper(tmp_path: Path, name: str, *addfiles: str) -> Wrapper:
    case = tmp_path / Path(name).name
    case.write_bytes(_andes_case(name).read_bytes())
    extras: list[str] = []
    for addfile in addfiles:
        target = tmp_path / Path(addfile).name
        target.write_bytes(_andes_case(addfile).read_bytes())
        extras.append(str(target))
    wrapper = Wrapper(workspace=str(tmp_path), session_id="facts", owner_pid=None)
    wrapper.load_case(str(case), addfiles=extras or None)
    return wrapper


def _matrix(text: str, name: str) -> list[list[float]]:
    match = re.search(rf"mpc\.{name}\s*=\s*\[(.*?)\];", text, re.DOTALL)
    assert match is not None
    rows: list[list[float]] = []
    for line in match.group(1).splitlines():
        line = line.split("%", 1)[0].strip().rstrip(";")
        if line:
            rows.append([float(value) for value in line.split()])
    return rows


def test_matpower_costs_limits_and_setup_invariance(tmp_path: Path) -> None:
    wrapper = _wrapper(tmp_path, "matpower/case14.m")
    text = (tmp_path / "case14.m").read_text(encoding="utf-8")
    gen_rows = _matrix(text, "gen")
    cost_rows = _matrix(text, "gencost")
    before = build_case_document(wrapper)
    assert len(before.generators) == len(gen_rows) == len(cost_rows)
    for record, gen, cost in zip(before.generators, gen_rows, cost_rows, strict=True):
        assert record.op is not None
        assert record.op.p_min_mw == pytest.approx(gen[9], abs=1e-12)
        assert record.op.p_max_mw == pytest.approx(gen[8], abs=1e-12)
        assert record.op.cost is not None
        assert record.op.cost.kind == "polynomial"
        assert record.op.cost.coefficients == pytest.approx(cost[4 : 4 + int(cost[3])])
        assert record.op.cost.startup_usd == cost[1]
        assert record.op.cost.shutdown_usd == cost[2]
    wrapper.run_pflow()
    after = build_case_document(wrapper)
    for old, new in zip(before.generators, after.generators, strict=True):
        assert new.op == old.op
        assert new.r_source_pu == old.r_source_pu
        assert new.x_source_pu == old.x_source_pu
        assert new.x_subtransient_pu == old.x_subtransient_pu


def test_an_edited_limit_wins_over_the_matpower_file(tmp_path: Path) -> None:
    wrapper = _wrapper(tmp_path, "matpower/case14.m")
    system = wrapper._require_loaded()  # noqa: SLF001
    system.PV.pmin.v[0] = -0.37
    record = next(
        item for item in build_case_document(wrapper).generators if item.key == "gen:2-1"
    )
    assert record.op is not None
    assert record.op.p_min_mw == pytest.approx(-37.0, abs=1e-12)


def _raw_generators(text: str) -> list[list[str]]:
    rows: list[list[str]] = []
    in_generators = False
    for line in text.splitlines():
        if "BEGIN GENERATOR DATA" in line:
            in_generators = True
            continue
        if in_generators and line.lstrip().startswith("0"):
            break
        if in_generators and line.strip():
            rows.append([field.strip().strip("'").strip() for field in line.split(",")])
    return rows


def _dyr_records(text: str, model: str) -> list[list[str]]:
    records: list[list[str]] = []
    pending = ""
    for line in text.splitlines():
        pending = f"{pending} {line.strip()}"
        if "/" not in line:
            continue
        fields = pending.split("/", 1)[0].replace("'", " ").split()
        if len(fields) > 1 and fields[1] == model:
            records.append(fields)
        pending = ""
    return records


def test_raw_impedances_machine_reactances_limits_and_events(tmp_path: Path) -> None:
    wrapper = _wrapper(tmp_path, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    raw_rows = _raw_generators((tmp_path / "ieee14.raw").read_text(encoding="utf-8"))
    dyr_text = (tmp_path / "ieee14.dyr").read_text(encoding="utf-8")
    classical = _dyr_records(dyr_text, "GENCLS")
    round_rotor = _dyr_records(dyr_text, "GENROU")
    before = build_case_document(wrapper)
    by_bus_id = {(record.bus, record.id): record for record in before.generators}
    for row in raw_rows:
        record = by_bus_id[(int(row[0]), row[1])]
        assert record.r_source_pu == pytest.approx(float(row[9]), abs=1e-12)
        assert record.x_source_pu == pytest.approx(float(row[10]), abs=1e-12)
        assert record.op is not None
        assert record.op.cost is None
        assert record.op.p_max_mw == pytest.approx(float(row[16]), abs=1e-9)
        assert record.op.p_min_mw == pytest.approx(float(row[17]), abs=1e-9)
    for row in round_rotor:
        record = by_bus_id[(int(row[0]), row[2])]
        # GENROU columns after ID: Td1p, Td1pp, Tq1p, Tq1pp, H, D, xd, xq,
        # xd1, xq1, xd2.
        assert record.x_subtransient_pu == pytest.approx(float(row[13]), abs=1e-12)
    for row in classical:
        record = by_bus_id[(int(row[0]), row[2])]
        # GENCLS columns after ID: H, D, xd1.
        assert record.x_subtransient_pu == pytest.approx(float(row[5]), abs=1e-12)
    toggles = [event for event in before.events if event.get("target") == "branch:1-2-1"]
    assert [event["kind"] for event in toggles] == ["branch_trip", "branch_close"]
    assert [event["t"] for event in toggles] == [1.0, 1.1]
    faults = [event for event in before.events if event["kind"] == "bus_fault"]
    fault_records = _dyr_records(dyr_text, "Fault")
    assert len(faults) == len(fault_records)
    for event, row in zip(faults, fault_records, strict=True):
        assert event["r_pu"] == pytest.approx(float(row[4]), abs=1e-12)
        assert event["x_pu"] == pytest.approx(float(row[5]), abs=1e-12)
    wrapper.run_pflow()
    after = build_case_document(wrapper)
    for old, new in zip(before.generators, after.generators, strict=True):
        assert new.op == old.op
        assert new.r_source_pu == old.r_source_pu
        assert new.x_source_pu == old.x_source_pu
        assert new.x_subtransient_pu == old.x_subtransient_pu


def _raw_at_revision(revision: int) -> str:
    header = f"0, 100.0, {revision}, 0, 0, 60.0 /\ncomment\ncomment\n"
    system_wide = ""
    switching = ""
    if revision >= 34:
        system_wide = "GENERAL, THRSHZ=0.0001\n0 / END OF SYSTEM-WIDE DATA\n"
        switching = "0 / END OF SYSTEM SWITCHING DEVICE DATA\n"
    return (
        header
        + system_wide
        + "1,'ONE',230.0,3,1,1,1,1.0,0.0\n"
        + "0 / END OF BUS DATA\n0 / END OF LOAD DATA\n0 / END OF FIXED SHUNT DATA\n"
        + "1,'G1',10,0,50,-40,1.0,0,250,0.012,0.34,0,0,1,1\n"
        + "0 / END OF GENERATOR DATA\n0 / END OF BRANCH DATA\n"
        + switching
        + "0 / END OF TRANSFORMER DATA\nQ\n"
    )


@pytest.mark.parametrize("revision", [32, 33, 34])
def test_source_impedances_in_hand_written_raw_revisions(revision: int) -> None:
    facts = read_psse_raw_facts(_raw_at_revision(revision))
    assert facts.source_impedances == (SourceImpedanceFact(1, "G1", 0.012, 0.34),)


def test_sienna_builder_uses_raw_impedances_and_notes_machine_reactance() -> None:
    topology = {
        "base_mva": 100.0,
        "freq_hz": 60.0,
        "buses": [{"number": 1, "vn_kv": 230.0, "v_pu": 1.0, "angle_rad": 0.0}],
        "branches": [],
        "generators": [
            {
                "name": "gen-1",
                "kind": "Slack",
                "bus": 1,
                "id": "G1",
                "p_mw": 10.0,
                "available": True,
            }
        ],
        "loads": [],
        "shunts": [],
        "dynamics": [{"model": "GENROU", "generator": "gen-1", "bus": 1}],
    }
    case_path = _andes_case("ieee14/ieee14.raw")
    identity = read_identity(case_path)
    book = assign_sienna_keys(topology, identity, KeyBook())
    document = build_sienna_document(
        topology,
        {},
        {"source_impedances": [[1, "G1", 0.012, 0.34]]},
        identity,
        book,
        case_path,
        None,
    )
    generator = document.generators[0]
    assert generator.r_source_pu == 0.012
    assert generator.x_source_pu == 0.34
    assert generator.x_subtransient_pu is None
    assert any("subtransient reactances" in note for note in document.notes)
