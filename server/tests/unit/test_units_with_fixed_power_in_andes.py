"""A unit that holds no voltage gives the power it is set to: in the power flow, through a run,
and after a file of ANDES or of PSS/E."""

from __future__ import annotations

from pathlib import Path

import pytest

from tensa.engines.andes.build import build_system
from tensa.engines.case_doc import CaseDocument
from tensa.engines.language.held import open_case
from tensa.engines.language.holding import fixed_beside, holding, without_fixed_set_points
from tests._whole import whole_system


def _changed(document: CaseDocument, key: str, **fields: object) -> CaseDocument:
    units = [
        unit.model_copy(update=fields) if unit.key == key else unit for unit in document.generators
    ]
    return document.model_copy(update={"generators": units})


def _set_points(document: CaseDocument) -> list[float]:
    """In the order of the values, 0 for a unit without one: an ANDES file renames some units."""
    return sorted(unit.v_set_pu or 0.0 for unit in document.generators)


def test_it_is_no_reference_at_the_bus_of_one() -> None:
    document = whole_system(0)
    (free,) = [unit.key for unit in document.generators if unit.bus == 10 and unit.v_set_pu is None]
    handles = open_case(document).handles
    assert handles[free][0] == "PV"
    assert handles["gen:10-1"][0] == "Slack"
    assert build_system(document).handles[free][0] == "PV"


@pytest.mark.parametrize(
    ("limits", "holds"),
    [((1.0, 1.0), False), ((0.0, 1.0), True), ((2.0, 2.0), True), ((None, None), True)],
)
def test_limits_at_the_set_value_leave_nothing_to_hold_a_voltage_with(
    limits: tuple[float | None, float | None], holds: bool
) -> None:
    document = whole_system(0)
    key = "gen:10-WIND1"
    given = _changed(
        document, key, v_set_pu=1.02, q_mvar=1.0, q_min_mvar=limits[0], q_max_mvar=limits[1]
    )
    assert (key in holding(without_fixed_set_points(given)).volts) is holds


def test_a_lone_unit_keeps_its_set_point_whatever_its_limits() -> None:
    """The one unit of a bus is what holds it in every program, at its limits or not."""
    document = whole_system(0)
    lone = _changed(document, "gen:40-1", q_mvar=0.0, q_min_mvar=0.0, q_max_mvar=0.0)
    assert "gen:40-1" in holding(without_fixed_set_points(lone)).volts


def test_only_a_unit_beside_one_that_holds_is_written_by_its_limits() -> None:
    document = whole_system(0)
    assert fixed_beside(document) == {"gen:10-WIND1": 1.0}


def test_a_bus_that_is_isolated_is_off_in_andes() -> None:
    document = whole_system(0)
    last = document.buses[-1].number
    buses = [
        bus.model_copy(update={"type": "isolated"}) if bus.number == last else bus
        for bus in document.buses
    ]
    system = build_system(document.model_copy(update={"buses": buses})).system
    assert system.Bus.get("u", last) == 0


@pytest.mark.parametrize("form", ["xlsx", "json"])
def test_a_file_of_andes_gives_back_what_the_case_says(form: str, tmp_path: Path) -> None:
    from tensa.core.wrapper import Wrapper
    from tensa.engines.open_file import read_case_file

    wrapper = Wrapper(workspace=tmp_path)
    wrapper.load_document(whole_system(0))
    before = wrapper.held.document
    system = wrapper._require_loaded()
    stood = [list(system.PV.v0.v), list(system.Slack.q0.v), list(system.PQ.p0.v)]
    path = tmp_path / f"out.{form}"
    wrapper.save_case(form, str(path))  # type: ignore[arg-type]
    assert stood == [list(system.PV.v0.v), list(system.Slack.q0.v), list(system.PQ.p0.v)]
    after = read_case_file(path).held.document
    assert [bus.type for bus in after.buses] == [bus.type for bus in before.buses]
    assert _set_points(after) == pytest.approx(_set_points(before))


@pytest.mark.parametrize("form", ["raw", "m"])
def test_a_file_with_it_at_the_bus_of_a_reference_makes_it_no_reference(
    form: str, tmp_path: Path
) -> None:
    """ANDES reads every unit of that bus as a Slack, which would hold its angle through a run."""
    from tensa.core.wrapper import Wrapper
    from tensa.engines.open_file import read_case_file

    document = whole_system(0)
    path = tmp_path / f"out.{form}"
    wrapper = Wrapper(workspace=tmp_path)
    wrapper.load_document(document)
    wrapper.save_case(form, str(path))  # type: ignore[arg-type]
    read = read_case_file(path)
    (free,) = [u.key for u in read.held.document.generators if u.bus == 10 and u.v_set_pu is None]
    assert read.held.handles[free][0] == "PV"
    assert read.book.entry_of(free).model == "PV"  # type: ignore[union-attr]
    again = Wrapper(workspace=tmp_path)
    again.load_case(path)
    given = {unit.bus: unit.q_mvar for unit in document.generators if unit.key == "gen:10-WIND1"}
    found = again.run_pflow().generator_outputs[str(read.held.handles[free][1])]
    assert found.q == pytest.approx(given[10])
