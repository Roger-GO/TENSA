"""What a file says of a case, against the case it was written from.

Every format has values it has no place for. A writer names those it knows of, and what it does
not know of would go without a word. So a file is read back once it is written, and the two
documents are compared here, value by value: what a file of ANDES came back without goes in a
sheet of TENSA's own beside it (``tensa.engines.andes.files``).
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from tensa.engines.case_doc import CaseDocument

#: The parts of a document that are lists of records with a key.
SECTIONS = ("buses", "lines", "transformers", "generators", "loads", "shunts", "devices")


@dataclass(frozen=True)
class Difference:
    """A field of a record that a file has otherwise. ``field`` is empty for a whole record."""

    section: str
    key: str
    field: str
    #: What the case has, ``None`` for nothing.
    case: Any
    #: What the file reads as.
    file: Any


def same(one: Any, other: Any, within: float = 1e-9) -> bool:
    """Whether two values say the same, numbers to ``within`` of their size."""
    if isinstance(one, dict) and isinstance(other, dict):
        return all(same(one.get(k), other.get(k), within) for k in one.keys() | other.keys())
    if isinstance(one, list) and isinstance(other, list):
        return len(one) == len(other) and all(
            same(a, b, within) for a, b in zip(one, other, strict=True)
        )
    if isinstance(one, bool) or isinstance(other, bool):
        return one is other
    if isinstance(one, (int, float)) and isinstance(other, (int, float)):
        return one == other or math.isclose(one, other, rel_tol=within, abs_tol=within)
    return bool(one == other)


def differences(case: CaseDocument, file: CaseDocument) -> Iterator[Difference]:
    """The fields of the records of ``case`` that ``file`` has otherwise, and its records that
    ``file`` lacks. A record of ``file`` alone is not told of."""
    for section in SECTIONS:
        read = {record.key: record for record in getattr(file, section)}
        for record in getattr(case, section):
            asked = record.model_dump(mode="json", by_alias=True)
            if record.key not in read:
                yield Difference(section, record.key, "", asked, None)
                continue
            told = read[record.key].model_dump(mode="json", by_alias=True)
            for field, value in asked.items():
                if not same(value, told.get(field)):
                    yield Difference(section, record.key, field, value, told.get(field))


__all__ = ["SECTIONS", "Difference", "differences", "same"]
