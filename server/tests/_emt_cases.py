"""Cases for the tests of VeraGrid's electromagnetic studies, and their networks as matrices."""

from __future__ import annotations

import cmath
import math
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np

SEQUENCE = {
    "line_r0_r1": 3.0,
    "line_x0_x1": 3.0,
    "line_b0_b1": 0.5,
    "transformer_connection": "YNyn",
    "transformer_x0_x1": 0.9,
    "machine_x2_x1": 1.0,
    "machine_x0_x1": 0.5,
}


def bus(number: int, kv: float, kind: str = "pq", v: float = 1.0, **more: Any) -> dict[str, Any]:
    return {"key": f"bus:{number}", "number": number, "vn_kv": kv, "type": kind, "v_pu": v,
            "angle_deg": 0.0, **more}


def line(a: int, b: int, r: float, x: float, charging: float = 0.0, ckt: str = "1",
         **more: Any) -> dict[str, Any]:
    return {"key": f"branch:{a}-{b}-{ckt}", "from": a, "to": b, "ckt": ckt, "r_pu": r, "x_pu": x,
            "b_pu": charging, "rate_a_mva": 0.0, **more}


def transformer(a: int, b: int, kv_a: float, kv_b: float, r: float, x: float, ckt: str = "1",
                **more: Any) -> dict[str, Any]:
    return {"key": f"branch:{a}-{b}-{ckt}", "from": a, "to": b, "ckt": ckt, "r_pu": r, "x_pu": x,
            "b_pu": 0.0, "rate_mva": 80.0, "vn_from_kv": kv_a, "vn_to_kv": kv_b, "tap": 1.0,
            "shift_deg": 0.0, "rate_a_mva": 0.0, **more}


def unit(at: int, ident: str, p: float, r: float, x: float | None, v: float = 1.0,
         mbase: float = 100.0, **more: Any) -> dict[str, Any]:
    return {"key": f"gen:{at}-{ident}", "bus": at, "id": ident, "p_mw": p, "q_mvar": 0.0,
            "v_set_pu": v, "q_min_mvar": -300.0, "q_max_mvar": 300.0, "mbase_mva": mbase,
            "r_source_pu": r, "x_subtransient_pu": x, **more}


def load(at: int, ident: str, p: float, q: float, **more: Any) -> dict[str, Any]:
    return {"key": f"load:{at}-{ident}", "bus": at, "id": ident, "p_mw": p, "q_mvar": q, **more}


def shunt(at: int, ident: str, g: float, b: float, **more: Any) -> dict[str, Any]:
    return {"key": f"shunt:{at}-{ident}", "bus": at, "id": ident, "g_mw": g, "b_mvar": b, **more}


def exchange(folder: Path, freq_hz: float = 60.0, **lists: Any) -> dict[str, Any]:
    """The exchange of a case made of the records above, on 100 MVA."""
    from tensa.engines.case_doc import validate_case_document
    from tensa.engines.doc_raw import write_raw_document

    folder.mkdir(parents=True, exist_ok=True)
    document = validate_case_document(
        {"name": "case", "base_mva": 100.0, "freq_hz": freq_hz, **lists}
    )
    write_raw_document(document, folder / "case.raw")
    return {
        "document": document.model_dump(mode="json", by_alias=True),
        "raw": str(folder / "case.raw"), "dyr": None, "matpower": None, "native": None,
        "fingerprint": "test", "notes": [],
    }


