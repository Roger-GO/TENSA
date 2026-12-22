"""The spread of voltages and flows when the loads are not known exactly.

The sampling and the power flows are VeraGrid's. Its own driver takes the spread of the loads
from a time series, which a case does not have, so the loads are drawn here around the values
of the case.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from tensa.engines.routines import Answer
from tensa.engines.veragrid.static import _positions, _rate

_METHOD = (
    "VeraGrid solves an AC power flow for each sample. Every load is drawn by itself from a "
    "normal distribution around its value in the case, its active and reactive power together, "
    "and the units at the reference buses meet the difference."
)


def _factors(options: dict[str, Any], loads: int) -> Any:
    """What each load is multiplied by, a row for each sample."""
    samples, seed = int(options["samples"]), int(options["seed"])
    spread = float(options["load_sigma_pct"]) / 100.0
    if options["method"] == "monte_carlo" or loads == 0:
        return 1.0 + spread * np.random.default_rng(seed).standard_normal((samples, loads))

    from scipy.special import ndtri  # type: ignore[import-untyped]
    from VeraGridEngine.Simulations.Stochastic.latin_hypercube_sampling import lhs

    # VeraGrid's sampler draws from the one generator numpy shares with everything else.
    before = np.random.get_state()
    np.random.seed(seed % 2**32)
    try:
        # A point anywhere in its interval. The middle of each would make the spread too small.
        chances = np.asarray(lhs(loads, samples=samples, criterion=None))
    finally:
        np.random.set_state(before)
    return 1.0 + spread * ndtri(np.clip(chances, 1e-12, 1.0 - 1e-12))


def _spread(name: str, unit: str, values: Any) -> list[dict[str, float]]:
    """Mean, deviation and the two percentiles of each column of ``values``."""
    low, high = np.percentile(values, [5.0, 95.0], axis=0)
    columns = zip(values.mean(axis=0), values.std(axis=0, ddof=1), low, high, strict=True)
    names = [f"{name}_{what}_{unit}" for what in ("mean", "std", "p05", "p95")]
    return [dict(zip(names, map(float, column), strict=True)) for column in columns]


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Solve the samples one after the other and sum up those that have a solution."""
    import VeraGridEngine as vg
    from VeraGridEngine.Compilers.circuit_to_data import compile_numerical_circuit_at
    from VeraGridEngine.Simulations.PowerFlow.power_flow_worker import multi_island_pf_nc

    _exchange, _document, grid, keys = state.require()
    circuit = compile_numerical_circuit_at(circuit=grid, scn_idx=0, t_idx=None)
    factors = _factors(options, len(grid.get_loads()))
    # A load has up to three parts: constant power, current and admittance.
    whole = [np.array(getattr(circuit.load_data, part)) for part in ("S", "I", "Y")]
    samples = len(factors)
    branches = grid.get_branches()
    rates = np.array([_rate(branch) or np.inf for branch in branches])
    voltages = np.empty((samples, len(grid.buses)))
    flows = np.empty((samples, len(branches)))
    overloads = np.zeros(len(branches))
    solved = 0
    for row in factors:
        for part, values in zip(("S", "I", "Y"), whole, strict=True):
            setattr(circuit.load_data, part, values * row)
        try:
            result = multi_island_pf_nc(nc=circuit, options=vg.PowerFlowOptions())
        except (ValueError, RuntimeError, ArithmeticError, IndexError):
            continue
        voltage = np.abs(np.asarray(result.voltage))
        s_from, s_to = np.asarray(result.Sf), np.asarray(result.St)
        if not bool(result.converged) or not all(
            bool(np.all(np.isfinite(values))) for values in (voltage, s_from, s_to)
        ):
            continue
        voltages[solved], flows[solved] = voltage, s_from.real
        # The loading of every study, for all branches at once: the fuller end over the rating.
        overloads += np.maximum(np.abs(s_from), np.abs(s_to)) > rates
        solved += 1

    notes = [
        *state.notes,
        "The units keep their voltages whatever reactive power that takes.",
    ]
    if float(options["load_sigma_pct"]) > 30.0:
        notes.append(
            "With so wide a spread some samples have loads below zero, which are generation."
        )
    if solved < samples:
        notes.append(
            f"The numbers are of the {solved} samples that have a power flow solution. The "
            f"other {samples - solved} are likely past what the network can carry."
        )
    if solved < 2:
        return Answer(
            method=_METHOD,
            converged=False,
            status=f"{samples - solved} of {samples} samples have no power flow solution",
            summary={"samples": solved},
            notes=notes,
        )
    # A bus nothing feeds has no voltage to speak of.
    alive = np.any(voltages[:solved] > 0.0, axis=0)
    nothing = dict.fromkeys(("v_mean_pu", "v_std_pu", "v_p05_pu", "v_p95_pu"))
    return Answer(
        method=_METHOD,
        status=(
            "solved"
            if solved == samples
            else f"{samples - solved} of {samples} samples have no power flow solution"
        ),
        summary={"samples": solved},
        tables={
            "buses": [
                {"key": key, **(row if fed else nothing)}
                for key, fed, row in zip(
                    _positions(grid.buses, keys.buses),
                    alive,
                    _spread("v", "pu", voltages[:solved]),
                    strict=True,
                )
            ],
            "branches": [
                {
                    "key": key,
                    **row,
                    "overload_probability": float(count) / solved if np.isfinite(rate) else None,
                }
                for key, rate, count, row in zip(
                    _positions(branches, keys.branches),
                    rates,
                    overloads,
                    _spread("p", "mw", flows[:solved]),
                    strict=True,
                )
            ],
        },
        notes=notes,
    )


__all__ = ["run"]
