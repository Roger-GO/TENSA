"""The network and the operations data of a System of ANDES, as records of a case document.

This is how a file only ANDES's readers take becomes TENSA's own: ``tensa.engines.andes.read``
loads it into a System and :func:`network_document` writes that down, once. From then on the
document is the case and a System is made from it (``tensa.engines.andes.build``). What the case
does not give is null, never an engine default (section 13 of ``design/multiengine/spec.md``).

:func:`build_case_document` is the open case as the other engines and the clients are told it.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from tensa.core.unit_data import UnitKey
from tensa.core.wrapper.topology import _system_base_mva, _system_frequency_hz
from tensa.engines.andes.elements import split_at_one_pu
from tensa.engines.case_doc import (
    BusRecord,
    CaseDocument,
    CaseSource,
    CostCurveRecord,
    GeneratorOp,
    GeneratorRecord,
    LineRecord,
    LoadRecord,
    ShuntRecord,
    TransformerRecord,
    ZipFractions,
    system_base,
)
from tensa.engines.case_facts import CaseFactsError, read_case_facts
from tensa.engines.keys import branch_key, bus_key, generator_key, load_key, shunt_key
from tensa.engines.language.plain import plain_document

if TYPE_CHECKING:
    from tensa.core.wrapper import Wrapper
    from tensa.core.wrapper.results import TopologyEntry, TopologySnapshot
    from tensa.engines.angle_limits import AngleLimit
    from tensa.engines.case_facts import GeneratorOpFact
    from tensa.engines.identity import CaseIdentity, DeviceId
    from tensa.engines.keys import KeyBook

# The dynamic kinds the snapshot's ``generators`` bucket can hold beside the
# static ones; they are machines, listed under ``dynamics``.
_MACHINE_KINDS = frozenset({"GENROU", "GENCLS", "GENSAL", "GENSAE", "GENROE"})

#: The references by which a dynamic model hangs on the one it works for, with the group
#: that one is of: an idx is unique in a group only.
_WORKS_FOR = {
    "syn": "SynGen",
    "avr": "Exciter",
    "reg": "RenGen",
    "ree": "RenExciter",
    "rego": "RenGovernor",
    "rea": "RenAerodynamics",
    "rep": "RenPitch",
    "dev": "DG",
}


# ANDES's defaults for the active power limits of a generator, per unit of the system base.
# A unit that has them was given no limits: 999 is a hundred thousand MW on 100 MVA. The same
# number either way is what ANDES has for the reactive power of a unit with no limit.
_NO_PMAX_PU = 999.0
_NO_PMIN_PU = -1.0


def _number(value: Any) -> float | None:
    """``value`` as a finite float, or ``None``."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _int_or_none(value: Any) -> int | None:
    """``value`` as an int, or ``None`` when it is not a whole number."""
    number = _number(value)
    if number is None or not number.is_integer():
        return None
    return int(number)


def _sha256(paths: list[Any]) -> list[str] | None:
    """The SHA-256 of each file, or ``None`` when one cannot be read."""
    digests: list[str] = []
    for path in paths:
        try:
            digests.append(hashlib.sha256(path.read_bytes()).hexdigest())
        except OSError:
            return None
    return digests


def _bus_type(
    number: int,
    ref_buses: set[int],
    pv_buses: set[int],
    identity: CaseIdentity | None,
) -> str:
    """The neutral bus type: the case's own record first, then the generators."""
    if identity is not None and number in identity.isolated_buses:
        return "isolated"
    if number in ref_buses:
        return "ref"
    if number in pv_buses:
        return "pv"
    return "pq"


def _file_ids(identity: CaseIdentity | None) -> dict[str, str]:
    """The id each device and circuit has in the case file, by key.

    A key holds it too, but with the characters a key cannot have replaced.
    """
    if identity is None:
        return {}
    ids = {
        branch_key(record.from_bus, record.to_bus, record.ckt): record.ckt
        for record in identity.branches
    }
    records: tuple[tuple[Callable[[int, str], str], tuple[DeviceId, ...]], ...] = (
        (generator_key, identity.generators),
        (load_key, identity.loads),
        (shunt_key, (*identity.fixed_shunts, *identity.switched_shunts)),
    )
    for key_for, devices in records:
        ids.update({key_for(device.bus, device.id): device.id for device in devices})
    return ids