def varied(folder: Path) -> dict[str, Any]:
    """Six buses at four voltages with one of everything a case may hold, and a dead island.

    Several units on a bus, on their own bases; parallel lines and transformers; windings off
    the nominal voltage of their buses, a tap, a phase shift, a transformer with charging;
    a reactor, a capacitor, a load that is capacitive and one that feeds power; and an
    element of each sort out of service.
    """
    out = {"in_service": False}
    return exchange(
        folder,
        freq_hz=50.0,
        buses=[
            bus(1, 20.0, "ref", 1.03), bus(2, 230.0), bus(3, 230.0), bus(4, 110.0),
            bus(5, 110.0), bus(6, 13.8, "pv", 1.02), bus(7, 110.0), bus(8, 110.0),
            bus(9, 110.0, "isolated", **out),
        ],
        lines=[
            line(2, 3, 0.01, 0.1, 0.05), line(2, 3, 0.01, 0.12, 0.05, "2"),
            line(4, 5, 0.01, 0.1, 0.05), line(5, 4, 0.01, 0.1, 0.05, "2", **out),
            line(7, 8, 0.01, 0.1, 0.05), line(5, 7, 0.01, 0.1, 0.05, **out),
        ],
        transformers=[
            transformer(1, 2, 20.0, 225.0, 0.005, 0.12, tap=1.02),
            transformer(3, 4, 230.0, 115.0, 0.005, 0.12, shift_deg=8.0, b_pu=0.3),
            transformer(2, 5, 235.0, 110.0, 0.005, 0.12, tap=0.98, rate_mva=120.0),
            transformer(2, 5, 230.0, 110.0, 0.005, 0.12, "2", **out),
            transformer(5, 6, 110.0, 13.8, 0.0, 0.12, rate_mva=60.0),
        ],
        generators=[
            unit(1, "1", 60.0, 0.003, 0.2, 1.03, 90.0), unit(1, "2", 20.0, 0.003, 0.2, 1.03, 40.0),
            unit(6, "1", 30.0, 0.003, 0.2, 1.02, 90.0), unit(6, "2", 10.0, 0.0, 0.2, 1.02, 20.0),
            unit(6, "3", 10.0, 0.003, 0.2, 1.02, **out),
        ],
        loads=[
            load(3, "1", 40.0, 15.0), load(3, "2", 10.0, -6.0), load(4, "1", 30.0, 10.0),
            load(5, "1", -12.0, -3.0), load(5, "2", 50.0, 20.0, **out), load(8, "1", 5.0, 1.0),
        ],
        shunts=[
            shunt(4, "1", 1.0, 20.0), shunt(2, "1", 0.0, -30.0), shunt(3, "1", 0.0, 10.0, **out),
        ],
    )


def _state(case: dict[str, Any]) -> Any:
    from tensa.engines.veragrid.runtime import veragrid_runtime

    state = veragrid_runtime().make_state(None, "test", None)
    state.load_exchange(case)
    return state


def answer(case: dict[str, Any], routine: str, **options: Any) -> dict[str, Any]:
    """A study as the worker runs it."""
    from tensa.engines.routines import run_routine

    return run_routine(
        "veragrid", _state(case), {"routine": routine, "options": {**SEQUENCE, **options}}
    )


def phasors(case: dict[str, Any]) -> dict[int, complex]:
    """The voltage of each live bus, by number, as the session's own power flow has it."""
    from tensa.engines.veragrid.runtime import veragrid_runtime

    solved = veragrid_runtime().dispatch(_state(case), "run_pflow", {}, None, None, None)
    assert solved["converged"]
    sizes, angles = solved["bus_voltages"], solved["bus_angles"]
    numbers = {record["key"]: record["number"] for record in case["document"]["buses"]}
    return {
        numbers[key]: size * complex(math.cos(angles[key]), math.sin(angles[key]))
        for key, size in sizes.items() if size > 0.0
    }


