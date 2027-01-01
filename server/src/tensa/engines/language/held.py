"""An open case: the case document, the handle each element is known by, and the edits on it.

This is the one copy of an open system. An edit is made here, on the document, and an engine's
own form of the system is built from it. An element is named by its key; a client names it by
its kind and an ``idx``, which is the handle the case it came from gave it.

:func:`apply_op` makes an edit of ``tensa.core.edit_log``. It answers a new case and leaves the
one it was given as it was, so taking an edit back is applying the ones before it again.
"""

from __future__ import annotations

import math
from collections.abc import Container, Iterable, Mapping, Set
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any, cast

from tensa.core.edit_log import AddOp, DeleteOp, EditOp, FillOp, Op
from tensa.core.unit_data import UNIT_PARAMS, checked_unit_params
from tensa.engines.andes.elements import (
    HELD_BY_FIELD,
    Network,
    Record,
    network_of,
    params_of,
    record_of,
    shares_of,
    with_operation,
    with_power,
)
from tensa.engines.andes.events import EVENT_KINDS, SECOND, event_devices
from tensa.engines.angle_limits import branches_of
from tensa.engines.case_doc import (
    BusRecord,
    CaseDocument,
    DeviceRecord,
    GeneratorRecord,
    LoadRecord,
    TransformerRecord,
)
from tensa.engines.keys import KeyBook, KeyEntry, other_key, unit_model_key
from tensa.engines.language import kinds, kinds_in
from tensa.engines.language.fill import fill
from tensa.engines.language.holding import holding
from tensa.engines.language.plain import unit_of
from tensa.engines.roles import role_of_model

#: The kinds whose elements have a record of their own in the document.
NETWORK_KINDS = frozenset(HELD_BY_FIELD)
#: The split of a load, which is a device to ANDES and a field of the load here.
SPLIT = "ZIP"
Handle = tuple[str, int | str]
#: What the first line of an open case written as JSON says it is.
HELD_MARK = "tensa_open_case"

_LISTS = ("buses", "lines", "transformers", "generators", "loads", "shunts")
_LIST_OF = {
    "Bus": ("buses",),
    "Line": ("lines", "transformers"),
    "PV": ("generators",),
    "Slack": ("generators",),
    "PQ": ("loads",),
    "Shunt": ("shunts",),
}
_PLACE_OF = {"Line": "branch", "PV": "gen", "Slack": "gen", "PQ": "load", "Shunt": "shunt"}
_BUS_LIKE = ("Bus", "ACNode", "ACTopology")
_BASES = ("Sn", "Vn", "Vn1", "Vn2")


@dataclass(frozen=True)
class HeldCase:
    """A case document with the handle of each of its elements, by key."""

    document: CaseDocument
    handles: Mapping[str, Handle] = field(default_factory=dict)

    @cached_property
    def keys(self) -> dict[tuple[str, str], str]:
        """The key of each element by its kind and its idx as text."""
        return {(kind, str(idx)): key for key, (kind, idx) in self.handles.items()}

    @cached_property
    def network(self) -> Network:
        return network_of(self.document)

    @cached_property
    def numbers(self) -> dict[str, int]:
        """The number of each bus by its idx as text."""
        return {
            str(self.handles[bus.key][1]): bus.number
            for bus in self.document.buses
            if bus.key in self.handles
        }

    @cached_property
    def idx_of_bus(self) -> dict[int, int | str]:
        return {
            bus.number: self.handles[bus.key][1]
            for bus in self.document.buses
            if bus.key in self.handles
        }

    def key_of(self, kind: str, idx: Any) -> str | None:
        """The key of an element of ``kind``, which can be a group of kinds."""
        for name in kinds_in(kind):
            if (key := self.keys.get((name, str(idx)))) is not None:
                return key
        return None

    @cached_property
    def records(self) -> dict[str, Record | DeviceRecord]:
        found: dict[str, Record | DeviceRecord] = {
            record.key: record for name in _LISTS for record in getattr(self.document, name)
        }
        return found | {device.key: device for device in self.document.devices}


