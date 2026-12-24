"""The shared shape of a study: its options, its answer and the comparison of two."""

from __future__ import annotations

import ast
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from tensa.core.errors import AndesAppError, ElementValidationError
from tensa.engines.ops import ENGINE_NAMES, ENGINE_OPS
from tensa.engines.routines import (
    ROUTINES,
    Answer,
    check_options,
    compare_answers,
    finish,
    routine,
    run_routine,
)


def _fault(rows: dict[str, float], **over: Any) -> dict[str, Any]:
    table = [{"key": key, "ik_ka": value} for key, value in rows.items()]
    return finish(routine("unbalanced_fault"), Answer("by hand", tables={"buses": table}, **over))


def test_every_row_is_well_formed() -> None:
    names = [item.routine for item in ROUTINES]
    assert len(set(names)) == len(names)
    for item in ROUTINES:
        assert item.engines == tuple(name for name in ENGINE_NAMES if name in item.engines)
        assert all("run_routine" in ENGINE_OPS[name] for name in item.engines)
        options = [option.name for option in item.options]
        assert len(set(options)) == len(options)
        for option in item.options:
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
