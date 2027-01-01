"""The shared shape of a study: its options, its answer and the comparison of two."""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path
from types import ModuleType
from typing import Any, get_args

import pytest

from tensa.core.errors import AndesAppError, ElementValidationError
from tensa.engines.analyses import ANALYSES, ENGINE_OPTIONS
from tensa.engines.ops import ENGINE_NAMES, ENGINE_OPS
from tensa.engines.routines import (
    ROUTINES,
    SEQUENCE_CURVES,
    Answer,
    Cell,
    LimitColumn,
    Option,
    OptionKind,
    check_options,
    check_values,
    choice_name,
    compare_answers,
    finish,
    routine,
    run_routine,
)
from tensa.engines.zero_sequence import IEC_60909_FAULT, POWER_FLOW_FAULT
from tests._repo import WEB_DIR


def _fault(rows: dict[str, float], **over: Any) -> dict[str, Any]:
    table = [{"key": key, "ik_ka": value} for key, value in rows.items()]
    return finish(routine("unbalanced_fault"), Answer("by hand", tables={"buses": table}, **over))


def test_a_load_model_is_called_the_same_in_every_form() -> None:
    page = WEB_DIR / "src" / "lib" / "loadModel.ts"
    if not page.is_file():
        pytest.skip("the web package is not next to the tests")
    said = re.findall(r"value: (null|'\w+'),\s+label: '([^']+)'", page.read_text(encoding="utf-8"))
    assert {value.strip("'"): label for value, label in said} == {
        "null" if choice == "as-case" else choice: choice_name(choice)
        for item in ROUTINES
        for option in item.options
        if option.name == "load_model"
        for choice in option.choices
    }


def test_every_row_is_well_formed() -> None:
    names = [item.routine for item in ROUTINES]
    assert len(set(names)) == len(names)
    for item in ROUTINES:
        assert item.engines == tuple(name for name in ENGINE_NAMES if name in item.engines)
        assert all("run_routine" in ENGINE_OPS[name] for name in item.engines)
        options = [option.name for option in item.options]
        assert len(set(options)) == len(options)
        for option in item.options:
            # A kind that is not one of these is neither checked nor drawn in the page.
            assert option.kind in get_args(OptionKind), (item.routine, option.name)
            assert not (option.required and option.default is not None), option.name
            assert (option.kind == "choice") == bool(option.choices)
            assert (option.kind == "rows") == bool(option.columns)
            if option.default is not None:
                check_options_of = {option.name: option.default}
                assert option.kind != "choice" or check_options_of[option.name] in option.choices
        for table in item.tables:
            assert set(table.by) <= {column.name for column in table.columns}


def test_every_engine_of_a_study_has_its_module() -> None:
    import tensa.engines

    root = Path(tensa.engines.__file__).parent
    for item in ROUTINES:
        for engine in item.engines:
            module = root / engine / "routines" / f"{item.routine}.py"
            assert module.is_file(), f"{engine} is listed for {item.routine} without a module"
            defined = {
                node.name for node in ast.parse(module.read_text(encoding="utf-8")).body
                if isinstance(node, ast.FunctionDef)
            }
            assert "run" in defined, module.name


def test_defaults_are_filled_and_missing_data_is_asked_for() -> None:
    item = routine("stochastic_pflow")
    filled = check_options(item, {"load_sigma_pct": 5})
    assert filled == {
        "method": "latin_hypercube", "samples": 500, "load_sigma_pct": 5.0, "seed": 1,
    }
    with pytest.raises(ElementValidationError, match="needs load_sigma_pct"):
        check_options(item, {})


@pytest.mark.parametrize(
    ("given", "message"),
    [
        ({"load_sigma_pct": -1}, "0 or more"),
        ({"load_sigma_pct": float("nan")}, "must be a number"),
        ({"load_sigma_pct": True}, "must be a number"),
        ({"load_sigma_pct": 1, "samples": 10.5}, "whole number"),
        ({"load_sigma_pct": 1, "samples": 10**6}, "or less"),
        ({"load_sigma_pct": 1, "method": "guess"}, "must be one of"),
        ({"load_sigma_pct": 1, "sample": 5}, "no option 'sample'"),
    ],
)
def test_an_option_that_does_not_fit_is_refused(given: dict[str, Any], message: str) -> None:
    with pytest.raises(ElementValidationError, match=message):
        check_options(routine("stochastic_pflow"), given)


def test_rows_are_held_to_their_columns() -> None:
    item = routine("harmonics")
    assert item.options[0].name == "sources"
    with pytest.raises(ElementValidationError, match="'bus', which is not a column"):
        check_options(item, {"sources": [{"bus": "bus:1"}]})
    with pytest.raises(ElementValidationError, match="order in row 1"):
        check_options(item, {"sources": [{"key": "load:1-1", "order": "five"}]})


