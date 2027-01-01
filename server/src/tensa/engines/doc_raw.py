"""Write a neutral case document as PSS/E RAW version 33.

The writer keeps the file's identifiers and electrical bases explicit so that
reading the file reconstructs the same network and the same TENSA keys. Data
that RAW cannot represent is reported in the returned notes.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator, Mapping
from itertools import chain, product
from pathlib import Path
from typing import Any, NamedTuple, cast

from tensa.engines.angle_limits import branches_of, limited_branches
from tensa.engines.case_doc import (
    BusRecord,
    CaseDocument,
    CaseDocumentError,
    DeviceRecord,
    GeneratorRecord,
    LineRecord,
    ShuntRecord,
    TransformerRecord,
    system_base,
)
from tensa.engines.file_numbers import device_id, numbered_for_files, numbering_notes
from tensa.engines.keys import named
from tensa.engines.language.holding import fixed_beside
from tensa.engines.left_out import absent_as_zero, as_programs_read_it, left_out, models_of_units
from tensa.engines.starting import starting_voltages
from tensa.engines.to_earth import (
    Step,
    branch_to_earth,
    has_more_than_charging,
    line_scale,
    number,
    switched_blocks,
)

# The three owners after the first that close a generator and a branch record. PSS/E lets a
# file leave them out and VeraGrid does not: it reads these two records in full only.
_OTHER_OWNERS = ("1.0", "0", "1.0", "0", "1.0", "0", "1.0")
#: The most characters of a name, and the blocks of a switched shunt and the steps of one.
_NAME_LENGTH = 12
_MOST_BLOCKS, _MOST_STEPS = 8, 9


class _ChargingShunt(NamedTuple):
    """A fixed shunt that stands for what a transformer has to earth at one of its buses."""

    key: str
    bus: int
    id: str
    earth: complex
    in_service: bool


def _number(value: float | None, default: float = 0.0) -> str:
    """A round-trippable RAW number, with an explicit format default."""
    return repr(default if value is None else value)


def _quoted(value: str | None, length: int = 12) -> str:
    """A single-quoted PSS/E string, truncated to its field width."""
    return "'" + " ".join((value or "").splitlines())[:length].replace("'", " ") + "'"


def _whole(value: Any, default: int) -> str:
    """A number of an owner, an area or a mode, where the case has one a file can hold."""
    given = float(value) if isinstance(value, str) and value.strip().isdecimal() else number(value)
    return str(int(given)) if given >= 1 and given == int(given) else str(default)


def _owner(bus: BusRecord, record: Any = None) -> str:
    """The owner of a record, which is that of its bus where the case gives it none."""
    return _whole(record.more.get("owner") if record is not None else None, int(_whole(bus.owner, 1)))


def _ids_in_raw(document: CaseDocument) -> dict[str, str]:
    """The id each device and the circuit each branch has in a file, by key.

    A RAW id has at most two characters, and there is one of a name on a bus or between two
    buses, whichever way the branch runs. The first element of an id that fits keeps it. Any
    other takes the next one free.
    """
    own = _own_ids(document)
    groups: defaultdict[tuple[str, frozenset[int]], list[str]] = defaultdict(list)
    for branch in branches_of(document):
        groups["branch", frozenset((branch.from_bus, branch.to_bus))].append(branch.key)
    kinds: tuple[tuple[str, list[Any]], ...] = (
        ("gen", [*document.generators]),
        ("load", [*document.loads]),
        ("shunt", [*document.shunts]),
    )
    for kind, records in kinds:
        for record in records:
            groups[kind, frozenset((record.bus,))].append(record.key)
    ids: dict[str, str] = {}
    for members in groups.values():
        taken: set[str] = set()
        others: list[str] = []
        for key in members:
            ident = own[key].strip()
            if 1 <= len(ident) <= 2 and ident not in taken and ident.isprintable() and "'" not in ident:
                ids[key] = ident
                taken.add(ident)
            else:
                others.append(key)
        free = _free_ids(taken)
        for key in others:
            ids[key] = next(free)
    return ids


def with_raw_ids(document: CaseDocument) -> CaseDocument:
    """``document`` with the ids of its units and the circuits of its branches as a RAW file has
    them. The keys stay: what is written beside the file finds its elements by them."""
    ids = _ids_in_raw(document)
    if all(ids[key] == ident for key, ident in _own_ids(document).items()):
        return document

    def named_anew(records: list[Any], name: str) -> list[Any]:
        return [record.model_copy(update={name: ids[record.key]}) for record in records]

    return document.model_copy(
        update={
            "lines": named_anew(document.lines, "ckt"),
            "transformers": named_anew(document.transformers, "ckt"),
            "generators": named_anew(document.generators, "id"),
        }
    )


def _free_ids(taken: set[str]) -> Iterator[str]:
    """Ids none of ``taken`` has: the numbers first, then a letter and another character."""
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    after = (a + b for a, b in product(letters, "0123456789" + letters))
    return (ident for ident in chain((str(at) for at in range(1, 100)), after) if ident not in taken)


def _bus_type(bus: BusRecord) -> int:
    """The PSS/E IDE value of a neutral bus type."""
    return {"pq": 1, "pv": 2, "ref": 3, "isolated": 4}[bus.type]


def _ratings(branch: LineRecord | TransformerRecord) -> list[str]:
    """The normal and the two emergency ratings. One that is not given is the normal one."""
    a = branch.rate_a_mva
    return [_number(rate if rate is not None else a) for rate in (a, branch.rate_b_mva, branch.rate_c_mva)]


def _transformer_lines(
    transformer: TransformerRecord,
    buses: dict[int, BusRecord],
    base_mva: float,
    ckt: str,
) -> list[str]:
    """A four-line two-winding record with CZ=2 and CW=2.

    The impedance is on the transformer's own MVA and, with NOMV1 left at 0, on the
    voltage of its first bus: readers differ in what they make of another rated voltage.
    The first winding carries the whole off-nominal ratio and the second stands at the
    voltage of its bus. A ratio of the second one scales the impedance in some programs
    (PSS/E, PowerSystems) and not in others.
    """
    if transformer.x_pu is None:
        raise CaseDocumentError(f"transformer {transformer.key} has no reactance")
    from_bus = buses[transformer.from_bus]
    to_bus = buses[transformer.to_bus]
    rate = transformer.rate_mva if transformer.rate_mva is not None else base_mva
    scale, ratio = on_system_base(transformer, buses, base_mva)
    on_bus_voltage = scale * rate / base_mva
    return [
        ", ".join(
            [
                str(transformer.from_bus),
                str(transformer.to_bus),
                "0",
                _quoted(ckt, 2),
                "2",
                "2",
                "1",
                "0.0",
                "0.0",
                "2",
                _quoted(transformer.name),
                "1" if transformer.in_service else "0",
                _owner(from_bus, transformer),
                "1.0",
            ]
        ),
        ", ".join(
            [
                repr((transformer.r_pu or 0.0) * on_bus_voltage),
                repr(transformer.x_pu * on_bus_voltage),
                repr(rate),
            ]
        ),
        ", ".join(
            [
                repr(ratio * (from_bus.vn_kv or 1.0)),
                "0.0",
                _number(transformer.shift_deg),
                *_ratings(transformer),
            ]
        ),
        ", ".join([repr(to_bus.vn_kv or 1.0), "0.0"]),
    ]


def on_system_base(
    transformer: TransformerRecord, buses: dict[int, BusRecord], base_mva: float
) -> tuple[float, float]:
    """The factor that takes the impedance to the system base and the bus voltage, and
    the ratio between the two buses, per unit."""
    from_vn = buses[transformer.from_bus].vn_kv or transformer.vn_from_kv or 1.0
    to_vn = buses[transformer.to_bus].vn_kv or transformer.vn_to_kv or 1.0
    vn_from = transformer.vn_from_kv or from_vn
    vn_to = transformer.vn_to_kv or to_vn
    scale = base_mva / (transformer.rate_mva or base_mva) * (vn_from / from_vn) ** 2
    tap = 1.0 if transformer.tap is None else transformer.tap
    return scale, tap * vn_from / from_vn * to_vn / vn_to


def _charged_as_branch(ratio: float, transformer: TransformerRecord) -> bool:
    """Whether a transformer with charging is a branch record in RAW.

    A RAW transformer record has a magnetising branch at one winding and no
    charging. At its nominal ratio the device is a pi branch, which is what a
    branch record is, and is how such a case came in. One with anything else to
    earth stays a transformer: the fields a branch has for that are not read by
    every program.
    """
    nominal = abs(ratio - 1.0) < 1e-9 and not transformer.shift_deg
    return bool(transformer.b_pu) and nominal and not has_more_than_charging(transformer)


def branches_in_raw_order(document: CaseDocument) -> list[LineRecord | TransformerRecord]:
    """The lines and transformers in the order :func:`write_raw_document` writes them."""
    buses = {bus.number: bus for bus in document.buses}
    base_mva = system_base(document)

    def in_branch_block(transformer: TransformerRecord) -> bool:
        ratio = on_system_base(transformer, buses, base_mva)[1]
        return _charged_as_branch(ratio, transformer)

    # A stable sort: those written as branch records first, each group in its own order.
    transformers = sorted(document.transformers, key=lambda item: not in_branch_block(item))
    return [*document.lines, *transformers]


def _earth_of_transformers(document: CaseDocument, ids: Mapping[str, str]) -> list[_ChargingShunt]:
    """What the transformers have to earth that no field of theirs holds, as fixed shunts."""
    base_mva = system_base(document)
    buses = {bus.number: bus for bus in document.buses}
    taken: defaultdict[int, set[str]] = defaultdict(set)
    for shunt in document.shunts:
        taken[shunt.bus].add(ids[shunt.key])
    answer: list[_ChargingShunt] = []
    for transformer in document.transformers:
        scale, ratio = on_system_base(transformer, buses, base_mva)
        ends = branch_to_earth(transformer, scale, base_mva)
        if not any(ends) or _charged_as_branch(ratio, transformer):
            continue
        # It stands behind the ideal ratio, which is on the first winding.
        for bus, earth in ((transformer.from_bus, ends[0] / ratio**2), (transformer.to_bus, ends[1])):
            ident = next(
                f"{a}{b}"
                for a in "CDEFGH"
                for b in "123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
                if f"{a}{b}" not in taken[bus]
            )
            taken[bus].add(ident)
            answer.append(_ChargingShunt(transformer.key, bus, ident, earth, transformer.in_service))
    return answer


def charging_shunts(document: CaseDocument) -> list[tuple[str, int, str, float, bool]]:
    """The fixed shunts that stand for the charging of transformers in a RAW file.

    Two for each transformer with charging that a branch record cannot hold: its key, the
    bus, the shunt's id (one no shunt of the case has), its MVAr and whether it is in
    service. A reader that has a place for the charging takes these out again.
    """
    return [
        (item.key, item.bus, item.id, item.earth.imag, item.in_service)
        for item in _earth_of_transformers(document, _ids_in_raw(document))
    ]


def _branch_line(
    ends: tuple[int, int, str],
    r_pu: float | None,
    x_pu: float,
    b_pu: float | None,
    ratings: list[str],
    in_service: bool,
    owner: str,
    beside: tuple[complex, complex] = (0j, 0j),
) -> str:
    """One branch record, per unit on the system base. ``beside`` is what it has to earth at
    each end beside its charging."""
    return ", ".join(
        [
            str(ends[0]),
            str(ends[1]),
            _quoted(ends[2], 2),
            _number(r_pu),
            repr(x_pu),
            _number(b_pu),
            *ratings,
            *(repr(part) for end in beside for part in (end.real, end.imag)),
            "1" if in_service else "0",
            "1",
            "0.0",
            owner,
            *_OTHER_OWNERS,
        ]
    )


def _source_reactance(generator: GeneratorRecord) -> float | None:
    """The reactance behind which PSS/E has the unit in a fault: the subtransient one, unless the
    case gives the source another."""
    return generator.x_subtransient_pu if generator.x_source_pu is None else generator.x_source_pu


def _generator_line(
    generator: GeneratorRecord,
    bus: BusRecord,
    base_mva: float,
    ident: str,
    voltage: float | None,
    fixed: float | None,
) -> str:
    """One generator record, including its source impedance on MBASE. ``fixed`` is the reactive
    power of a unit that holds no voltage beside one that does."""
    q_max, q_min = (generator.q_max_mvar, generator.q_min_mvar) if fixed is None else (fixed, fixed)
    p_max = generator.op.p_max_mw if generator.op is not None else None
    p_min = generator.op.p_min_mw if generator.op is not None else None
    return ", ".join(
        [
            str(generator.bus),
            _quoted(ident, 2),
            _number(generator.p_mw),
            _number(generator.q_mvar),
            _number(q_max, 9999.0),
            _number(q_min, -9999.0),
            _number(voltage, 1.0),
            str(generator.regulated_bus or 0),
            repr(generator.mbase_mva if generator.mbase_mva is not None else base_mva),
            _number(generator.r_source_pu),
            _number(_source_reactance(generator), 1.0),
            "0.0",
            "0.0",
            "1.0",
            "1" if generator.in_service else "0",
            "100.0",
            _number(p_max, 9999.0),
            _number(p_min),
            _owner(bus),
            *_OTHER_OWNERS,
            _whole(generator.more.get("wmod"), 0),
            "1.0",
        ]
    )


def set_points(document: CaseDocument) -> dict[str, float]:
    """The voltage each unit is written with: its own, or that of another on its bus, so that a
    file never says two for one bus where the case says one."""
    of_bus: dict[int, float] = {}
    for unit in sorted(document.generators, key=lambda item: not item.in_service):
        if unit.v_set_pu is not None:
            of_bus.setdefault(unit.bus, unit.v_set_pu)
    return {
        unit.key: unit.v_set_pu if unit.v_set_pu is not None else of_bus[unit.bus]
        for unit in document.generators
        if unit.v_set_pu is not None or unit.bus in of_bus
    }


def format_defaults(document: CaseDocument, form: str) -> list[str]:
    """What a file must hold that the case does not say, and what is written for it."""
    units = [unit for unit in document.generators if unit.in_service]
    voltages = set_points(document)
    missing = (
        ([bus.key for bus in document.buses if bus.vn_kv is None], "buses", "base voltage", "1 kV"),
        (
            [u.key for u in units if u.q_min_mvar is None or u.q_max_mvar is None],
            "generators", "reactive limit", "9999 MVAr",
        ),
        (
            [u.key for u in units if u.op is None or u.op.p_max_mw is None],
            "generators", "largest active power", "9999 MW",
        ),
        ([u.key for u in units if u.key not in voltages], "generators", "voltage set-point", "1 pu"),
    )
    return [
        f"{len(keys)} {what} have no {value} in the case ({', '.join(keys[:3])}"
        f"{' and others' if len(keys) > 3 else ''}); a {form} file cannot leave it out, "
        f"so it says {written}."
        for keys, what, value, written in missing
        if keys
    ]


#: What a RAW file has no place for, by the part of the case. The dynamics go in a .dyr
#: file beside it, so whoever writes one takes that sentence out.
RAW_HOLDS_NO = {
    "dynamics": "A RAW file holds no dynamic model records; the dynamics are not written.",
    "events": "A RAW file holds no time-domain events; the case events are not written.",
    "series": "A RAW file holds no time series profiles; the series are not written.",
    "costs": "A RAW file holds no generator cost curves; the costs are not written.",
    "angle_limits": "A RAW file holds no limit of the angle across a branch; those of the case are not written.",
}

#: How the note on the charging of transformers begins. An engine that puts the charging
#: back where it belongs takes the note out.
RAW_CHARGING = (
    "A RAW transformer record holds no charging, so that of these transformers is "
    "written as fixed shunts at their two buses"
)


def beyond_the_network(document: CaseDocument) -> list[str]:
    """The parts of the case that a file of the network alone leaves out."""
    held = {
        "dynamics": bool(models_of_units(document)),
        "events": bool(document.events),
        "series": document.series is not None,
        "costs": any(
            unit.op is not None and unit.op.cost is not None for unit in document.generators
        ),
        "angle_limits": bool(limited_branches(document)),
    }
    return [part for part in RAW_HOLDS_NO if held[part]]


def voltage_limits(bus: BusRecord) -> tuple[float, float]:
    """The highest and the lowest voltage of a bus row, in RAW and in MATPOWER.

    A row cannot leave them out, so it has 1.1 and 0.9 where the case has none.
    """
    return (
        bus.v_max_pu if bus.v_max_pu is not None else 1.1,
        bus.v_min_pu if bus.v_min_pu is not None else 0.9,
    )


def _switched(
    document: CaseDocument, base_mva: float
) -> tuple[dict[str, tuple[DeviceRecord, list[Step]]], list[str]]:
    """The switched shunts version 33 has a record for, by key, and those it has none for.

    A record has blocks of so many equal steps of a susceptance and nothing else, so one with
    a fixed part, a conductance or more blocks than a record holds is written as a fixed shunt.
    """
    records = {shunt.key: shunt for shunt in document.shunts}
    vn = {bus.number: bus.vn_kv for bus in document.buses}
    found: dict[str, tuple[DeviceRecord, list[Step]]] = {}
    fixed: list[str] = []
    for device in document.devices:
        record = records.get(device.key)
        if record is None:
            continue
        at_all_times, blocks = switched_blocks(device, base_mva, vn.get(record.bus))
        fits = (
            not at_all_times
            and 0 < len(blocks) <= _MOST_BLOCKS
            and all(block.steps <= _MOST_STEPS and not block.mw for block in blocks)
            and not record.g_mw
            and isinstance(device.params.get("vref"), int | float)
        )
        if fits:
            found[device.key] = (device, blocks)
        else:
            fixed.append(device.key)
    return found, fixed


def _switched_line(record: ShuntRecord, device: DeviceRecord, blocks: list[Step]) -> str:
    """One switched shunt record: its steps are switched one at a time to keep the voltage of
    its bus within ``dv`` of ``vref``."""
    middle, off = number(device.params.get("vref")), number(device.params.get("dv"))
    return ", ".join(
        [
            str(record.bus),
            "1",
            "0",
            "1" if record.in_service else "0",
            repr(middle + off),
            repr(middle - off),
            "0",
            "100.0",
            "' '",
            _number(record.b_mvar),
            *(part for block in blocks for part in (str(block.steps), repr(block.mvar))),
        ]
    )


def _area_lines(document: CaseDocument) -> tuple[list[str], list[str]]:
    """The records of the areas, and the keys of those with no number a record can have.

    The swing bus of an area is the bus the case marks as such (``area_slack``). The case has
    no interchange of an area, which is 0 in the file.
    """
    swing = {bus.area: bus.number for bus in document.buses if bus.area_slack and bus.area is not None}
    names: dict[int, str | None] = dict.fromkeys(swing)
    unnumbered: list[str] = []
    for device in document.devices:
        if device.kind == "Area":
            given = device.key.partition(":")[2]
            if given.isdecimal() and int(given) > 0:
                names[int(given)] = device.name
            else:
                unnumbered.append(device.key)
    lines = [
        f"{area}, {swing.get(area, 0)}, 0.0, 0.0, {_quoted(name)}" for area, name in sorted(names.items())
    ]
    return lines, unnumbered


def _named_losses(
    document: CaseDocument, in_steps: list[str], fixed: list[str]
) -> list[str]:
    """What the file says that the case does not, and what of the case it leaves out."""
    notes = absent_as_zero(document)
    if document.freq_hz is None:
        notes.append("The case gives no frequency; a RAW file needs one, and it says 60 Hz.")
    units = document.generators
    for keys, what, written in (
        (
            [u.key for u in units if u.op is None or u.op.p_min_mw is None],
            "smallest active power",
            "0 MW",
        ),
        ([u.key for u in units if u.mbase_mva is None], "MVA base", "that of the system"),
        ([u.key for u in units if _source_reactance(u) is None], "source reactance", "1 pu"),
    ):
        if keys:
            notes.append(
                f"The case gives no {what} of generators ({named(keys)}); a RAW file cannot leave it "
                f"out, so it says {written}."
            )
    branches = branches_of(document)
    if normal := [
        b.key for b in branches if b.rate_a_mva and (b.rate_b_mva is None or b.rate_c_mva is None)
    ]:
        notes.append(
            f"Where the case gives no emergency rating of a branch, the file has its normal one: {named(normal)}."
        )
    cut = [
        record.key
        for record in cast("list[BusRecord | TransformerRecord]", [*document.buses, *document.transformers])
        if len(record.name or "") > _NAME_LENGTH
    ]
    if cut:
        notes.append(
            f"A name in a RAW file has at most {_NAME_LENGTH} characters, so these are cut: {named(cut)}."
        )
    if long := [
        device.key
        for device in document.devices
        if device.kind == "Area" and len(device.name or "") > _NAME_LENGTH
    ]:
        notes.append(f"The name of an area in a RAW file has at most {_NAME_LENGTH} characters, so these are cut: {named(long)}.")
    owned: list[tuple[str, Any]] = [(bus.key, bus.owner) for bus in document.buses]
    owned += [(item.key, item.more.get("owner")) for item in (*branches, *document.loads)]
    if unnumbered := [key for key, owner in owned if owner is not None and _whole(owner, 0) == "0"]:
        notes.append(f"An owner is a number from 1 in a RAW file, so that of these is not in it: {named(unnumbered)}.")
    if of_no_area := [bus.key for bus in document.buses if bus.area_slack and bus.area is None]:
        notes.append(
            f"These are the interchange slack of an area the case does not name, which the file leaves out: {named(of_no_area)}."
        )
    buses, base_mva = {bus.number: bus for bus in document.buses}, system_base(document)
    if as_lines := [
        item.key
        for item in document.transformers
        if _charged_as_branch(on_system_base(item, buses, base_mva)[1], item)
    ]:
        notes.append(
            f"The transformers {named(as_lines)} are branch records in the file, which have a place for "
            "their charging. They are at their nominal ratio, so the network is the same, and a program "
            "that opens the file shows them as lines."
        )
    notes += as_programs_read_it(
        document, base_mva, branches=[*(line.key for line in document.lines), *as_lines], raw=True
    )
    if in_steps:
        notes.append(
            f"The switched shunts {named(in_steps)} have their steps in the file. The shortest time "
            "between two switchings is not in it."
        )
    if fixed:
        notes.append(
            f"The switched shunts {named(fixed)} are fixed ones in the file: a RAW record has blocks of "
            "equal steps of a susceptance only, and no place for what these have besides."
        )
    holds = {
        "frequency", "bus_names", "transformer_names", "areas", "zones", "emergency_ratings", "earth",
        "voltage_dependence", "remote_buses", "machine_base", "source_impedance", "source_reactance", "unit_angle",
        "owners", "area_slack", "lines.owner", "transformers.owner", "loads.owner", "generators.wmod",
        "devices.Area", "devices.ShuntSw", "devices.ShuntTD",
    }
    return notes + left_out(document, "A RAW file", holds)


def write_raw_document(document: CaseDocument, path: Path) -> list[str]:
    """Write ``document`` as PSS/E RAW v33 and return its loss notes.

    A missing branch reactance is refused because substituting zero would
    silently create a different network. All other defaults are format
    defaults for values the document does not carry.
    """
    given, document = document, numbered_for_files(document)
    base_mva = system_base(document)
    ids = _ids_in_raw(document)
    switched, fixed = _switched(document, base_mva)
    buses = {bus.number: bus for bus in document.buses}
    lines = [
        f"0, {base_mva!r}, 33, 0, 0, {_number(document.freq_hz, 60.0)} / TENSA case document",
        " ".join(document.name.splitlines())[:60],
        "",
    ]
    starts = starting_voltages(document)
    for bus in document.buses:
        highest, lowest = voltage_limits(bus)
        magnitude, angle = starts[bus.number]
        lines.append(
            ", ".join(
                [
                    str(bus.number),
                    _quoted(bus.name),
                    _number(bus.vn_kv, 1.0),
                    str(_bus_type(bus) if bus.in_service else 4),
                    str(bus.area if bus.area is not None else 1),
                    str(bus.zone if bus.zone is not None else 1),
                    _owner(bus),
                    _number(magnitude),
                    _number(angle),
                    _number(highest),
                    _number(lowest),
                    _number(highest),
                    _number(lowest),
                ]
            )
        )
    lines.append("0 / END OF BUS DATA, BEGIN LOAD DATA")
    for load in document.loads:
        fractions = load.zip
        p_split = fractions.p if fractions is not None else [0.0, 0.0, 1.0]
        q_split = fractions.q if fractions is not None else [0.0, 0.0, 1.0]
        p_value = 0.0 if load.p_mw is None else load.p_mw
        q_value = 0.0 if load.q_mvar is None else load.q_mvar
        lines.append(
            ", ".join(
                [
                    str(load.bus),
                    _quoted(ids[load.key], 2),
                    "1" if load.in_service else "0",
                    str(buses[load.bus].area if buses[load.bus].area is not None else 1),
                    str(buses[load.bus].zone if buses[load.bus].zone is not None else 1),
                    repr(p_value * p_split[2]),
                    repr(q_value * q_split[2]),
                    repr(p_value * p_split[1]),
                    repr(q_value * q_split[1]),
                    repr(p_value * p_split[0]),
                    repr(-q_value * q_split[0]),
                    _owner(buses[load.bus], load),
                ]
            )
        )
    lines.append("0 / END OF LOAD DATA, BEGIN FIXED SHUNT DATA")
    for shunt in document.shunts:
        if shunt.key in switched:
            continue
        lines.append(
            ", ".join(
                [
                    str(shunt.bus),
                    _quoted(ids[shunt.key], 2),
                    "1" if shunt.in_service else "0",
                    _number(shunt.g_mw),
                    _number(shunt.b_mvar),
                ]
            )
        )
    charging = _earth_of_transformers(document, ids)
    charged = list(dict.fromkeys(item.key for item in charging))
    lines.extend(
        f"{item.bus}, '{item.id}', {1 if item.in_service else 0}, {item.earth.real!r}, {item.earth.imag!r}"
        for item in charging
    )
    lines.append("0 / END OF FIXED SHUNT DATA, BEGIN GENERATOR DATA")
    voltages, stated = set_points(document), fixed_beside(document)
    lines.extend(
        _generator_line(
            unit, buses[unit.bus], base_mva, ids[unit.key], voltages.get(unit.key), stated.get(unit.key)
        )
        for unit in document.generators
    )
    lines.append("0 / END OF GENERATOR DATA, BEGIN BRANCH DATA")
    for line in document.lines:
        if line.x_pu is None:
            raise CaseDocumentError(f"line {line.key} has no reactance")
        ends = branch_to_earth(line, line_scale(line, buses[line.from_bus].vn_kv, base_mva), base_mva)
        half = complex(0.0, (line.b_pu or 0.0) / 2.0)
        beside = (ends[0] / base_mva - half, ends[1] / base_mva - half)
        lines.append(
            _branch_line(
                (line.from_bus, line.to_bus, ids[line.key]),
                line.r_pu,
                line.x_pu,
                line.b_pu,
                _ratings(line),
                line.in_service,
                _owner(buses[line.from_bus], line),
                beside if has_more_than_charging(line) else (0j, 0j),
            )
        )
    for transformer in document.transformers:
        scale, ratio = on_system_base(transformer, buses, base_mva)
        if _charged_as_branch(ratio, transformer):
            if transformer.x_pu is None:
                raise CaseDocumentError(f"transformer {transformer.key} has no reactance")
            lines.append(
                _branch_line(
                    (transformer.from_bus, transformer.to_bus, ids[transformer.key]),
                    (transformer.r_pu or 0.0) * scale,
                    transformer.x_pu * scale,
                    (transformer.b_pu or 0.0) / scale,
                    _ratings(transformer),
                    transformer.in_service,
                    _owner(buses[transformer.from_bus], transformer),
                )
            )
    lines.append("0 / END OF BRANCH DATA, BEGIN TRANSFORMER DATA")
    for transformer in document.transformers:
        if not _charged_as_branch(on_system_base(transformer, buses, base_mva)[1], transformer):
            lines.extend(_transformer_lines(transformer, buses, base_mva, ids[transformer.key]))
    areas, unnumbered = _area_lines(document)
    records = {shunt.key: shunt for shunt in document.shunts}
    lines.extend(
        [
            "0 / END OF TRANSFORMER DATA, BEGIN AREA DATA",
            *areas,
            "0 / END OF AREA DATA, BEGIN TWO-TERMINAL DC DATA",
            "0 / END OF TWO-TERMINAL DC DATA, BEGIN VSC DC LINE DATA",
            "0 / END OF VSC DC LINE DATA, BEGIN IMPEDANCE CORRECTION TABLE DATA",
            "0 / END OF IMPEDANCE CORRECTION TABLE DATA, BEGIN MULTI-TERMINAL DC DATA",
            "0 / END OF MULTI-TERMINAL DC DATA, BEGIN MULTI-SECTION LINE DATA",
            "0 / END OF MULTI-SECTION LINE DATA, BEGIN ZONE DATA",
            "0 / END OF ZONE DATA, BEGIN INTER-AREA TRANSFER DATA",
            "0 / END OF INTER-AREA TRANSFER DATA, BEGIN OWNER DATA",
            "0 / END OF OWNER DATA, BEGIN FACTS DEVICE DATA",
            "0 / END OF FACTS DEVICE DATA, BEGIN SWITCHED SHUNT DATA",
            *(_switched_line(records[key], *steps) for key, steps in switched.items()),
            "0 / END OF SWITCHED SHUNT DATA, BEGIN GNE DATA",
            "0 / END OF GNE DATA",
            "Q",
        ]
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")

    notes = [*numbering_notes(given, document), *format_defaults(document, "RAW")]
    if stated := fixed_beside(document):
        notes.append(
            f"These units hold no voltage and another on their bus does: {named(list(stated))}. A RAW "
            "file says so by two reactive limits at the set value, so it does not have the limits of "
            "the case."
        )
    without_limits = sum(
        bus.v_min_pu is None or bus.v_max_pu is None for bus in document.buses
    )
    if without_limits:
        notes.append(
            f"{without_limits} buses have no voltage limits in the case. RAW requires the fields, "
            "so NVHI, NVLO, EVHI and EVLO are written with the format defaults 1.1 and 0.9 pu. "
            "Reading this file back shows those defaults as stated limits; they were not in the case."
        )
    if charged:
        notes.append(f"{RAW_CHARGING}: " + ", ".join(charged))
    if unnumbered:
        notes.append(f"An area has a number in a RAW file. These have none and are left out: {named(unnumbered)}.")
    renamed = [
        f"{key} is {ids[key]!r}" for key, ident in _own_ids(document).items() if ids[key] != ident.strip()
    ]
    if renamed:
        notes.append(
            "An id in a RAW file has at most two characters, and no two elements on a bus or between "
            f"two buses have the same one. In it {named(renamed)}."
        )
    notes += _named_losses(document, list(switched), fixed)
    # Costs and angle limits are named there with their elements.
    notes.extend(
        RAW_HOLDS_NO[part]
        for part in beyond_the_network(document)
        if part not in ("costs", "angle_limits")
    )
    return notes


def _own_ids(document: CaseDocument) -> dict[str, str]:
    """The id or the circuit each element has in the case, by key."""
    devices: list[Any] = [*document.generators, *document.loads, *document.shunts]
    return {branch.key: branch.ckt for branch in branches_of(document)} | {
        record.key: device_id(record.key, record.bus, record.id) for record in devices
    }


__all__ = [
    "RAW_CHARGING",
    "RAW_HOLDS_NO",
    "beyond_the_network",
    "voltage_limits",
    "with_raw_ids",
    "write_raw_document",
]
