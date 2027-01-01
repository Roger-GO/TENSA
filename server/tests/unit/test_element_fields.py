"""An element of the network named in TENSA's words is the one the engine's names give."""

from __future__ import annotations

import json
import math
from typing import Any

import pytest

from tensa.core.edit_log import AddOp, EditOp
from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import CaseDocument, ZipFractions
from tensa.engines.language import kinds
from tensa.engines.language.branch_data import line_per_unit, transformer_per_unit
from tensa.engines.language.element_fields import (
    CALLED,
    WAYS,
    element_fields,
    fields_of,
    in_model_terms,
)
from tensa.engines.language.held import HeldCase, apply_op, open_case
from tests._bare_cases import BASE_MVA, bare_case, whole_case, with_values
from tests._repo import WEB_DIR

pytestmark = pytest.mark.unit


def _held(document: CaseDocument | None = None) -> HeldCase:
    return open_case(document or bare_case())


def _added(held: HeldCase, model: str, params: dict[str, Any], number: int | None = None) -> Any:
    kind, sent = in_model_terms(held, model, params)
    op = AddOp(model=kind, params={"idx": "new", **sent}, key="new:1", number=number)
    return apply_op(held, op).records["new:1"]


def _edited(held: HeldCase, key: str, params: dict[str, Any], model: str | None = None) -> Any:
    kind, idx = held.handles[key]
    sent, params = in_model_terms(held, model or kind, params, idx)
    assert sent == kind
    return apply_op(held, EditOp(model=kind, idx=idx, params=params)).records[key]


def _bus(held: HeldCase, number: int) -> Any:
    return held.idx_of_bus[number]


# ----- the table -----


def test_every_field_has_words_and_every_kind_opens_with_what_a_person_thinks_of() -> None:
    listed = element_fields()
    for kind, items in listed.items():
        names = [item.name for item in items]
        assert len(names) == len(set(names)), kind
        assert names[0] == "name"
        for item in items:
            assert item.label and "_" not in item.label, (kind, item.name)
            assert "null" not in item.help and "base_mva" not in item.help, (kind, item.name)
        # What is always asked or shown comes before what is seldom set.
        first_more = next(i for i, item in enumerate(items) if item.name == "idx")
        assert all(item.more for item in items[first_more:] if item.name != "idx"), kind
        assert next(item for item in items if item.name == "idx").more
    assert set(CALLED.values()) == set(listed)
    for kind, ways in WAYS.items():
        used = {way for item in listed[kind] for way in item.given_as}
        assert used == {way.name for way in ways}


def test_every_parameter_named_is_one_the_kind_has() -> None:
    for kind, items in element_fields().items():
        known = kinds()["Line" if kind == "Transformer" else kind]["params"]
        for item in items:
            if item.param is not None and not item.operation and item.name != "idx":
                assert item.param in known, (kind, item.name)


def test_the_words_are_those_of_the_workbook() -> None:
    from tensa.engines.language.workbook import LOADS, column_text

    load = {item.name: item for item in element_fields()["PQ"]}
    said = column_text(LOADS, "p_mw")
    assert (load["p_mw"].label, load["p_mw"].unit) == (said.label, said.unit) == ("Active power", "MW")
    assert all("p.u." not in item.unit for items in element_fields().values() for item in items)


# ----- adding -----


@pytest.mark.parametrize("megawatts", [0.9, 33.3, 2.4, 90.0, -7.1, 1e-3, 12345.678])
def test_a_load_draws_what_was_typed_to_the_last_digit(megawatts: float) -> None:
    held = _held()
    load = _added(held, "Load", {"bus": _bus(held, 3), "p_mw": megawatts, "q_mvar": 0.1, "name": "Mill"})
    assert (load.p_mw, load.q_mvar, load.name, load.bus) == (megawatts, 0.1, "Mill", 3)
    assert load.more == {}


def test_a_bus_can_be_named_by_its_key_and_a_number_sent_as_text() -> None:
    load = _added(_held(), "PQ", {"bus": "bus:4", "p_mw": "2.5", "q_mvar": "0"})
    assert (load.bus, load.p_mw) == (4, 2.5)


