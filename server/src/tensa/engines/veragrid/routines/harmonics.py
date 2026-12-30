"""Harmonic voltages caused by harmonic load currents, solved by VeraGrid."""

from __future__ import annotations

import cmath
import math
from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.routines import Answer
from tensa.engines.veragrid.grid import _logger_sentences, leave_out_unreferenced
from tensa.engines.veragrid.sequence import weak_earth, weak_earth_note
from tensa.engines.veragrid.static import _positions, newton_options
from tensa.engines.veragrid.three_phase import prepare
from tensa.engines.zero_sequence import named, open_sequences

_METHOD = (
    "VeraGrid solves a three-phase fundamental power flow and a phase-domain linear "
    "network at each harmonic order, with an ideal voltage source at every reference bus."
)

_EARTH_PATH_PU = 1.0e7
"""The path that holds a part without one to ground: far over the network, far under rounding."""


class _Spectrum:
    """The small spectrum interface VeraGrid's harmonic worker reads from a device."""

    def __init__(self, orders: list[float], values: list[complex]) -> None:
        self._orders = np.asarray(orders, dtype=float)
        self._values = np.asarray(values, dtype=complex)

    def get_values(self) -> tuple[Any, Any]:
        """Orders and their complex current multipliers, in the same order."""
        return self._orders, self._values


def _row_number(row: dict[str, Any], name: str, place: int) -> float:
    value = row.get(name)
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ElementValidationError(f"{name} in row {place} of sources must be a number")
    return float(value)


def _sources(
    keys: Any, rows: list[dict[str, Any]], left_out: list[str]
) -> tuple[list[float], list[str]]:
    """Attach the requested phasors to their loads and return the sorted orders.

    A load at one of the ``left_out`` buses draws no current, so its harmonics are left out
    too, and a note says so.
    """
    unfed = {id(keys.buses[key]) for key in left_out}
    without: list[str] = []
    spectra: dict[str, dict[float, complex]] = {}
    notes: list[str] = []
    for place, row in enumerate(rows, start=1):
        key = row.get("key")
        if not isinstance(key, str) or key not in keys.loads:
            raise ElementValidationError(f"unknown harmonic-source load key {key!r}")
        load = keys.loads[key]
        if load.active and id(load.bus) in unfed:
            if key not in without:
                without.append(key)
            continue
        if not load.active or load.bus is None or not load.bus.active:
            raise ElementValidationError(
                f"harmonic source {key} is out of service, so it cannot inject a current"
            )
        order = _row_number(row, "order", place)
        if not math.isfinite(order) or order <= 1.0:
            raise ElementValidationError(
                f"order in row {place} of sources must be greater than one"
            )
        percent = _row_number(row, "percent", place)
        angle = math.radians(_row_number(row, "angle_deg", place))
        phasor = percent / 100.0 * cmath.exp(1j * angle)
        by_order = spectra.setdefault(key, {})
        by_order[order] = by_order.get(order, 0j) + phasor
        if float(load.P) == 0.0 and float(load.Q) == 0.0:
            notes.append(f"{key} has no fundamental current, so its harmonic current is zero.")
    if without:
        said = (
            f"no reference bus with a unit in service reaches {named(without)}, so there is no "
            "current there to have harmonics"
        )
        if not spectra:
            raise ElementValidationError(said)
        notes.append(f"{said[0].upper()}{said[1:]}. These sources are left out.")
    for key, by_order in spectra.items():
        orders = sorted(by_order)
        keys.loads[key].harmonic_spectrum = _Spectrum(orders, [by_order[h] for h in orders])
    return sorted({order for by_order in spectra.values() for order in by_order}), notes


