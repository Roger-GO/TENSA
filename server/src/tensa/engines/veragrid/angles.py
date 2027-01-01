"""The angles of VeraGrid's DC optimisations: the limits of the case and none of VeraGrid's own.

VeraGrid keeps the angle of every bus within one turn of zero, which no case asks for and which
ends a dispatch short of the cheapest where long lines without a rating carry much. It holds the
limits across a line only when it is told to.
"""

from __future__ import annotations

import math
from typing import Any

from tensa.engines.case_doc import CaseDocument
from tensa.engines.veragrid.keymap import KeyMap

#: Far past any angle a network comes to, in rad. VeraGrid takes no infinity here.
_FREE_RAD = 1.0e4


def hold_angles(grid: Any, keys: KeyMap, document: CaseDocument, *, losses: bool = False) -> bool:
    """Put the case's limits of the angle on ``grid``, and say whether a line has one.

    The approximate losses of a branch are worked out between the ends of the angles, which
    then stay as VeraGrid has them.
    """
    if not losses:
        for bus in grid.buses:
            bus.angle_min, bus.angle_max = -_FREE_RAD, _FREE_RAD
    held = False
    for record in document.lines:
        line = keys.branches.get(record.key)
        # One between two nominal voltages is a transformer of VeraGrid, which has no limit.
        if line is None or not hasattr(line, "angle_min"):
            continue
        low, high = record.angle_min_deg, record.angle_max_deg
        line.angle_min = -_FREE_RAD if low is None else math.radians(low)
        line.angle_max = _FREE_RAD if high is None else math.radians(high)
        held = held or (line.active and not (low is None and high is None))
    return held


__all__ = ["hold_angles"]
