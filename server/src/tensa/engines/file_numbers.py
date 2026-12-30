"""The bus numbers a case is written to a PSS/E or MATPOWER file with.

Both formats number a bus from 1 to 999997, and a record that starts with 0 ends a section of
a RAW file. A case can hold other numbers: ANDES takes any whole number, 0 among them. A bus
whose number a file can hold keeps it, and each other one takes the next number after the
largest. The keys stay as they are, so what is read off such a document is still said in the
names of the case.
"""

from __future__ import annotations

from typing import Any

from tensa.engines.case_doc import CaseDocument, CaseDocumentError

#: The largest bus number of PSS/E.
LARGEST = 999997


def device_id(key: str, bus: int, fallback: str) -> str:
    """The id that rebuilds the document's key, including after id cleanup."""
    prefix = f"{key.partition(':')[0]}:{bus}-"
    return key[len(prefix) :] if key.startswith(prefix) else fallback


def numbered_for_files(document: CaseDocument) -> CaseDocument:
    """``document`` with bus numbers a file can hold; itself when it has them already."""
    kept = {bus.number for bus in document.buses if 1 <= bus.number <= LARGEST}
    others = [bus.number for bus in document.buses if bus.number not in kept]
    if not others:
        return document
    free = (number for number in range(max(kept, default=0) + 1, LARGEST + 1))
    if max(kept, default=0) + len(others) > LARGEST:
        free = (number for number in range(1, LARGEST + 1) if number not in kept)
    numbers = {number: number for number in kept}
    for number in others:
        found = next(free, None)
        if found is None:
            raise CaseDocumentError(f"no bus number up to {LARGEST} is free for bus {number}")
        numbers[number] = found

    def on_bus(record: Any) -> Any:
        ident = device_id(record.key, record.bus, record.id)
        update: dict[str, Any] = {"bus": numbers[record.bus], "id": ident}
        if getattr(record, "regulated_bus", None) is not None:
            update["regulated_bus"] = numbers[record.regulated_bus]
        return record.model_copy(update=update)

    def between(record: Any) -> Any:
        ends = {"from_bus": numbers[record.from_bus], "to_bus": numbers[record.to_bus]}
        return record.model_copy(update=ends)

    return document.model_copy(
        update={
            "buses": [
                bus.model_copy(update={"number": numbers[bus.number]}) for bus in document.buses
            ],
            "lines": [between(line) for line in document.lines],
            "transformers": [between(transformer) for transformer in document.transformers],
            "generators": [on_bus(generator) for generator in document.generators],
            "loads": [on_bus(load) for load in document.loads],
            "shunts": [on_bus(shunt) for shunt in document.shunts],
        }
    )


def numbering_notes(document: CaseDocument, written: CaseDocument) -> list[str]:
    """What a user is told of the buses that got another number."""
    changed = [
        f"{old.key} is bus {new.number}"
        for old, new in zip(document.buses, written.buses, strict=True)
        if old.number != new.number
    ]
    if not changed:
        return []
    more = f" and {len(changed) - 5} more" if len(changed) > 5 else ""
    return [
        f"The file numbers a bus from 1 to {LARGEST}, so in it "
        + ", ".join(changed[:5]) + more + "."
    ]


__all__ = ["LARGEST", "device_id", "numbered_for_files", "numbering_notes"]
