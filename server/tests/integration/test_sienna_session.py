"""A Sienna session holds TENSA's case: it opens every kind of file, keeps every kind of element,
and saves, restores and exports what it holds. One Julia in this process and no worker."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from tensa.core.errors import EngineUnavailableError, UnsupportedModelsError
from tensa.core.worker import _handle_export_bundle
from tensa.engines.case_doc import CaseDocument
from tensa.engines.open_file import read_case_file
from tensa.engines.registry import engine_unavailable_reason
from tensa.engines.sienna.bridge import JuliaBridge
from tensa.engines.sienna.dyr_models import unfinished_units
from tensa.engines.sienna.exchange import export_exchange
from tensa.engines.sienna.state import SiennaState
from tests._alike import RUNTIMES, states
from tests._dynamic_kinds import network
from tests._exchange import andes_case
from tests._whole import whole_system
from tests.integration.test_whole_systems_exported import WRITERS, _again, _case

pytestmark = [pytest.mark.sienna, pytest.mark.integration]

Session = Callable[[], SiennaState]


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
def session(bridge: JuliaBridge, tmp_path: Path) -> Session:
    return lambda: SiennaState(str(tmp_path), "session", os.getpid(), bridge)


def _voltages(state: SiennaState) -> dict[str, float]:
    found = state.run_pflow(tolerance=1e-10)
    assert found.converged
    return {found.keys["bus"][str(idx)]: v for idx, v in found.bus_voltages.items()}


@pytest.mark.parametrize("form", WRITERS)
def test_every_kind_of_file_opens(form: str, session: Session, tmp_path: Path) -> None:
    document = _case(form, 3)
    path, beside = _again(form, document, tmp_path)
    state = session()
    state.load_case(path, beside, "drop")
    folder = tmp_path / "other"
    folder.mkdir()
    held = states(document, folder)["pandapower"]
    solved = RUNTIMES["pandapower"]().dispatch(held, "run_pflow", {}, None, None, None)
    expected = {solved["keys"]["bus"][str(idx)]: v for idx, v in solved["bus_voltages"].items()}
    # A file of ANDES has the voltages of its equations, with 1e-8 pu added to every branch.
    assert _voltages(state) == pytest.approx(expected, abs=1e-6)


def test_a_model_sienna_has_none_of_stays_in_the_case(session: Session, tmp_path: Path) -> None:
    """Shown, named, saved and exported, and changed as any other."""
    state = session()
    document = whole_system(5)
    topology = state.load_document(document, "drop")
    pss = next(device for device in document.devices if device.kind == "EXDC2")
    assert pss.key in {entry.key for entry in topology.controllers}
    row = next(entry for entry in topology.controllers if entry.key == pss.key)
    state.edit_element(row.kind, row.idx, {"KA": 41.0})
    path = tmp_path / "kept.xlsx"
    state.save_case("tensa", str(path))
    assert next(d for d in read_case_file(path).held.document.devices if d.key == pss.key).params["KA"] == 41.0
    assert pss.key in {item["key"] for item in export_exchange(state)["document"]["devices"]}


def test_a_snapshot_and_a_bundle_bring_the_case_back(session: Session, tmp_path: Path) -> None:
    state = session()
    state.load_document(whole_system(1), "drop")
    before = _voltages(state)
    state.save_snapshot("before")
    load = state.topology_snapshot().loads[0]
    state.delete_element(load.kind, load.idx)
    changed = _voltages(state)
    assert changed != pytest.approx(before, abs=1e-6)
    packed = _handle_export_bundle(state, {})
    state.restore_snapshot("before")
    assert _voltages(state) == pytest.approx(before, abs=1e-9)
    state.import_bundle(packed)
    assert _voltages(state) == pytest.approx(changed, abs=1e-9)


def test_what_happens_in_the_case_happens_in_a_run(session: Session, tmp_path: Path) -> None:
    trip = {"key": "event:1", "kind": "branch_trip", "target": "branch:8-9-1", "t": 0.05}
    document = read_case_file(andes_case("kundur/kundur_full.xlsx")).held.document
    with_event, given = session(), session()
    for state, events in ((with_event, [trip]), (given, [])):
        path = tmp_path / f"{len(events)}.tensa.json"
        told = document.model_copy(update={"events": events})
        path.write_text(told.model_dump_json(by_alias=True), encoding="utf-8")
        state.load_case(path, [], "drop")
    assert [item["kind"] for item in export_exchange(with_event)["acting"]] == ["branch_trip"]
    given.add_neutral_disturbance({name: trip[name] for name in ("kind", "target", "t")})
    ends = []
    for state in (with_event, given):
        assert state.run_pflow().converged
        run = state.run_tds(tf=0.3)
        ends.append({trace["name"]: trace["values"][-1] for trace in run["traces"]["variables"]})
    assert ends[0] == pytest.approx(ends[1], abs=1e-9)
    assert abs(ends[0]["voltage|bus:8"] - given.run_pflow().bus_voltages[8]) > 1e-3


def test_a_bus_that_is_off_has_no_voltage(session: Session) -> None:
    state = session()
    state.load_document(whole_system(1), "drop")
    unsolved = state.operating_point()
    solved = state.run_pflow()
    for result in (unsolved, solved):
        told = {result.keys["bus"][str(idx)] for idx in result.bus_voltages}
        assert told == {bus.key for bus in whole_system(1).buses if bus.in_service}
        assert set(result.bus_angles) == set(result.bus_voltages)


def _run(state: SiennaState, document: CaseDocument, handling: str) -> tuple[list[str], int]:
    """The notes of a run and the number of states, after a run that stays where it starts."""
    state.load_document(document, handling)
    assert state.run_pflow(tolerance=1e-10).converged
    run = state.run_tds(tf=0.5)
    assert run["converged"]
    for trace in run["traces"]["variables"]:
        if trace["name"].startswith("voltage|"):
            assert max(trace["values"]) - min(trace["values"]) < 1e-3, trace["name"]
    modes = len(state.run_eig().eigenvalues)
    return [*run["notes"], *state.eig_notes], modes


def test_a_converter_with_its_controls_runs(session: Session) -> None:
    whole = network("REECB1", ("REGCA1", "REECB1", "REPCA1"))
    notes, states_of_all = _run(session(), whole, "refuse")
    assert not any("constant power" in note for note in notes)
    _notes, states_of_machine = _run(session(), network("REGCA1", ("REGCA1",)), "drop")
    assert states_of_all > states_of_machine


@pytest.mark.parametrize("models", [("REGCA1",), ("REGCA1", "REECB1"), ("REGCA1", "REECA1", "REPCA1")])
def test_a_unit_that_lacks_a_model_is_refused_or_gives_a_constant_power(
    models: tuple[str, ...], session: Session
) -> None:
    document = network(models[-1], models)
    (unit,) = unfinished_units(document)
    with pytest.raises(UnsupportedModelsError) as refused:
        session().load_document(document)
    assert unit.said in str(refused.value)
    state = session()
    notes, _states = _run(state, document, "drop")
    said = [note for note in notes if "source of constant power" in note]
    assert len(said) == 2 and all("bus 2, id 1" in note and "80.0 MW" in note for note in said)
    # What the builder leaves out is what is refused before Julia starts.
    told = " ".join(state.dynamics_notes)
    keys = {device.key for device in document.devices if device.refs.get("gen") != "gen:1-1"}
    assert len(keys) == len(models) and all(key in told for key in keys)
