"""What a run does without the dynamic models an engine lacks, as far as it needs no engine."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from tensa.api.analysis_runs import operation_args
from tensa.engines.analyses import ENGINE_OPTIONS
from tensa.engines.case_doc import CaseDocument
from tensa.engines.lacking import LEAVE_OUT, lacking_in, refusal, said_of
from tensa.engines.left_without import (
    RULE,
    part_given,
    said_of_units,
    slope_of_part,
    units_left_without,
    without_a_frequency,
)
from tensa.engines.needs import Missing, needs_of, view_of
from tests._left_without import LACKED_BY_ALL, UNIT, device, with_devices, with_unit

ENGINES = ("andes", "sienna", "veragrid")
CONVERTER = LACKED_BY_ALL["the converter of a unit"]


def _left(document: CaseDocument, engine: str = "veragrid") -> list[str]:
    return [unit.key for unit in units_left_without(document, lacking_in(engine, document))]


def _needs(document: CaseDocument, engine: str, routine: str = "tds") -> dict[str, Missing]:
    found = needs_of(view_of(document), routine, (engine,))
    return {one.id: one for one in (*found.missing, *found.conditional)}


def test_a_unit_gives_its_power_down_to_a_voltage_and_an_admittance_under_it() -> None:
    assert part_given(1.1, 1.02) == part_given(0.715, 1.02) == 1.0
    assert part_given(0.35 * 1.02, 1.02) == pytest.approx(0.25)
    assert part_given(0.0, 1.02) == 0.0
    # The two laws meet, and the slope is that of the part.
    assert part_given(0.7 * 1.02 - 1e-9, 1.02) == pytest.approx(1.0)
    for voltage in (0.2, 0.6, 0.9):
        by_steps = (part_given(voltage + 1e-6, 1.02) - part_given(voltage - 1e-6, 1.02)) / 2e-6
        assert slope_of_part(voltage, 1.02) == pytest.approx(by_steps, abs=1e-6)
    volts = np.array([0.0, 0.35, 0.7, 1.0])
    assert part_given(volts, 1.0, np.minimum).tolist() == pytest.approx([0.0, 0.25, 1.0, 1.0])


def test_a_unit_is_left_without_only_when_every_model_of_it_goes() -> None:
    assert _left(CONVERTER) == [UNIT]
    # A machine that loses its governor, and a load that loses its motor, are still there.
    assert _left(LACKED_BY_ALL["the governor of a machine"]) == []
    assert _left(LACKED_BY_ALL["the motor of a load"]) == []
    # One the case gives no model is another matter.
    assert _left(with_unit()) == []


@pytest.mark.parametrize("engine", ENGINES)
def test_what_is_out_of_service_is_not_lacking(engine: str) -> None:
    off = with_unit(device("WT4G1"), in_service=False)
    assert _left(off, engine) == []
    idle = with_unit(dict(device("WT4G1"), in_service=False))
    assert lacking_in(engine, idle) == [] and "models-lacking" not in _needs(idle, engine)


@pytest.mark.parametrize(("engine", "routine"), [
    *((engine, routine) for engine in ENGINES for routine in ("eig", "tds")), ("veragrid", "ring_down"),
])  # fmt: skip
@pytest.mark.parametrize("case", list(LACKED_BY_ALL))
def test_an_engine_says_before_a_run_what_it_lacks_and_what_lets_it_run(
    engine: str, routine: str, case: str
) -> None:
    found = [one for one in _needs(LACKED_BY_ALL[case], engine, routine).values() if one.settled_by]
    assert found and {one.settled_by for one in found} == {LEAVE_OUT}
    (option,) = (one for one in ENGINE_OPTIONS[engine, routine] if one.name == LEAVE_OUT)
    assert option.help == RULE
    # Nothing else is in the way of the run with the switch on.
    assert not [one for one in _needs(LACKED_BY_ALL[case], engine, routine).values() if not one.settled_by]


def test_kinds_only_other_engines_have_are_said_of_veragrid_in_the_same_words() -> None:
    battery = with_unit(device("ESD1", Sn=100.0))
    assert lacking_in("veragrid", battery) == [{"model": "ESD1", "bus": "5", "id": "1"}]
    found = _needs(battery, "veragrid")["models-lacking"]
    assert found.detail == "VeraGrid has no model for ESD1 (1 device)."
    assert _needs(battery, "sienna")["models-lacking"].detail == "Sienna has no model for ESD1 (1 device)."
    assert "models-lacking" not in _needs(battery, "andes")
    text = refusal("veragrid", lacking_in("veragrid", battery))
    assert "'Leave out models VeraGrid lacks'" in text and text.endswith(RULE)


def test_a_kind_veragrid_does_not_run_and_a_unit_it_cannot_put_together_keep_their_sentence() -> None:
    (row,) = lacking_in("veragrid", CONVERTER)
    assert row["model"] == "WT4G1" and "a deep fault is cleared" in row["why"]
    alone = with_unit(
        device("REGCA1"), {"key": f"{UNIT}/drive", "kind": "WTDTA1", "refs": {"ree": f"{UNIT}/plant"}, "params": {}}
    )
    rows = lacking_in("veragrid", alone)
    assert {row["model"] for row in rows} == {"REGCA1", "WTDTA1"} and len({row["why"] for row in rows}) == 1
    assert _needs(alone, "veragrid")["veragrid-unfinished"].settled_by == LEAVE_OUT
    assert _left(alone) == [UNIT]


def test_a_motor_is_named_by_its_bus_alone() -> None:
    case = with_devices(device("Motor5", "load:3-1"))
    assert said_of("veragrid", lacking_in("veragrid", case)) == (
        "VeraGrid has no model for these dynamic records: Motor5 at bus 3."
    )


def _all_left_out(**changes: Any) -> CaseDocument:
    """No unit keeps a model but the ones ``changes`` gives one."""
    models = {"gen:1-1": "WT4G1", "gen:2-1": "WT4G1", UNIT: "WT4G1"} | changes
    case = with_unit(*(device(kind, key) for key, kind in models.items() if kind))
    return case.model_copy(update={"devices": [d for d in case.devices if d.kind == "WT4G1"]})


@pytest.mark.parametrize("engine", ENGINES)
def test_a_network_in_which_no_unit_keeps_a_model_has_no_frequency(engine: str) -> None:
    found = _needs(_all_left_out(), engine)["no-frequency"]
    # The switch does not settle it.
    assert not found.settled_by
    assert "buses 1, 2, 5" in found.detail and "nothing sets its frequency" in found.detail
    assert "no-frequency" not in _needs(CONVERTER, engine)


def test_a_unit_without_a_model_at_the_reference_bus_sets_the_frequency_in_andes_alone() -> None:
    case = _all_left_out(**{"gen:1-1": ""})
    left = units_left_without(case, lacking_in("andes", case))
    assert [unit.key for unit in left] == ["gen:2-1", UNIT]
    assert without_a_frequency(case, left, reference_holds=True) == []
    assert without_a_frequency(case, left, reference_holds=False) == [2, 5]
    assert "no-frequency" not in _needs(case, "andes")


def test_the_units_are_named_with_what_they_give() -> None:
    assert said_of_units([]) == []
    unit = CONVERTER.generators[-1]
    (said,) = said_of_units([unit, unit.model_copy(update={"name": "Wind", "key": "gen:6-1"})])
    assert said.startswith(f"Without a dynamic model in this run: {UNIT}, Wind (gen:6-1). Each gives ")
    # The same words before a run and after it.
    assert said.split("Each gives ")[1] == RULE.split(" gives ")[1]


def test_a_study_is_not_asked_for_the_switch() -> None:
    _op, args = operation_args("veragrid", "ring_down", {"load": "load:4-1"}, {LEAVE_OUT: True}, None)
    assert args == {"routine": "ring_down", "options": {"load": "load:4-1"}}
