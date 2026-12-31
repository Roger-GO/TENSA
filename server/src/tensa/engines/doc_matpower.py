"""Write a neutral case document as a MATPOWER version 2 case.

MATPOWER has no device identifiers, and a bus of it has one load of constant power and one
shunt. What a load draws at constant impedance, and what a branch has to earth beside its
charging, is in the shunt of the bus, which is the same network. What a load draws at constant
current is written at 1 pu as constant power, which is not. Everything the file lacks is
returned as notes.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Hashable, Sequence
from pathlib import Path

from tensa.engines.angle_limits import branches_of
from tensa.engines.case_doc import (
    BusRecord,
    CaseDocument,
    CaseDocumentError,
    CostCurveRecord,
    LineRecord,
    TransformerRecord,
    system_base,
)
from tensa.engines.doc_raw import format_defaults, on_system_base, set_points, voltage_limits
from tensa.engines.file_numbers import numbered_for_files, numbering_notes
from tensa.engines.keys import in_order, named
from tensa.engines.language.holding import fixed_beside
from tensa.engines.left_out import absent_as_zero, as_programs_read_it, dynamic_kinds, left_out
from tensa.engines.starting import starting_voltages
from tensa.engines.to_earth import branch_to_earth, has_more_than_charging, line_scale

#: What a MATPOWER case has no place for, by the part of the case.
MATPOWER_HOLDS_NO = {
    "ids": (
        "MATPOWER has no circuit ids or device ids. Its rows are in the order of the case, with "
        "parallel branches and the units of one bus in the order of their ids, which a reader "
        "numbers 1, 2 and so on."
    ),
    "dynamics": "A MATPOWER case holds no dynamic models; the dynamics are not written.",
    "events": "A MATPOWER case holds no time-domain events; the case events are not written.",
    "series": "A MATPOWER case holds no time series profiles; the series are not written.",
}


def _number(value: float | int) -> str:
    """A number that Python and MATLAB read back as the same double."""
    return repr(float(value))


def _ratings(branch: LineRecord | TransformerRecord) -> list[float]:
    """The normal and the two emergency ratings. One that is not given is the normal one."""
    a = branch.rate_a_mva
    return [
        (rate if rate is not None else a) or 0.0
        for rate in (a, branch.rate_b_mva, branch.rate_c_mva)
    ]


def _angle_limits(branch: LineRecord | TransformerRecord) -> tuple[float, float]:
    """``ANGMIN`` and ``ANGMAX`` of a branch row; -360 and 360 are MATPOWER's no limit."""
    return (
        branch.angle_min_deg if branch.angle_min_deg is not None else -360.0,
        branch.angle_max_deg if branch.angle_max_deg is not None else 360.0,
    )


def _identifier(stem: str) -> str:
    """A valid MATLAB function identifier derived from the file name."""
    name = re.sub(r"\W", "_", stem)
    if not name or name[0].isdigit():
        name = "case_" + name
    return name


def _matrix(name: str, rows: list[list[float | int]]) -> list[str]:
    """One MATPOWER matrix, one document element per row."""
    return [f"mpc.{name} = [", *("\t" + " ".join(_number(v) for v in row) + ";" for row in rows), "];"]


def _transformer_values(
    transformer: TransformerRecord,
    buses: dict[int, BusRecord],
    base_mva: float,
) -> tuple[float, float, float, float]:
    """Transformer impedance and charging on the system base and its MATPOWER ratio."""
    if transformer.x_pu is None:
        raise CaseDocumentError(f"transformer {transformer.key} has no reactance")
    from_bus = buses[transformer.from_bus]
    to_bus = buses[transformer.to_bus]
    rate = transformer.rate_mva if transformer.rate_mva is not None else base_mva
    vn_from = transformer.vn_from_kv
    vn_to = transformer.vn_to_kv
    if vn_from is None:
        vn_from = from_bus.vn_kv if from_bus.vn_kv is not None else 1.0
    if vn_to is None:
        vn_to = to_bus.vn_kv if to_bus.vn_kv is not None else 1.0
    bus_from = from_bus.vn_kv if from_bus.vn_kv is not None else vn_from
    bus_to = to_bus.vn_kv if to_bus.vn_kv is not None else vn_to
    scale = base_mva / rate * (vn_from / bus_from) ** 2
    ratio = (1.0 if transformer.tap is None else transformer.tap) * vn_from / bus_from * bus_to / vn_to
    charging = (transformer.b_pu or 0.0) / scale
    return ((transformer.r_pu or 0.0) * scale, transformer.x_pu * scale, charging, ratio)


