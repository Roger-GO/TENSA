"""How full a branch is, by the one definition every engine's answer uses.

The packages behind the engines each have their own: VeraGrid's is a complex number over
the from end alone, pandapower's is a current over the rated current. A loading that is to
be compared, or held to one limit, is worked out here from the flows instead.
"""

from __future__ import annotations

import math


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