def open_case(document: CaseDocument, handles: Mapping[str, Handle] | None = None) -> HeldCase:
    """``document`` as an open case: every element has a handle and every event a key.

    An element the case it came from had no handle for goes by the number of a bus, or by its
    kind and the first number that is free.
    """
    known = dict(handles or {})
    # A unit that holds no voltage gives its power, also at the bus of a reference: as a Slack it
    # would hold the angle of the bus through a run. ANDES's readers make a Slack of every unit
    # there.
    holds = holding(document).volts
    for unit in document.generators:
        kind, own = known.get(unit.key, ("", ""))
        if kind == "Slack" and unit.key not in holds:
            known[unit.key] = ("PV", own)
    taken = {(kind, str(idx)) for kind, idx in known.values()}
    events = []
    used = {str(event["key"]) for event in document.events if event.get("key")}
    number = 1
    for event in document.events:
        if not event.get("key"):
            while f"event:{number}" in used:
                number += 1
            event = {"key": f"event:{number}", **event}
            used.add(f"event:{number}")
        events.append(event)
    references = {bus.number for bus in document.buses if bus.type == "ref"}

    def give(key: str, kind: str, wanted: int | str | None = None) -> None:
        if key in known:
            return
        idx: int | str = wanted if wanted is not None else f"{kind}_1"
        count = 1
        while (kind, str(idx)) in taken:
            count += 1
            idx = f"{kind}_{count}"
        taken.add((kind, str(idx)))
        known[key] = (kind, idx)

    for bus in document.buses:
        give(bus.key, "Bus", bus.number)
    for branch in branches_of(document):
        give(branch.key, "Line")
    for unit in document.generators:
        give(unit.key, "Slack" if unit.bus in references and unit.key in holds else "PV")
    for load in document.loads:
        give(load.key, "PQ")
        if load.zip is not None:
            give(split_key(load.key), SPLIT)
    for shunt in document.shunts:
        give(shunt.key, "Shunt")
    for device in document.devices:
        give(device.key, device.kind)
    held = HeldCase(document.model_copy(update={"events": events}), known)
    return _with_events(_with_machine_values(held))


def _with_machine_values(held: HeldCase) -> HeldCase:
    """``held`` with the rating and the source impedance of its machine on every unit with one.

    A file can hold its units and its machines apart (a ``.dyr`` beside a ``.raw``, two sheets
    of a workbook) and say two things of one machine. The studies that read them of the unit
    get what those with the machine's equations get.
    """
    machines = held.network.machines
    units = [
        _again(held, held, unit) if unit.key in machines else unit
        for unit in held.document.generators
    ]
    if all(now is was for now, was in zip(units, held.document.generators, strict=True)):
        return held
    return HeldCase(held.document.model_copy(update={"generators": units}), held.handles)


def _with_events(held: HeldCase) -> HeldCase:
    """``held`` with a handle for each device of ANDES that its events need, which is how a
    client names one of them. One that changes nothing as the case stands keeps the handle it had,
    so that it can still be taken out."""
    known = {key: handle for key, handle in held.handles.items() if handle[0] not in EVENT_KINDS}
    if not held.document.events:
        return held if len(known) == len(held.handles) else HeldCase(held.document, known)
    taken = {(kind, str(idx)) for kind, idx in held.handles.values()}
    found: dict[str, Handle] = {}
    needed = event_devices(held.document, known)
    for event, acting in zip(held.document.events, needed, strict=True):
        if not acting.devices and acting.problem is None and event["key"] in held.handles:
            found[event["key"]] = held.handles[event["key"]]
        for at, (kind, _) in enumerate(acting.devices):
            key = str(event["key"]) + SECOND * at
            before = held.handles.get(key)
            if before is not None and before[0] == kind:
                found[key] = before
                continue
            number = 1
            while (kind, f"{kind}_{number}") in taken:
                number += 1
            taken.add((kind, f"{kind}_{number}"))
            found[key] = (kind, f"{kind}_{number}")
    return HeldCase(held.document, known | found)


