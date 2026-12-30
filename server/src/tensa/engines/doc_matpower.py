"""Write a neutral case document as a MATPOWER version 2 case.

MATPOWER has no device identifiers and represents only constant-power bus
loads. Those losses, and every other omitted document feature, are returned as
notes rather than hidden.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

from tensa.engines.case_doc import (
    BusRecord,
    CaseDocument,
    CaseDocumentError,
    CostCurveRecord,
    LineRecord,
    TransformerRecord,
    system_base,
)
from tensa.engines.doc_raw import format_defaults, voltage_limits
from tensa.engines.file_numbers import numbered_for_files, numbering_notes

#: What a MATPOWER case has no place for, by the part of the case.
MATPOWER_HOLDS_NO = {
    "ids": "MATPOWER has no circuit ids or device ids; rows retain the document order.",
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


def gencost_rows(costs: Sequence[CostCurveRecord | None]) -> list[list[float]]:
    """The ``mpc.gencost`` rows of generators with these costs, in their order.

    The table has a row for each row of ``mpc.gen``, those out of service included, and all of
    one length: that is what the format asks for.
    """
    rows: list[list[float]] = []
    for cost in costs:
        if cost is None:
            rows.append([2, 0.0, 0.0, 1, 0.0])
            continue
        commitment = [cost.startup_usd or 0.0, cost.shutdown_usd or 0.0]
        if cost.kind == "polynomial":
            coefficients = cost.coefficients or [0.0]
            rows.append([2, *commitment, len(coefficients), *coefficients])
        else:
            points = [coordinate for point in cost.points or [] for coordinate in point]
            rows.append([1, *commitment, len(points) // 2, *points])
    width = max((len(row) for row in rows), default=0)
    return [[*row, *([0.0] * (width - len(row)))] for row in rows]


def write_matpower_document(
    document: CaseDocument, path: Path, *, no_limit_as_zero: bool = False
) -> list[str]:
    """Write ``document`` as MATPOWER v2 and return its loss notes.

    ``gencost`` is written only when every in-service generator has a cost.
    A missing branch reactance raises ``ValueError`` naming its key.
    """
    given, document = document, numbered_for_files(document)
    base_mva = system_base(document)
    buses = {bus.number: bus for bus in document.buses}
    demand = {number: [0.0, 0.0, 0.0, 0.0] for number in buses}
    notes = [*numbering_notes(given, document), *format_defaults(document, "MATPOWER")]
    for load in document.loads:
        if not load.in_service:
            notes.append(f"Load {load.key} is out of service and is not included in its MATPOWER bus demand.")
            continue
        split = load.zip
        if split is not None and (split.p[:2] != [0.0, 0.0] or split.q[:2] != [0.0, 0.0]):
            notes.append(f"Load {load.key} has constant-current or constant-impedance parts that MATPOWER does not hold.")
        p_factor = 1.0 if split is None else split.p[2]
        q_factor = 1.0 if split is None else split.q[2]
        demand[load.bus][0] += (load.p_mw or 0.0) * p_factor
        demand[load.bus][1] += (load.q_mvar or 0.0) * q_factor
    for shunt in document.shunts:
        if shunt.in_service:
            demand[shunt.bus][2] += shunt.g_mw or 0.0
            demand[shunt.bus][3] += shunt.b_mvar or 0.0
        else:
            notes.append(f"Shunt {shunt.key} is out of service and is not written to MATPOWER.")

    bus_rows: list[list[float | int]] = []
    bus_types = {"pq": 1, "pv": 2, "ref": 3, "isolated": 4}
    for bus in document.buses:
        values = demand[bus.number]
        bus_rows.append(
            [
                bus.number,
                bus_types[bus.type] if bus.in_service else 4,
                *values,
                bus.area if bus.area is not None else 1,
                bus.v_pu if bus.v_pu is not None else 1.0,
                bus.angle_deg or 0.0,
                bus.vn_kv if bus.vn_kv is not None else 1.0,
                bus.zone if bus.zone is not None else 1,
                *voltage_limits(bus, no_limit_as_zero),
            ]
        )
    without_limits = sum(
        bus.v_min_pu is None or bus.v_max_pu is None for bus in document.buses
    )
    if without_limits and not no_limit_as_zero:
        notes.append(
            f"{without_limits} buses have no voltage limits in the case; MATPOWER cannot omit them, "
            "so 0.9 and 1.1 pu are written for Vmin and Vmax."
        )

    gen_rows: list[list[float | int]] = []
    for generator in document.generators:
        op = generator.op
        gen_rows.append(
            [
                generator.bus,
                generator.p_mw or 0.0,
                generator.q_mvar or 0.0,
                generator.q_max_mvar if generator.q_max_mvar is not None else 9999.0,
                generator.q_min_mvar if generator.q_min_mvar is not None else -9999.0,
                generator.v_set_pu if generator.v_set_pu is not None else 1.0,
                generator.mbase_mva if generator.mbase_mva is not None else base_mva,
                int(generator.in_service),
                op.p_max_mw if op is not None and op.p_max_mw is not None else 9999.0,
                op.p_min_mw if op is not None and op.p_min_mw is not None else 0.0,
                *([0.0] * 6),
                (op.ramp_up_mw_per_min or 0.0) if op is not None else 0.0,
                *([0.0] * 4),
            ]
        )
    branch_rows: list[list[float | int]] = []
    for line in document.lines:
        if line.x_pu is None:
            raise CaseDocumentError(f"line {line.key} has no reactance")
        branch_rows.append(
            [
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
        )
    for transformer in document.transformers:
        resistance, reactance, charging, ratio = _transformer_values(transformer, buses, base_mva)
        branch_rows.append(
            [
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
        )

    output = [
        f"function mpc = {_identifier(path.stem)}",
        "mpc.version = '2';",
        f"mpc.baseMVA = {_number(base_mva)};",
        *_matrix("bus", bus_rows),
        *_matrix("gen", gen_rows),
        *_matrix("branch", branch_rows),
    ]
    active = [generator for generator in document.generators if generator.in_service]
    if all(generator.op is not None and generator.op.cost is not None for generator in active):
        output.extend(
            _matrix(
                "gencost",
                gencost_rows([g.op.cost if g.op is not None else None for g in document.generators]),
            )
        )
    elif active:
        notes.append("The MATPOWER gencost table is omitted because at least one in-service generator has no cost.")

    on_bus = Counter(load.bus for load in document.loads if load.in_service)
    shared = sorted(number for number, count in on_bus.items() if count > 1)
    if shared:
        notes.append(
            "MATPOWER holds one demand per bus, so the loads of these buses are added up: "
            + ", ".join(str(number) for number in shared)
        )
    notes.append(MATPOWER_HOLDS_NO["ids"])
    if document.dynamics:
        notes.append(MATPOWER_HOLDS_NO["dynamics"])
    if document.events:
        notes.append(MATPOWER_HOLDS_NO["events"])
    if document.series is not None:
        notes.append(MATPOWER_HOLDS_NO["series"])
    path.write_text("\n".join(output) + "\n", encoding="utf-8", newline="\n")
    return notes


__all__ = ["gencost_rows", "write_matpower_document"]