def _sequence_modes(
    document: Mapping[str, Any], volts: Mapping[int, float], options: Mapping[str, Any], zero: bool
) -> np.ndarray:
    """The finite eigenvalues of one sequence network, as ``E x' = A x`` in its bus voltages
    and the currents of its inductances, written from the case's records alone."""
    base, omega = document["base_mva"], 2.0 * math.pi * document["freq_hz"]
    place = {number: row for row, number in enumerate(volts)}
    kv = {b["number"]: b["vn_kv"] for b in document["buses"]}
    conductance, capacitance = np.zeros(len(place)), np.zeros(len(place))
    coils: list[tuple[dict[int, complex], float, float]] = []

    def here(kind: str) -> list[dict[str, Any]]:
        return [d for d in document[kind]
                if d["in_service"] and d.get("bus", d.get("from")) in place]

    def across(at: int, g: float, b: float) -> None:
        conductance[place[at]] += g
        if b >= 0.0:
            capacitance[place[at]] += b
        else:
            coils.append(({at: 1.0}, 0.0, -1.0 / b))

    for d in here("lines"):
        r, x, b = d["r_pu"], d["x_pu"], d["b_pu"]
        if zero:
            r, x = r * options["line_r0_r1"], x * options["line_x0_x1"]
            b *= options["line_b0_b1"]
        coils.append(({d["from"]: 1.0, d["to"]: -1.0}, r, x))
        across(d["from"], 0.0, b / 2.0)
        across(d["to"], 0.0, b / 2.0)
    for d in here("transformers"):
        winding = d["vn_from_kv"] / kv[d["from"]]
        scale = winding**2 * base / d["rate_mva"]
        tap = d["tap"] * winding / (d["vn_to_kv"] / kv[d["to"]])
        r, x, b = d["r_pu"] * scale, d["x_pu"] * scale, d["b_pu"] / scale
        across(d["from"], 0.0, b / 2.0 / tap**2)
        across(d["to"], 0.0, b / 2.0)
        turn = np.exp(1j * math.radians(d["shift_deg"]))
        if zero:
            r, x = r * options["transformer_x0_x1"], x * options["transformer_x0_x1"]
            turn = 1.0
        connection = options["transformer_connection"]
        if not zero or connection == "YNyn":
            coils.append(({d["from"]: 1.0 / tap, d["to"]: -turn}, r, x))
        elif connection == "Dyn":
            coils.append(({d["to"]: 1.0}, r, x))
        elif connection == "YNd":
            coils.append(({d["from"]: 1.0 / tap}, r, x))
    for d in here("generators"):
        scale = base / d["mbase_mva"]
        ratio = options["machine_x0_x1"] if zero else 1.0
        coils.append(({d["bus"]: 1.0}, d["r_source_pu"] * scale,
                      d["x_subtransient_pu"] * scale * ratio))
    for d in here("loads"):
        v = volts[d["bus"]]
        parts = d["zip"] or {"p": [0.0, 0.0, 1.0], "q": [0.0, 0.0, 1.0]}
        p, q = d["p_mw"], d["q_mvar"]
        p *= parts["p"][0] * v**2 + parts["p"][1] * v + parts["p"][2]
        q *= parts["q"][0] * v**2 + parts["q"][1] * v + parts["q"][2]
        # What feeds active power is a source of current, which has no part in the modes.
        across(d["bus"], max(p, 0.0) / v**2 / base, -q / v**2 / base)
    for d in here("shunts"):
        across(d["bus"], d["g_mw"] / base, d["b_mvar"] / base)

    from scipy.linalg import eigvals

    count = len(place)
    size = count + len(coils)
    mass, slope = np.zeros((size, size)), np.zeros((size, size), dtype=complex)
    for row in range(count):
        mass[row, row], slope[row, row] = capacitance[row] / omega, -conductance[row]
    for row, (ends, r, x) in enumerate(coils, start=count):
        mass[row, row], slope[row, row] = x / omega, -r
        for at, part in ends.items():
            slope[row, place[at]] += part
            slope[place[at], row] -= np.conj(part)
    above, below = eigvals(slope, mass, homogeneous_eigvals=True)
    finite = np.abs(below) > 1e-10 * np.abs(above)
    return np.asarray(above[finite] / below[finite])


def awkward(folder: Path, name: str) -> tuple[dict[str, Any], dict[int, complex]]:
    """A system of ``tests/_awkward.py`` and the phasors ANDES finds, by bus number.

    A file with no dynamic data gives its units no reactance, so they are given one here.
    """
    from tests._awkward import AWKWARD, opened
    from tests._exchange import exchange_of, power_flow_of

    wrapper = opened(folder, *AWKWARD[name])
    solved = power_flow_of(wrapper)["bus"]
    case = exchange_of(wrapper, folder)
    for record in case["document"]["generators"]:
        if not record["x_subtransient_pu"]:
            record.update(r_source_pu=0.002, x_subtransient_pu=0.2)
    return case, {
        record["number"]: cmath.rect(*solved[record["key"]])
        for record in case["document"]["buses"] if record["in_service"]
    }


def network_modes(
    document: Mapping[str, Any], volts: Mapping[int, float], options: Mapping[str, Any]
) -> np.ndarray:
    """Every mode of the three phases: positive, negative and zero sequence, and one at zero
    for the angle of each source. ``volts`` has the buses that are simulated."""
    positive = _sequence_modes(document, volts, options, zero=False)
    zero = _sequence_modes(document, volts, options, zero=True)
    sources = [d for d in (*document["generators"], *document["loads"])
               if d["in_service"] and d["bus"] in volts and ("v_set_pu" in d or d["p_mw"] < 0.0)]
    return np.concatenate([positive, np.conj(positive), zero, np.zeros(len(sources))])
