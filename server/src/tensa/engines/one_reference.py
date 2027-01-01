"""One reference bus for each connected part of a case, for the studies in which it is only that.

A power flow holds the angle of every reference bus, so two of them in one network share its
balance between them. In an optimal dispatch the outputs are what is looked for, and a second
angle held beside the first would be a limit on the flow between the two that nothing in the
network sets. The factors of a transfer or an outage are for one place where the power is taken
out. For both, a part of the network keeps the reference bus with the largest units and holds
the voltage at the others.
"""

from __future__ import annotations

from tensa.engines.case_doc import CaseDocument, GeneratorRecord
from tensa.engines.distributed_slack import islands


def _size(unit: GeneratorRecord) -> float:
    limit = unit.op.p_max_mw if unit.op is not None else None
    return max(limit if limit is not None else unit.mbase_mva or 0.0, 0.0)


def with_one_reference(document: CaseDocument) -> tuple[CaseDocument, list[str]]:
    """The case with one reference bus for each part, and the names of the buses kept where a part
    had more. The case itself when no part has two."""
    size: dict[int, float] = {}
    for unit in document.generators:
        if unit.in_service:
            size[unit.bus] = size.get(unit.bus, 0.0) + _size(unit)
    part = islands(document)
    of_part: dict[int, list[int]] = {}
    for bus in document.buses:
        # A reference bus with no unit in service holds nothing, and is left as it is.
        if bus.type == "ref" and bus.in_service and bus.number in size:
            of_part.setdefault(part[bus.number], []).append(bus.number)
    several = [buses for buses in of_part.values() if len(buses) > 1]
    if not several:
        return document, []
    kept = [max(buses, key=lambda number: (size[number], -number)) for buses in several]
    other = {number for buses in several for number in buses}.difference(kept)
    named = {bus.number: f"{bus.name} ({bus.key})" if bus.name else bus.key for bus in document.buses}
    changed = document.model_copy(
        update={
            "buses": [
                bus.model_copy(update={"type": "pv"}) if bus.number in other else bus
                for bus in document.buses
            ]
        }
    )
    return changed, [named[number] for number in kept]


_SEVERAL = "A connected part of the network has more than one reference bus. "


def taken_out_at(kept: list[str]) -> list[str]:
    """What transfer factors say of the reference buses that were left out."""
    if not kept:
        return []
    return [
        f"{_SEVERAL}The factors are for power taken out at {', '.join(kept)}, the one with the "
        "largest units."
    ]


def balanced_at(kept: list[str]) -> list[str]:
    """What a study by those factors says of the flows it starts from."""
    if not kept:
        return []
    return [
        f"{_SEVERAL}This study balances the network at {', '.join(kept)}, the one with the "
        "largest units, and the units at the others give what the case has for them."
    ]


__all__ = ["balanced_at", "taken_out_at", "with_one_reference"]
