"""A session on Sienna holds the case and changes it as a session on ANDES does.

No Julia: the bridge is the stand-in of ``tests/_sienna.py``.
"""

from __future__ import annotations

import importlib.util
import logging
from pathlib import Path
from typing import Any

import pytest

from tensa.core.disturbance import FaultSpec, ToggleSpec
from tensa.core.errors import (
    ElementHasDependentsError,
    ElementNotFoundError,
    ElementValidationError,
    NoCaseLoadedError,
    SiennaError,
    SystemAlreadyLoadedError,
)
from tensa.core.worker import HANDLERS as ANDES
from tensa.core.wrapper import Wrapper
from tensa.engines.language.fill import FillError
from tensa.engines.sienna.runtime import _HANDLERS as SIENNA
from tensa.engines.sienna.state import SiennaState
from tests._sienna import StandInBridge

pytestmark = pytest.mark.unit

_SPEC = importlib.util.find_spec("andes")
_CASES = Path(str(_SPEC.origin)).parent / "cases" if _SPEC is not None else Path()

# A case on every kind of edit: the case file, and the edits as the worker is asked for them.
_EDITS: list[tuple[str, dict[str, Any]]] = [
    ("add_element", {"model": "PQ", "params": {"bus": 7, "p0": 0.1, "q0": 0.05}}),
    ("edit_element", {"model": "PQ", "idx": "PQ_1", "params": {"p0": 11.0, "q0": 0.5}}),
    ("add_element", {"model": "Bus", "params": {"idx": 11, "Vn": 230.0, "name": "new"}}),
    ("add_element", {"model": "Line", "params": {"bus1": 7, "bus2": 11, "r": 0.01, "x": 0.1}}),
    ("add_element", {"model": "Shunt", "params": {"bus": 11, "g": 0.0, "b": 0.2}}),
    ("edit_element", {"model": "GENROU", "idx": "GENROU_1", "params": {"M": 100.0}}),
    ("add_element", {"model": "load", "params": {"bus": 11, "p_mw": 12.5, "q_mvar": 3.0}}),
    ("edit_element", {"model": "Bus", "idx": 11, "params": {"v_max_pu": 1.08}}),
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
def state(workspace: Path) -> SiennaState:
    return SiennaState(str(workspace), "s1", None, bridge=StandInBridge())  # type: ignore[arg-type]


@pytest.fixture
def loaded(state: SiennaState, workspace: Path) -> SiennaState:
    state.load_case(workspace / "kundur.raw")
    return state


def _bridge(state: SiennaState) -> StandInBridge:
    bridge = state._bridge  # noqa: SLF001
    assert isinstance(bridge, StandInBridge)
    return bridge


def _load_idx(state: SiennaState, key: str) -> Any:
    entry = state.keys().entry_of(key)
    assert entry is not None
    return entry.idx


_LISTS = ("buses", "lines", "transformers", "generators", "loads", "shunts", "controllers", "others")


def _agree(mine: Any, theirs: Any, at: Any) -> None:
    """Two topologies list the same elements in the same lists, with the same values. A System
    of ANDES has a value for what the case leaves out, and the case does not."""
    assert mine.keys() == theirs.keys(), at
    own = {row["key"] for name in _LISTS for row in theirs[name] if row["fields"]}
    assert {"bus", "branch", "gen", "load"} <= {key.split(":")[0] for key in own}, at
    for name in _LISTS:
        rows, others = ({row["key"]: row for row in answer[name]} for answer in (mine, theirs))
        assert rows.keys() == others.keys(), (at, name)
        for key, row in rows.items():
            other = others[key]
            assert (row["idx"], row["kind"]) == (other["idx"], other["kind"]), (at, key)
            # What the case gives of an element of the network, in TENSA's own words.
            assert row["fields"] == other["fields"], (at, key)
            shared = row["params"].keys() & other["params"].keys()
            assert shared or not other["params"], (at, key)
            for param in shared:
                value = other["params"][param]
                wanted = value if isinstance(value, str) else pytest.approx(value, rel=1e-12)
                assert row["params"][param] == wanted, (at, key, param)
    for name in ("state", "undo", "redo", "has_dynamics", "freq_hz", "base_mva"):
        assert mine[name] == theirs[name], (at, name)
    assert [event["t"] for event in mine["events"]] == [event["t"] for event in theirs["events"]]


def test_the_same_edits_give_the_same_case(state: SiennaState, workspace: Path) -> None:
    """The case after each edit, and what each answers, on both engines."""
    andes = Wrapper(workspace=str(workspace), session_id="s2", owner_pid=None)
    load = {
        "path": str(workspace / "kundur.raw"),
        "addfiles": [str(workspace / "kundur_full.dyr")],
        "on_unsupported": "drop",
    }
    _agree(SIENNA["load_case"](state, load), ANDES["load_case"](andes, load), "load")
    for op, args in _EDITS:
        mine, theirs = SIENNA[op](state, args), ANDES[op](andes, args)
        at = (op, args)
        assert mine.keys() == theirs.keys(), at
        assert mine.get("key") == theirs.get("key"), at
        assert mine.get("filled") == theirs.get("filled"), at
        gone = [[row["key"] for row in answer.get("deleted", [])] for answer in (mine, theirs)]
        assert sorted(gone[0]) == sorted(gone[1]), at
        _agree(SIENNA["topology"](state, {}), ANDES["topology"](andes, {}), at)
        keys = [
            {(row["key"], row["model"], str(row["idx"])) for row in table["list_keys"](session, {})["keys"]}
            for table, session in ((SIENNA, state), (ANDES, andes))
        ]
        assert keys[0] == keys[1], at
        assert SIENNA["case_document"](state, {}) == ANDES["case_document"](andes, {}), at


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
def test_the_same_edits_are_refused(
    loaded: SiennaState, workspace: Path, op: str, args: dict[str, Any], error: type[Exception]
) -> None:
    andes = Wrapper(workspace=str(workspace), session_id="s2", owner_pid=None)
    andes.load_case(workspace / "kundur.raw")
    before = loaded.held
    with pytest.raises(error):
        SIENNA[op](loaded, args)
    with pytest.raises(error):
        ANDES[op](andes, args)
    assert loaded.held is before


def test_the_next_run_is_of_the_case_as_it_stands(loaded: SiennaState) -> None:
    """The System is built again of the changed case, once, when something needs it."""
    loaded.run_pflow()
    bridge = _bridge(loaded)
    built = len(bridge.documents())
    loaded.edit_element("PQ", "PQ_1", {"p0": 5.0})
    loaded.add_element("PQ", {"bus": 8, "p0": 0.2, "q0": 0.0})
    assert len(bridge.documents()) == built
    assert loaded.operating_point().converged is False
    loaded.run_pflow()
    loaded.run_pflow()
    (last,) = bridge.documents()[built:]
    assert [load["p_mw"] for load in last["loads"]] == [500.0, 1575.0, 20.0]


def test_a_kind_sienna_has_no_model_for_stays_in_the_case(
    state: SiennaState, workspace: Path, caplog: pytest.LogCaptureFixture
) -> None:
    state.load_case(workspace / "kundur.raw", [workspace / "kundur_full.dyr"], "drop")
    with caplog.at_level(logging.WARNING, logger="tensa.notice"):
        entry = state.add_element("BusFreq", {"bus": 7})
    assert entry.key in {row.key for row in state.keys().entries()}
    kinds = {device.kind for device in state.case_document().devices}
    assert {"EXDC2", "BusFreq"} <= kinds
    said = "\n".join(record.getMessage() for record in caplog.records)
    assert "BusFreq" not in said or "kept in the case" in said
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="tensa.notice"):
        entry = state.add_element("IEEEX1", {"syn": "GENROU_1"})
    (record,) = [r for r in caplog.records if "IEEEX1" in r.getMessage()]
    assert "it is kept in the case and is not in the runs of Sienna" in record.getMessage()
    state.run_pflow()


