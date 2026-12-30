"""Hosting capacity at each selected bus, solved by VeraGrid's nodal-capacity study."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from tensa.core.errors import AndesAppError, ElementValidationError
from tensa.engines.routines import Answer
from tensa.engines.veragrid.build import NO_LEAST_POWER, named
from tensa.engines.veragrid.static import _positions

_METHOD = (
    "VeraGrid's linear optimal power flow with the DC equations adds as much as the ratings of "
    "the branches allow, while the units of the case give way between their limits."
)

#: What a MW over a rating, or of load not served, costs in the optimization. VeraGrid gives 100
#: for a MW that is added and lets a branch overload at a price of the same size, so with the
#: prices of the case an answer can have a branch at several times its rating.
_PRICE = 1e6
#: MW over the ratings that count as rounding.
_OVER_MW = 1e-3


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
    """Find what each requested bus can take, or all of them together, on a fresh grid."""
    from VeraGridEngine.Simulations.NodalCapacity.nodal_capacity_driver import (
        NodalCapacityDriver,
    )
    from VeraGridEngine.Simulations.NodalCapacity.nodal_capacity_options import (
        NodalCapacityOptions,
    )

    _exchange, document, _held_grid, _keys = state.require()
    grid, keys = state.fresh_grid()
    bus_keys = _positions(grid.buses, keys.buses)
    requested = options["buses"] or bus_keys
    unknown = [key for key in requested if key not in keys.buses]
    if unknown:
        raise ElementValidationError(f"unknown bus key {unknown[0]!r} in buses")

    selected = [key for key in bus_keys if key in set(requested)]
    sign = 1.0 if options["kind"] == "generation" else -1.0
    # What is added is found whatever the units cost.
    for branch in grid.get_branches(add_vsc=False, add_hvdc=False, add_switch=True):
        branch.Cost = _PRICE
    for load in grid.loads:
        load.Cost = _PRICE
    for unit in grid.generators:
        unit.Cost0 = unit.Cost = unit.Cost2 = 0.0

    def most(keys_of: list[str]) -> tuple[dict[str, float], float] | Answer:
        """What the buses can take together, and the MW over the ratings that are left."""
        driver = NodalCapacityDriver(
            grid=grid,
            scn_idx=0,
            options=NodalCapacityOptions(
                capacity_nodes_idx=np.array([bus_keys.index(key) for key in keys_of], dtype=int),
                nodal_capacity_sign=sign,
            ),
        )
        driver.run()
        errors = _errors(driver.logger)
        if errors:
            return Answer(method=_METHOD, converged=False, status="; ".join(errors))
        results = driver.results
        if not bool(results.converged):
            return Answer(
                method=_METHOD,
                converged=False,
                status="VeraGrid's nodal-capacity optimization found no acceptable solution",
            )
        found = np.abs(np.asarray(results.nodal_capacity, dtype=float).reshape(-1))
        if found.size != len(keys_of):
            raise AndesAppError(
                f"VeraGrid answered {found.size} nodal capacities for {len(keys_of)} buses"
            )
        over = float(np.nansum(np.abs(np.asarray(results.overloads, dtype=float))))
        return dict(zip(keys_of, found.tolist(), strict=True)), over

    by_key: dict[str, float] = {}
    over = 0.0
    for together in [selected] if options["together"] else [[key] for key in selected]:
        answer = most(together)
        if isinstance(answer, Answer):
            return answer
        by_key.update(answer[0])
        over = max(over, answer[1])
    rows = []
    for key in bus_keys:
        if key not in by_key:
            continue
        value = by_key[key]
        rows.append({"key": key, "capacity_mw": value if math.isfinite(value) else None})
    notes = [
        "The DC equations have no losses, and voltages and reactive power set no limit.",
        "The buses share what the network can take: another split of the same total can be as good."
        if options["together"]
        else "Each bus is taken by itself, with nothing added at the others.",
    ]
    least = [
        unit.key for unit in document.generators
        if unit.in_service and (unit.op is None or unit.op.p_min_mw is None)
    ]
    if least:
        notes.append(f"{NO_LEAST_POWER}: {named(least)}.")
    if over > _OVER_MW:
        notes.append(
            f"The case has {over:.4g} MW over the ratings that no output of the units takes away. "
            "What is added does not make it worse."
        )
    return Answer(method=_METHOD, tables={"buses": rows}, notes=notes)


__all__ = ["run"]
