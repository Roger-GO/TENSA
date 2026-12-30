"""What a dispatch costs, on the cost curves of the case document."""

from __future__ import annotations

import math
from collections.abc import Mapping

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import CaseDocument, CostCurveRecord, GeneratorRecord


def cost_at(curve: CostCurveRecord, p_mw: float) -> float:
    """The cost of one unit at an output, in $/h."""
    if curve.kind == "polynomial":
        total = 0.0
        for coefficient in curve.coefficients or []:
            total = total * p_mw + coefficient
        return total
    points = curve.points or []
    # A convex curve is the highest of its own lines, past its ends as well.
    return max(
        c1 + (c2 - c1) / (p2 - p1) * (p_mw - p1)
        for (p1, c1), (p2, c2) in zip(points, points[1:], strict=False)
    )


def dispatch_cost(document: CaseDocument, outputs: Mapping[str, float]) -> float:
    """The cost in $/h of the units in service whose output, in MW, is in ``outputs``."""
    return sum(
        cost_at(unit.op.cost, outputs[unit.key])
        for unit in document.generators
        if unit.in_service and unit.key in outputs and unit.op is not None and unit.op.cost
    )


def convex_segments(generator: GeneratorRecord) -> list[tuple[float, float, float]]:
    """The segments of a piecewise linear curve as (from MW, to MW, $/MWh).

    A curve whose segments get cheaper is refused: the linear program a dispatch makes of it
    would take the cheap segment before the dear one.
    """
    cost = None if generator.op is None else generator.op.cost
    points = [] if cost is None else cost.points or []
    segments = [
        (p1, p2, (c2 - c1) / (p2 - p1))
        for (p1, c1), (p2, c2) in zip(points, points[1:], strict=False)
    ]
    if not segments:
        raise ElementValidationError(f"the cost curve of {generator.key} has fewer than two points")
    if any(
        after[2] < before[2] - 1e-9 * abs(before[2])
        for before, after in zip(segments, segments[1:], strict=False)
    ):
        raise ElementValidationError(
            f"the cost of {generator.key} falls faster the more it gives (a later segment is "
            "cheaper than an earlier one), and this study needs a curve that does not"
        )
    return segments


def convex_polynomial(generator: GeneratorRecord) -> tuple[float, float, float]:
    """The quadratic, linear and constant term of a polynomial cost, or a refusal by name."""
    cost = None if generator.op is None else generator.op.cost
    given = [] if cost is None else [float(c) for c in cost.coefficients or []]
    while len(given) > 3 and given[0] == 0.0:
        given = given[1:]
    if len(given) > 3:
        raise ElementValidationError(
            f"generator {generator.key!r} has a polynomial cost of degree {len(given) - 1}; "
            "this study takes at most a quadratic"
        )
    c2, c1, c0 = [0.0] * (3 - len(given)) + given
    if c2 < 0.0:
        raise ElementValidationError(
            f"the cost of {generator.key} falls faster the more it gives (its quadratic "
            "term is negative), and this study needs a curve that does not"
        )
    return c2, c1, c0


def running_before(generator: GeneratorRecord) -> bool:
    """Whether a unit runs before the first step; one in service does unless the case says so."""
    return generator.in_service and (
        generator.op is None or generator.op.initial_status != "off"
    )


def output_before(generator: GeneratorRecord) -> float:
    """What a unit that runs before the first step gives then, in MW, within its limits."""
    op = generator.op
    first = op.initial_p_mw if op is not None and op.initial_p_mw is not None else generator.p_mw
    low = min(op.p_min_mw or 0.0, 0.0) if op is not None else 0.0
    high = op.p_max_mw if op is not None and op.p_max_mw is not None else math.inf
    return min(max(first or 0.0, low), high)


def curve_in_pieces(generator: GeneratorRecord, pieces: int) -> list[list[float]] | None:
    """The cost as points (MW, $/h) over the unit's range, or None for one straight line.

    A quadratic is cut into ``pieces`` of one width between the least and the largest output;
    a piecewise linear cost keeps its own points and goes on past its ends to the limits.
    """
    op = generator.op
    if op is None or op.cost is None or op.p_min_mw is None or op.p_max_mw is None:
        return None
    low = op.p_min_mw
    high = max(op.p_max_mw, low + 1.0)  # a fixed output is still a stretch of the curve
    if op.cost.kind == "piecewise":
        convex_segments(generator)
        at = [low, *(p for p, _ in op.cost.points or [] if low < p < high), high]
    elif convex_polynomial(generator)[0] == 0.0:
        return None
    else:
        at = [low + (high - low) * place / pieces for place in range(pieces + 1)]
    return [[p_mw, cost_at(op.cost, p_mw)] for p_mw in at]


__all__ = [
    "convex_polynomial",
    "convex_segments",
    "cost_at",
    "curve_in_pieces",
    "dispatch_cost",
    "output_before",
    "running_before",
]
