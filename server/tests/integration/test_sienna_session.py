"""A case as TENSA has it open, run in Sienna: whatever kind of file it came from and whatever was
done to it, each run is of the case as it stands. One Julia in this process and no worker."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from tensa.core.errors import EngineUnavailableError
from tensa.core.open_case import OpenCase
from tensa.core.worker import HANDLERS
from tensa.engines.case_doc import CaseDocument
from tensa.engines.open_file import read_case_file
from tensa.engines.registry import engine_unavailable_reason
from tensa.engines.sienna.bridge import JuliaBridge
from tensa.engines.sienna.dyr_models import unfinished_units
from tensa.engines.sienna.state import SiennaState
from tests._alike import RUNTIMES, states
from tests._dynamic_kinds import network
from tests._exchange import andes_case
from tests._sienna import as_it_stands
from tests._whole import whole_system
from tests.integration.test_whole_systems_exported import WRITERS, _again, _case

pytestmark = [pytest.mark.sienna, pytest.mark.integration]

Engine = Callable[[], SiennaState]


@pytest.fixture(scope="module")
def bridge() -> Iterator[JuliaBridge]:
    reason = engine_unavailable_reason("sienna")
    if reason is not None:
        pytest.skip(reason)
    started = JuliaBridge()
    try:
        started.start()
    except EngineUnavailableError as exc:
        pytest.skip(str(exc))
    yield started


@pytest.fixture
def engine(bridge: JuliaBridge, tmp_path: Path) -> Engine:
    return lambda: SiennaState(str(tmp_path), "session", os.getpid(), bridge)


def _voltages(state: SiennaState) -> dict[str, float]:
    found = state.run_pflow(tolerance=1e-10)
    assert found.converged
    return {found.keys["bus"][str(idx)]: v for idx, v in found.bus_voltages.items()}


@pytest.mark.parametrize("form", WRITERS)
def test_every_kind_of_file_opens(form: str, engine: Engine, tmp_path: Path) -> None:
    document = _case(form, 3)
    path, beside = _again(form, document, tmp_path)
    case = OpenCase(workspace=tmp_path)
    case.load_case(path, beside)
    folder = tmp_path / "other"
    folder.mkdir()
    held = states(document, folder)["pandapower"]
    solved = RUNTIMES["pandapower"]().dispatch(held, "run_pflow", {}, None, None, None)
    expected = {solved["keys"]["bus"][str(idx)]: v for idx, v in solved["bus_voltages"].items()}
    # A file of ANDES has the voltages of its equations, with 1e-8 pu added to every branch.
    assert _voltages(as_it_stands(case, engine())) == pytest.approx(expected, abs=1e-6)


def test_a_model_sienna_has_none_of_stays_in_the_case(engine: Engine, tmp_path: Path) -> None:
    """Changed and saved as any other, and named by the engine that leaves it out."""
    case = OpenCase(workspace=tmp_path)
    document = whole_system(5)
    topology = case.load_document(document)
    lacking = next(device for device in document.devices if device.kind == "EXDC2")
    row = next(entry for entry in topology.controllers if entry.key == lacking.key)
    case.edit_element(row.kind, row.idx, {"KA": 41.0})
    state = as_it_stands(case, engine())
    assert "EXDC2" in {left["model"] for left in state.left_out}
    assert any(lacking.key in note for note in state.dynamics_notes)
    path = tmp_path / "kept.xlsx"
    case.save_case("tensa", str(path))
    kept = {device.key: device for device in read_case_file(path).held.document.devices}
    assert kept[lacking.key].params["KA"] == 41.0


def test_a_snapshot_and_a_bundle_bring_the_case_back(engine: Engine, tmp_path: Path) -> None:
    case, state = OpenCase(workspace=tmp_path), engine()
    case.load_document(whole_system(1))
    before = _voltages(as_it_stands(case, state))
    case.save_snapshot("before")
    load = case.topology_snapshot().loads[0]
    case.delete_element(load.kind, load.idx)
    changed = _voltages(as_it_stands(case, state))
    assert changed != pytest.approx(before, abs=1e-6)
    packed = HANDLERS["export_bundle"](case, {})
    case.restore_snapshot("before")
    assert _voltages(as_it_stands(case, state)) == pytest.approx(before, abs=1e-9)
    case.import_bundle(packed)
    assert _voltages(as_it_stands(case, state)) == pytest.approx(changed, abs=1e-9)


def test_what_happens_in_the_case_happens_in_a_run(engine: Engine, tmp_path: Path) -> None:
    trip = {"key": "event:1", "kind": "branch_trip", "target": "branch:8-9-1", "t": 0.05}
    document = read_case_file(andes_case("kundur/kundur_full.xlsx")).held.document
    with_event, given = OpenCase(workspace=tmp_path), OpenCase(workspace=tmp_path)
    for case, events in ((with_event, [trip]), (given, [])):
        path = tmp_path / f"{len(events)}.tensa.json"
        told = document.model_copy(update={"events": events})
        path.write_text(told.model_dump_json(by_alias=True), encoding="utf-8")
        case.load_case(path)
    assert [item["kind"] for item in with_event.exchange()["acting"]] == ["branch_trip"]
    given.add_neutral_disturbance({name: trip[name] for name in ("kind", "target", "t")})
    ends = []
    for case in (with_event, given):
        state = as_it_stands(case, engine())
        solved = state.run_pflow()
        assert solved.converged
        run = state.run_tds(tf=0.3)
        ends.append({trace["name"]: trace["values"][-1] for trace in run["traces"]["variables"]})
    assert ends[0] == pytest.approx(ends[1], abs=1e-9)
    assert abs(ends[0]["voltage|bus:8"] - solved.bus_voltages[8]) > 1e-3


def test_a_bus_that_is_off_has_no_voltage(engine: Engine) -> None:
    state = engine()
    state.load_document(whole_system(1))
    result = state.run_pflow()
    told = {result.keys["bus"][str(idx)] for idx in result.bus_voltages}
    assert told == {bus.key for bus in whole_system(1).buses if bus.in_service}
    assert set(result.bus_angles) == set(result.bus_voltages)


def _run(state: SiennaState, document: CaseDocument) -> tuple[list[str], int]:
    """The notes of a run and the number of states, after a run that stays where it starts."""
    state.load_document(document)
    assert state.run_pflow(tolerance=1e-10).converged
    run = state.run_tds(tf=0.5)
    assert run["converged"]
    for trace in run["traces"]["variables"]:
        if trace["name"].startswith("voltage|"):
            assert max(trace["values"]) - min(trace["values"]) < 1e-3, trace["name"]
    modes = len(state.run_eig().eigenvalues)
    return [*run["notes"], *state.eig_notes], modes


def test_a_converter_with_its_controls_runs(engine: Engine) -> None:
    whole = network("REECB1", ("REGCA1", "REECB1", "REPCA1"))
    notes, states_of_all = _run(engine(), whole)
    assert not any("Without a dynamic model" in note for note in notes)
    _notes, states_of_machine = _run(engine(), network("REGCA1", ("REGCA1",)))
    assert states_of_all > states_of_machine


@pytest.mark.parametrize("models", [("REGCA1",), ("REGCA1", "REECB1"), ("REGCA1", "REECA1", "REPCA1")])
def test_a_unit_that_lacks_a_model_gives_a_constant_power_and_is_named(
    models: tuple[str, ...], engine: Engine
) -> None:
    document = network(models[-1], models)
    (unit,) = unfinished_units(document)
    state = engine()
    notes, _states = _run(state, document)
    assert unit.said in [left.get("why") for left in state.left_out]
    said = [note for note in notes if note.startswith("Without a dynamic model in this run: ")]
    # Once of the run and once of the modes.
    assert len(said) == 2 and all("gen:2-1" in note for note in said)
    # What the builder leaves out is what is refused before Julia starts.
    told = " ".join(state.dynamics_notes)
    keys = {device.key for device in document.devices if device.refs.get("gen") != "gen:1-1"}
    assert len(keys) == len(models) and all(key in told for key in keys)
