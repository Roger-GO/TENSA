"""No step of a run ends on a voltage that cannot be.

The power a bus takes and gives is written as its voltage times something, so a voltage of zero
satisfies ANDES's equations at any bus whose loads are impedances, whatever its neighbours do. A
negative magnitude does as well, with the angle half a turn off. Neither can be: a bus that is
joined to buses with a voltage has one, unless a fault holds it down. Newton's method lands on
such a root after a jump of the network (a fault cleared, a line tripped) or when the machines
lose step, stays on it for the rest of the run, and ANDES reports the run as solved.

:func:`keep_voltages_sound` looks at every step as it is solved. One that ends on such a root is
solved again from the voltages its neighbours give the bus, and when that does not help it is not
taken: ANDES then tries a shorter one, and ends the run, not converged, when there is none.
"""

from __future__ import annotations

import logging
from typing import Any

import numpy as np
from numpy.typing import NDArray

_DONE = "_tensa_keeps_voltages_sound"
#: A magnitude under this, per unit, is the root at zero. A bolted fault leaves more than that.
_ZERO = 1e-6
#: A neighbour with less than this does not say that a bus must have a voltage.
_LIVE = 1e-3
#: The least magnitude tried where the neighbours cancel out.
_FLOOR = 0.2
#: Integrators that keep no history of their own steps, so that one can be solved again.
_AGAIN = ("Trapezoid", "BackEuler")

_logger = logging.getLogger("tensa.notice")


def _held_down(system: Any) -> NDArray[np.bool_]:
    """The buses a fault is on now."""
    held = np.zeros(system.Bus.n, dtype=bool)
    fault = system.Fault
    if fault.n:
        on = np.broadcast_to(np.asarray(fault.uf.v, dtype=float), (fault.n,)) != 0.0
        held[np.asarray(system.Bus.idx2uid(fault.bus.v), dtype=int)[on]] = True
    return held


def _joined(system: Any) -> tuple[Any, Any, Any]:
    """The ends of every line in service and its admittance."""
    line = system.Line
    if not line.n:
        none = np.zeros(0, dtype=int)
        return none, none, np.zeros(0)
    on = np.asarray(line.u.v, dtype=float) > 0.0
    one, other = (
        np.asarray(system.Bus.idx2uid(end.v), dtype=int)[on] for end in (line.bus1, line.bus2)
    )
    series = np.asarray(line.r.v, dtype=float) + 1j * np.asarray(line.x.v, dtype=float)
    return one, other, 1.0 / (series[on] + 1e-8 * (1 + 1j))


def _impossible(system: Any) -> NDArray[np.bool_]:
    """The buses whose voltage is zero or below with a neighbour that has one and no fault."""
    size = np.asarray(system.dae.y[np.asarray(system.Bus.v.a)], dtype=float)
    low = size < _ZERO
    if not low.any():
        return low
    low &= (np.asarray(system.Bus.u.v, dtype=float) > 0.0) & ~_held_down(system)
    one, other, _admittance = _joined(system)
    live = np.abs(size) > _LIVE
    beside = np.zeros(len(size), dtype=bool)
    beside[one[live[other]]] = True
    beside[other[live[one]]] = True
    return low & (beside | (size < -_ZERO))


def _from_the_neighbours(system: Any, y: Any, floor: float) -> Any:
    """``y`` with the voltage of each impossible bus as the buses beside it give it."""
    at_v, at_a = np.asarray(system.Bus.v.a), np.asarray(system.Bus.a.a)
    size, angle = np.asarray(y[at_v], dtype=float), np.asarray(y[at_a], dtype=float)
    volts = size * np.exp(1j * angle)
    lost = np.flatnonzero((np.abs(size) < _ZERO) & ~_held_down(system))
    guess = np.array(y)
    if lost.size:
        place = np.full(len(size), -1)
        place[lost] = np.arange(lost.size)
        matrix = np.eye(lost.size, dtype=complex) * 1e-9
        drive = np.zeros(lost.size, dtype=complex)
        one, other, admittance = _joined(system)
        for near, far in ((one, other), (other, one)):
            mine = place[near] >= 0
            np.add.at(matrix, (place[near[mine]], place[near[mine]]), admittance[mine])
            both = mine & (place[far] >= 0)
            np.add.at(matrix, (place[near[both]], place[far[both]]), -admittance[both])
            fed = mine & (place[far] < 0)
            np.add.at(drive, place[near[fed]], admittance[fed] * volts[far[fed]])
        volts[lost] = np.linalg.solve(matrix, drive)
    found = np.abs(volts)
    changed = (size < _ZERO) & (found > 0.0)
    guess[at_v[changed]] = np.maximum(found[changed], floor)
    guess[at_a[changed]] = angle[changed] + np.angle(
        volts[changed] * np.exp(-1j * angle[changed])
    )
    return guess


class _Steps:
    """The step of one System's runs, looked at once it is solved."""

    def __init__(self, system: Any, solve: Any) -> None:
        self.system, self.solve = system, solve

    def __call__(self) -> bool:
        system = self.system
        dae, tds = system.dae, system.TDS
        before = (np.array(dae.x), np.array(dae.y), np.array(dae.f))
        if not self.solve():
            return False
        if not _impossible(system).any():
            return True
        for floor in (0.0, _FLOOR) if type(tds.method).__name__ in _AGAIN else ():
            guess = _from_the_neighbours(system, dae.y, floor)
            self._put(before[0], guess, before[2])
            if self.solve() and not _impossible(system).any():
                return True
        names = [str(idx) for idx in np.asarray(system.Bus.idx.v, dtype=object)[_impossible(system)]]
        self._put(*before)
        tds.converged = False
        _logger.debug("a step to t = %g was not taken: no voltage at %s", dae.t, names)
        return False

    def _put(self, x: Any, y: Any, f: Any) -> None:
        dae = self.system.dae
        dae.x[:], dae.y[:], dae.f[:] = x, y, f
        self.system.vars_to_models()


def keep_voltages_sound(system: Any) -> None:
    """Have every step of ``system``'s runs looked at. Asked before every run, it acts once."""
    if getattr(system, _DONE, None) is None:
        steps = _Steps(system, system.TDS.itm_step)
        system.TDS.itm_step = steps
        setattr(system, _DONE, steps)


__all__ = ["keep_voltages_sound"]
