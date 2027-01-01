"""The network elements of a case document by ANDES's params, both ways.

A bus, a line, a transformer, a generator, a load and a shunt have a record each in the
document, in MW, degrees and per unit of the system base. ANDES has a model for each, with
params of its own names and bases, which are also the names the API's edits use.
:func:`params_of` gives the params of a record and :func:`record_of` the record of params, so
an edit written in the one is an edit of the other. Nothing here imports ANDES or reads a
System: what ANDES's params are is in the catalogue.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, cast

from tensa.engines.case_doc import (
    BusRecord,
    CaseDocument,
    CostCurveRecord,
    DeviceRecord,
    GeneratorOp,
    GeneratorRecord,
    LineRecord,
    LoadRecord,
    ShuntRecord,
    TransformerRecord,
    ZipFractions,
    system_base,
)
from tensa.engines.language import kinds

Record = BusRecord | LineRecord | TransformerRecord | GeneratorRecord | LoadRecord | ShuntRecord
Params = dict[str, Any]

#: The params of each network model a field of its record holds. The others go to ``more``.
HELD_BY_FIELD: dict[str, frozenset[str]] = {
    "Bus": frozenset({"Vn", "v0", "a0", "vmax", "vmin", "area", "zone", "owner"}),
    "Line": frozenset(
        {"bus1", "bus2", "Sn", "fn", "Vn1", "Vn2", "r", "x", "b", "trans", "tap", "phi"}
        | {"rate_a", "rate_b", "rate_c"}
    ),
    "PQ": frozenset({"bus", "Vn", "p0", "q0"}),
    "PV": frozenset({"bus", "busr", "Vn", "p0", "q0", "v0", "qmin", "qmax", "pmin", "pmax", "Sn", "ra", "xs"}),
    "Slack": frozenset(
        {"bus", "busr", "Vn", "p0", "q0", "v0", "a0", "qmin", "qmax", "pmin", "pmax", "Sn", "ra", "xs"}
    ),
    "Shunt": frozenset({"bus", "Sn", "Vn", "fn", "g", "b"}),
}  # fmt: skip
#: ANDES's active power limits of a unit that was given none, per unit of the system base.
NO_PMAX_PU = 999.0
NO_PMIN_PU = -1.0
#: The frequency of a system that says none, which is also ANDES's.
DEFAULT_FREQ_HZ = 60.0
#: What a machine has of its unit and its bus where the case gives it none (``build.py``), and
#: not the constant ANDES has for it.
_MACHINE_VALUES = ("ra", "Sn", "Vn")


@dataclass(frozen=True)
class Network:
    """What of a case the params of one element depend on."""

    base_mva: float
    vn: Mapping[int, float | None]
    v: Mapping[int, float | None]
    angle: Mapping[int, float | None]
    #: The machine of each unit by the unit's key.
    machines: Mapping[str, DeviceRecord]
    references: frozenset[int]
    freq_hz: float


def network_of(document: CaseDocument) -> Network:
    """The parts of ``document`` its elements are read against."""
    machines: dict[str, DeviceRecord] = {}
    for record in document.devices:
        unit = record.refs.get("gen")
        if isinstance(unit, str) and kinds()[record.kind]["group"] == "SynGen":
            machines[unit] = record
    return Network(
        base_mva=system_base(document),
        vn={bus.number: bus.vn_kv for bus in document.buses},
        v={bus.number: bus.v_pu for bus in document.buses},
        angle={bus.number: bus.angle_deg for bus in document.buses},
        machines=machines,
        references=frozenset(bus.number for bus in document.buses if bus.type == "ref"),
        freq_hz=document.freq_hz or DEFAULT_FREQ_HZ,
    )


def _given(params: Mapping[str, Any]) -> Params:
    return {name: value for name, value in params.items() if value is not None}


def settled(value: float) -> float:
    """``value`` as the number of 15 digits it stands for, where rounding alone parts the two.

    0.9 MW is 0.018 of 50 MVA, and 0.018 times 50 is 0.8999999999999999 in binary: no number
    next to 0.018 gives 0.9 back. The case is to hold what was given.
    """
    short = float(f"{value:.15g}")
    return short if abs(short - value) <= 2.0 * math.ulp(value) else value


def _times(value: float | None, factor: float | None) -> float | None:
    return None if value is None or factor is None else settled(value * factor)


def on_unit_base(
    sn: float | None, vn: float | None, mbase: float | None, bus_vn: float | None
) -> float:
    """What multiplies an impedance on ``sn`` and ``vn`` to put it on ``mbase`` and the bus's
    voltage: 1 where they are the same, and where one of them is not known."""
    if not (sn and vn and mbase and bus_vn):
        return 1.0
    return mbase / sn * (vn / bus_vn) ** 2


def _own_base(params: Mapping[str, Any], net: Network, bus: int, vn_param: str) -> float:
    """What multiplies an impedance on a device's own base to put it on the system's."""
    vn = net.vn.get(bus)
    return on_unit_base(params.get("Sn"), params.get(vn_param), net.base_mva, vn)


# ----- a record as params -----


def params_of(record: Record, net: Network, model: str | None = None) -> tuple[str, Params]:
    """The ANDES model of a record and its params, buses by number and the angles in radians.

    ``model`` settles whether a generator is a ``Slack`` or a ``PV`` where the caller knows.
    A param that is not given is left out, which is ANDES's default.
    """
    if isinstance(record, BusRecord):
        return "Bus", _given(
            record.more
            | {
                "Vn": record.vn_kv,
                "v0": record.v_pu,
                "a0": None if record.angle_deg is None else math.radians(record.angle_deg),
                "vmax": record.v_max_pu,
                "vmin": record.v_min_pu,
                "area": record.area,
                "zone": record.zone,
                "owner": record.owner,
            }
        )
    if isinstance(record, LineRecord):
        params = {
            "bus1": record.from_bus,
            "bus2": record.to_bus,
            "Sn": net.base_mva,
            "Vn1": net.vn.get(record.from_bus),
            "Vn2": net.vn.get(record.to_bus),
            "fn": net.freq_hz,
            "trans": 0,
        } | record.more
        own = _own_base(params, net, record.from_bus, "Vn1")
        return "Line", _given(params | _branch(record, 1.0 / own))
    if isinstance(record, TransformerRecord):
        return "Line", _given(_transformer_params(record, net))
    if isinstance(record, GeneratorRecord):
        return _generator_params(record, net, model)
    if isinstance(record, LoadRecord):
        p, q = _power_at_voltage(record, net)
        return "PQ", _given(
            {
                "bus": record.bus,
                "Vn": net.vn.get(record.bus),
                "p0": p / net.base_mva,
                "q0": q / net.base_mva,
            }
            | record.more
        )
    params = {
        "bus": record.bus,
        "Sn": net.base_mva,
        "Vn": net.vn.get(record.bus),
        "fn": net.freq_hz,
    } | record.more
    own = _own_base(params, net, record.bus, "Vn")
    return "Shunt", _given(
        params
        | {"g": _times(record.g_mw, own / net.base_mva), "b": _times(record.b_mvar, own / net.base_mva)}
    )


def _branch(record: LineRecord | TransformerRecord, to_own: float) -> Params:
    """The impedance of a branch on its own base, and its ratings."""
    return {
        "r": _times(record.r_pu, to_own),
        "x": _times(record.x_pu, to_own),
        "b": _times(record.b_pu, 1.0 / to_own),
        "rate_a": record.rate_a_mva,
        "rate_b": record.rate_b_mva,
        "rate_c": record.rate_c_mva,
    }


def _transformer_params(record: TransformerRecord, net: Network) -> Params:
    vn_from = record.vn_from_kv or net.vn.get(record.from_bus)
    vn_to = record.vn_to_kv or net.vn.get(record.to_bus)
    params = {
        "bus1": record.from_bus,
        "bus2": record.to_bus,
        "Sn": record.rate_mva or net.base_mva,
        "Vn1": vn_from,
        "Vn2": vn_to,
        "fn": net.freq_hz,
        "tap": (record.tap if record.tap is not None else 1.0) / _ratio(record, vn_from, vn_to, net),
        "phi": None if record.shift_deg is None else math.radians(record.shift_deg),
        "trans": 1,
    }
    return params | _branch(record, 1.0) | record.more


def _ratio(
    record: TransformerRecord, vn_from: float | None, vn_to: float | None, net: Network
) -> float:
    """The document has a tap between the rated voltages, ANDES between those of the buses:
    this is the one over the other."""
    if not vn_from or not vn_to:
        return 1.0
    from_bus = net.vn.get(record.from_bus) or vn_from
    to_bus = net.vn.get(record.to_bus) or vn_to
    return from_bus / vn_from / (to_bus / vn_to)


def _generator_params(record: GeneratorRecord, net: Network, model: str | None) -> tuple[str, Params]:
    model = model or ("Slack" if record.bus in net.references else "PV")
    base = net.base_mva
    op = record.op
    params: Params = {
        "bus": record.bus,
        "busr": record.regulated_bus,
        "p0": _times(record.p_mw, 1 / base),
        "q0": _times(record.q_mvar, 1 / base),
        "qmin": _times(record.q_min_mvar, 1 / base),
        "qmax": _times(record.q_max_mvar, 1 / base),
        "pmin": _times(op.p_min_mw, 1 / base) if op else None,
        "pmax": _times(op.p_max_mw, 1 / base) if op else None,
        "Sn": record.mbase_mva,
        "Vn": net.vn.get(record.bus),
        "v0": record.v_set_pu,
        "ra": record.r_source_pu,
        "xs": record.x_source_pu,
    }
    if model == "Slack":
        angle = record.angle_set_deg
        angle = net.angle.get(record.bus) if angle is None else angle
        params["a0"] = None if angle is None else math.radians(angle)
    return model, _given(params | record.more)


def _parts(record: LoadRecord, voltage: float) -> tuple[list[float], list[float]]:
    """The constant impedance, current and power parts of a load at ``voltage``, of its power
    at 1 pu."""

    def at(parts: list[float]) -> list[float]:
        return [parts[0] * voltage**2, parts[1] * voltage, parts[2]]

    if record.zip is None:
        return [0.0, 0.0, 1.0], [0.0, 0.0, 1.0]
    return at(record.zip.p), at(record.zip.q)


def _power_at_voltage(record: LoadRecord, net: Network) -> tuple[float, float]:
    """What a load draws at the voltage the case gives its bus."""
    p, q = _parts(record, net.v.get(record.bus) or 1.0)
    return (record.p_mw or 0.0) * sum(p), (record.q_mvar or 0.0) * sum(q)


def parts_at_one_pu(record: LoadRecord, net: Network) -> tuple[list[float], list[float]]:
    """The constant impedance, current and power parts of a load at 1 pu, per unit of the system."""
    p, q = _parts(record, 1.0)
    return (
        [part * (record.p_mw or 0.0) / net.base_mva for part in p],
        [part * (record.q_mvar or 0.0) / net.base_mva for part in q],
    )


def shares_of(record: LoadRecord, net: Network) -> Params:
    """A load's parts as ANDES's ``ZIP`` has them: percent of what it draws at the voltage of
    its bus."""
    answer: Params = {}
    for letter, parts in zip("pq", _parts(record, net.v.get(record.bus) or 1.0), strict=True):
        whole = sum(parts)
        for own, part in zip("zip", parts, strict=True):
            # As it was given: 0.2 of a load is 20 %, and not 19.999999999999996.
            answer[f"k{letter}{own}"] = round(100.0 * part / whole, 10) if whole else 0.0
    return answer


# ----- params as a record -----


def record_of(
    model: str,
    key: str,
    ident: str,
    params: Mapping[str, Any],
    net: Network,
    before: Record | None = None,
) -> Record:
    """The record of an element with ``params``, buses by number.

    ``ident`` is its id on its bus, or the circuit of a branch. ``before`` is the record it
    replaces, whose parts no param of ANDES says (a cost, a limit of the angle) are kept.
    """
    params = _given(params)
    more = _not_held(model, params)
    name = str(params["name"]) if params.get("name") else before.name if before else None
    in_service = before.in_service if before is not None else True
    if model == "Bus":
        a0 = params.get("a0")
        old = before if isinstance(before, BusRecord) else None
        return BusRecord(
            key=key,
            number=int(ident),
            name=name,
            vn_kv=params.get("Vn"),
            type=old.type if old else "pq",
            v_pu=params.get("v0"),
            angle_deg=None if a0 is None else settled(math.degrees(a0)),
            v_max_pu=params.get("vmax"),
            v_min_pu=params.get("vmin"),
            area=params.get("area"),
            zone=params.get("zone"),
            owner=params.get("owner"),
            area_slack=old.area_slack if old else None,
            more=more,
            in_service=in_service,
        )
    if model == "Line":
        return _branch_record(key, ident, params | {"name": name}, net, before, more, in_service)
    if model in ("PV", "Slack"):
        old_unit = before if isinstance(before, GeneratorRecord) else None
        unit = _generator_record(model, key, ident, params, net, old_unit, more, in_service)
        return unit.model_copy(update={"name": name})
    if model == "PQ":
        load = LoadRecord(
            key=key,
            bus=params["bus"],
            id=ident,
            name=name,
            zip=before.zip if isinstance(before, LoadRecord) else None,
            more=more | _apart(params, {"Vn": net.vn.get(params["bus"])}),
            in_service=in_service,
        )
        return with_power(load, params.get("p0"), params.get("q0"), net)
    own = _own_base(params, net, params["bus"], "Vn")
    return ShuntRecord(
        key=key,
        bus=params["bus"],
        id=ident,
        name=name,
        g_mw=_times(params.get("g"), net.base_mva / own),
        b_mvar=_times(params.get("b"), net.base_mva / own),
        more=more | _apart(
            params, {"Sn": net.base_mva, "Vn": net.vn.get(params["bus"]), "fn": net.freq_hz}
        ),
        in_service=in_service,
    )


def _not_held(model: str, params: Mapping[str, Any]) -> Params:
    """The params no field has, but for those at ANDES's own default."""
    known = kinds()[model]["params"]
    return {
        name: value
        for name, value in params.items()
        if name in known
        and name not in HELD_BY_FIELD[model]
        and name not in ("u", "name")
        and value != known[name]["default"]
    }


