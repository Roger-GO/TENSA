"""Systems of PowerSystems built from the case document, held to the ones its readers make.

One Julia runs in this process and no worker beside it. Each case is loaded twice: from its
document, and from the ``.raw`` and ``.dyr`` or the ``.m`` file TENSA writes of the same
document. The two solve the same power flow, have the same modes and cost the same, and the
file ``to_json`` writes of the first reads back as the document. The bounds are far above what
a run gives: 6e-8 rad at the most in the power flow and 1e-12 in the modes.
"""

from __future__ import annotations

import cmath
import math
import os
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import (
    CaseSaveError,
    ElementValidationError,
    SiennaError,
)
from tensa.core.open_case import OpenCase
from tensa.engines.case_doc import (
    CaseDocument,
    CaseDocumentError,
    DeviceRecord,
    GeneratorRecord,
    validate_case_document,
)
from tensa.engines.doc_matpower import write_matpower_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.language import kinds
from tensa.engines.language.held import open_case, split_key
from tensa.engines.language.plain import SWITCHED_SHUNTS
from tensa.engines.language.psse import write_records
from tensa.engines.open_file import read_case_file
from tensa.engines.sienna.bridge import JuliaBridge
from tensa.engines.sienna.case_builder import write_sienna_file
from tensa.engines.sienna.dyr_models import DYR_MODELS, lacking_devices
from tensa.engines.sienna.environment import sienna_unavailable_reason
from tensa.engines.sienna.read import read_sienna_file
from tensa.engines.sienna.runtime import _handle_load_document
from tensa.engines.sienna.state import SiennaState
from tests._exchange import andes_case
from tests._sienna import as_it_stands
from tests._sienna_documents import awkward_document, case_with_files
from tests._whole import whole_system

_REASON = sienna_unavailable_reason()
pytestmark = [
    pytest.mark.sienna,
    pytest.mark.integration,
    pytest.mark.skipif(_REASON is not None, reason=str(_REASON)),
]

EXAMPLES = Path(__file__).parents[2] / "src" / "tensa" / "examples" / "cases"

# What the .dyr path cannot be compared on: PowerSystems has no IEEEX1, and its reader then
# leaves the stabiliser on an exciter that is none, which TENSA takes out with the exciter.
_WITHOUT = {"ieee39": ("IEEEX1", "IEEEST")}


def _files(name: str) -> tuple[Path, ...]:
    return {
        "wscc9": (EXAMPLES / "wscc9.xlsx",),
        "kundur": (andes_case("kundur/kundur_full.xlsx"),),
        "kundur-classical": (andes_case("kundur/kundur.raw"), andes_case("kundur/kundur_gencls.dyr")),
        "ieee14": (andes_case("ieee14/ieee14_full.xlsx"),),
        "ieee39": (andes_case("ieee39/ieee39_full.xlsx"),),
        "rts24": (EXAMPLES / "pglib_opf_case24_ieee_rts.m",),
    }[name]


CASES = ("wscc9", "kundur", "kundur-classical", "ieee14", "ieee39", "rts24", "awkward")


@pytest.fixture(scope="module")
def document_of(tmp_path_factory: pytest.TempPathFactory) -> Callable[[str], CaseDocument]:
    held: dict[str, dict[str, Any]] = {}

    def made(name: str) -> CaseDocument:
        if name not in held:
            folder = tmp_path_factory.mktemp(name)
            held[name] = (
                awkward_document() if name == "awkward" else case_with_files(folder, *_files(name))["document"]
            )
        document = validate_case_document(held[name])
        dropped = _WITHOUT.get(name, ())
        document.devices = [device for device in document.devices if device.kind not in dropped]
        return document

    return made


@pytest.fixture(scope="module")
def bridge() -> Iterator[JuliaBridge]:
    julia = JuliaBridge()
    julia.start()
    yield julia


@pytest.fixture()
def session(bridge: JuliaBridge, tmp_path: Path) -> Callable[[], SiennaState]:
    return lambda: SiennaState(str(tmp_path), "builder", os.getpid(), bridge)


def _opened(document: CaseDocument, folder: Path) -> OpenCase:
    case = OpenCase(workspace=folder)
    case.load_document(document)
    return case


