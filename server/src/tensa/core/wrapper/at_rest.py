"""What to say of a dynamic analysis whose models could not take up the power flow.

A run and the modes of a system both start where the power flow left it. ANDES sets each model to
that point and then checks that nothing moves there. Where something does, the numbers that follow
are not those of the case, and the user has to know which element to look at.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING, Any

import numpy as np

from tensa.engines.andes.stand_ins import stand_ins
from tensa.engines.case_doc import BusRecord, DeviceRecord, GeneratorRecord
from tensa.engines.language.held import HeldCase
from tensa.engines.language.plain import unit_of

if TYPE_CHECKING:
    from andes.system import System

_MOST = 3


def checked_residuals(ss: System) -> np.ndarray:
    """A copy of ``dae.fg`` as ``TDS.test_init()`` judges it: with the
    differential equations ANDES does not check at initialisation
    (``System.no_check_init``) at zero. The test zeroes them in place; with the
    test off they still hold whatever ``init()`` left there."""
    fg = np.array(ss.dae.fg, dtype=float)
    unchecked = list(getattr(ss, "no_check_init", None) or [])
    if unchecked:
        fg[unchecked] = 0.0
    return fg


def unsettled(ss: System) -> np.ndarray:
    """The places in ``dae.fg`` of the equations that do not hold at the start, NaN last."""
    fg = checked_residuals(ss)
    return np.hstack(
        [np.ravel(np.where(abs(fg) >= ss.TDS.config.tol)), np.ravel(np.where(np.isnan(fg)))]
    )


def reactive_outputs(ss: System) -> dict[str, float]:
    """The reactive power of each unit in MVAr, by idx, of a System at its power flow. A dynamic
    model that takes over from its unit leaves nothing of it to read later."""
    base = float(ss.config.mva)
    return {
        str(idx): base * float(q)
        for model in (ss.PV, ss.Slack)
        for idx, q in zip(model.idx.v, model.q.v, strict=True)
    }


def not_at_rest(ss: System, held: HeldCase, gives: Mapping[str, float]) -> str | None:
    """What to say of a System that does not stand still at its power flow; ``None`` for one that
    does. To be asked before its first step, which writes over what the check left. ``gives`` is
    what :func:`reactive_outputs` said before the models were set."""
    if ss.TDS.test_ok is not False:
        return None
    who = _who(ss, held)
    said = "The dynamic models do not start at rest, so the values that follow cannot be relied on"
    if who:
        said += f": {_listed([_name(held.records[key]) for key in who])} cannot take up what the power flow gives"
    return ". ".join([said, *_past_their_limits(held, who, gives)]) + "."


def _who(ss: System, held: HeldCase) -> list[str]:
    """The devices with an equation that does not hold, by key. Where the balance of a bus alone
    does not, those are the units on it that have a dynamic model."""
    here = {**held.handles, **stand_ins(held.document, held.handles)}
    keys = {(model, str(idx)): key for key, (model, idx) in here.items()}
    states = int(ss.dae.n)
    found: dict[str, None] = {}
    for place in unsettled(ss):
        at = int(place)
        entry = ss.dae.x_map.get(at) if at < states else ss.dae.y_map.get(at - states)
        if entry is None:
            continue
        model, var = entry
        row = np.ravel(np.where(np.asarray(var.a) == (at if at < states else at - states)))
        if row.size and (key := keys.get((model.class_name, str(model.idx.v[int(row[0])])))):
            found[key] = None
    devices = [key for key in found if isinstance(held.records.get(key), DeviceRecord)]
    if devices:
        return devices
    modelled = {unit_of(device.key, held.records) for device in held.document.devices}
    buses = {record.number for key in found if isinstance(record := held.records.get(key), BusRecord)}
    units = [u.key for u in held.document.generators if u.bus in buses and u.key in modelled]
    return units or list(found)


def _past_their_limits(held: HeldCase, who: Iterable[str], gives: Mapping[str, float]) -> list[str]:
    """The units of ``who`` the power flow has give more or less reactive power than they can."""
    said = []
    for key in dict.fromkeys(unit_of(key, held.records) or key for key in who):
        unit = held.records.get(key)
        if not isinstance(unit, GeneratorRecord):
            continue
        given = gives[str(held.handles[key][1])]
        for limit, past in ((unit.q_min_mvar, given < (unit.q_min_mvar or 0.0)),
                            (unit.q_max_mvar, given > (unit.q_max_mvar or 0.0))):  # fmt: skip
            if limit is not None and past and not math.isclose(given, limit, abs_tol=1e-3):
                said.append(
                    f"The power flow has {_name(unit)} give {given:.4g} MVAr, and its limit is "
                    f"{limit:g} MVAr: change its voltage set point or the limit"
                )
    return said


def _name(record: Any) -> str:
    """``the ESD1 Battery (gen:5-1/renewable)``, or ``Solar (gen:5-1)`` of what is no device."""
    kind = f"the {record.kind} " if isinstance(record, DeviceRecord) else ""
    return kind + (f"{record.name} ({record.key})" if record.name else str(record.key))


def _listed(keys: list[str]) -> str:
    more = len(keys) - _MOST
    return ", ".join(keys[:_MOST]) + (f" and {more} more" if more > 0 else "")


__all__ = ["checked_residuals", "not_at_rest", "reactive_outputs", "unsettled"]