def test_a_case_from_nothing(state: SiennaState) -> None:
    topology = state.create_blank(freq_hz=50.0, base_mva=10.0)
    assert topology.buses == []
    with pytest.raises(ElementValidationError, match="no bus"):
        state.run_pflow()
    with pytest.raises(SystemAlreadyLoadedError):
        state.create_blank()
    for _ in range(2):
        state.add_element("Bus", {"Vn": 110.0})
    state.add_element("Line", {"bus1": 1, "bus2": 2, "r": 0.01, "x": 0.1})
    state.add_element("Slack", {"bus": 1})
    state.add_element("PQ", {"bus": 2, "p0": 0.5, "q0": 0.1})
    result = state.run_pflow()
    assert set(result.bus_voltages) == {1, 2}
    (built,) = _bridge(state).documents()
    assert (built["freq_hz"], built["base_mva"]) == (50.0, 10.0)
    # There is no file to go back to, so a reload keeps what was built.
    assert len(state.reload_case().buses) == 2
    assert state.create_blank(replace=True).buses == []


def test_a_reload_goes_back_to_the_file_or_keeps_the_edits(loaded: SiennaState) -> None:
    before = loaded.topology_snapshot()
    loaded.edit_element("PQ", "PQ_1", {"p0": 5.0})
    loaded.run_pflow()
    loaded.add_disturbance(FaultSpec(bus_idx=7, tf=1.0, tc=1.1, xf=0.01, rf=0.0))
    kept = loaded.reload_case(keep_edits=True)
    assert kept.undo is not None
    assert loaded.operating_point().converged is False
    assert loaded.list_disturbances() == []
    assert {row.idx: row.params["p0"] for row in kept.loads}["PQ_1"] == 5.0
    back = loaded.reload_case()
    assert back.undo is None
    assert back.loads == before.loads


