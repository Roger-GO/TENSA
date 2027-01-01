"""Buses that a closed jumper joins, as one bus for an engine that has no jumpers.

A jumper has no impedance, so its two buses have one voltage, and no branch of an engine can
say that. ``join`` makes a document in which each set of joined buses is one bus. The names a
person uses stay those of the case: ``Joined.inward`` takes a request to the merged document and
``Joined.outward`` gives every joined bus its result back. What a jumper carries follows from
the balance at its buses (``Joined.carried``).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from itertools import count
from typing import Any

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import (
    BusRecord,
    CaseDocument,
    DeviceRecord,
    GeneratorRecord,
    LineRecord,
    LoadRecord,
    ShuntRecord,
    TransformerRecord,
)
from tensa.engines.keys import named
from tensa.engines.language import kinds
from tensa.engines.language.plain import elements_apart

_GROUP = "ACShort"
_RANK = {"ref": 0, "pv": 1, "pq": 2, "isolated": 3}
#: Options that say which buses to answer for, where another list of buses is what to study.
_ASKED = ("buses", "record_buses")
#: What is measured at a bus, and what of it is the same at every joined one.
_AT_A_BUS = frozenset({"v", "angle", "p_inj", "q_inj"})
_SAME = frozenset({"v", "angle"})
#: The rows of an answer that are not one result for each bus.
_NOT_BY_BUS = frozenset({"measurements"})
#: What of a joined bus is known better than this in MW and MVAr says what its jumpers carry.
_BALANCE_MW = 1e-3


def _ends(device: DeviceRecord) -> list[str]:
    params = kinds()[device.kind]["params"]
    return [str(ref) for name, ref in device.refs.items() if params[name].get("to") == "ACNode" and ref]


@dataclass
class Joined:
    """Which buses are one, and how a request and an answer pass between the two documents."""

    document: CaseDocument
    #: The bus each joined one is part of, the kept bus itself among them.
    kept: dict[str, str] = field(default_factory=dict)
    #: The two buses of each closed jumper.
    jumpers: dict[str, tuple[str, str]] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._members: dict[str, list[str]] = {}
        for bus in self.document.buses:
            if bus.key in self.kept:
                self._members.setdefault(self.kept[bus.key], []).append(bus.key)
        self._number = {bus.key: bus.number for bus in self.document.buses}
        self._key = {bus.number: bus.key for bus in self.document.buses}
        self._order = {bus.key: at for at, bus in enumerate(self.document.buses)}
        placed: list[GeneratorRecord | LoadRecord | ShuntRecord] = [
            *self.document.generators, *self.document.loads, *self.document.shunts,
        ]
        self._at = {record.key: record.bus for record in placed}
        branches: list[LineRecord | TransformerRecord] = [
            *self.document.lines, *self.document.transformers,
        ]
        self._between = {branch.key: (branch.from_bus, branch.to_bus) for branch in branches}

    def members(self, key: str) -> list[str]:
        """The buses of the case that are the bus ``key`` of the merged document."""
        return self._members.get(key, [key])

    # A request

    def inward(self, value: Any) -> Any:
        """``value`` with the name of the kept bus for each joined one, once in a list of names."""
        if isinstance(value, str):
            return self.kept.get(value, value)
        if isinstance(value, Mapping):
            return {name: self.inward(part) for name, part in value.items()}
        if isinstance(value, list | tuple):
            parts = [self.inward(part) for part in value]
            return list(dict.fromkeys(parts)) if parts and all(isinstance(p, str) for p in parts) else parts
        return value

    # An answer

    def outward(self, answer: Any, args: Mapping[str, Any]) -> Any:
        """``answer`` with a result for every joined bus that ``args`` asks of, and the ends and
        the buses of the case on its branches and units."""
        options = args.get("options") or {}
        asked = {
            key
            for given in (args, options)
            for name in _ASKED
            for key in given.get(name) or ()
            if isinstance(key, str)
        }
        return self._out(answer, asked, None)

    def _of(self, key: Any, asked: set[str]) -> list[str]:
        """The buses to answer for where the merged document has ``key``."""
        found = self.members(key)
        return [bus for bus in found if bus in asked] or found if asked else found

    def _out(self, value: Any, asked: set[str], owner: str | None) -> Any:
        if isinstance(value, Mapping):
            return self._mapping(value, asked, owner)
        if isinstance(value, list):
            return self._rows(value, asked)
        return value

    def _mapping(self, value: Mapping[Any, Any], asked: set[str], owner: str | None) -> dict[Any, Any]:
        key = value.get("key", owner)
        found: dict[Any, Any] = {}
        for name, part in value.items():
            bus, bar, rest = name.partition("|") if isinstance(name, str) else (name, "", "")
            if name in _NOT_BY_BUS:
                found[name] = part
                continue
            whole = self._out(part, asked, name if isinstance(name, str) else None)
            if bus in self._members:
                for other in self._of(bus, asked):
                    # A table of names has the name again, as what the engine calls it.
                    same = other if whole == bus else whole
                    found[f"{other}{bar}{rest}"] = value.get(f"{other}{bar}{rest}", same) if other != bus else same
            else:
                found[name] = whole
        self._put_back(found, key)
        if self._members.keys() & value.keys() and all(name in self._order for name in found):
            return dict(sorted(found.items(), key=lambda item: self._order[item[0]]))
        return found

    def _put_back(self, row: dict[Any, Any], key: Any) -> None:
        """The bus of a unit and the ends of a branch, as the case has them."""
        if isinstance(key, str) and key in self._at and "bus" in row:
            number = self._at[key]
            row["bus"] = self._key[number] if isinstance(row["bus"], str) else number
        if isinstance(key, str) and key in self._between and "from_idx" in row:
            row["from_idx"], row["to_idx"] = (str(number) for number in self._between[key])
        names = row.get("keys")
        if "from" in row and "to" in row and isinstance(names, list) and names and names[0] in self._between:
            row["from"], row["to"] = self._between[names[0]]

    def _rows(self, rows: list[Any], asked: set[str]) -> list[Any]:
        present = {row["key"] for row in rows if isinstance(row, Mapping) and isinstance(row.get("key"), str)}
        found: list[Any] = []
        for row in rows:
            whole = self._out(row, asked, None)
            name = row.get("key", row.get("name")) if isinstance(row, Mapping) else None
            if not isinstance(name, str):
                found.append(whole)
                continue
            # The series of a run are named ``<quantity>|<key>``.
            quantity, bar, key = name.rpartition("|")
            if key not in self._members or (not bar and "key" not in row):
                found.append(whole)
                continue
            for other in self._of(key, asked):
                if other != key and other in present:
                    continue
                copy = dict(whole)
                copy["key" if "key" in row else "name"] = f"{quantity}{bar}{other}"
                if isinstance(row.get("bus"), int) and not isinstance(row.get("bus"), bool):
                    copy["bus"] = self._number[other]
                found.append(copy)
        return found

    def widen(self, answer: dict[str, Any]) -> dict[str, Any]:
        """A matrix with a column for a power at each bus, for every bus of the case; of any other
        matrix of the buses, a note on the ones that are one node."""
        rows, cols = answer["rows"], answer["cols"]
        at = {col["key"]: place for place, col in enumerate(cols) if "key" in col}
        on_rows = any("key" in row for row in rows)
        if at and not on_rows and answer["kind"] in ("ptdf", "otdf"):
            keys = [bus for col in cols for bus in self.members(col["key"])]
            places = [at[self.kept.get(key, key)] for key in keys]
            answer["values"] = [[row[place] for place in places] for row in answer["values"]]
            answer["cols"] = [{"bus": self._number[key], "key": key} for key in keys]
            answer["n_cols"] = len(keys)
            answer["n_entries"] = len(rows) * len(keys)
        elif at or on_rows:
            answer["notes"] = [*(answer.get("notes") or []), *self.nodes()]
        for row in rows:
            self._put_back(row, None)
        return answer

    def nodes(self) -> list[str]:
        """What stands for the joined buses in an answer that has them once."""
        return [
            f"{key} stands for {named([other for other in members if other != key])} as well, which "
            "a closed jumper joins to it."
            for key, members in self._members.items()
        ]

    # The jumpers

    def carried(self, answer: Mapping[str, Any]) -> list[str]:
        """What each jumper carries in a power flow, by the balance of the buses on one side."""
        left: dict[str, complex] = dict.fromkeys(self.kept, 0j)

        def add(number: int, p: Any, q: Any, sign: float) -> None:
            key = self._key[number]
            if key in left:
                left[key] += sign * complex(p or 0.0, q or 0.0)

        for key, unit in answer["generator_outputs"].items():
            add(self._at[key], unit["p"], unit["q"], 1.0)
        for key, load in answer["load_consumption"].items():
            add(self._at[key], load["p"], load["q"], -1.0)
        for key, flow in answer["line_flows"].items():
            first, second = self._between[key]
            add(first, flow["p"], flow["q"], -1.0)
            add(second, flow["p_to"], flow.get("q_to"), -1.0)
        dc = answer["summary"]["load_q"] is None
        for shunt in self.document.shunts:
            volts = answer["bus_voltages"].get(self._key[shunt.bus]) or 0.0
            if shunt.in_service:
                size = 1.0 if dc else volts**2
                add(shunt.bus, (shunt.g_mw or 0.0) * size, -(shunt.b_mvar or 0.0) * size, -1.0)
        said: list[str] = []
        unsettled: list[str] = []
        for buses in self._members.values():
            jumpers = {k: ends for k, ends in self.jumpers.items() if ends[0] in buses}
            total = sum((left[bus] for bus in buses), 0j)
            off = max(abs(total.real), 0.0 if dc else abs(total.imag))
            if len(jumpers) >= len(buses) or off > _BALANCE_MW:
                unsettled += jumpers
                continue
            for jumper, ends in jumpers.items():
                start, end = ends
                power = sum((left[bus] for bus in self._side(start, jumper, jumpers)), 0j)
                text = f"{power.real:.6g} MW" + ("" if dc else f" and {power.imag:.6g} MVAr")
                said.append(f"{jumper} carries {text} from {start} to {end}.")
        if unsettled:
            said.append(
                f"What these jumpers carry is not known: {named(unsettled)}. Several of them join the "
                "same buses, or something else at the buses takes power that the answer does not list."
            )
        return said

    def _side(self, start: str, without: str, jumpers: Mapping[str, tuple[str, str]]) -> set[str]:
        """The buses joined to ``start`` with one jumper open."""
        reached = {start}
        while more := {
            bus
            for key, ends in jumpers.items()
            if key != without and reached & {*ends}
            for bus in ends
        } - reached:
            reached |= more
        return reached


    # Measurements

    def measured(self, rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
        """The measurements of a request at the buses of the merged document, and what to say.

        What is measured of a voltage at several joined buses is one measurement, their mean with
        the weights an estimator gives them. A power put in at a joined bus is a part of that of
        the whole, which is known when every one of its buses has a measurement.
        """
        found: list[dict[str, Any]] = []
        groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for row in rows:
            key = row.get("key")
            if key in self.kept and row.get("type") in _AT_A_BUS and row.get("sigma"):
                groups.setdefault((str(row["type"]), self.kept[key]), []).append(row)
            else:
                found.append(row)
        one: list[str] = []
        partly: list[str] = []
        for (quantity, key), given in groups.items():
            named_buses = [str(row["key"]) for row in given]
            values = [float(row["value"]) for row in given]
            sigmas = [float(row["sigma"]) for row in given]
            if quantity in _SAME:
                weights = [1.0 / sigma**2 for sigma in sigmas]
                value = sum(v * w for v, w in zip(values, weights, strict=True)) / sum(weights)
                sigma = sum(weights) ** -0.5
            elif {*named_buses} == {*self._members[key]}:
                value, sigma = sum(values), sum(sigma**2 for sigma in sigmas) ** 0.5
            else:
                partly += [f"{quantity} of {bus}" for bus in named_buses]
                continue
            if len(given) > 1:
                one.append(f"{quantity} of {named(named_buses)}")
            found.append({"type": quantity, "key": key, "value": value, "sigma": sigma})
        notes = []
        if one:
            notes.append(
                f"A closed jumper joins these buses, so what is measured at them is taken together: {named(one)}."
            )
        if partly:
            notes.append(
                "These measurements are not used, because what the closed jumper there carries is not "
                f"measured: {named(partly)}."
            )
        return found, notes


def _free_ids(records: Iterable[Any], bus_of: Any) -> dict[str, str]:
    """An id for each record that has the id of another one on the same bus or between the same."""
    taken: dict[Any, set[str]] = {}
    changed: dict[str, str] = {}
    for record, ident in records:
        used = taken.setdefault(bus_of(record), set())
        if ident in used:
            ident = next(str(number) for number in count(1) if str(number) not in used)
            changed[record.key] = ident
        used.add(ident)
    return changed


def _one_bus(members: list[BusRecord], notes: list[str]) -> BusRecord:
    """The bus that stands for ``members``: a reference before one whose voltage a unit holds."""
    kept = min(members, key=lambda bus: _RANK[bus.type])
    volts = {bus.vn_kv for bus in members if bus.vn_kv}
    names = named([bus.key for bus in members])
    if len(volts) > 1:
        raise ElementValidationError(
            f"a closed jumper joins {names}, whose base voltages are {', '.join(f'{v:g}' for v in sorted(volts))} "
            "kV; open the jumper or put a transformer between them"
        )
    areas = {bus.area for bus in members}
    if len(areas) > 1:
        notes.append(
            f"A closed jumper joins {names}, which are in several areas. All that is at them counts "
            f"for the area of {kept.key}."
        )
    low = [bus.v_min_pu for bus in members if bus.v_min_pu is not None]
    high = [bus.v_max_pu for bus in members if bus.v_max_pu is not None]
    return kept.model_copy(
        update={
            "vn_kv": next(iter(volts), None),
            "v_min_pu": max(low) if low else None,
            "v_max_pu": min(high) if high else None,
        }
    )


def jumper_ends(document: CaseDocument) -> dict[str, tuple[str, str]]:
    """The two buses of each jumper that is closed between buses in service, by its key."""
    live = {bus.key for bus in document.buses if bus.in_service and bus.type != "isolated"}
    found: dict[str, tuple[str, str]] = {}
    for device in document.devices:
        if kinds()[device.kind]["group"] != _GROUP or not device.in_service:
            continue
        ends = _ends(device)
        if len(ends) == 2 and ends[0] != ends[1] and live.issuperset(ends):
            found[device.key] = (ends[0], ends[1])
    return found


def join(document: CaseDocument) -> tuple[CaseDocument, Joined | None]:
    """``document`` with the buses of each closed jumper as one, and what was joined; the document
    itself, and None, where no jumper is closed between two buses in service."""
    records = {bus.key: bus for bus in document.buses if bus.in_service and bus.type != "isolated"}
    jumpers = jumper_ends(document)
    group = {key: key for key in records}

    def root(key: str) -> str:
        while group[key] != key:
            key = group[key]
        return key

    for first, second in jumpers.values():
        group[root(second)] = root(first)
    if not jumpers:
        return document, None

    sets: dict[str, list[BusRecord]] = {}
    for key, bus in records.items():
        sets.setdefault(root(key), []).append(bus)
    notes: list[str] = []
    merged = {
        bus.key: (_one_bus(members, notes), members)
        for members in sets.values()
        if len(members) > 1
        for bus in members
    }
    kept = {key: one.key for key, (one, _members) in merged.items()}
    number = {bus.number: bus.number for bus in document.buses} | {
        records[key].number: one.number for key, (one, _members) in merged.items()
    }
    # Whether a unit holds a voltage is said by the type of its own bus.
    follows = {
        bus.number for one, members in merged.values() if one.type != "pq" for bus in members if bus.type == "pq"
    }

    def moved(items: list[Any]) -> list[Any]:
        ids = _free_ids(((item, str(item.id).strip()) for item in items), lambda item: number[item.bus])
        found = []
        for item in items:
            update: dict[str, Any] = {"bus": number[item.bus]}
            if item.key in ids:
                update["id"] = ids[item.key]
            if getattr(item, "regulated_bus", None) is not None:
                update["regulated_bus"] = number.get(item.regulated_bus, item.regulated_bus)
            if item.bus in follows and getattr(item, "v_set_pu", None) is not None:
                update["v_set_pu"] = None
            found.append(item.model_copy(update=update))
        return found

    def between(items: list[Any], ids: dict[str, str]) -> list[Any]:
        return [
            item.model_copy(
                update={"from_bus": number[item.from_bus], "to_bus": number[item.to_bus]}
                | ({"ckt": ids[item.key]} if item.key in ids else {})
            )
            for item in items
        ]

    branches: list[LineRecord | TransformerRecord] = [*document.lines, *document.transformers]
    circuits = _free_ids(
        ((item, str(item.ckt).strip()) for item in branches),
        lambda item: frozenset((number[item.from_bus], number[item.to_bus])),
    )
    devices = [
        device.model_copy(
            update={
                "refs": {
                    name: kept.get(ref, ref) if isinstance(ref, str) else ref
                    for name, ref in device.refs.items()
                }
            }
        )
        for device in document.devices
        if device.key not in jumpers
    ]
    joined = Joined(document, kept, jumpers, notes)
    apart = elements_apart(document.devices)
    left = elements_apart(devices)
    said = [
        note if note != apart else left for note in document.notes if note != apart or left is not None
    ]
    return (
        document.model_copy(
            update={
                "buses": [
                    merged[bus.key][0] if bus.key in kept else bus
                    for bus in document.buses
                    if kept.get(bus.key, bus.key) == bus.key
                ],
                "lines": between(document.lines, circuits),
                "transformers": between(document.transformers, circuits),
                "generators": moved(document.generators),
                "loads": moved(document.loads),
                "shunts": moved(document.shunts),
                "devices": devices,
                "notes": said,
            }
        ),
        joined,
    )


__all__ = ["Joined", "join"]