def _ids_by_key(
    places: Sequence[tuple[str | None, str]], file_ids: Mapping[str, str]
) -> list[str]:
    """The id of each device, given its key and where it stands (``gen:7``, ``branch:7-8``).

    A device has the id of its own key, whatever was deleted or added beside it since: an
    id counted off in order would hand it the id of another one. One that stands elsewhere
    than its key says (it was moved to another bus) or whose key was taken gets the first
    free number there.
    """
    ids: list[str | None] = []
    used: set[tuple[str, str]] = set()
    for key, place in places:
        own = None
        if key is not None and "~" not in key and key.startswith(f"{place}-"):
            own = file_ids.get(key, key[len(place) + 1 :])
            used.add((place, own))
        ids.append(own)
    answer: list[str] = []
    for own, (_, place) in zip(ids, places, strict=True):
        if own is None:
            ordinal = 1
            while (place, str(ordinal)) in used:
                ordinal += 1
            own = str(ordinal)
            used.add((place, own))
        answer.append(own)
    return answer


def cost_of(fact: GeneratorOpFact) -> CostCurveRecord | None:
    """The cost curve of a MATPOWER generator fact, when it has one."""
    if fact.cost_kind == "polynomial" and fact.cost_coefficients:
        return CostCurveRecord(
            kind="polynomial",
            coefficients=list(fact.cost_coefficients),
            startup_usd=fact.startup_usd,
            shutdown_usd=fact.shutdown_usd,
        )
    if fact.cost_kind == "piecewise" and fact.cost_points:
        return CostCurveRecord(
            kind="piecewise",
            points=[[point[0], point[1]] for point in fact.cost_points],
            startup_usd=fact.startup_usd,
            shutdown_usd=fact.shutdown_usd,
        )
    return None


def _ends(from_bus: int, to_bus: int) -> dict[str, Any]:
    """The two ends of a branch by the names of the document, one of which Python reserves."""
    return {"from": from_bus, "to": to_bus}


def _model_column(ss: Any, model_name: str, param: str) -> dict[str, float]:
    """The values of one numeric parameter of one model, keyed by idx as text.

    The snapshot's params hold only what ``params.py`` lists; the bus's stored
    voltage and angle, a generator's reactive setpoint and a transformer's
    rated voltages are read from the System itself.
    """
    model = getattr(ss, model_name, None)
    if model is None:
        return {}
    idx_values = getattr(getattr(model, "idx", None), "v", None)
    values = getattr(getattr(model, param, None), "v", None)
    if idx_values is None or values is None:
        return {}
    column: dict[str, float] = {}
    for idx, raw in zip(list(idx_values), list(values), strict=False):
        number = _number(raw)
        if number is not None:
            column[str(idx)] = number
    return column


def _input_column(ss: Any, model_name: str, param: str) -> dict[str, float]:
    """One parameter as the case gave it, on the device's own base, by idx.

    ANDES keeps the case's value in ``vin`` once ``setup()`` has run and puts
    the system-base value in ``v`` (``System.calc_pu_coeff``); before setup
    ``v`` is the case's value and ``vin`` is not set yet. Reading ``vin`` first
    keeps the document the same before and after a power flow.
    """
    model = getattr(ss, model_name, None)
    if model is None:
        return {}
    idx_values = getattr(getattr(model, "idx", None), "v", None)
    instance = getattr(model, param, None)
    values = getattr(instance, "vin", None)
    if values is None:
        values = getattr(instance, "v", None)
    if idx_values is None or values is None:
        return {}
    column: dict[str, float] = {}
    for idx, raw in zip(list(idx_values), list(values), strict=False):
        number = _number(raw)
        if number is not None:
            column[str(idx)] = number
    return column


