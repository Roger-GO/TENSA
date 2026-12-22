"""How full a branch is, by the one definition every engine's answer uses.

The packages behind the engines each have their own: VeraGrid's is a complex number over
the from end alone, pandapower's is a current over the rated current. A loading that is to
be compared, or held to one limit, is worked out here from the flows instead.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import numpy as np


def loading_pct(
    rate_mva: float | None,
    p_from: float | None,
    q_from: float | None,
    p_to: float | None,
    q_to: float | None,
) -> float | None:
    """The larger apparent power of the two ends over the rating, in percent.

    ``None`` for a branch with no rating or no flow. A reactive power of ``None`` (a DC
    power flow has none) leaves the active power over the rating.
    """
    if rate_mva is None or rate_mva <= 0.0 or p_from is None or p_to is None:
        return None
    largest = max(math.hypot(p_from, q_from or 0.0), math.hypot(p_to, q_to or 0.0))
    return 100.0 * largest / rate_mva if math.isfinite(largest) else None


def dc_loading_pct(rates_mva: Sequence[float | None], flows_mw: Any) -> Any:
    """:func:`loading_pct` of many DC flows at once: the last axis of ``flows_mw`` goes by
    ``rates_mva``, and what has no loading is not a number."""
    rates = np.array([np.nan if rate is None or rate <= 0.0 else rate for rate in rates_mva])
    return 100.0 * np.abs(flows_mw) / rates
