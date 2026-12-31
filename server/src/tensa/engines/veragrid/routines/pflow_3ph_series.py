"""The power flow of each phase at every step of a load profile."""

from __future__ import annotations

import math
from typing import Any

from tensa.engines.phase_shares import most_unbalanced
from tensa.engines.routines import Answer
from tensa.engines.veragrid.repeated import profile_scale
from tensa.engines.veragrid.three_phase import (
    NOTES,
    Phases,
    phase_shares,
    prepare,
    set_loads,
    solve,
)
from tensa.engines.zero_sequence import open_sequences

_METHOD = (
    "VeraGrid's Newton power flow of the network in phases at each step, with every load from "
    "phase to earth and the machines behind their negative and zero-sequence impedances."
)
_UNSOLVED = {
    "solved": False,
    "loss_mw": None,
    "v_min_pu": None,
    "v_min_key": None,
    "max_unbalance_pct": None,
    "max_unbalance_key": None,
}


def _row(phases: Phases, unbalance: dict[str, float | None]) -> dict[str, Any]:
    lowest = min(
        (min(abs(value) for value in voltages), key)
        for key, voltages in phases.buses.items()
        if voltages is not None
    )
    highest = most_unbalanced(unbalance)
    return {
        "solved": True,
        "loss_mw": phases.loss_mw,
        "v_min_pu": lowest[0],
        "v_min_key": lowest[1],
        "max_unbalance_pct": highest[0],
        "max_unbalance_key": highest[1],
    }


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Scale the loads and the schedule by the profile, and split the listed loads each time."""
    _exchange, document, _grid, held_keys = state.require()
    shares = phase_shares(options["load_shares"], held_keys)
    grid, keys = state.fresh_grid()
    companions = prepare(grid, keys, document, options)
    scale = profile_scale(keys, document)
    step_h = float(options["step_min"]) / 60.0
    rows: list[dict[str, Any]] = []
    lines: dict[str, list[float | None]] = {key: [] for key in keys.buses}
    reasons: list[str] = []
    for step, factor in enumerate(options["load_profile"]):
        scale(float(factor))
        set_loads(keys, shares)
        phases = solve(grid, keys, companions)
        if isinstance(phases, str):
            reasons.append(f"Step {step}: {phases}.")
            unbalance: dict[str, float | None] = dict.fromkeys(lines)
            rows.append({"step": step, **_UNSOLVED})
        else:
            unbalance = phases.unbalance_pct()
            rows.append({"step": step, **_row(phases, unbalance)})
        for key, line in lines.items():
            line.append(unbalance[key])

    solved = [row for row in rows if row["solved"]]
    more = [f"{len(reasons) - 5} more steps have no solution."] if len(reasons) > 5 else []
    return Answer(
        method=_METHOD,
        converged=bool(solved),
        status=(
            "solved" if len(solved) == len(rows) else f"{len(solved)} of {len(rows)} steps solved"
        ),
        summary={
            "not_solved": len(rows) - len(solved),
            "max_unbalance_pct": max((row["max_unbalance_pct"] for row in solved), default=None),
            "energy_loss_mwh": (
                math.fsum(row["loss_mw"] for row in solved) * step_h if solved else None
            ),
        },
        tables={"steps": rows},
        curves={
            "unbalance": {"x": [step * step_h for step in range(len(rows))], "lines": lines}
        },
        notes=[
            *state.notes,
            *NOTES,
            *open_sequences(document),
            "The loads and the units with an output follow the profile, and the units at the "
            "reference bus meet the difference.",
            *reasons[:5],
            *more,
        ],
    )


__all__ = ["run"]
