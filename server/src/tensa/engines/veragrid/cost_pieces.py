"""How finely VeraGrid's linear dispatch follows a quadratic cost.

VeraGrid cuts each quadratic cost into straight pieces of one width, from 0 to the largest
output, and its options do not say how many: the number is an argument of the function that
makes them, which nothing passes, so it is always 4. On the nine-bus system whose optimum is
published that is a dispatch up to 27 MW off and 2 % dearer than the least. The number is
given here for the length of a run instead.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from functools import partial


@contextmanager
def cost_pieces(count: int) -> Iterator[None]:
    """Have VeraGrid cut every quadratic cost into ``count`` pieces while this is open."""
    from VeraGridEngine.Simulations.OPF.Formulations.Linear import linear_opf_generation as linear

    whole = linear.add_generator_piecewise_quadratic_variable_cost
    linear.add_generator_piecewise_quadratic_variable_cost = partial(whole, segment_count=int(count))
    try:
        yield
    finally:
        linear.add_generator_piecewise_quadratic_variable_cost = whole


def pieces_note(count: int) -> str:
    return (
        f"VeraGrid takes each quadratic cost in {count} straight pieces, so its dispatch can "
        "cost slightly more than the least there is and its prices are the slopes of the pieces."
    )


__all__ = ["cost_pieces", "pieces_note"]
