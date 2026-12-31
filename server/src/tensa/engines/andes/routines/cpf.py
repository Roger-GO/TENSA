"""Continuation power flow through the ANDES wrapper."""

from __future__ import annotations

from typing import Any

from tensa.core.errors import (
    CpfDivergedError,
    CpfPrerequisiteError,
    CpfRequestError,
    ElementValidationError,
)
from tensa.engines.routines import NOSE_NOTE, Answer

# The largest continuation step. ANDES's own of 0.5 can pass over the nose of a small network by
# 1 % of the loading; with this one the nose is within 0.05 % of where Newton's method last
# finds a solution, and a network of 300 buses takes two seconds.
_STEP_MAX = 0.1
# The points that a run may take to get to the nose with such steps.
_MOST_STEPS = 5000


def _limit_notes(result: Any, book: Any) -> list[str]:
    """What ANDES does with the reactive limits that another program may do otherwise."""
    notes = ["A generator held at a reactive limit stays held for the rest of the curve."]
    note = "The reference unit is held to its reactive limits as well"
    reached = [event for event in result.limit_events if event.model == "Slack"]
    notes.append(f"{note}, and comes to one at a loading of {reached[0].lam:.4g}." if reached else f"{note}.")
    last = [event for event in result.limit_events if event.at_nose]
    if last:
        key = book.key_of(last[0].model, last[0].idx) or str(last[0].idx)
        notes.append(
            f"The loading ends where {key} comes to its reactive limit: past that point there is "
            "no solution with it at the limit, nor with it holding its voltage."
        )
    freed = [event for event in result.limit_events if event.would_release_step is not None]
    if freed:
        first = min(freed, key=lambda event: int(event.would_release_step))
        key = book.key_of(first.model, first.idx) or str(first.idx)
        where = float(result.lambdas[int(first.would_release_step)])
        notes.append(
            f"The voltage at {len(freed)} generators comes back across its set-point, first at "
            f"{key} at a loading of {where:.4g}. A generator would leave its limit there. ANDES "
            "keeps it at the limit, so the loading found is lower than the network can take."
        )
    return notes


def _base_load_mw(ss: Any) -> float:
    """The in-service active load of the base case, in MW."""
    loads = ss.PQ
    served = zip(loads.p0.v, loads.ue.v, strict=True)
    return float(ss.config.mva) * sum(float(p) for p, on in served if float(on) > 0.5)


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Trace the upper PV curve and report its nose and bus voltages."""
    ss = state._require_loaded()  # noqa: SLF001 - the wrapper's loaded System
    enforce = bool(options["enforce_q_limits"])
    if enforce or not bool(getattr(ss.PFlow, "converged", False)):
        # A curve with limits starts at a base case that keeps them.
        pflow = state.run_pflow(enforce_q_limits=True) if enforce else state.run_pflow()
        if not pflow.converged:
            return Answer(
                method="ANDES continuation power flow with a tangent predictor and Newton corrector.",
                converged=False,
                status="The base power flow did not converge.",
            )

    # The wrapper's built-in directions count lambda in units of the base case,
    # which is exactly the study's loading factor L.
    direction = "load" if options["direction"] == "load_and_generation" else "load-only"
    try:
        result = state.run_cpf(
            direction=direction,
            enforce_q_limits=enforce,
            stop_at="nose",
            step_max=_STEP_MAX,
            max_iter=_MOST_STEPS,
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
    # ANDES leaves a bus out of service at the voltage it started from.
    off = {str(idx) for idx, on in zip(ss.Bus.idx.v, ss.Bus.u.v, strict=True) if float(on) < 0.5}
    lines: dict[str, list[float | None]] = {}
    rows: list[dict[str, Any]] = []
    for idx, voltages in result.voltages_per_bus.items():
        key = result_keys.get(str(idx)) or book.key_of("Bus", idx)
        if key is None or not voltages:
            continue
        values: list[float | None] = list(voltages[:end])
        if len(values) != len(loading):
            continue
        if str(idx) in off:
            values = [None] * len(loading)
        lines[key] = values
        rows.append({"key": key, "v_pu": values[-1], "v_base_pu": values[0]})

    max_loading = max(loading)
    nose_found = nose >= 0 and not bool(result.truncated)
    notes: list[str] = [NOSE_NOTE] if nose_found else []
    if enforce:
        notes.extend(_limit_notes(result, book))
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