def test_a_generator_with_its_limits_and_costs() -> None:
    held = _held()
    unit = _added(held, "Generator", {
        "bus": _bus(held, 2), "p_mw": 30.0, "v_set_pu": 1.02, "p_min_mw": 5.0, "p_max_mw": 70.0,
        "q_min_mvar": -20.0, "q_max_mvar": 35.0, "mbase_mva": 80.0, "cost_c1": 21.0,
        "ramp_up_mw_per_min": 2.0, "in_service": True,
    })
    assert (unit.p_mw, unit.v_set_pu, unit.q_min_mvar, unit.q_max_mvar) == (30.0, 1.02, -20.0, 35.0)
    assert (unit.op.p_min_mw, unit.op.p_max_mw, unit.op.ramp_up_mw_per_min) == (5.0, 70.0, 2.0)
    assert unit.op.cost.coefficients == [21.0, 0.0]
    assert unit.mbase_mva == 80.0


def test_a_rating_that_was_not_given_is_not_made_up() -> None:
    held = _held()
    unit = _added(held, "Generator", {"bus": _bus(held, 2), "p_mw": 30.0, "v_set_pu": 1.0})
    assert unit.mbase_mva is None and "mbase_mva" not in fields_of(unit)


def test_the_reference_generator_and_its_angle() -> None:
    held = _held()
    sent, params = in_model_terms(held, "Grid", {"bus": _bus(held, 2), "v_set_pu": 1.0, "angle_set_deg": 30.0})
    assert sent == "Slack"
    unit = _added(held, "Grid", {"bus": _bus(held, 2), "v_set_pu": 1.0, "angle_set_deg": 30.0})
    assert unit.angle_set_deg == 30.0 and math.isclose(params["a0"], math.radians(30.0))


def test_a_shunt_is_given_in_megavars() -> None:
    held = _held()
    shunt = _added(held, "Shunt", {"bus": _bus(held, 3), "b_mvar": 1.2})
    assert (shunt.b_mvar, shunt.g_mw or 0.0) == (1.2, 0.0)


def test_a_bus() -> None:
    bus = _added(_held(), "Bus", {"name": "North", "vn_kv": 12.47, "v_min_pu": 0.95, "angle_deg": 10.0}, 77)
    assert (bus.number, bus.name, bus.vn_kv, bus.v_min_pu, bus.angle_deg) == (77, "North", 12.47, 0.95, 10.0)


# ----- branches from what a person has at hand -----


def test_a_line_by_its_length_is_the_one_worked_out_by_hand() -> None:
    document = bare_case().model_copy(update={"freq_hz": 50.0})
    held = _held(document)
    line = _added(held, "Line", {
        "from_bus": _bus(held, 1), "to_bus": _bus(held, 2), "length_km": 12.0,
        "r_ohm_per_km": 0.2, "x_ohm_per_km": 0.35, "c_uf_per_km": 0.01, "rate_a_mva": 60.0,
    })
    # 110 kV on the base of the case: the ohms of 1 pu.
    ohm = 110.0**2 / BASE_MVA
    assert math.isclose(line.r_pu, 0.2 * 12.0 / ohm, rel_tol=1e-12)
    assert math.isclose(line.x_pu, 0.35 * 12.0 / ohm, rel_tol=1e-12)
    assert math.isclose(line.b_pu, 2 * math.pi * 50.0 * 0.01e-6 * 12.0 * ohm, rel_tol=1e-12)
    assert line.rate_a_mva == 60.0 and line.more == {}


