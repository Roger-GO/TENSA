"""Unit tests for the timed events a case defines.

The topology lists them, so a client can say what a run will do besides what it scheduled
itself. One that never acts is not listed as acting, and a listed one is plain data.
"""

from __future__ import annotations

from typing import Any

import pytest

from tensa.core.case_edits import topology_of
from tensa.core.case_events import CaseEvent, event_from_spec
from tensa.core.disturbance import AlterSpec, FaultSpec, ToggleSpec
from tensa.engines.case_doc import BusRecord, CaseDocument, LineRecord, LoadRecord
from tensa.engines.language.held import open_case

pytestmark = pytest.mark.unit


def _acting(*events: dict[str, Any]) -> list[CaseEvent]:
    """The events of a case of two buses that act, in the order they do."""
    document = CaseDocument(
        name="two",
        base_mva=100.0,
        freq_hz=60.0,
        buses=[
            BusRecord(key=f"bus:{number}", number=number, vn_kv=230.0, type=type_)
            for number, type_ in ((1, "ref"), (2, "pq"))
        ],
        lines=[LineRecord(key="branch:1-2-1", from_bus=1, to_bus=2, ckt="1", r_pu=0.0, x_pu=0.1)],
        loads=[LoadRecord(key="load:2-1", bus=2, id="1", p_mw=50.0, q_mvar=0.0)],
        events=[{"key": f"event:{at}", **event} for at, event in enumerate(events, 1)],
    )
    held = open_case(document, {})
    return topology_of(held).events


def test_a_case_without_events_lists_none() -> None:
    assert _acting() == []


def test_a_trip_names_the_device_it_flips_and_when() -> None:
    (event,) = _acting({"kind": "branch_trip", "target": "branch:1-2-1", "t": 2.0, "name": "trip"})
    assert (event.source, event.kind, event.t, event.name) == ("case", "toggle", 2.0, "trip")
    assert (event.model, event.dev_idx) == ("Line", "Line_1")


def test_an_event_is_also_told_as_every_engine_reads_it() -> None:
    trip = {"kind": "branch_trip", "target": "branch:1-2-1", "t": 2.0}
    step = {"kind": "load_step", "target": "load:2-1", "t": 3.0, "p_mw": 60.0, "q_mvar": 5.0}
    first, *both = _acting({**trip, "name": "trip"}, step)
    assert first.disturbance == trip
    # The powers of a load are two changes of it, and one step.
    assert [(event.src, event.disturbance) for event in both] == [("Ppf", step), ("Qpf", step)]


def test_a_fault_names_its_bus_and_when_it_starts_and_clears() -> None:
    fault = {"kind": "bus_fault", "bus": "bus:2", "t_on": 1.0, "t_clear": 1.1, "r_pu": 0.0, "x_pu": 0.05}
    (event,) = _acting(fault)
    assert event == CaseEvent(
        source="case", kind="fault", t=1.0, tc=1.1, model="Bus", dev_idx=2, disturbance=fault
    )


def test_a_fault_with_no_clearing_time_is_never_cleared() -> None:
    (event,) = _acting({"kind": "bus_fault", "bus": "bus:2", "t_on": 1.0, "r_pu": 0.0, "x_pu": 0.05})
    assert event.tc is None


def test_an_alter_carries_what_it_changes() -> None:
    (event,) = _acting(
        {"kind": "set", "target": "load:2-1", "param": "Ppf", "t": 3.0, "method": "*", "value": 1.2}
    )
    assert (event.kind, event.t, event.model, event.dev_idx) == ("alter", 3.0, "PQ", "PQ_1")
    assert (event.src, event.method, event.amount) == ("Ppf", "*", 1.2)


def test_an_event_that_cannot_act_is_left_out() -> None:
    trip = {"kind": "branch_trip", "target": "branch:1-2-1"}
    events = _acting(
        {**trip, "t": 2.0, "name": "on"},
        {**trip, "t": 2.0, "name": "off", "in_service": False},
        {**trip, "t": -1.0, "name": "never"},
    )
    assert [event.name for event in events] == ["on"]


def test_events_come_out_in_time_order_across_kinds() -> None:
    events = _acting(
        {"kind": "branch_trip", "target": "branch:1-2-1", "t": 2.0},
        {"kind": "bus_fault", "bus": "bus:1", "t_on": 0.5, "t_clear": 0.6, "r_pu": 0.0, "x_pu": 0.05},
        {"kind": "set", "target": "load:2-1", "param": "Ppf", "t": 1.0, "method": "=", "value": 0.0},
    )
    assert [(e.kind, e.t) for e in events] == [("fault", 0.5), ("alter", 1.0), ("toggle", 2.0)]


def test_a_replayed_fault_is_a_restored_event() -> None:
    assert event_from_spec(FaultSpec(bus_idx=5, tf=1.0, tc=1.1)) == CaseEvent(
        source="restored", kind="fault", t=1.0, tc=1.1, model="Bus", dev_idx=5
    )


def test_a_replayed_toggle_and_alter_are_restored_events() -> None:
    assert event_from_spec(ToggleSpec(model="Line", dev_idx="Line_2", t=1.5)) == CaseEvent(
        source="restored", kind="toggle", t=1.5, model="Line", dev_idx="Line_2"
    )
    assert event_from_spec(
        AlterSpec(model="PQ", dev_idx=4, src="Ppf", t=2.0, method="+", amount=0.2)
    ) == CaseEvent(
        source="restored",
        kind="alter",
        t=2.0,
        model="PQ",
        dev_idx=4,
        src="Ppf",
        method="+",
        amount=0.2,
    )
