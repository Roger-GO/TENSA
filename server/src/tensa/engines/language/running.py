"""The case as it runs: what stands on a bus that is off is off too.

A case can say that a line is in service while the bus at its end is not. ANDES leaves such a
line out. The other engines each go their own way: one gives it its charging, another counts it
among the outages to study. So every engine, and every list of what a study can be about, starts
from the case with the state of each element settled here. The open case keeps what it says: when
the bus is put back in service, so is all that was on it.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from tensa.engines.case_doc import CaseDocument


def dead_buses(document: CaseDocument) -> set[int]:
    """The numbers of the buses that are out of service, or isolated by their type."""
    return {bus.number for bus in document.buses if not bus.in_service or bus.type == "isolated"}


def as_it_runs(document: CaseDocument) -> CaseDocument:
    """``document`` with everything that stands on a dead bus, or ends at one, out of service."""
    dead = dead_buses(document)
    if not dead:
        return document

    def settled(records: Iterable[Any], *ends: str) -> list[Any]:
        return [
            record.model_copy(update={"in_service": False})
            if record.in_service and any(getattr(record, end) in dead for end in ends)
            else record
            for record in records
        ]

    return document.model_copy(
        update={
            "buses": [
                bus.model_copy(update={"in_service": False}) if bus.number in dead else bus
                for bus in document.buses
            ],
            "lines": settled(document.lines, "from_bus", "to_bus"),
            "transformers": settled(document.transformers, "from_bus", "to_bus"),
            "generators": settled(document.generators, "bus"),
            "loads": settled(document.loads, "bus"),
            "shunts": settled(document.shunts, "bus"),
        }
    )


__all__ = ["as_it_runs", "dead_buses"]