_BUCKETS = {
    "Bus": "bus",
    "PV": "generator",
    "Slack": "generator",
    "PQ": "load",
    "Shunt": "shunt",
    "ShuntSw": "shunt",
    "ShuntTD": "shunt",
}


def dependents_of(held: HeldCase, keys: Iterable[str]) -> list[str]:
    """The devices that name one of ``keys``, those that name one of these, and so on, nearest
    first. The records of the network, which name a bus by its number, are not among them."""
    found: list[str] = []
    named = set(keys)
    waiting = list(held.document.devices)
    while True:
        nearer = [
            device.key
            for device in waiting
            if device.key not in named
            and any(
                not named.isdisjoint([ref] if isinstance(ref, str) else ref)
                for ref in device.refs.values()
            )
        ]
        if not nearer:
            return found
        found += nearer
        named.update(nearer)


def device_key_for(held: HeldCase, kind: str, idx: int | str, refs: Iterable[str]) -> str:
    """A new key for a device of ``kind`` that is connected to ``refs``: that of its unit with
    its role in it, or its kind and its idx where it works for none."""
    unit = next(
        (
            found
            for ref in refs
            if (
                found := ref
                if ref.startswith("gen:") and "/" not in ref
                else unit_of(ref, held.records)
            )
        ),
        None,
    )
    return free_key(held.handles, kind, idx, unit)


def free_key(taken: Container[str], kind: str, idx: int | str, unit: str | None) -> str:
    """The first key that is not in ``taken`` for a device of ``kind`` that works for ``unit``."""
    names = [other_key(kind, idx)]
    if unit is not None:
        role = role_of_model(kind)
        names = [unit_model_key(unit, role), unit_model_key(unit, role, kind)]
    for name in names:
        if name not in taken:
            return name
    number = 2
    while f"{names[-1]}-{number}" in taken:
        number += 1
    return f"{names[-1]}-{number}"


def key_entry(held: HeldCase, key: str) -> KeyEntry:
    """The entry of the key book for an element of ``held``."""
    kind, idx = held.handles[key]
    if kind == "Line":
        bucket = "transformer" if isinstance(held.records[key], TransformerRecord) else "line"
    else:
        bucket = _BUCKETS.get(kind) or ("dynamic" if key.startswith("gen:") else "other")
    return KeyEntry(key, bucket, kind, idx, "file")


def book_of(held: HeldCase) -> KeyBook:
    """The key book of a case that was read with its keys."""
    book = KeyBook()
    follow_keys(book, held)
    return book


def follow_keys(book: KeyBook, held: HeldCase, given: Mapping[str, KeyEntry] | None = None) -> None:
    """Make ``book`` hold the elements of ``held``, no more and no fewer.

    ``given`` has the entries of elements the book had before, so that one that comes back is
    entered as it was.
    """
    book.retain({(kind, str(idx)) for kind, idx in held.handles.values()})
    for key, (kind, idx) in held.handles.items():
        if kind in EVENT_KINDS or book.has(kind, idx):
            continue
        book.assign((given or {}).get(key) or key_entry(held, key))
    book.number_buses(held.numbers)


def as_dict(held: HeldCase) -> dict[str, Any]:
    """An open case as JSON has it: the document and the handle of each element."""
    return {
        HELD_MARK: 1,
        "handles": {key: list(handle) for key, handle in held.handles.items()},
        "document": held.document.model_dump(mode="json", by_alias=True),
    }


def from_dict(data: Mapping[str, Any]) -> HeldCase:
    """The open case :func:`as_dict` wrote. Raises ``ValueError`` for anything else."""
    if data.get(HELD_MARK) != 1:
        raise ValueError("this is no open case of TENSA, or one a newer TENSA wrote")
    document = CaseDocument.model_validate(data["document"])
    return open_case(document, {key: (kind, idx) for key, (kind, idx) in data["handles"].items()})


