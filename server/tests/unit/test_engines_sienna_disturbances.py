"""The disturbances of a run as PowerSimulationsDynamics takes them. No Julia."""

from __future__ import annotations

from typing import Any

import pytest

from tensa.core.disturbance import BOLTED_FAULT_PU
from tensa.core.errors import DisturbanceValidationError
from tensa.engines.keys import KeyBook, KeyEntry
from tensa.engines.sienna.disturbances import from_study, islands, run_json_entries

pytestmark = pytest.mark.unit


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


# Where the System has what the book names. The numbers of a key need not be those.
_SYSTEM = {
    "branches": [{"name": "line-7-8-1", "from": 7, "to": 8, "ckt": "1"}],
    "generators": [{"name": "generator-2-1", "bus": 2, "id": "1"}],
    "loads": [{"name": "load71", "bus": 7, "id": "1"}],
}


def _trip(target: str, t: float = 1.0) -> dict[str, Any]:
    return {"kind": "branch_trip", "target": target, "t": t}


@pytest.mark.parametrize(
    ("neutral", "entry"),
    [
        (
            {"kind": "bus_fault", "bus": "bus:7", "t_on": 1.0, "t_clear": 1.05, "r_pu": 0.0, "x_pu": 1e-4},
            {"kind": "bus_fault", "bus": 7, "t_on": 1.0, "t_clear": 1.05, "r_pu": 0.0, "x_pu": 1e-4},
        ),
        (
            _trip("branch:7-8-1"),
            {"kind": "branch_trip", "from": 7, "to": 8, "ckt": "1", "name": "line-7-8-1", "t": 1.0},
        ),
        (
            {"kind": "gen_trip", "target": "gen:2-1", "t": 1.0},
            {"kind": "gen_trip", "bus": 2, "id": "1", "name": "generator-2-1", "t": 1.0},
        ),
    ],
)
def test_an_event_reaches_the_run_with_the_numbers_and_ids_of_its_element(
    neutral: dict[str, Any], entry: dict[str, Any]
) -> None:
    assert run_json_entries([neutral], _book(), _SYSTEM) == [entry]


def test_a_run_refuses_what_is_not_in_the_system() -> None:
    book = _book()
    book.assign(KeyEntry("branch:odd", "line", "Line", "line-odd", "engine"))
    for target in ("branch:odd", "branch:1-9-1"):
        with pytest.raises(DisturbanceValidationError, match=target):
            run_json_entries([_trip(target)], book, _SYSTEM)


def test_a_bolted_fault_gets_the_impedance_julia_can_divide_by() -> None:
    for r, x, sent in ((0.0, 0.0, BOLTED_FAULT_PU), (0.01, 0.0, 0.0)):
        fault = {"kind": "bus_fault", "bus": "bus:7", "t_on": 0.1, "t_clear": 0.2, "r_pu": r, "x_pu": x}
        (entry,) = run_json_entries([fault], _book(), _SYSTEM)
        assert (entry["r_pu"], entry["x_pu"]) == (r, sent)


# ---- what a study asks for --------------------------------------------------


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
    held = from_study(neutral, _book(), 100.0)
    assert run_json_entries([held], _book(), _SYSTEM) == [entry]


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
    return from_study(given, _book(), 50.0)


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
            {"key": f"branch:{f}-{t}-1", "from": f, "to": t, "available": f"{f}-{t}" not in out}
            for f, t in ends
        ],
    }


def _switch(t: float, action: str, ends: str) -> dict[str, Any]:
    return {"kind": f"branch_{action}", "target": f"branch:{ends}-1", "t": t}


def test_a_branch_that_was_closed_again_no_longer_counts_as_out() -> None:
    trips = [_switch(1.0, "trip", "1-2"), _switch(3.0, "trip", "2-3")]
    refusal = islands(_ring(), trips)
    assert refusal is not None and "tripping branch:2-3-1 islands" in refusal
    assert islands(_ring(), [*trips, _switch(2.0, "close", "1-2")]) is None
    # Closed only after the second trip, it is still out when that one opens.
    assert islands(_ring(), [*trips, _switch(4.0, "close", "1-2")]) is not None


def test_at_one_instant_what_comes_back_does_so_first() -> None:
    swap = [_switch(1.0, "trip", "2-3"), _switch(1.0, "close", "1-2")]
    assert islands(_ring(out=("1-2",)), swap) is None


def test_the_network_is_left_as_it_was() -> None:
    network = _ring()
    islands(network, [_switch(1.0, "trip", "1-2")])
    assert network == _ring()