def _by_id[T](records: Sequence[T], place: Callable[[T], Hashable], own: Callable[[T], str]) -> list[T]:
    """``records`` with those of one place in the order of their ids, on the rows these had."""
    rows: dict[Hashable, list[int]] = {}
    for row, record in enumerate(records):
        rows.setdefault(place(record), []).append(row)
    ordered = list(records)
    for at in rows.values():
        for row, record in zip(at, sorted((records[row] for row in at), key=lambda r: in_order(own(r))), strict=True):
            ordered[row] = record
    return ordered


def _names(document: CaseDocument) -> list[str]:
    """The table of the names of the buses, for a case that has any.

    A quote is doubled in a string of MATLAB. A semicolon ends a row to readers that do not
    look for the quotes, so it is a comma here.
    """
    if not any(bus.name for bus in document.buses):
        return []
    names = [" ".join((bus.name or "").splitlines()) for bus in document.buses]
    escaped = [name.replace("'", "''").replace(";", ",") for name in names]
    return ["mpc.bus_name = {", *(f"\t'{name}';" for name in escaped), "};"]


def _named_losses(document: CaseDocument, base_mva: float) -> list[str]:
    """What the file says that the case does not, and what of the case it leaves out."""
    notes = absent_as_zero(document)
    units = document.generators
    if keys := [u.key for u in units if u.op is None or u.op.p_min_mw is None]:
        notes.append(
            f"The case gives no smallest active power of generators ({named(keys)}); a MATPOWER file "
            "cannot leave it out, so it says 0 MW."
        )
    if keys := [u.key for u in units if u.mbase_mva is None]:
        notes.append(
            f"The case gives no MVA base of generators ({named(keys)}); the file has that of the "
            f"system, {base_mva:g} MVA."
        )
    branches = branches_of(document)
    notes += as_programs_read_it(document, base_mva, branches=[b.key for b in branches], raw=False)
    if keys := [b.key for b in branches if b.rate_a_mva and (b.rate_b_mva is None or b.rate_c_mva is None)]:
        notes.append(
            f"Where the case gives no emergency rating of a branch, the file has its normal one: {named(keys)}."
        )
    holds = {
        "bus_names", "areas", "zones", "emergency_ratings", "angle_limits", "earth", "voltage_dependence",
        "machine_base", "source_reactance", "unit_angle", "costs", "switching_costs", "ramps",
    }
    notes += left_out(document, "A MATPOWER file", holds)
    if dynamic := dynamic_kinds(document):
        listed = ", ".join(f"{model} ({count})" for model, count in dynamic.items())
        notes.append(f"The dynamic models of the case are not in the file: {listed}.")
    return notes


