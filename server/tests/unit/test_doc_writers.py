"""Round trips of the neutral document's RAW and MATPOWER writers."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from tensa.api.analysis_runs import _unused_notes, notes_of_a_run
from tensa.engines.case_doc import (
    BusRecord,
    CaseDocument,
    GeneratorRecord,
    LineRecord,
    LoadRecord,
    TransformerRecord,
    ZipFractions,
)
from tensa.engines.case_facts import read_matpower_facts, read_psse_raw_facts
from tensa.engines.doc_matpower import write_matpower_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.identity import read_identity
from tensa.engines.keys import branch_key, bus_key, generator_key, load_key, shunt_key
from tensa.engines.op_series import CostCurveRecord, GeneratorOp
from tests._exchange import andes_case, loaded_state, make_exchange


def _solution(path: Path) -> dict[int, tuple[float, float]]:
    """Solve one case in ANDES and return voltage and angle by bus number."""
    import andes

    system = andes.load(str(path), setup=True, no_output=True, default_config=True)
    assert system.PFlow.run()
    return {
        int(idx): (float(v), float(a))
        for idx, v, a in zip(system.Bus.idx.v, system.Bus.v.v, system.Bus.a.v, strict=True)
    }


def _document(path: Path, workspace: Path) -> CaseDocument:
    """Build the neutral document through the ANDES adapter."""
    from tensa.core.wrapper import Wrapper
    from tensa.engines.andes.case_doc import build_case_document

    wrapper = Wrapper(workspace=workspace)
    wrapper.load_case(path)
    return build_case_document(wrapper)


@pytest.mark.parametrize(
    "case",
    ["ieee14/ieee14.raw", "kundur/kundur.raw", "npcc/npcc.raw", "wecc/wecc.raw", "matpower/case14.m"],
)
def test_example_cases_round_trip(case: str, tmp_path: Path) -> None:
    """Both files solve to the original case's power flow at every bus."""
    original = andes_case(case)
    document = _document(original, tmp_path)
    raw = tmp_path / "written.raw"
    matpower = tmp_path / "written.m"
    write_raw_document(document, raw)
    write_matpower_document(document, matpower)
    expected = _solution(original)
    for written in (raw, matpower):
        actual = _solution(written)
        assert actual.keys() == expected.keys()
        for number in expected:
            assert actual[number][0] == pytest.approx(expected[number][0], abs=1e-6)
            assert actual[number][1] == pytest.approx(expected[number][1], abs=1e-6)
    identity = read_identity(raw)
    assert {bus_key(number) for number in identity.buses} == {bus.key for bus in document.buses}
    assert {generator_key(item.bus, item.id) for item in identity.generators} == {
        generator.key for generator in document.generators
    }
    assert {load_key(item.bus, item.id) for item in identity.loads} == {load.key for load in document.loads}
    assert {shunt_key(item.bus, item.id) for item in identity.fixed_shunts} == {
        shunt.key for shunt in document.shunts
    }
    assert {branch_key(item.from_bus, item.to_bus, item.ckt) for item in identity.branches} == {
        *(line.key for line in document.lines),
        *(transformer.key for transformer in document.transformers),
    }


def _small_document() -> CaseDocument:
    """Two buses with one generator, used by the hand-made records."""
    return CaseDocument(
        name="handmade",
        base_mva=100.0,
        buses=[
            BusRecord(key="bus:1", number=1, name="A very long bus name", vn_kv=110.0, type="ref"),
            BusRecord(key="bus:2", number=2, vn_kv=220.0, type="pq"),
        ],
        generators=[GeneratorRecord(key="gen:1-1", bus=1, id="1", p_mw=50.0, v_set_pu=1.0)],
    )


