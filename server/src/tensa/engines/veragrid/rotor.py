"""The rotor of a unit in VeraGrid's own equations.

Each machine model names its speed and its angle as it likes, so they are found by what they
are: the angle is the state whose slope is a number times the speed less one, and the speed is the
state it is of. A converter has none.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from typing import Any


def _pairs(model: Any) -> Iterator[tuple[Any, Any]]:
    """Each (speed, angle) in the blocks of a model, whose equations are not solved yet."""
    from VeraGridEngine.Utils.Symbolic.symbolic import get_expression_vars

    blocks = model.get_all_blocks()
    states = {state.uid: state for block in blocks for state in block.state_vars}
    solved = set(states) | {variable.uid for block in blocks for variable in block.algebraic_vars}
    for block in blocks:
        for angle, slope in zip(block.state_vars, block.state_eqs, strict=True):
            inside = {variable.uid: variable for variable in get_expression_vars(slope)}
            of = [uid for uid in inside if uid in solved]
            if len(of) != 1 or of[0] == angle.uid or of[0] not in states:
                continue
            # The parameters are what they are in the study; whatever they are, the slope is nil
            # at nominal speed and as steep on either side.
            at = [
                float(slope.eval_uid(dict.fromkeys(inside, 1.7) | {of[0]: speed}))
                for speed in (0.5, 1.0, 1.5)
            ]
            if at[1] == 0.0 and at[2] > 0.0 and math.isclose(at[0], -at[2], rel_tol=1e-9):
                yield states[of[0]], angle


def rotor_of(generator: Any) -> tuple[Any, Any] | None:
    """The speed and the angle of a unit's rotor as VeraGrid's variables, or None for a unit
    without one, or with more than one that could be meant."""
    found = list(_pairs(generator.rms_model))
    return found[0] if len(found) == 1 else None


__all__ = ["rotor_of"]