def gencost_rows(costs: Sequence[CostCurveRecord | None]) -> list[list[float]]:
    """The ``mpc.gencost`` rows of generators with these costs, in their order.

    The table has a row for each row of ``mpc.gen``, those out of service included, and all of
    one length: that is what the format asks for. The polynomials are all of one degree, two or
    more, with zeros in front: some readers (VeraGrid's) tell the coefficients by the length of
    the row, and take the last two the wrong way round where there are only two.
    """
    rows: list[list[float]] = []
    terms = max(
        (len(cost.coefficients or []) for cost in costs if cost and cost.kind == "polynomial"),
        default=0,
    )
    terms = max(terms, 3)
    for cost in costs:
        if cost is None:
            rows.append([2, 0.0, 0.0, terms, *([0.0] * terms)])
            continue
        commitment = [cost.startup_usd or 0.0, cost.shutdown_usd or 0.0]
        if cost.kind == "polynomial":
            given = cost.coefficients or []
            rows.append([2, *commitment, terms, *([0.0] * (terms - len(given))), *given])
        else:
            points = [coordinate for point in cost.points or [] for coordinate in point]
            rows.append([1, *commitment, len(points) // 2, *points])
    width = max((len(row) for row in rows), default=0)
    return [[*row, *([0.0] * (width - len(row)))] for row in rows]


def write_matpower_document(
    document: CaseDocument, path: Path, *, name: str | None = None
) -> list[str]:
    """Write ``document`` as MATPOWER v2 and return its loss notes.

    ``gencost`` is written only when every in-service generator has a cost.
    A missing branch reactance raises ``ValueError`` naming its key. ``name`` is what the
    MATLAB function of the file is called, where that is not the name of ``path``.
    """
    given, document = document, numbered_for_files(document)
    base_mva = system_base(document)
    buses = {bus.number: bus for bus in document.buses}
    demand = {number: [0.0, 0.0, 0.0, 0.0] for number in buses}
    notes = [*numbering_notes(given, document), *format_defaults(document, "MATPOWER")]
    off = [load.key for load in document.loads if not load.in_service]
    off += [shunt.key for shunt in document.shunts if not shunt.in_service]
    if off:
        notes.append(f"MATPOWER has no load or shunt that is out of service. These are not in the file: {named(off)}.")
    with_impedance: list[str] = []
    with_current: list[str] = []
    for load in document.loads:
        if not load.in_service:
            continue
        p, q = load.p_mw or 0.0, load.q_mvar or 0.0
        z_p, i_p = load.zip.p[:2] if load.zip is not None else (0.0, 0.0)
        z_q, i_q = load.zip.q[:2] if load.zip is not None else (0.0, 0.0)
        if p * z_p or q * z_q:
            with_impedance.append(load.key)
        if p * i_p or q * i_q:
            with_current.append(load.key)
        here = demand[load.bus]
        here[0] += p * (1.0 - z_p)
        here[1] += q * (1.0 - z_q)
        here[2] += p * z_p
        here[3] -= q * z_q
    if with_impedance:
        notes.append(
            "MATPOWER has loads of constant power only. What these draw at constant impedance is in "
            f"the shunt of their bus: {named(with_impedance)}."
        )
    if with_current:
        notes.append(
            "MATPOWER has loads of constant power only. What these draw at constant current is written "
            "as constant power, as they draw it at 1 pu, so away from 1 pu the file is not the case: "
            f"{named(with_current)}."
        )
    for shunt in document.shunts:
        if shunt.in_service:
            demand[shunt.bus][2] += shunt.g_mw or 0.0
            demand[shunt.bus][3] += shunt.b_mvar or 0.0
    beside: list[str] = []
    for branch in branches_of(document):
        if not branch.in_service or not has_more_than_charging(branch):
            continue
        beside.append(branch.key)
        scale, ratio = (
            on_system_base(branch, buses, base_mva)
            if isinstance(branch, TransformerRecord)
            else (line_scale(branch, buses[branch.from_bus].vn_kv, base_mva), 1.0)
        )
        own = scale if isinstance(branch, TransformerRecord) else 1.0
        half = complex(0.0, (branch.b_pu or 0.0) / own / 2.0 * base_mva)
        at_from, at_to = branch_to_earth(branch, scale, base_mva)
        for number, earth in ((branch.from_bus, (at_from - half) / ratio**2), (branch.to_bus, at_to - half)):
            demand[number][2] += earth.real
            demand[number][3] += earth.imag
    if beside:
        notes.append(
            "A MATPOWER branch has charging, the same at both ends, and nothing else to earth. What "
            f"these have besides is in the shunts of their buses: {named(beside)}."
        )

    bus_rows: list[list[float | int]] = []
    bus_types = {"pq": 1, "pv": 2, "ref": 3, "isolated": 4}
    starts = starting_voltages(document)
    for bus in document.buses:
        values = demand[bus.number]
        bus_rows.append(
            [
                bus.number,
                bus_types[bus.type] if bus.in_service else 4,
                *values,
                bus.area if bus.area is not None else 1,
                *starts[bus.number],
                bus.vn_kv if bus.vn_kv is not None else 1.0,
                bus.zone if bus.zone is not None else 1,
                *voltage_limits(bus),
            ]
        )
    without_limits = sum(
        bus.v_min_pu is None or bus.v_max_pu is None for bus in document.buses
    )
    if without_limits:
        notes.append(
            f"{without_limits} buses have no voltage limits in the case; MATPOWER cannot omit them, "
            "so 0.9 and 1.1 pu are written for Vmin and Vmax."
        )

    gen_rows: list[list[float | int]] = []
    voltages, stated = set_points(document), fixed_beside(document)
    generators = _by_id(document.generators, lambda unit: unit.bus, lambda unit: unit.id)
    for generator in generators:
        op = generator.op
        q_max, q_min = generator.q_max_mvar, generator.q_min_mvar
        if generator.key in stated:
            q_max = q_min = stated[generator.key]
        gen_rows.append(
            [
                generator.bus,
                generator.p_mw or 0.0,
                generator.q_mvar or 0.0,
                q_max if q_max is not None else 9999.0,
                q_min if q_min is not None else -9999.0,
                voltages.get(generator.key, 1.0),
                generator.mbase_mva if generator.mbase_mva is not None else base_mva,
                int(generator.in_service),
                op.p_max_mw if op is not None and op.p_max_mw is not None else 9999.0,
                op.p_min_mw if op is not None and op.p_min_mw is not None else 0.0,
                *([0.0] * 6),
                (op.ramp_up_mw_per_min or 0.0) if op is not None else 0.0,
                *([0.0] * 4),
            ]
        )
    rows_of: dict[str, list[float | int]] = {}
    for line in document.lines:
        if line.x_pu is None:
            raise CaseDocumentError(f"line {line.key} has no reactance")
        rows_of[line.key] = [
            line.from_bus,
            line.to_bus,
            line.r_pu or 0.0,
            line.x_pu,
            line.b_pu or 0.0,
            *_ratings(line),
            0.0,
            0.0,
            int(line.in_service),
            *_angle_limits(line),
        ]
    for transformer in document.transformers:
        resistance, reactance, charging, ratio = _transformer_values(transformer, buses, base_mva)
        rows_of[transformer.key] = [
            transformer.from_bus,
            transformer.to_bus,
            resistance,
            reactance,
            charging,
            *_ratings(transformer),
            ratio,
            transformer.shift_deg or 0.0,
            int(transformer.in_service),
            *_angle_limits(transformer),
        ]
    every: list[LineRecord | TransformerRecord] = [*document.lines, *document.transformers]
    branches = _by_id(
        every,
        lambda branch: frozenset((branch.from_bus, branch.to_bus)),
        lambda branch: branch.ckt,
    )

    output = [
        f"function mpc = {_identifier(name or path.stem)}",
        "mpc.version = '2';",
        f"mpc.baseMVA = {_number(base_mva)};",
        *_matrix("bus", bus_rows),
        *_matrix("gen", gen_rows),
        *_matrix("branch", [rows_of[branch.key] for branch in branches]),
        *_names(document),
    ]
    active = [generator for generator in document.generators if generator.in_service]
    if all(generator.op is not None and generator.op.cost is not None for generator in active):
        output.extend(
            _matrix(
                "gencost",
                gencost_rows([g.op.cost if g.op is not None else None for g in generators]),
            )
        )
    elif active:
        without = [u.key for u in active if u.op is None or u.op.cost is None]
        costs = len(active) > len(without)
        notes.append(
            "The MATPOWER gencost table is omitted because at least one in-service generator has no cost"
            + (f": {named(without)}. The costs of the others are not in the file." if costs else ".")
        )

    on_bus = Counter(load.bus for load in document.loads if load.in_service)
    shared = sorted(number for number, count in on_bus.items() if count > 1)
    if shared:
        notes.append(
            "MATPOWER holds one demand per bus, so the loads of these buses are added up: "
            + named([str(number) for number in shared])
        )
    notes.append(MATPOWER_HOLDS_NO["ids"])
    notes += _named_losses(document, base_mva)
    if stated:
        notes.append(
            f"These units hold no voltage and another on their bus does: {named(list(stated))}. A "
            "MATPOWER file says so by two reactive limits at the set value, so it does not have the "
            "limits of the case."
        )
    if document.events:
        notes.append(MATPOWER_HOLDS_NO["events"])
    if document.series is not None:
        notes.append(MATPOWER_HOLDS_NO["series"])
    path.write_text("\n".join(output) + "\n", encoding="utf-8", newline="\n")
    return notes


__all__ = ["gencost_rows", "write_matpower_document"]
