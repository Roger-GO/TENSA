"""An ANDES System built from a case document, and the elements of one written as records.

The document is the master of a system (``design/multiengine/hub.md``) and this is ANDES's map
of it: :func:`build_system` makes a System that is not set up from nothing but the document, and
:func:`device_records` writes what a System holds beyond the network as records of the document.

An element is known by its key. The idx ANDES knows it by is a handle: the one the case came
with where ``handles`` has it (a layout or a script can name it), and otherwise a new one.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from tensa.core.pflow_options import FIXED_Q
from tensa.engines.andes.bases import convert_at_setup
from tensa.engines.andes.elements import (
    HELD_BY_FIELD,
    Record,
    network_of,
    params_of,
    parts_at_one_pu,
    record_of,
    shares_of,
)
from tensa.engines.andes.events import EVENT_KINDS, SECOND, EventDevice, event_devices
from tensa.engines.andes.loads import hold_voltage_loads
from tensa.engines.andes.models import name_buses_without_a_line
from tensa.engines.andes.stand_ins import STAND_INS, notes_of, runs_as, stand_ins
from tensa.engines.case_doc import CaseDocument, DeviceRecord, GeneratorRecord, system_base
from tensa.engines.keys import named
from tensa.engines.language import kinds, kinds_in
from tensa.engines.language.holding import holding

if TYPE_CHECKING:
    from andes.system import System

#: Kinds the document has records of its own for. ``ZIP`` is the split of a load.
NETWORK_KINDS = frozenset({"Bus", "Line", "PQ", "PV", "Slack", "Shunt", "ZIP"})
_BUS_LIKE = frozenset({"Bus", "ACNode", "ACTopology"})
#: Kinds that hold what an engine wrote about a case, and not the case.
_ABOUT_THE_FILE = frozenset({"Summary", "Output"})


@dataclass
class BuiltSystem:
    """A System with the idx each key was given, what ANDES has no place for, and what it runs
    as another model."""

    system: System
    handles: dict[str, tuple[str, int | str]] = field(default_factory=dict)
    left_out: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _plain(value: Any) -> Any:
    """A value of a param as JSON has it, ``None`` for a NaN, which is ANDES's "not given"."""
    if hasattr(value, "tolist"):
        value = value.tolist()
    if isinstance(value, float) and math.isnan(value):
        return None
    return value


def _held(param: Any, position: int) -> Any:
    """What the case gave a device, whatever ``setup()`` made of it since."""
    given = getattr(param, "vin", None)
    values = given if given is not None and len(given) else param.v
    return _plain(values[position])


def _for_andes(value: Any) -> Any:
    """A list in the form ANDES's own readers take one, any other value as it is."""
    if not isinstance(value, list):
        return value
    return ",".join(value) if value and isinstance(value[0], str) else repr(value)


def with_the_rest(
    document: CaseDocument, ss: Any, idx_of: Mapping[str, tuple[str, int | str]]
) -> CaseDocument:
    """``document`` with what ANDES holds of each network element and no field has.

    A param at ANDES's own default was not given by the case and is not written. ``document``
    has its devices already: a unit is rated as its machine.
    """
    net = network_of(document)
    where = {name: {idx: at for at, idx in enumerate(ss.models[name].idx.v)} for name in HELD_BY_FIELD}
    number_of = {idx_of[bus.key][1]: bus.number for bus in document.buses}

    def rest(record: Any) -> Any:
        model, idx = idx_of[record.key]
        params: dict[str, Any] = {}
        for own, entry in kinds()[model]["params"].items():
            if own in ("u", "name") or own not in ss.models[model].params:
                continue
            value = _held(ss.models[model].params[own], where[model][idx])
            to_bus = entry["type"] == "reference" and entry.get("to") in _BUS_LIKE
            params[own] = number_of.get(value) if to_bus and value is not None else value
        ident = str(getattr(record, "number", "")) or getattr(record, "ckt", "") or record.id
        found = record_of(model, record.key, ident, params, net, record)
        name = str(ss.models[model].name.v[where[model][idx]] or "")
        # ANDES names an element after its idx where the case gives it none.
        given = name if name and name != str(idx) else None
        return record.model_copy(update={"more": found.more, "name": given})

    lists = ("buses", "lines", "transformers", "generators", "loads", "shunts")
    return document.model_copy(
        update={name: [rest(record) for record in getattr(document, name)] for name in lists}
    )


