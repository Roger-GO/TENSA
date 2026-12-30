"""Unit tests for the Sienna disturbance store: the neutral mapping, the run
entries, and the state's pending list. No Julia; the bridge is faked."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tensa.core.disturbance import AlterSpec, FaultSpec, ToggleSpec
from tensa.core.errors import DisturbanceValidationError, NoCaseLoadedError
from tensa.engines.keys import KeyBook, KeyEntry
from tensa.engines.sienna.disturbances import (
    PendingDisturbance,
    Switching,
    from_study,
    run_json_entries,
    to_pending,
    walk_switchings,
)
from tensa.engines.sienna.state import SiennaState

_SAMPLES = Path(__file__).parent / "sienna_samples"


def _book() -> KeyBook:
    book = KeyBook()
    book.assign(KeyEntry("bus:7", "bus", "Bus", 7, "engine"))
    book.assign(KeyEntry("branch:7-8-1", "line", "Line", "line-7-8-1", "file"))
    book.assign(KeyEntry("load:7-1", "load", "PQ", "load71", "file"))
    book.assign(KeyEntry("gen:2-1", "generator", "PV", "generator-2-1", "file"))
    book.assign(
        KeyEntry("gen:2-1/machine", "dynamic", "GENROU", "generator-2-1/GENROU", "engine")
    )
    return book


def test_fault_maps_to_bus_fault() -> None:
    spec = FaultSpec(bus_idx=7, tf=1.0, tc=1.05, xf=1e-4, rf=0.0)
    pending = to_pending(spec, _book())
    assert pending.spec is spec
    assert pending.neutral == {
        "kind": "bus_fault",
        "bus": "bus:7",
        "t_on": 1.0,
        "t_clear": 1.05,
        "r_pu": 0.0,
        "x_pu": 0.0001,
    }
    assert run_json_entries([pending], _book()) == [
        {
            "kind": "bus_fault",
            "bus": 7,
            "t_on": 1.0,
            "t_clear": 1.05,
            "r_pu": 0.0,
            "x_pu": 0.0001,
        }
    ]


def test_toggle_on_a_line_maps_to_branch_trip() -> None:
    spec = ToggleSpec(model="Line", dev_idx="line-7-8-1", t=1.0)
    pending = to_pending(spec, _book())
    assert pending.neutral == {"kind": "branch_trip", "target": "branch:7-8-1", "t": 1.0}
    assert run_json_entries([pending], _book()) == [
        {"kind": "branch_trip", "from": 7, "to": 8, "ckt": "1", "name": "line-7-8-1", "t": 1.0}
    ]


def test_toggle_on_a_machine_maps_to_gen_trip_on_the_unit() -> None:
    spec = ToggleSpec(model="GENROU", dev_idx="generator-2-1/GENROU", t=1.0)
    pending = to_pending(spec, _book())
    assert pending.neutral == {"kind": "gen_trip", "target": "gen:2-1", "t": 1.0}
    assert run_json_entries([pending], _book()) == [
        {"kind": "gen_trip", "bus": 2, "id": "1", "name": "generator-2-1", "t": 1.0}
    ]


def test_toggle_on_a_static_generator_maps_to_gen_trip() -> None:
    spec = ToggleSpec(model="PV", dev_idx="generator-2-1", t=1.0)
    pending = to_pending(spec, _book())
    assert pending.neutral == {"kind": "gen_trip", "target": "gen:2-1", "t": 1.0}
    assert run_json_entries([pending], _book()) == [
        {"kind": "gen_trip", "bus": 2, "id": "1", "name": "generator-2-1", "t": 1.0}
    ]


def test_toggle_on_a_load_is_refused_naming_what_the_engine_takes() -> None:
    spec = ToggleSpec(model="PQ", dev_idx="load-7-1", t=1.0)
    with pytest.raises(DisturbanceValidationError) as caught:
        to_pending(spec, _book())
    assert str(caught.value) == (
        "the Sienna engine takes a Fault on a bus, a Toggle on a Line "
        "(a branch trip) or on a generator (a generator trip); "
        "it does not take a Toggle on PQ"
    )


def test_an_alter_is_refused_naming_what_the_engine_takes() -> None:
    spec = AlterSpec(model="PQ", dev_idx="load-7-1", src="Ppf", t=1.0, method="=", amount=1.2)
    with pytest.raises(DisturbanceValidationError) as caught:
        to_pending(spec, _book())
    assert str(caught.value) == (
        "the Sienna engine takes a Fault on a bus, a Toggle on a Line "
        "(a branch trip) or on a generator (a generator trip); "
        "it does not take an Alter"
    )


def test_a_fault_on_a_bus_the_case_lacks_is_refused() -> None:
    spec = FaultSpec(bus_idx=99, tf=1.0, tc=1.05, xf=1e-4, rf=0.0)
    with pytest.raises(DisturbanceValidationError, match="99"):
        to_pending(spec, _book())


def test_a_toggle_on_a_generator_the_case_lacks_is_refused() -> None:
    spec = ToggleSpec(model="PV", dev_idx="generator-9-1", t=1.0)
    with pytest.raises(DisturbanceValidationError, match="generator-9-1"):
        to_pending(spec, _book())


def test_run_entries_refuse_a_key_the_book_dropped() -> None:
    book = _book()
    pending = to_pending(ToggleSpec(model="Line", dev_idx="line-7-8-1", t=1.0), book)
    book.retain(set())
    with pytest.raises(DisturbanceValidationError, match="branch:7-8-1"):
        run_json_entries([pending], book)


def test_run_entries_refuse_a_key_that_does_not_parse() -> None:
    book = _book()
    book.assign(KeyEntry("branch:odd", "line", "Line", "line-odd", "engine"))
    pending = PendingDisturbance(
        spec=ToggleSpec(model="Line", dev_idx="line-odd", t=1.0),
        neutral={"kind": "branch_trip", "target": "branch:odd", "t": 1.0},
    )
    with pytest.raises(DisturbanceValidationError, match="branch:odd"):
        run_json_entries([pending], book)


class _FakeBridge:
    """The smallest fake for a load: recorded samples, no dynamics."""

    def __init__(self) -> None:
        self._started = False

    @property
    def started(self) -> bool:
        return self._started

    def start(self) -> None:
        self._started = True

    def _sample(self, name: str, kind: str) -> dict[str, Any]:
        return json.loads((_SAMPLES / f"{name}.{kind}.json").read_text("utf-8"))

    def load_case(self, raw: Path, dyr: Any, scratch: Path, v_setpoints: Any, corrections: Any) -> Any:
        return {"case": raw.stem}

    def report(self, session: Any) -> dict[str, Any]:
        return self._sample(session["case"], "report")

    def topology(self, session: Any) -> dict[str, Any]:
        return self._sample(session["case"], "topology")


def _andes_cases_dir() -> Path:
    andes = pytest.importorskip("andes")
    return Path(andes.__file__).parent / "cases"


def test_state_pending_list_round_trip_and_clear(tmp_path: Path) -> None:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    case = workspace / "kundur.raw"
    case.write_bytes((_andes_cases_dir() / "kundur" / "kundur.raw").read_bytes())
    state = SiennaState(str(workspace), "d" * 32, 1234, bridge=_FakeBridge())

    with pytest.raises(NoCaseLoadedError):
        state.add_disturbance(FaultSpec(bus_idx=7, tf=1.0, tc=1.05, xf=1e-4, rf=0.0))

    state.load_case(case)
    fault = FaultSpec(bus_idx=7, tf=1.0, tc=1.05, xf=1e-4, rf=0.0)
    assert state.add_disturbance(fault) == "0"
    listed = state.list_disturbances()
    assert listed == [fault]
    assert [spec.model_dump() for spec in listed] == [fault.model_dump()]
    state.clear_disturbances()
    assert state.list_disturbances() == []

    # A fresh load wipes the pending list, as the ANDES wrapper's does.
    state.add_disturbance(fault)
    state.load_case(case)
    assert state.list_disturbances() == []


# ---- the neutral form -------------------------------------------------------


@pytest.mark.parametrize(
    ("neutral", "entry"),
    [
        (
            {"kind": "branch_close", "target": "branch:7-8-1", "t": 2.0},
            {"kind": "branch_close", "from": 7, "to": 8, "ckt": "1", "name": "line-7-8-1", "t": 2.0},
        ),
        (
            {"kind": "load_step", "target": "load:7-1", "t": 1.0, "p_mw": 990.0, "q_mvar": 100.0},
            {"kind": "load_step", "bus": 7, "id": "1", "name": "load71", "t": 1.0, "p_mw": 990.0, "q_mvar": 100.0},
        ),
        (
            {"kind": "setpoint", "target": "gen:2-1", "t": 1.0, "signal": "v_ref", "value": 1.02},
            {
                "kind": "setpoint",
                "bus": 2,
                "id": "1",
                "name": "generator-2-1",
                "t": 1.0,
                "signal": "v_ref",
                "value": 1.02,
            },
        ),
        (
            {
                "kind": "setpoint", "target": "gen:2-1", "t": 1.0,
                "signal": "p_ref", "value": 0.1, "method": "+",
            },
            {
                "kind": "setpoint",
                "bus": 2,
                "id": "1",
                "name": "generator-2-1",
                "t": 1.0,
                "signal": "p_ref",
                "value": 0.1,
                "method": "+",
            },
        ),
    ],
)
def test_a_neutral_disturbance_reaches_the_run_with_its_values(
    neutral: dict[str, Any], entry: dict[str, Any]
) -> None:
    pending = from_study(neutral, _book(), 100.0)
    assert pending.spec is None
    assert run_json_entries([pending], _book()) == [entry]


@pytest.mark.parametrize(
    ("neutral", "message"),
    [
        ({"kind": "load_step", "target": "load:9-1", "t": 1.0, "p_mw": 1.0, "q_mvar": 0.0}, "no element 'load:9-1'"),
        ({"kind": "load_step", "target": "gen:2-1", "t": 1.0, "p_mw": 1.0, "q_mvar": 0.0}, "acts on a load"),
        ({"kind": "branch_trip", "target": "load:7-1", "t": 1.0}, "acts on a branch"),
        ({"kind": "load_step", "target": "load:7-1", "t": 1.0}, "^disturbance load_step needs p_mw"),
        ({"kind": "warp", "target": "load:7-1", "t": 1.0}, "kind"),
    ],
)
def test_a_neutral_disturbance_the_case_cannot_take_is_refused(
    neutral: dict[str, Any], message: str
) -> None:
    with pytest.raises(DisturbanceValidationError, match=message):
        from_study(neutral, _book(), 100.0)


def _set(target: str, param: str, value: float, **more: Any) -> dict[str, Any]:
    given = {"kind": "set", "target": target, "param": param, "value": value, "t": 1.0, **more}
    # A base of 50 MVA, so a value converted with any other base shows.
    return from_study(given, _book(), 50.0).neutral


def test_a_set_becomes_the_event_it_stands_for() -> None:
    branch = {"target": "branch:7-8-1", "t": 1.0}
    load = {"kind": "load_step", "target": "load:7-1", "t": 1.0}
    assert _set("branch:7-8-1", "u", 0) == {"kind": "branch_trip", **branch}
    assert _set("branch:7-8-1", "in_service", 1) == {"kind": "branch_close", **branch}
    assert _set("branch:7-8-1", "x", 0.2) == {"kind": "branch_change", **branch, "x_pu": 0.2}
    assert _set("gen:2-1", "u", 0) == {"kind": "gen_trip", "target": "gen:2-1", "t": 1.0}
    turn = {"kind": "setpoint", "target": "gen:2-1", "t": 1.0, "signal": "angle_ref", "value": 5.0}
    assert _set("gen:2-1", "angle_deg", 5.0) == turn
    assert _set("gen:2-1", "angle_deg", 5.0, method="+") == {**turn, "method": "+"}
    assert _set("load:7-1", "u", 0) == {**load, "p_mw": 0.0, "q_mvar": 0.0}
    assert _set("load:7-1", "p0", 2.0) == {**load, "p_mw": 100.0}
    assert _set("load:7-1", "q_mvar", 2.0) == {**load, "q_mvar": 2.0}
    # What is added is a power and takes the base; a factor does not.
    assert _set("load:7-1", "p0", 0.1, method="+") == {**load, "p_mw": 5.0, "method": "+"}
    assert _set("load:7-1", "p0", 1.1, method="*") == {**load, "p_mw": 1.1, "method": "*"}


@pytest.mark.parametrize(
    ("target", "param", "value", "message"),
    [
        ("gen:2-1", "M", 5.0, "cannot change M of gen:2-1"),
        ("gen:2-1", "u", 1.0, "cannot bring gen:2-1 into service"),
        ("load:7-1", "u", 0.5, "0 or 1"),
        ("bus:7", "u", 0.0, "cannot change u of bus:7"),
    ],
)
def test_a_set_psid_cannot_make_is_refused(
    target: str, param: str, value: float, message: str
) -> None:
    with pytest.raises(DisturbanceValidationError, match=message):
        _set(target, param, value)


# ---- the network over time --------------------------------------------------


def _ring(*, out: tuple[str, ...] = ()) -> dict[str, Any]:
    """Three buses in a ring: any one branch can go, no two."""
    ends = [(1, 2), (2, 3), (1, 3)]
    return {
        "buses": [{"number": n} for n in (1, 2, 3)],
        "branches": [
            {"from": f, "to": t, "ckt": "1", "available": f"{f}-{t}" not in out} for f, t in ends
        ],
    }


def _switch(t: float, action: Any, ends: str) -> Switching:
    return Switching(t=t, action=action, key=f"key-{ends}", branch=f"branch:{ends}-1")


def test_a_branch_that_was_closed_again_no_longer_counts_as_out() -> None:
    trips = [_switch(1.0, "trip", "1-2"), _switch(3.0, "trip", "2-3")]
    _, refusal = walk_switchings(_ring(), trips)
    assert refusal is not None and "tripping key-2-3 islands" in refusal
    reclosed = [*trips, _switch(2.0, "close", "1-2")]
    assert walk_switchings(_ring(), reclosed) == (["trip", "trip", "close"], None)
    # Closed only after the second trip, it is still out when that one opens.
    late = [*trips, _switch(4.0, "close", "1-2")]
    assert walk_switchings(_ring(), late)[1] is not None


def test_at_one_instant_what_comes_back_does_so_first() -> None:
    swap = [_switch(1.0, "trip", "2-3"), _switch(1.0, "close", "1-2")]
    assert walk_switchings(_ring(out=("1-2",)), swap) == (["trip", "close"], None)


def test_a_toggle_changes_the_branch_from_what_it_is() -> None:
    twice = [_switch(2.0, "toggle", "1-2"), _switch(1.0, "toggle", "1-2")]
    assert walk_switchings(_ring(), twice) == (["close", "trip"], None)
    once = [_switch(1.0, "toggle", "1-2")]
    assert walk_switchings(_ring(out=("1-2",)), once) == (["close"], None)


def test_the_topology_is_left_as_it_was() -> None:
    topology = _ring()
    walk_switchings(topology, [_switch(1.0, "trip", "1-2")])
    assert topology == _ring()


def test_what_the_walk_found_is_what_the_run_is_told() -> None:
    toggle = to_pending(ToggleSpec(model="Line", dev_idx="line-7-8-1", t=1.0), _book())
    entries = run_json_entries([toggle, toggle], _book(), ["trip", "close"])
    assert [entry["kind"] for entry in entries] == ["branch_trip", "branch_close"]


def test_a_bolted_fault_gets_the_impedance_julia_can_divide_by() -> None:
    from tensa.core.disturbance import BOLTED_FAULT_PU

    book = _book()
    for given, sent in (((0.0, 0.0), (0.0, BOLTED_FAULT_PU)), ((0.01, 0.0), (0.01, 0.0))):
        pending = to_pending(FaultSpec(bus_idx=7, tf=0.1, tc=0.2, rf=given[0], xf=given[1]), book)
        assert (pending.neutral["r_pu"], pending.neutral["x_pu"]) == given
        (entry,) = run_json_entries([pending], book)
        assert (entry["r_pu"], entry["x_pu"]) == sent
