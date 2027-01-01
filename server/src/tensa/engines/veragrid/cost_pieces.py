"""How finely VeraGrid's linear dispatch follows a quadratic cost.

VeraGrid cuts each quadratic cost into straight pieces of one width, from 0 to the largest
output, and its options do not say how many: the number is an argument of the function that
makes them, which nothing passes, so it is always 4. On the nine-bus system whose optimum is
published that is a dispatch up to 27 MW off and 2 % dearer than the least. A unit that can take
power gets one slope for the whole of its range, that of its largest output. The number is
given here for the length of a run instead, and the pieces go from 0 to both ends of the range
(``cost_pieces``).

Without a commitment the least cost itself is found by making the pieces finer where the
dispatch is and solving again, until they are too narrow to matter (``at_least_cost``).
"""

from __future__ import annotations

import itertools
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import partial
from typing import Any

import numpy as np

#: The pieces of a quadratic cost in one solve of ``at_least_cost``.
_PIECES = 40
#: How narrow the pieces around the output of a unit end, as a share of its range. Narrower ones
#: are lost in the tolerance of the solver, and the prices with them.
_NARROW = 2.0e-6
#: The most solves; each makes the pieces about ten times narrower.
_MOST_SOLVES = 60


@contextmanager
def cost_pieces(count: int) -> Iterator[None]:
    """Have VeraGrid cut every quadratic cost into ``count`` pieces while this is open."""
    from VeraGridEngine.Simulations.OPF.Formulations.Linear import linear_opf_generation as linear

    whole = linear.add_generator_piecewise_quadratic_variable_cost
    linear.add_generator_piecewise_quadratic_variable_cost = partial(_in_pieces, int(count))
    try:
        yield
    finally:
        linear.add_generator_piecewise_quadratic_variable_cost = whole


def _in_pieces(
    count: int, local_t: int, k: int, Sbase: float, gen_data_t: Any, gen_vars: Any, prob: Any,
    producing_var: Any = None,
) -> Any:  # fmt: skip
    """The cost of a unit in the program, called by VeraGrid in place of its own function: ``count``
    pieces from 0 to the largest output, and as many from 0 to what it takes in at the most.

    Each is the straight line between two points of the curve. The curve is a convex one, so the
    pieces next to 0 are the first ones used, and a unit that is off uses none.
    """
    second, first = float(gen_data_t.cost_2[k]), float(gen_data_t.cost_1[k])
    power = gen_vars.p[local_t, k]
    if second == 0.0:
        return first * power
    cost: Any = 0.0
    blocks = []
    for side, end in (("in", min(float(gen_data_t.pmin[k]), 0.0)), ("out", max(float(gen_data_t.pmax[k]), 0.0))):
        if end == 0.0:
            continue
        width = end / count
        for i in range(count):
            # What the piece adds to the output, below zero where the unit takes power in.
            name = f"cost_piece_{side}_{local_t}_{k}_{i}"
            share = prob.add_var(lb=0.0, ub=1.0, name=name)
            if producing_var is not None:
                prob.add_cst(cst=share <= 1.0 * producing_var, name=f"{name}_on")
            blocks.append((width / Sbase) * share)
            cost += (second * (2 * i + 1) * width + first) * (width / Sbase) * share
    prob.add_cst(cst=prob.sum(blocks) == power, name=f"cost_pieces_{local_t}_{k}")
    return cost


class _Pieces:
    """The straight pieces of each quadratic cost, by step and unit: narrow ones in a window
    around the output found last, and one on each side of it for the rest of the range."""

    def __init__(self) -> None:
        self.edges: dict[tuple[int, int], Any] = {}
        self.window: dict[tuple[int, int], tuple[float, float]] = {}

    def add(
        self, local_t: int, k: int, Sbase: float, gen_data_t: Any, gen_vars: Any, prob: Any,
        producing_var: Any = None,
    ) -> Any:  # fmt: skip
        """The cost of a unit in the program, called by VeraGrid in place of its own function."""
        del producing_var  # Only a commitment has one.
        second, first = float(gen_data_t.cost_2[k]), float(gen_data_t.cost_1[k])
        low, high = float(gen_data_t.pmin[k]), float(gen_data_t.pmax[k])
        power = gen_vars.p[local_t, k]
        if second == 0.0 or high <= low:
            return first * power
        place = (local_t, k)
        if place not in self.edges:
            self.window[place] = (low, high)
            self.edges[place] = np.linspace(low, high, _PIECES + 1)
        cost: Any = 0.0
        blocks = []
        for i, (left, right) in enumerate(itertools.pairwise(self.edges[place].tolist())):
            # The first piece starts at the lowest output, the others at nothing.
            start = left if i == 0 else 0.0
            blocks.append(
                prob.add_var(
                    lb=start / Sbase, ub=(start + right - left) / Sbase,
                    name=f"cost_piece_{local_t}_{k}_{i}",
                )
            )  # fmt: skip
            cost += (second * (left + right) + first) * blocks[-1]
        prob.add_cst(cst=prob.sum(blocks) == power, name=f"cost_pieces_{local_t}_{k}")
        return cost

    def closer(self, power: Any) -> bool:
        """Move each window to the output found, a row of ``power`` for each step, and make it
        narrower; whether there is anything to solve again for."""
        again = False
        for place, edges in self.edges.items():
            low, high = float(edges[0]), float(edges[-1])
            left, right = self.window[place]
            at = min(max(float(power[place]), low), high)
            narrowest = _NARROW * (high - low)
            width = (right - left) / _PIECES
            # At the edge of the window the cost beyond is coarse, and the least may lie there.
            inside = (at > left or left == low) and (at < right or right == high)
            again = again or not inside or width > 1.5 * narrowest
            half = (
                max(2.0 * width, 0.5 * _PIECES * narrowest) if inside else 2.0 * (right - left)
            )
            left, right = max(at - half, low), min(at + half, high)
            self.window[place] = (left, right)
            self.edges[place] = np.unique(
                np.concatenate([[low], np.linspace(left, right, _PIECES + 1), [high]])
            )
        return again


def at_least_cost(solve: Callable[[], Any], power: Callable[[Any], Any]) -> Any:
    """The answer of ``solve``, a linear dispatch, at the least of its quadratic costs.

    ``power`` reads the outputs of the units off an answer in MW, a row for each step, or None
    where there is no solution.
    """
    from VeraGridEngine.Simulations.OPF.Formulations.Linear import linear_opf_generation as linear

    pieces = _Pieces()
    whole = linear.add_generator_piecewise_quadratic_variable_cost
    linear.add_generator_piecewise_quadratic_variable_cost = pieces.add
    try:
        for _ in range(_MOST_SOLVES):
            answer = solve()
            found = power(answer)
            if found is None or not pieces.closer(np.asarray(found, dtype=float)):
                break
        return answer
    finally:
        linear.add_generator_piecewise_quadratic_variable_cost = whole


def pieces_note(count: int | None) -> str:
    if count is None:
        return (
            "VeraGrid's program is a linear one. Each quadratic cost is taken in straight pieces "
            "that are made narrower around the dispatch found until it no longer changes."
        )
    return (
        f"VeraGrid takes each quadratic cost in {count} straight pieces, so its dispatch can "
        "cost slightly more than the least there is and its prices are the slopes of the pieces."
    )


__all__ = ["at_least_cost", "cost_pieces", "pieces_note"]
