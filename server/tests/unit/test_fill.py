"""Values put into an open case: taken together or not at all, in the units of the document."""

from __future__ import annotations

from typing import Any

import pytest

from tensa.core.edit_log import EditOp, FillOp, step_of
from tensa.core.errors import FillError
from tensa.engines.case_doc import CaseDocument, CostCurveRecord
from tensa.engines.language.fill import fill
from tensa.engines.language.held import HeldCase, apply_op, apply_ops, open_case
from tests._bare_cases import BASE_MVA, bare_case, whole_case, with_operation_of, with_values


def _unit(held: HeldCase, key: str) -> Any:
    return next(unit for unit in held.document.generators if unit.key == key)


def _problems(document: CaseDocument, values: dict[str, dict[str, Any]]) -> list[tuple[str, str]]:
    held = open_case(document)
    before = held.document.model_dump_json()
    with pytest.raises(FillError) as refused:
        fill(held, values)
    assert held.document.model_dump_json() == before
    return [(problem.key, problem.field) for problem in refused.value.problems]


def test_many_values_on_many_elements_are_one_new_case() -> None:
    held = open_case(bare_case())
    done = fill(
        held,
        {
            "gen:1-1": {"cost_c1": 21.0, "cost_c2": 0.01, "p_min_mw": 5, "p_max_mw": "70", "ramp_up_mw_per_min": 2.0},
            "gen:2-1": {"cost_c1": 30.0, "startup_usd": 100.0},
            "bus:4": {"v_min_pu": 0.92, "area": 3},
            "branch:1-2-2": {"rate_a_mva": 60.0},
            "branch:3-4-1": {"tap": 1.02},
            "load:4-1": {"q_mvar": 5.0},
        },
    )
    first, second = _unit(done, "gen:1-1").op, _unit(done, "gen:2-1").op
    assert first.cost.coefficients == [0.01, 21.0, 0.0]
    assert (first.p_min_mw, first.p_max_mw, first.ramp_up_mw_per_min) == (5.0, 70.0, 2.0)
    assert (first.initial_p_mw, first.initial_status) == (20.0, "on")
    assert second.cost.coefficients == [30.0, 0.0] and second.cost.startup_usd == 100.0
    # What was not given stays unsaid.
    assert second.p_max_mw is None and first.ramp_down_mw_per_min is None
    assert (done.document.buses[3].v_min_pu, done.document.buses[3].v_max_pu) == (0.92, None)
    assert done.document.buses[3].area == 3
    assert [line.rate_a_mva for line in done.document.lines] == [None, 60.0, None, None, None]
    assert done.document.transformers[0].tap == 1.02
    assert done.document.loads[1].q_mvar == 5.0
    # The case that was open is another one, and still as it was.
    assert held.document == open_case(bare_case()).document


@pytest.mark.parametrize(
    ("values", "wrong"),
    [
        ({"gen:9-1": {"cost_c1": 1.0}}, ("gen:9-1", "")),
        ({"gen:1-1": {"colour": 1.0}}, ("gen:1-1", "colour")),
        ({"gen:1-1": {"cost_c1": "20 USD"}}, ("gen:1-1", "cost_c1")),
        ({"gen:1-1": {"cost_c1": float("nan")}}, ("gen:1-1", "cost_c1")),
        ({"gen:1-1": {"cost_c1": True}}, ("gen:1-1", "cost_c1")),
        ({"gen:1-1": {"cost_c2": -0.1, "cost_c1": 3.0}}, ("gen:1-1", "cost_c2")),
        ({"branch:1-2-1": {"rate_a_mva": 0.0}}, ("branch:1-2-1", "rate_a_mva")),
        ({"branch:1-2-1": {"x_pu": 0}}, ("branch:1-2-1", "x_pu")),
        ({"bus:3": {"area": 1.5}}, ("bus:3", "area")),
        ({"bus:3": {"type": "pv"}}, ("bus:3", "type")),
        ({"bus:3": {"type": "ref"}}, ("bus:3", "type")),
        # A value others are per unit of is not replaced here.
        ({"bus:3": {"vn_kv": 132.0}}, ("bus:3", "vn_kv")),
        ({"system": {"base_mva": 100.0}}, ("system", "base_mva")),
        ({"gen:1-1": {"mbase_mva": 90.0}}, ("gen:1-1", "mbase_mva")),
        # Half a machine, and a start-up with no cost.
        ({"gen:1-1": {"GENCLS.M": 6.0}}, ("gen:1-1", "GENCLS.xd1")),
        ({"gen:1-1": {"startup_usd": 6.0}}, ("gen:1-1", "startup_usd")),
        # Limits the wrong way round.
        ({"gen:1-1": {"p_min_mw": 50.0, "p_max_mw": 20.0}}, ("gen:1-1", "p_max_mw")),
        ({"bus:2": {"v_min_pu": 1.1, "v_max_pu": 0.9}}, ("bus:2", "v_max_pu")),
    ],
)
def test_one_value_that_will_not_do_stops_them_all(
    values: dict[str, dict[str, Any]], wrong: tuple[str, str]
) -> None:
    assert _problems(bare_case(), values) == [wrong]
    beside = {"load:3-1": {"q_mvar": 9.0}, **values}
    assert _problems(bare_case(), beside) == [wrong]


