"""When each overcurrent relay trips for a three-phase fault, with VeraGrid's relay curves."""

from __future__ import annotations

import math
from typing import Any, NamedTuple

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.routines import Answer
from tensa.engines.veragrid.sequence import LOADS_IN_A_FAULT, no_fault_current
from tensa.engines.veragrid.static import _positions, solve_faults
from tensa.engines.zero_sequence import POWER_FLOW_FAULT

# By the names of the study: VeraGrid's names of the IEC 60255 curves.
_CURVES = {"standard": "IECStandard", "very": "IECVery", "extremely": "IECExtreme"}
_METHOD = (
    "VeraGrid solves the three-phase fault on top of the AC power flow, with each machine "
    "behind its subtransient impedance, and gives the current at each branch end. Its IEC 60255 "
    "inverse-time curves turn a current into the time a relay takes."
)
_NOTES = (
    POWER_FLOW_FAULT,
    LOADS_IN_A_FAULT,
    "The current of a relay is the one of the first moments of the fault, the load current "
    "before it included, and is taken to last until the relay trips.",
    "The relays are not directional, and no breaker opens before another relay trips.",
)


class _Relay(NamedTuple):
    key: str
    end: str
    curve: str
    pickup_ka: float
    time_multiplier: float


def _relays(rows: list[dict[str, Any]], keys: Any) -> list[_Relay]:
    """The relays asked for, or the reason why one cannot be."""
    checked: list[_Relay] = []
    for place, row in enumerate(rows, start=1):
        key, end, curve = row.get("key"), row.get("end"), row.get("curve")
        if key not in keys.branches:
            raise ElementValidationError(f"relay {place}: {key!r} is not a branch of the case")
        if end not in ("from", "to"):
            raise ElementValidationError(f"relay {place}: end must be 'from' or 'to', got {end!r}")
        if curve not in _CURVES:
            raise ElementValidationError(
                f"relay {place}: curve must be one of {', '.join(_CURVES)}, got {curve!r}"
            )
        for name in ("pickup_ka", "time_multiplier"):
            if not (row.get(name) or 0.0) > 0.0:
                raise ElementValidationError(f"relay {place}: {name} must be above zero")
        if any(relay.key == key and relay.end == end for relay in checked):
            raise ElementValidationError(f"two relays are given for {key} at its {end} end")
        checked.append(
            _Relay(
                str(key),
                str(end),
                str(curve),
                float(row["pickup_ka"]),
                float(row["time_multiplier"]),
            )
        )
    return checked


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Solve the fault once, and read the current and the time of every relay off it."""
    from VeraGridEngine.enumerations import ProtectionTimeMode
    from VeraGridEngine.Simulations.ProtectionCoordination.overcurrent import (
        inverse_operating_time,
    )

    _exchange, document, _grid, held = state.require()
    fault = options["fault_bus"]
    if fault not in held.buses:
        raise ElementValidationError(f"fault_bus {fault!r} is not a bus of the case")
    if not held.buses[fault].active:
        raise ElementValidationError(f"fault_bus {fault} is out of service")
    relays = _relays(options["relays"], held)

    grid, keys = state.fresh_grid()
    results: Any = solve_faults(grid, keys, document, [fault])
    notes = [*state.notes, *_NOTES, *no_fault_current(document)]
    status = ""
    if results is None:
        status = "the power flow before the fault did not converge, so there is no fault current"
    elif not bool(results.fault_solved[0]):
        status = f"VeraGrid has no solution of the fault: nothing feeds {fault}"
    if status:
        return Answer(method=_METHOD, converged=False, status=status, notes=notes)

    place = {key: i for i, key in enumerate(_positions(grid.get_branches(), keys.branches))}
    ends = {"from": np.abs(results.If1[:, 0]), "to": np.abs(results.It1[:, 0])}
    rows = []
    for relay in relays:
        branch = keys.branches[relay.key]
        bus = branch.bus_from if relay.end == "from" else branch.bus_to
        # In per unit of the current that the system's MVA are at the voltage of that end.
        current = float(ends[relay.end][place[relay.key]]) * float(grid.Sbase)
        current /= math.sqrt(3.0) * float(bus.Vnom)
        seconds = inverse_operating_time(
            getattr(ProtectionTimeMode, _CURVES[relay.curve]),
            current,
            relay.pickup_ka,
            relay.time_multiplier,
        )
        rows.append(
            {
                "key": relay.key,
                "end": relay.end,
                "current_ka": current,
                "trips": seconds is not None,
                "trip_time_s": seconds,
            }
        )
    return Answer(method=_METHOD, tables={"relays": rows}, notes=notes)


__all__ = ["run"]