def _from_files(state: SiennaState, document: CaseDocument, folder: Path, *, costs: bool = False) -> SiennaState:
    """``state`` with the case read from the files TENSA writes of ``document``."""
    case = OpenCase(workspace=folder)
    if costs:
        write_matpower_document(document, folder / "exchange.m")
        case.load_case(folder / "exchange.m")
        return as_it_stands(case, state)
    raw = folder / "exchange.raw"
    write_raw_document(document, raw)
    text = write_records(document).text
    dyr = folder / "exchange.dyr"
    dyr.write_text(text, encoding="utf-8")
    case.load_case(raw, [dyr] if text.strip() else None)
    return as_it_stands(case, state)


def _as_a_file_can_say_it(document: CaseDocument) -> CaseDocument:
    """The same system with the values a ``.raw`` and ``.dyr`` pair has no base for put on the
    one it has: a machine on ``mbase_mva`` and the voltage of its bus, and the whole ratio of a
    transformer on its first winding (the impedance in the file is written as if there were none
    on the second, and PowerSystems multiplies it by that one)."""
    same = document.model_copy(deep=True)
    vn = {bus.number: bus.vn_kv for bus in same.buses}
    for item in same.transformers:
        rated, at_bus = item.vn_to_kv, vn[item.to_bus]
        if rated and at_bus and rated != at_bus:
            item.tap, item.vn_to_kv = (item.tap or 1.0) * at_bus / rated, at_bus
    units = {unit.key: unit for unit in same.generators}
    machines = {device.key: device for device in same.devices if "gen" in device.refs}
    for device in same.devices:
        machine = machines.get(device.refs.get("syn", device.key))
        if machine is None:
            continue
        unit, params = units[machine.refs["gen"]], device.params
        base = unit.mbase_mva or same.base_mva or 0.0
        if device is machine and params.get("Sn"):
            size, volts = params["Sn"], vn[unit.bus] or 1.0
            z = base / size * (params.get("Vn", volts) / volts) ** 2
            for name in ("ra", "xl", "xd", "xq", "xd1", "xq1", "xd2", "xq2"):
                if name in params:
                    params[name] *= z
            for name in ("M", "D"):
                params[name] *= size / base
            params["Sn"], params["Vn"], unit.r_source_pu = base, volts, params.get("ra", 0.0)
        elif device.kind == "TGOV1" and params.get("Tn"):
            size = params["Tn"]
            params["R"] *= base / size
            params["VMAX"], params["VMIN"] = params["VMAX"] * size / base, params["VMIN"] * size / base
            params["Tn"] = base
    return same


def _farthest(first: list[complex], second: list[complex]) -> float:
    """The largest distance between the modes of two lists, each matched to the nearest left."""
    left, worst = list(second), 0.0
    for mode in first:
        nearest = min(range(len(left)), key=lambda place: abs(left[place] - mode))
        worst = max(worst, abs(left.pop(nearest) - mode))
    return worst


def _modes(state: SiennaState) -> list[complex]:
    return [complex(value.real, value.imag) for value in state.run_eig().eigenvalues]


def _same_solution(first: SiennaState, second: SiennaState, bound: float = 1e-6) -> None:
    one, two = first.run_pflow(tolerance=1e-10), second.run_pflow(tolerance=1e-10)
    assert one.converged and two.converged
    assert one.bus_voltages.keys() == two.bus_voltages.keys()
    for bus, voltage in two.bus_voltages.items():
        assert one.bus_voltages[bus] == pytest.approx(voltage, abs=bound), bus
        assert one.bus_angles[bus] == pytest.approx(two.bus_angles[bus], abs=bound), bus


def _differences(first: Any, second: Any, path: str = "") -> list[tuple[str, Any, Any]]:
    if isinstance(first, dict) and isinstance(second, dict):
        names = {**first, **second}
        return [d for n in names for d in _differences(first.get(n, "-"), second.get(n, "-"), f"{path}.{n}")]
    if isinstance(first, list) and isinstance(second, list) and len(first) == len(second):
        pairs = enumerate(zip(first, second, strict=True))
        return [d for n, (a, b) in pairs for d in _differences(a, b, f"{path}[{n}]")]
    if isinstance(first, int | float) and isinstance(second, int | float) and not isinstance(first, bool):
        return [] if math.isclose(first, second, rel_tol=1e-9, abs_tol=1e-12) else [(path, first, second)]
    return [] if first == second else [(path, first, second)]


