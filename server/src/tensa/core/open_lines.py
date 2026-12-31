"""Lines ANDES reads by a status that is not the one they have.

A line that is out of service when a time-domain run starts may be closed in it.

ANDES 2.0.0 works a line's series admittance out once, before the power flow, with the
line's status in it (``Line.yhk`` is ``u / (r + jx)``), and never again. A line that starts out
of service has none for good: closing it in a run brings its charging back and leaves its two
ends unconnected, without a word. The line's equations carry the status by themselves (``ue``),
so an admittance that stands while the line is open changes nothing.
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterator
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


@contextlib.contextmanager
def ends_out_of_service_count(system: Any) -> Iterator[None]:
    """Take a line to a bus that is out of service as out of service, in the block.

    ANDES's equations do (``ue``). Its admittance matrix and its state estimation read the
    line's own status ``u``, and join such a bus to the network again.
    """
    line = system.Line
    on = {idx: float(u) for idx, u in zip(system.Bus.idx.v, system.Bus.u.v, strict=True)}
    was = np.array(line.u.v, dtype=float) if line.n else np.zeros(0)
    ends = zip(line.bus1.v, line.bus2.v, strict=True) if line.n else ()
    carries = np.array([on.get(one, 1.0) * on.get(other, 1.0) for one, other in ends])
    if not line.n or np.array_equal(was * carries, was):
        yield
        return
    line.u.v[:] = was * carries
    try:
        yield
    finally:
        line.u.v[:] = was


__all__ = ["ends_out_of_service_count", "give_open_lines_their_admittance"]