def test_a_transformer_by_its_nameplate_keeps_its_rating_and_its_voltages() -> None:
    held = _held()
    given = {"from_bus": _bus(held, 3), "to_bus": _bus(held, 4), "rate_mva": 5.0, "vk_percent": 6.0, "pk_kw": 40.0}
    branch = _added(held, "Transformer", given)
    network = held.network
    assert type(branch).__name__ == "TransformerRecord"
    assert (branch.rate_mva, branch.vn_from_kv, branch.vn_to_kv) == (5.0, network.vn[3], network.vn[4])
    assert branch.r_pu == 0.008 and math.isclose(math.hypot(branch.r_pu, branch.x_pu), 0.06)
    assert branch.tap == 1.0
    # A line whose request has the data of a transformer is one.
    assert _added(held, "Line", given) == branch


@pytest.mark.parametrize(
    ("model", "params", "said"),
    [
        ("Line", {"length_km": 2.0, "r_ohm_per_km": 0.1, "x_ohm_per_km": 0.3, "x_pu": 0.1}, "given twice"),
        ("Line", {"r_ohm_per_km": 0.1, "x_ohm_per_km": 0.3}, "length_km is missing"),
        ("Line", {"length_km": 2.0, "r_ohm": 0.1}, "not both"),
        ("Line", {"length_km": -2.0, "r_ohm_per_km": 0.1}, "above 0"),
        ("Line", {"length_km": 2.0}, "says nothing"),
        ("Transformer", {"rate_mva": 5.0, "vk_percent": 6.0, "pk_kw": 400.0}, "does not fit"),
        ("Transformer", {"vk_percent": 6.0, "pk_kw": 40.0}, "rate_mva"),
        ("Transformer", {"rate_mva": 5.0, "pk_kw": 40.0}, "vk_percent is missing"),
        ("Transformer", {"rate_mva": 5.0, "vk_percent": 6.0, "x_pu": 0.05}, "given twice"),
    ],
)
def test_data_that_does_not_go_together_is_refused(model: str, params: dict[str, Any], said: str) -> None:
    held = _held()
    ends = {"from_bus": _bus(held, 1), "to_bus": _bus(held, 2)}
    with pytest.raises(ElementValidationError, match=said):
        in_model_terms(held, model, {**ends, **params})


def test_ohms_need_the_voltage_of_the_bus() -> None:
    held = _held(with_values(bare_case(), {"bus:1": {"vn_kv": None}}))
    with pytest.raises(ElementValidationError, match="no base voltage"):
        in_model_terms(held, "Line", {"from_bus": _bus(held, 1), "to_bus": _bus(held, 2), "r_ohm": 1, "x_ohm": 2})


def test_the_page_works_out_the_same_as_the_server() -> None:
    cases = json.loads((WEB_DIR / "tests" / "fixtures" / "branch-data.json").read_text(encoding="utf-8"))
    for case in cases["lines"]:
        found = line_per_unit(
            case["data"], vn_kv=case["vn_kv"], base_mva=case["base_mva"], freq_hz=case["freq_hz"]
        )
        assert found == pytest.approx(case["per_unit"], rel=1e-9)
    for case in cases["transformers"]:
        found = transformer_per_unit(case["data"], rate_mva=case["rate_mva"], r_pu=case.get("r_pu"))
        assert found == pytest.approx(case["per_unit"], rel=1e-9)
    for case in cases["refused_transformers"]:
        with pytest.raises(ValueError):
            transformer_per_unit(case["data"], rate_mva=case["rate_mva"], r_pu=case.get("r_pu"))


# ----- the old names, and mixtures -----


def test_the_names_of_the_model_work_as_they_did() -> None:
    held = _held()
    params = {"bus": 3, "p0": 0.9, "q0": 0.3, "Vn": 110.0, "idx": "a", "name": "b"}
    assert in_model_terms(held, "PQ", params) == ("PQ", params)
    machine = {"bus": 1, "gen": 1, "M": 6.0}
    assert in_model_terms(held, "GENCLS", machine) == ("GENCLS", machine)
    assert in_model_terms(held, "nothing", {"x": 1}) == ("nothing", {"x": 1})
    branch = {"bus1": 1, "bus2": 2, "r": 0.01, "x": 0.1, "tap": 0.98}
    assert in_model_terms(held, "Line", branch) == ("Line", branch)


