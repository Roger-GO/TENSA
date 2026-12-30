"""Write a neutral case document as PSS/E RAW version 33.

The writer keeps the file's identifiers and electrical bases explicit so that
reading the file reconstructs the same network and the same TENSA keys. Data
that RAW cannot represent is reported in the returned notes.
"""

from __future__ import annotations

from pathlib import Path

from tensa.engines.angle_limits import limited_branches
from tensa.engines.case_doc import (
    BusRecord,
    CaseDocument,
    CaseDocumentError,
    GeneratorRecord,
    LineRecord,
    TransformerRecord,
    system_base,
)
from tensa.engines.file_numbers import device_id, numbered_for_files, numbering_notes

# The four owners that close a generator and a branch record. PSS/E lets a file leave
# them out and VeraGrid does not: it reads these two records in full only.
_OWNERS = ("1", "1.0", "0", "1.0", "0", "1.0", "0", "1.0")


def _number(value: float | None, default: float = 0.0) -> str:
    """A round-trippable RAW number, with an explicit format default."""
    return repr(default if value is None else value)


def _quoted(value: str | None, length: int = 12) -> str:
    """A single-quoted PSS/E string, truncated to its field width."""
    return "'" + (value or "")[:length].replace("'", " ") + "'"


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
) -> list[str]:
    """A four-line two-winding record with CZ=2 and CW=2.

    The impedance is on the transformer's own MVA and, with NOMV1 left at 0, on the
    voltage of its first bus: readers differ in what they make of another rated voltage.
    The winding voltages carry the off-nominal ratio.
    """
    if transformer.x_pu is None:
        raise CaseDocumentError(f"transformer {transformer.key} has no reactance")
    from_bus = buses[transformer.from_bus]
    to_bus = buses[transformer.to_bus]
    rate = transformer.rate_mva if transformer.rate_mva is not None else base_mva
    # A bus without a base voltage is written at 1 kV, where a winding's own kV would be read
    # as a ratio of it: there the winding is at the bus's voltage, as `on_system_base` has it.
    vn_from = (transformer.vn_from_kv or from_bus.vn_kv) if from_bus.vn_kv else 1.0
    vn_to = (transformer.vn_to_kv or to_bus.vn_kv) if to_bus.vn_kv else 1.0
    tap = 1.0 if transformer.tap is None else transformer.tap
    on_bus_voltage = (vn_from / (from_bus.vn_kv or vn_from)) ** 2
    return [
        ", ".join(
            [
                str(transformer.from_bus),
                str(transformer.to_bus),
                "0",
                _quoted(transformer.ckt, 2),
                "2",
                "2",
                "1",
                "0.0",
                "0.0",
                "2",
                _quoted(transformer.key),
                "1" if transformer.in_service else "0",
                "1",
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
                repr(tap * vn_from),
                "0.0",
                _number(transformer.shift_deg),
                *_ratings(transformer),
            ]
        ),
        ", ".join([repr(vn_to), "0.0"]),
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
    branch record is, and is how such a case came in.
    """
    nominal = abs(ratio - 1.0) < 1e-9 and not transformer.shift_deg
    return bool(transformer.b_pu) and nominal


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


def charging_shunts(document: CaseDocument) -> list[tuple[str, int, str, float, bool]]:
    """The fixed shunts that stand for the charging of transformers in a RAW file.

    Two for each transformer with charging that a branch record cannot hold: its key, the
    bus, the shunt's id (one no shunt of the case has), its MVAr and whether it is in
    service. A reader that has a place for the charging takes these out again.
    """
    base_mva = system_base(document)
    buses = {bus.number: bus for bus in document.buses}
    taken = {(s.bus, device_id(s.key, s.bus, s.id)) for s in document.shunts}
    answer: list[tuple[str, int, str, float, bool]] = []
    for transformer in document.transformers:
        scale, ratio = on_system_base(transformer, buses, base_mva)
        if not transformer.b_pu or _charged_as_branch(ratio, transformer):
            continue
        half = transformer.b_pu / scale / 2.0 * base_mva
        # The charging stands behind the ideal ratio, which is on the first winding.
        for number, mvar in ((transformer.from_bus, half / ratio**2), (transformer.to_bus, half)):
            ident = next(
                f"{a}{b}"
                for a in "CDEFGH"
                for b in "123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
                if (number, f"{a}{b}") not in taken
            )
            taken.add((number, ident))
            answer.append((transformer.key, number, ident, mvar, transformer.in_service))
    return answer


def _branch_line(
    ends: tuple[int, int, str],
    r_pu: float | None,
    x_pu: float,
    b_pu: float | None,
    ratings: list[str],
    in_service: bool,
) -> str:
    """One branch record, per unit on the system base."""
    return ", ".join(
        [
            str(ends[0]),
            str(ends[1]),
            _quoted(ends[2], 2),
            _number(r_pu),
            repr(x_pu),
            _number(b_pu),
            *ratings,
            "0.0",
            "0.0",
            "0.0",
            "0.0",
            "1" if in_service else "0",
            "1",
            "0.0",
            *_OWNERS,
        ]
    )


def _generator_line(generator: GeneratorRecord, base_mva: float) -> str:
    """One generator record, including its source impedance on MBASE."""
    p_max = generator.op.p_max_mw if generator.op is not None else None
    p_min = generator.op.p_min_mw if generator.op is not None else None
    return ", ".join(
        [
            str(generator.bus),
            _quoted(device_id(generator.key, generator.bus, generator.id), 2),
            _number(generator.p_mw),
            _number(generator.q_mvar),
            _number(generator.q_max_mvar, 9999.0),
            _number(generator.q_min_mvar, -9999.0),
            _number(generator.v_set_pu, 1.0),
            str(generator.regulated_bus or 0),
            repr(generator.mbase_mva if generator.mbase_mva is not None else base_mva),
            _number(generator.r_source_pu),
            _number(generator.x_source_pu, 1.0),
            "0.0",
            "0.0",
            "1.0",
            "1" if generator.in_service else "0",
            "100.0",
            _number(p_max, 9999.0),
            _number(p_min),
            *_OWNERS,
            "0",
            "1.0",
        ]
    )


def format_defaults(document: CaseDocument, form: str) -> list[str]:
    """What a file must hold that the case does not say, and what is written for it."""
    units = [unit for unit in document.generators if unit.in_service]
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
        ([u.key for u in units if u.v_set_pu is None], "generators", "voltage set-point", "1 pu"),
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
        "dynamics": bool(document.dynamics),
        "events": bool(document.events),
        "series": document.series is not None,
        "costs": any(
            unit.op is not None and unit.op.cost is not None for unit in document.generators
        ),
        "angle_limits": bool(limited_branches(document)),
    }
    return [part for part in RAW_HOLDS_NO if held[part]]


def voltage_limits(bus: BusRecord, no_limit_as_zero: bool) -> tuple[float, float]:
    """The highest and the lowest voltage of a bus row, in RAW and in MATPOWER.

    A row cannot leave them out. A file for a person gets 1.1 and 0.9 where the case
    has none; one for TENSA's own readers gets 0 and 0, which they take for no limit
    (``case_facts``), so that nothing it holds passes for a limit of the case.
    """
    if (bus.v_max_pu is None or bus.v_min_pu is None) and no_limit_as_zero:
        return 0.0, 0.0
    return (
        bus.v_max_pu if bus.v_max_pu is not None else 1.1,
        bus.v_min_pu if bus.v_min_pu is not None else 0.9,
    )


def write_raw_document(
    document: CaseDocument, path: Path, *, no_limit_as_zero: bool = False
) -> list[str]:
    """Write ``document`` as PSS/E RAW v33 and return its loss notes.

    A missing branch reactance is refused because substituting zero would
    silently create a different network. All other defaults are format
    defaults for values the document does not carry.
    """
    given, document = document, numbered_for_files(document)
    base_mva = system_base(document)
    buses = {bus.number: bus for bus in document.buses}
    lines = [
        f"0, {base_mva!r}, 33, 0, 0, {_number(document.freq_hz, 60.0)} / TENSA case document",
        document.name,
        "",
    ]
    for bus in document.buses:
        highest, lowest = voltage_limits(bus, no_limit_as_zero)
        lines.append(
            ", ".join(
                [
                    str(bus.number),
                    _quoted(bus.name),
                    _number(bus.vn_kv, 1.0),
                    str(_bus_type(bus) if bus.in_service else 4),
                    str(bus.area if bus.area is not None else 1),
                    str(bus.zone if bus.zone is not None else 1),
                    "1",
                    _number(bus.v_pu, 1.0),
                    _number(bus.angle_deg),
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
                    _quoted(device_id(load.key, load.bus, load.id), 2),
                    "1" if load.in_service else "0",
                    "1",
                    "1",
                    repr(p_value * p_split[2]),
                    repr(q_value * q_split[2]),
                    repr(p_value * p_split[1]),
                    repr(q_value * q_split[1]),
                    repr(p_value * p_split[0]),
                    repr(-q_value * q_split[0]),
                    "1",
                ]
            )
        )
    lines.append("0 / END OF LOAD DATA, BEGIN FIXED SHUNT DATA")
    for shunt in document.shunts:
        lines.append(
            ", ".join(
                [
                    str(shunt.bus),
                    _quoted(device_id(shunt.key, shunt.bus, shunt.id), 2),
                    "1" if shunt.in_service else "0",
                    _number(shunt.g_mw),
                    _number(shunt.b_mvar),
                ]
            )
        )
    charging = charging_shunts(document)
    charged = list(dict.fromkeys(key for key, *_rest in charging))
    for _key, number, ident, mvar, in_service in charging:
        lines.append(f"{number}, '{ident}', {1 if in_service else 0}, 0.0, {mvar!r}")
    lines.append("0 / END OF FIXED SHUNT DATA, BEGIN GENERATOR DATA")
    lines.extend(_generator_line(generator, base_mva) for generator in document.generators)
    lines.append("0 / END OF GENERATOR DATA, BEGIN BRANCH DATA")
    for line in document.lines:
        if line.x_pu is None:
            raise CaseDocumentError(f"line {line.key} has no reactance")
        lines.append(
            _branch_line(
                (line.from_bus, line.to_bus, line.ckt),
                line.r_pu,
                line.x_pu,
                line.b_pu,
                _ratings(line),
                line.in_service,
            )
        )
    for transformer in document.transformers:
        scale, ratio = on_system_base(transformer, buses, base_mva)
        if _charged_as_branch(ratio, transformer):
            if transformer.x_pu is None:
                raise CaseDocumentError(f"transformer {transformer.key} has no reactance")
            lines.append(
                _branch_line(
                    (transformer.from_bus, transformer.to_bus, transformer.ckt),
                    (transformer.r_pu or 0.0) * scale,
                    transformer.x_pu * scale,
                    (transformer.b_pu or 0.0) / scale,
                    _ratings(transformer),
                    transformer.in_service,
                )
            )
    lines.append("0 / END OF BRANCH DATA, BEGIN TRANSFORMER DATA")
    for transformer in document.transformers:
        if not _charged_as_branch(on_system_base(transformer, buses, base_mva)[1], transformer):
            lines.extend(_transformer_lines(transformer, buses, base_mva))
    lines.extend(
        [
            "0 / END OF TRANSFORMER DATA, BEGIN AREA DATA",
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
            "0 / END OF SWITCHED SHUNT DATA, BEGIN GNE DATA",
            "0 / END OF GNE DATA",
            "Q",
        ]
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")

    notes = [*numbering_notes(given, document), *format_defaults(document, "RAW")]
    without_limits = sum(
        bus.v_min_pu is None or bus.v_max_pu is None for bus in document.buses
    )
    if without_limits and not no_limit_as_zero:
        notes.append(
            f"{without_limits} buses have no voltage limits in the case. RAW requires the fields, "
            "so NVHI, NVLO, EVHI and EVLO are written with the format defaults 1.1 and 0.9 pu. "
            "Reading this file back shows those defaults as stated limits; they were not in the case."
        )
    if charged:
        notes.append(f"{RAW_CHARGING}: " + ", ".join(charged))
    notes.extend(RAW_HOLDS_NO[part] for part in beyond_the_network(document))
    return notes


__all__ = [
    "RAW_CHARGING",
    "RAW_HOLDS_NO",
    "beyond_the_network",
    "voltage_limits",
    "write_raw_document",
]