def test_an_edit_keeps_what_is_pending_and_a_delete_takes_what_acts_on_it(
    loaded: SiennaState,
) -> None:
    loaded.add_disturbance(FaultSpec(bus_idx=7, tf=1.0, tc=1.1, xf=0.01, rf=0.0))
    line = _load_idx(loaded, "branch:7-8-1")
    loaded.add_disturbance(ToggleSpec(model="Line", dev_idx=line, t=2.0))
    loaded.edit_element("PQ", "PQ_1", {"p0": 5.0})
    assert len(loaded.list_disturbances()) == 2
    with pytest.raises(ElementHasDependentsError):
        loaded.delete_element("Line", line)
    answer = loaded.delete_element("Line", line, cascade=True)
    assert [row.t for row in answer.disturbances] == [2.0]
    assert [spec.kind for spec in loaded.list_disturbances()] == ["fault"]
    loaded.undo_last_edit()
    assert [spec.kind for spec in loaded.list_disturbances()] == ["fault", "toggle"]


def test_a_system_that_cannot_be_built_leaves_the_case(
    loaded: SiennaState, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The edit stands, the run says why there is none, and an undo gives the case back."""

    def refuse(*args: Any) -> Any:
        raise SiennaError("no such component")

    with monkeypatch.context() as patch:
        patch.setattr(_bridge(loaded), "build_case", refuse)
        loaded.edit_element("PQ", "PQ_1", {"p0": 5.0})
        with pytest.raises(SiennaError, match="no such component"):
            loaded.run_pflow()
        assert loaded.topology_snapshot().undo is not None
    loaded.undo_last_edit()
    assert loaded.run_pflow().converged


def test_no_case(state: SiennaState) -> None:
    for call in (
        lambda: state.add_element("PQ", {"bus": 7, "p0": 1.0, "q0": 1.0}),
        lambda: state.edit_element("PQ", "PQ_1", {"p0": 1.0}),
        lambda: state.delete_element("PQ", "PQ_1"),
        lambda: state.fill_values({"gen:1-1": {"p_min_mw": 1.0}}),
        lambda: state.undo_last_edit(),
        lambda: state.redo_edit(),
    ):
        with pytest.raises(NoCaseLoadedError, match="no case has been loaded"):
            call()


def test_a_system_built_here_has_the_file_it_is_first_saved_in(state: SiennaState, workspace: Path) -> None:
    SIENNA["create_blank"](state, {})
    SIENNA["add_element"](state, {"model": "Bus", "params": {"name": "North", "vn_kv": 110.0}})
    SIENNA["save_case"](state, {"format": "tensa", "filename": str(workspace / "built.xlsx"), "open_first": True})
    SIENNA["edit_element"](state, {"model": "Bus", "idx": 1, "params": {"vn_kv": 20.0}})
    back = SIENNA["reload_case"](state, {})
    assert [row["fields"]["vn_kv"] for row in back["buses"]] == [110.0]
    assert SIENNA["case_document"](state, {})["name"] == "built"
