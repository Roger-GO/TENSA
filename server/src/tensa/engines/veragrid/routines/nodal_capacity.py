"""Hosting capacity at each selected bus, solved by VeraGrid's nodal-capacity study."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from tensa.core.errors import AndesAppError, ElementValidationError
from tensa.engines.routines import Answer
from tensa.engines.veragrid.static import _positions

_METHOD = (
    "VeraGrid maximizes the added injection at the selected buses in one linear DC "
    "optimal power flow with branch ratings and generation limits."
)


def _errors(logger: Any) -> list[str]:
    """Read the driver's error records without depending on its table's column order."""
    try:
        records = logger.to_df().to_dict(orient="records")
    except (AttributeError, TypeError, ValueError):
        return []
    answer: list[str] = []
    for record in records:
        severity = str(record.get("Severity", record.get("severity", ""))).lower()
        if "error" not in severity:
            continue
        text = str(record.get("Comment", record.get("Message", record))).strip()
        device = str(record.get("Device", "")).strip()
        if device and device not in text:
            text = f"{device}: {text}"
        if text:
            answer.append(text)
    return answer


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Maximize generation or load at the requested buses on a fresh grid."""
    from VeraGridEngine.Simulations.NodalCapacity.nodal_capacity_driver import (
        NodalCapacityDriver,
    )
    from VeraGridEngine.Simulations.NodalCapacity.nodal_capacity_options import (
        NodalCapacityOptions,
    )

    _exchange, _document, _held_grid, _keys = state.require()
    grid, keys = state.fresh_grid()
    bus_keys = _positions(grid.buses, keys.buses)
    requested = options["buses"] or bus_keys
    unknown = [key for key in requested if key not in keys.buses]
    if unknown:
        raise ElementValidationError(f"unknown bus key {unknown[0]!r} in buses")

    selected = set(requested)
    indices = np.array([i for i, key in enumerate(bus_keys) if key in selected], dtype=int)
    sign = 1.0 if options["kind"] == "generation" else -1.0
    driver = NodalCapacityDriver(
        grid=grid,
        scn_idx=0,
        options=NodalCapacityOptions(capacity_nodes_idx=indices, nodal_capacity_sign=sign),
    )
    driver.run()
    errors = _errors(driver.logger)
    if errors:
        return Answer(method=_METHOD, converged=False, status="; ".join(errors))
    if not bool(driver.results.converged):
        return Answer(
            method=_METHOD,
            converged=False,
            status="VeraGrid's nodal-capacity optimization found no acceptable solution",
        )

    capacities = np.asarray(driver.results.nodal_capacity, dtype=float).reshape(-1)
    # The linear study returns one value per selected bus, in the order of the indices
    # given to it. Accept a full bus array as well so the mapping stays explicit.
    if capacities.size == len(indices):
        by_key = {bus_keys[i]: float(capacities[j]) for j, i in enumerate(indices)}
    elif capacities.size == len(bus_keys):
        by_key = {key: float(capacities[i]) for i, key in enumerate(bus_keys)}
    else:
        raise AndesAppError(
            f"VeraGrid answered {capacities.size} nodal capacities for "
            f"{len(indices)} selected buses out of {len(bus_keys)}"
        )
    rows = []
    for key in bus_keys:
        if key not in selected:
            continue
        value = by_key[key]
        rows.append({"key": key, "capacity_mw": value if math.isfinite(value) else None})
    return Answer(
        method=_METHOD,
        tables={"buses": rows},
        notes=[
            "The linear study assumes a lossless DC network, so reactive power and "
            "voltage limits do not restrict the answer."
        ],
    )


__all__ = ["run"]
