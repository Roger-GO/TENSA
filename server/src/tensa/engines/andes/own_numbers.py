"""What ANDES puts into its equations that the case does not say, taken out again.

* ``Line`` adds 1e-8 pu to every resistance and reactance, so that one of zero can be divided by.
  On a short line that is a part in a thousand of its impedance. A line that has an impedance
  gets back what is added, and one that has none keeps it.
* ``PQ`` turns a load into a constant impedance in the power flow where its bus is outside 0.8 to
  1.2 pu. A load of a case is one of constant power there, in every engine, unless the case gives
  it such a range itself (``vmin`` and ``vmax``).

Both are done on the values ``setup()`` has converted. What the System was given stays as it was,
so a table or a file has the numbers of the case.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import numpy as np

#: What ``Line`` adds to ``r`` and to ``x`` (``Line.yhk``).
ADDED = 1e-8
#: Voltages no bus reaches, in per unit. ANDES divides by the square of each.
_NEVER = {"vmin": -1.0, "vmax": 1.0e6}
#: The attribute of a System with the loads whose range is ANDES's own.
_WITHOUT = "tensa_loads_without_a_range"


def note_loads(ss: Any, without: Iterable[tuple[int | str, str]]) -> None:
    """Keep on ``ss`` the loads the case gives no ``vmin`` or no ``vmax``, by idx and name."""
    setattr(ss, _WITHOUT, list(without))


def take_out(ss: Any) -> None:
    """Take both out of a System that is being set up, once its values are converted."""
    line = ss.Line
    if line.n:
        r, x = (np.array(param.v, dtype=float) for param in (line.r, line.x))
        has = np.hypot(r, x) > ADDED
        line.r.v, line.x.v = np.where(has, r - ADDED, r), np.where(has, x - ADDED, x)
    for idx, own in getattr(ss, _WITHOUT, []):
        ss.PQ.params[own].v[ss.PQ.idx2uid(idx)] = _NEVER[own]


__all__ = ["ADDED", "note_loads", "take_out"]