def params_with_idx(held: HeldCase, key: str) -> tuple[str, dict[str, Any]]:
    """The kind of an element and its params as a client gives them: references by idx."""
    if held.handles[key][0] == SPLIT:
        load = held.records[key.removesuffix(_SPLIT_END)]
        assert isinstance(load, LoadRecord)
        return SPLIT, {"pq": held.handles[load.key][1], **shares_of(load, held.network), "u": 1}
    record = held.records[key]
    kind = held.handles[key][0]
    if isinstance(record, DeviceRecord):
        params: dict[str, Any] = dict(record.params)
        for name, target in record.refs.items():
            if isinstance(target, list):
                params[name] = [held.handles[item][1] for item in target]
            else:
                params[name] = held.handles[target][1]
    else:
        params = params_of(record, held.network, kind)[1]
        for name in _bus_params(kind):
            if name in params:
                params[name] = held.idx_of_bus.get(params[name], params[name])
    params["u"] = int(record.in_service)
    if record.name is not None:
        params["name"] = record.name
    return kind, params


def _bus_params(kind: str) -> list[str]:
    """The params of ``kind`` that name a bus."""
    return [
        name
        for name, item in kinds()[kind]["params"].items()
        if item["type"] == "reference" and item.get("to") in _BUS_LIKE
    ]


def clean(kind: str, params: Mapping[str, Any]) -> dict[str, Any]:
    """``params`` with the numbers a client wrote as text read as numbers, and a switch as 0 or 1."""
    known = kinds()[kind]["params"]
    cleaned: dict[str, Any] = {}
    for name, value in params.items():
        item = known.get(name, {})
        if hasattr(value, "tolist"):
            value = value.tolist()
        if isinstance(value, bool):
            value = int(value)
        elif isinstance(value, str) and item.get("type") in ("number", "flag"):
            try:
                number = float(value)
            except ValueError:
                cleaned[name] = value
                continue
            value = int(number) if number.is_integer() and "." not in value else number
        if isinstance(value, float) and math.isnan(value):
            value = None
        cleaned[name] = value
    return cleaned


def apply_op(held: HeldCase, op: Op) -> HeldCase:
    """``held`` with one edit made: an element added, changed or deleted, or values filled in.

    The key of an added element is on the entry of the log, where it was put when the element
    was first added, so that applying the log again gives every element the key it had.
    """
    if isinstance(op, AddOp):
        after = _add(held, op)
    elif isinstance(op, EditOp):
        after = _edit(held, op)
    elif isinstance(op, FillOp):
        after = fill(held, op.values)
    else:
        after = _delete(held, op)
    return _with_events(after) if held.document.events else after


def apply_ops(held: HeldCase, ops: Iterable[Op]) -> HeldCase:
    for op in ops:
        held = apply_op(held, op)
    return held


def _add(held: HeldCase, op: AddOp) -> HeldCase:
    if op.key is None:
        raise ValueError(f"{op.model} {op.params.get('idx')!r} was added without a key")
    params = clean(op.model, op.params)
    idx = op.params["idx"]
    after = HeldCase(held.document, {**held.handles, op.key: (op.model, idx)})
    if op.model == SPLIT:
        return _split(after, params)
    if op.model not in NETWORK_KINDS:
        device = _device(after, op.model, op.key, params, None)
        return rerated(_put(after, device), held, device)
    if op.model == "Bus":
        if op.number is None:
            raise ValueError(f"bus {idx!r} was added without a number")
        record = _record(after, "Bus", op.key, str(op.number), params, None)
        return _put(after, record)
    known = kinds()[op.model]["params"]
    # A unit without a rating is one the case does not say it of, not one of 100 MVA.
    unsaid = {"Sn"} if op.model in ("PV", "Slack") else set()
    defaults = {name: known[name]["default"] for name in _BASES if name in known and name not in unsaid}
    params = defaults | {name: value for name, value in params.items() if value is not None}
    ident = _ident(after, op.model, op.key, params, None)
    record = _record(after, op.model, op.key, ident, params, None)
    if isinstance(record, GeneratorRecord):
        record = with_operation(record, checked_unit_params(op.model, op.params))
    return _settle(_put(after, record), held, {_bus_of(record)})


