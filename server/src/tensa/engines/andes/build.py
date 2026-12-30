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

from tensa.engines.case_doc import CaseDocument, DeviceRecord, GeneratorRecord, system_base
from tensa.engines.language import kinds, kinds_in

if TYPE_CHECKING:
    from andes.system import System

#: Kinds the document has records of its own for. ``ZIP`` is the split of a load.
NETWORK_KINDS = frozenset({"Bus", "Line", "PQ", "PV", "Slack", "Shunt", "ZIP"})
#: Kinds that hold what an engine wrote about a case, and not the case.
_ABOUT_THE_FILE = frozenset({"Summary", "Output"})


#: The params of each network model a field of its record holds. The others go to ``more``.
HELD_BY_FIELD: dict[str, frozenset[str]] = {
    "Bus": frozenset({"Vn", "v0", "a0", "vmax", "vmin", "area", "zone", "owner"}),
    "Line": frozenset(
        {"bus1", "bus2", "Sn", "fn", "Vn1", "Vn2", "r", "x", "b", "trans", "tap", "phi"}
        | {"rate_a", "rate_b", "rate_c"}
    ),
    "PQ": frozenset({"bus", "Vn", "p0", "q0"}),
    "PV": frozenset({"bus", "busr", "Vn", "p0", "q0", "v0", "qmin", "qmax", "pmin", "pmax"}),
    "Slack": frozenset({"bus", "busr", "Vn", "p0", "q0", "v0", "a0", "qmin", "qmax", "pmin", "pmax"}),
    "Shunt": frozenset({"bus", "Sn", "Vn", "fn", "g", "b"}),
}  # fmt: skip


