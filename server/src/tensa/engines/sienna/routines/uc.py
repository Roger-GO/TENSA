"""Unit commitment through Sienna's own PowerSimulations study."""

from __future__ import annotations

import math
from typing import Any

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import CaseDocument
from tensa.engines.routines import Answer


def _case_document(state: Any) -> CaseDocument:
    """Read the loaded case through the state's own document builder."""
    from tensa.engines.sienna.case_doc import build_case_document

    return build_case_document(*state.case_document_parts())


def _check_units(document: CaseDocument) -> list[str]:
    """Refuse units the study cannot price, and note data that impose no constraint."""
    notes: list[str] = []
    in_service = 0
    for generator in document.generators:
        if not generator.in_service:
            continue
        in_service += 1
        op = generator.op
        if op is None or op.cost is None:
            raise ElementValidationError(
                f"generator {generator.key} is in service but has no cost curve; "
                "unit commitment cannot price its output"
            )
        if op.p_min_mw is None or op.p_max_mw is None:
            raise ElementValidationError(
                f"generator {generator.key} is in service without both active-power limits; "
                "unit commitment cannot commit it safely"
            )
        for field, value in op.model_dump().items():
            if value is None and field not in {"cost", "p_min_mw", "p_max_mw"}:
                notes.append(
                    f"{generator.key} has no {field.replace('_', ' ')} in its op block; "
                    "it is not a constraint"
                )
    if in_service == 0:
        raise ElementValidationError("unit commitment needs a generator in service")
    return notes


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
    document = _case_document(state)
    notes = _check_units(document)
    profile, horizon_h, resolution_min, network_model = _request(options)
    result = state.run_uc(
        network_model=network_model,
        horizon_h=horizon_h,
        resolution_min=resolution_min,
        series=profile,
        overrides=None,
    )
    method = (
        "Sienna uses PowerSimulations with HiGHS for a mixed-integer unit commitment "
        "on the case's costs and limits, with a copper-plate or DC network as requested."
    )
    notes.extend(str(note) for note in result.notes)
    status = str(result.status)
    if status.lower() not in {"optimal", "solved"}:
        return Answer(
            method=method,
            converged=False,
            status=f"unit commitment found no solution: {status}",
            notes=notes,
        )

    steps = len(profile)
    step_h = resolution_min / 60.0
    by_key = {key: name for name, key in result.keys.get("generator", {}).items()}
    by_address = {
        (generator.bus, generator.id): name for name, generator in result.generators.items()
    }
    rows: list[dict[str, Any]] = []
    lines: dict[str, list[float]] = {}
    for record in document.generators:
        if not record.in_service:
            rows.extend(
                {"key": record.key, "step": step + 1, "on": False, "p_mw": 0.0}
                for step in range(steps)
            )
            lines[record.key] = [0.0] * steps
            continue
        name = by_key.get(record.key) or by_address.get((record.bus, record.id))
        if name is None:
            notes.append(f"Sienna returned no commitment series for {record.key}")
            continue
        generator = result.generators[name]
        rows.extend(
            {
                "key": record.key,
                "step": step + 1,
                "on": bool(generator.on[step]),
                "p_mw": float(generator.p_mw[step]),
            }
            for step in range(steps)
        )
        lines[record.key] = [float(value) for value in generator.p_mw]

    unserved_mwh = 0.0
    for step in range(steps):
        generated = sum(float(generator.p_mw[step]) for generator in result.generators.values())
        unserved_mwh += max(float(result.total_load_mw[step]) - generated, 0.0) * step_h
    if unserved_mwh > 0.0:
        notes.append(f"The solution leaves {unserved_mwh:g} MWh of load unserved")
    return Answer(
        method=method,
        status=status,
        summary={"cost_usd": float(result.cost.total), "unserved_mwh": unserved_mwh},
        tables={"units": rows},
        curves={"dispatch": {"x": [step * step_h for step in range(steps)], "lines": lines}},
        notes=notes,
    )