@pytest.mark.parametrize("name", CASES)
def test_the_system_solves_as_the_one_read_from_the_files(
    name: str, document_of: Any, session: Any, tmp_path: Path
) -> None:
    document = document_of(name)
    if name == "awkward":
        # PowerSystems reads no .dyr file where a unit on a bus with machines has none.
        document.generators = [unit for unit in document.generators if unit.key != "gen:20-2"]
    built = session()
    built.load_document(document)
    assert built.keys().problems == []
    read = _from_files(session(), _as_a_file_can_say_it(document), tmp_path)
    _same_solution(built, read)
    if document.devices:
        one, two = _modes(built), _modes(read)
        assert len(one) == len(two) > 0
        assert _farthest(one, two) < 1e-4


def _solved_from_the_equations(document: CaseDocument) -> dict[int, complex]:
    """The voltages of a case by Newton's method on the document's own field descriptions, with
    nothing of an engine in it."""
    import numpy as np
    from scipy.optimize import root

    base = document.base_mva or 0.0
    live = [bus for bus in document.buses if bus.in_service and bus.type != "isolated"]
    at, vn = {bus.number: i for i, bus in enumerate(live)}, {bus.number: bus.vn_kv or 1.0 for bus in live}
    size = len(live)
    y = np.zeros((size, size), complex)

    def branch(ends: tuple[int, int], series: complex, half: complex, ratio: complex) -> None:
        i, j = at[ends[0]], at[ends[1]]
        y[i, i] += (series + half) / abs(ratio) ** 2
        y[j, j] += series + half
        y[i, j] -= series / ratio.conjugate()
        y[j, i] -= series / ratio

    for line in document.lines:
        if line.in_service and line.from_bus in at and line.to_bus in at:
            series = 1 / complex(line.r_pu or 0.0, line.x_pu or 0.0)
            branch((line.from_bus, line.to_bus), series, 0.5j * (line.b_pu or 0.0), 1 + 0j)
    for item in document.transformers:
        if item.in_service and item.from_bus in at and item.to_bus in at:
            first = (item.vn_from_kv or vn[item.from_bus]) / vn[item.from_bus]
            second = (item.vn_to_kv or vn[item.to_bus]) / vn[item.to_bus]
            # An admittance on the rating and its first voltage, on the system base and the bus's.
            own = (item.rate_mva or base) / base / first**2
            series = own / complex(item.r_pu or 0.0, item.x_pu or 0.0)
            turned = np.exp(1j * np.radians(item.shift_deg or 0.0))
            ratio = complex((item.tap or 1.0) * first / second * turned)
            branch((item.from_bus, item.to_bus), series, 0.5j * (item.b_pu or 0.0) * own, ratio)
    for shunt in document.shunts:
        if shunt.in_service and shunt.bus in at:
            y[at[shunt.bus], at[shunt.bus]] += complex(shunt.g_mw or 0.0, shunt.b_mvar or 0.0) / base
    given = np.zeros(size, complex)
    volts, angles = np.ones(size), np.zeros(size)
    for unit in document.generators:
        if unit.in_service:
            given[at[unit.bus]] += (unit.p_mw or 0.0) / base
            volts[at[unit.bus]] = unit.v_set_pu
    slack = next(i for i, bus in enumerate(live) if bus.type == "ref")
    angles[:] = np.radians(live[slack].angle_deg or 0.0)
    turning = [i for i in range(size) if i != slack]
    free = [i for i, bus in enumerate(live) if bus.type == "pq"]

    def drawn(v: Any) -> Any:
        total = np.zeros(size, complex)
        for load in document.loads:
            if load.in_service and load.bus in at:
                here = v[at[load.bus]]
                p, q = (load.zip.p, load.zip.q) if load.zip else ([0, 0, 1], [0, 0, 1])
                part = [z * here**2 + i * here + s for z, i, s in (p, q)]
                total[at[load.bus]] += complex((load.p_mw or 0.0) * part[0], (load.q_mvar or 0.0) * part[1]) / base
        return total

    def phasors(x: Any) -> Any:
        v, a = volts.copy(), angles.copy()
        a[turning], v[free] = x[: len(turning)], x[len(turning) :]
        return v * np.exp(1j * a)

    def mismatch(x: Any) -> Any:
        u = phasors(x)
        s = u * np.conj(y @ u) - given + drawn(np.abs(u))
        return np.concatenate([s.real[turning], s.imag[free]])

    found = root(mismatch, np.concatenate([angles[turning], volts[free]]), tol=1e-13)
    assert np.abs(mismatch(found.x)).max() < 1e-11
    return {number: complex(phasors(found.x)[i]) for number, i in at.items()}


