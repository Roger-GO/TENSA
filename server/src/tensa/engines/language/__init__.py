"""TENSA's own language for a system: every kind of element and its parameters.

``catalogue.json`` is made by ``scripts/make_catalogue.py`` from the whole of what the engines
define. The case document, the TENSA workbook and the maps to the engines are written in it.
It imports no engine, so the server process can read it.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from typing import Any


@lru_cache(maxsize=1)
def kinds() -> Mapping[str, Mapping[str, Any]]:
    """Every kind of the catalogue by its name."""
    held = json.loads(Path(__file__).with_name("catalogue.json").read_text(encoding="utf-8"))
    return MappingProxyType(held["kinds"])


def references(kind: str) -> dict[str, dict[str, Any]]:
    """The parameters of ``kind`` that name another element."""
    return {name: item for name, item in kinds()[kind]["params"].items() if item["type"] == "reference"}


def kinds_in(target: str) -> list[str]:
    """The kinds a reference to ``target`` can name: the kind itself, or those of the group."""
    if target in kinds():
        return [target]
    return [name for name, item in kinds().items() if item["group"] == target]


def base_in_words(item: Mapping[str, Any]) -> str | None:
    """Whose base a per-unit value is on, in two words: ``machine base``, ``system base``."""
    base = str(item.get("per_unit_of") or "").removeprefix("1 / ")
    return f"{base.split()[0]} base" if base else None


def unit_text(item: Mapping[str, Any], pu: str = "p.u.") -> str | None:
    """The unit of a parameter as a person reads it, with its base: ``p.u., machine base``.

    ``None`` is for a value that has no unit and for one whose unit is not known, which the
    catalogue tells apart (``"unit": ""`` and no ``unit``). ``pu`` is how the reader spells a
    per-unit value: the page writes ``pu``.
    """
    unit = str(item.get("unit") or "").replace("p.u.", pu)
    return ", ".join(part for part in (unit, base_in_words(item)) if part) or None


__all__ = ["base_in_words", "kinds", "kinds_in", "references", "unit_text"]