def _edit(held: HeldCase, op: EditOp) -> HeldCase:
    key = held.keys.get((op.model, str(op.idx)))
    if key is None:
        raise KeyError(f"no {op.model} with idx={op.idx!r}")
    given = clean(op.model, op.params)
    if op.model == SPLIT:
        return _split(held, params_with_idx(held, key)[1] | given)
    kind, params = params_with_idx(held, key)
    params |= {name: value for name, value in given.items() if name not in UNIT_PARAMS}
    before = held.records[key]
    if isinstance(before, DeviceRecord):
        device = _device(held, kind, key, params, before)
        return rerated(_put(held, device), held, before, device)
    ident = _ident(held, kind, key, params, before)
    record = _record(held, kind, key, ident, params, before)
    if isinstance(record, GeneratorRecord):
        record = with_operation(record, checked_unit_params(kind, op.params))
        record = _with_its_reactance(record, before, held)
    after = _put(held, record)
    if isinstance(record, BusRecord):
        return _rebased(after, held, record.number)
    # A unit that is given a voltage to hold is to hold it, whatever its bus was before.
    asked = {_bus_of(record)} if given.get("v0") is not None else set()
    return _settle(after, held, {_bus_of(before), _bus_of(record)}, asked)


def _delete(held: HeldCase, op: DeleteOp) -> HeldCase:
    keys = {held.keys.get((kind, str(idx))) for kind, idx in op.devices}
    gone = {key for key in keys if key is not None}
    buses: set[int] = set()
    units: set[str] = set()
    lists: dict[str, list[Any]] = {}
    for key in gone:
        record = held.records.get(key)
        if isinstance(record, DeviceRecord):
            unit = record.refs.get("gen")
            units |= {unit} if isinstance(unit, str) and unit not in gone else set()
        elif record is not None and not isinstance(record, BusRecord):
            buses.add(_bus_of(record))
    for name in (*_LISTS, "devices"):
        records = getattr(held.document, name)
        kept = [record for record in records if record.key not in gone]
        if len(kept) != len(records):
            lists[name] = kept
    for key in gone:
        if key.endswith(_SPLIT_END) and (load_key := key.removesuffix(_SPLIT_END)) not in gone:
            loads = lists.get("loads", held.document.loads)
            lists["loads"] = [
                _constant_power(load, held.network) if load.key == load_key else load
                for load in loads
            ]
    events = [
        event
        for event in held.document.events
        if event["key"] not in gone and not {event.get("bus"), event.get("target")} & gone
    ]
    if len(events) != len(held.document.events):
        lists["events"] = events
    after = HeldCase(
        held.document.model_copy(update=lists),
        {
            key: handle
            for key, handle in held.handles.items()
            if key not in gone and key.removesuffix(_SPLIT_END) not in gone
        },
    )
    for unit in units:
        after = _rerate(after, held, unit)
    return _settle(after, held, buses)


# ----- the split of a load -----

_SPLIT_END = "/zip"


def split_key(load_key: str) -> str:
    """The key of the ``ZIP`` device that splits a load."""
    return f"{load_key}{_SPLIT_END}"


def _split(held: HeldCase, params: Mapping[str, Any]) -> HeldCase:
    load = held.records[held.key_of("PQ", params["pq"]) or ""]
    assert isinstance(load, LoadRecord)
    drawn = params_of(load, held.network)[1]
    return _put(held, with_power(load, drawn["p0"], drawn["q0"], held.network, dict(params)))


