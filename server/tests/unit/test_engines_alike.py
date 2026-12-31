"""The engines that share an analysis give one answer, on systems nobody chose.

``tests/_whole.py`` makes a system of every kind of element from a number: several networks,
islands, taps, shifts, shunts, loads that follow the voltage, units of every kind. Each analysis
that two or more of the engines have is asked of all of them with the same options, and every
quantity they share is held to a bound: the largest difference over the quantity's own size.

The bound is that of the solvers' tolerances, unless the engines follow different methods and
say so in their notes. Such an analysis has its reason and its bound in ``METHODS``.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Any

import pytest

from tests._alike import SHARED, answers, apart, options_for, shares, states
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
