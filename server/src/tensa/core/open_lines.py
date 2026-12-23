"""Lines that are out of service when a time-domain run starts, and may be closed in it.

ANDES 2.0.0 works a line's series admittance out once, before the power flow, with the
line's status in it (``Line.yhk`` is ``u / (r + jx)``), and never again. A line that starts out
of service has none for good: closing it in a run brings its charging back and leaves its two
ends unconnected, without a word. The line's equations carry the status by themselves (``ue``),
so an admittance that stands while the line is open changes nothing.
"""

from __future__ import annotations

from typing import Any

import numpy as np


def give_open_lines_their_admittance(system: Any) -> None:
    """Write the series admittance of every line that ANDES left at zero for being open."""
    line = system.Line
    if not line.n:
        return
    open_ = np.asarray(line.yhk.v) == 0
    if not open_.any():
        return
    # The two small terms are ANDES's own, which it adds for a branch with no impedance.
    series = 1.0 / ((np.asarray(line.r.v) + 1e-8) + 1j * (np.asarray(line.x.v) + 1e-8))
    line.yhk.v[open_] = series[open_]
    line.ghk.v[open_] = series.real[open_]
    line.bhk.v[open_] = series.imag[open_]


__all__ = ["give_open_lines_their_admittance"]