def _constant_power(load: LoadRecord, net: Network) -> LoadRecord:
    """``load`` with no say on how it varies with the voltage, drawing what it did."""
    drawn = params_of(load, net)[1]
    return load.model_copy(
        update={
            "p_mw": drawn["p0"] * net.base_mva,
            "q_mvar": drawn["q0"] * net.base_mva,
            "zip": None,
        }
    )


# ----- records -----


def _put(held: HeldCase, record: Record | DeviceRecord) -> HeldCase:
    """``held`` with ``record`` in the place of the one with its key, or as the last of its list.
    A branch that has become a transformer changes lists."""
    kind = held.handles[record.key][0]
    names = _LIST_OF.get(kind, ("devices",))
    own = names[0]
    if isinstance(record, TransformerRecord):
        own = names[1]
    lists: dict[str, list[Any]] = {}
    for name in names:
        records = list(getattr(held.document, name))
        at = next((i for i, held_one in enumerate(records) if held_one.key == record.key), None)
        if name == own:
            if at is None:
                records.append(record)
            else:
                records[at] = record
        elif at is not None:
            del records[at]
        lists[name] = records
    return HeldCase(held.document.model_copy(update=lists), held.handles)


def _record(
    held: HeldCase,
    kind: str,
    key: str,
    ident: str,
    params: Mapping[str, Any],
    before: Record | DeviceRecord | None,
) -> Record:
    values = dict(params)
    for name in _bus_params(kind):
        if values.get(name) not in (None, ""):
            values[name] = held.numbers[str(values[name])]
        else:
            values.pop(name, None)
    on = values.pop("u", None)
    record = record_of(kind, key, ident, values, held.network, cast("Record | None", before))
    return record if on is None else record.model_copy(update={"in_service": bool(on)})


def _device(
    held: HeldCase,
    kind: str,
    key: str,
    params: Mapping[str, Any],
    before: DeviceRecord | None,
) -> DeviceRecord:
    refs: dict[str, str | list[str]] = {}
    values: dict[str, Any] = {}
    known = kinds()[kind]["params"]
    for name, value in params.items():
        if name in ("idx", "u", "name") or value is None:
            continue
        item = known.get(name, {})
        if item.get("type") != "reference":
            values[name] = value
            continue
        target = str(item.get("to") or params.get(item.get("kind_in", ""), ""))
        many = isinstance(value, list)
        found = [held.key_of(target, one) for one in (value if many else [value])]
        if None in found:
            values[name] = value
        else:
            refs[name] = [one for one in found if one] if many else str(found[0])
    label = params.get("name")
    idx = held.handles[key][1]
    return DeviceRecord(
        key=key,
        kind=kind,
        name=str(label) if label and str(label) != str(idx) else None,
        refs=refs,
        params=values,
        values=before.values if before is not None else None,
        in_service=params.get("u", 1) != 0,
    )


def _bus_of(record: Any) -> int:
    bus: int = record.bus if hasattr(record, "bus") else record.from_bus
    return bus


def _ident(held: HeldCase, kind: str, key: str, params: Mapping[str, Any], before: Any) -> str:
    """The id of an element on its bus, or the circuit of a branch between its two.

    It is that of its key. One that stands elsewhere than its key says, because it was moved,
    keeps its id where it is free and takes the first free number where it is not.
    """
    if kind == "Bus":
        return str(before.number)
    names = ("bus1", "bus2") if kind == "Line" else ("bus",)
    ends = [held.numbers[str(params[name])] for name in names]
    if before is not None:
        stood = [before.from_bus, before.to_bus] if kind == "Line" else [before.bus]
        if stood == ends:
            return str(before.ckt if kind == "Line" else before.id)
    place = f"{_PLACE_OF[kind]}:" + "-".join(map(str, ends))
    taken = {
        str(record.ckt if kind == "Line" else record.id)
        for name in _LIST_OF[kind]
        for record in getattr(held.document, name)
        if record.key != key
        and (
            {record.from_bus, record.to_bus} == set(ends)
            if kind == "Line"
            else record.bus == ends[0]
        )
    }
    own = key.removeprefix(f"{place}-") if key.startswith(f"{place}-") and "~" not in key else ""
    if own and own not in taken:
        return own
    number = 1
    while str(number) in taken:
        number += 1
    return str(number)


