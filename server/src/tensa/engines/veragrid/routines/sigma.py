"""Sigma analysis with VeraGrid's holomorphic embedding.

Seen from a bus, the rest of the network is a source behind an impedance. With ``u`` the
voltage of the bus over the one it has without injections, that equivalent holds
``u = 1 + sigma / conj(u)``, which has a solution only while ``1/4 + Re(sigma) - Im(sigma)**2``
is not negative. Sigma is how far the bus is loaded in that plane and the distance to that
parabola is what is left before the voltage collapses.

VeraGrid takes ``sigma`` with a reference of 1 pu and without dividing by the no-load voltage,
and its distance is a coordinate of the nearest point of the curve and not a distance. Its series
also stops short of the solved voltages, by up to 1e-3 pu with the classical embedding. Sigma is
therefore worked out here from VeraGrid's solved voltages and the no-load voltages of the
admittances it embeds, at the buses where its series comes to the same solution.

The embedding has no place for the constant-current part of a load, so a load that depends on the
voltage is handed to it as the power it takes at the solved voltage.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from tensa.engines.routines import Answer
from tensa.engines.veragrid.grid import (
    _logger_sentences,
    leave_out_unreferenced,
    loads_as_constant_power,
)
from tensa.engines.veragrid.static import _positions
from tensa.engines.zero_sequence import named

_TOLERANCE_PU = 1e-9
# How far a sigma may be from what the solved voltages make it, in pu.
_SETTLED = 1e-3
_METHOD = {
    "dpr": "VeraGrid's sigma analysis with the dynamic Padé-restart holomorphic embedding",
    "classical": "VeraGrid's sigma analysis with the classical holomorphic embedding",
}


def distance_to_collapse(sigma: complex) -> float:
    """The distance from ``sigma`` to the parabola ``Re = Im**2 - 1/4``, negative past it."""
    a, b = sigma.real, sigma.imag
    # The nearest point (y**2 - 1/4, y) is where 2 y**3 + (1/2 - 2 a) y - b is zero.
    roots = np.roots([2.0, 0.0, 0.5 - 2.0 * a, -b])
    points = [root.real for root in roots if abs(root.imag) < 1e-6]
    nearest = min(math.hypot(y * y - 0.25 - a, y - b) for y in points)
    return nearest if 0.25 + a - b * b >= 0.0 else -nearest


def _no_load(grid: Any, voltage: Any, reference: list[int]) -> tuple[Any, Any]:
    """The voltages without injections, for references as solved and for references of 1 pu.

    ``voltage`` has a zero at the buses that are not supplied, which stay out.
    """
    from scipy.sparse.linalg import splu  # type: ignore[import-untyped]
    from VeraGridEngine.Compilers.circuit_to_data import compile_numerical_circuit_at

    circuit = compile_numerical_circuit_at(circuit=grid, scn_idx=0, t_idx=None)
    series = circuit.get_series_admittance_matrices().Yseries.tocsc()
    inner = [i for i in np.flatnonzero(voltage) if i not in set(reference)]
    held, unit = np.zeros_like(voltage), np.zeros_like(voltage)
    held[reference], unit[reference] = voltage[reference], 1.0
    if inner:
        solve = splu(series[inner][:, inner]).solve
        across = series[inner][:, reference]
        held[inner] = solve(-(across @ held[reference]))
        unit[inner] = solve(-(across @ unit[reference]))
    return held, unit


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Answer sigma and the distance to collapse at every bus that is supplied."""
    import VeraGridEngine as vg
    from VeraGridEngine.Simulations.SigmaAnalysis.sigma_analysis_driver import SigmaAnalysisDriver

    method, limits = _METHOD[options["embedding"]], bool(options["enforce_q_limits"])
    grid, keys = state.fresh_grid()
    left_out = leave_out_unreferenced(grid, keys)
    settings = {"tolerance": _TOLERANCE_PU, "control_q": limits, "retry_with_other_methods": False}
    solved = vg.power_flow(grid, vg.PowerFlowOptions(**settings))
    if not bool(solved.converged):
        return Answer(
            method=method, converged=False, notes=list(state.notes),
            status="the power flow did not converge, so there is no solution to measure from",
        )
    voltage = np.asarray(solved.voltage)
    grid, keys = state.fresh_grid()
    leave_out_unreferenced(grid, keys)
    place = {id(bus): i for i, bus in enumerate(grid.buses)}
    varying = loads_as_constant_power(
        grid.get_loads(), lambda load: abs(complex(voltage[place[id(load.bus)]]))
    )
    driver = SigmaAnalysisDriver(
        grid=grid,
        options=vg.PowerFlowOptions(**settings),
        scn_idx=0,
        classical_sigma=options["embedding"] == "classical",
    )
    driver.run()
    notes = [
        # The grid remark on the DC power flow has no part in this.
        *(note for note in state.notes if "DC power flow" not in note),
        *_logger_sentences(driver.logger, "warning"),
    ]
    if varying:
        notes.append(
            f"Loads that depend on the voltage: {varying}. They count with the power they take at "
            "the solved voltage."
        )
    errors = _logger_sentences(driver.logger, "error")
    names = _positions(grid.buses, keys.buses)
    reference = [
        i for i, bus in enumerate(grid.buses) if bus.is_slack and bus.active and voltage[i]
    ]
    held, unit = _no_load(grid, voltage, reference)
    given = np.asarray(driver.results.sigma_re) + 1j * np.asarray(driver.results.sigma_im)

    rows: list[dict[str, Any]] = []
    unsettled: list[str] = []
    for i, key in enumerate(names):
        sigma: complex | None = None
        if i in reference:
            sigma = 0j
        elif voltage[i]:
            v, source = complex(voltage[i]), complex(held[i])
            # VeraGrid's own is conj(v) (v - unit). Where it is not, its series did not settle.
            if abs(complex(given[i]) - v.conjugate() * (v - complex(unit[i]))) < _SETTLED:
                sigma = v.conjugate() * (v - source) / abs(source) ** 2
            else:
                unsettled.append(key)
        rows.append(
            {
                "key": key,
                "sigma_re": None if sigma is None else sigma.real,
                "sigma_im": None if sigma is None else sigma.imag,
                "distance": None if sigma is None else distance_to_collapse(sigma),
            }
        )
    if left_out:
        notes.append(
            f"No reference bus with a unit in service reaches {named(left_out)}, so there is no "
            "source to measure a sigma from there."
        )
    supplied = int(np.count_nonzero(voltage))
    if unsettled and len(unsettled) == supplied - len(reference):
        return Answer(
            method=method, converged=False, notes=notes,
            status="; ".join(errors) or "the series of the embedding did not settle at any bus",
        )
    if unsettled:
        notes.append(
            f"The series did not settle at {len(unsettled)} buses, which have no sigma: {named(unsettled)}."
        )
    dark = len(names) - supplied - len(left_out)
    if dark:
        notes.append(f"{dark} buses are not supplied and have no sigma.")
    notes.append(
        "Sigma is measured from the voltages without injections, with the shunts and the line "
        "charging counted as injections. A bus the reference holds has a sigma of zero."
    )
    loaded = [
        row for i, row in enumerate(rows) if i not in reference and row["distance"] is not None
    ]
    critical = min(loaded, key=lambda row: float(row["distance"]), default=None)
    return Answer(
        method=method,
        summary={"critical_key": None if critical is None else critical["key"]},
        tables={"buses": rows},
        notes=notes,
    )


__all__ = ["distance_to_collapse", "run"]