def test_what_a_study_lacks_is_named_at_once_with_what_to_send() -> None:
    """Asked one at a time, a study with seven of them takes eight requests to start."""
    with pytest.raises(ElementValidationError) as refused:
        check_options(routine("harmonics"), {})
    said = str(refused.value)
    for option in routine("harmonics").options:
        assert (f"{option.name} (" in said) is (option.required and option.default is None)
    assert "a row holds key, order, percent, angle_deg" in said
    with pytest.raises(ElementValidationError, match="its options are method, samples"):
        check_options(routine("stochastic_pflow"), {"load_sigma_pct": 1, "sample": 5})


_RELAY = {
    "key": "branch:1-2-1", "end": "from", "curve": "standard", "pickup_ka": 0.4,
    "time_multiplier": 0.1,
}


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"end": None}, "row 1 of relays has no end; a row holds key, end, curve"),
        ({"end": "left"}, "end in row 1 of relays must be one of from, to, got 'left'"),
        ({"curve": "inverse"}, "must be one of standard, very, extremely, got 'inverse'"),
        ({"key": 4}, "key in row 1 of relays must be a text, got 4"),
        ({"pickup_ka": "much"}, "pickup_ka in row 1 of relays must be a number, got 'much'"),
    ],
)
def test_a_row_that_no_engine_could_read_is_refused(
    change: dict[str, Any], message: str
) -> None:
    given = {"relays": [{**_RELAY, **change}], "fault_bus": "bus:2"}
    with pytest.raises(ElementValidationError, match=message):
        check_options(routine("protection"), given)


def test_a_cell_that_was_left_out_reads_as_none() -> None:
    row = {"type": "v", "key": "bus:1", "value": 1.0, "sigma": 0.01, "end": " "}
    (read,) = check_options(routine("se"), {"measurements": [row]})["measurements"]
    assert read == {**row, "end": None}


def test_every_option_that_names_elements_says_which_kinds() -> None:
    """A client picks a key from the case by it, and the route refuses another kind."""
    for item in ANALYSES:
        own = [option for (_, name), listed in ENGINE_OPTIONS.items() if name == item.routine
               for option in listed]
        for option in (*item.options, *own):
            place = f"{item.routine}.{option.name}"
            if option.kind in ("key", "keys"):
                assert option.elements, place
            for column in option.columns:
                assert isinstance(column, Cell), place
                assert column.elements or column.kind != "key", f"{place}.{column.name}"


def test_the_curves_of_a_relay_are_the_ones_veragrid_has() -> None:
    pytest.importorskip("VeraGridEngine")
    from tensa.engines.veragrid.routines.protection_sequence import _curves

    assert set(SEQUENCE_CURVES) == set(_curves())


def test_an_answer_is_held_to_its_shape() -> None:
    item = routine("unbalanced_fault")
    assert _fault({"bus:1": float("inf")})["tables"]["buses"] == [{"key": "bus:1", "ik_ka": None}]
    with pytest.raises(AndesAppError, match="left out its table"):
        finish(item, Answer("x"))
    with pytest.raises(AndesAppError, match="differs from its columns in ikk"):
        finish(item, Answer("x", tables={"buses": [{"key": "bus:1", "ik_ka": 1.0, "ikk": 1.0}]}))
    with pytest.raises(AndesAppError, match="two rows"):
        finish(item, Answer("x", tables={"buses": [{"key": "bus:1", "ik_ka": 1.0}] * 2}))
    with pytest.raises(AndesAppError, match="does not declare"):
        finish(item, Answer("x", tables={"buses": [], "more": []}))
    failed = finish(item, Answer("x", converged=False, status="did not converge"))
    assert failed["tables"] == {"buses": []}


def test_an_outage_that_leaves_load_dark_is_marked_as_one_past_a_limit_is() -> None:
    item = routine("contingency")
    summary = {column.name: column for column in item.summary}
    assert summary["with_violations"].alarm and summary["with_load_lost"].alarm
    outages = {column.name: column for column in item.tables[0].columns}
    assert outages["violations"].alarm and outages["load_lost_mw"].alarm
    # No value is told apart from zero.
    assert outages["load_lost_mw"].none == outages["buses_without_supply"].none == "depends on the engine"


