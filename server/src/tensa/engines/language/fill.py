"""The values an analysis waits for, put into an open case in one step.

An analysis can need a value of many elements at once: the cost of every generator, the voltage
limits of every bus. :func:`fill` takes them all, by key and field, and makes one new case of
them or refuses them all with what is wrong of each (:class:`FillError`), so a case is never
left half filled.

The fields are those of the case document, with its units and bases, and nothing is converted.
Four of them are not the name of one field of a record: ``cost_c2``, ``cost_c1`` and ``cost_c0``
are the terms of a cost curve in $/MW2h, $/MWh and $/h, and ``GENCLS.M`` with ``GENCLS.xd1``
give a generator a classical machine, which is an element of its own.

:data:`FIELDS` is the one list of what can be filled in. The names, the units and the columns of
the workbook are read from the workbook's own table.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, replace
from functools import cache
from typing import Any, Literal

from tensa.core.errors import ElementValidationError, FillError, FillProblem
from tensa.engines.andes.elements import with_operation
from tensa.engines.case_doc import (
    BusRecord,
    CaseDocument,
    DeviceRecord,
    GeneratorOp,
    GeneratorRecord,
    LineRecord,
    LoadRecord,
    TransformerRecord,
)
from tensa.engines.distributed_slack import islands
from tensa.engines.language.workbook import (
    BUSES,
    COSTS,
    GENERATORS,
    LINES,
    LOADS,
    SYSTEM,
    TRANSFORMERS,
    column_text,
)
from tensa.engines.unit_models import require_room

#: The kinds of element a value belongs to, in the words the page uses, and the whole system.
FilledKind = Literal["system", "bus", "line", "transformer", "generator", "load"]
#: The key the values of the system itself go under.
SYSTEM_KEY = "system"
#: The machine a generator is given by its inertia and its reactance alone.
CLASSICAL = "GENCLS"

_SHEET: dict[FilledKind, str] = {
    "system": SYSTEM, "bus": BUSES, "line": LINES, "transformer": TRANSFORMERS,
    "generator": GENERATORS, "load": LOADS,
}


@dataclass(frozen=True)
class FillField:
    """One field that can be filled in, and what it can hold.

    ``column`` is the field of the workbook, where it is another one or on another sheet than
    that of the element. ``above`` is a bound a value has to be over, ``least`` and ``most`` are
    the lowest and the highest it can be.
    ``base`` marks a value that others are per unit of: one that is given already cannot be
    replaced here, since they would change their meaning with it. A field with ``choices`` takes
    those alone, each with what giving it does.
    """

    name: str
    column: tuple[str, str] | None = None
    label: str = ""
    unit: str | None = None
    above: float | None = None
    least: float | None = None
    most: float | None = None
    whole: bool = False
    nonzero: bool = False
    base: bool = False
    choices: tuple[tuple[str | bool, str], ...] = ()

    def choice_for(self, value: Any = None) -> tuple[str | bool, str]:
        """The choice of ``value`` with what it does, and the first where it is none of them."""
        return next((one for one in self.choices if one[0] == value), self.choices[0])


def _cost(name: str, label: str, unit: str, least: float | None = None) -> FillField:
    return FillField(name, (COSTS, "cost.values"), label, unit, least=least)


def _operation(name: str, column: str | None = None, least: float | None = 0.0) -> FillField:
    return FillField(name, (COSTS, column or name), least=least)


_BRANCH = (
    FillField("r_pu"),
    FillField("x_pu", nonzero=True),
    FillField("b_pu"),
    FillField("rate_a_mva", above=0.0),
    FillField("angle_min_deg", least=-360.0),
    FillField("angle_max_deg", least=-360.0),
)
_LISTED: dict[FilledKind, tuple[FillField, ...]] = {
    "system": (FillField("base_mva", above=0.0, base=True), FillField("freq_hz", above=0.0)),
    "bus": (
        FillField("vn_kv", above=0.0, base=True),
        FillField("v_min_pu", least=0.0),
        FillField("v_max_pu", above=0.0),
        FillField("area", least=0.0, whole=True),
        FillField(
            "type", choices=(("ref", "Make it the reference bus"), ("pv", "Have it hold its voltage alone"))
        ),
    ),
    "line": _BRANCH,
    "transformer": (*_BRANCH, FillField("rate_mva", above=0.0, base=True), FillField("tap", above=0.0)),
    "generator": (
        FillField("in_service", choices=((True, "Put it in service"),)),
        FillField("p_mw"),
        FillField("v_set_pu", above=0.0),
        FillField("q_min_mvar"),
        FillField("q_max_mvar"),
        FillField("mbase_mva", above=0.0, base=True),
        FillField("r_source_pu", least=0.0),
        FillField("x_subtransient_pu", above=0.0),
        FillField("rated_power_factor", above=0.0, most=1.0),
        _operation("p_min_mw", least=None),
        _operation("p_max_mw", least=None),
        _cost("cost_c1", "Cost of a MWh", "$/MWh"),
        _cost("cost_c2", "Quadratic part of the cost", "$/MW²h", 0.0),
        _cost("cost_c0", "Cost of running at 0 MW", "$/h"),
        _operation("ramp_up_mw_per_min"),
        _operation("ramp_down_mw_per_min"),
        _operation("min_up_h"),
        _operation("min_down_h"),
        _operation("startup_usd", "cost.startup_usd"),
        _operation("shutdown_usd", "cost.shutdown_usd"),
        FillField(f"{CLASSICAL}.M", (CLASSICAL, "M"), "Inertia constant, 2H", "s", above=0.0),
        FillField(f"{CLASSICAL}.xd1", (CLASSICAL, "xd1"), "Transient reactance", above=0.0),
    ),
    "load": (FillField("p_mw"), FillField("q_mvar")),
}
#: What can be filled in, by the kind of element and the name of the field.
FIELDS: Mapping[FilledKind, Mapping[str, FillField]] = {
    kind: {item.name: item for item in listed} for kind, listed in _LISTED.items()
}

#: The fields ``with_operation`` knows by the names of the API's edits.
EDIT_NAME_OF = {
    "cost_c2": "cost_c2", "cost_c1": "cost_c1", "cost_c0": "cost_c0",
    "ramp_up_mw_per_min": "ramp_up", "ramp_down_mw_per_min": "ramp_down",
    "min_up_h": "min_up", "min_down_h": "min_down",
    "startup_usd": "cost_startup", "shutdown_usd": "cost_shutdown",
}  # fmt: skip
_LIMITS = ("p_min_mw", "p_max_mw")
#: A pair of limits of one record, and what the two are.
_PAIRS: tuple[tuple[str, str, str], ...] = (
    ("p_min_mw", "p_max_mw", "active power"),
    ("q_min_mvar", "q_max_mvar", "reactive power"),
    ("v_min_pu", "v_max_pu", "voltage"),
    ("angle_min_deg", "angle_max_deg", "angle"),
)


@dataclass(frozen=True)
class FieldText:
    """A field as a person reads it, with the column of the workbook that holds it."""

    label: str
    unit: str
    sheet: str
    column: str
    help: str


@cache
def field_text(kind: FilledKind, field: str) -> FieldText:
    """What ``field`` of an element of ``kind`` is called, and where the workbook has it."""
    item = FIELDS[kind][field]
    sheet, name = item.column or (_SHEET[kind], field)
    column = column_text(sheet, name)
    unit = item.unit if item.unit is not None else column.unit or ""
    return FieldText(
        item.label or column.label, unit.replace("p.u.", "pu"), sheet, column.header, column.help
    )


def kind_of(record: Any) -> FilledKind | None:
    """The kind of element a record of the document is, ``None`` for one nothing is filled in of."""
    found: tuple[tuple[type, FilledKind], ...] = (
        (BusRecord, "bus"), (LineRecord, "line"), (TransformerRecord, "transformer"),
        (GeneratorRecord, "generator"), (LoadRecord, "load"),
    )
    return next((kind for held, kind in found if isinstance(record, held)), None)


def value_of(record: Any, field: str) -> Any:
    """What a record has in ``field``, ``None`` where it says nothing.

    A cost that is not a polynomial of degree 2 or less has no terms to give.
    """
    if field in type(record).model_fields:
        return getattr(record, field)
    op = getattr(record, "op", None)
    if op is None:
        return None
    if field in GeneratorOp.model_fields:
        return getattr(op, field)
    if op.cost is None or "." in field:
        return None
    if field in ("startup_usd", "shutdown_usd"):
        return getattr(op.cost, field)
    terms = op.cost.coefficients or []
    if op.cost.kind != "polynomial" or not 0 < len(terms) <= 3:
        return None
    return dict(zip(("cost_c2", "cost_c1", "cost_c0"), [0.0, 0.0, *terms][-3:], strict=True))[field]


def _checked(item: FillField, value: Any) -> Any:
    """``value`` as the field takes it. Raises ``ValueError`` with what it has to be."""
    if item.choices:
        found = next((choice for choice, _act in item.choices if choice == value), None)
        if found is None:
            raise ValueError(
                f"it has to be {' or '.join(str(one).lower() for one, _act in item.choices)}"
            )
        return found
    if isinstance(value, str):
        text = value.strip()
        try:
            value = float(text)
        except ValueError:
            raise ValueError(f"{text!r} is not a number" if text else "it is empty") from None
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise ValueError("it has to be a number")
    if item.whole and float(value) != int(value):
        raise ValueError("it has to be a whole number")
    if item.above is not None and value <= item.above:
        raise ValueError(f"it has to be above {item.above:g}")
    if item.least is not None and value < item.least:
        raise ValueError(f"it cannot be below {item.least:g}")
    if item.most is not None and value > item.most:
        raise ValueError(f"it cannot be above {item.most:g}")
    if item.nonzero and value == 0.0:
        raise ValueError("it cannot be 0")
    return int(value) if item.whole else float(value)


def fill(held: Any, values: Mapping[str, Mapping[str, Any]]) -> Any:
    """``held`` (a ``HeldCase``) with every value of ``values``, by key and field.

    Raises :class:`FillError` with everything that is wrong, and then nothing was taken.
    """
    problems: list[FillProblem] = []
    given: dict[str, dict[str, Any]] = {}
    for key, fields in values.items():
        record = held.document if key == SYSTEM_KEY else held.records.get(key)
        kind: FilledKind | None = "system" if key == SYSTEM_KEY else kind_of(record)
        if record is None or kind is None:
            reason = "is not in the case" if record is None else "has no value to fill in"
            problems.append(FillProblem(key, "", f"{key} {reason}"))
            continue
        for name, value in fields.items():
            item = FIELDS[kind].get(name)
            if item is None:
                known = ", ".join(FIELDS[kind])
                problems.append(FillProblem(key, name, f"a {kind} has no field {name}; it has {known}"))
                continue
            try:
                checked = _checked(item, value)
            except ValueError as exc:
                said = field_text(kind, name)
                problems.append(FillProblem(key, name, f"{said.label} of {key}: {exc}"))
                continue
            before = None if key == SYSTEM_KEY and record is None else value_of(record, name)
            if item.base and before and before != checked:
                problems.append(FillProblem(
                    key, name,
                    f"{field_text(kind, name).label} of {key} is {before:g} already, and other values "
                    "are per unit of it. Change it in the table of the elements",
                ))
                continue
            given.setdefault(key, {})[name] = checked
    if not problems:
        filled = _Filling(held, given)
        problems = filled.problems
        if not problems:
            return filled.case
    raise FillError(problems)


class _Filling:
    """One set of checked values on its way into a case."""

    def __init__(self, held: Any, given: Mapping[str, Mapping[str, Any]]) -> None:
        self.problems: list[FillProblem] = []
        self.before = held
        self.document: CaseDocument = held.document.model_copy(update=dict(given.get(SYSTEM_KEY, {})))
        self.handles = dict(held.handles)
        self.new: dict[str, Any] = {}
        self.machines: dict[str, DeviceRecord] = {}
        for key, fields in given.items():
            if key == SYSTEM_KEY:
                continue
            record = held.records[key]
            if isinstance(record, GeneratorRecord):
                self.new[key] = self._generator(record, fields)
            elif isinstance(record, BusRecord):
                self.new[key] = self._bus(record, fields)
            else:
                self.new[key] = record.model_copy(update=dict(fields))
            self._in_order(key, self.new[key], fields)
        self._every_part_keeps_a_reference(given)
        if not self.problems:
            self.case = self._whole()

    def _refuse(self, key: str, field: str, why: str) -> None:
        self.problems.append(FillProblem(key, field, why))

    def _in_order(self, key: str, record: Any, fields: Mapping[str, Any]) -> None:
        for low, high, what in _PAIRS:
            field = high if high in fields else low
            if field not in fields:
                continue
            least, most = value_of(record, low), value_of(record, high)
            if least is not None and most is not None and least > most:
                self._refuse(
                    key, field,
                    f"the lower {what} limit of {key} would be {least:g} and the upper one {most:g}",
                )

    def _bus(self, record: BusRecord, fields: Mapping[str, Any]) -> BusRecord:
        """A bus made the reference has a generator in service on it hold the angle: the first with
        a voltage set point, and the first where none has one. At one that is to hold its voltage
        alone, no generator holds the angle any more."""
        if "type" in fields:
            units = [u for u in self.document.generators if u.bus == record.number and u.in_service]
            units.sort(key=lambda unit: unit.v_set_pu is None)
            if not units or not record.in_service:
                self._refuse(
                    record.key, "type",
                    f"{record.key} cannot {'be the reference bus' if fields['type'] == 'ref' else 'hold its voltage'}"
                    ": it needs to be in service with a generator in service on it",
                )
            elif fields["type"] == "ref":
                if self.handles[units[0].key][0] != "Slack":
                    self._held_as("Slack", units[0].key)
            else:
                for unit in self.document.generators:
                    if unit.bus == record.number and self.handles[unit.key][0] == "Slack":
                        self._held_as("PV", unit.key)
        return record.model_copy(update=dict(fields))

    def _held_as(self, kind: str, unit: str) -> None:
        idx = self.handles[unit][1]
        self.handles[unit] = (kind, self._free(kind, idx))

    def _every_part_keeps_a_reference(self, given: Mapping[str, Mapping[str, Any]]) -> None:
        buses = [self.new.get(bus.key, bus) for bus in self.document.buses]
        part = islands(self.document)
        led = {part[bus.number] for bus in buses if bus.type == "ref" and bus.in_service}
        for bus in self.document.buses:
            if bus.type == "ref" and "type" in given.get(bus.key, {}) and part[bus.number] not in led:
                self._refuse(
                    bus.key, "type",
                    f"{bus.key} is the only reference bus of its part of the network, which needs one",
                )

    def _free(self, kind: str, wanted: int | str | None = None) -> int | str:
        """``wanted`` where no element of ``kind`` has it, and the first free name otherwise."""
        taken = {str(idx) for held_kind, idx in self.handles.values() if held_kind == kind}
        if wanted is not None and str(wanted) not in taken:
            return wanted
        number = 1
        while f"{kind}_{number}" in taken:
            number += 1
        return f"{kind}_{number}"

    def _generator(self, record: GeneratorRecord, fields: Mapping[str, Any]) -> GeneratorRecord:
        machine = self.before.network.machines.get(record.key)
        own = {name: value for name, value in fields.items() if name in GeneratorRecord.model_fields}
        if "in_service" in own and record.op is not None:
            record = record.model_copy(update={"op": record.op.model_copy(update={"initial_status": "on"})})
        for name in ("mbase_mva", "r_source_pu", "x_subtransient_pu"):
            if name in own and machine is not None:
                self._refuse(
                    record.key, name,
                    f"{field_text('generator', name).label} of {record.key} is that of its machine, "
                    f"{machine.kind}: change it there",
                )
        record = record.model_copy(update=own)
        limits = {name: fields[name] for name in _LIMITS if name in fields}
        if limits:
            op = record.op or GeneratorOp(
                initial_p_mw=record.p_mw, initial_status="on" if record.in_service else "off"
            )
            record = record.model_copy(update={"op": op.model_copy(update=limits)})
        operation = {edit: fields[name] for name, edit in EDIT_NAME_OF.items() if name in fields}
        record = with_operation(record, operation)
        for name in ("startup_usd", "shutdown_usd"):
            if name in fields and value_of(record, name) is None:
                self._refuse(
                    record.key, name,
                    f"{field_text('generator', name).label} of {record.key} goes with a cost: give "
                    "its cost of a MWh too",
                )
        dynamic = {
            name.partition(".")[2]: value for name, value in fields.items()
            if name.startswith(f"{CLASSICAL}.")
        }
        if dynamic:
            self._machine(record, machine, dynamic)
        return record

    def _machine(
        self, unit: GeneratorRecord, machine: DeviceRecord | None, params: dict[str, float]
    ) -> None:
        """Give ``unit`` a classical machine, or its own one the values that are new.

        Its values are per unit of the rating of the unit, or of the system base where the unit
        has no rating, and the machine says which.
        """
        if machine is not None and machine.kind != CLASSICAL:
            self._refuse(
                unit.key, f"{CLASSICAL}.{next(iter(params))}",
                f"{unit.key} has a machine already, a {machine.kind}: change it in the table of its kind",
            )
            return
        if machine is not None:
            changed = machine.model_copy(update={"params": {**machine.params, **params}})
            self.machines[unit.key] = changed
            return
        for name in ("M", "xd1"):
            if name not in params:
                self._refuse(
                    unit.key, f"{CLASSICAL}.{name}",
                    f"{field_text('generator', f'{CLASSICAL}.{name}').label} of {unit.key} is missing: "
                    "a classical machine is given by its inertia and its reactance together",
                )
        try:
            require_room(self.document, unit.key, CLASSICAL, params)
        except ElementValidationError as exc:
            self._refuse(unit.key, f"{CLASSICAL}.{next(iter(params))}", str(exc))
            return
        bus = next(bus for bus in self.document.buses if bus.number == unit.bus)
        rating = unit.mbase_mva or self.document.base_mva
        ratings = {"Sn": rating, "Vn": bus.vn_kv or None}
        key, number = f"{unit.key}/machine", 2
        while key in self.handles:
            key, number = f"{unit.key}/machine:{number}", number + 1
        self.handles[key] = (CLASSICAL, self._free(CLASSICAL))
        self.machines[unit.key] = DeviceRecord(
            key=key,
            kind=CLASSICAL,
            refs={"bus": bus.key, "gen": unit.key},
            params={**{name: value for name, value in ratings.items() if value}, **params},
        )

    def _whole(self) -> Any:
        """The case with the new records in the places of the old ones."""
        from tensa.engines.language.held import rerated

        lists: dict[str, list[Any]] = {}
        for name in ("buses", "lines", "transformers", "generators", "loads"):
            records = getattr(self.document, name)
            if any(record.key in self.new for record in records):
                lists[name] = [self.new.get(record.key, record) for record in records]
        if self.machines:
            changed = {machine.key: machine for machine in self.machines.values()}
            devices = [changed.pop(device.key, device) for device in self.document.devices]
            lists["devices"] = [*devices, *changed.values()]
        case = replace(
            self.before, document=self.document.model_copy(update=lists), handles=self.handles
        )
        # A machine is rated on its bus: one whose bus has a voltage only now gets it too.
        based = {
            record.number: record.vn_kv for key, record in self.new.items()
            if isinstance(record, BusRecord) and self.before.records[key].vn_kv != record.vn_kv
        }
        machines: dict[str, DeviceRecord] = {}
        for unit, device in case.network.machines.items():
            voltage = based.get(case.records[unit].bus)
            if voltage is not None and not device.params.get("Vn"):
                device = device.model_copy(update={"params": {**device.params, "Vn": voltage}})
            if unit in self.machines or voltage is not None:
                machines[device.key] = device
        devices = [machines.get(device.key, device) for device in case.document.devices]
        case = replace(case, document=case.document.model_copy(update={"devices": devices}))
        return rerated(case, case, *machines.values())


__all__ = [
    "CLASSICAL",
    "EDIT_NAME_OF",
    "FIELDS",
    "SYSTEM_KEY",
    "FieldText",
    "FillField",
    "FilledKind",
    "field_text",
    "fill",
    "kind_of",
    "value_of",
]
