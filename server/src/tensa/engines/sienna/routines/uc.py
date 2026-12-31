"""Unit commitment through Sienna's own PowerSimulations study."""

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


def _request(options: dict[str, Any]) -> tuple[list[float], int, int, str]:
    """Translate the profile into the whole-hour horizon Sienna accepts."""
    profile = [float(value) for value in options["load_profile"]]
    if any(value <= 0.0 for value in profile):
        raise ElementValidationError(
            "load_profile factors must be above 0; Sienna's unit commitment "
            "cannot take a zero factor"
        )
    step_min = float(options["step_min"])
    if not step_min.is_integer() or int(step_min) not in (15, 30, 60):
        raise ElementValidationError(
            f"step_min must be 15, 30 or 60 for Sienna's unit commitment, got {step_min:g}"
        )
    duration_h = len(profile) * step_min / 60.0
    horizon_h = round(duration_h)
    if (
        not math.isclose(duration_h, horizon_h, rel_tol=0.0, abs_tol=1e-9)
        or not 1 <= horizon_h <= 168
    ):
        raise ElementValidationError(
            "load_profile and step_min must make a whole-hour horizon from 1 to 168 hours; "
            f"they make {duration_h:g} hours"
        )
    return profile, horizon_h, int(step_min), str(options["network_model"])


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Commit the case's units over the requested load profile."""
    profile, horizon_h, resolution_min, network_model = _request(options)
    document = running_case(state)
    pieces = int(options["cost_pieces"])
    notes = check_case(document, network_model, commits=True) + pieces_note(document, pieces)
    result, why_not = attempt(
        lambda: state.run_uc(
            network_model=network_model,
            horizon_h=horizon_h,
            resolution_min=resolution_min,
            series=profile,
            cost_pieces=pieces,
            units_before=options["units_before"],
        )
    )
    method = (
        "PowerSimulations' unit commitment, a mixed-integer linear program that HiGHS solves, "
        + ("without a network." if network_model == "copper_plate" else "on the DC network.")
    )
    if result is None:
        return Answer(
            method=method,
            converged=False,
            status=f"no commitment keeps the limits of the case ({why_not})",
            notes=notes,
        )
    if any(unit.in_service and unit.op and unit.op.ramp_up_mw_per_min for unit in document.generators):
        notes.append(
            "A unit that starts can reach its least output and one step of its ramp above it "
            "within the step."
        )
    notes.extend(said(result.notes))
    steps = len(profile)
    step_h = resolution_min / 60.0
    units = {result.keys["generator"].get(name): unit for name, unit in result.generators.items()}
    every_unit(document, units)
    rows: list[dict[str, Any]] = []
    lines: dict[str, list[float]] = {}
    for record in document.generators:
        unit = units[record.key] if record.in_service else None
        on = [False] * steps if unit is None else unit.on
        power = [0.0] * steps if unit is None else unit.p_mw
        rows.extend(
            {"key": record.key, "step": step, "on": on[step], "p_mw": power[step]}
            for step in range(steps)
        )
        if unit is not None:
            lines[record.key] = power

    unserved_mwh = sum(
        max(load + result.total_shunt_mw - sum(line[step] for line in lines.values()), 0.0) * step_h
        for step, load in enumerate(result.total_load_mw)
    )
    if unserved_mwh < 1e-6 * step_h * max(1.0, *result.total_load_mw):
        unserved_mwh = 0.0  # the solver's tolerance
    return Answer(
        method=method,
        status="solved",
        summary={"cost_usd": result.cost.total, "unserved_mwh": unserved_mwh},
        tables={"units": rows},
        curves={"dispatch": {"x": [step * step_h for step in range(steps)], "lines": lines}},
        notes=notes,
    )
