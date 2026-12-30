"""The case document as an engine reads it that knows the network and the units by name only.

The open case has every element with its parameters. An engine that takes the network from the
records of the document, and the dynamic models from a list of their names, reads
:func:`plain_document`: what the records have no field for is put into the ones it does read
where that is the same thing, and named in the notes where it is not.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from typing import Any

from tensa.engines.andes.elements import network_of, on_unit_base, params_of, shares_of, with_power
from tensa.engines.case_doc import (
    DYNAMICS_NOTE,
    BusRecord,
    CaseDocument,
    DeviceRecord,
    DynamicRecord,
    GeneratorRecord,
    LineRecord,
    LoadRecord,
    ShuntRecord,
    TransformerRecord,
    ZipFractions,
)
from tensa.engines.language import kinds
from tensa.engines.roles import role_of_model

#: The groups a model of a generating unit names another model of the same unit in.
_UNIT_GROUPS = frozenset(
    {"SynGen", "Exciter", "TurbineGov", "RenGen", "RenExciter", "RenGovernor"}
    | {"RenAerodynamics", "RenPitch", "RenPlant", "DG", "Motor"}
)
#: Groups whose elements act on the network and have no record of their own.
_NO_RECORD_GROUPS = frozenset(
    {"Motor", "ACShort", "Interface", "StaticACDC", "DCTopology", "DCLink"}
)
#: How the note on what the branches have to ground begins. An engine that takes it from the
#: records takes the note out.
BRANCH_SHUNTS_LEFT_OUT = (
    "these branches have a conductance to ground (g, g1, g2) or unequal ends (b1, b2), "
    "which are left out"
)
#: How the note on the switched shunts begins, for an engine that has their steps.
SWITCHED_SHUNT_FIXED = "a switched shunt (ShuntSw) is a fixed one here"
_SWITCHED_SHUNTS = ("ShuntTD", "ShuntSw")


def unit_of(key: str, records: Mapping[str, Any]) -> str | None:
    """The key of the generating unit a device works for, followed along what it is connected to."""
    seen: set[str] = set()
    here: Any = records.get(key)
    while isinstance(here, DeviceRecord) and here.key not in seen:
        seen.add(here.key)
        unit = here.refs.get("gen")
        if isinstance(unit, str):
            return unit if isinstance(records.get(unit), GeneratorRecord) else None
        here = next(
            (
                records.get(ref)
                for ref in here.refs.values()
                if isinstance(ref, str)
                and isinstance(target := records.get(ref), DeviceRecord)
                and kinds()[target.kind]["group"] in _UNIT_GROUPS
            ),
            None,
        )
    return None


def idle_devices(document: CaseDocument) -> set[str]:
    """The keys of the devices that take no part in a run: those out of service, and those
    that work for one of them (the exciter of such a machine)."""
    works_for = {
        device.key: {
            ref
            for name, ref in device.refs.items()
            if isinstance(ref, str) and kinds()[device.kind]["params"][name].get("to") in _UNIT_GROUPS
        }
        for device in document.devices
    }
    off = {device.key for device in document.devices if not device.in_service}
    while more := {key for key, refs in works_for.items() if key not in off and refs & off}:
        off |= more
    return off


def plain_document(
    document: CaseDocument,
    *,
    solved: Mapping[int, float] | None = None,
    blocks: Mapping[str, tuple[float, float]] | None = None,
) -> CaseDocument:
    """``document`` with everything in the records that can be.

    ``solved`` is the voltage of each bus in the power flow, where one has converged: a load
    that varies with the voltage is then the one that draws at it what the case gives.
    ``blocks`` is what each switched shunt has in by then, in MW and MVAr at 1 pu.
    """
    notes = list(document.notes)
    records: dict[str, Any] = {unit.key: unit for unit in document.generators}
    records |= {device.key: device for device in document.devices}
    dynamics: list[DynamicRecord] = []
    unused: list[str] = []
    off = idle_devices(document)
    for device in document.devices:
        unit = unit_of(device.key, records)
        role = role_of_model(device.kind)
        if unit is None:
            continue
        if device.key in off:
            unused.append(f"{device.kind} of {unit}")
            continue
        dynamics.append(DynamicRecord(key=device.key, unit=unit, role=role, model=device.kind))

    net = network_of(document)
    loads: list[LoadRecord] = []
    voltage = solved or {}
    at_flow = network_of(
        document.model_copy(
            update={
                "buses": [
                    bus.model_copy(update={"v_pu": voltage.get(bus.number, bus.v_pu)})
                    for bus in document.buses
                ]
            }
        )
    )
    for load in document.loads:
        if load.zip is None:
            constant = [0.0, 0.0, 1.0]
            load = load.model_copy(update={"zip": ZipFractions(p=constant, q=constant)})
        elif solved:
            drawn = params_of(load, net)[1]
            load = with_power(load, drawn["p0"], drawn["q0"], at_flow, shares_of(load, net))
        loads.append(load)
    if not solved and any(load.zip is not None for load in document.loads):
        notes.append(
            "ANDES holds a load that depends on the voltage at its power for the voltage of the "
            "power flow; with none solved yet, the voltages the case gives are taken for it."
        )

    shunts = [*document.shunts]
    switched: list[str] = []
    for device in document.devices:
        if device.kind not in _SWITCHED_SHUNTS:
            continue
        bus = net_bus(device, document)
        if bus is None:
            continue
        switched.append(device.key)
        own = on_unit_base(
            _number(device, "Sn"), _number(device, "Vn"), net.base_mva, net.vn.get(bus)
        )
        g, b = (blocks or {}).get(device.key) or (
            _number(device, "g") * net.base_mva / own,
            _number(device, "b") * net.base_mva / own,
        )
        shunts.append(
            ShuntRecord(
                key=device.key,
                bus=bus,
                id=_free_id(device.key, bus, shunts),
                name=device.name,
                g_mw=g,
                b_mvar=b,
                in_service=device.in_service,
            )
        )
    if switched:
        held = "at the blocks the power flow left in" if blocks else "at its fixed part (g and b)"
        notes.append(
            f"{SWITCHED_SHUNT_FIXED}, {held}, and its blocks and its "
            "voltage control are left out: " + ", ".join(switched)
        )

    beyond: list[str] = []
    lines = [_with_end_shunts(line, 1.0, net.vn, net.base_mva, beyond) for line in document.lines]
    transformers = [
        _with_end_shunts(transformer, 1.0, None, None, beyond) for transformer in document.transformers
    ]
    if beyond:
        notes.append(f"{BRANCH_SHUNTS_LEFT_OUT}: " + ", ".join(beyond))
    if unused:
        notes.append(
            "these dynamic models are out of service (u = 0), or work for one that is, and are "
            "left out: " + ", ".join(unused)
        )
    apart = Counter(
        device.kind for device in document.devices if kinds()[device.kind]["group"] in _NO_RECORD_GROUPS
    )
    if apart:
        notes.append(
            "these elements act on the network and are devices of the case, which only an engine "
            "that has them takes into account: "
            + ", ".join(f"{kind} ({count})" for kind, count in apart.items())
        )
    if dynamics:
        notes.append(DYNAMICS_NOTE)
    return document.model_copy(
        update={
            "lines": lines,
            "transformers": transformers,
            "loads": loads,
            "shunts": shunts,
            "dynamics": dynamics,
            "events": [event for event in document.events if event.get("in_service", True)],
            "notes": notes,
        }
    )


def net_bus(device: DeviceRecord, document: CaseDocument) -> int | None:
    """The number of the bus a device is on."""
    key = device.refs.get("bus")
    found: BusRecord | None = next((bus for bus in document.buses if bus.key == key), None)
    return found.number if found is not None else None


def _number(device: DeviceRecord, name: str) -> float:
    value = device.params.get(name, kinds()[device.kind]["params"][name]["default"])
    return float(value) if isinstance(value, int | float) else 0.0


def _free_id(key: str, bus: int, shunts: list[ShuntRecord]) -> str:
    """The id of a switched shunt on its bus: that of its key, or the first number free."""
    taken = {shunt.id for shunt in shunts if shunt.bus == bus}
    own = key.removeprefix(f"shunt:{bus}-")
    if own != key and own not in taken:
        return own
    number = 1
    while str(number) in taken:
        number += 1
    return str(number)


def _with_end_shunts[Branch: (LineRecord, TransformerRecord)](
    record: Branch,
    factor: float,
    vn: Mapping[int, float | None] | None,
    base_mva: float | None,
    beyond: list[str],
) -> Branch:
    """``record`` with what it has at its two ends in its charging, where both have the same:
    half of the charging stands at each end, so equal ends are that much more of it."""
    more = {name: float(record.more.get(name, 0.0)) for name in ("g", "g1", "g2", "b1", "b2")}  # type: ignore[arg-type]
    if not any(more.values()):
        return record
    if more["b1"] != more["b2"] or any(more[name] for name in ("g", "g1", "g2")):
        beyond.append(record.key)
    if more["b1"] != more["b2"] or not more["b1"]:
        return record
    if vn is not None:
        own = on_unit_base(
            _as_number(record.more.get("Sn", base_mva)),
            _as_number(record.more.get("Vn1", vn.get(record.from_bus))),
            base_mva,
            vn.get(record.from_bus),
        )
        factor = 1.0 / own
    # They are in the charging now, so they are not stated a second time.
    rest = {name: value for name, value in record.more.items() if name not in ("b1", "b2")}
    return record.model_copy(
        update={"b_pu": (record.b_pu or 0.0) + 2.0 * more["b1"] * factor, "more": rest}
    )


def _as_number(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) else None


__all__ = [
    "BRANCH_SHUNTS_LEFT_OUT", "SWITCHED_SHUNT_FIXED", "idle_devices", "plain_document", "unit_of",
]