def _apart(params: Mapping[str, Any], said: Mapping[str, float | None]) -> Params:
    """The params that are not what the record says of them, which are kept as they are."""
    return {
        name: params[name]
        for name, value in said.items()
        if name in params and (value is None or not math.isclose(params[name], value))
    }


def is_transformer(params: Mapping[str, Any]) -> bool:
    """Whether a ``Line`` is a transformer: it is marked as one, it changes the voltage or
    the angle, or its ends are rated for two levels."""
    vn1, vn2 = params.get("Vn1") or 0.0, params.get("Vn2") or 0.0
    return bool(
        params.get("trans")
        or abs(float(params.get("tap", 1.0)) - 1.0) > 1e-9
        or abs(params.get("phi") or 0.0) > 1e-9
        or (vn1 > 0 and vn2 > 0 and abs(vn1 - vn2) > 0.001 * max(vn1, vn2))
    )


def _branch_record(
    key: str,
    ckt: str,
    params: Params,
    net: Network,
    before: Record | None,
    more: Params,
    in_service: bool,
) -> LineRecord | TransformerRecord:
    old = before if isinstance(before, LineRecord | TransformerRecord) else None
    common: Params = {
        "key": key,
        "from": params["bus1"],
        "to": params["bus2"],
        "ckt": ckt,
        "name": params["name"],
        "rate_a_mva": params.get("rate_a"),
        "rate_b_mva": params.get("rate_b") or None,
        "rate_c_mva": params.get("rate_c") or None,
        "angle_min_deg": old.angle_min_deg if old else None,
        "angle_max_deg": old.angle_max_deg if old else None,
        "in_service": in_service,
    }
    if not is_transformer(params):
        own = _own_base(params, net, params["bus1"], "Vn1")
        bases = {
            "Sn": net.base_mva,
            "Vn1": net.vn.get(params["bus1"]),
            "Vn2": net.vn.get(params["bus2"]),
            "fn": net.freq_hz,
        }
        return LineRecord(
            **common,
            r_pu=_times(params.get("r"), own),
            x_pu=_times(params.get("x"), own),
            b_pu=_times(params.get("b"), 1.0 / own),
            more=more | _apart(params, bases),
        )
    record = TransformerRecord(
        **common,
        r_pu=params.get("r"),
        x_pu=params.get("x"),
        b_pu=params.get("b"),
        rate_mva=params.get("Sn"),
        vn_from_kv=params.get("Vn1"),
        vn_to_kv=params.get("Vn2"),
        shift_deg=settled(math.degrees(params.get("phi") or 0.0)),
        more=more
        | _apart(params, {"fn": net.freq_hz})
        | ({} if params.get("trans") else {"trans": 0}),
    )
    tap = params.get("tap")
    ratio = _ratio(record, record.vn_from_kv, record.vn_to_kv, net)
    return record.model_copy(update={"tap": (1.0 if tap is None else tap) * ratio})