def test_the_awkward_case_solves_as_its_equations_say(document_of: Any, session: Any) -> None:
    document = document_of("awkward")
    expected = _solved_from_the_equations(document)
    state = session()
    state.load_document(document)
    found = state.run_pflow(tolerance=1e-10)
    assert found.converged
    for bus, phasor in expected.items():
        assert cmath.rect(found.bus_voltages[bus], found.bus_angles[bus]) == pytest.approx(phasor, abs=1e-6), bus


@pytest.mark.parametrize("name", CASES)
def test_every_key_is_the_document_s(name: str, document_of: Any, session: Any) -> None:
    document = document_of(name)
    built = session()
    built.load_document(document)
    own = {
        record.key
        for field in ("buses", "lines", "transformers", "generators", "loads", "shunts", "devices")
        for record in getattr(document, field)
    }
    # The shares of a load are a field of it, and an element of their own to a client.
    own |= {split_key(load.key) for load in document.loads if load.zip is not None}
    assert {entry.key for entry in built.keys().entries()} <= own
    held = {entry.key for entry in built.keys().entries()}
    for field in ("buses", "lines", "transformers", "generators", "loads", "shunts"):
        assert {record.key for record in getattr(document, field)} <= held, field


@pytest.mark.parametrize("network", ["copper_plate", "dc", "ac"])
def test_a_dispatch_costs_the_same(network: str, document_of: Any, session: Any, tmp_path: Path) -> None:
    document = document_of("rts24")
    built = session()
    built.load_document(document)
    read = _from_files(session(), document, tmp_path, costs=True)
    one, two = built.run_dispatch(network), read.run_dispatch(network)
    assert one.objective_check_per_h == pytest.approx(two.objective_check_per_h, rel=1e-6)
    assert one.objective_per_h == pytest.approx(two.objective_per_h, rel=1e-6)


def test_a_commitment_costs_the_same(document_of: Any, session: Any, tmp_path: Path) -> None:
    document = document_of("rts24")
    built = session()
    built.load_document(document)
    read = _from_files(session(), document, tmp_path, costs=True)
    one, two = (state.run_uc("copper_plate", 4, 60, [0.6, 0.8, 1.0, 0.7]) for state in (built, read))
    assert one.objective == pytest.approx(two.objective, rel=1e-6)


@pytest.mark.parametrize("name", [*CASES, "solar"])
def test_the_file_reads_back_as_the_document(name: str, document_of: Any, bridge: JuliaBridge, tmp_path: Path) -> None:
    if name == "solar":
        made = case_with_files(tmp_path / "solar", andes_case("ieee14/ieee14_solar.xlsx"))
        document = validate_case_document(made["document"])
    else:
        document = document_of(name)
    path = tmp_path / "out.json"
    write_sienna_file(document, path, bridge=bridge)
    assert not list(tmp_path.glob(".sienna-*/file/*"))
    back = read_sienna_file(path)
    first = document.model_dump(mode="json", by_alias=True)
    second = back.model_dump(mode="json", by_alias=True)
    if document.source is None:
        second["source"] = None
    assert [d for d in _differences(first, second) if not d[0].startswith(".notes")] == []


@pytest.mark.parametrize("seed", range(5))
def test_a_whole_system_written_opens_again(seed: int, bridge: JuliaBridge, tmp_path: Path) -> None:
    document = open_case(whole_system(seed)).document
    path = tmp_path / "out.json"
    write_sienna_file(document, path, bridge=bridge)
    first = document.model_dump(mode="json", by_alias=True)
    second = read_case_file(path).held.document.model_dump(mode="json", by_alias=True)
    differ = [d for d in _differences(first, second) if not d[0].startswith((".notes", ".source"))]
    assert differ == []