def test_off_nominal_transformer_uses_its_own_base(tmp_path: Path) -> None:
    """CZ=2 and CW=2 retain the winding bases and off-nominal ratio."""
    document = _small_document()
    document.transformers = [
        TransformerRecord(
            key="branch:1-2-1",
            **{"from": 1, "to": 2},
            ckt="1",
            r_pu=0.01,
            x_pu=0.1,
            rate_mva=50.0,
            vn_from_kv=100.0,
            vn_to_kv=200.0,
            tap=1.05,
        )
    ]
    raw = tmp_path / "transformer.raw"
    matpower = tmp_path / "transformer.m"
    write_raw_document(document, raw)
    write_matpower_document(document, matpower)
    text = matpower.read_text(encoding="utf-8")
    # z = 0.1 * 100/50 * (100/110)^2; ratio = 1.05*100/110*220/200.
    assert repr(0.1 * 100.0 / 50.0 * (100.0 / 110.0) ** 2) in text
    assert repr(1.05 * 100.0 / 110.0 * 220.0 / 200.0) in text
    assert _solution(raw)[2][0] == pytest.approx(_solution(matpower)[2][0], abs=1e-6)


def test_a_winding_of_a_bus_without_a_base_voltage_is_at_the_ratio_of_the_case(tmp_path: Path) -> None:
    """Such a bus is written at 1 kV. The winding's own kV on it was read as a ratio of 107."""
    document = _small_document()
    for bus in document.buses:
        bus.vn_kv = None
    document.transformers = [
        TransformerRecord(
            key="branch:1-2-1",
            **{"from": 1, "to": 2},
            ckt="1",
            x_pu=0.1,
            vn_from_kv=110.0,
            vn_to_kv=220.0,
            tap=0.978,
        )
    ]
    raw = tmp_path / "no_kv.raw"
    matpower = tmp_path / "no_kv.m"
    write_raw_document(document, raw)
    write_matpower_document(document, matpower)
    lines = raw.read_text(encoding="utf-8").splitlines()
    row = next(at for at, line in enumerate(lines) if line.startswith("1, 2, 0, '1'"))
    assert float(lines[row + 2].split(",")[0]) == pytest.approx(0.978)
    assert float(lines[row + 3].split(",")[0]) == 1.0
    assert _solution(raw)[2][0] == pytest.approx(_solution(matpower)[2][0], abs=1e-6)


def test_zip_load_and_out_of_service_branch(tmp_path: Path) -> None:
    """ZIP columns use PSS/E signs and an offline branch has STAT zero."""
    document = _small_document()
    document.loads = [
        LoadRecord(
            key="load:2-A1",
            bus=2,
            id="A1",
            p_mw=60.0,
            q_mvar=30.0,
            zip=ZipFractions(p=[0.2, 0.3, 0.5], q=[0.1, 0.2, 0.7]),
        )
    ]
    document.lines = [
        LineRecord(key="branch:1-2-1", **{"from": 1, "to": 2}, ckt="1", x_pu=0.1, in_service=False)
    ]
    raw = tmp_path / "zip.raw"
    write_raw_document(document, raw)
    text = raw.read_text(encoding="utf-8")
    assert "30.0, 21.0, 18.0, 6.0, 12.0, -3.0" in text
    assert "'1', 0.0, 0.1, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0" in text
    notes = write_matpower_document(document, tmp_path / "zip.m")
    assert any("at constant impedance is in the shunt of their bus: load:2-A1" in note for note in notes)
    assert any("at constant current is written as constant power" in note for note in notes)


def test_parallel_circuit_ids_survive(tmp_path: Path) -> None:
    """Numeric and alphanumeric circuit ids produce distinct original keys."""
    document = _small_document()
    document.lines = [
        LineRecord(key="branch:1-2-1", **{"from": 1, "to": 2}, ckt="1", x_pu=0.1),
        LineRecord(key="branch:1-2-A1", **{"from": 1, "to": 2}, ckt="A1", x_pu=0.2),
    ]
    raw = tmp_path / "parallel.raw"
    write_raw_document(document, raw)
    assert {branch_key(item.from_bus, item.to_bus, item.ckt) for item in read_identity(raw).branches} == {
        "branch:1-2-1",
        "branch:1-2-A1",
    }


def test_piecewise_cost_and_missing_cost_note(tmp_path: Path) -> None:
    """Piecewise points are flattened in order and incomplete costs omit the table."""
    document = _small_document()
    document.generators[0].op = GeneratorOp(
        p_min_mw=0.0,
        p_max_mw=100.0,
        cost=CostCurveRecord(kind="piecewise", points=[[0.0, 0.0], [50.0, 600.0], [100.0, 1400.0]]),
    )
    target = tmp_path / "cost.m"
    write_matpower_document(document, target)
    assert "1.0 0.0 0.0 3.0 0.0 0.0 50.0 600.0 100.0 1400.0;" in target.read_text(encoding="utf-8")
    document.generators[0].op = None
    notes = write_matpower_document(document, target)
    assert "mpc.gencost" not in target.read_text(encoding="utf-8")
    assert any("at least one in-service generator has no cost" in note for note in notes)