def _generator_record(
    model: str,
    key: str,
    ident: str,
    params: Params,
    net: Network,
    before: GeneratorRecord | None,
    more: Params,
    in_service: bool,
) -> GeneratorRecord:
    base = net.base_mva
    vn = net.vn.get(params["bus"])
    a0 = params.get("a0")
    p_max, p_min = params.get("pmax"), params.get("pmin")
    if p_max is None or p_max >= NO_PMAX_PU:
        p_max, p_min = None, None if p_min == NO_PMIN_PU else p_min
    p_mw = _times(params.get("p0"), base)
    old = before.op if before is not None else None
    op: GeneratorOp | None = None
    if old is not None or p_max is not None or p_min is not None:
        op = (old or GeneratorOp()).model_copy(
            update={
                "p_min_mw": _times(p_min, base),
                "p_max_mw": _times(p_max, base),
                "initial_p_mw": p_mw,
                "initial_status": "on" if in_service else "off",
            }
        )
    record = GeneratorRecord(
        key=key,
        bus=params["bus"],
        id=ident,
        p_mw=p_mw,
        q_mvar=_times(params.get("q0"), base),
        v_set_pu=params.get("v0"),
        angle_set_deg=settled(math.degrees(a0)) if model == "Slack" and a0 is not None else None,
        regulated_bus=params.get("busr"),
        q_min_mvar=_times(params.get("qmin"), base),
        q_max_mvar=_times(params.get("qmax"), base),
        rated_power_factor=before.rated_power_factor if before is not None else None,
        op=op,
        in_service=in_service,
    )
    source = source_of(params, net.machines.get(key), vn)
    record = record.model_copy(update=source)
    said = {
        "Sn": record.mbase_mva,
        "ra": record.r_source_pu,
        "xs": record.x_source_pu,
        "Vn": vn,
    }
    return record.model_copy(update={"more": more | _apart(params, said)})


