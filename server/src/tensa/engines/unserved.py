"""How much load an operation does not serve, where and when, in one form for every engine."""

from __future__ import annotations

import math
from collections.abc import Iterable

#: The buses or the hours named before "and n more".
_NAMED = 5


def _some(names: list[str]) -> str:
    more = len(names) - _NAMED
    return ", ".join(names[:_NAMED]) + (f" and {more} more" if more > 0 else "")


def where_and_when(rows: Iterable[tuple[str | None, float, float]], step_h: float) -> tuple[float, str]:
    """The energy of ``rows`` in MWh, and its buses, the worst first, and hours in words.

    A row is a bus, or ``None`` where it is not known, the hour a step begins and the MW of it.
    """
    worst: dict[str, float] = {}
    hours: set[float] = set()
    energy = []
    for bus, hour, power in rows:
        energy.append(power * step_h)
        hours.add(hour)
        if bus is not None:
            worst[bus] = worst.get(bus, 0.0) + power
    if not energy:
        return 0.0, ""
    at = sorted(worst, key=lambda bus: -worst[bus])
    where = f" at {_some(at)}" if at else ""
    clock = [f"{hour:g}" for hour in sorted(hours)]
    return math.fsum(energy), f"{where} at {'hour' if len(clock) == 1 else 'hours'} {_some(clock)}"


__all__ = ["where_and_when"]