def device_records(
    ss: Any, keys: Mapping[tuple[str, int | str], str]
) -> tuple[list[DeviceRecord], list[str]]:
    """The devices of ``ss`` the document has no other record for, with every parameter.

    ``keys`` is the key of each device by its model and idx. The second answer names the
    references that lead to nothing in the case: the value is kept as it was found.
    """
    models: dict[str, list[str]] = {name: kinds_in(name) for name in kinds()}

    def key_of(target: str, idx: Any) -> str | None:
        names = models.setdefault(target, kinds_in(target))
        return next((keys[(name, idx)] for name in names if (name, idx) in keys), None)

    records: list[DeviceRecord] = []
    loose: list[str] = []
    for name, model in ss.models.items():
        if not model.n or name in NETWORK_KINDS or name in _ABOUT_THE_FILE or name in EVENT_KINDS:
            continue
        for position, idx in enumerate(model.idx.v):
            refs: dict[str, str | list[str]] = {}
            params: dict[str, Any] = {}
            for own, entry in kinds()[name]["params"].items():
                if own not in model.params:
                    continue  # a value of the PSS/E record ANDES has no use for
                value = _held(model.params[own], position)
                if own in ("u", "name") or value is None:
                    continue
                if entry["type"] != "reference":
                    params[own] = value
                    continue
                target = entry.get("to") or str(_held(model.params[entry["kind_in"]], position))
                many = isinstance(value, list)
                found = [key_of(target, item) for item in (value if many else [value])]
                if None in found:
                    loose.append(f"{name} {idx}: {own} names {value!r}, which is not in the case")
                    params[own] = value
                else:
                    refs[own] = [item for item in found if item] if many else str(found[0])
            label = _held(model.params["name"], position)
            records.append(
                DeviceRecord(
                    key=keys[(name, idx)],
                    kind=name,
                    name=None if label in (None, idx) else str(label),
                    refs=refs,
                    params=params,
                    in_service=_held(model.params["u"], position) != 0,
                )
            )
    return records, loose


class _Ratings:
    """What a device is rated for where the case does not say, which is what it is connected to.

    ANDES has a default of its own instead, 100 MVA and 110 kV, whatever the network is.
    """

    def __init__(self, document: CaseDocument) -> None:
        self._volts = {bus.key: bus.vn_kv for bus in document.buses}
        numbers = {bus.number: bus.vn_kv for bus in document.buses}
        self._units = {
            unit.key: {"Sn": unit.mbase_mva, "ra": unit.r_source_pu, "Vn": numbers.get(unit.bus)}
            for unit in document.generators
        }
        self._nodes = {
            device.key: device.params.get("Vdcn") for device in document.devices if device.kind == "Node"
        }
        self._base = system_base(document)

    def of(self, record: DeviceRecord) -> dict[str, Any]:
        found: dict[str, Any] = {"Sn": self._base, "Vn": self._volts.get(str(record.refs.get("bus")))}
        for end in ("1", "2"):
            found[f"Vdcn{end}"] = self._nodes.get(str(record.refs.get(f"node{end}")))
        unit = self._units.get(str(record.refs.get("gen")), {})
        found |= {name: value for name, value in unit.items() if value}
        return {name: value for name, value in found.items() if value is not None}


def ratings_of(document: CaseDocument, record: DeviceRecord) -> dict[str, Any]:
    """The ratings of what ``record`` is connected to, for the ones it gives none of its own."""
    return _Ratings(document).of(record)


