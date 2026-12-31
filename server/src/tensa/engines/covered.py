"""How much of a run a comparison of two engines covers.

Two runs are compared on what both have. When one of them ended early, or has no answer at
some steps of a profile, the figures of the comparison hold for less than was asked, which a
reader has to be told before the figures. :func:`covered_time` says it of two runs over time
and :func:`covered_steps` of two answers that hold a value for each step; both answer ``None``
when the comparison covers all of it.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

#: The part of a run its last sample may be short of the end by without having ended early.
_SHORT = 1e-3


@dataclass(frozen=True)
class Covered:
    """The part of a run that two engines both have."""

    #: The unit of the times: ``s`` or ``h``.
    unit: str
    #: The last instant both have a value at.
    until: float
    #: The instant the run was asked to end at; the longer of the two where that is not known.
    asked: float
    reference_until: float
    comparison_until: float
    #: How many steps both have a value at, of how many; ``None`` for a run in time.
    steps: int | None = None
    of_steps: int | None = None


def _last(t: Sequence[float], y: Sequence[float | None]) -> tuple[float, float] | None:
    """The last instant with a value and the gap before it."""
    kept = [at for at, value in zip(t, y, strict=True) if value is not None and math.isfinite(value)]
    if not kept:
        return None
    return kept[-1], kept[-1] - kept[-2] if len(kept) > 1 else 0.0


def covered_time(
    pairs: Sequence[tuple[tuple[Sequence[float], Sequence[float | None]], tuple[Sequence[float], Sequence[float | None]]]],
    asked: float | None,
    unit: str = "s",
) -> Covered | None:
    """``pairs`` are the lines both have, each as its times and values in the reference and in
    the comparison. ``asked`` is the end that was asked for, where it is known."""
    ends: list[float] = []
    gap = 0.0
    for lines in zip(*pairs, strict=True):
        found = [last for t, y in lines if (last := _last(t, y)) is not None]
        if not found:
            return None
        ends.append(max(at for at, _gap in found))
        gap = max(gap, *(step for _at, step in found))
    if not ends:
        return None
    end = max(*ends, asked or 0.0)
    until = min(ends)
    if end - until <= max(_SHORT * end, 1.5 * gap):
        return None
    return Covered(unit, until, end, ends[0], ends[1])


def covered_steps(
    reference: Mapping[str, Any], other: Mapping[str, Any], unit: str
) -> Covered | None:
    """``reference`` and ``other`` are curves over the steps of one profile (``x`` and
    ``lines``), where a step with no answer has no value on any line."""
    answered = [
        [
            at
            for index, at in enumerate(curves["x"])
            if any(line[index] is not None for line in curves["lines"].values())
        ]
        for curves in (reference, other)
    ]
    if not answered[0] or not answered[1]:
        return None
    steps = sorted({*reference["x"], *other["x"]})
    both = [at for at in steps if at in answered[0] and at in answered[1]]
    if not both or len(both) == len(steps):
        return None
    return Covered(
        unit, both[-1], steps[-1], answered[0][-1], answered[1][-1], len(both), len(steps)
    )


__all__ = ["Covered", "covered_steps", "covered_time"]
