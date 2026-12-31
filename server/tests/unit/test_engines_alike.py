"""The engines that share an analysis give one answer, on systems nobody chose.

``tests/_whole.py`` makes a system of every kind of element from a number: several networks,
islands, taps, shifts, shunts, loads that follow the voltage, units of every kind. Each analysis
that two or more of the engines have is asked of all of them with the same options, and every
quantity they share is held to a bound: the largest difference over the quantity's own size.

The bound is that of the solvers' tolerances, unless the engines follow different methods and
say so in their notes. Such an analysis has its reason and its bound in ``METHODS``.
"""

from __future__ import annotations

from dataclasses import asdict
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from tests._alike import RUNTIMES, SHARED, answers, apart, options_for, shares, states
from tests._whole import whole_system

SAME = 1.0e-5
#: Where the engines do not follow one method: how far apart that leaves them, or None where it
#: leaves nothing to hold.
METHODS: dict[str, float | None] = {
    # IEC 60909 (a voltage factor of 1.1 behind corrected impedances) in one, and the voltages
    # of the power flow in the other.
    "unbalanced_fault": 0.2,
    # The relays see those currents, and an inverse-time curve multiplies the difference.
    "protection": None,
    # Each continuation ends within a step of the nose, where the voltage falls with the square
    # root of what is left of the loading: 5e-5 of that is up to 7e-3 of a voltage. The loadings
    # are held closer in tests/unit/routines/test_veragrid_cpf.py.
    "cpf": 0.01,
}
SEEDS = range(8)


@cache
def _held(seed: int, folder: Path) -> tuple[Any, dict[str, Any]]:
    document = whole_system(seed)
    return document, states(document, folder)


def _power_flows(held: dict[str, Any], op: str) -> dict[str, dict[str, Any]]:
    told = {name: RUNTIMES[name]().dispatch(held[name], op, {}, None, None, None) for name in RUNTIMES}
    if op == "run_pflow":
        told["andes"] = held["andes"].run_pflow()
    found = {}
    for name, answer in told.items():
        found[name] = answer if isinstance(answer, dict) else asdict(answer)
        assert found[name]["converged"], name
    return found


@pytest.mark.parametrize("op", ["run_pflow", "run_dcpf"])
@pytest.mark.parametrize("seed", SEEDS)
def test_every_unit_and_every_total_of_a_power_flow(seed: int, op: str, folder: Path) -> None:
    """The output of each unit, those that hold no voltage beside one that does among them, and
    each sum of the summary."""
    document, held = _held(seed, folder)
    told = _power_flows(held, op)
    at = {str(unit.key): unit.bus for unit in document.generators}
    units = {
        name: {
            answer["keys"]["generator"].get(str(idx), str(idx)): unit
            for idx, unit in answer["generator_outputs"].items()
        }
        for name, answer in told.items()
    }
    first, *rest = told
    size = document.base_mva or 100.0
    for name in rest:
        for quantity in ("p", "q"):
            assert {key: units[name][key][quantity] for key in at} == pytest.approx(
                {key: units[first][key][quantity] for key in at}, abs=SAME * size
            ), (name, quantity)
        assert told[name]["summary"] == pytest.approx(told[first]["summary"], abs=SAME * size), name


@pytest.fixture(scope="module")
def folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("alike")


@pytest.mark.parametrize("routine", SHARED)
@pytest.mark.parametrize("seed", SEEDS)
def test_the_engines_give_one_answer(seed: int, routine: str, folder: Path) -> None:
    document, held = _held(seed, folder)
    told = answers(held, routine, options_for(document, routine))
    refused = {name: str(answer) for name, answer in told.items() if isinstance(answer, Exception)}
    assert not refused
    assert len(told) > 1
    assert {name: answer["status"] for name, answer in told.items() if answer["converged"] is False} == {}
    bound = METHODS.get(routine, SAME)
    for engine, comparison in apart(told).items():
        assert not any(comparison["only"].values()), (engine, comparison["only"])
        if bound is None:
            continue
        far = {name: found for name, found in shares(comparison).items() if found[0] > bound}
        assert far == {}, engine
        if routine not in METHODS:
            assert comparison["disagreements"] == [], engine
