"""The case as it runs: what stands on a bus that is off is off too.

A case can say that a line is in service while the bus at its end is not. ANDES leaves such a
line out. The other engines each go their own way: one gives it its charging, another counts it
among the outages to study. So every engine, and every list of what a study can be about, starts
from the case with the state of each element settled here. The open case keeps what it says: when
the bus is put back in service, so is all that was on it.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from typing import Any

from tensa.engines.case_doc import CaseDocument


def dead_buses(document: CaseDocument) -> set[int]:
    """The numbers of the buses that are out of service, or isolated by their type."""
    return {bus.number for bus in document.buses if not bus.in_service or bus.type == "isolated"}


def runs(record: Any, dead: Collection[int]) -> bool:
    """Whether a run has an element: it is in service, and so is every bus it stands on."""
    ends = (getattr(record, end, None) for end in ("number", "bus", "from_bus", "to_bus"))
    return bool(record.in_service) and not any(end in dead for end in ends)


def as_it_runs(document: CaseDocument) -> CaseDocument:
    """``document`` with everything that stands on a dead bus, or ends at one, out of service."""
    dead = dead_buses(document)
    if not dead:
        return document

    def settled(records: Iterable[Any]) -> list[Any]:
        return [
            record.model_copy(update={"in_service": False})
            if record.in_service and not runs(record, dead)
            else record
            for record in records
        ]

    return document.model_copy(
        update={
            "buses": settled(document.buses),
            "lines": settled(document.lines),
            "transformers": settled(document.transformers),
            "generators": settled(document.generators),
            "loads": settled(document.loads),
            "shunts": settled(document.shunts),
        }
    )


__all__ = ["as_it_runs", "dead_buses", "runs"]
