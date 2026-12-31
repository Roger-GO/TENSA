"""The cheapest dispatch at every step of a load profile, by VeraGrid's optimal power flow."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import CaseDocument, GeneratorRecord
from tensa.engines.loading import loading_pct
from tensa.engines.routines import Answer
from tensa.engines.veragrid.cost_pieces import pieces_note
from tensa.engines.veragrid.dispatch_series import (
    cost_usd_h,
    note_missing,
    priced_units,
    ramps,
    solve_series,
)
from tensa.engines.veragrid.keymap import KeyMap
from tensa.engines.veragrid.static import _positions, _rate, run_opf

# In MW, what is left to the rounding of the solver.
_SLACK_MW = 1.0e-3

_Step = dict[str, Any]


def _highest(loadings: dict[str, float | None]) -> tuple[float | None, str | None]:
    return max(
        ((value, key) for key, value in loadings.items() if value is not None),
        default=(None, None),
    )


def _one_by_one(
    grid: Any,
    keys: KeyMap,
    document: CaseDocument,
    profile: list[float],
    options: dict[str, Any],
    notes: list[str],
) -> list[_Step | None]:
    """An optimal power flow for each step; None where there is no solution."""
    loads = {key: (float(load.P), float(load.Q)) for key, load in keys.loads.items()}
    steps: list[_Step | None] = []
    for place, factor in enumerate(profile):
        for key, (p_mw, q_mvar) in loads.items():
            keys.loads[key].P, keys.loads[key].Q = p_mw * factor, q_mvar * factor
        try:
            with np.errstate(all="ignore"):
                found = run_opf(
                    grid,
                    keys,
                    document,
                    network_model=options["network_model"],
                    v_min_pu=options["v_min_pu"],
                    v_max_pu=options["v_max_pu"],
                    cost_pieces=options["cost_pieces"],
                    losses=options["losses"],
                    tolerance=options["tolerance"],
                    max_iterations=options["max_iterations"],
                )
        except (ValueError, ArithmeticError, RuntimeError):
            # What the solver of the AC equations ends in where they have no solution.
            steps.append(None)
            continue
        for note in found["notes"]:
            # What a limit did not allow belongs to its step, the rest to the study.
            notes.append(f"Step {place}: {note}" if "the limits leave no other way" in note else note)
        if not found["converged"]:
            steps.append(None)
            continue
        value, key_at = _highest({row["key"]: row["loading_pct"] for row in found["branches"]})
        steps.append(
            {
                "cost_usd_h": found["objective_usd_h"],
                "max_loading_pct": value,
                "max_loading_key": key_at,
                "dispatch": {row["key"]: row["p_mw"] for row in found["generators"]},
                "price": {row["key"]: row["price_usd_mwh"] for row in found["buses"]},
            }
        )
    return steps


def _all_at_once(
    grid: Any,
    keys: KeyMap,
    document: CaseDocument,
    units: dict[str, GeneratorRecord],
    profile: list[float],
    step_h: float,
    losses: bool,
    pieces: int,
    notes: list[str],
) -> list[_Step | None]:
    """One problem for the whole profile, which the ramp limits of the units tie together."""
    notes.extend(
        note_missing(
            units,
            {
                "ramp-up limit": lambda record: ramps(record)[0] is not None,
                "ramp-down limit": lambda record: ramps(record)[1] is not None,
            },
        )
    )
    notes.append(
        "The units go to the first step from the output the case has, within their ramp limits. "
        "The steps are one problem, so either all of them are solved or none."
    )
    if any(
        len(coefficients) == 3 and coefficients[0]
        for record in units.values()
        if record.op is not None and record.op.cost is not None
        for coefficients in [record.op.cost.coefficients or []]
    ):
        notes.append(pieces_note(pieces))
    series = solve_series(
        grid,
        keys,
        document,
        units,
        profile,
        step_h,
        commitment=False,
        pieces=pieces,
        ramp_limits=True,
        losses=losses,
    )
    if series is None:
        return [None] * len(profile)
    branches = grid.get_branches()
    branch_keys = _positions(branches, keys.branches)
    bus_keys = _positions(grid.buses, keys.buses)
    steps: list[_Step | None] = []
    for place in range(len(profile)):
        if series.unserved_mw[place] > _SLACK_MW:
            notes.append(
                f"Step {place}: {series.unserved_mw[place]:.4g} MW of load is not served: the "
                "limits leave no other way."
            )
        if series.overload_mw[place] > _SLACK_MW:
            notes.append(
                f"Step {place}: a branch is over its rating by {series.overload_mw[place]:.4g} "
                "MW: the limits leave no other way."
            )
        value, key_at = _highest(
            {
                key: loading_pct(_rate(branch), float(a), None, float(b), None)
                for key, branch, a, b in zip(
                    branch_keys, branches, series.s_from[place], series.s_to[place], strict=True
                )
            }
        )
        dispatch = {key: line[place] for key, line in series.dispatch.items()}
        steps.append(
            {
                "cost_usd_h": math.fsum(
                    cost_usd_h(record, dispatch[key]) for key, record in units.items()
                ),
                "max_loading_pct": value,
                "max_loading_key": key_at,
                "dispatch": dispatch,
                "price": dict(zip(bus_keys, series.prices[place].tolist(), strict=True)),
            }
        )
    return steps


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Scale the loads by the profile and dispatch every unit in service at each step."""
    dc = options["network_model"] == "dc"
    if options["ramps"] and not dc:
        raise ElementValidationError(
            "ramps needs network_model dc: VeraGrid solves the steps of its AC optimal power flow "
            "one by one"
        )
    if options["losses"] and not dc:
        raise ElementValidationError("losses needs network_model dc: the AC equations have them already")
    grid, keys = state.fresh_grid(for_opf=True, for_dc=dc)
    document = state.require()[1]
    units = priced_units(document, keys, "an optimal power flow")
    profile = [float(value) for value in options["load_profile"]]
    step_h = float(options["step_min"]) / 60.0
    whole = math.fsum(
        float(load.P) for load in keys.loads.values() if load.active and load.bus.active
    )
    notes: list[str] = list(state.notes)
    if options["ramps"]:
        steps = _all_at_once(
            grid, keys, document, units, profile, step_h, options["losses"], options["cost_pieces"], notes
        )
    else:
        steps = _one_by_one(grid, keys, document, profile, options, notes)
    if dc and (options["v_min_pu"] is not None or options["v_max_pu"] is not None):
        notes.append("The DC equations have no voltages, so the voltage limits have no effect.")

    not_solved = sum(step is None for step in steps)
    lines = {
        name: {
            key: [None if step is None else step[name][key] for step in steps] for key in order
        }
        for name, order in (
            ("dispatch", list(units)),
            ("price", [bus.key for bus in document.buses if keys.buses[bus.key].active]),
        )
    }
    axis = [place * step_h for place in range(len(steps))]
    nothing = {"cost_usd_h": None, "max_loading_pct": None, "max_loading_key": None}
    return Answer(
        method=(
            "VeraGrid finds the cheapest output of the units in service, all running, with its "
            + (
                "DC optimal power flow"
                if dc
                else "AC optimal power flow, an interior point method"
            )
            + (
                " over all steps at once, held to the ramp limits."
                if options["ramps"]
                else ", one for each step."
            )
        ),
        converged=not_solved < len(steps),
        status=(
            "solved" if not not_solved else f"{len(steps) - not_solved} of {len(steps)} steps solved"
        ),
        summary={
            "cost_usd": (
                math.fsum(step["cost_usd_h"] for step in steps if step is not None) * step_h
                if not_solved < len(steps)
                else None
            ),
            "not_solved": not_solved,
        },
        tables={
            "steps": [
                {
                    "step": place,
                    "solved": step is not None,
                    "load_mw": whole * profile[place],
                    **{name: (step or nothing)[name] for name in nothing},
                }
                for place, step in enumerate(steps)
            ]
        },
        curves={name: {"x": axis, "lines": found} for name, found in lines.items()},
        notes=list(dict.fromkeys(notes)),
    )


__all__ = ["run"]