def fault_reactance_of(machine: DeviceRecord) -> float | None:
    """The reactance ``machine`` has in the first moment of a fault, per unit on its own base.

    It is the subtransient one, and the transient one of a kind that has none, such as a
    classical machine. PSS/E's kinds spell the two with a capital.
    """
    known = kinds()[machine.kind]["params"]
    name = next((name for name in ("xd2", "Xd2", "xd1", "Xd1") if name in known), None)
    if name is None:
        return None
    value = machine.params.get(name, known[name].get("default"))
    return float(value) if isinstance(value, int | float) else None


def source_of(
    static: Mapping[str, Any], machine: DeviceRecord | None, bus_vn: float | None
) -> dict[str, float | None]:
    """The rating of a unit and its source impedance, from its static generator and its machine.

    The base is the machine's, which the machine's values are on and those of its controllers:
    a case can rate the machine and its static generator apart. The resistance is the machine's
    own where it has one, since a case built in the app has it on the machine alone.
    """
    values: dict[str, float] = {}
    classical = False
    inner: float | None = None
    if machine is not None:
        classical = machine.kind == "GENCLS"
        inner = fault_reactance_of(machine)
        for name in _MACHINE_VALUES:
            value = machine.params.get(name)
            if isinstance(value, int | float):
                values[name] = float(value)
    mbase = values.get("Sn") or static.get("Sn")
    machine_z = on_unit_base(values.get("Sn"), values.get("Vn"), mbase, bus_vn)
    static_z = on_unit_base(static.get("Sn"), static.get("Vn"), mbase, bus_vn)
    x_subtransient = _times(inner, machine_z)
    return {
        "mbase_mva": mbase,
        "r_source_pu": values["ra"] * machine_z if "ra" in values else _times(static.get("ra"), static_z),
        "x_source_pu": x_subtransient if classical else _times(static.get("xs"), static_z),
        "x_subtransient_pu": x_subtransient,
    }


