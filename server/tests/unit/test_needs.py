"""What an analysis lacks, rule by rule, read off a document without an engine.

``tests/integration/test_analysis_needs.py`` holds the needs that a value can meet to the
engines. Here are the ones no single value meets, those no analysis is stopped by, and what is
true of every place: it names a column the workbook has, and a suggestion says where it is from.
"""

from __future__ import annotations

from typing import Any

import openpyxl
import pytest

from tensa.api.routes.analyses import listing_of
from tensa.engines.analyses import ANALYSES, ENGINE_OPTIONS, readiness, workbook_readiness
from tensa.engines.case_doc import CaseDocument, CostCurveRecord, DeviceRecord
from tensa.engines.lacking import lacking_in
from tensa.engines.language.fill import FIELDS, field_text, fill
from tensa.engines.language.held import open_case
from tensa.engines.language.workbook import write_workbook
from tensa.engines.needs import (
    ASSUMED,
    KNOWN,
    RULES,
    Missing,
    needs_of,
    too_little_power,
    view_of,
)
from tensa.engines.ops import ENGINE_LABELS
from tests._bare_cases import bare_case, whole_case, with_operation_of, with_values, without_machine

_ENGINES = {item.routine: item.engines for item in ANALYSES}


def _needs(document: CaseDocument, routine: str) -> dict[str, Missing]:
    found = needs_of(view_of(document), routine, _ENGINES[routine])
    return {row.id: row for row in (*found.missing, *found.conditional)}


def _assumed(document: CaseDocument, routine: str) -> dict[str, Missing]:
    return {row.id: row for row in needs_of(view_of(document), routine, _ENGINES[routine]).assumed}


def test_every_analysis_has_its_needs_read() -> None:
    assert {item.routine for item in ANALYSES} == KNOWN
    named = {routine for rule in (*RULES, *ASSUMED) for routine in rule.routines}
    assert named <= KNOWN
    for rule in (*RULES, *ASSUMED):
        reached = {engine for routine in rule.routines for engine in _ENGINES[routine]}
        assert rule.engines <= reached, rule


def test_every_field_to_fill_in_has_its_column_in_the_workbook(tmp_path: Any) -> None:
    path = tmp_path / "whole.xlsx"
    write_workbook(whole_case(machines=True), path)
    book = openpyxl.load_workbook(path)
    for kind, fields in FIELDS.items():
        for name in fields:
            said = field_text(kind, name)
            assert said.sheet in book.sheetnames, (kind, name)
            headers = {str(cell.value) for row in book[said.sheet].iter_rows(max_row=6) for cell in row}
            assert said.column in headers, (kind, name, said.column)
            assert said.label


def test_a_place_says_what_it_is_for_and_where_its_suggestion_is_from() -> None:
    for row in readiness(bare_case()):
        for need in (*row.missing, *row.conditional):
            assert need.detail and len(need.detail.split()) > 4
            for place in need.places:
                assert place.why and place.label and place.sheet and place.column
                assert place.suggestion is None or place.suggestion.source


def test_a_bare_case_and_a_whole_one() -> None:
    ready = {row.routine: row for row in readiness(whole_case())}
    assert not [row.routine for row in ready.values() if row.missing and row.routine not in ("eig", "tds", "ring_down")]
    bare = {row.routine: row for row in readiness(bare_case())}
    assert bare["pflow"].ready and not bare["opf"].ready
    # Every unit in service, both limits of each, and one cost: the one out of service needs none.
    assert [(row.id, row.values) for row in bare["opf"].missing] == [("cost", 2), ("active-limits", 4)]
    assert {place.key for row in bare["opf"].missing for place in row.places} == {"gen:1-1", "gen:2-1"}


@pytest.mark.parametrize(
    ("change", "routine", "need", "keys"),
    [
        ({"base_mva": None}, "pflow", "system-base", {"system"}),
        ({"buses": []}, "pflow", "bus", set()),
    ],
)
def test_what_the_system_itself_lacks(
    change: dict[str, Any], routine: str, need: str, keys: set[str]
) -> None:
    document = whole_case().model_copy(update=change)
    if need == "bus":
        document = document.model_copy(update={name: [] for name in ("lines", "transformers", "generators", "loads")})
    found = _needs(document, routine)[need]
    assert {place.key for place in found.places} == keys


def test_a_case_whose_generators_are_all_out_of_service_can_have_one_put_in() -> None:
    document = with_values(whole_case(), dict.fromkeys(("gen:1-1", "gen:2-1"), {"in_service": False}))
    found = _needs(document, "pflow")["generator-in-service"]
    assert found.enough == "one" and found.values == 1
    assert {(place.key, place.field) for place in found.places} == {
        (key, "in_service") for key in ("gen:1-1", "gen:2-1", "gen:2-2")
    }