def build_system(
    document: CaseDocument,
    handles: Mapping[str, tuple[str, int | str]] | None = None,
    folder: str | None = None,
) -> BuiltSystem:
    """A System before ``setup()`` with everything of ``document`` that ANDES has a model for.

    Loads are at constant power in ANDES's power flow. One with a constant impedance or current
    part gets the power it draws at the voltage the document gives its bus, and a ``ZIP`` with
    the shares at that voltage, which is how ANDES starts a time-domain run from it.

    Its parameters are those of the document, each on its own base. ``setup()`` converts them all
    to the system base, those that ANDES has no conversion for too (``bases.py``).

    ``folder`` is where the data files the case names are (a ``TimeSeries``, a ``PLBVFU1``).
    """
    import andes  # heavy import, kept lazy

    ss = andes.System(no_output=True, default_config=True)
    ss.config.mva = system_base(document)
    if folder is not None:
        ss.files.case_path = folder
    if document.freq_hz is not None:
        ss.config.freq = document.freq_hz
    convert_at_setup(ss)
    built = BuiltSystem(ss)
    known = dict(handles or {})
    taken = {(model, idx) for model, idx in known.values()}

    def handle(key: str, model: str, wanted: int | str | None = None) -> int | str:
        if key in known and known[key][0] == model:
            idx = known[key][1]
        else:
            idx = wanted if wanted is not None and (model, wanted) not in taken else ""
            number = 1
            while idx == "" or (idx != wanted and (model, idx) in taken):
                idx, number = f"{model}_{number}", number + 1
            taken.add((model, idx))
        built.handles[key] = (model, idx)
        return idx

    # What is rated at a frequency and says none is rated at the system's.
    rated = {"fn": float(ss.config.freq)}

    def add(model: str, idx: int | str, name: str | None, on: bool, params: dict[str, Any]) -> None:
        ss.add(
            model,
            {
                "idx": idx,
                "name": name if name is not None else str(idx),
                "u": int(on),
                **(rated if "fn" in kinds()[model]["params"] else {}),
                **{own: value for own, value in params.items() if value is not None},
            },
        )

    net = network_of(document)
    held = holding(document)
    bus_idx: dict[int, int | str] = {}
    for bus in document.buses:
        bus_idx[bus.number] = handle(bus.key, "Bus", bus.number)
        on = bus.in_service and bus.type != "isolated"
        add("Bus", bus_idx[bus.number], bus.name, on, params_of(bus, net)[1])

    def add_record(record: Record) -> int | str:
        wanted = known.get(record.key, (None,))[0]
        if isinstance(record, GeneratorRecord) and record.key not in held.volts:
            wanted = wanted or "PV"  # a Slack would hold the angle of its bus through a run
        model, params = params_of(record, net, wanted)
        for own in ("bus", "bus1", "bus2", "busr"):
            if own in params:
                params[own] = bus_idx[params[own]]
        if model == "Line" and params.get("r") is None:
            # None is no resistance, in every engine, and ANDES would put 1e-8 pu.
            params["r"] = 0.0
        idx = handle(record.key, model)
        add(model, idx, record.name, record.in_service, params)
        return idx

    for line in document.lines:
        add_record(line)
    for transformer in document.transformers:
        add_record(transformer)
    # A machine reads the id of its unit, and ANDES reads them all as numbers or all as text.
    lettered = any("gen" in device.refs for device in document.devices) and any(
        isinstance(unit.more.get("subidx"), str) for unit in document.generators
    )
    for generator in document.generators:
        if lettered:
            more = {**generator.more, "subidx": generator.id}
            generator = generator.model_copy(update={"more": more})
        voltage = held.volts.get(generator.key)
        if voltage is not None and voltage != generator.v_set_pu:
            generator = generator.model_copy(update={"v_set_pu": voltage})
        add_record(generator)
    varying = []
    for load in document.loads:
        idx = add_record(load)
        if load.zip is not None:
            split = handle(f"{load.key}/zip", "ZIP")
            add("ZIP", split, None, load.in_service, {"pq": idx, **shares_of(load, net)})
            if load.in_service and any((*load.zip.p[:2], *load.zip.q[:2])):
                varying.append((bus_idx[load.bus], idx, split, *parts_at_one_pu(load, net)))
    hold_voltage_loads(ss, varying)
    for shunt in document.shunts:
        add_record(shunt)

    ratings = _Ratings(document)
    here = {record.key: runs_as(record.kind) for record in document.devices}
    known |= stand_ins(document, known)
    unknown: dict[str, list[str]] = {}
    for record in document.devices:
        if (model := here[record.key]) is not None:
            handle(record.key, model)
    for record in document.devices:
        model = here[record.key]
        if model is None:
            unknown.setdefault(record.kind, []).append(record.key)
            continue
        wanted = [key for ref in record.refs.values() for key in ([ref] if isinstance(ref, str) else ref)]
        absent = [key for key in wanted if key not in built.handles]
        if absent:
            built.left_out.append(f"{record.key}: it is connected to {', '.join(absent)}, which ANDES has no model for")
            built.handles.pop(record.key, None)
            continue
        refs = {
            own: built.handles[ref][1] if isinstance(ref, str) else [built.handles[key][1] for key in ref]
            for own, ref in record.refs.items()
        }
        has = ss.models[model].params
        given: Mapping[str, Any] = {**ratings.of(record), **record.params}
        if model != record.kind:
            given = STAND_INS[record.kind].params_of(given)
        params = {own: _for_andes(value) for own, value in given.items() if own in has}
        add(model, built.handles[record.key][1], record.name, record.in_service, params | refs)

    name_buses_without_a_line(ss)
    built.left_out[:0] = [f"{named(keys)}: ANDES has no model {kind}" for kind, keys in unknown.items()]
    built.notes = held.notes + notes_of(
        [record for record in document.devices if record.key in built.handles and here[record.key] != record.kind]
    )
    limits: dict[tuple[str, int | str], tuple[float, float]] = {}
    for generator in document.generators:
        if generator.key not in held.volts:
            model, idx = built.handles[generator.key]
            at = ss.models[model].idx.v.index(idx)
            limits[model, idx] = (float(ss.models[model].qmin.v[at]), float(ss.models[model].qmax.v[at]))
    setattr(ss, FIXED_Q, limits)
    for number, (event, acting) in enumerate(
        zip(document.events, event_devices(document, built.handles), strict=True), start=1
    ):
        key = str(event.get("key") or f"event:{number}")
        if acting.problem is not None:
            built.left_out.append(f"{key}: {acting.problem}")
        elif not acting.devices:
            built.notes.append(f"{key} finds its element as it would leave it, so it changes nothing")
        for at, (model, params) in enumerate(acting.devices):
            idx = handle(key + SECOND * at, model)
            add(model, idx, event.get("name"), event.get("in_service", True), params)
    return built


def event_devices_of(ss: Any) -> list[EventDevice]:
    """The ``Fault``, ``Toggle`` and ``Alter`` devices of a System, whether they act or not."""
    found: list[EventDevice] = []
    for kind in EVENT_KINDS:
        model = ss.models[kind]
        for position, idx in enumerate(model.idx.v[: model.n]):
            params = {
                own: value
                for own in kinds()[kind]["params"]
                if own in model.params and own not in ("u", "name")
                and (value := _held(model.params[own], position)) is not None
            }
            name = str(_held(model.params["name"], position) or "")
            found.append(
                EventDevice(
                    kind=kind,
                    idx=idx,
                    params=params,
                    name=name if name and name != str(idx) else None,
                    in_service=_held(model.params["u"], position) != 0,
                )
            )
    return found


__all__ = [
    "NETWORK_KINDS",
    "BuiltSystem",
    "build_system",
    "device_records",
    "event_devices_of",
    "ratings_of",
    "with_the_rest",
]
