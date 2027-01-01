"""The modes of the network with its electromagnetic states, by VeraGrid's EMT engine."""

from __future__ import annotations

from typing import Any

import numpy as np

from tensa.core.eig_math import _compute_damping_ratio, _compute_frequency_hz, _settle_zero
from tensa.engines.routines import Answer
from tensa.engines.veragrid.emt import NoPowerFlowError, build_emt_case, quiet
from tensa.engines.veragrid.grid import _logger_sentences, reason_of

_METHOD = (
    "VeraGrid linearises its electromagnetic model on the steady state and takes the multipliers "
    "of one short backward Euler step, which give the eigenvalues of the model exactly."
)
_STEP = 1e-4
"""Length of the step in seconds. A multiplier is 1 / (1 - step x eigenvalue) whatever the
step, so it decides rounding alone: at this one the slow modes and those of many kHz both
keep their digits."""
_NO_MODE = 1e-6
"""A multiplier below this belongs to no mode: a state other states fix at every instant has
a multiplier of zero, which rounding leaves near the square root of the machine precision. A
mode this fast would decay in a tenth of a nanosecond, where a circuit of lumped elements
means nothing."""
_ZERO = 1e-6
"""An eigenvalue below this, in 1/s, is the rounding of a zero one at this step, and so is
the imaginary part of one: two equal modes come out as a pair that hardly turns."""


def _settled(value: complex) -> complex:
    """``value`` without the rounding that reads as a mode, or as a swing, that is not there."""
    value = _settle_zero(value, _ZERO)
    return complex(value.real, 0.0) if abs(value.imag) < _ZERO else value


def run(state: Any, options: dict[str, Any]) -> Answer:
    """The eigenvalues of the case's EMT model at its power flow."""
    from VeraGridEngine.enumerations import DynamicIntegrationMethod, EmtInitializationMethod
    from VeraGridEngine.Simulations.EMT.emt_options import EmtOptions
    from VeraGridEngine.Simulations.SmallSignalStabilityEmt import (
        small_signal_stability_emt_driver as drivers,
    )
    from VeraGridEngine.Simulations.SmallSignalStabilityEmt import (
        small_signal_stability_emt_options as study_options,
    )

    try:
        case = build_emt_case(state, options)
    except NoPowerFlowError as exc:
        return Answer(method=_METHOD, converged=False, status=str(exc))
    try:
        # VeraGrid also takes the logarithm of the multipliers that are zero, which is not read.
        with quiet(), np.errstate(divide="ignore", invalid="ignore"):
            driver = drivers.SmallSignalStabilityEmtDriver(
                case.grid,
                EmtOptions(
                    simulation_time=_STEP,
                    time_step=_STEP,
                    tolerance=1e-8,
                    integration_method=DynamicIntegrationMethod.DaeBackEuler,
                    initialization_method=EmtInitializationMethod.Explicit,
                ),
                study_options.SmallSignalStabilityEmtOptions(
                    target_period=_STEP, ss_assessment_time=_STEP
                ),
                case.power_flow,
            )
            count = int(driver.problem.get_states_number())
            driver.sss_options.k = count
            driver.run_arnoldi()
    except (ValueError, RuntimeError, ArithmeticError) as exc:
        return Answer(method=_METHOD, converged=False, status=f"VeraGrid stopped: {reason_of(exc)}")
    if driver.results is None:
        errors = "; ".join(_logger_sentences(driver.logger, "error"))
        return Answer(method=_METHOD, converged=False, status=errors or "VeraGrid gave no result")

    multipliers = np.asarray(driver.results.multipliers, dtype=complex)
    kept = multipliers[np.abs(multipliers) > _NO_MODE]
    values = [_settled(complex(v)) for v in (1.0 - 1.0 / kept) / _STEP]
    values.sort(key=lambda value: (-round(value.real, 6), abs(value.imag), -value.imag))
    modes = [
        {
            "mode": number,
            "real": value.real,
            "imag": value.imag,
            "frequency_hz": _compute_frequency_hz(value),
            "damping_pct": 100.0 * _compute_damping_ratio(value),
        }
        for number, value in enumerate(values, start=1)
    ]
    notes = list(case.notes)
    notes.append(
        "The angle of each source turns at a constant speed whatever the network does and gives a "
        f"mode at zero: {case.sources} in this case."
    )
    zeros = sum(value == 0.0 for value in values) - case.sources
    if zeros > 0:
        notes.append(
            "Currents that circulate in loops with no resistance, such as two machines whose case "
            f"gives no source resistance, give modes at zero too: {zeros} in this case."
        )
    if count > len(modes):
        notes.append(
            f"{count - len(modes)} of the {count} states have no mode of their own: the currents "
            "into a bus with no capacitance, or the voltages of parallel capacitances, fix them."
        )
    return Answer(
        method=_METHOD,
        summary={"states": count, "unstable": sum(value.real > 0.0 for value in values)},
        tables={"modes": modes},
        notes=notes,
    )


__all__ = ["run"]