# By section of a RAW 33 file, the fields its format has as whole numbers. A
# reader that types its columns (PowerSystems') refuses 1.0 for one of them.
_WHOLE = {
    "BUS": (0, 3, 4, 5, 6),
    "LOAD": (0, 2, 3, 4, 11),
    "FIXED SHUNT": (0, 2),
    "GENERATOR": (0, 7, 14, 18, 20, 22, 24, 26),
    "BRANCH": (0, 1, 13, 14, 16, 18, 20, 22),
    "TRANSFORMER": (0, 1, 2, 4, 5, 6, 9, 11, 12),
}


def test_whole_number_fields_are_written_as_whole_numbers(tmp_path: Path) -> None:
    raw = tmp_path / "ieee14.raw"
    write_raw_document(_document(andes_case("ieee14/ieee14_full.xlsx"), tmp_path), raw)
    section, seen, records = "BUS", [], raw.read_text().splitlines()[3:]
    while section in _WHOLE:
        seen.append(section)
        line = records.pop(0)
        while not line.startswith("0 /"):
            fields = [field.strip() for field in line.split(",")]
            for place in _WHOLE[section]:
                assert fields[place].isdigit(), (section, place, line)
            if section == "TRANSFORMER":
                del records[:3]
            line = records.pop(0)
        section = line.partition("BEGIN ")[2].removesuffix(" DATA")
    assert seen == list(_WHOLE)


def test_a_file_says_where_its_voltage_limits_are_not_the_case_s(tmp_path: Path) -> None:
    """A row cannot leave the limits out: it holds 0.9 and 1.1 where the case has none."""
    document = _small_document()
    document.buses[0].v_min_pu, document.buses[0].v_max_pu = 0.95, 1.05
    saved = tmp_path / "saved.m"
    notes = write_matpower_document(document, saved)
    assert read_matpower_facts(saved.read_text()).voltage_limits == {1: (0.95, 1.05), 2: (0.9, 1.1)}
    assert any("1 buses have no voltage limits" in note for note in notes)
    saved = tmp_path / "saved.raw"
    notes = write_raw_document(document, saved)
    assert read_psse_raw_facts(saved.read_text()).voltage_limits == {1: (0.95, 1.05), 2: (0.9, 1.1)}
    assert any("1 buses have no voltage limits" in note for note in notes)


def test_missing_reactance_names_key(tmp_path: Path) -> None:
    """A missing required reactance is never replaced by zero."""
    document = _small_document()
    document.lines = [LineRecord(key="branch:1-2-1", **{"from": 1, "to": 2}, ckt="1")]
    with pytest.raises(ValueError, match="branch:1-2-1"):
        write_raw_document(document, tmp_path / "bad.raw")
    with pytest.raises(ValueError, match="branch:1-2-1"):
        write_matpower_document(document, tmp_path / "bad.m")


def test_a_bus_without_limits_is_no_bus_held_to_zero_in_veragrid(tmp_path: Path) -> None:
    exchange = make_exchange(tmp_path, "ieee14/ieee14.raw")
    for bus in exchange["document"]["buses"]:
        bus["v_min_pu"] = bus["v_max_pu"] = None
    grid = loaded_state("veragrid", exchange).grid
    assert {(bus.Vmin, bus.Vmax) for bus in grid.buses} == {(0.9, 1.1)}


