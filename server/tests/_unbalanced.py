"""An independent calculation of an unbalanced fault, for the tests of the engines that have it.

The three sequence admittance matrices are built here from a case document in plain numpy,
and the fault is put on them as constraints on the phase currents and voltages, without the
usual formulas of the sequence networks. Nothing of an engine is used.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

SEQUENCE = {
    "line_r0_r1": 2.0,
    "line_x0_x1": 3.0,
    "line_b0_b1": 0.5,
    "transformer_connection": "Dyn",
    "transformer_x0_x1": 0.8,
    "machine_x2_x1": 1.25,
    "machine_x0_x1": 0.4,
}


def _machine(unit: dict[str, Any], ratio: float, base: float, factor: float) -> complex:
    z = complex(unit.get("r_source_pu") or 0.0, unit["x_subtransient_pu"] * ratio)
    return unit["mbase_mva"] / base / (z * factor)


def sequence_matrices(
    document: dict[str, Any],
    options: dict[str, Any],
    *,
    charging: bool = True,
    extra: dict[int, complex] | None = None,
    line_r: float = 1.0,
    kt: Any = lambda x: 1.0,
    kg: Any = lambda unit: 1.0,
    machines: bool = True,
) -> tuple[dict[int, int], list[np.ndarray]]:
    """Positive, negative and zero sequence, per unit on the system base.

    ``extra`` is an admittance at a bus in the positive and the negative sequence. ``kt``
    and ``kg`` are the corrections of a transformer of reactance x and of a unit. Without
    ``machines`` the positive sequence has none.
    """
    base = document["base_mva"]
    place = {bus["number"]: i for i, bus in enumerate(document["buses"])}
    size = len(place)
    y1, y2, y0 = (np.zeros((size, size), dtype=complex) for _ in range(3))
    for line in document["lines"]:
        if not line.get("in_service", True):
            continue
        i, j = place[line["from"]], place[line["to"]]
        r, x, b = line["r_pu"] * line_r, line["x_pu"], line.get("b_pu") or 0.0
        zero = complex(r * options["line_r0_r1"], x * options["line_x0_x1"])
        own = 1j * b / 2.0 if charging else 0.0
        for matrix, series, shunt in (
            (y1, 1.0 / complex(r, x), own),
            (y2, 1.0 / complex(r, x), own),
            (y0, 1.0 / zero, 1j * b * options["line_b0_b1"] / 2.0),
        ):
            matrix[i, i] += series + shunt
            matrix[j, j] += series + shunt
            matrix[i, j] -= series
            matrix[j, i] -= series
    for unit in document.get("transformers", []):
        if not unit.get("in_service", True):
            continue
        i, j = place[unit["from"]], place[unit["to"]]
        scale = base / unit["rate_mva"]
        series = 1.0 / (complex(unit["r_pu"], unit["x_pu"]) * scale * kt(unit["x_pu"]))
        tap = unit.get("tap") or 1.0
        # The charging of a transformer is no path to earth for the zero sequence.
        own = 1j * (unit.get("b_pu") or 0.0) / scale / 2.0 if charging else 0.0
        # A phase shift turns the negative sequence the other way, and the zero one not at all.
        turn = np.exp(1j * math.radians(unit.get("shift_deg") or 0.0))
        for matrix, ratio in ((y1, tap * turn), (y2, tap * np.conj(turn))):
            matrix[i, i] += (series + own) / tap**2
            matrix[j, j] += series + own
            matrix[i, j] -= series / np.conj(ratio)
            matrix[j, i] -= series / ratio
        series /= options["transformer_x0_x1"]
        connection = options["transformer_connection"]
        if connection in ("YNyn", "YNd"):
            y0[i, i] += series / tap**2
        if connection in ("YNyn", "Dyn"):
            y0[j, j] += series
        if connection == "YNyn":
            y0[i, j] -= series / tap
            y0[j, i] -= series / tap
    for unit in document["generators"]:
        if unit.get("in_service", True):
            i = place[unit["bus"]]
            y1[i, i] += _machine(unit, 1.0, base, kg(unit)) if machines else 0.0
            y2[i, i] += _machine(unit, options["machine_x2_x1"], base, kg(unit))
            y0[i, i] += _machine(unit, options["machine_x0_x1"], base, kg(unit))
    for bus, admittance in (extra or {}).items():
        y1[place[bus], place[bus]] += admittance
        y2[place[bus], place[bus]] += admittance
    return place, [y1, y2, y0]


def fault_ka(
    document: dict[str, Any],
    matrices: tuple[dict[int, int], list[np.ndarray]],
    fault: str,
    bus: int,
    voltage: float,
    z_fault: complex = 0j,
) -> float:
    """The larger current of the faulted phases at ``bus``, in kA.

    The unknowns are the three phase currents out of the network and the three phase
    voltages. Three equations say what the network does and three what the fault does.
    """
    place, networks = matrices
    z1, z2, z0 = (np.linalg.inv(matrix)[place[bus], place[bus]] for matrix in networks)
    a = np.exp(2j * np.pi / 3.0)
    to_phases = np.array([[1, 1, 1], [1, a * a, a], [1, a, a * a]])
    z_phases = to_phases @ np.diag([z0, z1, z2]) @ np.linalg.inv(to_phases)
    source = to_phases @ np.array([0.0, voltage, 0.0])
    # v = source - z i, then the fault: rows in (i_a, i_b, i_c, v_a, v_b, v_c).
    left = np.zeros((6, 6), dtype=complex)
    right = np.zeros(6, dtype=complex)
    left[:3, :3], left[:3, 3:], right[:3] = z_phases, np.eye(3), source
    if fault == "line_to_ground":
        left[3, 1] = left[4, 2] = 1.0
        left[5, 3], left[5, 0] = 1.0, -z_fault
    elif fault == "line_to_line":
        left[3, 0] = 1.0
        left[4, 1] = left[4, 2] = 1.0
        left[5, 4], left[5, 5], left[5, 1] = 1.0, -1.0, -z_fault
    else:
        left[3, 0] = 1.0
        left[4, 4], left[4, 1] = 1.0, -z_fault
        left[5, 5], left[5, 2] = 1.0, -z_fault
    currents = np.linalg.solve(left, right)[:3]
    kv = next(item["vn_kv"] for item in document["buses"] if item["number"] == bus)
    return float(np.max(np.abs(currents))) * document["base_mva"] / (math.sqrt(3.0) * kv)


def phase_voltages(
    document: dict[str, Any],
    options: dict[str, Any],
    shares: dict[str, tuple[float, float, float]],
) -> dict[int, np.ndarray]:
    """The voltages of the three phases at each bus, by repeated substitution.

    Every load draws its power on each phase whatever the voltage. A machine puts out its
    total power, of which its negative and zero-sequence impedances take a part, and the
    reference bus holds its positive-sequence voltage; so does a ``pv`` bus, whose reactive
    power is found by the secant rule. One machine at most stands on a bus that is not the
    reference.
    """
    base = document["base_mva"]
    place, (y1, y2, y0) = sequence_matrices(document, options, machines=False)
    a = np.exp(2j * np.pi / 3.0)
    to_phases = np.array([[1, 1, 1], [1, a * a, a], [1, a, a * a]])
    size = len(place)
    reference = next(b for b in document["buses"] if b["type"] == "ref")
    ref = place[reference["number"]]
    rest = [i for i in range(size) if i != ref]
    power = np.zeros((size, 3), dtype=complex)
    for load in document["loads"]:
        if load.get("in_service", True):
            part = np.array(shares.get(load["key"], (1 / 3, 1 / 3, 1 / 3)))
            power[place[load["bus"]]] += 3.0 * part * complex(load["p_mw"], load["q_mvar"]) / base
    units = {
        place[u["bus"]]: u
        for u in document["generators"]
        if u.get("in_service", True) and place[u["bus"]] != ref
    }
    held = {
        place[b["number"]]: b["v_pu"]
        for b in document["buses"]
        if b["type"] == "pv" and place[b["number"]] in units
    }

    def solve(reactive: dict[int, float]) -> np.ndarray:
        sequence = np.zeros((3, size), dtype=complex)
        sequence[1] = reference["v_pu"]
        for _ in range(400):
            phases = (to_phases @ sequence).T
            drawn = np.linalg.inv(to_phases) @ np.conj(power / phases).T
            into = -drawn
            for i, unit in units.items():
                taken = sum(
                    abs(sequence[k, i]) ** 2 * np.conj(_machine(unit, options[ratio], base, 1.0))
                    for k, ratio in ((0, "machine_x0_x1"), (2, "machine_x2_x1"))
                )
                given = complex(unit["p_mw"], reactive.get(i, unit["q_mvar"])) / base
                into[1, i] += np.conj((given + taken) / sequence[1, i])
            sequence[0] = np.linalg.solve(y0, into[0])
            sequence[2] = np.linalg.solve(y2, into[2])
            sequence[1, rest] = np.linalg.solve(
                y1[np.ix_(rest, rest)], into[1, rest] - y1[rest, ref] * reference["v_pu"]
            )
        return sequence

    reactive = dict.fromkeys(held, 0.0)
    if held:
        (i, target), = held.items()
        old, reactive[i] = 0.0, 5.0
        error = abs(solve({i: old})[1, i]) - target
        for _ in range(12):
            now = abs(solve(reactive)[1, i]) - target
            if abs(now) < 1e-13 or now == error:
                break
            step = now * (reactive[i] - old) / (now - error)
            old, error = reactive[i], now
            reactive[i] -= step
    solved = (to_phases @ solve(reactive)).T
    return {number: solved[i] for number, i in place.items()}


def fault_document() -> dict[str, Any]:
    """Two voltage levels, a tap, two unlike units on one bus, one more unit elsewhere, a
    line and a unit out of service, bus numbers with gaps, and neither load nor shunt."""

    def unit(bus: int, name: str, **values: Any) -> dict[str, Any]:
        return {
            "key": f"gen:{bus}-{name}", "bus": bus, "id": name, "q_mvar": 0.0, "v_set_pu": 1.0,
            **values,
        }

    return {
        "tensa_case": 1,
        "name": "faults",
        "base_mva": 100.0,
        "freq_hz": 60.0,
        "buses": [
            {"key": "bus:10", "number": 10, "vn_kv": 20.0, "type": "ref", "v_pu": 1.03},
            {"key": "bus:25", "number": 25, "vn_kv": 110.0, "type": "pq"},
            {"key": "bus:31", "number": 31, "vn_kv": 110.0, "type": "pq"},
            {"key": "bus:7", "number": 7, "vn_kv": 110.0, "type": "pv", "v_pu": 1.01},
        ],
        "lines": [
            {"key": "branch:25-31-1", "from": 25, "to": 31, "ckt": "1", "r_pu": 0.02,
             "x_pu": 0.1, "b_pu": 0.04},
            {"key": "branch:25-31-2", "from": 25, "to": 31, "ckt": "2", "r_pu": 0.03,
             "x_pu": 0.16, "b_pu": 0.02},
            {"key": "branch:31-7-1", "from": 31, "to": 7, "ckt": "1", "r_pu": 0.01,
             "x_pu": 0.08, "b_pu": 0.03},
            {"key": "branch:25-7-1", "from": 25, "to": 7, "ckt": "1", "r_pu": 0.01,
             "x_pu": 0.05, "b_pu": 0.0, "in_service": False},
        ],
        "transformers": [
            {"key": "branch:10-25-1", "from": 10, "to": 25, "ckt": "1", "r_pu": 0.004,
             "x_pu": 0.12, "rate_mva": 150.0, "vn_from_kv": 20.0, "vn_to_kv": 110.0, "tap": 1.05},
        ],
        "generators": [
            unit(10, "1", p_mw=0.0, mbase_mva=120.0, r_source_pu=0.003, x_subtransient_pu=0.2,
                 v_set_pu=1.03, op={"p_max_mw": 102.0}),
            unit(10, "2", p_mw=0.0, mbase_mva=60.0, r_source_pu=0.0, x_subtransient_pu=0.3,
                 v_set_pu=1.03, op={"p_max_mw": 36.0}),
            unit(7, "1", p_mw=-40.0, mbase_mva=80.0, r_source_pu=0.01, x_subtransient_pu=0.25,
                 v_set_pu=1.01, op={"p_max_mw": 72.0}),
            unit(31, "1", p_mw=20.0, mbase_mva=80.0, r_source_pu=0.0, x_subtransient_pu=0.25,
                 in_service=False, op={"p_max_mw": 72.0}),
        ],
    }
