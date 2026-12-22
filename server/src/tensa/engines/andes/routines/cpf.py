"""Continuation power flow through the ANDES wrapper."""

from __future__ import annotations

from typing import Any

from tensa.core.errors import (
    CpfDivergedError,
    CpfPrerequisiteError,
    CpfRequestError,
    ElementValidationError,
)
from tensa.engines.routines import Answer


def _base_load_mw(ss: Any) -> float:
    """The in-service active load of the base case, in MW."""
    loads = ss.PQ
    count = int(loads.n)
    powers = list(getattr(loads.p0, "v", []))
    status = getattr(loads, "ue", None)
    if status is None:
        status = loads.u
    online = list(getattr(status, "v", []))
    mva = float(getattr(ss.config, "mva", 100.0))
    return sum(
        float(power) * mva
        for power, enabled in zip(powers, online, strict=False)
        if float(enabled) > 0.5
    ) if len(powers) == count and len(online) == count else 0.0


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Trace the upper PV curve and report its nose and bus voltages."""
    ss = state._require_loaded()  # noqa: SLF001 - the wrapper's loaded System
    if not bool(getattr(ss.PFlow, "converged", False)):
        pflow = state.run_pflow()
        if not pflow.converged:
            return Answer(
                method="ANDES continuation power flow with a tangent predictor and Newton corrector.",
                converged=False,
                status="The base power flow did not converge.",
            )

    # The wrapper's built-in directions count lambda in units of the base case,
    # which is exactly the study's loading factor L.
    direction = "load" if options["direction"] == "load_and_generation" else "load-only"
    enforce = bool(options["enforce_q_limits"])
    try:
        result = state.run_cpf(
            direction=direction,
            enforce_q_limits=enforce,
            stop_at="nose",
        )
    except (CpfRequestError, CpfPrerequisiteError) as exc:
        raise ElementValidationError(str(exc)) from exc
    except CpfDivergedError as exc:
        return Answer(
            method="ANDES continuation power flow with a tangent predictor and Newton corrector.",
            converged=False,
            status=str(exc),
        )

    lambdas = list(result.lambdas)
    nose = int(result.nose_idx)
    end = nose + 1 if nose >= 0 else len(lambdas)
    loading = lambdas[:end]
    if not loading:
        return Answer(
            method="ANDES continuation power flow with a tangent predictor and Newton corrector.",
            converged=False,
            status=result.done_msg or "The continuation found no solved point beyond the base case.",
        )

    book = state.keys()
    result_keys = getattr(result, "keys", {}).get("bus", {})
    lines: dict[str, list[float]] = {}
    rows: list[dict[str, Any]] = []
    for idx, voltages in result.voltages_per_bus.items():
        key = result_keys.get(str(idx)) or book.key_of("Bus", idx)
        if key is None or not voltages:
            continue
        values = list(voltages[:end])
        if len(values) != len(loading):
            continue
        lines[key] = values
        rows.append({"key": key, "v_pu": values[-1], "v_base_pu": values[0]})

    max_loading = max(loading)
    nose_found = nose >= 0 and not bool(result.truncated)
    notes: list[str] = []
    if enforce:
        notes.append("A generator held at a reactive limit stays held for the rest of the curve.")
    if not nose_found:
        notes.append("The continuation ended before finding a nose; the solved upper-curve points are shown.")
    return Answer(
        method=(
            "ANDES follows the power-flow equations with a tangent predictor and Newton corrector, "
            "with the slack generator supplying the increase not met by scaled PV generators and losses."
        ),
        status=result.done_msg or ("solved" if nose_found else "continuation ended before the nose"),
        summary={
            "max_loading": max_loading,
            "nose_found": nose_found,
            "load_margin_mw": max_loading * _base_load_mw(ss),
        },
        tables={"buses": rows},
        curves={"voltage": {"x": loading, "lines": lines}},
        notes=notes,
    )