@pytest.mark.parametrize("name", ["awkward", "kundur"])
def test_a_file_without_what_tensa_kept_is_the_same_network(
    name: str, document_of: Any, session: Any, bridge: JuliaBridge, tmp_path: Path
) -> None:
    """Another program can drop what is in ``ext``. The System is then all there is, and what
    is read of it, built again, solves as the case did."""
    import json

    document = document_of(name)
    path = tmp_path / "out.json"
    write_sienna_file(document, path, bridge=bridge)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["internal"]["ext"] = None
    for component in data["data"]["components"]:
        if "ext" in component:
            component["ext"] = {}
    bare = tmp_path / "bare.json"
    bare.write_text(json.dumps(data), encoding="utf-8")
    first, second = session(), session()
    first.load_document(document)
    second.load_document(read_sienna_file(bare))
    _same_solution(first, second)
    assert _farthest(_modes(first), _modes(second)) < 1e-4


def test_what_was_edited_is_what_runs(document_of: Any, session: Any, tmp_path: Path) -> None:
    document = document_of("awkward")
    case = _opened(document, tmp_path)
    idx = {entry.key: (entry.kind, entry.idx) for entry in case.topology_snapshot().loads}
    lines = {entry.key: (entry.kind, entry.idx) for entry in case.topology_snapshot().lines}
    state = as_it_stands(case, session())
    before = state.run_pflow().bus_voltages[50]
    case.edit_element(*idx["load:50-1"], {"p0": 0.2})
    case.edit_element(*lines["branch:10-30-2"], {"u": 0})
    case.add_element("Shunt", {"bus": 50, "g": 0.0, "b": 0.04})
    case.delete_element(*idx["load:50-B"])
    held = as_it_stands(case, state).case_document()
    # Both are per unit of the 50 MVA of the case, and the shunt of the 33 kV of its bus.
    assert next(load.p_mw for load in held.loads if load.key == "load:50-1") == pytest.approx(10.0)
    assert [shunt.b_mvar for shunt in held.shunts if shunt.bus == 50] == [pytest.approx(2.0)]
    assert "load:50-B" not in {load.key for load in held.loads}
    # The document that was given is as it was.
    assert next(load.p_mw for load in document.loads if load.key == "load:50-1") == 12.0
    afresh = session()
    afresh.load_document(held)
    _same_solution(state, afresh, 1e-9)
    for _ in range(4):
        case.undo_last_edit()
    assert as_it_stands(case, state).run_pflow().bus_voltages[50] == pytest.approx(before, abs=1e-9)


def test_a_unit_holds_the_voltage_it_is_given(
    document_of: Any, session: Any, bridge: JuliaBridge, tmp_path: Path
) -> None:
    document = document_of("awkward")
    given = {"id": "9", "p_mw": 2.0, "q_mvar": 1.5, "mbase_mva": 10.0}
    # One beside a unit that holds the voltage, and one on a bus that none is held at.
    document.generators += [
        GeneratorRecord.model_validate({**given, "key": f"gen:{bus}-9", "bus": bus}) for bus in (20, 50)
    ]
    state = session()
    state.load_document(document)
    result = state.run_pflow()
    powers = {key: result.generator_outputs[idx].q for idx, key in result.keys["generator"].items()}
    assert powers["gen:20-9"] == pytest.approx(1.5) and powers["gen:50-9"] == pytest.approx(1.5)
    assert result.bus_voltages[20] == pytest.approx(1.02)
    held = document.model_copy(deep=True)
    next(unit for unit in held.generators if unit.key == "gen:50-9").v_set_pu = 1.005
    # The type of the bus says whether a voltage is held there. With none held, a set point is not
    # used, and that is said.
    state.load_document(held)
    assert state.run_pflow().bus_voltages[50] == pytest.approx(result.bus_voltages[50], abs=1e-9)
    assert any("gen:50-9" in note and "set point is not used" in note for note in state.notes)
    next(bus for bus in held.buses if bus.number == 50).type = "pv"
    state.load_document(held)
    assert state.run_pflow().bus_voltages[50] == pytest.approx(1.005)
    state.load_document(document)
    assert state.run_pflow().bus_voltages[50] == pytest.approx(result.bus_voltages[50], abs=1e-9)

    path = tmp_path / "beside.json"
    notes = write_sienna_file(document, path, bridge=bridge)
    assert any("gen:20-9" in note and "no field for that" in note for note in notes)
    assert not any("gen:50-9" in note and "no field for that" in note for note in notes)
    back = read_sienna_file(path)
    assert [(u.key, u.v_set_pu, u.q_mvar) for u in back.generators] == [
        (u.key, u.v_set_pu, u.q_mvar) for u in document.generators
    ]