def _impedance_ratios(
    ss: Any, model_name: str, bus_param: str, vn_param: str, base_mva: float | None
) -> dict[str, float]:
    """``Zn / Zb`` of each device of a model, by idx: what multiplies an
    impedance on the device's base (``Sn``, its ``vn_param``) to put it on the
    system base and the base voltage of its bus, as ``System.calc_pu_coeff``
    has it. An admittance is divided by it. A device whose bases are not all
    known is left out."""
    if base_mva is None:
        return {}
    sn = _input_column(ss, model_name, "Sn")
    vn = _input_column(ss, model_name, vn_param)
    bus_of = _model_column_any(ss, model_name, bus_param)
    bus_vn = _input_column(ss, "Bus", "Vn")
    ratios: dict[str, float] = {}
    for idx, rating in sn.items():
        device_vn = vn.get(idx)
        vb = bus_vn.get(str(bus_of.get(idx)))
        if rating <= 0 or device_vn is None or device_vn <= 0 or vb is None or vb <= 0:
            continue
        ratios[idx] = (device_vn**2 / rating) / (vb**2 / base_mva)
    return ratios


def _to_unit_base(
    sn: float | None, vn: float | None, mbase: float | None, bus_vn: float | None
) -> float:
    """What multiplies an impedance on ``sn`` and ``vn`` to put it on ``mbase`` and the bus's
    voltage: 1 where they are the same, and where one of them is not known."""
    if not (sn and vn and mbase and bus_vn):
        return 1.0
    return mbase / sn * (vn / bus_vn) ** 2


def _model_column_any(ss: Any, model_name: str, param: str) -> dict[str, Any]:
    """One parameter of one model as stored (an idx reference included), by idx."""
    model = getattr(ss, model_name, None)
    if model is None:
        return {}
    idx_values = getattr(getattr(model, "idx", None), "v", None)
    values = getattr(getattr(model, param, None), "v", None)
    if idx_values is None or values is None:
        return {}
    return {str(idx): raw for idx, raw in zip(list(idx_values), list(values), strict=False)}


def _scaled(value: float | None, factor: float | None) -> float | None:
    """``value * factor``, or ``None`` when either is unknown."""
    if value is None or factor is None:
        return None
    return value * factor


def _bus_voltage_limits(
    number: int,
    current_min: float | None,
    current_max: float | None,
    file_limits: dict[int, tuple[float, float]],
    file_buses: set[int],
    file_backed: bool,
) -> tuple[float | None, float | None]:
    """The case's limits, with a session edit winning over the file.

    ANDES 2.0.0 leaves 0.9 and 1.1 on a RAW bus whose record has no NVLO/NVHI.
    Those values are suppressed for a bus of the file, but a departure from them
    is an edit. A bus added in the session keeps whatever the engine holds.
    """
    if not file_backed or number not in file_buses:
        return current_min, current_max
    pair = file_limits.get(number)
    if pair is not None:
        file_min, file_max = pair
        minimum: float | None = file_min
        maximum: float | None = file_max
        if current_min is not None and not math.isclose(
            current_min, file_min, rel_tol=0.0, abs_tol=1e-12
        ):
            minimum = current_min
        if current_max is not None and not math.isclose(
            current_max, file_max, rel_tol=0.0, abs_tol=1e-12
        ):
            maximum = current_max
        return minimum, maximum
    # A MATPOWER no-limit pair (0/0, or an inverted pair) can survive on the
    # element too. It is the file's own absence of a limit, not a session edit.
    if current_max is not None and current_max <= 0.0:
        return None, None
    if current_min is not None and current_max is not None and current_max < current_min:
        return None, None
    minimum = current_min if current_min is not None and abs(current_min - 0.9) > 1e-12 else None
    maximum = current_max if current_max is not None and abs(current_max - 1.1) > 1e-12 else None
    return minimum, maximum


def at_power_flow(ss: Any) -> bool:
    """Whether the System stands at a converged power flow and not at the end of a run."""
    return bool(getattr(ss.PFlow, "converged", False)) and not float(ss.dae.t) > 0.0


@dataclass
class LoadedSystem:
    """A System just read from a file, with what the file says that ANDES has no place for."""

    ss: Any
    snapshot: TopologySnapshot
    book: KeyBook
    path: Path | None = None
    addfiles: Sequence[Path] = ()
    identity: CaseIdentity | None = None
    units: Mapping[UnitKey, GeneratorOpFact] = field(default_factory=dict)
    angles: Mapping[str, AngleLimit] = field(default_factory=dict)
    #: The voltage of each bus, by idx, that the power of a load with a ``ZIP`` is stated at.
    voltages: Mapping[int | str, float] = field(default_factory=dict)


