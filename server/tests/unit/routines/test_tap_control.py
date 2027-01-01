"""Tap control with pandapower and VeraGrid: by hand, against each other and by the
network's own equations."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.routines import compare_answers
from tests._engines import need
from tests._exchange import make_exchange
from tests.unit.routines import _tap_cases as cases
from tests.unit.routines._tap_cases import control

ENGINES = ("pandapower", "veragrid")
pytestmark = pytest.mark.filterwarnings("ignore")


@pytest.mark.parametrize("engine", ENGINES)
def test_a_tap_at_no_load_by_hand(engine: str, tmp_path: Path) -> None:
    need(engine)
    case = cases.one_transformer(tmp_path)
    # Nothing flows, so V2 = 1 / ratio: 1, 1 / 0.98, 1 / 0.96, and the band starts at 1.03.
    answer = cases.run(
        engine, case,
        [control("branch:1-2-1", "bus:2", v_set_pu=1.045, band_pu=0.03, step_pct=2.0)],
    )

    assert answer["summary"] == {"held": 1, "at_limit": 0}
    tap = answer["tables"]["taps"][0]
    assert (tap["position"], tap["held"]) == (-2, True)
    assert tap["ratio"] == pytest.approx(0.96, abs=1e-12)
    assert tap["v_before_pu"] == pytest.approx(1.0, abs=1e-9)
    assert tap["v_pu"] == pytest.approx(1.0 / 0.96, abs=1e-8)
    dead = next(row for row in answer["tables"]["buses"] if row["key"] == "bus:3")
    assert dead["v_pu"] is None and dead["angle_deg"] is None


@pytest.mark.parametrize("engine", ENGINES)
def test_a_tap_at_its_last_position_is_said(engine: str, tmp_path: Path) -> None:
    need(engine)
    # The from side is the far one here, so a higher position raises V2 = ratio.
    case = cases.one_transformer(tmp_path, device=cases.transformer(2, 1, tap=1.01))
    answer = cases.run(
        engine, case, [control("branch:2-1-1", "bus:2", v_set_pu=1.2, highest=3)]
    )

    tap = answer["tables"]["taps"][0]
    assert (tap["position"], tap["held"]) == (3, False)
    assert tap["v_pu"] == pytest.approx(1.01 * 1.03, abs=1e-8)
    assert answer["summary"] == {"held": 0, "at_limit": 1}
    assert "last position" in answer["status"]


_MESHED = [
    control("branch:10-20-1", "bus:20", v_set_pu=1.0),
    control("branch:30-10-1", "bus:40", v_set_pu=1.02, step_pct=1.25),
]


@pytest.mark.parametrize("engine", ENGINES)
def test_two_taps_hold_their_voltages_and_the_equations(engine: str, tmp_path: Path) -> None:
    need(engine)
    case = cases.meshed(tmp_path)
    answer = cases.run(engine, case, _MESHED)

    assert answer["summary"] == {"held": 2, "at_limit": 0}
    first, second = answer["tables"]["taps"]
    assert first["position"] < 0 < second["position"]
    assert abs(first["v_pu"] - 1.0) <= 0.01 and abs(second["v_pu"] - 1.02) <= 0.01
    # bus:50 is on its own; the rest satisfies the pi model with the ratios answered.
    assert cases.mismatch(case, answer) < 1e-7


def _agree(one: dict[str, Any], other: dict[str, Any]) -> None:
    found = compare_answers(one, other)
    assert found["disagreements"] == [] and found["only"] == {"reference": [], "other": []}
    for row in found["quantities"]:
        assert abs(row["largest"]) < (1e-4 if row["unit"] == "deg" else 1e-6), row


def test_the_engines_agree(tmp_path: Path) -> None:
    need(*ENGINES)
    case = cases.meshed(tmp_path)
    _agree(*(cases.run(engine, case, _MESHED) for engine in ENGINES))


def test_the_engines_agree_on_ieee14(tmp_path: Path) -> None:
    need(*ENGINES)
    case = make_exchange(tmp_path, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    ends = [row["key"] for row in case["document"]["transformers"]]
    assert {"branch:4-7-1", "branch:4-9-1"} <= set(ends)
    controls = [
        control("branch:4-7-1", "bus:7", v_set_pu=1.02, band_pu=0.012),
        # A bus a line away from the transformer.
        control("branch:4-9-1", "bus:10", v_set_pu=1.0, band_pu=0.012),
    ]
    answers = [cases.run(engine, case, controls) for engine in ENGINES]

    _agree(*answers)
    assert any(tap["position"] for tap in answers[0]["tables"]["taps"])
    assert all(tap["held"] for tap in answers[0]["tables"]["taps"])


@pytest.mark.parametrize("engine", ENGINES)
def test_the_session_keeps_its_case(engine: str, tmp_path: Path) -> None:
    need(engine)
    held = cases.state(engine, cases.meshed(tmp_path))
    from tensa.engines.routines import run_routine

    args = {"routine": "tap_control", "options": {"controls": _MESHED}}
    assert run_routine(engine, held, args) == run_routine(engine, held, args)


@pytest.mark.parametrize("engine", ENGINES)
def test_a_case_without_a_solution_is_not_converged(engine: str, tmp_path: Path) -> None:
    need(engine)
    case = cases.one_transformer(tmp_path, loads=[cases.load(2, 900.0, 0.0)])
    answer = cases.run(engine, case, [control("branch:1-2-1", "bus:2")])
    assert not answer["converged"]
    assert "did not converge" in answer["status"]
    assert answer["summary"] == {"held": None, "at_limit": None}


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"key": "branch:9-9-1"}, "not a transformer"),
        ({"key": "branch:2-3-1"}, "not a transformer"),
        ({"bus": "bus:99"}, "not a bus"),
        ({"bus": "bus:3"}, "no voltage to hold"),
        ({"bus": "bus:1", "v_set_pu": 1.05}, "does not move the voltage of bus:1"),
        ({"band_pu": 0.005}, "narrower than one step"),
        ({"lowest": 1}, "must include 0"),
        ({"highest": 2.5}, "whole number"),
        ({"step_pct": 0.0}, "above zero"),
        ({"step_pct": 60.0, "band_pu": 0.7, "lowest": -2}, "zero or below"),
        ({"v_set_pu": None}, "has no v_set_pu"),
    ],
)
def test_refusals(changes: dict[str, Any], message: str, tmp_path: Path) -> None:
    need("pandapower")
    case = cases.one_transformer(tmp_path)
    with pytest.raises(ElementValidationError, match=message):
        cases.run("pandapower", case, [control("branch:1-2-1", "bus:2") | changes])


def test_a_transformer_that_is_out_or_named_twice_is_refused(tmp_path: Path) -> None:
    need("pandapower")
    row = control("branch:1-2-1", "bus:2")
    with pytest.raises(ElementValidationError, match="two controls"):
        cases.run("pandapower", cases.one_transformer(tmp_path), [row, row])
    out = cases.one_transformer(tmp_path, device=cases.transformer(1, 2, in_service=False))
    with pytest.raises(ElementValidationError, match="out of service"):
        cases.run("pandapower", out, [row])


def test_no_reference_unit_is_refused_by_pandapower(tmp_path: Path) -> None:
    need("pandapower")
    case = cases.one_transformer(tmp_path, generators=[cases.unit(1, in_service=False)])
    with pytest.raises(ElementValidationError, match="reference bus"):
        cases.run("pandapower", case, [control("branch:1-2-1", "bus:2")])


class _Opposed:
    """Two buses that a step of either tap moves by more than it says, one each way."""

    def __init__(self) -> None:
        self.at = {"a": 1.0, "b": 1.0}
        self.solved = {}

    def scale_ratio(self, key: str, factor: float) -> None:
        self.at[key] = factor

    def solve_voltages(self) -> bool:
        a, b = self.at["a"] - 1.0, self.at["b"] - 1.0
        self.solved = {"x": 0.97 + a + 1.5 * b, "y": 0.97 + 1.5 * a + b}
        return True

    def voltage(self, bus: str) -> float | None:
        return self.solved[bus]


def test_taps_that_overshoot_together_move_one_at_a_time() -> None:
    from tensa.engines.tap_steps import TapControl, hold_voltages

    taps = [
        TapControl(key, bus, 1.0, 1.0, 0.03, 0.02, -5, 5) for key, bus in (("a", "x"), ("b", "y"))
    ]
    answer = hold_voltages(_Opposed(), taps, "a stand-in")
    # Together they go 0.97, 1.02, 0.97; alone the first brings x to 0.99 and y to 1.0.
    assert answer.converged
    assert [(tap["position"], tap["held"]) for tap in answer.tables["taps"]] == [(1, True), (0, True)]