def test_a_study_copy_leaves_the_session_alone(document_of: Any, session: Any) -> None:
    state = session()
    state.load_document(document_of("awkward"))
    copy = state.study_copy()
    copy.set_in_system([("load:40-1", "in_service", False)])
    assert copy.run_pflow().bus_voltages[40] != pytest.approx(state.run_pflow().bus_voltages[40], abs=1e-4)
    assert [entry.key for entry in copy.keys().entries()] == [entry.key for entry in state.keys().entries()]


def test_a_run_with_a_fault_and_a_trip_is_that_of_the_files(document_of: Any, session: Any, tmp_path: Path) -> None:
    document = document_of("kundur")
    built = session()
    built.load_document(document)
    read = _from_files(session(), document, tmp_path)
    answers = []
    for state in (built, read):
        assert state.run_pflow(tolerance=1e-10).converged
        state.go_through(
            [
                {"kind": "bus_fault", "bus": "bus:8", "t_on": 0.1, "t_clear": 0.15, "r_pu": 0.0, "x_pu": 0.05},
                {"kind": "branch_trip", "target": "branch:7-8-1", "t": 0.15},
            ]
        )
        answers.append(state.run_tds(tf=1.0, h=0.01))
    assert all(answer["converged"] for answer in answers)
    one, two = ({v["name"]: v["values"][-1] for v in answer["traces"]["variables"]} for answer in answers)
    assert one.keys() == two.keys()
    assert max(abs(one[name] - two[name]) for name in one) < 1e-5


def test_models_sienna_has_not_are_left_out_and_named(document_of: Any, session: Any) -> None:
    state = session()
    state.load_document(document_of("kundur"))
    assert {row["model"] for row in state.left_out} == {"EXDC2"} and len(state.left_out) == 4
    there, gone = state.dynamic_records()
    assert {"GENROU"} <= {row["model"] for row in there if row["bus"] == 3}
    assert "EXDC2" not in {row["model"] for row in there}
    assert sorted((row["model"], row["bus"]) for row in gone) == [("EXDC2", bus) for bus in (1, 2, 3, 4)]
    # The case keeps them.
    assert "gen:3-1/exciter" in {entry.key for entry in state.keys().entries()}


def test_the_models_refused_before_julia_starts_are_those_the_builder_leaves_out(
    document_of: Any, session: Any
) -> None:
    """Every kind of the language Sienna has no equations for, each as a device of one case."""
    document = document_of("kundur")
    records = {"Bus", "Line", "PQ", "PV", "Shunt", "Slack"}
    others = [kind for kind in kinds() if kind not in DYR_MODELS | records and kind != "TGOV1N"]
    document.devices += [
        DeviceRecord(
            key=f"other:{kind}", kind=kind, refs={"bus": "bus:1"} if kind in SWITCHED_SHUNTS else {}
        )
        for kind in others
    ]
    state = session()
    state.load_document(document)
    ours = [row["model"] for row in lacking_devices(document)]
    assert sorted(row["model"] for row in state.left_out) == sorted(ours)
    assert "ESST3A" in ours and "IEEET1" in ours
    assert not {*SWITCHED_SHUNTS, "BusFreq"} & set(ours)


def test_what_no_system_can_be_made_of_is_refused(document_of: Any, session: Any) -> None:
    state = session()
    document = document_of("awkward")
    document.base_mva = None
    with pytest.raises(CaseDocumentError, match="no system MVA base"):
        state.load_document(document)
    document = document_of("awkward")
    document.lines[0].x_pu = None
    with pytest.raises(SiennaError, match="branch:10-30-1"):
        state.load_document(document)