def test_a_cost_no_engine_can_take_is_told_for_that_engine() -> None:
    concave = CostCurveRecord(kind="polynomial", coefficients=[-0.02, 30.0, 0.0])
    held = lambda cost: open_case(with_operation_of(whole_case(), "gen:2-1", cost=cost))  # noqa: E731
    needs = _needs(held(concave).document, "opf")
    assert set(needs["convex-cost"].engines) == {"sienna", "pandapower"}
    (place,) = needs["convex-cost"].places
    assert (place.field, place.now) == ("cost_c2", -0.02)
    straightened = fill(held(concave), {"gen:2-1": {"cost_c2": 0.0}}).document
    assert "convex-cost" not in _needs(straightened, "opf")
    cubic = CostCurveRecord(kind="polynomial", coefficients=[0.001, 0.02, 30.0, 0.0])
    needs = _needs(held(cubic).document, "opf")
    assert needs["polynomial-cost"].engines == ("veragrid",)
    (place,) = needs["polynomial-cost"].places
    replaced = fill(held(cubic), {"gen:2-1": {place.field: 30.0}}).document
    assert "polynomial-cost" not in _needs(replaced, "opf")


def test_costs_in_pieces_beside_a_quadratic_one_stop_pandapower_alone() -> None:
    pieces = CostCurveRecord(kind="piecewise", points=[(5.0, 100.0), (30.0, 700.0), (50.0, 1400.0)])
    square = CostCurveRecord(kind="polynomial", coefficients=[0.02, 30.0, 0.0])
    document = with_operation_of(with_operation_of(whole_case(), "gen:2-1", cost=pieces), "gen:1-1", cost=square)
    assert _needs(document, "opf")["mixed-costs"].engines == ("pandapower",)
    straight = with_operation_of(whole_case(), "gen:2-1", cost=pieces)
    assert "mixed-costs" not in _needs(straight, "opf")


def test_a_part_of_the_network_that_cannot_carry_its_loads_is_told_before_a_dispatch() -> None:
    """The units of the whole give enough, and the ones of the part that stands alone do not."""
    from tests._sienna import document_of

    def case(most: float | None, joined: bool = False, zip_p: list[float] | None = None) -> CaseDocument:
        load: dict[str, Any] = {"p_mw": 10.0, "q_mvar": 0.0}
        if zip_p is not None:
            load["zip"] = {"p": zip_p, "q": [0.0, 0.0, 1.0]}
        given = document_of(
            "ref pv ref pq", [(1, 2), (3, 4), (2, 3)],
            [(1, {"p_mw": 5.0}), (2, {"p_mw": 5.0}), (3, {"p_mw": 5.0})],
            [(2, {"p_mw": 20.0, "q_mvar": 0.0}), (4, load)],
        )
        given["lines"][2]["in_service"] = joined
        for unit, limit in zip(given["generators"], (100.0, 100.0, most), strict=True):
            unit["op"] = {"p_min_mw": 0.0, "p_max_mw": limit}
        return CaseDocument.model_validate(given)

    found = _needs(case(9.0), "opf")["too-little-power"]
    assert "draw 10 MW and it gives 9 MW at most" in found.detail
    assert [(place.key, place.field, place.now) for place in found.places] == [("gen:3-1", "p_max_mw", 9.0)]
    assert found.when == "unless the network is left out (copper plate)"
    assert too_little_power(case(9.0)) == found.detail
    # One that is given the power, is joined to the rest or has a limit that is not known.
    for enough in (case(10.0), case(9.0, joined=True), case(None)):
        assert too_little_power(enough) is None
    # A load that falls with the voltage can be carried by less than it draws at 1 pu.
    assert too_little_power(case(9.0, zip_p=[0.5, 0.0, 0.5])) is None
    assert too_little_power(case(4.0, zip_p=[0.5, 0.0, 0.5])) is not None
    # A commitment and a series answer with what is not served, so they are not stopped.
    assert "too-little-power" not in _needs(case(9.0), "uc")


def test_crossed_reactive_limits_are_shown_with_what_they_are() -> None:
    document = with_values(whole_case(), {"gen:1-1": {"q_min_mvar": 50.0, "q_max_mvar": -10.0}})
    found = _needs(document, "opf")["crossed-limits"]
    assert found.engines == ("pandapower",)
    assert [(place.field, place.now) for place in found.places] == [("q_min_mvar", 50.0), ("q_max_mvar", -10.0)]


def test_a_phase_shifter_in_service_stops_the_ptdf_model_of_sienna() -> None:
    shifted = with_values(whole_case(), {"branch:3-4-1": {"shift_deg": 30.0}})
    found = _needs(shifted, "uc")["phase-shifter"]
    assert found.engines == ("sienna",) and found.values == 0
    assert "branch:3-4-1" in found.detail and "ptdf" in found.when
    out = with_values(shifted, {"branch:3-4-1": {"in_service": False}})
    assert "phase-shifter" not in _needs(out, "uc")