def _settle(
    held: HeldCase, before: HeldCase, buses: set[int], asked: Set[int] = frozenset()
) -> HeldCase:
    """The type of each of ``buses`` by the generators that stand on it now.

    A bus whose voltage no unit holds stays one, with units that give the reactive power they
    are set to, until a unit is added to it or, for a bus of ``asked``, is given a voltage.
    """
    held_by: dict[int, set[str]] = {number: set() for number in buses}
    came = set(asked)
    stood = {generator.key: generator.bus for generator in before.document.generators}
    for generator in held.document.generators:
        if generator.bus in held_by:
            held_by[generator.bus].add(held.handles[generator.key][0])
            if stood.get(generator.key) != generator.bus:
                came.add(generator.bus)
    changed = []
    for bus in held.document.buses:
        if bus.number in buses and bus.type != "isolated":
            found = held_by[bus.number]
            free = bus.type == "pq" and bus.number not in came
            kind = "ref" if "Slack" in found else "pv" if found and not free else "pq"
            if kind != bus.type:
                bus = bus.model_copy(update={"type": kind})
        changed.append(bus)
    return HeldCase(held.document.model_copy(update={"buses": changed}), held.handles)


def _rebased(held: HeldCase, before: HeldCase, number: int) -> HeldCase:
    """``held`` after an edit of a bus: what stands on it keeps the params it was given on its
    own base, so what the document has on the base of the bus is worked out again."""
    for name in _LISTS[1:]:
        for record in getattr(before.document, name):
            ends = {record.from_bus, record.to_bus} if hasattr(record, "ckt") else {record.bus}
            if number in ends:
                held = _put(held, _again(held, before, record))
    return held


def rerated(held: HeldCase, before: HeldCase, *devices: DeviceRecord) -> HeldCase:
    """``held`` with the units ``devices`` work for rated as their machines now are."""
    for unit in {device.refs.get("gen") for device in devices}:
        if isinstance(unit, str):
            held = _rerate(held, before, unit)
    return held


def _rerate(held: HeldCase, before: HeldCase, unit: str) -> HeldCase:
    """``held`` with a unit rated again, as its machine now is."""
    record = before.records.get(unit)
    if not isinstance(record, GeneratorRecord) or unit not in held.records:
        return held
    return _put(held, _again(held, before, record))


def _with_its_reactance(record: Any, before: Any, held: HeldCase) -> Any:
    """``record`` with the subtransient reactance ``before`` had, for a unit without a machine.

    The parameters of a static generator have no place for it, so a unit that is written again
    from them would lose what the case gave it. A unit with a machine takes its machine's, and
    ``held`` is the case ``before`` is in.
    """
    if not isinstance(record, GeneratorRecord) or record.x_subtransient_pu is not None:
        return record
    if record.key in held.network.machines or not isinstance(before, GeneratorRecord):
        return record
    return record.model_copy(update={"x_subtransient_pu": before.x_subtransient_pu})


def _again(held: HeldCase, before: HeldCase, record: Any) -> Record:
    kind = held.handles[record.key][0]
    params = params_of(record, before.network, kind)[1]
    ident = record.ckt if hasattr(record, "ckt") else record.id
    after = record_of(kind, record.key, ident, params, held.network, record)
    kept: Record = _with_its_reactance(after, record, before)
    return kept


__all__ = [
    "NETWORK_KINDS",
    "HELD_MARK",
    "Handle",
    "HeldCase",
    "apply_op",
    "apply_ops",
    "as_dict",
    "book_of",
    "dependents_of",
    "device_key_for",
    "free_key",
    "follow_keys",
    "from_dict",
    "open_case",
    "params_with_idx",
    "split_key",
]