def with_power(
    load: LoadRecord, p0: float | None, q0: float | None, net: Network, shares: Params | None = None
) -> LoadRecord:
    """``load`` drawing ``p0`` and ``q0``, per unit of the system, at the voltage of its bus.

    ``shares`` are the parts of a ``ZIP`` device, in percent; without them the load keeps its,
    or stays one the case does not say that of.
    """
    if shares is None and load.zip is None:
        return load.model_copy(
            update={"p_mw": _times(p0, net.base_mva), "q_mvar": _times(q0, net.base_mva)}
        )
    voltage = net.v.get(load.bus) or 1.0
    shares = shares if shares is not None else shares_of(load, net)
    power: list[float | None] = []
    split: list[list[float]] = []
    for letter, amount in (("p", p0), ("q", q0)):
        parts = [float(shares.get(f"k{letter}{own}") or 0.0) for own in "zip"]
        at_one_pu, of_it = split_at_one_pu(_times(amount, net.base_mva), parts, voltage)
        power.append(at_one_pu)
        split.append(of_it)
    return load.model_copy(
        update={"p_mw": power[0], "q_mvar": power[1], "zip": ZipFractions(p=split[0], q=split[1])}
    )


def split_at_one_pu(
    power: float | None, parts: list[float], voltage: float
) -> tuple[float | None, list[float]]:
    """A load given as its power at ``voltage`` and how much of that is constant impedance,
    current and power, as its power at 1 pu and the parts of that. Parts that do not add up
    to the whole are taken as shares of it."""
    given = sum(parts)
    shares = [parts[0] / voltage**2, parts[1] / voltage, parts[2]]
    whole = sum(shares)
    if given == 0.0 or whole == 0.0:
        return power, [0.0, 0.0, 1.0]
    at_one_pu = None if power is None else power * whole / given
    return at_one_pu, [share / whole for share in shares]


