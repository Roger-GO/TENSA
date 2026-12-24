"""The elements of a VeraGrid grid by their TENSA keys.

VeraGrid's own identifiers never leave the engine: every answer names an element by its
key, and every request that names one is looked up here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class KeyMap:
    """Key to VeraGrid device object, one dict per kind, each in the grid's own order.

    ``branches`` holds lines and transformers together, as a ``branch:`` key does.
    ``left_out`` holds, by generator, the dynamic models VeraGrid could not take from the
    case and why.
    """

    buses: dict[str, Any] = field(default_factory=dict)
    branches: dict[str, Any] = field(default_factory=dict)
    generators: dict[str, Any] = field(default_factory=dict)
    loads: dict[str, Any] = field(default_factory=dict)
    shunts: dict[str, Any] = field(default_factory=dict)
    left_out: dict[str, str] = field(default_factory=dict)


__all__ = ["KeyMap"]
