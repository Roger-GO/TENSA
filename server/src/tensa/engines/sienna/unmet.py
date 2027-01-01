"""The load Sienna's operation could not meet, and the generation it could not do without.

A problem that has no solution is solved again with a slack at the balance of every bus
(``_uc_json`` and ``_sim_json`` of ``TensaSiennaOps.jl``), so its answer says how much is
missing, where and when. This module puts that in words.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any

from tensa.engines.unserved import where_and_when


def _what(rows: list[Mapping[str, Any]], step_h: float, buses: Mapping[int, str]) -> tuple[float, str]:
    """The energy of ``rows`` in MWh, with where, as far as it is known, and when they are."""
    times = [datetime.fromisoformat(str(row["time"])) for row in rows]
    start = datetime.combine(min(times).date(), datetime.min.time()) if times else datetime.min
    return where_and_when(
        [
            (buses.get(row["bus"]) if row.get("bus") is not None else None,
             (time - start).total_seconds() / 3600, float(row["value"]))
            for row, time in zip(rows, times, strict=True)
        ],
        step_h,
    )  # fmt: skip


def unmet(
    slacks: Iterable[Mapping[str, Any]], step_h: float, buses: Mapping[int, str]
) -> tuple[float, float, list[str]]:
    """The load not served and the generation beyond the load, in MWh, and what to say of them.
    ``buses`` gives the key of each bus by its number."""
    rows = [row for row in slacks if float(row["value"]) > 0.0]
    short, lacks = _what([row for row in rows if "BalanceSlackUp" in str(row["variable"])], step_h, buses)
    over, spills = _what([row for row in rows if "BalanceSlackDown" in str(row["variable"])], step_h, buses)
    said = []
    if short:
        said.append(
            f"{short:.4g} MWh of load are not served{lacks}: the units, or the branches that lead "
            "there, cannot give more. The cost does not have them in it."
        )
    if over:
        said.append(
            f"{over:.4g} MWh are generated beyond the load{spills}: the units that must run "
            "cannot go down further."
        )
    return short, over, said


__all__ = ["unmet"]