def test_a_unit_without_a_machine_is_told_by_what_each_engine_makes_of_it() -> None:
    case = without_machine(whole_case(machines=True), "gen:2-1")
    assert _needs(case, "tds")["every-machine"].engines == ("sienna", "veragrid")
    taken = {name: found for name, found in _assumed(case, "tds").items() if found.need == "dynamics"}
    assert {name: found.engines for name, found in taken.items()} == {"static-units": ("andes",)}
    assert [(place.key, place.field) for place in taken["static-units"].places] == [
        ("gen:2-1", "GENCLS.M"), ("gen:2-1", "GENCLS.xd1"),
    ]
    whole = whole_case(machines=True)
    assert "every-machine" not in _needs(whole, "tds") and "static-units" not in _assumed(whole, "tds")


def test_two_areas_that_nothing_joins() -> None:
    ties = ("branch:1-2-1", "branch:1-2-2", "branch:1-3-1")
    apart = with_values(whole_case(), dict.fromkeys(ties, {"in_service": False}))
    # Each on its own network, so nothing can be moved from one to the other either.
    assert set(_needs(apart, "transfer_capacity")) == {"tie", "area-generation"}
    assert set(_needs(apart, "optimal_transfer_capacity")) == {"tie"}


def test_a_transfer_moves_the_output_of_a_generator_in_each_area() -> None:
    # Loads alone in the second area: nothing there can be turned down.
    fed = with_values(whole_case(), {"bus:2": {"area": 1}})
    found = _needs(fed, "transfer_capacity")["area-generation"]
    assert found.values == 0 and not found.places and "Add a generator" in found.detail
    assert "area-generation" not in _needs(fed, "optimal_transfer_capacity")

    still = with_values(whole_case(), {"gen:2-1": {"p_mw": 0.0}, "gen:2-2": {"p_mw": 12.0}})
    found = _needs(still, "transfer_capacity")["area-generation"]
    assert found.enough == "one" and found.values == 1
    assert [(place.key, place.field, place.now) for place in found.places] == [
        ("gen:2-1", "p_mw", 0.0), ("gen:2-2", "in_service", False),
    ]
    # A unit of a reference bus gets an output with the balance of the network.
    leading = with_values(still, {"bus:1": {"type": "pv"}, "bus:2": {"type": "ref"}})
    assert "area-generation" not in _needs(leading, "transfer_capacity")


@pytest.mark.parametrize(("engine", "kind"), [("sienna", "ESST3A"), ("andes", "WPIDHY")])
def test_a_dynamic_model_an_engine_lacks_is_named_with_what_lets_it_run(engine: str, kind: str) -> None:
    case = whole_case(machines=True)
    more = [
        DeviceRecord(key=f"{unit}/more", kind=kind, refs={"syn": f"{unit}/machine"}, params={})
        for unit in ("gen:1-1", "gen:2-1")
    ]
    case = case.model_copy(update={"devices": [*case.devices, *more]})
    assert [row["model"] for row in lacking_in(engine, case)] == [kind, kind]
    found = _needs(case, "tds")["models-lacking"]
    assert found.engines == (engine,)
    assert found.detail == f"{ENGINE_LABELS[engine]} has no model for {kind} (2 devices)."
    # The option it names is one the engine has for the analysis.
    assert found.settled_by in {option.name for option in ENGINE_OPTIONS[engine, "tds"]}


def test_what_is_assumed_is_told_with_the_places_to_say_otherwise() -> None:
    document = with_values(
        whole_case(),
        {"gen:2-1": {"v_set_pu": None, "p_mw": None}, "load:4-1": {"q_mvar": None}, "bus:3": {"vn_kv": None}},
    )
    found = _assumed(document, "pflow")
    assert {"setpoint-assumed", "output-assumed", "load-assumed", "voltage-assumed"} <= set(found)
    assert [(place.key, place.field) for place in found["load-assumed"].places] == [("load:4-1", "q_mvar")]
    # The other generator on its bus holds the voltage it is asked for.
    suggestion = found["voltage-assumed"].places[0].suggestion
    assert suggestion is not None and suggestion.value == 110.0
    assert not {"setpoint-assumed", "voltage-assumed"} & set(_assumed(whole_case(), "pflow"))


def test_the_sheet_of_the_analyses_has_the_columns_to_fill_in() -> None:
    rows = workbook_readiness(bare_case())
    opf = [row for row in rows if row.label == "Optimal power flow"]
    assert not opf[0].ready
    said = {(row.sheet, row.column): row.keys for row in opf if row.sheet}
    assert said[("Generator costs", "Upper active limit (MW)")] == {"gen:1-1", "gen:2-1"}


def test_every_case_can_be_filled_in_and_an_analysis_alone_comes_with_its_places() -> None:
    here = listing_of(bare_case(), "opf")
    assert here.can_fill and here.can_fill_reason is None
    # An analysis alone comes with its places, and the whole list with their number.
    assert here.analyses[0].missing[0].places
    whole = {row.routine: row for row in listing_of(bare_case(), None).analyses}
    assert not whole["opf"].missing[0].places and whole["opf"].missing[0].count == 2
