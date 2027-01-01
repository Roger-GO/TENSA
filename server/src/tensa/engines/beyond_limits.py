"""What to say of a dynamic model that starts beyond one of its own limits.

A run and the modes of a system start where the power flow is. The power flow knows nothing of
the ceiling of an exciter or of the gate of a turbine, so it can ask a model for more than it can
give. Every engine then does something else: one raises the limit to where the model starts and
stands still, one keeps it and has the unit leave the power flow although nothing happens. Both are
sound and the answers differ, so an engine says which model it is, by how much, and what it did.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

#: How many models a note names before it only counts the rest.
_MOST: Final = 4


@dataclass(frozen=True)
class Beyond:
    """One model that starts beyond a limit: what it is called, whether the limit is its upper
    one, and where it starts and where the limit is, both in the model's own units. ``start``
    and ``limit`` are None where the engine keeps them in no units a reader of the case knows."""

    model: str
    upper: bool
    start: float | None = None
    limit: float | None = None


def said_of_starts(found: Iterable[Beyond], what_the_engine_does: str) -> list[str]:
    """The note on the models ``found``, with what the engine does about them, or nothing."""
    every = list(dict.fromkeys(found))
    if not every:
        return []
    shown = [_in_words(one) for one in every[:_MOST]]
    more = len(every) - len(shown)
    return [
        "The power flow asks more of these models than their limits allow: "
        + "; ".join(shown)
        + (f"; and {more} more" if more else "")
        + f". {what_the_engine_does} To have the run start within the limits, change the limit, "
        "or the voltage or the power of the unit."
    ]


def _in_words(one: Beyond) -> str:
    side = "upper" if one.upper else "lower"
    if one.start is None or one.limit is None:
        return f"{one.model} starts beyond its {side} limit"
    return f"{one.model} starts at {one.start:.4g} and its {side} limit is {one.limit:.4g}"


__all__ = ["Beyond", "said_of_starts"]