def test_everything_that_is_wrong_is_said_at_once() -> None:
    values = {"gen:1-1": {"cost_c1": "x", "p_max_mw": "y"}, "branch:1-2-1": {"rate_a_mva": -1.0}}
    assert _problems(bare_case(), values) == [
        ("gen:1-1", "cost_c1"), ("gen:1-1", "p_max_mw"), ("branch:1-2-1", "rate_a_mva"),
    ]


def test_a_limit_is_held_against_the_one_the_case_has() -> None:
    assert _problems(whole_case(), {"gen:1-1": {"p_max_mw": 2.0}}) == [("gen:1-1", "p_max_mw")]


def test_a_cost_in_pieces_is_replaced_and_a_quadratic_one_keeps_its_other_terms() -> None:
    pieces = CostCurveRecord(kind="piecewise", points=[(5.0, 100.0), (50.0, 1400.0)])
    square = CostCurveRecord(kind="polynomial", coefficients=[0.02, 30.0, 7.0])
    document = with_operation_of(with_operation_of(whole_case(), "gen:1-1", cost=pieces), "gen:2-1", cost=square)
    done = fill(open_case(document), {"gen:1-1": {"cost_c1": 25.0}, "gen:2-1": {"cost_c1": 26.0}})
    assert _unit(done, "gen:1-1").op.cost.coefficients == [25.0, 0.0]
    assert _unit(done, "gen:2-1").op.cost.coefficients == [0.02, 26.0, 7.0]


def test_the_reference_bus_gets_a_generator_that_holds_the_angle() -> None:
    held = open_case(with_values(bare_case(), {"bus:1": {"type": "pv"}, "gen:2-1": {"in_service": False},
                                               "gen:2-2": {"in_service": True}}))
    done = fill(held, {"bus:2": {"type": "ref"}})
    assert done.document.buses[1].type == "ref"
    # The first unit in service on it, not the first one.
    assert done.handles["gen:2-2"][0] == "Slack" and done.handles["gen:2-1"][0] != "Slack"
    assert len(set(done.handles.values())) == len(done.handles)


def test_one_of_two_reference_buses_is_made_to_hold_its_voltage_alone() -> None:
    both = with_values(bare_case(), {"bus:1": {"type": "ref"}, "bus:2": {"type": "ref"},
                                     "gen:2-1": {"in_service": True}})
    held = open_case(both)
    done = fill(held, {"bus:2": {"type": "pv"}})
    assert [bus.type for bus in done.document.buses][:2] == ["ref", "pv"]
    assert done.handles["gen:2-1"][0] == "PV" and done.handles["gen:1-1"][0] == "Slack"
    assert len(set(done.handles.values())) == len(done.handles)
    assert _problems(done.document, {"bus:1": {"type": "pv"}}) == [("bus:1", "type")]
    # Two values that are right one at a time leave the network without a reference.
    left = _problems(both, {"bus:1": {"type": "pv"}, "bus:2": {"type": "pv"}})
    assert left == [("bus:1", "type"), ("bus:2", "type")]
    # The reference is moved in one go.
    moved = fill(done, {"bus:1": {"type": "pv"}, "bus:2": {"type": "ref"}})
    assert [bus.type for bus in moved.document.buses][:2] == ["pv", "ref"]
    assert moved.handles["gen:2-1"][0] == "Slack" and moved.handles["gen:1-1"][0] == "PV"