# ----- what a unit costs and how it may move -----

_COSTS = ("cost_c2", "cost_c1", "cost_c0")
_OP_FIELDS = {
    "ramp_up": "ramp_up_mw_per_min",
    "ramp_down": "ramp_down_mw_per_min",
    "min_up": "min_up_h",
    "min_down": "min_down_h",
}
_COST_FIELDS = {"cost_startup": "startup_usd", "cost_shutdown": "shutdown_usd"}


def with_operation(record: GeneratorRecord, given: Mapping[str, float | None]) -> GeneratorRecord:
    """``record`` with the cost and the ramps of an add or an edit, by the API's names.

    One coefficient is enough to have a cost, and one given to a cost in pieces takes the
    place of the pieces. A ``None`` takes a value away.
    """
    if not given:
        return record
    op = record.op or GeneratorOp(
        initial_p_mw=record.p_mw, initial_status="on" if record.in_service else "off"
    )
    op = op.model_copy(update={field: given[name] for name, field in _OP_FIELDS.items() if name in given})
    cost = op.cost
    if any(name in given for name in _COSTS):
        held: list[float | None] = [None, None, None]
        if cost is not None and cost.kind == "polynomial" and 0 < len(cost.coefficients or []) <= 3:
            terms = cast("list[float]", cost.coefficients)
            held[-len(terms) :] = terms
        held = [given.get(name, value) for name, value in zip(_COSTS, held, strict=True)]
        if any(value is not None for value in held):
            whole = [float(value or 0.0) for value in held]
            cost = CostCurveRecord(
                kind="polynomial",
                coefficients=whole if whole[0] else whole[1:],
                startup_usd=cost.startup_usd if cost else None,
                shutdown_usd=cost.shutdown_usd if cost else None,
            )
        else:
            cost = None
    if cost is not None:
        cost = cost.model_copy(
            update={field: given[name] for name, field in _COST_FIELDS.items() if name in given}
        )
    op = op.model_copy(update={"cost": cost})
    said = op.model_dump(exclude={"initial_p_mw", "initial_status"}, exclude_none=True)
    return record.model_copy(update={"op": op if said else None})


def operation_of(record: GeneratorRecord) -> dict[str, float]:
    """The cost and the ramps of a unit by the API's names, those it has.

    A cost in pieces, or of a higher degree, has no three coefficients to show.
    """
    op = record.op
    if op is None:
        return {}
    held: dict[str, float | None] = {name: getattr(op, field) for name, field in _OP_FIELDS.items()}
    if (cost := op.cost) is not None:
        held |= {name: getattr(cost, field) for name, field in _COST_FIELDS.items()}
        terms = cost.coefficients or []
        if cost.kind == "polynomial" and 0 < len(terms) <= len(_COSTS):
            held |= dict(zip(_COSTS[-len(terms) :], terms, strict=True))
    return {name: value for name, value in held.items() if value is not None}


#: A bus of the params as its number, from what the caller knows it by.
NumberOf = Callable[[Any], int]

__all__ = [
    "HELD_BY_FIELD",
    "Network",
    "NumberOf",
    "Record",
    "network_of",
    "on_unit_base",
    "operation_of",
    "params_of",
    "record_of",
    "shares_of",
    "source_of",
    "split_at_one_pu",
    "with_operation",
    "parts_at_one_pu",
    "with_power",
]
