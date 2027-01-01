"""The limits ANDES moves when it sets the models of a System to its power flow.

Many limiters of ANDES take the value they start from as their limit where that value is beyond it
(``adjust_upper``, ``adjust_lower``), so the run stands still at a point the case does not allow.
ANDES says so in its log alone. Here each limiter of a System that is about to be set notes what it
moves.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np

from tensa.engines.andes.stand_ins import stand_ins
from tensa.engines.beyond_limits import Beyond, said_of_starts
from tensa.engines.language.held import HeldCase
from tensa.engines.language.plain import unit_of

#: Where a System keeps what its limiters moved.
_MOVED = "tensa_moved_limits"

#: A start within this part of the limit is on it.
_NEAR = 1e-4


def watch_limits(ss: Any) -> None:
    """Have the limiters of ``ss``, whose models are not set yet, note the limits they move."""
    moved: list[tuple[str, str, bool, float | None, float | None]] = []
    setattr(ss, _MOVED, moved)
    for model in ss.models.values():
        if not model.n:
            continue
        for limiter in model.discrete.values():
            own = getattr(limiter, "_show_adjust", None)
            if own is not None:
                limiter._show_adjust = _noting(limiter, model, own, moved)


def _noting(limiter: Any, model: Any, own: Any, moved: list[Any]) -> Any:
    def show(val: Any, old_limit: Any, mask: Any, limit_name: str, adjusted: bool = True) -> None:
        if adjusted:
            upper = limit_name == limiter.upper.name
            limit = limiter.upper if upper else limiter.lower
            starts = np.broadcast_to(np.asarray(val, dtype=float), np.shape(mask))
            limits = np.broadcast_to(np.asarray(old_limit, dtype=float), np.shape(mask))
            for at in map(int, np.flatnonzero(mask)):
                start, old = float(starts[at]), float(limits[at])
                if abs(start - old) <= _NEAR * max(abs(old), 1.0):
                    continue
                own_units = _own(limit, model, at, start, old)
                moved.append((model.class_name, str(model.idx.v[at]), upper, *own_units))
        own(val, old_limit, mask, limit_name, adjusted=adjusted)

    return show


def _own(
    limit: Any, model: Any, at: int, start: float, old: float
) -> tuple[float | None, float | None]:
    """The start and the limit in the units the case gives the limit in, or nothing where the
    limit is one ANDES works out. A limit that is a parameter handed on is that parameter."""
    given = getattr(limit, "vin", None)
    if given is None or np.ndim(given) != 1:
        same = [p for p in model.num_params.values() if np.ndim(p.v) == 1 and p.v[at] == old]
        if len(same) != 1:
            return None, None
        limit = same[0]
    coefficient = getattr(limit, "pu_coeff", None)
    scale = 1.0 if coefficient is None or np.ndim(coefficient) != 1 else float(coefficient[at])
    return (start / scale, old / scale) if scale else (None, None)


def notes_on_limits(ss: Any, held: HeldCase) -> list[str]:
    """What the run or the analysis of ``ss`` says of the limits ANDES moved for its start."""
    here: Mapping[str, tuple[str, int | str]] = {
        **held.handles, **stand_ins(held.document, held.handles)
    }  # fmt: skip
    keys = {(model, str(idx)): key for key, (model, idx) in here.items()}
    found = []
    for model, idx, upper, start, limit in getattr(ss, _MOVED, []):
        key = keys.get((model, idx))
        if key is None:
            continue
        kind = getattr(held.records.get(key), "kind", model)
        name = f"the {kind} of {unit_of(key, held.records) or key}"
        found.append(Beyond(name, upper, start, limit))
    return said_of_starts(
        found, "ANDES moves the limit to where the model starts, for this answer only."
    )


__all__ = ["notes_on_limits", "watch_limits"]