def network_document(loaded: LoadedSystem) -> CaseDocument:
    """The network elements of ``loaded``, with the costs and limits the file gives of them.

    What else is in the System (the dynamic models, a switched shunt, what happens in time) is
    not here: ``tensa.engines.andes.read`` adds it.
    """
    ss, snapshot, book, identity = loaded.ss, loaded.snapshot, loaded.book, loaded.identity

    def number_of(idx: Any) -> int | None:
        """The number of a bus, which a bus with a name was given with its key."""
        number = book.bus_number(idx)
        return number if number is not None else _int_or_none(idx)

    base_mva = _system_base_mva(ss)
    freq_hz = _system_frequency_hz(ss)
    # As the case has it, whatever a run has switched since: a time-domain run turns off
    # every static generator a machine takes over.
    status = {
        model: _input_column(ss, model, "u")
        for model in ("Bus", "Line", "PQ", "PV", "Slack", "Shunt")
    }

    def in_service(entry: TopologyEntry) -> bool:
        return status[entry.kind].get(str(entry.idx), 1.0) != 0.0

    # The case's stored values, which the snapshot's params do not carry.
    bus_v0 = _model_column(ss, "Bus", "v0")
    bus_a0 = _model_column(ss, "Bus", "a0")
    bus_vmin = _model_column(ss, "Bus", "vmin")
    bus_vmax = _model_column(ss, "Bus", "vmax")
    line_vn1 = _model_column(ss, "Line", "Vn1")
    # A zero is ANDES's "no rating".
    rating_b = _model_column(ss, "Line", "rate_b")
    rating_c = _model_column(ss, "Line", "rate_c")
    bus_owner = _model_column_any(ss, "Bus", "owner")
    set_angle = _model_column(ss, "Slack", "a0")
    regulated = {
        **_model_column_any(ss, "PV", "busr"),
        **_model_column_any(ss, "Slack", "busr"),
    }
    line_vn2 = _model_column(ss, "Line", "Vn2")
    # Impedances and admittances as the case gave them, on each device's own
    # base, and what puts them on the system base (spec section 5: a line and
    # a shunt are on ``base_mva`` and the bus voltage, a transformer on its
    # own rating and rated voltages).
    line_sn = _input_column(ss, "Line", "Sn")
    line_r = _input_column(ss, "Line", "r")
    line_x = _input_column(ss, "Line", "x")
    line_b = _input_column(ss, "Line", "b")
    line_ratio = _impedance_ratios(ss, "Line", "bus1", "Vn1", base_mva)
    shunt_g, shunt_b = _input_column(ss, "Shunt", "g"), _input_column(ss, "Shunt", "b")
    shunt_ratio = _impedance_ratios(ss, "Shunt", "bus", "Vn", base_mva)
    gen_q0: dict[str, float] = {}
    gen_pmin: dict[str, float] = {}
    gen_pmax: dict[str, float] = {}
    gen_ra: dict[str, float] = {}
    gen_xs: dict[str, float] = {}
    gen_sn: dict[str, float] = {}
    gen_vn: dict[str, float] = {}
    vn_of_bus = _input_column(ss, "Bus", "Vn")
    for model_name in ("PV", "Slack"):
        gen_q0.update(_model_column(ss, model_name, "q0"))
        gen_pmin.update(_input_column(ss, model_name, "pmin"))
        gen_pmax.update(_input_column(ss, model_name, "pmax"))
        gen_ra.update(_input_column(ss, model_name, "ra"))
        gen_xs.update(_input_column(ss, model_name, "xs"))
        gen_sn.update(_input_column(ss, model_name, "Sn"))
        gen_vn.update(_input_column(ss, model_name, "Vn"))

    ref_buses: set[int] = set()
    pv_buses: set[int] = set()
    for entry in snapshot.generators:
        bus = number_of(entry.params.get("bus"))
        if bus is None:
            continue
        if entry.kind == "Slack":
            ref_buses.add(bus)
        elif entry.kind == "PV":
            pv_buses.add(bus)

    case_path = loaded.path
    file_limits: dict[int, tuple[float, float]] = {}
    file_angles = loaded.angles
    unread_limits: str | None = None
    file_backed = case_path is not None and case_path.suffix.lower() in (".raw", ".m")
    if case_path is not None and file_backed:
        try:
            file_limits = read_case_facts(case_path).voltage_limits
        except (OSError, CaseFactsError) as exc:
            unread_limits = (
                f"the voltage limits in {case_path.name} could not be read: {type(exc).__name__}"
            )
    file_buses = set(identity.buses) if identity is not None else set()

    buses: list[BusRecord] = []
    without_vn = {str(idx) for idx in snapshot.buses_without_vn}
    area_slack: dict[int, int] = identity.area_slack_buses if identity is not None else {}
    slack_marked = set(area_slack.values())
    for entry in snapshot.buses:
        number = number_of(entry.idx)
        if number is None:
            continue
        vn = _number(entry.params.get("Vn"))
        if str(entry.idx) in without_vn:
            vn = None
        a0 = bus_a0.get(str(entry.idx))
        bus_type = _bus_type(number, ref_buses, pv_buses, identity)
        v_min, v_max = _bus_voltage_limits(
            number,
            bus_vmin.get(str(entry.idx)),
            bus_vmax.get(str(entry.idx)),
            file_limits,
            file_buses,
            file_backed,
        )
        buses.append(
            BusRecord(
                key=book.key_of("Bus", entry.idx) or bus_key(number),
                number=number,
                name=entry.name or None,
                vn_kv=vn,
                type=bus_type,  # type: ignore[arg-type]
                v_pu=bus_v0.get(str(entry.idx)),
                angle_deg=math.degrees(a0) if a0 is not None else None,
                v_max_pu=v_max,
                v_min_pu=v_min,
                area=_int_or_none(entry.params.get("area")),
                zone=_int_or_none(entry.params.get("zone")),
                owner=bus_owner.get(str(entry.idx)),
                area_slack=True if number in slack_marked else None,
                in_service=in_service(entry),
            )
        )

    file_ids = _file_ids(identity)

    def ids_of(entries: Sequence[TopologyEntry], kind: str, *ends: str) -> dict[str, str]:
        """The id of each of ``entries``, by idx: ``kind`` and ``ends`` say where one stands."""
        standing = [
            (entry, [number_of(entry.params.get(end)) for end in ends]) for entry in entries
        ]
        placed = [(entry, numbers) for entry, numbers in standing if None not in numbers]
        ids = _ids_by_key(
            [
                (book.key_of(entry.kind, entry.idx), f"{kind}:" + "-".join(map(str, numbers)))
                for entry, numbers in placed
            ],
            file_ids,
        )
        return {str(entry.idx): own for (entry, _), own in zip(placed, ids, strict=True)}

    ckts = ids_of([*snapshot.lines, *snapshot.transformers], "branch", "bus1", "bus2")
    lines: list[LineRecord] = []
    for entry in snapshot.lines:
        from_bus = number_of(entry.params.get("bus1"))
        to_bus = number_of(entry.params.get("bus2"))
        if from_bus is None or to_bus is None:
            continue
        ckt = ckts[str(entry.idx)]
        idx = str(entry.idx)
        ratio = line_ratio.get(idx)
        angle_min, angle_max = file_angles.get(str(entry.idx), (None, None))
        lines.append(
            LineRecord(
                key=book.key_of("Line", entry.idx) or branch_key(from_bus, to_bus, ckt),
                **_ends(from_bus, to_bus),
                ckt=ckt,
                r_pu=_scaled(line_r.get(idx), ratio),
                x_pu=_scaled(line_x.get(idx), ratio),
                b_pu=_scaled(line_b.get(idx), 1.0 / ratio if ratio else None),
                rate_a_mva=_number(entry.params.get("rate_a")),
                rate_b_mva=rating_b.get(str(entry.idx)) or None,
                rate_c_mva=rating_c.get(str(entry.idx)) or None,
                angle_min_deg=angle_min,
                angle_max_deg=angle_max,
                in_service=in_service(entry),
            )
        )

    bus_vn = {bus.number: bus.vn_kv for bus in buses}
    transformers: list[TransformerRecord] = []
    for entry in snapshot.transformers:
        from_bus = number_of(entry.params.get("bus1"))
        to_bus = number_of(entry.params.get("bus2"))
        if from_bus is None or to_bus is None:
            continue
        ckt = ckts[str(entry.idx)]
        angle_min, angle_max = file_angles.get(str(entry.idx), (None, None))
        phi = _number(entry.params.get("phi"))
        tap = _number(entry.params.get("tap"))
        vn_from, vn_to = line_vn1.get(str(entry.idx)), line_vn2.get(str(entry.idx))
        if tap is not None and vn_from and vn_to:
            # ANDES has the ratio between the voltages of the buses, the document between
            # the rated voltages of the windings.
            tap *= (bus_vn.get(from_bus) or vn_from) / vn_from
            tap /= (bus_vn.get(to_bus) or vn_to) / vn_to
        transformers.append(
            TransformerRecord(
                key=book.key_of("Line", entry.idx) or branch_key(from_bus, to_bus, ckt),
                **_ends(from_bus, to_bus),
                ckt=ckt,
                # As the case gave them: on the transformer's Sn and Vn1.
                r_pu=line_r.get(str(entry.idx)),
                x_pu=line_x.get(str(entry.idx)),
                b_pu=line_b.get(str(entry.idx)),
                rate_mva=line_sn.get(str(entry.idx)),
                vn_from_kv=vn_from,
                vn_to_kv=vn_to,
                tap=tap,
                shift_deg=math.degrees(phi) if phi is not None else None,
                rate_a_mva=_number(entry.params.get("rate_a")),
                rate_b_mva=rating_b.get(str(entry.idx)) or None,
                rate_c_mva=rating_c.get(str(entry.idx)) or None,
                angle_min_deg=angle_min,
                angle_max_deg=angle_max,
                in_service=in_service(entry),
            )
        )

    generators: list[GeneratorRecord] = []
    machine_entries: list[TopologyEntry] = []
    static_entries: list[TopologyEntry] = []
    for entry in snapshot.generators:
        if entry.kind in _MACHINE_KINDS:
            machine_entries.append(entry)
        else:
            static_entries.append(entry)
    # The document lists the units in bus order, as the file does; ANDES lists
    # the PV entries before the Slack wherever their buses fall.
    static_entries.sort(key=lambda entry: number_of(entry.params.get("bus")) or 0)
    machine_by_gen = {
        str(entry.params.get("gen")): entry
        for entry in machine_entries
        if entry.params.get("gen") is not None
    }
    machine_values: dict[str, dict[str, float]] = {}
    for kind in {entry.kind for entry in machine_entries}:
        for param in ("ra", "xd1", "xd2", "Sn", "Vn"):
            for idx, value in _input_column(ss, kind, param).items():
                machine_values.setdefault(idx, {})[param] = value
    generator_ids = ids_of(static_entries, "gen", "bus")
    units = loaded.units
    for entry in static_entries:
        bus = number_of(entry.params.get("bus"))
        if bus is None:
            continue
        device_id = generator_ids[str(entry.idx)]
        p0 = _number(entry.params.get("p0"))
        q0 = gen_q0.get(str(entry.idx))
        qmin, qmax = (
            None if limit is None or abs(limit) >= _NO_PMAX_PU else limit
            for limit in (_number(entry.params.get(side)) for side in ("qmin", "qmax"))
        )
        idx = str(entry.idx)
        p_min = _scaled(gen_pmin.get(idx), base_mva)
        p_max = _scaled(gen_pmax.get(idx), base_mva)
        if (gen_pmax.get(idx) or 0.0) >= _NO_PMAX_PU:
            p_max = None
            p_min = None if gen_pmin.get(idx) == _NO_PMIN_PU else p_min
        fact = units.get((entry.kind, idx))
        op: GeneratorOp | None = None
        if fact is not None or p_min is not None or p_max is not None:
            op = GeneratorOp(
                p_min_mw=p_min,
                p_max_mw=p_max,
                ramp_up_mw_per_min=fact.ramp_up_mw_per_min if fact is not None else None,
                ramp_down_mw_per_min=fact.ramp_down_mw_per_min if fact is not None else None,
                min_up_h=fact.min_up_h if fact is not None else None,
                min_down_h=fact.min_down_h if fact is not None else None,
                cost=cost_of(fact) if fact is not None else None,
                initial_p_mw=p0 * base_mva if p0 is not None and base_mva is not None else None,
                initial_status="on" if in_service(entry) else "off",
            )
        machine = machine_by_gen.get(idx)
        machine_idx = str(machine.idx) if machine is not None else ""
        values = machine_values.get(machine_idx, {})
        classical = machine is not None and machine.kind == "GENCLS"
        # The unit's base is its machine's, which the machine's values are on (and those of
        # its controllers): a case can rate the machine and its static generator apart.
        mbase = values.get("Sn") or gen_sn.get(idx)
        vn_here = vn_of_bus.get(str(entry.params.get("bus")))
        machine_z = _to_unit_base(values.get("Sn"), values.get("Vn"), mbase, vn_here)
        static_z = _to_unit_base(gen_sn.get(idx), gen_vn.get(idx), mbase, vn_here)
        # A machine's own resistance where it has one: a case built in the app
        # has it on the machine alone.
        r_source = (
            values["ra"] * machine_z if "ra" in values else _scaled(gen_ra.get(idx), static_z)
        )
        x_subtransient: float | None = None
        if machine is not None and machine.kind == "GENROU":
            x_subtransient = _scaled(values.get("xd2"), machine_z)
        elif classical:
            x_subtransient = _scaled(values.get("xd1"), machine_z)
        x_source = x_subtransient if classical else _scaled(gen_xs.get(idx), static_z)
        generators.append(
            GeneratorRecord(
                key=book.key_of(entry.kind, entry.idx) or generator_key(bus, device_id),
                bus=bus,
                id=device_id,
                p_mw=p0 * base_mva if p0 is not None and base_mva is not None else None,
                q_mvar=q0 * base_mva if q0 is not None and base_mva is not None else None,
                v_set_pu=_number(entry.params.get("v0")),
                angle_set_deg=math.degrees(set_angle[idx]) if idx in set_angle else None,
                regulated_bus=number_of(regulated[idx]) if regulated.get(idx) is not None else None,
                q_min_mvar=qmin * base_mva if qmin is not None and base_mva is not None else None,
                q_max_mvar=qmax * base_mva if qmax is not None and base_mva is not None else None,
                mbase_mva=mbase,
                r_source_pu=r_source,
                x_source_pu=x_source,
                x_subtransient_pu=x_subtransient,
                op=op,
                in_service=in_service(entry),
            )
        )

    zip_by_load: dict[str, tuple[list[float], list[float]]] = {}
    zip_status = _input_column(ss, "ZIP", "u")
    uneven: list[str] = []
    for entry in snapshot.loads:
        if entry.kind != "ZIP" or zip_status.get(str(entry.idx), 1.0) == 0.0:
            continue
        pq_ref = entry.params.get("pq")
        if pq_ref is None:
            continue
        kpz = _number(entry.params.get("kpz"))
        kpi = _number(entry.params.get("kpi"))
        kpp = _number(entry.params.get("kpp"))
        kqz = _number(entry.params.get("kqz"))
        kqi = _number(entry.params.get("kqi"))
        kqp = _number(entry.params.get("kqp"))
        if None in (kpz, kpi, kpp, kqz, kqi, kqp):
            continue
        p_parts = [kpz / 100.0, kpi / 100.0, kpp / 100.0]  # type: ignore[operator]
        q_parts = [kqz / 100.0, kqi / 100.0, kqp / 100.0]  # type: ignore[operator]
        if any(abs(sum(parts) - 1.0) > 1e-9 for parts in (p_parts, q_parts)):
            uneven.append(str(pq_ref))
        zip_by_load[str(pq_ref)] = (p_parts, q_parts)

    voltages = {bus.number: bus.v_pu for bus in buses}
    voltages |= {number: found for idx, found in loaded.voltages.items() if (number := number_of(idx)) is not None}
    load_entries = [entry for entry in snapshot.loads if entry.kind == "PQ"]
    load_ids = ids_of(load_entries, "load", "bus")
    loads: list[LoadRecord] = []
    for entry in load_entries:
        bus = number_of(entry.params.get("bus"))
        if bus is None:
            continue
        device_id = load_ids[str(entry.idx)]
        p0 = _number(entry.params.get("p0"))
        q0 = _number(entry.params.get("q0"))
        # A plain PQ says nothing of how the load varies with the voltage. A ZIP device that
        # names it does, as shares of the power at the voltage of the power flow, where the
        # document has the power at 1 pu: they are carried over at the voltage found, and at the one
        # the case gives its bus where there is no solution.
        zip_split: ZipFractions | None = None
        if (split := zip_by_load.get(str(entry.idx))) is not None:
            voltage = voltages.get(bus) or 1.0
            p0, p_parts = split_at_one_pu(p0, split[0], voltage)
            q0, q_parts = split_at_one_pu(q0, split[1], voltage)
            zip_split = ZipFractions(p=p_parts, q=q_parts)
        loads.append(
            LoadRecord(
                key=book.key_of("PQ", entry.idx) or load_key(bus, device_id),
                bus=bus,
                id=device_id,
                p_mw=p0 * base_mva if p0 is not None and base_mva is not None else None,
                q_mvar=q0 * base_mva if q0 is not None and base_mva is not None else None,
                zip=zip_split,
                in_service=in_service(entry),
            )
        )

    shunt_ids = ids_of([entry for entry in snapshot.shunts if entry.kind == "Shunt"], "shunt", "bus")
    shunts: list[ShuntRecord] = []
    for entry in snapshot.shunts:
        bus = number_of(entry.params.get("bus"))
        if entry.kind != "Shunt" or bus is None:
            continue
        idx = str(entry.idx)
        device_id = shunt_ids[idx]
        # On the system base, whatever the shunt's own Sn and Vn.
        ratio = shunt_ratio.get(idx)
        divisor = 1.0 / ratio if ratio else None
        g = _scaled(shunt_g.get(idx), divisor)
        b = _scaled(shunt_b.get(idx), divisor)
        shunts.append(
            ShuntRecord(
                key=book.key_of(entry.kind, entry.idx) or shunt_key(bus, device_id),
                bus=bus,
                id=device_id,
                g_mw=g * base_mva if g is not None and base_mva is not None else None,
                b_mvar=b * base_mva if b is not None and base_mva is not None else None,
                in_service=in_service(entry),
            )
        )

    notes: list[str] = []
    if uneven:
        notes.append(
            "the constant impedance, current and power parts of these loads do not add up to "
            "100 % in the case and are taken as shares of the whole: " + ", ".join(uneven)
        )
    if unread_limits is not None:
        notes.append(unread_limits)

    name = case_path.stem if case_path is not None else "case"
    source: CaseSource | None = None
    if case_path is not None:
        paths = [case_path, *loaded.addfiles]
        source = CaseSource(
            format=identity.format if identity is not None else "unknown",
            files=[path.name for path in paths],
            sha256=_sha256(paths),
        )

    return CaseDocument(
        name=name,
        base_mva=base_mva,
        freq_hz=freq_hz,
        source=source,
        buses=buses,
        lines=lines,
        transformers=transformers,
        generators=generators,
        loads=loads,
        shunts=shunts,
        notes=notes,
    )


def build_case_document(wrapper: Wrapper) -> CaseDocument:
    """The open case as the clients and the other engines are told it.

    The case itself is the document the wrapper holds. A power flow that has converged settles
    what the case leaves to it: which blocks of a switched shunt are in. Raises :class:`NoCaseLoadedError` when no case is open.
    """
    ss = wrapper._require_loaded()  # noqa: SLF001 - the adapter owns the wrapper
    held = wrapper.held
    if not at_power_flow(ss):
        return plain_document(held.document)
    base = system_base(held.document)
    g, b = _model_column(ss, "ShuntSw", "geff"), _model_column(ss, "ShuntSw", "beff")
    blocks = {
        key: (g[str(idx)] * base, b[str(idx)] * base)
        for key, (kind, idx) in held.handles.items()
        if kind == "ShuntSw" and str(idx) in g and str(idx) in b
    }
    return plain_document(held.document, blocks=blocks)


__all__ = ["LoadedSystem", "at_power_flow", "build_case_document", "cost_of", "network_document"]