def _percent(value: complex, fundamental: complex) -> float | None:
    denominator = abs(fundamental)
    if denominator <= 1e-12 or not math.isfinite(abs(value)):
        return None
    return 100.0 * abs(value) / denominator


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Solve the requested harmonic currents on a fresh grid."""
    from VeraGridEngine.enumerations import ShuntConnectionType
    from VeraGridEngine.Simulations.Harmonics3phase.harmonic_driver import (
        Harmonics3phaseDriver,
    )

    _exchange, document, _held_grid, _held_keys = state.require()
    grid, keys = state.fresh_grid()
    left_out = leave_out_unreferenced(grid, keys)
    orders, notes = _sources(keys, list(options["sources"]), left_out)
    if left_out:
        notes.append(
            "Left out, because no reference bus with a unit in service reaches it: "
            f"{named(left_out)}."
        )
    prepare(grid, keys, document, options)
    for generator in keys.generators.values():
        generator.conn = ShuntConnectionType.GroundedStar
    # The solver takes a network with a free voltage and answers with whatever rounding leaves.
    connection = str(options["transformer_connection"])
    floating = weak_earth(
        grid, keys, document, connection, path_pu=_EARTH_PATH_PU, power_loads=False
    )
    at = {load.key: f"bus:{load.bus}" for load in document.loads}
    stuck = [
        str(row["key"])
        for row in options["sources"]
        if float(row["order"]) % 3 == 0 and float(row["percent"]) and at[str(row["key"])] in floating
    ]
    if stuck:
        raise ElementValidationError(
            "the harmonics of order 3, 6, 9 and so on are the same in the three phases and return "
            f"through ground, and with {connection} transformers these loads have no path to it: "
            f"{named(sorted(set(stuck)))}"
        )
    notes += weak_earth_note(floating, _EARTH_PATH_PU)
    notes = [*state.notes, *notes, *open_sequences(document)]
    driver = Harmonics3phaseDriver(
        grid=grid,
        options=newton_options(),
        selected_orders=np.asarray(orders, dtype=float),
    )
    try:
        driver.run()
    except (ValueError, RuntimeError) as exc:
        errors = _logger_sentences(driver.logger, "error")
        detail = "; ".join(errors) if errors else str(exc)
        return Answer(method=_METHOD, converged=False, status=detail, notes=notes)
    errors = _logger_sentences(driver.logger, "error")
    if errors:
        return Answer(method=_METHOD, converged=False, status="; ".join(errors), notes=notes)

    result = driver.results
    bus_keys = _positions(grid.buses, keys.buses)
    voltage = np.asarray(result.voltage).reshape(len(orders), len(bus_keys), 4)
    fundamental = np.asarray(result.fundamental)
    distortion: list[dict[str, Any]] = []
    voltages: list[dict[str, Any]] = []
    integer_orders = np.asarray(
        [h >= 2.0 and math.isclose(h, round(h), abs_tol=1e-9) for h in orders], dtype=bool
    )
    for bus_index, key in enumerate(bus_keys):
        thd: dict[str, float | None] = {}
        for phase, name in enumerate(("thd_a_pct", "thd_b_pct", "thd_c_pct"), start=1):
            base = fundamental[bus_index, phase]
            if integer_orders.any() and abs(base) > 1e-12:
                numerator = math.sqrt(
                    sum(abs(voltage[i, bus_index, phase]) ** 2 for i in np.flatnonzero(integer_orders))
                )
                thd[name] = _percent(complex(numerator), base)
            else:
                thd[name] = None
        distortion.append({"key": key, **thd})
        for order_index, order in enumerate(orders):
            row: dict[str, Any] = {"key": key, "order": order}
            for phase, name in enumerate(("va_pct", "vb_pct", "vc_pct"), start=1):
                row[name] = _percent(
                    complex(voltage[order_index, bus_index, phase]),
                    complex(fundamental[bus_index, phase]),
                )
            voltages.append(row)
    notes.append(
        "Line and machine resistances stay constant with frequency, their reactances scale "
        "with harmonic order, and every machine neutral is treated as grounded."
    )
    return Answer(
        method=_METHOD,
        tables={"distortion": distortion, "voltages": voltages},
        notes=notes,
    )


__all__ = ["run"]
