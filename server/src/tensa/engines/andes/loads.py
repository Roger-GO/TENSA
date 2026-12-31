"""Loads that vary with the voltage, in ANDES's power flow.

The case says what a load draws at 1 pu and how much of it is a constant impedance, current
and power. ANDES's power flow holds every load at one power, and its ``ZIP`` splits that power
at the voltage found. So the power each such load is held at is set here to what it draws at
the voltage of its bus, and the power flow solved again, until the two agree: the solution is
then the one an engine finds that has the dependence in its equations.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np

#: The attribute of a System that holds its loads of this kind.
_HELD = "tensa_voltage_loads"

#: Rounds of the power flow before the loads are said not to settle. A round takes the error
#: down by the part of a load's change that its own voltage gives back, a few percent far from
#: the nose of the network and all of it at the nose.
MOST_ROUNDS = 60


@dataclass(frozen=True)
class VoltageLoads:
    """The loads with a ``ZIP`` of a System, and their parts at 1 pu, per unit of the system."""

    buses: list[int | str]
    pq: list[int | str]
    zip: list[int | str]
    #: One row for each load: constant impedance, constant current, constant power.
    p: Any
    q: Any
    #: The parameters of each ``PQ`` and ``ZIP`` as they were before a power flow wrote what the
    #: load draws in their place, by model and idx.
    given: dict[tuple[str, str], dict[str, float]] = field(default_factory=dict)


def hold_voltage_loads(
    ss: Any, loads: list[tuple[int | str, int | str, int | str, list[float], list[float]]]
) -> None:
    """Keep on ``ss`` the bus, ``PQ`` and ``ZIP`` of each load and its parts at 1 pu."""
    if loads:
        buses, pq, splits, p, q = zip(*loads, strict=True)
        setattr(
            ss, _HELD, VoltageLoads(list(buses), list(pq), list(splits), np.array(p), np.array(q))
        )


def voltage_loads(ss: Any) -> VoltageLoads | None:
    """The loads :func:`hold_voltage_loads` kept on ``ss``."""
    found: VoltageLoads | None = getattr(ss, _HELD, None)
    return found


def _keep_what_was_given(ss: Any, loads: VoltageLoads) -> None:
    shares = [f"k{letter}{own}" for letter in "pq" for own in "zip"]
    for model, devices, params in (("PQ", loads.pq, ["p0", "q0"]), ("ZIP", loads.zip, shares)):
        for param in params:
            values = getattr(ss, model).get(param, devices, attr="v")
            for idx, value in zip(devices, values, strict=True):
                loads.given.setdefault((model, str(idx)), {})[param] = float(value)


def loads_as_given(ss: Any) -> dict[tuple[str, str], dict[str, float]]:
    """What the case says of each load a power flow has put at what it draws, by model and idx."""
    loads = voltage_loads(ss)
    return {} if loads is None else loads.given


def _set_at_the_voltage(ss: Any, loads: VoltageLoads) -> float:
    """Hold each load at what it draws at the voltage of its bus; the largest change, in pu."""
    if not loads.given:
        _keep_what_was_given(ss, loads)
    v = np.asarray(ss.Bus.get("v", loads.buses), dtype=float)
    at = np.stack((v**2, v, np.ones_like(v)), axis=1)
    largest = 0.0
    for letter, parts in (("p", loads.p), ("q", loads.q)):
        drawn = parts * at
        power = drawn.sum(axis=1)
        before = np.asarray(ss.PQ.get(f"{letter}0", loads.pq), dtype=float)
        largest = max(largest, float(np.max(np.abs(power - before))))
        ss.PQ.set(f"{letter}0", loads.pq, value=power, attr="v")
        whole = np.where(power == 0.0, 1.0, power)
        for own, column in zip("zip", drawn.T, strict=True):
            ss.ZIP.set(f"k{letter}{own}", loads.zip, value=100.0 * column / whole, attr="v")
    return largest


def solve_with_voltage_loads(ss: Any, solve: Callable[[], None]) -> bool:
    """Call ``solve``, a run of the power flow of ``ss``, until its loads have settled.

    Whether they did, which is always so on a System with no such load. A run that does not
    converge ends it. The iterations of every round are counted.
    """
    solve()
    loads = voltage_loads(ss)
    if loads is None:
        return True
    tolerance = min(float(ss.PFlow.config.tol), 1e-6)
    for _ in range(MOST_ROUNDS):
        if not bool(getattr(ss.PFlow, "converged", False)):
            return True
        if _set_at_the_voltage(ss, loads) <= tolerance:
            return True
        before = int(getattr(ss.PFlow, "niter", 0))
        solve()
        ss.PFlow.niter += before
    return False


__all__ = [
    "VoltageLoads",
    "hold_voltage_loads",
    "loads_as_given",
    "solve_with_voltage_loads",
    "voltage_loads",
]