@pytest.mark.parametrize(("rating", "expected"), [(80.0, 80.0), (None, BASE_MVA)])
def test_a_machine_is_on_the_rating_of_its_unit_or_on_the_system_base(
    rating: float | None, expected: float
) -> None:
    document = with_values(bare_case(), {"gen:1-1": {"mbase_mva": rating}})
    done = fill(open_case(document), {"gen:1-1": {"GENCLS.M": 6.0, "GENCLS.xd1": 0.3}})
    (machine,) = done.document.devices
    assert machine.kind == "GENCLS" and machine.refs == {"bus": "bus:1", "gen": "gen:1-1"}
    assert machine.params["Sn"] == expected and machine.params["Vn"] == 110.0
    assert (machine.params["M"], machine.params["xd1"]) == (6.0, 0.3)
    assert "D" not in machine.params or machine.params["D"] == 0.0
    # The unit has the reactance of its machine, and a second fill changes that machine.
    again = fill(done, {"gen:1-1": {"GENCLS.M": 7.5}})
    assert len(again.document.devices) == 1 and again.document.devices[0].params["M"] == 7.5
    assert again.document.devices[0].params["xd1"] == 0.3


def test_a_generator_with_another_machine_keeps_it() -> None:
    document = whole_case(machines=True)
    round_rotor = document.devices[0].model_copy(update={"kind": "GENROU"})
    document = document.model_copy(update={"devices": [round_rotor, *document.devices[1:]]})
    assert _problems(document, {"gen:1-1": {"GENCLS.M": 6.0, "GENCLS.xd1": 0.3}}) == [("gen:1-1", "GENCLS.M")]
    assert _problems(document, {"gen:1-1": {"x_subtransient_pu": 0.2}}) == [("gen:1-1", "x_subtransient_pu")]


def test_a_generator_put_in_service() -> None:
    done = fill(open_case(whole_case()), {"gen:2-2": {"in_service": True}})
    assert _unit(done, "gen:2-2").in_service and _unit(done, "gen:2-2").op.initial_status == "on"


def test_the_reactance_of_a_unit_stays_when_the_unit_is_edited_after() -> None:
    held = fill(open_case(bare_case()), {"gen:1-1": {"x_subtransient_pu": 0.21}})
    kind, idx = held.handles["gen:1-1"]
    edited = apply_op(held, EditOp(kind, idx, {"v0": 1.03}))
    assert _unit(edited, "gen:1-1").v_set_pu == 1.03
    assert _unit(edited, "gen:1-1").x_subtransient_pu == 0.21


def test_a_fill_is_one_step_of_the_edit_log() -> None:
    op = FillOp({"gen:1-1": {"cost_c1": 20.0, "p_max_mw": 60.0}, "gen:2-1": {"cost_c1": 30.0}})
    step = step_of(op)
    assert (step.op, step.idx, step.also) == ("fill", "gen:1-1", 1)
    assert set(step.params) == {"cost_c1", "p_max_mw"}
    held = open_case(bare_case())
    assert apply_ops(held, [op]).document == fill(held, op.values).document


def test_a_base_voltage_reaches_what_was_rated_by_it_whatever_comes_first() -> None:
    document = with_values(bare_case(), {"bus:1": {"vn_kv": None}})
    given = {"gen:1-1": {"GENCLS.M": 6.0, "GENCLS.xd1": 0.3}, "bus:1": {"vn_kv": 132.0}}
    done = fill(open_case(document), given)
    assert done.document.devices[0].params["Vn"] == 132.0
    first = fill(open_case(document), {"gen:1-1": given["gen:1-1"]})
    after = fill(first, {"bus:1": given["bus:1"]})
    assert after.document.devices[0].params["Vn"] == 132.0
