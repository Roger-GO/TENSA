"""Where the zero sequence of a network has a way to earth, by one rule for every engine.

A line carries the zero sequence between its buses, a machine takes it to earth, and a
transformer does what its connection says. Behind a delta or an unearthed star a part of
the network can be left with no earth at all. Its zero-sequence admittance matrix is then
singular, and an engine that solves it fails or answers rounding. Such a part is found
here, so an engine can give it one path so weak that it carries nothing.
"""

from __future__ import annotations

from tensa.engines.case_doc import CaseDocument

#: The impedance of that path, per unit on the system base. A current through it is nothing.
OPEN_PU = 1.0e9


def unearthed_parts(document: CaseDocument, transformer_connection: str) -> list[list[int]]:
    """The buses of each part with no path to earth, by number.

    ``transformer_connection`` is that of every transformer, from side first: ``YNyn``
    carries the zero sequence through, ``Dyn`` earths the to side and ``YNd`` the from
    side, and ``Yy`` does neither. The capacitance of a line counts as no path.
    """
    live = {bus.number for bus in document.buses if bus.in_service and bus.type != "isolated"}
    parent = {number: number for number in live}

    def root(bus: int) -> int:
        while parent[bus] != bus:
            parent[bus] = parent[parent[bus]]
            bus = parent[bus]
        return bus

    earthed = {unit.bus for unit in document.generators if unit.in_service and unit.bus in live}
    for line in document.lines:
        if line.in_service and line.from_bus in live and line.to_bus in live:
            parent[root(line.from_bus)] = root(line.to_bus)
    for transformer in document.transformers:
        if not (
            transformer.in_service and transformer.from_bus in live and transformer.to_bus in live
        ):
            continue
        if transformer_connection == "YNyn":
            parent[root(transformer.from_bus)] = root(transformer.to_bus)
        elif transformer_connection == "Dyn":
            earthed.add(transformer.to_bus)
        elif transformer_connection == "YNd":
            earthed.add(transformer.from_bus)
    with_earth = {root(number) for number in earthed}
    parts: dict[int, list[int]] = {}
    for bus in document.buses:
        if bus.number in live and root(bus.number) not in with_earth:
            parts.setdefault(root(bus.number), []).append(bus.number)
    return list(parts.values())


__all__ = ["OPEN_PU", "unearthed_parts"]
