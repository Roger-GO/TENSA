"""The elements of a VeraGrid grid by their TENSA keys.

VeraGrid's own identifiers never leave the engine: every answer names an element by its
key, and every request that names one is looked up here.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from tensa.engines.case_doc import GeneratorRecord


@dataclass
class KeyMap:
    """Key to VeraGrid device object, one dict per kind, each in the grid's own order.

    ``branches`` holds lines and transformers together, as a ``branch:`` key does.
    ``left_out`` holds, by unit or load, the dynamic models VeraGrid could not take from the
    case and why. ``lacking`` has every model it runs no study with, as ``lacking.py`` lists them,
    and ``powers`` the units that keep none. ``drawn`` are the loads that stand for the shunts in
    a DC study.
    """

    buses: dict[str, Any] = field(default_factory=dict)
    branches: dict[str, Any] = field(default_factory=dict)
    generators: dict[str, Any] = field(default_factory=dict)
    loads: dict[str, Any] = field(default_factory=dict)
    shunts: dict[str, Any] = field(default_factory=dict)
    left_out: dict[str, str] = field(default_factory=dict)
    lacking: list[dict[str, str]] = field(default_factory=list)
    powers: list[GeneratorRecord] = field(default_factory=list)
    drawn: list[Any] = field(default_factory=list)
    #: What was said of the dynamic models, which only a study that uses them has to tell.
    dynamics_notes: list[str] = field(default_factory=list)

    def fed_buses(self) -> set[int]:
        """The ids of the bus objects that a generator in service reaches."""
        near: dict[int, list[Any]] = defaultdict(list)
        for branch in self.branches.values():
            if branch.active and branch.bus_from.active and branch.bus_to.active:
                near[id(branch.bus_from)].append(branch.bus_to)
                near[id(branch.bus_to)].append(branch.bus_from)
        waiting = [g.bus for g in self.generators.values() if g.active and g.bus.active]
        fed: set[int] = set()
        while waiting:
            bus = waiting.pop()
            if id(bus) not in fed:
                fed.add(id(bus))
                waiting.extend(near[id(bus)])
        return fed


__all__ = ["KeyMap"]
