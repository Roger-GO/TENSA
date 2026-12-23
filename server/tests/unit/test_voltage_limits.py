"""The case's own bus voltage limits and machine rated power factors."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError
from tensa.core.wrapper import Wrapper
from tensa.engines.andes.case_doc import build_case_document
from tensa.engines.case_doc import CaseDocument, validate_case_document
from tensa.engines.case_facts import read_psse_raw_facts
from tensa.engines.doc_matpower import write_matpower_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.pandapower.runtime import pandapower_runtime
from tensa.engines.veragrid.runtime import veragrid_runtime
from tensa.engines.voltage_limits import opf_voltage_limits

EXAMPLES = Path(__file__).resolve().parents[2] / "src" / "tensa" / "examples" / "cases"


def _matpower_bus_limits(text: str) -> dict[int, tuple[float, float]]:
    match = re.search(r"mpc\.bus\s*=\s*\[(.*?)\];", text, re.DOTALL)
    assert match is not None
    answer: dict[int, tuple[float, float]] = {}
    for line in match.group(1).splitlines():
        values = line.split("%", 1)[0].strip().rstrip(";").split()
        if values:
            maximum, minimum = float(values[11]), float(values[12])
            if maximum > 0.0 and maximum >= minimum:
                answer[int(float(values[0]))] = (minimum, maximum)
    return answer


def _raw_bus_limits(text: str) -> dict[int, tuple[float, float]]:
    answer: dict[int, tuple[float, float]] = {}
    lines = text.splitlines()
    version = int(lines[0].split(",")[2])
    if version < 33:
        # Revisions 31 and 32 have EVHI and EVLO in these positions, not the
        # normal limits NVHI and NVLO introduced at revision 33.
        return answer
    for line in lines[3:]:
        fields = [field.strip() for field in line.split(",")]
        if fields[0] == "0":
            break
        if len(fields) > 10 and fields[9].strip("'").strip() and fields[10].strip("'").strip():
            maximum, minimum = float(fields[9].strip("'")), float(fields[10].strip("'"))
            if maximum > 0.0 and maximum >= minimum:
                answer[int(fields[0])] = (minimum, maximum)
    return answer


def _document(path: Path, workspace: Path) -> CaseDocument:
    wrapper = Wrapper(workspace=workspace)
    wrapper.load_case(path)
    return build_case_document(wrapper)


@pytest.mark.parametrize(
    "name", ["pglib_opf_case24_ieee_rts.m", "case89pegase.m", "RTS-GMLC.RAW"]
)
def test_example_limits_equal_the_file(name: str, tmp_path: Path) -> None:
    path = EXAMPLES / name
    document = _document(path, tmp_path)
    expected = _raw_bus_limits(path.read_text()) if path.suffix.lower() == ".raw" else _matpower_bus_limits(path.read_text())
    actual = {
        bus.number: (bus.v_min_pu, bus.v_max_pu)
        for bus in document.buses
        if bus.v_min_pu is not None and bus.v_max_pu is not None
    }
    assert actual == expected


def test_andes_ieee14_raw_has_no_normal_limit_fields(tmp_path: Path) -> None:
    from tests._exchange import andes_case

    path = andes_case("ieee14/ieee14.raw")
    header = path.read_text().splitlines()[0].split(",")
    assert int(header[2]) == 32
    assert _raw_bus_limits(path.read_text()) == {}
    document = _document(path, tmp_path)
    assert all(bus.v_min_pu is None and bus.v_max_pu is None for bus in document.buses)


def test_synthetic_matpower_and_revision_30(tmp_path: Path) -> None:
    case = tmp_path / "limits.m"
    case.write_text(
        "function mpc = limits\nmpc.version = '2';\nmpc.baseMVA = 100;\n"
        "mpc.bus = [\n1 3 0 0 0 0 1 1 0 110 1 1.06 0.94;\n"
        "2 1 0 0 0 0 1 1 0 110 1 0 0;\n];\n"
        "mpc.gen = [\n1 0 0 10 -10 1 100 1 50 0;\n];\n"
        "mpc.branch = [\n1 2 0.01 0.1 0 0 0 0 0 0 1 -360 360;\n];\n"
    )
    document = _document(case, tmp_path)
    assert (document.buses[0].v_min_pu, document.buses[0].v_max_pu) == (0.94, 1.06)
    assert document.buses[1].v_min_pu is None and document.buses[1].v_max_pu is None
    raw30 = "0, 100.0, 30, 0, 0, 60.0 /\na\nb\n1,'ONE',110,3,1,1,1,1,0\n0 / END\nQ\n"
    assert read_psse_raw_facts(raw30).voltage_limits == {}


def test_edited_vmax_wins_and_writers_return_limits(tmp_path: Path) -> None:
    case = tmp_path / "limits.m"
    case.write_text(
        "function mpc = limits\nmpc.version = '2';\nmpc.baseMVA = 100;\n"
        "mpc.bus = [\n1 3 0 0 0 0 1 1 0 110 1 1.06 0.94;\n"
        "2 1 0 0 0 0 1 1 0 110 1 0 0;\n];\n"
        "mpc.gen = [\n1 0 0 10 -10 1 100 1 50 0;\n];\n"
        "mpc.branch = [\n1 2 0.01 0.1 0 0 0 0 0 0 1 -360 360;\n];\n"
    )
    wrapper = Wrapper(workspace=tmp_path)
    wrapper.load_case(case)
    system = wrapper._require_loaded()  # noqa: SLF001
    system.Bus.vmax.v[0] = 1.08
    document = build_case_document(wrapper)
    assert document.buses[0].v_max_pu == 1.08
    assert document.buses[0].v_min_pu == 0.94
    raw = tmp_path / "out.raw"
    mat = tmp_path / "out.m"
    write_raw_document(document, raw)
    write_matpower_document(document, mat)
    assert _raw_bus_limits(raw.read_text())[1] == (0.94, 1.08)
    assert _matpower_bus_limits(mat.read_text())[1] == (0.94, 1.08)


def _opf_document(limits: bool = True, maximum: float = 0.95) -> dict[str, Any]:
    buses: list[dict[str, Any]] = [
        {"key": "bus:1", "number": 1, "vn_kv": 110.0, "type": "ref"},
        {"key": "bus:2", "number": 2, "vn_kv": 110.0, "type": "pv"},
    ]
    if limits:
        buses[0].update(v_min_pu=0.9, v_max_pu=1.1)
        buses[1].update(v_min_pu=0.9, v_max_pu=maximum)
    return {
        "tensa_case": 1,
        "name": "opf-limits",
        "base_mva": 100.0,
        "buses": buses,
        "lines": [{"key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1", "r_pu": 0.01, "x_pu": 0.1}],
        "generators": [
            {"key": "gen:1-1", "bus": 1, "id": "1", "v_set_pu": 1.0, "q_min_mvar": -100.0, "q_max_mvar": 100.0,
             "op": {"p_min_mw": 0.0, "p_max_mw": 100.0, "cost": {"kind": "polynomial", "coefficients": [10.0, 0.0]}}},
            {"key": "gen:2-1", "bus": 2, "id": "1", "v_set_pu": 1.05, "q_min_mvar": -100.0, "q_max_mvar": 100.0,
             "op": {"p_min_mw": 0.0, "p_max_mw": 100.0, "cost": {"kind": "polynomial", "coefficients": [20.0, 0.0]}}},
        ],
        "loads": [{"key": "load:2-1", "bus": 2, "id": "1", "p_mw": 50.0, "q_mvar": 20.0}],
    }


def _run(engine: str, folder: Path, document: dict[str, Any], args: dict[str, Any]) -> Any:
    runtime = {"pandapower": pandapower_runtime, "veragrid": veragrid_runtime}[engine]()
    state = runtime.make_state(None, "test", None)
    checked = validate_case_document(document)
    exchange = {
        "document": document,
        "raw": str(folder / "case.raw"),
        "matpower": str(folder / "case.m"),
    }
    write_raw_document(checked, folder / "case.raw")
    write_matpower_document(checked, folder / "case.m")
    runtime.dispatch(state, "load_exchange", exchange, None, None, None)
    return runtime.dispatch(state, "run_opf", args, None, None, None)


ENGINES = pytest.mark.parametrize("engine", ["pandapower", "veragrid"])


def _voltage(answer: Any, key: str) -> float:
    return float(next(row["v_pu"] for row in answer["buses"] if row["key"] == key))


@ENGINES
def test_ac_opf_binds_at_the_cases_limit_and_moves_with_it(engine: str, tmp_path: Path) -> None:
    """The cheap unit is at bus 1 and the load at bus 2, so a higher voltage at bus 2 means
    fewer losses: the voltage stands at whatever limit bus 2 has."""
    for limit in (0.95, 0.94):
        answer = _run(engine, tmp_path, _opf_document(maximum=limit), {"network_model": "ac"})
        assert answer["converged"]
        assert _voltage(answer, "bus:2") == pytest.approx(limit, abs=1e-3)
        assert answer["notes"] == []


@ENGINES
def test_ac_opf_without_limits_refuses_then_takes_the_request(engine: str, tmp_path: Path) -> None:
    document = _opf_document(limits=False)
    with pytest.raises(ElementValidationError, match="bus:1, bus:2.*v_min_pu and v_max_pu"):
        _run(engine, tmp_path, document, {"network_model": "ac"})
    answer = _run(
        engine, tmp_path, document, {"network_model": "ac", "v_min_pu": 0.92, "v_max_pu": 1.04}
    )
    assert answer["converged"]
    assert _voltage(answer, "bus:1") == pytest.approx(1.04, abs=1e-3)
    assert any("2 of its 2 buses" in note for note in answer["notes"])
    assert _run(engine, tmp_path, document, {"network_model": "dc"})["converged"]


@ENGINES
def test_ac_opf_of_a_case_with_no_rating_is_that_of_a_rating_nothing_reaches(
    engine: str, tmp_path: Path
) -> None:
    document = _opf_document()
    unrated = _run(engine, tmp_path, document, {"network_model": "ac"})
    document["lines"][0]["rate_a_mva"] = 5000.0
    rated = _run(engine, tmp_path, document, {"network_model": "ac"})
    assert unrated["converged"] and rated["converged"]
    for key in ("bus:1", "bus:2"):
        assert _voltage(unrated, key) == pytest.approx(_voltage(rated, key), abs=1e-3)
    assert unrated["objective_usd_h"] == pytest.approx(rated["objective_usd_h"], rel=1e-5)


def test_the_cases_limits_come_before_the_requests() -> None:
    document = _opf_document(maximum=0.95)
    del document["buses"][0]["v_max_pu"]
    limits, notes = opf_voltage_limits(validate_case_document(document), 0.5, 1.02)
    assert limits == {1: (0.9, 1.02), 2: (0.9, 0.95)}
    assert "1 of its 2 buses" in notes[0]
    with pytest.raises(ElementValidationError, match="bus:1.*0.9 to 0.8"):
        opf_voltage_limits(validate_case_document(document), None, 0.8)


def _short_circuit_document(with_factor: bool) -> dict[str, Any]:
    generator: dict[str, Any] = {
        "key": "gen:1-1", "bus": 1, "id": "1", "mbase_mva": 100.0,
        "r_source_pu": 0.0, "x_subtransient_pu": 0.2,
    }
    if with_factor:
        generator["op"] = {"p_min_mw": 0.0, "p_max_mw": 80.0}
    return {
        "tensa_case": 1, "name": "sc", "base_mva": 100.0,
        "buses": [{"key": "bus:1", "number": 1, "vn_kv": 110.0, "type": "ref"}],
        "generators": [generator],
    }


def _short_circuit(document: dict[str, Any], args: dict[str, Any]) -> Any:
    runtime = pandapower_runtime()
    state = runtime.make_state(None, "test", None)
    runtime.dispatch(state, "load_exchange", {"document": document}, None, None, None)
    return runtime.dispatch(state, "run_short_circuit", args, None, None, None)


def test_rated_power_factor_from_case_request_and_refusal() -> None:
    case = _short_circuit(_short_circuit_document(with_factor=True), {})
    request = _short_circuit(
        _short_circuit_document(with_factor=True), {"rated_power_factor": 0.9}
    )
    assert case["buses"][0]["ik_ka"] != pytest.approx(request["buses"][0]["ik_ka"])
    assert any("p_max_mw / mbase_mva" in note for note in case["notes"])
    assert any("request's rated_power_factor" in note for note in request["notes"])
    with pytest.raises(ElementValidationError, match="gen:1-1.*rated_power_factor"):
        _short_circuit(_short_circuit_document(with_factor=False), {})
