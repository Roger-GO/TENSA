"""The units ANDES runs without a dynamic model because their own were left out.

ANDES keeps the static generator of such a unit in a run, and that holds the voltage of its bus
whatever it takes, and at the reference bus the angle as well. That is an infinite source and not
the unit. Here the generator gives the power of the power flow instead, by the rule every engine
follows (``left_without.py``).

The generator stays in service, so a trip of the unit acts on it as before. Its limiters have a
branch that holds the output at a limit. That branch is taken for the whole run, with the power the
rule gives at the voltage of the moment as the limit, and the slope of the power with the voltage
goes into the Jacobian, which ANDES's own equations have none of.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

import numpy as np

from tensa.engines.case_doc import GeneratorRecord
from tensa.engines.left_without import part_given, said_of_units, slope_of_part

Handle = tuple[str, int | str]

#: Where a System keeps the units, each with the model and the idx of its static generator.
_LEFT = "tensa_units_without_models"
#: Where it keeps what :func:`give_their_power` put on it.
_GIVING = "tensa_gives_their_power"


@dataclass
class _Unit:
    model: Any
    at: int
    bus: Any
    p: float
    q: float
    v0: float


def keep_units_without_models(ss: Any, units: Iterable[tuple[GeneratorRecord, Handle]]) -> None:
    """Keep on ``ss`` the units whose models ANDES does not have, each with its generator there."""
    setattr(ss, _LEFT, list(units))


def notes_on_units(ss: Any) -> list[str]:
    """What the run or the analysis of ``ss`` says of its units without models."""
    return said_of_units(unit for unit, _handle in getattr(ss, _LEFT, []) if unit.in_service)


class _Powers:
    """What is written on a System in every evaluation of its equations in a run."""

    def __init__(self, ss: Any, units: list[_Unit]) -> None:
        self.ss, self.units = ss, units
        self._g_update, self._j_update = ss.g_update, ss.j_update
        ss.g_update, ss.j_update = self.g_update, self.j_update

    def _voltage(self, unit: _Unit) -> float:
        return float(self.ss.dae.y[self._row(unit)])

    def _row(self, unit: _Unit) -> int:
        """The place of the voltage of its bus, which moves when a run starts."""
        return int(self.ss.Bus.v.a[self.ss.Bus.idx2uid(unit.bus)])

    def g_update(self, models: Any) -> None:
        for unit in self.units:
            part = part_given(self._voltage(unit), unit.v0)
            held = [("qlim", unit.model.qmax, unit.q * part)]
            if hasattr(unit.model, "plim"):
                held.append(("plim", unit.model.pmax, unit.p * part))
            else:
                unit.model.p.v[unit.at] = unit.p * part
            for name, limit, value in held:
                limiter = getattr(unit.model, name)
                limiter.zi[unit.at], limiter.zl[unit.at], limiter.zu[unit.at] = 0.0, 0.0, 1.0
                limit.v[unit.at] = value
        self._g_update(models)

    def j_update(self, models: Any, info: Any = None) -> None:
        self._j_update(models, info=info)
        rows, columns, values = [], [], []
        for unit in self.units:
            slope = slope_of_part(self._voltage(unit), unit.v0) * float(unit.model.ue.v[unit.at])
            if slope == 0.0:
                continue
            own = unit.model
            p_row, sign = (own.p.a, 1.0) if hasattr(own, "plim") else (own.a.a, -1.0)
            rows += [int(p_row[unit.at]), int(own.q.a[unit.at])]
            columns += [self._row(unit)] * 2
            values += [sign * slope * unit.p, slope * unit.q]
        if values:
            from andes.shared import spmatrix

            size = self.ss.dae.m
            self.ss.dae.gy += spmatrix(values, rows, columns, (size, size), "d")


def give_their_power(ss: Any) -> None:
    """Have the units without models of ``ss``, which is at its power flow, give the power they
    have there in the run or the analysis that follows. A second call changes nothing."""
    left = getattr(ss, _LEFT, [])
    if not left or getattr(ss, _GIVING, None) is not None:
        return
    units = []
    for _record, (name, idx) in left:
        model = ss.models[name]
        at = int(model.idx2uid(idx))
        if not model.ue.v[at]:
            continue
        # A param that every device shares one value of is one number read many times.
        for limit in (model.qmax, model.pmax):
            limit.v = np.array(limit.v, dtype=float)
        bus = model.bus.v[at]
        volts = float(ss.Bus.get(src="v", idx=bus, attr="v"))
        units.append(_Unit(model, at, bus, float(model.p.v[at]), float(model.q.v[at]), volts))
    setattr(ss, _GIVING, _Powers(ss, units))


__all__ = ["give_their_power", "keep_units_without_models", "notes_on_units"]