def test_the_comparison_finds_the_largest_difference_and_what_does_not_match() -> None:
    first = _fault({"bus:1": 1.0, "bus:2": 2.0, "bus:3": 3.0, "bus:4": 4.0})
    second = _fault({"bus:1": 1.3, "bus:2": 1.6, "bus:3": float("nan"), "bus:5": 9.0})
    report = compare_answers(first, second)
    (row,) = report["quantities"]
    assert row["quantity"] == "buses.ik_ka"
    assert row["at"] == "bus:2"
    assert row["largest"] == pytest.approx(-0.4)
    # The two buses both have a value for: sqrt((0.3^2 + 0.4^2) / 2).
    assert row["rms"] == pytest.approx(0.125**0.5)
    assert row["compared"] == 2
    # The largest value either has, bus:3 and bus:4 of the first among them.
    assert row["scale"] == pytest.approx(3.0)
    assert report["only"] == {"reference": ["buses: bus:4"], "other": ["buses: bus:5"]}
    assert report["disagreements"] == [
        {"quantity": "buses.ik_ka", "at": "bus:3", "reference": 3.0, "other": None}
    ]


def test_two_ways_to_work_out_a_fault_are_said_before_the_numbers() -> None:
    standard = _fault({"bus:1": 2.0}, notes=[IEC_60909_FAULT])
    from_the_flow = _fault({"bus:1": 1.7}, notes=["another note", POWER_FLOW_FAULT])
    for pair in ((standard, from_the_flow), (from_the_flow, standard)):
        (note,) = compare_answers(*pair)["notes"]
        assert note.startswith("The two follow different methods")
    assert compare_answers(standard, standard)["notes"] == []
    assert compare_answers(standard, _fault({"bus:1": 1.7}))["notes"] == []


def _plan(cost: float, outputs: dict[str, float]) -> dict[str, Any]:
    item = routine("uc")
    tables = {}
    for table in item.tables:
        names = [column.name for column in table.columns if not isinstance(column, LimitColumn)]
        tables[table.name] = [
            dict.fromkeys(names) | {"key": key, "step": 0, "on": True, "p_mw": p} for key, p in outputs.items()
        ] if table.name == "units" else []
    curves = {curves.name: {"x": [0.0], "lines": {}} for curves in item.curves}
    return finish(item, Answer("x", summary={"cost_usd": cost, "unserved_mwh": 0.0}, tables=tables, curves=curves))


def test_two_plans_of_one_cost_are_said_to_be_that() -> None:
    first = _plan(10_000.0, {"gen:1-1": 100.0, "gen:2-1": 0.0})
    (note,) = compare_answers(first, _plan(10_001.0, {"gen:1-1": 0.0, "gen:2-1": 100.0}))["notes"]
    assert note.startswith("The two cost about the same")
    # One plan, or two that do not cost the same, have nothing of the kind to say.
    assert compare_answers(first, _plan(10_001.0, {"gen:1-1": 100.0, "gen:2-1": 0.0}))["notes"] == []
    assert compare_answers(first, _plan(10_100.0, {"gen:1-1": 0.0, "gen:2-1": 100.0}))["notes"] == []


def _hours(cost: float, dispatch: list[float], price: list[float]) -> dict[str, Any]:
    item = routine("opf_series")
    hours = [0.0, 1.0]
    lines = {"dispatch": {"gen:1-1": dispatch}, "price": {"bus:1": price}}
    return finish(item, Answer(
        "x", summary={"cost_usd": cost, "not_solved": 0}, tables={table.name: [] for table in item.tables},
        curves={curves.name: {"x": hours, "lines": lines.get(curves.name, {})} for curves in item.curves},
    ))


def test_one_plan_with_two_prices_is_said_to_be_right_either_way() -> None:
    first = _hours(1000.0, [200.0, 300.0], [18.0, 32.0])
    (note,) = compare_answers(first, _hours(1000.0, [200.0, 300.0], [18.0, 26.0]))["notes"]
    assert note.startswith("The two give one plan at one cost")
    # A plan over the hours that moved is two plans, and the prices follow it.
    (note,) = compare_answers(first, _hours(1000.0, [300.0, 200.0], [32.0, 18.0]))["notes"]
    assert note.startswith("The two cost about the same")
    assert compare_answers(first, _hours(1100.0, [200.0, 300.0], [18.0, 26.0]))["notes"] == []
    assert compare_answers(first, first)["notes"] == []


def test_curves_are_compared_on_the_reference_axis() -> None:
    def curve(x: list[float], y: list[float]) -> dict[str, Any]:
        return finish(
            routine("cpf"),
            Answer(
                "x",
                summary={"max_loading": x[-1], "nose_found": True, "load_margin_mw": 0.0},
                tables={"buses": []},
                curves={"voltage": {"x": x, "lines": {"bus:1": y}}},
            ),
        )

    # The second line is 1 - x / 10 with other points; at x = 1 it is 0.9 and at 2 it is 0.8.
    report = compare_answers(curve([0, 1, 2, 5], [1, 0.95, 0.8, 0.1]), curve([0, 4], [1, 0.6]))
    found = {row["quantity"]: row for row in report["quantities"]}["curves.voltage"]
    assert found["compared"] == 3
    assert found["largest"] == pytest.approx(-0.05)
    assert found["at"] == "bus:1 at 1"


