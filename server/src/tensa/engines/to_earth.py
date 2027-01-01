"""What a branch and a switched shunt have to earth, in MW and MVAr at 1 pu.

A record of a branch has its charging in a field and everything else it has to earth in
``more``, on the base the element was given with. A file format that has no place for one of
these writes it as shunts, so every writer works it out here.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any, NamedTuple

from tensa.engines.case_doc import DeviceRecord, LineRecord, TransformerRecord

#: Parameters of ``more`` that say what a branch has to earth beside its charging.
TO_EARTH = ("g", "g1", "g2", "b1", "b2")


class Step(NamedTuple):
    """One block of a switched shunt: how many steps of how much, in MW drawn and MVAr given."""

    steps: int
    mw: float
    mvar: float


def number(value: Any) -> float:
    """``value`` where it is a number, and 0 where the case gives none."""
    return float(value) if isinstance(value, int | float) else 0.0


def line_scale(line: LineRecord, vn_kv: float | None, base_mva: float) -> float:
    """What takes an impedance on a line's own base (``Sn`` and ``Vn1`` of ``more``, where the
    case gives them) to the system base."""
    size = number(line.more.get("Sn")) or base_mva
    rated = number(line.more.get("Vn1"))
    return base_mva / size * ((rated / vn_kv) ** 2 if rated and vn_kv else 1.0)


def branch_scale(
    branch: LineRecord | TransformerRecord, vn: Mapping[int, float | None], base_mva: float
) -> float:
    """What takes an impedance of the branch on its own base to the system base. ``vn`` has the
    base voltage of each bus by its number."""
    rated = vn[branch.from_bus]
    if isinstance(branch, LineRecord):
        return line_scale(branch, rated, base_mva)
    step = branch.vn_from_kv / rated if branch.vn_from_kv and rated else 1.0
    return base_mva / (branch.rate_mva or base_mva) * step**2


def branch_to_earth(
    branch: LineRecord | TransformerRecord, scale: float, base_mva: float
) -> tuple[complex, complex]:
    """What a branch has to earth at its two ends behind its ratio: MW drawn and MVAr given.

    Half of the charging and of the conductance stands at each end, with what the branch has at
    that end alone. ``scale`` takes an impedance of ``more`` to the system base; the charging of
    a line is on it already.
    """
    more = {name: number(branch.more.get(name)) for name in TO_EARTH}
    own = 1.0 if isinstance(branch, LineRecord) else scale
    charging = number(branch.b_pu) / own / 2.0
    first, second = (
        (
            complex(more[f"g{end}"] + more["g"] / 2.0, more[f"b{end}"]) / scale
            + complex(0.0, charging)
        )
        * base_mva
        for end in (1, 2)
    )
    return first, second


def has_more_than_charging(branch: LineRecord | TransformerRecord) -> bool:
    """Whether a branch has a conductance to earth, or something at one end alone."""
    return any(number(branch.more.get(name)) for name in TO_EARTH)


def alike(first: float, second: float) -> float:
    """What two ends have in common: the smaller of the two where they are of one sign."""
    if math.isclose(first, second, rel_tol=1e-12):
        return first
    return min(first, second, key=abs) if first * second > 0.0 else 0.0


def switched_blocks(
    device: DeviceRecord, base_mva: float, vn_kv: float | None
) -> tuple[complex, list[Step]]:
    """The fixed part of a switched shunt and its blocks, in the order they are switched."""
    params: Mapping[str, Any] = device.params
    rated = number(params.get("Vn"))
    size = (number(params.get("Sn")) or base_mva) * ((vn_kv / rated) ** 2 if rated and vn_kv else 1.0)

    def listed(name: str) -> list[float]:
        value = params.get(name)
        return [number(item) for item in (value if isinstance(value, list | tuple) else [value])]

    counts, conductances, susceptances = listed("ns"), listed("gs"), listed("bs")

    def at(values: list[float], place: int) -> float:
        return values[place] * size if place < len(values) else 0.0

    blocks = [
        Step(int(count), at(conductances, place), at(susceptances, place))
        for place, count in enumerate(counts)
        if int(count) > 0
    ]
    return complex(number(params.get("g")), number(params.get("b"))) * size, blocks


__all__ = [
    "TO_EARTH",
    "Step",
    "alike",
    "branch_scale",
    "branch_to_earth",
    "has_more_than_charging",
    "line_scale",
    "number",
    "switched_blocks",
]
