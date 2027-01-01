"""Where ANDES's solver starts from at the instant a fault is cleared.

The network jumps when a fault goes: the voltages come back at once, and Newton's method has to
find them from a guess. ANDES's ``Fault`` gives it the algebraic variables of the instant before
the fault, all but the bus angles (``clear_fault`` writes ``dae.y`` from the first voltage on),
which stay as the fault left them. Behind lines with as much resistance as reactance, as in
distribution, the angle of a bus near the fault is tens of degrees off, and a sound voltage at a
wrong angle is a guess Newton does not come back from: the run ends on the clearing time, "not
converged", on a system that rides the fault through.

:func:`start_from_before_the_fault` puts the angles back too. The machines have moved on during
the fault, so each bus is turned by what the machines near it have moved: the angles that a DC
network takes when they are what drives it. It changes where the solver starts and nothing of
what it solves.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np
from numpy.typing import NDArray

#: Marks a System whose faults are looked after already.
_DONE = "_tensa_starts_from_before_the_fault"
#: The tie of a machine whose reactance is not known, per unit of the system base.
_TIE = 1.0 / 0.3
#: Holds a bus that no machine reaches where it was.
_LOOSE = 1e-9


def _rotors(system: Any) -> tuple[NDArray[np.int_], NDArray[np.int_], NDArray[np.float64]]:
    """The place of each machine's angle among the states, the bus it is on, and its tie to it."""
    places, buses, ties = [], [], []
    for model in system.models.values():
        delta = getattr(model, "states", {}).get("delta")
        bus = getattr(model, "bus", None)
        if delta is None or bus is None or not model.n or len(delta.a) != model.n:
            continue
        on = np.asarray(model.u.v, dtype=float) > 0.0
        reactance = getattr(getattr(model, "xd1", None), "v", None)
        tie = np.full(model.n, _TIE)
        if reactance is not None:
            sound = np.asarray(reactance, dtype=float) > 0.0
            tie[sound] = 1.0 / np.asarray(reactance, dtype=float)[sound]
        places.append(np.asarray(delta.a)[on])
        buses.append(np.asarray(system.Bus.idx2uid(bus.v), dtype=int)[on])
        ties.append(tie[on])
    if not places:
        return np.zeros(0, dtype=int), np.zeros(0, dtype=int), np.zeros(0)
    return np.concatenate(places).astype(int), np.concatenate(buses), np.concatenate(ties)


def _turned(system: Any, buses: Any, ties: Any, moved: Any) -> NDArray[np.float64]:
    """How far each bus turns when the machines have moved by ``moved``, in rad."""
    from scipy.sparse import coo_matrix  # type: ignore[import-untyped]
    from scipy.sparse.linalg import spsolve  # type: ignore[import-untyped]

    count = system.Bus.n
    if not np.any(moved):
        return np.zeros(count)
    line = system.Line
    on = np.asarray(line.u.v, dtype=float) > 0.0 if line.n else np.zeros(0, dtype=bool)
    one, other = (
        np.asarray(system.Bus.idx2uid(end.v), dtype=int)[on] if line.n else np.zeros(0, dtype=int)
        for end in (line.bus1, line.bus2)
    )
    size = np.hypot(np.asarray(line.r.v, dtype=float), np.asarray(line.x.v, dtype=float))[on]
    weight = 1.0 / np.maximum(size, 1e-6)
    every = np.arange(count)
    matrix = coo_matrix(
        (
            np.concatenate([weight, weight, -weight, -weight, ties, np.full(count, _LOOSE)]),
            (
                np.concatenate([one, other, one, other, buses, every]),
                np.concatenate([one, other, other, one, buses, every]),
            ),
        ),
        shape=(count, count),
    )
    drive = np.bincount(buses, weights=ties * moved, minlength=count)
    turned = np.asarray(spsolve(matrix.tocsc(), drive), dtype=float)
    return np.where(np.isfinite(turned), turned, 0.0)


class _Faults:
    """The two callbacks of a System's faults, with the angles before the fault beside them."""

    def __init__(self, system: Any) -> None:
        self.system = system
        self.angles: NDArray[np.float64] | None = None
        self.rotors: NDArray[np.float64] | None = None

    def apply(self, is_time: Any) -> Any:
        fault, dae = self.system.Fault, self.system.dae
        if np.any((np.asarray(is_time) != 0) & (np.asarray(fault.u.v) != 0)):
            self.angles = np.array(dae.y[np.asarray(self.system.Bus.a.a)])
            self.rotors = np.array(dae.x[_rotors(self.system)[0]])
        return fault.apply_fault(is_time)

    def clear(self, is_time: Any) -> Any:
        system = self.system
        acted = system.Fault.clear_fault(is_time)
        if acted and self.angles is not None and system.Fault.config.restore:
            places, buses, ties = _rotors(system)
            now = np.asarray(system.dae.x[places], dtype=float)
            before = self.rotors
            moved = (
                now - before if before is not None and before.shape == now.shape else np.zeros(len(now))
            )
            system.dae.y[np.asarray(system.Bus.a.a)] = self.angles + _turned(system, buses, ties, moved)
        return acted


def start_from_before_the_fault(system: Any) -> None:
    """Have every fault of ``system`` put the bus angles back when it is cleared. Asked before
    every run, it acts once: a fault that one run applies can be cleared by the next."""
    if getattr(system, _DONE, None) is not None or not system.Fault.n:
        return
    faults = _Faults(system)
    apply: Callable[[Any], Any] = faults.apply
    system.Fault.tf.callback, system.Fault.tc.callback = apply, faults.clear
    setattr(system, _DONE, faults)


__all__ = ["start_from_before_the_fault"]