def test_the_op_runs_the_module_of_its_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    module = ModuleType("tensa.engines.veragrid.routines.sigma")
    seen: list[Any] = []

    def run(state: Any, options: dict[str, Any]) -> Answer:
        seen.append((state, options))
        return Answer("x", tables={"buses": []}, notes=["a", "a"])

    module.run = run  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, module.__name__, module)
    answer = run_routine("veragrid", "state", {"routine": "sigma"})
    assert seen == [("state", {"embedding": "dpr", "enforce_q_limits": False})]
    assert answer["routine"] == "sigma" and answer["notes"] == ["a"]
    with pytest.raises(ElementValidationError, match="not a study of andes"):
        run_routine("andes", "state", {"routine": "sigma"})
    with pytest.raises(ElementValidationError, match="no study 'sigmoid'"):
        run_routine("veragrid", "state", {"routine": "sigmoid"})


def test_the_place_of_a_difference_leaves_out_what_a_row_has_no_value_for() -> None:
    """A measurement at a bus has no branch end, which read as `p_inj, bus:1, `."""
    from tensa.engines.routines import _place

    assert _place(("p_inj", "bus:1", "")) == "p_inj, bus:1"
    assert _place(("branch:1-2-1", None)) == "branch:1-2-1"
    assert _place((0,)) == "0"


def test_a_flag_that_is_not_true_or_false_is_refused() -> None:
    with pytest.raises(ElementValidationError, match="together must be true or false"):
        check_options(routine("nodal_capacity"), {"together": "no"})


def _profile(volts: list[float | None]) -> dict[str, Any]:
    columns = [column.name for column in routine("pflow_series").tables[0].columns]
    rows = [
        dict.fromkeys(columns) | {"step": step, "solved": value is not None} for step, value in enumerate(volts)
    ]
    curve = {"x": [step * 0.5 for step in range(len(volts))], "lines": {"bus:1": volts}}
    return finish(
        routine("pflow_series"),
        Answer("x", tables={"steps": rows}, curves={"voltage": curve, "flow": curve}),
    )


def test_a_comparison_of_a_profile_counts_the_steps_both_answered() -> None:
    full = _profile([1.0, 1.0, 1.0, 1.0])
    assert compare_answers(full, full)["covered"] is None
    # The second has no answer at the third step.
    gap = compare_answers(full, _profile([1.0, 1.0, None, 1.0]))["covered"]
    assert (gap["steps"], gap["of_steps"], gap["until"], gap["unit"]) == (3, 4, 1.5, "h")
    stopped = compare_answers(_profile([1.0, 1.0]), full)["covered"]
    assert (stopped["steps"], stopped["of_steps"], stopped["until"]) == (2, 4, 0.5)
    assert (stopped["reference_until"], stopped["comparison_until"]) == (0.5, 1.5)


def test_a_comparison_of_waves_ends_where_the_shorter_one_does() -> None:
    def waves(end: float) -> dict[str, Any]:
        times = [k * 0.01 for k in range(round(end / 0.01) + 1)]
        item = routine("emt")
        curve = {"x": times, "lines": {"bus:1": [1.0] * len(times)}}
        return finish(item, Answer("x", tables={t.name: [] for t in item.tables}, curves={"voltage": curve}))

    assert compare_answers(waves(0.1), waves(0.1), 0.1)["covered"] is None
    part = compare_answers(waves(0.1), waves(0.04), 0.1)["covered"]
    assert part["until"] == pytest.approx(0.04) and part["asked"] == pytest.approx(0.1)
    assert part["steps"] is None
    # Asked for longer than either ran.
    assert compare_answers(waves(0.1), waves(0.1), 0.2)["covered"]["asked"] == pytest.approx(0.2)


def test_a_list_that_is_a_day_of_steps_is_held_to_it_before_an_engine_starts() -> None:
    options = (Option("load", "Load", "numbers", step_minutes=360),)
    assert check_values("A study", options, {"load": [1, 2, 3, 4]})["load"] == [1.0, 2.0, 3.0, 4.0]
    assert check_values("A study", options, {})["load"] is None
    with pytest.raises(ElementValidationError, match="4 values, one for each 360 minutes of the day, got 3"):
        check_values("A study", options, {"load": [1, 2, 3]})
