"""What the three-phase analyses of every engine have in common: the parts of a load on the
phases, and which bus is the most unbalanced."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from tensa.core.errors import ElementValidationError

#: How far from 1 three shares may add up to: 0.333 three times is an even split, written as
#: people write one. The shares are then taken as parts of their sum.
ROUNDED = 2.0e-3
#: A voltage unbalance under this, in percent, is what the solver leaves and not one of the case.
BALANCED = 1.0e-4


def shares_of_phases(key: str, row: Mapping[str, Any]) -> tuple[float, float, float]:
    """The parts of the load ``key`` on the phases a, b and c, which add up to 1."""
    try:
        part = (float(row["a"]), float(row["b"]), float(row["c"]))
    except (KeyError, TypeError, ValueError):
        raise ElementValidationError(
            f"load_shares for {key!r} must give a number for each of a, b and c"
        ) from None
    total = sum(part)
    if not abs(total - 1.0) <= ROUNDED:
        raise ElementValidationError(f"load_shares for {key!r} sum to {total:.12g}, not 1")
    return (part[0] / total, part[1] / total, part[2] / total)


def most_unbalanced(unbalance: Mapping[str, float | None]) -> tuple[float | None, str | None]:
    """The highest voltage unbalance and the bus it is at. No bus is named where there is none."""
    found = [(value, key) for key, value in unbalance.items() if value is not None]
    if not found:
        return None, None
    value, key = max(found, key=lambda item: item[0])
    return value, key if value > BALANCED else None


__all__ = ["BALANCED", "ROUNDED", "most_unbalanced", "shares_of_phases"]
