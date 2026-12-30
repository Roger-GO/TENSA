"""The limits of the angle across a branch, and what is said where an engine holds none.

A MATPOWER case can limit the angle between the two ends of a branch. PowerModels holds the
limit, and so does PowerSimulations for a line that has its two buses to itself. The optimal
power flows of pandapower and VeraGrid have no such constraint, so the same case can cost
less there, and the user is told why.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from tensa.core.own_sheets import read_sheet, write_sheet
from tensa.engines.case_doc import CaseDocument, LineRecord, TransformerRecord

#: The analyses that choose a dispatch on the network and hold no angle limit, by engine.
_HOLDS_NONE = {
    "pandapower": frozenset({"opf", "opf_series"}),
    "veragrid": frozenset(
        {
            "opf", "opf_series", "uc", "sddp", "nodal_capacity",
            "optimal_transfer_capacity", "optimal_transfer_capacity_series",
        }
    ),
}
_SIENNA = frozenset({"opf", "opf_series", "uc", "sim"})


#: The least and the largest angle of the from bus over the to bus, in degrees; None for no limit.
AngleLimit = tuple[float | None, float | None]
SHEET = "TENSA_angle_limits"


def write_angle_limits(path: Path, limits: Mapping[str, AngleLimit]) -> None:
    """Put the limits, by the idx of their branch, in a case file that ANDES wrote."""
    write_sheet(
        path,
        SHEET,
        [
            {"idx": idx, "angle_min_deg": low, "angle_max_deg": high}
            for idx, (low, high) in limits.items()
        ],
    )


def read_angle_limits(path: Path) -> dict[str, AngleLimit]:
    """The limits a case file TENSA saved has, by the idx of the branch."""

    def degrees(value: Any) -> float | None:
        return None if value is None or value == "" else float(value)

    return {
        str(row["idx"]): (degrees(row.get("angle_min_deg")), degrees(row.get("angle_max_deg")))
        for row in read_sheet(path, SHEET)
        if row.get("idx") is not None
    }


def _branches(document: CaseDocument) -> list[LineRecord | TransformerRecord]:
    return [*document.lines, *document.transformers]


def angle_limits(document: CaseDocument) -> dict[str, tuple[float | None, float | None]]:
    """The least and the largest angle across every branch by key, in degrees; None for no limit."""
    return {branch.key: (branch.angle_min_deg, branch.angle_max_deg) for branch in _branches(document)}


def _limited(document: CaseDocument) -> list[LineRecord | TransformerRecord]:
    return [
        branch
        for branch in _branches(document)
        if branch.in_service
        and (branch.angle_min_deg is not None or branch.angle_max_deg is not None)
    ]


def limited_branches(document: CaseDocument) -> list[str]:
    """The keys of the branches in service the case limits the angle across."""
    return [branch.key for branch in _limited(document)]


def _not_held_by_sienna(document: CaseDocument, network_model: str) -> list[str]:
    """PowerSimulations fixes the angle across a transformer, and across circuits it joins
    into one, at 90 degrees, and its PTDF equations have no angles."""
    if network_model == "ptdf":
        return limited_branches(document)
    circuits = Counter(
        frozenset((branch.from_bus, branch.to_bus))
        for branch in _branches(document)
        if branch.in_service
    )
    return [
        branch.key
        for branch in _limited(document)
        if isinstance(branch, TransformerRecord)
        or circuits[frozenset((branch.from_bus, branch.to_bus))] > 1
    ]


def angle_limit_notes(
    engine: str, routine: str, options: Mapping[str, Any], document: CaseDocument
) -> list[str]:
    """What to say of the angle limits of the case that a run does not hold."""
    network = options.get("network_model") or options.get("network") or "dc"
    if network in ("copper_plate", "no_limits"):
        return []  # a run without a network says so itself
    if engine == "sienna" and routine in _SIENNA:
        loose = _not_held_by_sienna(document, str(network))
    elif routine in _HOLDS_NONE.get(engine, ()):
        loose = limited_branches(document)
    else:
        return []
    if not loose:
        return []
    more = f" and {len(loose) - 5} more" if len(loose) > 5 else ""
    return [
        "The case limits the angle across these branches, and this optimisation does not hold "
        f"that limit: {', '.join(loose[:5])}{more}."
    ]


__all__ = [
    "AngleLimit",
    "angle_limit_notes",
    "angle_limits",
    "limited_branches",
    "read_angle_limits",
    "write_angle_limits",
]
