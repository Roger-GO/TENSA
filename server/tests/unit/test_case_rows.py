"""Rows of a study's table made of what the case holds (``engines/case_rows.py``)."""

from __future__ import annotations

import math

import pytest

from tensa.api.routes.analyses import _areas
from tensa.core.errors import ElementValidationError
from tensa.engines.analyses import ANALYSES, ENGINE_OPTIONS
from tensa.engines.case_doc import (
    BusRecord,
    CaseDocument,
    GeneratorRecord,
    LineRecord,
    LoadRecord,
    TransformerRecord,
)
from tensa.engines.case_rows import case_rows, row_kinds
from tensa.engines.routines import ROUTINES, Option, check_values, routine

ALL_OPTIONS = [
    (item.routine, option)
    for item in ANALYSES
    for option in (
        *item.options,
        *(one for engine in item.engines for one in ENGINE_OPTIONS.get((engine, item.routine), ())),
    )
]


@pytest.fixture
def document() -> CaseDocument:
    return CaseDocument.model_construct(
        base_mva=100.0,
        buses=[
            BusRecord(key="bus:1", number=1, vn_kv=100.0, type="ref"),
            BusRecord(key="bus:2", number=2, vn_kv=100.0, type="pq"),
            BusRecord(key="bus:3", number=3, vn_kv=20.0, type="pq"),
        ],
        lines=[
            LineRecord.model_validate(
                {"key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1", "r_pu": 0.01, "x_pu": 0.1,
                 "b_pu": 0.02, "rate_a_mva": 150.0}
            ),
            LineRecord.model_validate(
                {"key": "branch:1-2-2", "from": 1, "to": 2, "ckt": "2", "r_pu": 0.01, "x_pu": 0.1,
                 "b_pu": 0.02, "rate_a_mva": 0.0}
            ),
            LineRecord.model_validate(
                {"key": "branch:1-2-3", "from": 1, "to": 2, "ckt": "3", "in_service": False}
            ),
        ],
        transformers=[
            TransformerRecord.model_validate(
                {"key": "branch:3-2-1", "from": 3, "to": 2, "ckt": "1", "rate_a_mva": 50.0}
            )
        ],
        generators=[
            GeneratorRecord(key="gen:1-1", bus=1, id="1"),
            GeneratorRecord(key="gen:2-1", bus=2, id="1"),
        ],
        loads=[LoadRecord(key="load:2-1", bus=2, id="1"), LoadRecord(key="load:3-1", bus=3, id="1")],
        shunts=[],
        dynamics=[],
    )


def test_a_relay_picks_up_over_the_rating_of_its_branch(document: CaseDocument) -> None:
    found = case_rows(document, "protection", "relays", ["branch:1-2-1", "branch:1-2-2"])
    rated = 150.0 / (math.sqrt(3.0) * 100.0)
    assert found.rows[0]["pickup_ka"] == pytest.approx(1.25 * rated, rel=5e-3)
    assert found.rows[0]["curve"] == "standard" and found.rows[0]["end"] == "from"
    # A rating of zero is none: nothing is made up for it, and the note names the branch.
    assert found.rows[1]["pickup_ka"] is None
    assert any("branch:1-2-2" in note and "no rating" in note for note in found.notes)


def test_a_length_comes_from_the_reactance_and_says_so(document: CaseDocument) -> None:
    found = case_rows(document, "conductor_choice", "lengths")
    assert found.rows[0] == {"key": "branch:1-2-1", "km": pytest.approx(0.1 * 100.0 / 0.4)}
    assert "0.4 ohm/km" in found.notes[0]
    assert [row["key"] for row in found.rows] == ["branch:1-2-1", "branch:1-2-2"], "in service only"


def test_a_tap_changer_holds_the_side_without_a_unit(document: CaseDocument) -> None:
    (row,) = case_rows(document, "tap_control", "controls").rows
    assert row["bus"] == "bus:3"


@pytest.mark.parametrize(("from_kv", "to_kv", "held"), [(100.0, 20.0, "bus:3"), (20.0, 100.0, "bus:2")])
def test_a_tap_changer_between_two_sides_without_a_unit_holds_the_lower_voltage(
    document: CaseDocument, from_kv: float, to_kv: float, held: str
) -> None:
    changed = document.model_copy(deep=True)
    changed.generators = [unit for unit in changed.generators if unit.bus == 1]
    # Both sides are fed without the transformer too.
    changed.lines[1].to_bus = 3
    buses = {bus.number: bus for bus in changed.buses}
    buses[2].vn_kv, buses[3].vn_kv = from_kv, to_kv
    (row,) = case_rows(changed, "tap_control", "controls").rows
    assert row["bus"] == held


def test_a_tap_changer_holds_the_side_it_feeds(document: CaseDocument) -> None:
    changed = document.model_copy(deep=True)
    changed.generators = [unit for unit in changed.generators if unit.bus == 1]
    buses = {bus.number: bus for bus in changed.buses}
    buses[2].vn_kv, buses[3].vn_kv = 20.0, 100.0
    (row,) = case_rows(changed, "tap_control", "controls").rows
    assert row["bus"] == "bus:3", "though it has the higher voltage"


