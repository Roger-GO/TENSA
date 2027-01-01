"""How much more one area can send to another at each step of a load profile.

VeraGrid's own driver over time makes the list of limits that ``transfer_capacity`` explains
why it leaves aside, and stops the whole study at a step where no branch limits the transfer.
Here each step is what ``transfer_capacity`` answers for the loads and outputs of that step.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.routines import Answer
from tensa.engines.veragrid.repeated import at_steps, profile_scale
from tensa.engines.veragrid.routines.transfer_capacity import (
    METHOD,
    NO_LIMIT,
    PAST_RATING_NOTE,
    UNITS_NOTE,
    TransferLimits,
)


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Scale the loads and the schedule by the profile and find the limits at every step."""
    limits = TransferLimits(state, options)
    scale = profile_scale(limits.keys, limits.document)
    step_h = float(options["step_min"]) / 60.0
    rows: list[dict[str, Any]] = []
    still: list[int] = []
    slight_at: list[int] = []
    why: ElementValidationError | None = None
    for step, factor in enumerate(options["load_profile"]):
        scale(float(factor))
        row: dict[str, Any] = {
            "step": step,
            "exchange_mw": None,
            "capacity_mw": None,
            "limiting_key": None,
            "contingency_key": None,
        }
        rows.append(row)
        try:
            found, slight = limits.find()
        except ElementValidationError as error:
            # At this step the units of an area give nothing that could be moved.
            why = error
            still.append(step)
            row["exchange_mw"] = limits.exchange
            continue
        row["exchange_mw"] = limits.exchange
        if found:
            row["capacity_mw"] = found[0]["capacity_mw"]
            row["limiting_key"] = found[0]["key"]
            row["contingency_key"] = found[0]["contingency"] or None
        if slight[0] < (found[0]["capacity_mw"] if found else np.inf):
            slight_at.append(step)
    if why is not None and len(still) == len(rows):
        raise why

    notes = limits.notes
    notes.append(
        "The loads and the units with an output follow the profile, and the units at the "
        "reference bus meet the difference."
    )
    if still:
        notes.append(
            f"At {at_steps(still)} the units of one of the areas give nothing, so there is no "
            "generation to move."
        )
    if slight_at:
        notes.append(
            f"At {at_steps(slight_at)} a branch that takes less than that would be at its rating "
            "before the limiting one."
        )
    given = [row for row in rows if row["capacity_mw"] is not None]
    lowest = min(given, key=lambda row: float(row["capacity_mw"]), default=None)
    if lowest is not None and lowest["capacity_mw"] < 0.0:
        notes.append(PAST_RATING_NOTE)
    notes.append(UNITS_NOTE)
    return Answer(
        method=METHOD,
        status="solved" if lowest else NO_LIMIT,
        summary={
            "lowest_mw": lowest["capacity_mw"] if lowest else None,
            "lowest_step": lowest["step"] if lowest else None,
        },
        tables={"steps": rows},
        curves={
            "capacity": {
                "x": [step * step_h for step in range(len(rows))],
                "lines": {
                    name: [row[f"{name}_mw"] for row in rows] for name in ("exchange", "capacity")
                },
            }
        },
        notes=notes,
    )


__all__ = ["run"]
