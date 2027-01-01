"""Whether the machines of a time-domain run on ANDES are still in step.

ANDES ends a run when the rotor angles of any two machines are more than
``TDS.config.ddelta_limit`` apart. It reads the angle of every machine of the largest island,
whether the machine is in service or not, so it also ends runs in which nothing is unstable: a
machine that has tripped keeps the angle it had while the frequency carries the others away from
it. In an island that is not the largest it sees nothing.

:func:`judge_machines_in_step` puts in its place a check that compares the machines in service
within each island. ``fell_out`` says what ended a run.
"""

from __future__ import annotations

from typing import Any

import numpy as np

_KEPT = "_tensa_in_step"


class _InStep:
    def __init__(self, system: Any) -> None:
        self.system = system
        self.said: str | None = None
        self._sets: Any = None
        self._island: Any = None

    def _islands(self) -> Any:
        """The island of each bus, by its place. ANDES finds them again after an event."""
        bus = self.system.Bus
        if self._island is None or self._sets is not bus.island_sets:
            self._sets = bus.island_sets
            # A bus that is in no set is on its own; with no set at all the buses are one network.
            self._island = -1 - np.arange(bus.n)
            for number, members in enumerate(bus.island_sets or [range(bus.n)]):
                self._island[list(members)] = number
        return self._island

    def __call__(self) -> bool:
        system = self.system
        if not system.TDS.config.criteria:
            return True
        buses: list[Any] = []
        angles: list[Any] = []
        islands: list[Any] = []
        for model in system.SynGen.models.values():
            if not model.n:
                continue
            on = np.asarray(model.ue.v if hasattr(model, "ue") else model.u.v, dtype=float) > 0.0
            place = np.asarray(system.Bus.idx2uid(model.bus.v), dtype=int)
            buses += [bus for bus, runs in zip(model.bus.v, on, strict=True) if runs]
            angles.append(np.asarray(system.dae.x[model.delta.a], dtype=float)[on])
            islands.append(self._islands()[place[on]])
        if len(buses) < 2:
            return True
        angle, island = np.concatenate(angles), np.concatenate(islands)
        limit = float(system.TDS.config.ddelta_limit)
        for number in np.unique(island):
            here = np.flatnonzero(island == number)
            ahead, behind = here[np.argmax(angle[here])], here[np.argmin(angle[here])]
            if np.rad2deg(angle[ahead] - angle[behind]) >= limit:
                self.said = (
                    f"The machines fell out of step: at t = {float(system.dae.t):.4g} s the rotor "
                    f"angles of the machines at buses {buses[ahead]} and {buses[behind]} were more "
                    f"than {limit:g} degrees apart, and the run ended there."
                )
                return False
        return True


def judge_machines_in_step(system: Any) -> None:
    """Have ``system``'s next run judged by this check. Asked before every run."""
    kept = getattr(system, _KEPT, None)
    if kept is None:
        kept = _InStep(system)
        setattr(system, _KEPT, kept)
        system.TDS.check_criteria = kept
    kept.said = None


def fell_out(system: Any) -> str | None:
    """What to say of a run that ended because the machines fell out of step."""
    kept = getattr(system, _KEPT, None)
    return None if kept is None else kept.said


__all__ = ["fell_out", "judge_machines_in_step"]
