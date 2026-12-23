"""What state estimation is outside the estimator: the measurements and the tests of the fit.

Every engine that estimates a state reads the same measurements, makes the same ones from its
own power flow when none are given, and answers the same tests, so two engines can be compared.
The module of an engine gives a ``solve`` that fits a list of measurements, and
``estimation_answer`` does the rest.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import CaseDocument, LineRecord, TransformerRecord
from tensa.engines.routines import Answer

BUS_QUANTITIES = ("v", "angle", "p_inj", "q_inj")
BRANCH_QUANTITIES = ("p_flow", "q_flow", "i_flow")
_CONFIDENCE = 0.95
# The share of a measurement's variance under which its difference is a rounding error,
# because the state has nothing else to go by there.
_CRITICAL = 1e-8


@dataclass(frozen=True)
class Measurement:
    """One value read at a bus or at an end of a branch, in pu, degrees, MW, MVAr or kA."""

    type: str
    key: str
    end: str
    value: float
    sigma: float

    @property
    def mark(self) -> tuple[str, str, str]:
        """What is measured and where."""
        return self.type, self.key, self.end


@dataclass(frozen=True)
class Estimate:
    """One fit: the voltages, and what they make of each measurement that was fitted.

    ``values`` gives the estimate of any measurement, fitted or not. ``jacobian`` is the
    derivative of the fitted ones, one row each, by the state; ``state_keys`` names the bus of
    each of its columns. ``constraints`` is the derivative of what the fit holds exactly.
    """

    v_pu: Mapping[str, float]
    angle_deg: Mapping[str, float]
    values: Callable[[Sequence[Measurement]], Any]
    jacobian: Any
    state_keys: Sequence[str]
    constraints: Any = None

    @property
    def unknowns(self) -> int:
        """The size of the state, less what is held exactly."""
        return len(self.state_keys) - (0 if self.constraints is None else len(self.constraints))


class NoEstimateError(Exception):
    """The estimator found no state that fits, in words for the user."""


def _branches(document: CaseDocument) -> list[LineRecord | TransformerRecord]:
    return [*document.lines, *document.transformers]


def checked_measurements(
    document: CaseDocument, given: Sequence[Mapping[str, Any]], *, engine: str,
    quantities: Sequence[str], ends: Sequence[str] = ("from", "to"),
    supplied: Callable[[str], bool],
) -> list[Measurement]:
    """The given rows as measurements, refused where the engine cannot use one."""
    if not given:
        raise ElementValidationError("measurements must hold at least one row")
    buses = {bus.key for bus in document.buses}
    branches = {branch.key: branch for branch in _branches(document)}
    numbers = {bus.number: bus.key for bus in document.buses}
    rows: list[Measurement] = []
    seen: set[tuple[str, str, str]] = set()
    for place, row in enumerate(given, start=1):
        where = f"row {place} of measurements"
        kind, key, end = row.get("type"), row.get("key"), row.get("end") or ""
        if kind not in quantities:
            raise ElementValidationError(
                f"type in {where} must be one of {', '.join(quantities)} for {engine}, got {kind!r}"
            )
        if kind in BUS_QUANTITIES:
            if key not in buses:
                raise ElementValidationError(f"{where} names {key!r}, which is not a bus of the case")
            if end:
                raise ElementValidationError(f"end in {where} must be left out for a bus")
            at = [str(key)]
        else:
            if key not in branches:
                raise ElementValidationError(
                    f"{where} names {key!r}, which is not a branch of the case"
                )
            if end not in ends:
                raise ElementValidationError(
                    f"end in {where} must be {' or '.join(ends)} for {engine}, got {end!r}"
                )
            branch = branches[str(key)]
            if not branch.in_service:
                raise ElementValidationError(f"{where} is on {key}, which is out of service")
            at = [numbers[branch.from_bus], numbers[branch.to_bus]]
        dead = [bus for bus in at if not supplied(bus)]
        if dead:
            raise ElementValidationError(f"{where} is at {dead[0]}, which is not supplied")
        value, sigma = row.get("value"), row.get("sigma")
        if value is None or not math.isfinite(value):
            raise ElementValidationError(f"value in {where} must be a number")
        if sigma is None or not math.isfinite(sigma) or sigma <= 0.0:
            raise ElementValidationError(f"sigma in {where} must be greater than zero")
        made = Measurement(str(kind), str(key), str(end), float(value), float(sigma))
        if made.mark in seen:
            raise ElementValidationError(
                f"{where} measures {kind} of {key} a second time; give the mean of the two, "
                "weighted by one over the square of their sigmas"
            )
        seen.add(made.mark)
        rows.append(made)
    return rows


def made_measurements(
    document: CaseDocument,
    options: Mapping[str, Any],
    values: Callable[[Sequence[Measurement]], Any],
    supplied: Callable[[str], bool],
) -> list[Measurement]:
    """The measurements of a solved case: v, p_inj and q_inj at each bus, then p_flow and q_flow
    at the from end of each branch, in the order of the case, with one draw of noise for each.

    ``values`` reads the solution. What is not supplied has no reading and no draw.
    """
    sigma_v, sigma_power = float(options["sigma_v_pu"]), float(options["sigma_power_mw"])
    numbers = {bus.number: bus.key for bus in document.buses}
    rows = [
        Measurement(kind, bus.key, "", 0.0, sigma_v if kind == "v" else sigma_power)
        for bus in document.buses
        if supplied(bus.key)
        for kind in ("v", "p_inj", "q_inj")
    ]
    rows += [
        Measurement(kind, branch.key, "from", 0.0, sigma_power)
        for branch in _branches(document)
        if branch.in_service
        and supplied(numbers[branch.from_bus])
        and supplied(numbers[branch.to_bus])
        for kind in ("p_flow", "q_flow")
    ]
    exact = np.asarray(values(rows), dtype=float)
    sigma = np.array([row.sigma for row in rows])
    if options["noise"]:
        exact = exact + np.random.default_rng(int(options["seed"])).normal(0.0, sigma)
    return [
        Measurement(row.type, row.key, row.end, float(value), row.sigma)
        for row, value in zip(rows, exact, strict=True)
    ]


def _factors(estimate: Estimate, sigma: Any) -> tuple[Any, Any, Any, Any]:
    """The weighted derivative with its columns to one size, the directions the constraints
    leave free, and the orthogonal and triangular factors of the one along the other."""
    weighted = np.asarray(estimate.jacobian, dtype=float) / np.asarray(sigma)[:, None]
    scale = np.linalg.norm(weighted, axis=0)
    scale[scale == 0.0] = 1.0
    free = np.eye(len(scale))
    if estimate.constraints is not None:
        from scipy.linalg import null_space  # type: ignore[import-untyped]

        free = null_space(np.asarray(estimate.constraints, dtype=float) / scale)
    q, r = np.linalg.qr((weighted / scale) @ free)
    return free, scale, q, r


def check_observable(estimate: Estimate, sigma: Any) -> None:
    """Refuse measurements that leave a part of the state open, by the buses of that part."""
    free, scale, _q, r = _factors(estimate, sigma)
    unknown = free.shape[1]
    if len(sigma) >= unknown:
        size = np.linalg.svd(r, compute_uv=False)
        least = size[0] * max(len(sigma), unknown) * np.finfo(float).eps
        if size[-1] > least:
            return
    _u, size, directions = np.linalg.svd(r, full_matrices=True)
    known = int(np.sum(size > size[0] * max(len(sigma), unknown) * np.finfo(float).eps))
    part = np.linalg.norm((free @ directions[known:].T) / scale[:, None], axis=1)
    loose = [
        key for key, size in zip(estimate.state_keys, part, strict=True) if size > 0.1 * max(part)
    ]
    named = list(dict.fromkeys(loose))
    raise ElementValidationError(
        "the measurements do not settle the voltage of "
        + ", ".join(named[:5])
        + (f" and {len(named) - 5} more buses" if len(named) > 5 else "")
        + "; measure more there"
    )


def normalised_residuals(residual: Any, sigma: Any, estimate: Estimate) -> Any:
    """Each difference over its own standard deviation once the state is fitted to it.

    That deviation is the root of the diagonal of ``R - H inv(H' inv(R) H) H'``. It is zero for
    a measurement nothing else checks, whose difference is always zero: those are not numbers
    here.
    """
    _free, _scale, q, _r = _factors(estimate, sigma)
    left = 1.0 - np.sum(q**2, axis=1)
    answer = np.full(len(sigma), np.nan)
    tested = left > _CRITICAL
    answer[tested] = (residual / sigma)[tested] / np.sqrt(left[tested])
    return answer


def estimation_answer(
    measurements: list[Measurement],
    solve: Callable[[list[Measurement]], Estimate],
    options: Mapping[str, Any],
    *,
    method: str,
    least_squares: bool,
    notes: list[str],
    replaced: frozenset[tuple[str, str, str]] = frozenset(),
) -> Answer:
    """Fit the measurements, test the fit, and take bad ones out when that is asked for.

    ``replaced`` are measurements the estimator holds a value exactly in place of.
    """
    from scipy.stats import chi2  # type: ignore[import-untyped]

    remove = bool(options["remove_bad_data"])
    if remove and not least_squares:
        raise ElementValidationError(
            "remove_bad_data goes by the residuals of least squares; choose the estimator "
            "least_squares or leave it off"
        )
    fitting = [row for row in measurements if row.mark not in replaced]
    used = list(fitting)
    while True:
        try:
            estimate = solve(used)
        except NoEstimateError as exc:
            return Answer(method=method, converged=False, status=str(exc), notes=notes)
        fitted = np.asarray(estimate.values(used), dtype=float)
        sigma = np.array([row.sigma for row in used])
        residual = np.array([row.value for row in used]) - fitted
        normalised = normalised_residuals(residual, sigma, estimate)
        if not remove or np.all(np.isnan(normalised)):
            break
        worst = int(np.nanargmax(np.abs(normalised)))
        if abs(normalised[worst]) <= float(options["residual_limit"]):
            break
        del used[worst]

    objective = float(np.sum((residual / sigma) ** 2))
    degrees = len(used) - estimate.unknowns
    limit = float(chi2.ppf(_CONFIDENCE, degrees)) if least_squares and degrees > 0 else None
    if not least_squares:
        notes.append(
            "The chi-square limit and the normalised residuals hold for least squares alone and "
            "are left out."
        )
    elif degrees == 0:
        notes.append("There are as many measurements as unknowns, so nothing tests them.")
    test = {
        row.mark: float(value) for row, value in zip(used, normalised, strict=True) if least_squares
    }
    if any(math.isnan(value) for value in test.values()) and degrees > 0:
        notes.append("A measurement without a normalised residual is one no other checks.")
    kept = {row.mark for row in used}
    estimates = np.asarray(estimate.values(measurements), dtype=float)
    return Answer(
        method=method,
        summary={
            "objective": objective,
            "degrees_of_freedom": degrees,
            "chi2_limit": limit,
            "bad_data": None if limit is None else objective > limit,
            "removed": len(fitting) - len(used),
        },
        tables={
            "buses": [
                {"key": key, "v_pu": value, "angle_deg": estimate.angle_deg.get(key)}
                for key, value in estimate.v_pu.items()
            ],
            "measurements": [
                {
                    "type": row.type, "key": row.key, "end": row.end, "value": row.value,
                    "sigma": row.sigma, "estimate": float(value),
                    "weighted_residual": (row.value - float(value)) / row.sigma,
                    "normalised_residual": test.get(row.mark),
                    "used": row.mark in kept,
                }
                for row, value in zip(measurements, estimates, strict=True)
            ],
        },
        notes=notes,
    )


def given_or_made(
    document: CaseDocument,
    options: Mapping[str, Any],
    values: Callable[[Sequence[Measurement]], Any],
    supplied: Callable[[str], bool],
    *,
    engine: str,
    quantities: Sequence[str],
    ends: Sequence[str] = ("from", "to"),
) -> list[Measurement]:
    """The measurements of the request, or those of the solved case when it brings none."""
    given = options["measurements"]
    if given is None:
        return made_measurements(document, options, values, supplied)
    return checked_measurements(
        document, given, engine=engine, quantities=quantities, ends=ends, supplied=supplied
    )


__all__ = [
    "BRANCH_QUANTITIES",
    "BUS_QUANTITIES",
    "Estimate",
    "Measurement",
    "NoEstimateError",
    "check_observable",
    "checked_measurements",
    "estimation_answer",
    "given_or_made",
    "made_measurements",
    "normalised_residuals",
]
