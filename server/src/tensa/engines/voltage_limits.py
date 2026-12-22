"""The bus voltage limits an AC optimal power flow holds, by one rule for every engine.

The case's own limits come first. A case need not give any, and an optimal power flow
without them has no meaning, so the request says what holds at the buses the case is silent
about. Nothing is assumed: with neither, the run is refused.
"""

from __future__ import annotations

import math

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import CaseDocument


def opf_voltage_limits(
    document: CaseDocument, v_min_pu: float | None, v_max_pu: float | None
) -> tuple[dict[int, tuple[float, float]], list[str]]:
    """The lower and upper limit of every bus by number, and what to say about them."""
    limits: dict[int, tuple[float, float]] = {}
    taken = 0
    unlimited: list[str] = []
    for bus in document.buses:
        low = bus.v_min_pu if bus.v_min_pu is not None else v_min_pu
        high = bus.v_max_pu if bus.v_max_pu is not None else v_max_pu
        if low is None or high is None:
            unlimited.append(bus.key)
            continue
        if not (math.isfinite(high) and 0.0 <= low <= high and high > 0.0):
            raise ElementValidationError(
                f"the voltage limits of {bus.key} would be {low:g} to {high:g} pu; the lower "
                "one has to be the smaller and neither can be negative"
            )
        taken += bus.v_min_pu is None or bus.v_max_pu is None
        limits[bus.number] = (low, high)
    if unlimited:
        names = ", ".join(unlimited[:5])
        if len(unlimited) > 5:
            names += f" and {len(unlimited) - 5} more"
        raise ElementValidationError(
            f"the case gives no voltage limits for {names}, which an AC optimal power flow "
            "needs; v_min_pu and v_max_pu set them for the buses without"
        )
    if not taken:
        return limits, []
    return limits, [
        f"The case gives no voltage limits for {taken} of its {len(document.buses)} buses, so "
        f"those of the request hold there."
    ]


__all__ = ["opf_voltage_limits"]
