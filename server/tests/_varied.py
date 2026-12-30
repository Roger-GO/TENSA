"""Networks made at random with what a plain case does not have, and a check of a solution that
uses no engine: the power balance worked out from the case document alone."""

from __future__ import annotations

import cmath
import math
import random
from collections.abc import Mapping
from typing import Any

from tensa.engines.case_doc import CaseDocument, validate_case_document

#: Names a file format can trip over: quotes, separators, a comment mark, letters beyond ASCII.
_NAMES = ("North 'A'", "Süd, 2", "a/b", "Río % 7", "0 / END", "x" * 40, "=1+1", "Tie; two")


def _maybe(rng: random.Random, value: Any, chance: float = 0.7) -> Any:
    return value if rng.random() < chance else None


def _split(rng: random.Random) -> dict[str, list[float]]:
    def parts() -> list[float]:
        z, i = rng.choice((0.0, 0.2, 0.35)), rng.choice((0.0, 0.25, 0.4))
        return [z, i, 1.0 - z - i]

    return {"p": parts(), "q": parts()}


def varied_document(seed: int) -> CaseDocument:
    """A network of 8 to 20 buses on three voltage levels, lightly loaded so that it has a
    solution: parallel circuits with text ids, phase shifters, transformers on ratings and rated
    voltages of their own, charging and conductance, unequal ends, loads that depend on the
    voltage beside loads that do not, units that hold no voltage, elements out of service, a
    base that is not 100 MVA, limits that are zero, given or not there, and values left out."""
    rng = random.Random(seed)
    base = rng.choice((50.0, 37.5, 100.0, 250.0))
    levels = (110.0, 20.0, 10.5)
    count = rng.randint(8, 20)
    numbers = rng.sample(range(1, 5000), count)
    level = [levels[min(2, 3 * place // count)] for place in range(count)]
    kinds = ["ref"] + [rng.choice(("pq", "pq", "pv")) for _ in range(count - 1)]
    buses: list[dict[str, Any]] = [
        {
            "key": f"bus:{number}",
            "number": number,
            "name": _maybe(rng, f"{rng.choice(_NAMES)} {place}"),
            "vn_kv": level[place],
            "type": kinds[place],
            "v_pu": _maybe(rng, rng.uniform(0.97, 1.03)),
            "angle_deg": 7.5 if place == 0 else _maybe(rng, rng.uniform(-5.0, 5.0)),
            "v_max_pu": _maybe(rng, 1.08),
            "v_min_pu": _maybe(rng, 0.93),
            "area": _maybe(rng, rng.randint(1, 3)),
            "zone": _maybe(rng, rng.randint(1, 4)),
        }
        for place, number in enumerate(numbers)
    ]
    lines: list[dict[str, Any]] = []
    transformers: list[dict[str, Any]] = []
    circuits: dict[frozenset[int], int] = {}

    def add(first: int, second: int, in_service: bool = True) -> None:
        if rng.random() < 0.5:
            first, second = second, first
        ends = frozenset((first, second))
        circuits[ends] = circuits.get(ends, 0) + 1
        ckt = (str(circuits[ends]), f"{chr(64 + circuits[ends])}{circuits[ends]}")[rng.random() < 0.4]
        one, two = numbers[first], numbers[second]
        size = rng.uniform(0.02, 0.09)
        common: dict[str, Any] = {
            "key": f"branch:{one}-{two}-{ckt}",
            "from": one,
            "to": two,
            "ckt": ckt,
            "name": _maybe(rng, rng.choice(_NAMES), 0.4),
            "rate_a_mva": rng.choice((None, 0.0, 80.0, 123.4)),
            "rate_b_mva": _maybe(rng, 130.0, 0.3),
            "angle_max_deg": _maybe(rng, 35.0, 0.2),
            "in_service": in_service,
            "more": {},
        }
        ends_to_earth = {
            name: value
            for name, value in (("g", 0.004), ("g1", 0.002), ("g2", 0.003), ("b1", 0.01), ("b2", 0.006))
            if rng.random() < 0.2
        }
        if level[first] == level[second] and rng.random() < 0.75:
            lines.append(
                common
                | {
                    "r_pu": _maybe(rng, size * rng.uniform(0.1, 0.6), 0.9),
                    "x_pu": size,
                    "b_pu": _maybe(rng, rng.uniform(0.0, 0.06)),
                    "more": ends_to_earth,
                }
            )
            return
        rate = _maybe(rng, rng.uniform(0.3, 2.0) * base)
        transformers.append(
            common
            | {
                "r_pu": _maybe(rng, size * rng.uniform(0.0, 0.2)),
                "x_pu": size * (rate or base) / base,
                "b_pu": _maybe(rng, rng.uniform(-0.02, 0.03), 0.4),
                "rate_mva": rate,
                "vn_from_kv": _maybe(rng, level[first] * rng.choice((1.0, 1.04, 0.97))),
                "vn_to_kv": _maybe(rng, level[second] * rng.choice((1.0, 1.05))),
                "tap": _maybe(rng, rng.uniform(0.96, 1.04)),
                "shift_deg": rng.choice((None, 0.0, 0.0, 4.0, -2.5)),
                "more": ends_to_earth,
            }
        )

    for place in range(1, count):
        add(rng.randrange(max(0, place - 4), place), place)
    for _ in range(count // 2):
        first, second = rng.sample(range(count), 2)
        add(first, second, rng.random() < 0.8)
    first, second = lines[0]["from"], lines[0]["to"]
    add(numbers.index(first), numbers.index(second))  # a circuit beside another at the least

    generators: list[dict[str, Any]] = []
    for place, number in enumerate(numbers):
        held = kinds[place] in ("ref", "pv")
        units = rng.choice((1, 1, 2)) if held else rng.choice((0, 0, 0, 1))
        voltage = round(rng.uniform(0.99, 1.03), 4)
        for unit in range(1, units + 1):
            limits: dict[str, Any] = {
                "p_min_mw": _maybe(rng, 0.0),
                "p_max_mw": _maybe(rng, 0.4 * base),
                "ramp_up_mw_per_min": _maybe(rng, 3.0, 0.3),
                "min_up_h": _maybe(rng, 4.0, 0.2),
                "cost": rng.choice(
                    (
                        None,
                        {"kind": "polynomial", "coefficients": [0.02, 12.5, 40.0]},
                        {"kind": "polynomial", "coefficients": [18.0, 0.0], "startup_usd": 90.0},
                        {"kind": "piecewise", "points": [[0.0, 10.0], [20.0, 250.0], [60.0, 900.0]]},
                    )
                ),
            }
            limits = {name: value for name, value in limits.items() if value is not None}
            generators.append(
                {
                    "key": f"gen:{number}-{unit}",
                    "bus": number,
                    "id": str(unit),
                    "name": _maybe(rng, rng.choice(_NAMES), 0.4),
                    "p_mw": _maybe(rng, rng.uniform(0.0, 0.15) * base, 0.9),
                    "q_mvar": _maybe(rng, rng.uniform(-0.03, 0.05) * base),
                    "v_set_pu": voltage if held else None,
                    "q_min_mvar": _maybe(rng, -0.5 * base),
                    "q_max_mvar": _maybe(rng, 0.5 * base),
                    "mbase_mva": _maybe(rng, rng.uniform(0.2, 1.2) * base),
                    "r_source_pu": _maybe(rng, 0.004),
                    "x_source_pu": _maybe(rng, 0.21),
                    "x_subtransient_pu": _maybe(rng, 0.18, 0.5),
                    "op": limits or None,
                    "in_service": unit == 1 or rng.random() < 0.6,
                }
            )
    loads: list[dict[str, Any]] = []
    shunts: list[dict[str, Any]] = []
    for number in numbers:
        for ident in ("1", "B2")[: rng.choice((0, 1, 1, 2))]:
            loads.append(
                {
                    "key": f"load:{number}-{ident}",
                    "bus": number,
                    "id": ident,
                    "name": _maybe(rng, rng.choice(_NAMES), 0.3),
                    "p_mw": _maybe(rng, rng.uniform(0.02, 0.12) * base, 0.95),
                    "q_mvar": _maybe(rng, rng.uniform(-0.01, 0.05) * base, 0.9),
                    "zip": _maybe(rng, _split(rng), 0.4),
                    "in_service": rng.random() < 0.85,
                }
            )
        if rng.random() < 0.3:
            shunts.append(
                {
                    "key": f"shunt:{number}-1",
                    "bus": number,
                    "id": "1",
                    "g_mw": _maybe(rng, 0.004 * base, 0.5),
                    "b_mvar": rng.uniform(-0.03, 0.06) * base,
                    "in_service": rng.random() < 0.8,
                }
            )
    return validate_case_document(
        {
            "tensa_case": 1,
            "name": f"varied {seed}",
            "base_mva": base,
            "freq_hz": rng.choice((50.0, 60.0)),
            "buses": buses,
            "lines": lines,
            "transformers": transformers,
            "generators": generators,
            "loads": loads,
            "shunts": shunts,
        }
    )


def _on_system_base(document: CaseDocument, branch: Any) -> tuple[float, float]:
    """What takes the impedance of a branch to the system base, and its ratio."""
    vn = {bus.number: bus.vn_kv for bus in document.buses}
    base = float(document.base_mva or 0.0)
    if not hasattr(branch, "tap"):
        own = float(branch.more.get("Sn", base)), float(branch.more.get("Vn1", vn[branch.from_bus] or 1.0))
        return base / own[0] * (own[1] / (vn[branch.from_bus] or own[1])) ** 2, 1.0
    start, end = vn[branch.from_bus], vn[branch.to_bus]
    step_from = (branch.vn_from_kv or start) / start if start else 1.0
    step_to = (branch.vn_to_kv or end) / end if end else 1.0
    tap = 1.0 if branch.tap is None else branch.tap
    return base / (branch.rate_mva or base) * step_from**2, tap * step_from / step_to


def branch_ends(document: CaseDocument, branch: Any) -> tuple[complex, complex, complex, complex]:
    """The two-port admittances of a branch per unit on the system base: a ratio on the first
    bus, then ``r + jx`` between two shunts, each with half of the charging and what the branch
    has at that end alone."""
    scale, ratio = _on_system_base(document, branch)
    # A line has its impedance on the system base already; only what ``more`` holds is not.
    series = complex(branch.r_pu or 0.0, branch.x_pu) * (scale if hasattr(branch, "tap") else 1.0)
    charging = (branch.b_pu or 0.0) / (scale if hasattr(branch, "tap") else 1.0)
    more = {name: float(branch.more.get(name, 0.0)) / scale for name in ("g", "g1", "g2", "b1", "b2", "b")}
    y = 1.0 / series
    at_from = complex(more["g"] / 2.0 + more["g1"], charging / 2.0 + more["b1"])
    at_to = complex(more["g"] / 2.0 + more["g2"], charging / 2.0 + more["b2"])
    turned = ratio * cmath.exp(1j * math.radians(getattr(branch, "shift_deg", 0.0) or 0.0))
    return (y + at_from) / ratio**2, -y / turned.conjugate(), -y / turned, y + at_to


def left_over(document: CaseDocument, voltages: Mapping[int, complex]) -> float:
    """The largest error of ``voltages`` as a power flow of ``document``, in per unit: the power
    left over at a bus, the voltage a unit holds and the angle of a reference."""
    base = float(document.base_mva or 0.0)
    live = {bus.number: bus for bus in document.buses if bus.in_service and bus.type != "isolated"}
    drawn = dict.fromkeys(live, 0j)
    for branch in (*document.lines, *document.transformers):
        if not branch.in_service or branch.from_bus not in live or branch.to_bus not in live:
            continue
        ff, ft, tf, tt = branch_ends(document, branch)
        start, end = voltages[branch.from_bus], voltages[branch.to_bus]
        drawn[branch.from_bus] += start * (ff * start + ft * end).conjugate()
        drawn[branch.to_bus] += end * (tf * start + tt * end).conjugate()
    for shunt in document.shunts:
        if shunt.in_service and shunt.bus in live:
            size = abs(voltages[shunt.bus]) ** 2 / base
            drawn[shunt.bus] += complex(shunt.g_mw or 0.0, -(shunt.b_mvar or 0.0)) * size
    for load in document.loads:
        if load.in_service and load.bus in live:
            v = abs(voltages[load.bus])
            p, q = (load.zip.p, load.zip.q) if load.zip else ([0.0, 0.0, 1.0], [0.0, 0.0, 1.0])
            drawn[load.bus] += complex(
                (load.p_mw or 0.0) * (p[0] * v * v + p[1] * v + p[2]),
                (load.q_mvar or 0.0) * (q[0] * v * v + q[1] * v + q[2]),
            ) / base
    worst = 0.0
    units: dict[int, list[Any]] = {}
    for unit in document.generators:
        if unit.in_service and unit.bus in live:
            units.setdefault(unit.bus, []).append(unit)
            drawn[unit.bus] -= complex(unit.p_mw or 0.0, unit.q_mvar or 0.0) / base
    for number, bus in live.items():
        there = units.get(number, [])
        holds = bool(there) and bus.type in ("pv", "ref")
        errors = [] if holds and bus.type == "ref" else [drawn[number].real]
        if holds:
            errors.append(abs(voltages[number]) - (1.0 if there[0].v_set_pu is None else there[0].v_set_pu))
        else:
            errors.append(drawn[number].imag)
        if holds and bus.type == "ref":
            angle = there[0].angle_set_deg
            angle = (bus.angle_deg or 0.0) if angle is None else angle
            errors.append(cmath.phase(voltages[number] * cmath.exp(-1j * math.radians(angle))))
        worst = max(worst, *map(abs, errors))
    return worst


def solved(net: Any) -> dict[int, complex]:
    """The voltages of a pandapower network by bus number, from pandapower's own power flow."""
    import pandapower as pp

    pp.runpp(net, calculate_voltage_angles=True, tolerance_mva=1e-11, numba=False)
    found = net.res_bus
    return {
        int(number): cmath.rect(found.vm_pu[number], math.radians(found.va_degree[number]))
        for number in found.index
    }
