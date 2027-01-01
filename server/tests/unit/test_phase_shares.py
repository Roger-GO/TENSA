"""The parts of a load on the phases, read in one place for every engine."""

from __future__ import annotations

from typing import Any

import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.phase_shares import most_unbalanced, shares_of_phases


@pytest.mark.parametrize("third", [0.333, 0.3333, 1.0 / 3.0])
def test_a_third_written_short_is_an_even_split(third: float) -> None:
    """0.334, 0.333 and 0.333 gave a balanced case an unbalance of its own."""
    a, b, c = shares_of_phases("load:1-1", {"a": third, "b": third, "c": third})
    assert a == b == c == pytest.approx(1.0 / 3.0, abs=1e-15)


def test_shares_that_add_up_stay_as_they_are() -> None:
    assert shares_of_phases("load:1-1", {"a": 0.5, "b": 0.3, "c": 0.2}) == pytest.approx((0.5, 0.3, 0.2))


@pytest.mark.parametrize("row", [
    {"a": 0.33, "b": 0.33, "c": 0.33}, {"a": 0.5, "b": 0.5}, {"a": "x", "b": 0.5, "c": 0.5},
    {"a": float("nan"), "b": 0.5, "c": 0.5},
])
def test_shares_that_are_none_are_refused(row: dict[str, Any]) -> None:
    with pytest.raises(ElementValidationError, match="load:1-1"):
        shares_of_phases("load:1-1", row)


def test_no_bus_is_the_most_unbalanced_where_none_is() -> None:
    """What the solver leaves is a different bus in each engine."""
    assert most_unbalanced({"bus:1": 2e-9, "bus:2": 3e-9, "bus:3": None}) == (3e-9, None)
    assert most_unbalanced({"bus:1": 0.4, "bus:2": 1.2, "bus:3": None}) == (1.2, "bus:2")
    assert most_unbalanced({"bus:3": None}) == (None, None)
