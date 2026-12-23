"""What a dispatch costs, on the cost curves of the case document."""

from __future__ import annotations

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


__all__ = ["convex_polynomial", "convex_segments", "cost_at", "dispatch_cost"]