def test_a_value_under_two_names_is_refused() -> None:
    held = _held()
    with pytest.raises(ElementValidationError, match="p_mw and p0"):
        in_model_terms(held, "PQ", {"bus": _bus(held, 3), "p_mw": 1.0, "p0": 0.01})


@pytest.mark.parametrize("value", ["", None, "much", float("nan")])
def test_a_value_that_is_no_number_is_named_by_its_label(value: Any) -> None:
    held = _held()
    with pytest.raises(ElementValidationError, match=r"Active power \(p_mw\)"):
        in_model_terms(held, "Load", {"bus": _bus(held, 3), "p_mw": value})


# ----- editing -----


def test_an_edit_reaches_the_field_and_nothing_else() -> None:
    held = _held(whole_case())
    for key, record in held.records.items():
        for name, value in fields_of(record).items():
            if name in ("in_service", "area", "zone", "owner", "cost_c0", "cost_c1", "cost_c2") or isinstance(value, str):
                continue
            wanted = float(value) * 1.03 + 0.01
            after = _edited(held, key, {name: wanted})
            assert fields_of(after)[name] == pytest.approx(wanted, rel=1e-12), (key, name)
            # An angle the case does not give is one of 0 once the element is edited.
            others = {n: v for n, v in fields_of(after).items() if n != name and not (n in ("shift_deg", "angle_set_deg") and v == 0.0)}
            before = {n: v for n, v in fields_of(record).items()
                      if n != name and not (n in ("shift_deg", "angle_set_deg") and v == 0.0)}
            assert others == pytest.approx(before, rel=1e-9), (key, name)


def test_a_load_that_varies_with_the_voltage_is_edited_at_one_pu() -> None:
    document = with_values(bare_case(), {
        "bus:3": {"v_pu": 0.9}, "load:3-1": {"zip": ZipFractions(p=[1.0, 0.0, 0.0], q=[0.0, 1.0, 0.0])},
    })
    held = _held(document)
    after = _edited(held, "load:3-1", {"p_mw": 40.0})
    assert after.p_mw == pytest.approx(40.0, rel=1e-12)
    assert after.zip.p == pytest.approx([1.0, 0.0, 0.0])


def test_a_transformer_is_edited_by_its_nameplate_against_its_own_rating() -> None:
    held = _held()
    key = held.document.transformers[0].key
    sized = open_case(with_values(bare_case(), {key: {"rate_mva": 20.0, "r_pu": 0.001, "x_pu": 0.05}}))
    after = _edited(sized, key, {"vk_percent": 8.0, "pk_kw": 100.0}, "Transformer")
    assert after.r_pu == pytest.approx(0.005) and math.hypot(after.r_pu, after.x_pu) == pytest.approx(0.08)
    assert after.rate_mva == 20.0


def test_a_switch_is_a_yes_or_a_no() -> None:
    held = _held()
    assert _edited(held, "load:3-1", {"in_service": False}).in_service is False
    assert _edited(held, "load:3-1", {"in_service": "true"}).in_service is True


# ----- the inertia of a machine -----


def test_a_classical_machine_takes_h_and_holds_twice_it() -> None:
    held = _held()
    sent, params = in_model_terms(held, "GENCLS", {"bus": 1, "gen": 1, "H": 4.0})
    assert (sent, params) == ("GENCLS", {"bus": 1, "gen": 1, "M": 8.0})
    # M is what the engine calls it, and still says the same.
    assert in_model_terms(held, "GENCLS", {"M": 8.0})[1] == {"M": 8.0}
    assert in_model_terms(held, "GENCLS", {"H": 4.0, "M": 8.0})[1] == {"M": 8.0}


@pytest.mark.parametrize(
    ("params", "said"),
    [({"H": 4.0, "M": 6.0}, "disagree"), ({"H": 0.0}, "above zero"), ({"H": "heavy"}, "H")],
)
def test_an_inertia_that_cannot_be_is_refused(params: dict[str, Any], said: str) -> None:
    with pytest.raises(ElementValidationError, match=said):
        in_model_terms(_held(), "GENCLS", params)
