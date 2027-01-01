"""Machines out of step, read off the result of whichever engine ran (``tensa.engines.in_step``)."""

from __future__ import annotations

import numpy as np
import pytest

from tensa.engines.case_doc import CaseDocument
from tensa.engines.in_step import OutOfStep, beside_a_short, out_of_step, what_to_say
from tensa.engines.results_doc import EngineBlock, ResultsDocument, Series
from tensa.engines.study_doc import Disturbance

_T = np.linspace(0.0, 4.0, 401)


def _case(*, tie: bool = True) -> CaseDocument:
    """Units at buses 1 and 2 on one network, and one at bus 3 behind a tie."""
    lines = [
        {"key": "branch:1-2-1", "from_bus": 1, "to_bus": 2, "ckt": "1", "x_pu": 0.1, "in_service": True},
        {"key": "branch:2-3-1", "from_bus": 2, "to_bus": 3, "ckt": "1", "x_pu": 0.1, "in_service": tie},
    ]
    return CaseDocument.model_validate(
        {
            "name": "three units",
            "buses": [
                {"key": f"bus:{n}", "number": n, "type": "ref" if n == 1 else "pq"}
                for n in (1, 2, 3)
            ],
            "lines": lines,
            "generators": [
                {"key": f"gen:{n}-1", "bus": n, "id": "1", "name": name, "in_service": True}
                for n, name in ((1, "Grid"), (2, None), (3, "Mill"))
            ],
        }
    )


def _result(slips: dict[int, float]) -> ResultsDocument:
    """A run in which unit ``n`` gains ``slips[n]`` radians a second from t = 1 s on."""
    series = []
    for n in (1, 2, 3):
        angle = 0.3 + slips.get(n, 0.0) * np.clip(_T - 1.0, 0.0, None)
        series.append(
            Series(quantity="rotor_angle", of=f"gen:{n}-1", unit="rad", t=_T.tolist(), y=angle.tolist())
        )
    return ResultsDocument.model_validate(
        {
            "tensa_results": 1,
            "engine": EngineBlock(name="any", versions={}).model_dump(),
            "status": "completed",
            "series": [one.model_dump() for one in series],
        }
    )


def test_the_first_two_half_a_turn_apart_are_named_with_the_time() -> None:
    found = out_of_step(_result({2: 2.0}), _case())
    assert found is not None
    assert found.t == pytest.approx(1.0 + np.pi / 2.0, abs=0.011)
    assert (found.ahead, found.behind) == ("gen:2-1", "gen:1-1")
    said = what_to_say(found, _case())
    assert "gen:2-1 and Grid (gen:1-1)" in said
    assert "no longer run together" in said
    assert "The run ended there" in what_to_say(found, _case(), ended=True)


def test_machines_that_swing_or_turn_together_are_in_step() -> None:
    assert out_of_step(_result({}), _case()) is None
    assert out_of_step(_result({1: 9.0, 2: 9.0, 3: 9.0}), _case()) is None
    assert out_of_step(_result({2: 1.0}), _case()) is None


def test_networks_that_are_apart_are_not_compared() -> None:
    assert out_of_step(_result({3: 2.0}), _case(tie=False)) is None
    assert out_of_step(_result({3: 2.0}), _case()) is not None


@pytest.mark.parametrize(
    ("acting", "seen"),
    [
        ([{"kind": "branch_trip", "target": "branch:2-3-1", "t": 1.0}], False),
        ([{"kind": "gen_trip", "target": "gen:3-1", "t": 1.0}], False),
        # Opened after they had lost step, and closed before they did.
        ([{"kind": "branch_trip", "target": "branch:2-3-1", "t": 3.5}], True),
        (
            [
                {"kind": "branch_close", "target": "branch:2-3-1", "t": 1.5},
                {"kind": "branch_trip", "target": "branch:2-3-1", "t": 1.0},
            ],
            True,
        ),
        ([{"kind": "bus_fault", "bus": "bus:1", "t_on": 1, "t_clear": 1.1, "r_pu": 0, "x_pu": 0.1}], True),
    ],
)
def test_what_acts_in_the_run_is_followed(acting: list[dict[str, object]], seen: bool) -> None:
    events = [Disturbance.model_validate(one) for one in acting]
    found = out_of_step(_result({3: 2.0}), _case(), events)
    assert (found is not None) is seen


def test_a_result_with_gaps_or_without_angles_says_nothing_of_them() -> None:
    result = _result({2: 2.0})
    none = result.model_copy(update={"series": result.series[:1]})
    assert out_of_step(none, _case()) is None
    gaps = result.series[1].model_copy(update={"y": [None] * len(_T)})
    assert out_of_step(result.model_copy(update={"series": [result.series[0], gaps]}), _case()) is None


def test_the_answer_holds_it() -> None:
    from tensa.api.schemas.analyses import AnalysisOutcome

    apart = OutOfStep(t=1.0, ahead="gen:2-1", behind="gen:1-1")
    outcome = AnalysisOutcome(
        engine="any", ran=True, seconds=1.0, document=None, problem=None, notes=[], out_of_step=apart
    )
    assert outcome.model_dump()["out_of_step"]["t"] == 1.0


_SHORT = {"kind": "bus_fault", "bus": "bus:1", "t_on": 1.0, "t_clear": 1.1, "r_pu": 0.0, "x_pu": 0.01}
_POWER, _IMPEDANCE = [0.0, 0.0, 1.0], [1.0, 0.0, 0.0]


@pytest.mark.parametrize(
    ("law", "share", "at", "said"),
    [
        (None, _POWER, 1.0, True),
        (None, [0.7, 0.0, 0.3], 1.1, True),
        ("power", _IMPEDANCE, 1.05, True),
        ("impedance", _POWER, 1.0, False),
        (None, _IMPEDANCE, 1.0, False),
        (None, None, 1.0, False),
        (None, _POWER, 2.0, False),
        (None, _POWER, 0.5, False),
    ],
)
def test_a_run_that_ends_beside_a_short_with_constant_power_says_what_can_be_done(
    law: str | None, share: list[float] | None, at: float, said: bool
) -> None:
    load: dict[str, object] = {"key": "load:2-1", "bus": 2, "id": "1", "p_mw": 10.0}
    if share is not None:
        load["zip"] = {"p": share, "q": _IMPEDANCE}
    case = _case().model_dump(by_alias=True) | {"loads": [load]}
    why = beside_a_short(
        CaseDocument.model_validate(case), [Disturbance.model_validate(_SHORT)], law, at
    )
    assert (why is not None) is said
    assert why is None or ("bus:1" in why and "constant impedance" in why)
