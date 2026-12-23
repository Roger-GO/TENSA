"""The most one area can send to another at each step of a load profile.

VeraGrid's driver over time has the faults of the one it has for a single state, which
``optimal_transfer_capacity`` names. Here each step is what that study answers for the loads and
outputs of the step; one step does not bind the next.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from tensa.engines.routines import Answer
from tensa.engines.veragrid.repeated import at_steps, profile_scale
from tensa.engines.veragrid.routines.optimal_transfer_capacity import (
    METHOD,
    Outages,
    Transfer,
    find_areas,
    highest_exchange,
    limiting_branch,
)
from tensa.engines.veragrid.static import _positions

# How many different notes on steps are given.
_MOST_NOTES = 10


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Scale the loads and the schedule by the profile and move generation at every step."""
    _exchange, document, _grid, _keys = state.require()
    transfer = Transfer(state, *find_areas(document, options))
    outages = Outages(transfer) if options["consider_contingencies"] else None
    notes = [
        *transfer.notes,
        "The loads and the units with an output follow the profile, and the units at the "
        "reference bus meet the difference. From there generation is moved, at every step by "
        "itself: how fast a unit can change is not looked at.",
    ]
    scale = profile_scale(transfer.keys, document)
    step_h = float(options["step_min"]) / 60.0
    names = _positions(transfer.grid.get_generators(), transfer.keys.generators)
    lines: dict[str, list[float | None]] = {key: [] for key in names}
    rows: list[dict[str, Any]] = []
    said: dict[str, list[int]] = {}
    for step, factor in enumerate(options["load_profile"]):
        scale(float(factor))
        transfer.notes.clear()
        transfer.begin()
        result, status = highest_exchange(transfer, outages)
        row: dict[str, Any] = {
            "step": step, "solved": result is not None, "exchange_mw": None, "limiting_key": None,
        }
        rows.append(row)
        if result is None:
            transfer.notes.append(f"No answer, because {status}.")
            for line in lines.values():
                line.append(None)
        else:
            flows = np.real(np.asarray(result.Sf))
            row["exchange_mw"] = transfer.exchange(flows)
            row["limiting_key"] = limiting_branch(transfer, outages, flows)
            for key, output in zip(names, np.asarray(result.generator_power), strict=True):
                lines[key].append(float(output))
        for note in transfer.notes:
            said.setdefault(note, []).append(step)

    for note, steps in list(said.items())[:_MOST_NOTES]:
        where = at_steps(steps)
        notes.append(f"{where[0].upper()}{where[1:]}: {note}")
    if len(said) > _MOST_NOTES:
        notes.append(f"{len(said) - _MOST_NOTES} more notes on single steps are left out.")
    solved = [row for row in rows if row["solved"]]
    lowest = min(solved, key=lambda row: float(row["exchange_mw"]), default=None)
    return Answer(
        method=METHOD,
        converged=bool(solved),
        status=(
            "solved" if len(solved) == len(rows) else f"{len(solved)} of {len(rows)} steps solved"
        ),
        summary={
            "lowest_mw": lowest["exchange_mw"] if lowest else None,
            "lowest_step": lowest["step"] if lowest else None,
            "not_solved": len(rows) - len(solved),
        },
        tables={"steps": rows},
        curves={"dispatch": {"x": [step * step_h for step in range(len(rows))], "lines": lines}},
        notes=notes,
    )


__all__ = ["run"]
