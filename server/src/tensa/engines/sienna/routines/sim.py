"""A day of operation in two stages: an hourly commitment, then a dispatch held to it."""

from __future__ import annotations

import math
from typing import Any

from tensa.core.errors import ElementValidationError
from tensa.engines.routines import Answer
from tensa.engines.sienna.operations import (
    attempt,
    check_case,
    every_unit,
    pieces_note,
    running_case,
    said,
)
from tensa.engines.sienna.sim import PROFILE_STEPS, SimResult, SimStageResult
from tensa.engines.sienna.unmet import unmet


def _stage(result: SimResult, name: str) -> SimStageResult:
    return next(stage for stage in result.stages if stage.name == name)


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Simulate the day. Sienna builds both stages on a copy of the session's System."""
    profile = [float(value) for value in options["load_profile"]]
    network_model = str(options["network_model"])
    if len(profile) != PROFILE_STEPS:
        raise ElementValidationError(
            f"load_profile must hold {PROFILE_STEPS} values, one for each 15 minutes of the "
            f"day, got {len(profile)}"
        )
    if not any(profile):
        raise ElementValidationError("load_profile is all zero; the day has no load to serve")
    document = running_case(state)
    pieces = int(options["cost_pieces"])
    notes = check_case(document, network_model, commits=True) + pieces_note(document, pieces)
    network = {
        "copper_plate": "without a network",
        "dc": "on the DC network",
        "ptdf": "with the branch flows from distribution factors (PTDF)",
    }[network_model]
    method = (
        "PowerSimulations commits the units for the day hour by hour, then dispatches every 15 "
        f"minutes the units that are on, both {network} and solved by HiGHS."
    )
    result, why_not = attempt(
        lambda: state.run_sim(
            load_profile=profile,
            network_model=network_model,
            cost_pieces=pieces,
            units_before=options["units_before"],
        )
    )
    if result is None:
        return Answer(
            method=method,
            converged=False,
            status=f"no operation of the day keeps the limits of the case ({why_not})",
            notes=notes,
        )
    day_ahead, real_time = _stage(result, "DA"), _stage(result, "RT")
    names = {key: name for name, key in result.keys["generator"].items()}
    every_unit(document, [k for k, name in names.items() if name in real_time.dispatch])
    rows: list[dict[str, Any]] = []
    lines: dict[str, list[float]] = {}
    for record in document.generators:
        name = names[record.key] if record.in_service else None
        on = [0.0] * day_ahead.steps if name is None else day_ahead.commitment[name].values
        power = [0.0] * day_ahead.steps if name is None else day_ahead.dispatch[name].values
        rows.extend(
            {"key": record.key, "hour": hour, "on": on[hour] > 0.5, "p_mw": power[hour]}
            for hour in range(day_ahead.steps)
        )
        if name is not None:
            lines[record.key] = real_time.dispatch[name].values
    notes += [
        "The day-ahead load of an hour is the mean of its four quarters.",
        "The day-ahead cost has the starts, the stops and the constant term of the cost curves; the "
        "real-time cost is that of the energy alone.",
        *said(result.notes),
    ]
    hours = real_time.resolution_minutes / 60.0
    buses = {bus.number: bus.key for bus in document.buses}
    planned = [row for row in result.slacks if row.get("stage") == "DA"]
    notes += [f"In the day-ahead plan, {text}" for text in unmet(planned, 1.0, buses)[2]]
    short, over = (
        math.fsum(
            row["value"]
            for row in result.slacks
            if row.get("stage") != "DA" and way in str(row["variable"])
        )
        * hours
        for way in ("BalanceSlackUp", "BalanceSlackDown")
    )
    if short or over:
        notes.append(
            f"In real time {short:.4g} MWh of load are not served and {over:.4g} MWh are generated "
            "beyond the load: a quarter-hour asks for more than the units that are on give, or "
            "for less than they can go down to, and they were chosen for the mean of the hour. "
            "The real-time cost does not have these in it."
        )
    return Answer(
        method=method,
        status="solved",
        summary={
            "day_ahead_cost_usd": day_ahead.objective,
            "real_time_cost_usd": real_time.objective,
            "unserved_mwh": short,
        },
        tables={"commitment": rows},
        curves={"real_time": {"x": [k * hours for k in range(real_time.steps)], "lines": lines}},
        notes=notes,
    )
