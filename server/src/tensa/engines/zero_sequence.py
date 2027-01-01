"""Where the zero sequence of a network has a way to earth, by one rule for every engine.

A line carries the zero sequence between its buses, a machine with a reactance takes it to
earth, and a transformer does what its connection says. Behind a delta or an unearthed star a part of
the network can be left with no earth at all. Its zero-sequence admittance matrix is then
singular, and an engine that solves it fails or answers rounding. Such a part is found
here, so an engine can give it one path so weak that it carries nothing.
"""

from __future__ import annotations

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import CaseDocument, GeneratorRecord
from tensa.engines.keys import named
from tensa.engines.language.running import dead_buses

#: The impedance of that path, per unit on the system base. A current through it is nothing.
OPEN_PU = 1.0e9

#: What a fault by each of the two methods leaves out, for whoever reads both answers.
IEC_60909_FAULT = (
    "These are the currents of IEC 60909: a voltage factor behind corrected impedances, whatever "
    "the power flow. Its positive sequence has no loads, no shunts and no charging of the lines. "
    "An engine that puts the fault on the voltages of the power flow gives other currents, most "
    "often lower ones, and where cables and long lines carry much charging, far lower ones."
)
#: What a fault study says where :func:`fed_buses` leaves out a bus it was asked for.
UNFED = "A bus that no machine in service feeds has no fault current to give."
POWER_FLOW_FAULT = (
    "The fault is put on the voltages of the power flow, without the voltage factor and the "
    "corrected impedances of IEC 60909. An engine that follows the standard gives other currents, "
    "most often higher ones."
)


def has_reactance(unit: GeneratorRecord) -> bool:
    """Whether the case has the impedance behind which a machine feeds a fault or an unbalance.

    A converter has none, and neither has a machine without its data: both put out the balanced
    current of their power and nothing else.
    """
    return bool(unit.x_subtransient_pu and unit.x_subtransient_pu > 0.0)


def case_power_factor(unit: GeneratorRecord) -> float | None:
    """The rated power factor the case gives a unit, or its largest active power over its rating
    where that is a usable one."""
    if unit.rated_power_factor is not None:
        return unit.rated_power_factor
    if unit.op is None or unit.op.p_max_mw is None or unit.mbase_mva is None:
        return None
    if unit.mbase_mva <= 0.0:
        return None
    factor = unit.op.p_max_mw / unit.mbase_mva
    return factor if 0.0 < factor <= 1.0 else None


def without_power_factor(document: CaseDocument) -> list[str]:
    """The machines that feed a fault and whose rated power factor the case does not give."""
    return [
        unit.key
        for unit in document.generators
        if has_reactance(unit) and case_power_factor(unit) is None
    ]


def without_reactance(document: CaseDocument) -> list[str]:
    """The units in service that feed no fault, by key; one at least has to."""
    running = [unit for unit in document.generators if unit.in_service]
    without = [unit.key for unit in running if not has_reactance(unit)]
    if len(without) == len(running):
        raise ElementValidationError(
            "no generator in service has a subtransient reactance, which this study needs"
        )
    return without


def open_sequences(document: CaseDocument) -> list[str]:
    """The note on the units that are no path for an unbalance."""
    without = without_reactance(document)
    if not without:
        return []
    return [f"No reactance, so no path for the negative and the zero sequence: {named(without)}."]


def fed_buses(document: CaseDocument) -> set[int]:
    """The buses a fault draws a current at: in service, in one part of the network with a
    machine in service. Every engine gives a current at these and at no other."""
    from tensa.engines.distributed_slack import islands

    part = islands(document)
    off = dead_buses(document)
    fed = {
        part[unit.bus]
        for unit in document.generators
        if unit.in_service and unit.bus not in off and has_reactance(unit)
    }
    return {number for number, one in part.items() if one in fed and number not in off}


def iec_60909_notes(document: CaseDocument) -> list[str]:
    """The notes on a study by IEC 60909: the method, and the phase shifters it leaves out."""
    shifted = [t.key for t in document.transformers if t.in_service and t.shift_deg]
    if not shifted:
        return [IEC_60909_FAULT]
    return [
        IEC_60909_FAULT,
        f"The phase shift of these transformers is left out of the fault: {named(shifted)}. That "
        "changes a current only where the shifts around a loop do not cancel.",
    ]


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

    earthed = {
        unit.bus
        for unit in document.generators
        if unit.in_service and unit.bus in live and has_reactance(unit)
    }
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


__all__ = [
    "IEC_60909_FAULT", "OPEN_PU", "POWER_FLOW_FAULT", "UNFED", "fed_buses", "has_reactance", "iec_60909_notes",
    "named", "open_sequences",
    "unearthed_parts", "without_reactance",
]
