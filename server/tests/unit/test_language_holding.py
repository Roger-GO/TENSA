"""Which units hold a voltage, by the one rule every engine takes."""

from __future__ import annotations

from typing import Any

import pytest

from tensa.engines.case_doc import BusRecord, CaseDocument, GeneratorRecord
from tensa.engines.language.holding import Holding, holding

pytestmark = pytest.mark.unit


def _case(kind: Any, *units: tuple[float | None, bool]) -> Holding:
    """The rule on a bus of type ``kind`` with units of these set points, running or not."""
    return holding(
        CaseDocument(
            name="case",
            base_mva=100.0,
            buses=[BusRecord(key="bus:1", number=1, name=None, vn_kv=100.0, type=kind)],
            generators=[
                GeneratorRecord(key=f"u{n}", bus=1, id=str(n), p_mw=1.0, v_set_pu=volts, in_service=on)
                for n, (volts, on) in enumerate(units, 1)
            ],
        )
    )


@pytest.mark.parametrize("kind", ["pv", "ref"])
def test_the_units_of_a_held_bus_hold_what_they_are_set_to(kind: str) -> None:
    assert _case(kind, (1.02, True), (1.02, True)).volts == {"u1": 1.02, "u2": 1.02}


def test_a_unit_of_a_load_bus_holds_nothing_and_says_so_only_where_it_has_a_set_point() -> None:
    assert _case("pq", (None, True), (1.01, False)) == Holding()
    found = _case("pq", (1.01, True))
    assert not found.volts
    assert found.notes and found.notes[0].startswith("u1: ")


def test_a_unit_without_a_set_point_stands_back_for_one_that_has_one() -> None:
    assert _case("pv", (None, True), (1.03, True)) == Holding({"u2": 1.03})


def test_the_first_unit_takes_1_pu_where_none_that_runs_is_set() -> None:
    found = _case("pv", (None, False), (None, True), (None, True))
    assert found.volts == {"u2": 1.0} and len(found.notes) == 1
    # The one that is set is off, and keeps its own for when it runs.
    found = _case("pv", (1.05, False), (None, True))
    assert found.volts == {"u1": 1.05, "u2": 1.0}
    # A bus whose units are all off tells nobody anything.
    assert _case("pv", (None, False)).notes == []


def test_a_bus_has_the_voltage_of_the_first_unit_that_runs() -> None:
    found = _case("pv", (1.05, False), (1.01, True), (1.03, True))
    assert found.volts == {"u1": 1.05, "u2": 1.01, "u3": 1.01}
    assert found.notes == ["u3 is set to 1.03 pu and u2 on the same bus to 1.01 pu: the bus is held at 1.01 pu"]


def _balance(*units: tuple[float | None, float | None, bool]) -> Holding:
    """The rule on a reference bus with units of these outputs and set points, running or not."""
    return holding(
        CaseDocument(
            name="case",
            base_mva=100.0,
            buses=[BusRecord(key="bus:1", number=1, name=None, vn_kv=100.0, type="ref")],
            generators=[
                GeneratorRecord(key=f"u{n}", bus=1, id=str(n), p_mw=p, v_set_pu=volts, in_service=on)
                for n, (p, volts, on) in enumerate(units, 1)
            ],
        )
    )


def test_the_units_without_an_output_meet_the_balance_and_all_of_them_where_each_has_one() -> None:
    assert _balance((None, 1.0, True), (5.0, 1.0, True)).balance == {"u1"}
    assert _balance((3.0, 1.0, True), (5.0, 1.0, True)).balance == {"u1", "u2"}
    # One that is off leaves it to the others, and meets it again when it runs.
    assert _balance((None, 1.0, False), (5.0, 1.0, True)).balance == {"u1", "u2"}
    # One that holds no voltage gives what it is set to.
    assert _balance((None, 1.0, True), (None, None, True)).balance == {"u1"}
    assert _case("pv", (1.0, True)).balance == set()


def test_what_runs_of_a_bus_shares_the_difference_when_a_study_took_the_others_out() -> None:
    found = _balance((None, 1.0, True), (5.0, 1.0, True), (2.0, None, True))
    assert found.meeting(["u1", "u2", "u3"]) == ["u1"]
    assert found.meeting(["u2", "u3"]) == ["u2"]
    assert found.meeting(["u3"]) == ["u3"]