def test_the_angle_limits_of_a_case_go_with_it(tmp_path: Path) -> None:
    """ANDES has no such limit, so the document takes it from the file; a MATPOWER file keeps
    it, on a line and on a transformer, and a RAW file says that it does not."""
    source = tmp_path / "limits.m"
    source.write_text(
        "function mpc = limits\nmpc.version = '2';\nmpc.baseMVA = 100;\n"
        "mpc.bus = [\n1 3 0 0 0 0 1 1 0 230 1 1.1 0.9;\n2 1 50 0 0 0 1 1 0 230 1 1.1 0.9;\n];\n"
        "mpc.gen = [\n1 50 0 99 -99 1 100 1 200 0;\n];\n"
        "mpc.branch = [\n1 2 0 0.1 0 0 0 0 0 0 1 -30 20;\n"
        "2 1 0 0.2 0 0 0 0 1.02 5 1 -360 45;\n1 2 0 0.3 0 0 0 0 0 0 1 -360 360;\n];\n",
        encoding="utf-8",
    )
    document = _document(source, tmp_path)
    found = {
        branch.key: (branch.angle_min_deg, branch.angle_max_deg)
        for branch in (*document.lines, *document.transformers)
    }
    assert found == {
        "branch:1-2-1": (-30.0, 20.0), "branch:2-1-2": (None, 45.0), "branch:1-2-3": (None, None),
    }
    written = tmp_path / "written.m"
    write_matpower_document(document, written)
    # The transformers are written after the lines, which numbers the circuits afresh.
    assert sorted(read_matpower_facts(written.read_text()).angle_limits.values(), key=str) == [
        (-30.0, 20.0), (None, 45.0),
    ]
    notes = write_raw_document(document, tmp_path / "written.raw")
    assert any("limits of the angle across branches: branch:1-2-1, branch:2-1-2" in note for note in notes)


def test_a_note_on_the_dynamic_models_comes_only_with_an_analysis_that_uses_them() -> None:
    said = ["no rating", "TGOV1N was written as TGOV1"]
    side = SimpleNamespace(dynamics_notes=said[1:])
    for routine, notes in (("tds", said), ("ring_down", said), ("short_circuit", ["no rating"])):
        assert notes_of_a_run([*said, "no rating"], _unused_notes(routine, side)) == notes, routine


def test_parallel_circuits_and_units_of_a_matpower_file_keep_their_numbers(tmp_path: Path) -> None:
    """The file has no ids and its reader numbers what is parallel by the rows, a line written
    before a transformer or not."""
    document = CaseDocument(
        name="parallel",
        base_mva=100.0,
        buses=[
            BusRecord(key=f"bus:{n}", number=n, vn_kv=132.0, type="ref" if n == 1 else "pq") for n in (1, 2)
        ],
        lines=[LineRecord(key="branch:2-1-2", from_bus=2, to_bus=1, ckt="2", x_pu=0.2)],
        transformers=[
            TransformerRecord(key=f"branch:1-2-{n}", from_bus=1, to_bus=2, ckt=n, x_pu=0.1, tap=tap)
            for n, tap in (("10", 1.03), ("1", 1.02))
        ],
        generators=[
            GeneratorRecord(key=f"gen:1-{n}", bus=1, id=n, p_mw=p, v_set_pu=1.0) for n, p in (("2", 20.0), ("1", 10.0))
        ],
    )
    path = tmp_path / "case.m"
    write_matpower_document(document, path)
    rows = path.read_text(encoding="utf-8").split("mpc.branch = [")[1].split("];")[0].split(";")[:3]
    assert [float(row.split()[3]) for row in rows] == [0.1, 0.2, 0.1]
    assert [float(row.split()[8]) for row in rows] == [1.02, 0.0, 1.03]
    powers = path.read_text(encoding="utf-8").split("mpc.gen = [")[1].split("];")[0].split(";")[:2]
    assert [float(row.split()[1]) for row in powers] == [10.0, 20.0]


def test_every_cost_of_a_matpower_file_has_one_degree_with_zeros_in_front() -> None:
    """A reader that goes by the length of a row takes two coefficients the wrong way round."""
    from tensa.engines.doc_matpower import gencost_rows
    from tensa.engines.op_series import CostCurveRecord

    def cost(*coefficients: float) -> CostCurveRecord:
        return CostCurveRecord(kind="polynomial", coefficients=list(coefficients))

    assert gencost_rows([cost(60.0, 0.0), None]) == [[2, 0, 0, 3, 0, 60, 0], [2, 0, 0, 3, 0, 0, 0]]
    assert gencost_rows([cost(1.0, 2.0, 3.0, 4.0), cost(5.0)]) == [
        [2, 0, 0, 4, 1, 2, 3, 4], [2, 0, 0, 4, 0, 0, 0, 5],
    ]