def test_a_dispatch_names_the_units_without_a_cost(document_of: Any, session: Any) -> None:
    state = session()
    state.load_document(document_of("ieee14"))
    with pytest.raises(ElementValidationError, match="gen:1-1"):
        state.run_dispatch("copper_plate")


def test_the_awkward_case_has_a_dispatch(document_of: Any, session: Any) -> None:
    """Two units, one quadratic at 0.01 P^2 + 18 P + 120 and one of pieces that costs 18.67 a
    MWh up to 20 MW and 25.5 above. The load is 48.2 MW with what the shunt draws."""
    state = session()
    state.load_document(document_of("awkward"))
    found = state.run_dispatch("copper_plate")
    by_key = {found.keys["generator"][str(idx)]: unit for idx, unit in found.generators.items()}
    grid, plant = (by_key[key].p_mw for key in ("gen:10-G1", "gen:20-1"))
    assert grid + plant == pytest.approx(48.2, abs=1e-4)
    # The quadratic passes the slope of the first piece at 33.3 MW, which leaves 14.87 MW.
    assert grid == pytest.approx(100 / 3, abs=1e-2)
    cost = 0.01 * grid**2 + 18 * grid + 120 + 200 + (480 - 200) / 15 * (plant - 5)
    assert found.objective_check_per_h == pytest.approx(cost, rel=1e-6)


def test_the_handler_takes_the_document_as_data(document_of: Any, session: Any) -> None:
    from tensa.engines.sienna.runtime import _HANDLERS

    state = session()
    data = document_of("wscc9").model_dump(mode="json", by_alias=True)
    answer = _HANDLERS["load_document"](state, {"document": data})
    assert set(answer) == {"notes", "dynamics_notes", "left_out"}
    assert state.held.document.model_dump(mode="json", by_alias=True) == data
    listed = [(row.key, row.model) for row in state.case_document().dynamics]
    assert listed == [(device["key"], device["kind"]) for device in data["devices"] if "gen" in device["refs"]]
    with pytest.raises(CaseDocumentError, match="buses"):
        _HANDLERS["load_document"](state, {"document": {**data, "buses": "none"}})


def test_a_load_says_what_differs_of_the_network_and_of_the_dynamics(
    document_of: Any, session: Any
) -> None:
    """Two lists, since the notes on the dynamic models belong to the runs that use them only."""
    document = document_of("ieee39")
    machine = next(device for device in document.devices if device.kind == "GENROU")
    exciter = {"key": f"{machine.key}/other", "kind": "ESST3A", "refs": {"syn": machine.key}, "params": {}}
    shunt = {
        "key": "shuntsw:1", "kind": "ShuntSw", "refs": {"bus": "bus:4"},
        "params": {"g": 0.0, "b": 0.25, "gs": [0.0], "bs": [0.1], "ns": [2], "vref": 1.0, "dv": 0.05},
    }  # fmt: skip
    data = document.model_dump(mode="json", by_alias=True)
    plain = _handle_load_document(session(), {"document": data})
    data["devices"] += [exciter, shunt]
    state = session()
    answer = _handle_load_document(state, {"document": data})
    more = [note for note in answer["notes"] if note not in plain["notes"]]
    assert len(more) == 1
    assert "shuntsw:1" in more[0] and "fixed" in more[0] and "ANDES switches their blocks" in more[0]
    dynamic = [note for note in answer["dynamics_notes"] if note not in plain["dynamics_notes"]]
    assert len(dynamic) == 1 and "ESST3A" in dynamic[0]
    # The next load says its own only.
    data = document.model_dump(mode="json", by_alias=True)
    again = _handle_load_document(state, {"document": data})
    assert again["notes"] == plain["notes"]
    assert again["dynamics_notes"] == plain["dynamics_notes"]


def test_a_file_goes_where_it_can(document_of: Any, bridge: JuliaBridge, tmp_path: Path) -> None:
    document = document_of("wscc9")
    with pytest.raises(CaseSaveError, match="json"):
        write_sienna_file(document, tmp_path / "case.raw", bridge=bridge)
    with pytest.raises(CaseSaveError, match="folder"):
        write_sienna_file(document, tmp_path / "none" / "case.json", bridge=bridge)
