"""The reactive power of the generators that hold one bus's voltage together.

Only their total follows from the network equations: any split of it is a solution, and
each engine has a rule of its own (ANDES starts from the scheduled values, pandapower
splits by the reactive range). Two engines that agree on the solution would then differ in
these numbers, so the engines that take a translated case share ANDES's rule: each unit
keeps its scheduled value and takes an equal part of what is left. A run that holds the
units to their reactive limits keeps the engine's own values, since there the limits
decide.
"""

from __future__ import annotations


def split_evenly(total: float, scheduled: list[float]) -> list[float]:
    """``total`` over the units of one bus: the scheduled values and an equal rest."""
    if not scheduled:
        return []
    rest = (total - sum(scheduled)) / len(scheduled)
    return [value + rest for value in scheduled]


__all__ = ["split_evenly"]
