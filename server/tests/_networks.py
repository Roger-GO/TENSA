"""Networks made at random, and the equations of a case written from its document alone.

``network`` makes a meshed network with what real cases have and small examples lack: parallel
circuits, phase shifters, taps, windings and ratings that are not those of the bus or the system,
a system base other than 100 MVA, circuit ids and names that are not numbers, values left out,
elements out of service, an island with a source of its own and units that hold no voltage.

``mismatch`` says how far an answer is from solving the case. It uses nothing of any engine.
"""

from __future__ import annotations

import cmath
import math
import random
from collections.abc import Mapping
from typing import Any

import numpy as np

from tensa.engines.case_doc import CaseDocument, validate_case_document


def network(seed: int, *, costs: bool = False) -> CaseDocument:
    """One network of 6 to 14 buses, the same for the same ``seed``."""
    draw = random.Random(seed)
    count = draw.randint(6, 14)
    base = draw.choice([50.0, 100.0, 250.0])
    volts = [132.0, 132.0, *(draw.choice([132.0, 132.0, 33.0, 11.0]) for _ in range(count - 2))]
    buses: list[dict[str, Any]] = [
        {
            "key": f"bus:{10 * (i + 1)}", "number": 10 * (i + 1), "vn_kv": volts[i], "type": "pq",
            "name": draw.choice([None, f"Town {i} east", f"{i + 3}", "Mill"]),
            "area": draw.choice([None, 1, 2]), "zone": draw.choice([None, 4]),
        }
        for i in range(count)
    ]
    for bus in buses:
        if draw.random() < 0.5:
            bus["v_min_pu"], bus["v_max_pu"] = 0.92, 1.08
    buses[0] |= {"type": "ref", "angle_deg": 7.5}
    lines: list[dict[str, Any]] = []
    transformers: list[dict[str, Any]] = []
    circuits: dict[tuple[int, int], int] = {}

    def join(i: int, j: int, closed: bool = True) -> None:
        ends = 10 * (i + 1), 10 * (j + 1)
        circuit = circuits[min(ends), max(ends)] = circuits.get((min(ends), max(ends)), 0) + 1
        ckt = draw.choice([str(circuit), f"C{circuit}", f"EAST{circuit}"])
        rate = draw.choice([0.0, 1.2 * base, 3.0 * base])
        x = draw.uniform(0.02, 0.12)
        branch: dict[str, Any] = {
            "key": f"branch:{ends[0]}-{ends[1]}-{ckt}", "from": ends[0], "to": ends[1], "ckt": ckt,
            "in_service": closed, "rate_a_mva": rate,
        }
        if rate and draw.random() < 0.5:
            branch |= {"rate_b_mva": 1.2 * rate, "rate_c_mva": 1.35 * rate}
        if volts[i] == volts[j] and draw.random() < 0.75:
            branch |= {
                "r_pu": draw.choice([None, 0.15 * x]), "x_pu": x, "b_pu": draw.choice([None, 0.0, 0.05]),
            }
            if draw.random() < 0.3:
                branch |= {"angle_min_deg": -40.0, "angle_max_deg": 35.0}
            lines.append(branch)
            return
        rating = draw.choice([None, 40.0, 150.0])
        own = (rating or base) / base
        branch |= {
            "r_pu": draw.choice([None, 0.1 * x * own]), "x_pu": x * own, "rate_mva": rating,
            "b_pu": draw.choice([None, 0.0, 0.01 / own]),
            "tap": draw.choice([None, 1.0, 1.02, 0.985]), "shift_deg": draw.choice([None, 0.0, 2.0]),
        }
        if draw.random() < 0.6:
            branch["vn_from_kv"] = volts[i] * draw.choice([1.0, 1.03])
            branch["vn_to_kv"] = volts[j] * draw.choice([1.0, 0.97])
        transformers.append(branch)

    for i in range(1, count):
        join(draw.randrange(max(0, i - 3), i), i)
    for _ in range(count // 2):
        i, j = draw.sample(range(count), 2)
        join(i, j, draw.random() > 0.2)
    first = (lines + transformers)[0]
    join(first["from"] // 10 - 1, first["to"] // 10 - 1)

    loads: list[dict[str, Any]] = []
    for i in range(1, count):
        p = draw.uniform(0.02, 0.12) * base
        load = {
            "key": f"load:{10 * (i + 1)}-1", "bus": 10 * (i + 1), "id": "1", "p_mw": p,
            "q_mvar": 0.3 * p, "in_service": draw.random() > 0.1,
        }
        if draw.random() < 0.4:
            load["zip"] = {"p": [0.2, 0.3, 0.5], "q": [0.4, 0.1, 0.5]}
        loads.append(load)
    demand = sum(load["p_mw"] for load in loads if load["in_service"])

    def unit(number: int, ident: str, share: float, **more: Any) -> dict[str, Any]:
        made: dict[str, Any] = {
            "key": f"gen:{number}-{ident}", "bus": number, "id": ident, "p_mw": share * demand,
            "x_subtransient_pu": 0.2, **more,
        }
        if costs:
            curve = [draw.choice([0.0, 0.02]), draw.uniform(10.0, 40.0), 5.0]
            made["op"] = {
                "p_min_mw": 0.0, "p_max_mw": 3.0 * share * demand,
                "cost": {"kind": "polynomial", "coefficients": curve},
            }
        return made

    limits = {"q_min_mvar": -base, "q_max_mvar": base}
    units = [unit(10, "1", 0.5, v_set_pu=1.02, mbase_mva=1.5 * base, **limits)]
    for bus in buses[2:]:
        if draw.random() < 0.3:
            bus["type"], held = "pv", 1.0 + draw.uniform(-0.01, 0.03)
            for circuit in range(draw.choice([1, 2])):
                units.append(
                    unit(bus["number"], str(circuit + 1), 0.1, v_set_pu=held, q_mvar=0.0,
                         mbase_mva=draw.choice([None, 0.6 * base]), r_source_pu=0.003, **limits)
                )
    # One that holds nothing on a bus of its own, and one beside a unit that holds the bus.
    units.append(unit(20, "PV", 0.05, q_mvar=0.03 * base))
    units.append(unit(10, "WIND1", 0.02, q_mvar=0.01 * base))
    shunts = [
        {
            "key": f"shunt:{bus['number']}-1", "bus": bus["number"], "id": "1",
            "b_mvar": draw.uniform(-0.05, 0.1) * base, "g_mw": draw.choice([None, 0.01 * base]),
            "in_service": draw.random() > 0.2,
        }
        for bus in buses if draw.random() < 0.3
    ]
    apart, far, off = (10 * (count + k) for k in (1, 2, 3))
    buses += [
        {"key": f"bus:{apart}", "number": apart, "vn_kv": 33.0, "type": "ref", "angle_deg": 3.0},
        {"key": f"bus:{far}", "number": far, "vn_kv": 33.0, "type": "pq", "name": "Isle"},
        {"key": f"bus:{off}", "number": off, "vn_kv": 132.0, "type": "pq", "in_service": False},
    ]
    for one, other in ((apart, far), (10, off)):
        lines.append({
            "key": f"branch:{one}-{other}-1", "from": one, "to": other, "ckt": "1", "x_pu": 0.05,
            "b_pu": 0.03, "rate_a_mva": 0.0,
        })
    units.append(unit(apart, "1", 0.02, v_set_pu=1.01, **limits))
    loads.append({"key": f"load:{far}-1", "bus": far, "id": "1", "p_mw": 2.0, "q_mvar": 0.5})
    return validate_case_document({
        "name": f"network {seed}", "base_mva": base, "freq_hz": 50.0, "buses": buses, "lines": lines,
        "transformers": transformers, "generators": units, "loads": loads, "shunts": shunts,
    })


def admittance(document: CaseDocument, *, shunts: bool = True) -> np.ndarray[Any, Any]:
    """The admittance matrix of a case in per unit of the system base, in the order of its buses.

    A branch is a pi with the ratio at its first end. What a transformer states is on its own
    rating and the rated voltage of its first winding.
    """
    base = document.base_mva or 100.0
    place = {bus.number: i for i, bus in enumerate(document.buses)}
    volts = {bus.number: bus.vn_kv for bus in document.buses}
    live = {bus.number for bus in document.buses if bus.in_service and bus.type != "isolated"}
    matrix = np.zeros((len(place), len(place)), complex)

    def pi(record: Any, z: complex, b: float, g: float, ratio: complex, own: float) -> None:
        if not record.in_service or not {record.from_bus, record.to_bus} <= live:
            return
        i, j = place[record.from_bus], place[record.to_bus]
        more = record.more
        first = complex(more.get("g1", 0.0), more.get("b1", 0.0)) * own + complex(g, b) / 2.0
        second = complex(more.get("g2", 0.0), more.get("b2", 0.0)) * own + complex(g, b) / 2.0
        matrix[i, i] += (1.0 / z + first) / abs(ratio) ** 2
        matrix[j, j] += 1.0 / z + second
        matrix[i, j] -= 1.0 / (z * ratio.conjugate())
        matrix[j, i] -= 1.0 / (z * ratio)

    for line in document.lines:
        assert line.x_pu is not None
        conductance = float(line.more.get("g", 0.0))  # type: ignore[arg-type]
        pi(line, complex(line.r_pu or 0.0, line.x_pu), line.b_pu or 0.0, conductance, 1.0 + 0j, 1.0)
    for item in document.transformers:
        assert item.x_pu is not None
        first = volts[item.from_bus] or item.vn_from_kv or 1.0
        second = volts[item.to_bus] or item.vn_to_kv or 1.0
        vf, vt = (item.vn_from_kv or first) / first, (item.vn_to_kv or second) / second
        scale = base / (item.rate_mva or base) * vf**2
        ratio = cmath.rect((item.tap or 1.0) * vf / vt, math.radians(item.shift_deg or 0.0))
        conductance = float(item.more.get("g", 0.0))  # type: ignore[arg-type]
        pi(
            item, complex(item.r_pu or 0.0, item.x_pu) * scale, (item.b_pu or 0.0) / scale,
            conductance / scale, ratio, 1.0 / scale,
        )
    for shunt in document.shunts if shunts else []:
        if shunt.in_service and shunt.bus in live:
            i = place[shunt.bus]
            matrix[i, i] += complex(shunt.g_mw or 0.0, shunt.b_mvar or 0.0) / base
    return matrix


def mismatch(document: CaseDocument, answer: Mapping[str, Any], holding: set[str]) -> float:
    """The largest MVA by which a power flow ``answer`` misses the balance of a bus.

    ``holding`` are the keys of the units that hold a voltage. The rest give their stated
    power, so nothing is free at a bus without a unit that holds it.
    """
    base = document.base_mva or 100.0
    voltage = np.array([
        # A bus that is off is not in the answer.
        cmath.rect(answer["bus_voltages"].get(bus.key, 0.0), answer["bus_angles"].get(bus.key, 0.0))
        for bus in document.buses
    ])
    flow = voltage * np.conj(admittance(document) @ voltage) * base
    worst = 0.0
    for i, bus in enumerate(document.buses):
        if not bus.in_service:
            continue
        drawn = 0j
        for load in document.loads:
            if load.bus == bus.number and load.in_service:
                v = abs(voltage[i])
                parts = ([0.0, 0.0, 1.0],) * 2 if load.zip is None else (load.zip.p, load.zip.q)
                p, q = (z[0] * v**2 + z[1] * v + z[2] for z in parts)
                drawn += complex((load.p_mw or 0.0) * p, (load.q_mvar or 0.0) * q)
        units = [u for u in document.generators if u.bus == bus.number and u.in_service]
        given = sum((complex(u.p_mw or 0.0, u.q_mvar or 0.0) for u in units), 0j)
        left = flow[i] + drawn - given
        if bus.type != "ref":
            worst = max(worst, abs(left.real))
        if not any(unit.key in holding for unit in units):
            worst = max(worst, abs(left.imag))
    return worst


__all__ = ["admittance", "mismatch", "network"]