@dataclass
class BuiltSystem:
    """A System with the idx each key was given, and what ANDES has no place for."""

    system: System
    handles: dict[str, tuple[str, int | str]] = field(default_factory=dict)
    left_out: list[str] = field(default_factory=list)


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

    A param at ANDES's own default was not given by the case and is not written.
    """
    where = {name: {idx: at for at, idx in enumerate(ss.models[name].idx.v)} for name in HELD_BY_FIELD}

    transformers = {unit.key for unit in document.transformers}

    def rest(record: Any) -> Any:
        model, idx = idx_of[record.key]
        params = ss.models[model].params
        found: dict[str, Any] = {}
        for own, entry in kinds()[model]["params"].items():
            if own in ("u", "name") or own in HELD_BY_FIELD[model]:
                continue
            value = _held(params[own], where[model][idx])
            if value is not None and value != entry["default"]:
                found[own] = value
        # What the record says of the element in another way than the case gave it.
        if model == "Line":
            changer = record.key in transformers
            if bool(_held(params["trans"], where[model][idx])) != changer:
                found["trans"] = int(not changer)
        elif model in ("PV", "Slack"):
            # The unit's base is its machine's; the static generator can be rated apart.
            for own, said in (
                ("Sn", record.mbase_mva),
                ("ra", record.r_source_pu),
                ("xs", record.x_source_pu),
            ):
                value = _held(params[own], where[model][idx])
                if value is not None and (said is None or not math.isclose(value, said)):
                    found[own] = value
        return record.model_copy(update={"more": found})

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
        if not model.n or name in NETWORK_KINDS or name in _ABOUT_THE_FILE:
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


def _generator_params(record: GeneratorRecord, base: float, vn: float | None) -> dict[str, Any]:
    op = record.op
    per_unit = {
        "p0": record.p_mw,
        "q0": record.q_mvar,
        "qmin": record.q_min_mvar,
        "qmax": record.q_max_mvar,
        "pmin": op.p_min_mw if op else None,
        "pmax": op.p_max_mw if op else None,
    }
    params = {name: value / base for name, value in per_unit.items() if value is not None}
    # A source impedance is on the unit's own base, which is what ANDES keeps Sn for.
    given = {
        "Sn": record.mbase_mva,
        "Vn": vn,
        "v0": record.v_set_pu,
        "ra": record.r_source_pu,
        "xs": record.x_source_pu,
    }
    return params | {name: value for name, value in given.items() if value is not None}


def build_system(
    document: CaseDocument,
    handles: Mapping[str, tuple[str, int | str]] | None = None,
    folder: str | None = None,
) -> BuiltSystem:
    """A System before ``setup()`` with everything of ``document`` that ANDES has a model for.

    Loads are at constant power in ANDES's power flow. One with a constant impedance or current
    part gets the power it draws at the voltage the document gives its bus, and a ``ZIP`` with
    the shares at that voltage, which is how ANDES starts a time-domain run from it.

    ``folder`` is where the data files the case names are (a ``TimeSeries``, a ``PLBVFU1``).
    """
    import andes  # heavy import, kept lazy

    ss = andes.System(no_output=True, default_config=True)
    base = system_base(document)
    ss.config.mva = base
    if folder is not None:
        ss.files.case_path = folder
    if document.freq_hz is not None:
        ss.config.freq = document.freq_hz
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

    def add(model: str, idx: int | str, name: str | None, on: bool, params: dict[str, Any]) -> None:
        ss.add(
            model,
            {
                "idx": idx,
                "name": name if name is not None else str(idx),
                "u": int(on),
                **{own: value for own, value in params.items() if value is not None},
            },
        )

    bus_idx: dict[int, int | str] = {}
    vn = {bus.number: bus.vn_kv for bus in document.buses}
    voltage = {bus.number: bus.v_pu for bus in document.buses}
    angles = {bus.number: bus.angle_deg for bus in document.buses}
    reference = {bus.number for bus in document.buses if bus.type == "ref"}
    for bus in document.buses:
        bus_idx[bus.number] = handle(bus.key, "Bus", bus.number)
        add(
            "Bus",
            bus_idx[bus.number],
            bus.name,
            bus.in_service,
            bus.more
            | {
                "Vn": bus.vn_kv,
                "v0": bus.v_pu,
                "a0": math.radians(bus.angle_deg) if bus.angle_deg is not None else None,
                "vmax": bus.v_max_pu,
                "vmin": bus.v_min_pu,
                "area": bus.area,
                "zone": bus.zone,
                "owner": bus.owner,
            },
        )
    for line in document.lines:
        add(
            "Line",
            handle(line.key, "Line"),
            None,
            line.in_service,
            {
                "bus1": bus_idx[line.from_bus],
                "bus2": bus_idx[line.to_bus],
                "Sn": base,
                "Vn1": vn[line.from_bus],
                "Vn2": vn[line.to_bus],
                "r": line.r_pu,
                "x": line.x_pu,
                "b": line.b_pu,
                "rate_a": line.rate_a_mva,
                "rate_b": line.rate_b_mva,
                "rate_c": line.rate_c_mva,
                "trans": 0,
            }
            | line.more,
        )
    for unit in document.transformers:
        vn_from = unit.vn_from_kv or vn[unit.from_bus]
        vn_to = unit.vn_to_kv or vn[unit.to_bus]
        tap = unit.tap if unit.tap is not None else 1.0
        # The document has the ratio between the rated voltages, ANDES between those of the buses.
        if vn_from and vn_to:
            tap *= vn_from / (vn[unit.from_bus] or vn_from)
            tap /= vn_to / (vn[unit.to_bus] or vn_to)
        add(
            "Line",
            handle(unit.key, "Line"),
            None,
            unit.in_service,
            {
                "bus1": bus_idx[unit.from_bus],
                "bus2": bus_idx[unit.to_bus],
                "Sn": unit.rate_mva or base,
                "Vn1": vn_from,
                "Vn2": vn_to,
                "r": unit.r_pu,
                "x": unit.x_pu,
                "b": unit.b_pu,
                "tap": tap,
                "phi": math.radians(unit.shift_deg) if unit.shift_deg is not None else None,
                "rate_a": unit.rate_a_mva,
                "rate_b": unit.rate_b_mva,
                "rate_c": unit.rate_c_mva,
                "trans": 1,
            }
            | unit.more,
        )
    for generator in document.generators:
        model = "Slack" if generator.bus in reference else "PV"
        if generator.key in known and known[generator.key][0] in ("PV", "Slack"):
            model = known[generator.key][0]
        params = _generator_params(generator, base, vn[generator.bus])
        if model == "Slack":
            angle = generator.angle_set_deg
            if angle is None:
                angle = angles.get(generator.bus)
            params["a0"] = math.radians(angle) if angle is not None else None
        params["bus"] = bus_idx[generator.bus]
        if generator.regulated_bus is not None:
            params["busr"] = bus_idx[generator.regulated_bus]
        # ``more`` is last: a static generator can be rated apart from its machine.
        params |= generator.more
        idx = handle(generator.key, model)
        add(model, idx, None, generator.in_service, params)
    for load in document.loads:
        v = voltage[load.bus] or 1.0
        shares: dict[str, float] = {}
        power: dict[str, float] = {}
        for letter, amount, parts in (
            ("p", load.p_mw, load.zip.p if load.zip else [0.0, 0.0, 1.0]),
            ("q", load.q_mvar, load.zip.q if load.zip else [0.0, 0.0, 1.0]),
        ):
            at_v = [parts[0] * v * v, parts[1] * v, parts[2]]
            total = sum(at_v)
            power[letter] = (amount or 0.0) / base * total
            for own, part in zip("zip", at_v, strict=True):
                shares[f"k{letter}{own}"] = 100.0 * part / total if total else 0.0
        idx = handle(load.key, "PQ")
        add(
            "PQ",
            idx,
            None,
            load.in_service,
            load.more | {"bus": bus_idx[load.bus], "Vn": vn[load.bus], "p0": power["p"], "q0": power["q"]},
        )
        if load.zip is not None and (load.zip.p != [0.0, 0.0, 1.0] or load.zip.q != [0.0, 0.0, 1.0]):
            ss.add("ZIP", {"idx": f"ZIP_{idx}", "pq": idx, **shares})
    for shunt in document.shunts:
        add(
            "Shunt",
            handle(shunt.key, "Shunt"),
            None,
            shunt.in_service,
            shunt.more
            | {
                "bus": bus_idx[shunt.bus],
                "Sn": base,
                "Vn": vn[shunt.bus],
                "g": shunt.g_mw / base if shunt.g_mw is not None else None,
                "b": shunt.b_mvar / base if shunt.b_mvar is not None else None,
            },
        )

    here = {record.key: kinds()[record.kind]["engines"].get("andes") for record in document.devices}
    for record in document.devices:
        if (model := here[record.key]) is not None:
            handle(record.key, model)
    for record in document.devices:
        model = here[record.key]
        if model is None:
            built.left_out.append(f"{record.key}: ANDES has no model {record.kind}")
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
        params = {own: _for_andes(value) for own, value in record.params.items() if own in has}
        add(model, built.handles[record.key][1], record.name, record.in_service, params | refs)
    return built


__all__ = ["NETWORK_KINDS", "BuiltSystem", "build_system", "device_records", "with_the_rest"]
