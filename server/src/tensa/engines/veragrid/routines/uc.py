"""Which units run at each step of a load profile, by VeraGrid's unit commitment."""

from __future__ import annotations

import math
from typing import Any

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import CaseDocument, GeneratorRecord
from tensa.engines.costs import running_before
from tensa.engines.routines import Answer
from tensa.engines.unserved import where_and_when
from tensa.engines.veragrid.cost_pieces import pieces_note
from tensa.engines.veragrid.dispatch_series import (
    Series,
    cost_usd_h,
    note_missing,
    priced_units,
    ramps,
    solve_series,
)

# In MW, what is left to the rounding of the solver.
_SLACK_MW = 1.0e-6


def _notes(
    document: CaseDocument, units: dict[str, GeneratorRecord], step_h: float, pieces: int
) -> list[str]:
    """What the case leaves out, and what the engine makes of the limits it has."""

    def op(record: GeneratorRecord) -> Any:
        return record.op

    notes = note_missing(
        units,
        {
            "minimum up time": lambda record: op(record).min_up_h is not None,
            "minimum down time": lambda record: op(record).min_down_h is not None,
            "ramp-up limit": lambda record: ramps(record)[0] is not None,
            "ramp-down limit": lambda record: ramps(record)[1] is not None,
        },
    )
    if any(op(record).min_up_h or op(record).min_down_h for record in units.values()):
        notes.append(
            "The case does not say how long a unit has been on or off, so a minimum time counts "
            "from the first change within the profile."
        )
    unpriced = [key for key, record in units.items() if op(record).cost.startup_usd is None]
    if unpriced:
        notes.append(f"{len(unpriced)} units have no start-up cost in the case, so a start is free.")
    held = [
        key
        for key, record in units.items()
        if any(
            limit is not None and limit * step_h < min(op(record).p_min_mw, op(record).p_max_mw)
            for limit in ramps(record)
        )
    ]
    if held:
        named = ", ".join(held[:5]) + (", ..." if len(held) > 5 else "")
        notes.append(
            "The engine holds the step from nothing to the least output to the ramp limit too, and "
            f"back, so these units cannot start or stop within a step of {step_h:g} h: {named}."
        )
    elif any(any(ramps(record)) for record in units.values()):
        notes.append(
            "A unit that starts can reach one step of its ramp within the step, counted from zero."
        )
    if any(op(record).cost.coefficients and len(op(record).cost.coefficients) == 3
           and op(record).cost.coefficients[0] for record in units.values()):
        notes.append(pieces_note(pieces))
    return notes


def _cost(units: dict[str, GeneratorRecord], series: Series, step_h: float) -> float:
    """Energy, running and start and stop costs over the profile, by the case's own numbers."""
    parts: list[float] = []
    for key, record in units.items():
        assert record.op is not None and record.op.cost is not None
        before = running_before(record)
        for on, power in zip(series.on[key], series.dispatch[key], strict=True):
            if on:
                parts.append(cost_usd_h(record, power) * step_h)
            if on and not before:
                parts.append(record.op.cost.startup_usd or 0.0)
            elif before and not on:
                parts.append(record.op.cost.shutdown_usd or 0.0)
            before = on
    return math.fsum(parts)


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Commit the units of the case over the profile, all steps as one problem."""
    copper_plate = options["network_model"] == "copper_plate"
    if options["losses"] and copper_plate:
        raise ElementValidationError("losses needs network_model dc: a copper plate has no branches")
    grid, keys = state.fresh_grid(for_opf=True, for_dc=True)
    document = state.require()[1]
    units = priced_units(document, keys, "a unit commitment")
    if options["units_before"] == "all_off":
        for key, record in units.items():
            assert record.op is not None
            off = record.op.model_copy(update={"initial_status": "off"})
            units[key] = record.model_copy(update={"op": off})
    profile = [float(value) for value in options["load_profile"]]
    step_h = float(options["step_min"]) / 60.0
    series = solve_series(
        grid,
        keys,
        document,
        units,
        profile,
        step_h,
        commitment=True,
        pieces=options["cost_pieces"],
        copper_plate=copper_plate,
        reserve_pct=float(options["reserve_pct"]),
        losses=bool(options["losses"]),
        unserved_usd_mwh=options["unserved_usd_mwh"],
    )
    method = (
        "VeraGrid commits and dispatches the units over all steps as one mixed-integer problem, "
        + ("with the network as one node" if copper_plate else "on a DC network held to its ratings")
        + ", which HiGHS solves to within 0.01 % of the least."
    )
    notes = [*state.notes, *_notes(document, units, step_h, options["cost_pieces"])]
    if series is None:
        return Answer(
            method,
            converged=False,
            status="no commitment meets the limits of the units at every step",
            notes=notes,
        )
    unserved, lacks = where_and_when(
        [(bus, step * step_h, mw) for bus, step, mw in series.unserved if series.unserved_mw[step] > _SLACK_MW],
        step_h,
    )
    if unserved:
        price = max(float(load.Cost) for load in keys.loads.values())
        notes.append(
            f"{unserved:.4g} MWh of load are not served{lacks}, at {price:g} $/MWh: to serve them is "
            "impossible or dearer. The cost does not have them in it."
        )
    worst = max(series.overload_mw, default=0.0)
    if worst > _SLACK_MW:
        notes.append(f"A branch is over its rating by {worst:.4g} MW: the limits leave no other way.")
    order = [record.key for record in document.generators]
    return Answer(
        method,
        summary={"cost_usd": _cost(units, series, step_h), "unserved_mwh": unserved},
        tables={
            "units": [
                {
                    "key": key,
                    "step": step,
                    "on": series.on[key][step],
                    "p_mw": series.dispatch[key][step],
                }
                for key in order
                for step in range(len(profile))
            ]
        },
        curves={
            "dispatch": {
                "x": [step * step_h for step in range(len(profile))],
                "lines": {key: series.dispatch[key] for key in order},
            }
        },
        notes=notes,
    )


__all__ = ["run"]
