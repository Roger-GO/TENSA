"""Power flow at every step of a load profile, solved by VeraGrid."""

from __future__ import annotations

import math
from typing import Any

from tensa.core.errors import ElementValidationError
from tensa.engines.routines import Answer
from tensa.engines.veragrid.repeated import RepeatedPowerFlow

_UNSOLVED = {
    "loss_mw": None,
    "v_min_pu": None,
    "v_min_key": None,
    "max_loading_pct": None,
    "max_loading_key": None,
}


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Scale the case's loads and solve one AC power flow for every value of the profile."""
    _exchange, document, _held_grid, _held_keys = state.require()
    grid, keys = state.fresh_grid()
    network = RepeatedPowerFlow(grid, keys, document)
    profile = [float(value) for value in options["load_profile"]]
    step_h = float(options["step_min"]) / 60.0

    rows: list[dict[str, Any]] = []
    voltage: list[list[float | None]] = []
    flow: list[list[float | None]] = []
    for step, factor in enumerate(profile):
        network.scale(factor, generation_follows=bool(options["generation_follows"]))
        solved = network.solve()
        row = {"step": step, "solved": solved is not None, "load_mw": network.load_mw(solved)}
        if solved is None:
            rows.append({**row, **_UNSOLVED})
            voltage.append([None] * len(network.bus_keys))
            flow.append([None] * len(network.branch_keys))
            continue
        voltage.append(network.voltages(solved))
        flow.append(solved.s_from.real.tolist())
        lowest = min(
            ((v, key) for v, key in zip(voltage[-1], network.bus_keys, strict=True) if v),
            default=(None, None),
        )
        highest = max(
            (
                (loading, key)
                for loading, key in zip(network.loadings(solved), network.branch_keys, strict=True)
                if loading is not None
            ),
            default=(None, None),
        )
        if lowest[0] is None:
            raise ElementValidationError(
                "VeraGrid's power flow over time needs a generator in service that holds a voltage"
            )
        rows.append(
            {
                **row,
                "loss_mw": float((solved.s_from + solved.s_to).real.sum()),
                "v_min_pu": lowest[0],
                "v_min_key": lowest[1],
                "max_loading_pct": highest[0],
                "max_loading_key": highest[1],
            }
        )

    not_solved = sum(not row["solved"] for row in rows)
    axis = [step * step_h for step in range(len(profile))]
    return Answer(
        method=(
            "VeraGrid solves an AC Newton power flow at each profile step from a flat start; "
            "the reference bus of each island takes the balance."
        ),
        converged=not_solved < len(rows),
        status=(
            "solved" if not not_solved else f"{len(rows) - not_solved} of {len(rows)} steps solved"
        ),
        summary={
            "steps": len(rows),
            "not_solved": not_solved,
            "energy_loss_mwh": (
                math.fsum(row["loss_mw"] or 0.0 for row in rows) * step_h
                if not_solved < len(rows)
                else None
            ),
        },
        tables={"steps": rows},
        curves={
            "voltage": {
                "x": axis,
                "lines": {
                    key: list(line)
                    for key, line in zip(
                        network.bus_keys, zip(*voltage, strict=True), strict=True
                    )
                },
            },
            "flow": {
                "x": axis,
                "lines": {
                    key: list(line)
                    for key, line in zip(
                        network.branch_keys, zip(*flow, strict=True), strict=True
                    )
                },
            },
        },
        notes=[*state.notes, *network.notes()],
    )
