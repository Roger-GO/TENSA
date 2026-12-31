"""A bus out of service has no voltage and no fault current, in every engine and by one rule."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tensa.engines.case_rows import case_rows
from tensa.engines.distributed_slack import islands
from tensa.engines.zero_sequence import UNFED, fed_buses
from tests._alike import RUNTIMES, states
from tests._whole import whole_system

_OFF = "bus:110"


def _answer(engine: str, op: str, args: dict[str, Any], folder: Path) -> dict[str, Any]:
    state = states(whole_system(1), folder)[engine]
    answer = RUNTIMES[engine]().dispatch(state, op, args, None, None, None)
    return answer if isinstance(answer, dict) else vars(answer)


def test_the_system_has_a_bus_that_is_off() -> None:
    assert [bus.key for bus in whole_system(1).buses if not bus.in_service] == [_OFF]


@pytest.mark.parametrize("engine", ["andes", "pandapower", "veragrid"])
def test_a_bus_that_is_off_has_no_voltage(engine: str, tmp_path: Path) -> None:
    folder = tmp_path / engine
    folder.mkdir()
    if engine == "andes":
        result = vars(states(whole_system(1), folder)[engine].run_pflow())
    else:
        result = _answer(engine, "run_pflow", {}, folder)
    told = {str(name).removeprefix("bus:") for name in result["bus_voltages"]}
    assert told == {str(bus.number) for bus in whole_system(1).buses} - {"110"}
    assert set(result["bus_angles"]) == set(result["bus_voltages"])


@pytest.mark.parametrize("impedance", [0.0, 0.01])
@pytest.mark.parametrize("engine", ["pandapower", "veragrid"])
def test_a_bus_that_is_off_has_no_fault_current(engine: str, impedance: float, tmp_path: Path) -> None:
    args = {"rated_power_factor": 0.85, "r_fault_pu": impedance}
    answer = _answer(engine, "run_short_circuit", args, tmp_path)
    rows = {row["key"]: row for row in answer["buses"]}
    assert rows.pop(_OFF) == {"key": _OFF, "ik_ka": None, "sk_mva": None}
    assert all(row["ik_ka"] > 0.0 and row["sk_mva"] > 0.0 for row in rows.values())
    assert UNFED in answer["notes"]


def test_a_part_with_no_machine_feeds_no_fault() -> None:
    document = whole_system(1)
    without = [unit.model_copy(update={"x_subtransient_pu": None}) for unit in document.generators]
    assert fed_buses(document) == {bus.number for bus in document.buses} - {110}
    assert fed_buses(document.model_copy(update={"generators": without})) == set()


def test_a_bus_that_is_off_joins_no_parts() -> None:
    """Two parts that meet at a bus that is off are two, though the branches to it are on."""
    document = whole_system(1)
    line = document.lines[0]
    lines = [
        line.model_copy(update={"key": f"branch:{one}-110-9", "from_bus": one, "to_bus": 110})
        for one in (10, 20)
    ]
    apart = document.model_copy(update={"lines": lines, "transformers": []})
    part = islands(apart)
    assert len({part[10], part[20], part[110]}) == 3


def test_a_row_from_the_case_shows_a_resistance_not_given_as_zero() -> None:
    document = whole_system(1)
    bare = document.lines[0].model_copy(update={"r_pu": None, "b_pu": None})
    document = document.model_copy(update={"lines": [bare, *document.lines[1:]]})
    row = case_rows(document, "investments", "candidates", [bare.key]).rows[0]
    assert (row["r_pu"], row["b_pu"]) == (0.0, 0.0)
    heated = case_rows(document, "line_temperature", "lines")
    assert bare.key not in [row["key"] for row in heated.rows]
    assert any(bare.key in note and "no resistance" in note for note in heated.notes)
