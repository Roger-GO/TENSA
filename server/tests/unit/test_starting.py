"""Where a power flow starts at a bus the case gives no voltage for."""

from __future__ import annotations

from typing import Any

import pytest

from tensa.engines.case_doc import CaseDocument, validate_case_document
from tensa.engines.starting import starting_voltages


def _case(**buses: dict[str, Any]) -> CaseDocument:
    """A source, a transformer that turns the phase, a load behind it and a line to nothing.

    The reactance of the transformer is 0.1 pu on 50 MVA, 0.2 pu on the base of 100 MVA."""
    stored = {f"bus_{n}": {} for n in (1, 2, 3, 4)} | buses
    return validate_case_document({
        "tensa_case": 1, "name": "turned", "base_mva": 100.0, "freq_hz": 50.0,
        "buses": [
            {"key": f"bus:{n}", "number": n, "vn_kv": 110.0 if n == 1 else 20.0,
             "type": "ref" if n == 1 else "pq", **stored[f"bus_{n}"]}
            for n in (1, 2, 3, 4)
        ],
        "transformers": [{"key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1", "x_pu": 0.1,
                          "rate_mva": 50.0, "shift_deg": 150.0}],
        "lines": [{"key": "branch:2-3-1", "from": 2, "to": 3, "ckt": "1", "x_pu": 0.05}],
        "generators": [{"key": "gen:1-1", "bus": 1, "id": "1", "v_set_pu": 1.02, "angle_set_deg": 10.0}],
        "loads": [{"key": "load:2-1", "bus": 2, "id": "1", "p_mw": 40.0, "q_mvar": 0.0}],
    })  # fmt: skip


#: The load of 0.4 pu over 0.2 pu of reactance, in degrees.
_DROP = 0.08 * 57.29577951308232


def test_a_bus_with_no_voltage_starts_at_the_angle_of_the_flow() -> None:
    start = starting_voltages(_case())
    assert start[1] == (1.02, 10.0)
    for number in (2, 3):
        assert start[number] == pytest.approx((1.0, 10.0 - 150.0 - _DROP))


def test_a_part_with_no_known_angle_starts_at_zero() -> None:
    assert starting_voltages(_case())[4] == (1.0, 0.0)


def test_what_the_case_gives_stands_and_leads_the_rest() -> None:
    document = _case(bus_2={"v_pu": 0.97, "angle_deg": -120.0})
    start = starting_voltages(document)
    assert start[2] == (0.97, -120.0)
    assert start[3] == pytest.approx((1.0, -120.0))
    afresh = starting_voltages(document, afresh=True)
    assert afresh[2] == pytest.approx((1.0, 10.0 - 150.0 - _DROP))


def test_buses_a_closed_jumper_joins_start_at_one_angle() -> None:
    document = _case()
    jumper = {"key": "jumper:1", "kind": "Jumper", "refs": {"bus1": "bus:3", "bus2": "bus:4"}}
    data = document.model_dump(by_alias=True) | {"devices": [jumper]}
    assert starting_voltages(validate_case_document(data))[4][1] == pytest.approx(-140.0 - _DROP)


def test_a_shunt_draws_and_a_series_capacitor_turns_the_other_way() -> None:
    """The conductance draws 40 MW at 1 pu, as the load does, through -0.05 pu to bus 3."""
    data = _case().model_dump(by_alias=True)
    data["lines"][0]["x_pu"] = -0.05
    data["shunts"] = [{"key": "shunt:3-1", "bus": 3, "id": "1", "g_mw": 40.0, "b_mvar": 0.0}]
    start = starting_voltages(validate_case_document(data))
    assert start[2][1] == pytest.approx(-140.0 - 2 * _DROP)
    assert start[3][1] == pytest.approx(-140.0 - 2 * _DROP + _DROP / 4)


def test_reactances_that_cancel_at_a_bus_still_give_it_an_angle() -> None:
    data = _case().model_dump(by_alias=True)
    data["lines"] = [
        {"key": "branch:2-3-1", "from": 2, "to": 3, "ckt": "1", "x_pu": 0.05},
        {"key": "branch:2-3-2", "from": 2, "to": 3, "ckt": "2", "x_pu": -0.05},
    ]
    start = starting_voltages(validate_case_document(data))
    assert start[3] == pytest.approx((1.0, -140.0 - _DROP))


def test_the_phases_of_a_three_phase_part_start_a_third_of_a_turn_apart() -> None:
    data = _case().model_dump(by_alias=True)
    more = [{"key": f"bus:{n}", "number": n, "vn_kv": 20.0, "type": "pq"} for n in (5, 6)]
    phases = {"bus": "bus:3", "busa": "bus:4", "busb": "bus:5", "busc": "bus:6"}
    data["buses"] += more
    data["devices"] = [{"key": "fortescue:3-1", "kind": "Fortescue", "refs": phases, "params": {"x": 0.1}}]
    start = starting_voltages(validate_case_document(data))
    at = start[3][1]
    assert [start[n][1] for n in (4, 5, 6)] == pytest.approx([at, at - 120.0, at + 120.0])
