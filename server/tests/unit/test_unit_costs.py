"""What a MATPOWER file says of a generator's cost stays with that generator.

ANDES keeps no cost, so TENSA reads it from the file. An edit changes the order and the
number of the generators on a bus, and a cost looked up by either went to another unit.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tensa.core.wrapper import Wrapper
from tensa.engines.andes.case_doc import build_case_document
from tensa.engines.case_doc import GeneratorRecord
from tensa.engines.doc_matpower import write_matpower_document

# Bus 1 has three units, bus 2 one: each with a cost, a start-up cost and a ramp of its own.
CASE = """function mpc = units
mpc.version = '2';
mpc.baseMVA = 100;
mpc.bus = [
\t1 3 0 0 0 0 1 1 0 230 1 1.1 0.9;
\t2 2 90 20 0 0 1 1 0 230 1 1.1 0.9;
\t3 1 60 10 0 0 1 1 0 230 1 1.1 0.9;
];
mpc.gen = [
\t2 40 0 30 -30 1 100 1 80 0 0 0 0 0 0 0 4 0 0 0 0;
\t1 30 0 30 -30 1 100 1 60 0 0 0 0 0 0 0 1 0 0 0 0;
\t1 40 0 30 -30 1 100 1 70 0 0 0 0 0 0 0 2 0 0 0 0;
\t1 50 0 30 -30 1 100 1 90 0 0 0 0 0 0 0 3 0 0 0 0;
];
mpc.branch = [
\t1 2 0.01 0.1 0 100 0 0 0 0 1 -360 360;
\t2 3 0.01 0.1 0 100 0 0 0 0 1 -360 360;
\t1 3 0.01 0.1 0 100 0 0 0 0 1 -360 360;
\t1 3 0.01 0.2 0 100 0 0 0 0 1 -360 360;
];
mpc.gencost = [
\t2 400 40 3 0.04 44 4;
\t2 100 10 3 0.01 11 1;
\t2 200 20 3 0.02 22 2;
\t2 300 30 3 0.03 33 3;
];
"""


@pytest.fixture()
def wrapper(tmp_path: Path) -> Wrapper:
    case = tmp_path / "units.m"
    case.write_text(CASE, encoding="utf-8")
    w = Wrapper(workspace=str(tmp_path), session_id="t", owner_pid=None)
    w.load_case(str(case))
    return w


def _units(w: Wrapper) -> dict[str, GeneratorRecord]:
    return {unit.key: unit for unit in build_case_document(w).generators}


def _told(unit: GeneratorRecord) -> tuple[object, ...]:
    """The rating a unit has and what the file says of its cost and ramp, rounded."""
    assert unit.op is not None and unit.op.p_max_mw is not None
    rating = round(unit.op.p_max_mw, 9)
    cost = unit.op.cost
    if cost is None:
        return (rating, None)
    return (
        rating,
        [round(value, 9) for value in cost.coefficients or []],
        cost.startup_usd,
        cost.shutdown_usd,
        unit.op.ramp_up_mw_per_min,
    )


ALL = {
    "gen:2-1": (80.0, [0.04, 44.0, 4.0], 400.0, 40.0, 4.0),
    "gen:1-1": (60.0, [0.01, 11.0, 1.0], 100.0, 10.0, 1.0),
    "gen:1-2": (70.0, [0.02, 22.0, 2.0], 200.0, 20.0, 2.0),
    "gen:1-3": (90.0, [0.03, 33.0, 3.0], 300.0, 30.0, 3.0),
}


def _all_told(w: Wrapper) -> dict[str, tuple[object, ...]]:
    return {key: _told(unit) for key, unit in _units(w).items()}


def _handle(w: Wrapper, key: str) -> tuple[str, str]:
    entry = w.keys().entry_of(key)
    assert entry is not None
    return entry.model, str(entry.idx)


@pytest.mark.unit
def test_the_units_as_the_file_has_them(wrapper: Wrapper) -> None:
    assert _all_told(wrapper) == ALL


@pytest.mark.unit
def test_a_deleted_unit_leaves_the_costs_of_the_others(wrapper: Wrapper) -> None:
    wrapper.delete_element(*_handle(wrapper, "gen:1-1"), cascade=True)
    left = {key: value for key, value in ALL.items() if key != "gen:1-1"}
    assert _all_told(wrapper) == left
    assert {unit.id for unit in _units(wrapper).values() if unit.bus == 1} == {"2", "3"}
    wrapper.undo_last_edit()
    assert _all_told(wrapper) == ALL


@pytest.mark.unit
def test_a_unit_added_where_one_was_deleted_has_no_cost(wrapper: Wrapper) -> None:
    model, idx = _handle(wrapper, "gen:1-1")
    wrapper.delete_element(model, idx, cascade=True)
    wrapper.add_element(
        model, {"idx": idx, "bus": 1, "p0": 0.1, "v0": 1.0, "Vn": 230.0, "pmax": 0.5}
    )
    told = _all_told(wrapper)
    assert {key: told[key] for key in ALL if key != "gen:1-1"} == {
        key: value for key, value in ALL.items() if key != "gen:1-1"
    }
    assert told["gen:1-1"] == (50.0, None)


@pytest.mark.unit
def test_the_circuit_that_is_left_keeps_its_number(wrapper: Wrapper) -> None:
    wrapper.delete_element(*_handle(wrapper, "branch:1-3-1"), cascade=True)
    left = [line for line in build_case_document(wrapper).lines if line.to_bus == 3]
    assert {line.key: line.ckt for line in left} == {"branch:2-3-1": "1", "branch:1-3-2": "2"}


@pytest.mark.unit
@pytest.mark.parametrize("writer", ["save", "export"])
def test_a_matpower_file_written_from_the_case_has_its_costs_and_ramps(
    wrapper: Wrapper, tmp_path: Path, writer: str
) -> None:
    wrapper.delete_element(*_handle(wrapper, "gen:1-2"), cascade=True)
    out = tmp_path / "out.m"
    if writer == "save":
        wrapper.save_case("m", str(out))
    else:
        write_matpower_document(build_case_document(wrapper), out)
    back = Wrapper(workspace=str(tmp_path), session_id="b", owner_pid=None)
    back.load_case(str(out))
    left = [value for key, value in ALL.items() if key != "gen:1-2"]
    assert sorted(_all_told(back).values(), key=str) == sorted(left, key=str)


@pytest.mark.unit
@pytest.mark.parametrize("format", ["xlsx", "json", "m"])
def test_a_save_keeps_every_cost_and_ramp(wrapper: Wrapper, tmp_path: Path, format: Any) -> None:
    before = _units(wrapper)
    path = tmp_path / f"out.{format}"
    wrapper.save_case(format, str(path))
    assert not any("costs" in note for note in wrapper.save_notes)
    again = Wrapper(workspace=str(tmp_path), session_id="t2", owner_pid=None)
    again.load_case(str(path))
    after = _units(again)
    assert {key: unit.op for key, unit in after.items()} == {
        key: unit.op for key, unit in before.items()
    }
    assert len({unit.op.cost.model_dump_json() for unit in after.values() if unit.op}) == 4


def test_a_save_that_loses_the_costs_says_so(wrapper: Wrapper, tmp_path: Path) -> None:
    wrapper.save_case("raw", str(tmp_path / "out.raw"))
    assert any("costs" in note for note in wrapper.save_notes)