def test_a_tap_changer_between_two_held_sides_is_left_out_and_named(document: CaseDocument) -> None:
    changed = document.model_copy(deep=True)
    unit = changed.generators[0]
    for bus in changed.buses[1:]:
        bus.type = "pv"
    changed.generators = [unit] + [
        unit.model_copy(update={"key": f"gen:{number}-9", "bus": number, "v_set_pu": 1.0})
        for number in (2, 3)
    ]
    found = case_rows(changed, "tap_control", "controls")
    assert found.rows == []
    (note,) = found.notes
    assert changed.transformers[0].key in note and "both sides" in note
    # Asked for by name it gets its row, and the study says what is wrong with it.
    assert len(case_rows(changed, "tap_control", "controls", [changed.transformers[0].key]).rows) == 1


@pytest.mark.parametrize(
    ("loads", "size"),
    [
        ((1.8, 0.8), (0.3, 1.2)),
        ((2400.0, 1000.0), (300.0, 1200.0)),
        # A case without a load says nothing of its size, and the usual battery stays.
        ((None, 0.0), (20.0, 80.0)),
    ],
)
@pytest.mark.parametrize("study", ["sddp", "storage_dispatch"])
def test_a_battery_is_sized_by_the_load_of_the_case(
    document: CaseDocument, study: str, loads: tuple[float | None, float], size: tuple[float, float]
) -> None:
    drawn = [
        load.model_copy(update={"p_mw": p}) for load, p in zip(document.loads, loads, strict=True)
    ]
    off = LoadRecord(key="load:1-1", bus=1, id="1", p_mw=5000.0, in_service=False)
    case = document.model_copy(update={"loads": [*drawn, off]})
    [row] = case_rows(case, study, "storage", ["bus:2"]).rows
    assert (row["p_max_mw"], row["energy_mwh"]) == size


def test_a_conductor_table_has_every_voltage_of_the_lines(document: CaseDocument) -> None:
    assert {row["vn_kv"] for row in case_rows(document, "conductor_choice", "conductors").rows} == {100.0}
    with pytest.raises(ElementValidationError, match="leave out keys"):
        case_rows(document, "conductor_choice", "conductors", ["branch:1-2-1"])


@pytest.mark.parametrize(
    ("name", "option", "keys", "message"),
    [
        ("protection", "relays", ["bus:1"], "it takes a line or a transformer"),
        ("protection", "nothing", None, "no option 'nothing'"),
        ("se", "measurements", None, "no rows to give"),
    ],
)
def test_what_is_not_there_is_refused(
    document: CaseDocument, name: str, option: str, keys: list[str] | None, message: str
) -> None:
    with pytest.raises(ElementValidationError, match=message):
        case_rows(document, name, option, keys)


FROM_CASE = [
    (item.routine, option.name)
    for item in ROUTINES
    for option in item.options
    if option.from_case
]


@pytest.mark.parametrize(("name", "option_name"), FROM_CASE)
def test_the_rows_are_ones_the_study_takes(
    document: CaseDocument, name: str, option_name: str
) -> None:
    """Every option that says it has rows gives some, which pass its own check once whole."""
    option = next(one for one in routine(name).options if one.name == option_name)
    rows = case_rows(document, name, option_name).rows
    needed = [column.name for column in option.columns if column.required]
    whole = [row for row in rows if all(row[column] is not None for column in needed)]
    assert whole
    assert check_values(name, (option,), {option_name: whole})[option_name] == whole
    assert bool(row_kinds(name, option_name)) != (option_name == "conductors")


@pytest.mark.parametrize(("name", "option"), ALL_OPTIONS, ids=lambda one: getattr(one, "name", one))
def test_a_key_says_what_it_can_name(name: str, option: Option) -> None:
    """A form offers the elements a field is for, so every key has to say which they are."""
    assert (option.kind in ("key", "keys")) <= bool(option.elements), f"{name}: {option.name}"
    for column in option.columns:
        assert (column.kind == "key") <= bool(column.elements), f"{name}: {option.name}.{column.name}"


@pytest.mark.parametrize(("name", "option"), ALL_OPTIONS, ids=lambda one: getattr(one, "name", one))
def test_a_usual_value_passes_the_check(name: str, option: Option) -> None:
    if option.typical is not None:
        assert check_values(name, (option,), {option.name: option.typical})
    for column in option.columns:
        assert column.typical is None or not column.choices or column.typical in column.choices


@pytest.mark.parametrize(
    ("load", "said"), [(2.6, "2.6 MW"), (0.0, "0 MW"), (99.96, "100 MW"), (2734.4, "2734 MW")]
)
def test_the_load_of_an_area_is_told_as_finely_as_it_matters(
    document: CaseDocument, load: float, said: str
) -> None:
    buses = [bus.model_copy(update={"area": 1}) for bus in document.buses]
    loads = [document.loads[0].model_copy(update={"p_mw": load})]
    [area] = _areas(document.model_copy(update={"buses": buses, "loads": loads}))
    assert area.label == f"Area 1: 3 buses, {said} of load"
