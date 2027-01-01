"""A bus out of service has no voltage and no fault current, in every engine and by one rule."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tensa.core.case_edits import topology_of
from tensa.engines.case_rows import case_rows
from tensa.engines.distributed_slack import islands
from tensa.engines.language.held import open_case
from tensa.engines.language.running import as_it_runs
from tensa.engines.open_file import read_case_file
from tensa.engines.zero_sequence import UNFED, fed_buses
from tests._alike import RUNTIMES, answers, options_for, states
from tests._whole import whole_system

_OFF = "bus:110"


def _answer(engine: str, op: str, args: dict[str, Any], folder: Path) -> dict[str, Any]:
    state = states(whole_system(1), folder, engine)[engine]
    answer = RUNTIMES[engine]().dispatch(state, op, args, None, None, None)
    return answer if isinstance(answer, dict) else vars(answer)


def test_the_system_has_a_bus_that_is_off() -> None:
    assert [bus.key for bus in whole_system(1).buses if not bus.in_service] == [_OFF]


@pytest.mark.parametrize("engine", ["andes", "pandapower", "veragrid"])
def test_a_bus_that_is_off_has_no_voltage(engine: str, tmp_path: Path) -> None:
    folder = tmp_path / engine
    folder.mkdir()
    if engine == "andes":
        result = vars(states(whole_system(1), folder, engine)[engine].run_pflow())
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


def test_what_stands_on_a_bus_that_is_off_is_off_with_it() -> None:
    document = whole_system(1)
    ends = [line.key for line in document.lines if 110 in (line.from_bus, line.to_bus) and line.in_service]
    assert ends  # the case has a line in service that ends at the bus
    unit, load = document.generators[0], document.loads[0]
    given = document.model_copy(
        update={
            "generators": [*document.generators, unit.model_copy(update={"key": "gen:110-9", "bus": 110})],
            "loads": [*document.loads, load.model_copy(update={"key": "load:110-9", "bus": 110})],
        }
    )
    runs = as_it_runs(given)
    changed = {
        after.key
        for name in ("buses", "lines", "transformers", "generators", "loads", "shunts")
        for before, after in zip(getattr(given, name), getattr(runs, name), strict=True)
        if before.in_service and not after.in_service
    }
    assert changed == {*ends, "gen:110-9", "load:110-9"}
    assert next(line for line in given.lines if line.key == ends[0]).in_service  # as it was given


def test_an_isolated_bus_is_off_and_a_case_with_none_is_untouched() -> None:
    document = whole_system(1)
    whole = document.model_copy(
        update={"buses": [bus for bus in document.buses if bus.number != 110]}
    )
    assert as_it_runs(whole) is whole
    first = whole.buses[0].model_copy(update={"type": "isolated"})
    runs = as_it_runs(whole.model_copy(update={"buses": [first, *whole.buses[1:]]}))
    assert not runs.buses[0].in_service
    assert not any(
        line.in_service for line in runs.lines if first.number in (line.from_bus, line.to_bus)
    )


@pytest.mark.parametrize("engine", ["pandapower", "veragrid"])
def test_a_line_to_a_bus_that_is_off_is_no_outage_to_study(engine: str, tmp_path: Path) -> None:
    ends = {line.key for line in whole_system(1).lines if 110 in (line.from_bus, line.to_bus)}
    told = answers({engine: states(whole_system(1), tmp_path, engine)[engine]}, "contingency", options_for(whole_system(1), "contingency"))[engine]
    assert isinstance(told, dict), told
    named = {row["key"] for row in told["tables"]["outages"]}
    assert named and not named & ends


@pytest.mark.parametrize("engine", ["pandapower", "veragrid"])
def test_the_file_keeps_what_the_case_says_of_the_line_or_says_so(engine: str, tmp_path: Path) -> None:
    held = states(whole_system(1), tmp_path, engine)[engine]
    end = next(
        line.key for line in whole_system(1).lines
        if 110 in (line.from_bus, line.to_bus) and line.in_service
    )
    suffix = {"pandapower": ".json", "veragrid": ".veragrid"}[engine]
    path = tmp_path / f"written{suffix}"
    wrote = RUNTIMES[engine]().dispatch(held, "export_case", {"path": str(path)}, None, None, None)
    again = read_case_file(path).held.document
    on = next(line for line in again.lines if line.key == end).in_service
    # pandapower itself would leave the line charged from its other end.
    said = any(end in note and "out of service in the file" in note for note in wrote["notes"])
    assert on != (engine == "pandapower") and said == (engine == "pandapower")


def test_the_topology_says_what_a_run_has() -> None:
    """The lists of the page read it: what stands on a bus that is off is off, though its own
    state says otherwise, and a bus isolated by its type is off as well."""
    document = whole_system(1)
    spare = next(bus for bus in document.buses if bus.in_service and bus.type == "pq")
    isolated = document.model_copy(
        update={
            "buses": [
                bus.model_copy(update={"type": "isolated"}) if bus is spare else bus
                for bus in document.buses
            ]
        }
    )
    for case in (document, isolated):
        settled = as_it_runs(case)
        for name in ("buses", "lines", "transformers", "generators", "loads", "shunts"):
            listed = {
                entry.key: entry.in_service
                for entry in getattr(topology_of(open_case(case)), name)
                if not str(entry.key).endswith("/machine") and entry.kind != "ZIP"
            }
            assert listed == {one.key: one.in_service for one in getattr(settled, name)}, name
    entries = {entry.key: entry for entry in topology_of(open_case(isolated)).buses}
    assert entries[spare.key].params["u"] == 1
    assert not entries[spare.key].in_service
