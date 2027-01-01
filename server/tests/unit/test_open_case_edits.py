"""The open case is changed with no engine in it, and a run is of the case as it stands.

The run is Sienna's, over the stand-in for Julia of ``tests/_sienna.py``: what matters here is
that an engine is given the changed case, whichever engine it is.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import pytest

from tensa.core.disturbance import FaultSpec, ToggleSpec
from tensa.core.errors import (
    DisturbanceValidationError,
    ElementHasDependentsError,
    ElementNotFoundError,
    ElementValidationError,
    NoCaseLoadedError,
    SiennaError,
    SystemAlreadyLoadedError,
)
from tensa.core.open_case import OpenCase
from tensa.core.worker import HANDLERS
from tensa.engines.language.fill import FillError
from tensa.engines.sienna.state import SiennaState
from tests._sienna import StandInBridge, as_it_stands

pytestmark = pytest.mark.unit

_SPEC = importlib.util.find_spec("andes")
_CASES = Path(str(_SPEC.origin)).parent / "cases" if _SPEC is not None else Path()

# Edits of every kind, as the worker is asked for them.
_EDITS: list[tuple[str, dict[str, Any]]] = [
    ("add_element", {"model": "PQ", "params": {"bus": 7, "p0": 0.1, "q0": 0.05}}),
    ("edit_element", {"model": "PQ", "idx": "PQ_1", "params": {"p0": 11.0, "q0": 0.5}}),
    ("add_element", {"model": "Bus", "params": {"idx": 11, "Vn": 230.0, "name": "new"}}),
    ("add_element", {"model": "Line", "params": {"bus1": 7, "bus2": 11, "r": 0.01, "x": 0.1}}),
    ("add_element", {"model": "Shunt", "params": {"bus": 11, "g": 0.0, "b": 0.2}}),
    ("edit_element", {"model": "GENROU", "idx": "GENROU_1", "params": {"M": 100.0}}),
    ("undo_last_edit", {}),
    ("redo_edit", {}),
    ("fill_values", {"values": {"gen:1-1": {"p_min_mw": 10.0}}}),
    ("delete_element", {"model": "Bus", "idx": 11, "cascade": True}),
    ("undo_last_edit", {}),
    ("undo_last_edit", {}),
]


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    if _SPEC is None:
        pytest.skip("the cases are ANDES's")
    for name in ("kundur.raw", "kundur_full.dyr", "kundur_full.xlsx"):
        (tmp_path / name).write_bytes((_CASES / "kundur" / name).read_bytes())
    return tmp_path


@pytest.fixture
def case(workspace: Path) -> OpenCase:
    return OpenCase(workspace=workspace, session_id="s1")


@pytest.fixture
def loaded(case: OpenCase, workspace: Path) -> OpenCase:
    case.load_case(workspace / "kundur.raw")
    return case


@pytest.fixture
def engine(workspace: Path) -> SiennaState:
    return SiennaState(str(workspace), "s2", None, bridge=StandInBridge())  # type: ignore[arg-type]


def _built(engine: SiennaState) -> list[dict[str, Any]]:
    """The documents the engine built a System of, in order."""
    bridge = engine._bridge  # noqa: SLF001
    assert isinstance(bridge, StandInBridge)
    return bridge.documents()


def test_every_edit_goes_back_and_comes_again(
    case: OpenCase, workspace: Path, engine: SiennaState
) -> None:
    case.load_case(workspace / "kundur.raw", [workspace / "kundur_full.dyr"])
    after = [case.held]
    for op, args in _EDITS:
        if op in ("undo_last_edit", "redo_edit"):
            continue
        HANDLERS[op](case, args)
        after.append(case.held)
        given, mine = as_it_stands(case, engine).case_document(), case.case_document()
        # The engine adds what it has to say of the case to the notes, and nothing else.
        assert given.model_copy(update={"notes": mine.notes}) == mine, (op, args)
    for held in reversed(after[:-1]):
        case.undo_last_edit()
        assert (case.held.document, case.held.handles) == (held.document, held.handles)
    assert case.topology_snapshot().undo is None
    for held in after[1:]:
        case.redo_edit()
        assert (case.held.document, case.held.handles) == (held.document, held.handles)
    assert case.topology_snapshot().redo is None


@pytest.mark.parametrize(
    ("op", "args", "error"),
    [
        ("add_element", {"model": "Nothing", "params": {}}, ElementValidationError),
        ("add_element", {"model": "PQ", "params": {"bus": 99, "p0": 1.0, "q0": 1.0}}, ElementValidationError),
        ("add_element", {"model": "PQ", "params": {"bus": 7, "p0": 1.0, "wrong": 1.0}}, ElementValidationError),
        ("edit_element", {"model": "PQ", "idx": "x", "params": {"p0": 0.5}}, ElementNotFoundError),
        ("edit_element", {"model": "PQ", "idx": "PQ_1", "params": {"p0": "much"}}, ElementValidationError),
        ("delete_element", {"model": "Bus", "idx": 7}, ElementHasDependentsError),
        ("delete_element", {"model": "PQ", "idx": "x"}, ElementNotFoundError),
        ("undo_last_edit", {}, ElementValidationError),
        ("redo_edit", {}, ElementValidationError),
        ("fill_values", {"values": {"gen:1-1": {"colour": 1.0}}}, FillError),
        ("fill_values", {"values": {}}, ElementValidationError),
    ],
)
def test_an_edit_that_will_not_do_changes_nothing(
    loaded: OpenCase, op: str, args: dict[str, Any], error: type[Exception]
) -> None:
    before = loaded.held
    with pytest.raises(error):
        HANDLERS[op](loaded, args)
    assert loaded.held is before


def test_the_next_run_is_of_the_case_as_it_stands(loaded: OpenCase, engine: SiennaState) -> None:
    as_it_stands(loaded, engine).run_pflow()
    loaded.edit_element("PQ", "PQ_1", {"p0": 5.0})
    loaded.add_element("PQ", {"bus": 8, "p0": 0.2, "q0": 0.0})
    as_it_stands(loaded, engine).run_pflow()
    first, last = _built(engine)
    assert [load["p_mw"] for load in first["loads"]] == [1159.0, 1575.0]
    assert [load["p_mw"] for load in last["loads"]] == [500.0, 1575.0, 20.0]


def test_a_case_from_nothing(case: OpenCase, engine: SiennaState) -> None:
    topology = case.create_blank(freq_hz=50.0, base_mva=10.0)
    assert topology.buses == []
    with pytest.raises(ElementValidationError, match="no bus"):
        as_it_stands(case, engine).run_pflow()
    with pytest.raises(SystemAlreadyLoadedError):
        case.create_blank()
    for _ in range(2):
        case.add_element("Bus", {"Vn": 110.0})
    case.add_element("Line", {"bus1": 1, "bus2": 2, "r": 0.01, "x": 0.1})
    case.add_element("Slack", {"bus": 1})
    case.add_element("PQ", {"bus": 2, "p0": 0.5, "q0": 0.1})
    result = as_it_stands(case, engine).run_pflow()
    assert set(result.bus_voltages) == {1, 2}
    (built,) = _built(engine)
    assert (built["freq_hz"], built["base_mva"]) == (50.0, 10.0)
    # There is no file to go back to, so a reload keeps what was built.
    assert len(case.reload_case().buses) == 2
    assert case.create_blank(replace=True).buses == []


@pytest.mark.parametrize("kind", ["Shunt", "ShuntSw"])
def test_a_shunt_added_without_a_rating_is_on_the_system_base_and_the_voltage_of_its_bus(
    case: OpenCase, kind: str
) -> None:
    """With the usual 100 MVA and 110 kV of the catalogue, 0.04 pu at 33 kV on 50 MVA would be
    0.36 MVAr."""
    from tensa.engines.language.plain import plain_document

    case.create_blank(base_mva=50.0)
    case.add_element("Bus", {"Vn": 33.0})
    case.add_element(kind, {"bus": 1, "b": 0.04})
    case.add_element(kind, {"bus": 1, "b": 0.04, "Vn": 66.0})
    own, rated = plain_document(case.held.document).shunts
    assert own.b_mvar == pytest.approx(0.04 * 50.0)
    assert rated.b_mvar == pytest.approx(0.04 * 50.0 / 4.0)


def test_what_stands_on_a_bus_is_rated_for_its_voltage(case: OpenCase) -> None:
    case.create_blank(base_mva=50.0)
    case.add_element("Bus", {"Vn": 33.0})
    for kind, params in (("Slack", {}), ("PV", {}), ("PQ", {"p0": 0.1, "q0": 0.0})):
        assert case.add_element(kind, {"bus": 1, **params}).params["Vn"] == 33.0, kind


def test_a_reload_goes_back_to_the_file_or_keeps_the_edits(loaded: OpenCase) -> None:
    before = loaded.topology_snapshot()
    loaded.edit_element("PQ", "PQ_1", {"p0": 5.0})
    loaded.add_disturbance(FaultSpec(bus_idx=7, tf=1.0, tc=1.1, xf=0.01, rf=0.0))
    kept = loaded.reload_case(keep_edits=True)
    assert kept.undo is not None
    assert loaded.list_disturbances() == []
    assert {row.idx: row.params["p0"] for row in kept.loads}["PQ_1"] == 5.0
    back = loaded.reload_case()
    assert back.undo is None
    assert back.loads == before.loads


def test_a_file_that_cannot_be_read_leaves_the_case_open(loaded: OpenCase, workspace: Path) -> None:
    before = loaded.held
    (workspace / "bad.xlsx").write_bytes(b"PK")
    with pytest.raises(Exception, match="bad.xlsx"):
        loaded.load_case(workspace / "bad.xlsx")
    assert loaded.held is before


def test_an_edit_keeps_what_is_pending_and_a_delete_takes_what_acts_on_it(
    loaded: OpenCase, engine: SiennaState
) -> None:
    loaded.add_disturbance(FaultSpec(bus_idx=7, tf=1.0, tc=1.1, xf=0.01, rf=0.0))
    lines = {row.key: row.idx for row in loaded.topology_snapshot().lines}
    loaded.add_disturbance(ToggleSpec(model="Line", dev_idx=lines["branch:7-8-1"], t=2.0))
    loaded.edit_element("PQ", "PQ_1", {"p0": 5.0})
    assert len(loaded.list_disturbances()) == 2
    with pytest.raises(ElementHasDependentsError):
        loaded.delete_element("Line", lines["branch:7-8-1"])
    answer = loaded.delete_element("Line", lines["branch:7-8-1"], cascade=True)
    assert [row.t for row in answer.disturbances] == [2.0]
    assert [spec.kind for spec in loaded.list_disturbances()] == ["fault"]
    loaded.undo_last_edit()
    assert [spec.kind for spec in loaded.list_disturbances()] == ["fault", "toggle"]
    # An engine is given both.
    told = as_it_stands(loaded, engine)._disturbances_until(10.0)  # noqa: SLF001
    assert [row["kind"] for row in told] == ["bus_fault", "branch_trip"]


def test_a_disturbance_of_what_is_not_there_is_refused(loaded: OpenCase) -> None:
    for spec in (
        FaultSpec(bus_idx=99, tf=1.0, tc=1.1, xf=0.01, rf=0.0),
        ToggleSpec(model="Line", dev_idx="none", t=1.0),
        ToggleSpec(model="Nothing", dev_idx=1, t=1.0),
    ):
        with pytest.raises(DisturbanceValidationError):
            loaded.add_disturbance(spec)
    assert loaded.list_disturbances() == []


def test_a_system_that_cannot_be_built_leaves_the_case(
    loaded: OpenCase, engine: SiennaState, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The edit stands, the run says why there is none, and an undo gives the case back."""

    def refuse(*args: Any) -> Any:
        raise SiennaError("no such component")

    loaded.edit_element("PQ", "PQ_1", {"p0": 5.0})
    with monkeypatch.context() as patch:
        patch.setattr(engine._bridge, "build_case", refuse)  # noqa: SLF001
        with pytest.raises(SiennaError, match="no such component"):
            as_it_stands(loaded, engine)
    assert loaded.topology_snapshot().undo is not None
    loaded.undo_last_edit()
    assert as_it_stands(loaded, engine).run_pflow().converged


def test_no_case(case: OpenCase) -> None:
    for call in (
        lambda: case.add_element("PQ", {"bus": 7, "p0": 1.0, "q0": 1.0}),
        lambda: case.edit_element("PQ", "PQ_1", {"p0": 1.0}),
        lambda: case.delete_element("PQ", "PQ_1"),
        lambda: case.fill_values({"gen:1-1": {"p_min_mw": 1.0}}),
        lambda: case.undo_last_edit(),
        lambda: case.redo_edit(),
    ):
        with pytest.raises(NoCaseLoadedError, match="no case has been loaded"):
            call()
