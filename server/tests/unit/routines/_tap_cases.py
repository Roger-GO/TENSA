"""Cases and checks the tap studies of every engine are held to."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from tensa.engines.case_doc import validate_case_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.pandapower.runtime import pandapower_runtime
from tensa.engines.routines import run_routine
from tensa.engines.veragrid.runtime import veragrid_runtime

RUNTIMES: dict[str, Callable[[], Any]] = {
    "pandapower": pandapower_runtime,
    "veragrid": veragrid_runtime,
}


def bus(number: int, kind: str = "pq", **extra: Any) -> dict[str, Any]:
    return {"key": f"bus:{number}", "number": number, "type": kind, "vn_kv": 100.0, **extra}


def line(first: int, second: int, ckt: str = "1", **extra: Any) -> dict[str, Any]:
    return {
        "key": f"branch:{first}-{second}-{ckt}", "from": first, "to": second, "ckt": ckt,
        "r_pu": 0.0, "x_pu": 0.1, "b_pu": 0.0, "rate_a_mva": None, **extra,
    }


def transformer(first: int, second: int, ckt: str = "1", **extra: Any) -> dict[str, Any]:
    return {
        "key": f"branch:{first}-{second}-{ckt}", "from": first, "to": second, "ckt": ckt,
        "r_pu": 0.0, "x_pu": 0.1, "b_pu": 0.0, "rate_mva": 100.0, "vn_from_kv": 100.0,
        "vn_to_kv": 100.0, "tap": 1.0, "shift_deg": 0.0, **extra,
    }


def unit(at: int, p_mw: float = 0.0, **extra: Any) -> dict[str, Any]:
    return {
        "key": f"gen:{at}-1", "bus": at, "id": "1", "p_mw": p_mw, "q_mvar": 0.0, "v_set_pu": 1.0,
        "q_min_mvar": -300.0, "q_max_mvar": 300.0, **extra,
    }


def load(at: int, p_mw: float, q_mvar: float) -> dict[str, Any]:
    return {"key": f"load:{at}-1", "bus": at, "id": "1", "p_mw": p_mw, "q_mvar": q_mvar}


def exchange(folder: Path, **parts: Any) -> dict[str, Any]:
    document = validate_case_document(
        {"tensa_case": 1, "name": "taps", "base_mva": 100.0, "freq_hz": 50.0, **parts}
    )
    raw = folder / "taps.raw"
    write_raw_document(document, raw)
    return {
        "document": document.model_dump(mode="json", by_alias=True),
        "raw": str(raw), "dyr": None, "matpower": None, "native": None,
        "fingerprint": "test", "notes": [],
    }


def one_transformer(folder: Path, *, device: dict[str, Any] | None = None, **parts: Any) -> dict[str, Any]:
    """A source, a transformer at no load and a bus of its own."""
    return exchange(
        folder,
        **{
            "buses": [bus(1, "ref"), bus(2), bus(3)],
            "lines": [line(2, 3, in_service=False)],
            "transformers": [device or transformer(1, 2)],
            "generators": [unit(1)],
            "loads": [],
            **parts,
        },
    )


def meshed(folder: Path) -> dict[str, Any]:
    """Two loaded areas behind transformers of their own, tied to each other: a charged one
    whose tap is at the from side and one that holds a bus a line away on its from side."""
    return exchange(
        folder,
        buses=[bus(10, "ref"), bus(20), bus(30), bus(40), bus(50)],
        lines=[line(20, 30, r_pu=0.05, x_pu=0.4), line(30, 40, r_pu=0.01, b_pu=0.05)],
        transformers=[
            transformer(10, 20, r_pu=0.004, b_pu=0.06, tap=1.02, rate_mva=200.0),
            transformer(30, 10, r_pu=0.004, b_pu=0.08, tap=0.98),
        ],
        generators=[unit(10, v_set_pu=1.01)],
        loads=[load(20, 60.0, 35.0), load(40, 45.0, 25.0)],
    )


def state(engine: str, case: dict[str, Any]) -> Any:
    runtime = RUNTIMES[engine]()
    held = runtime.make_state(None, "test", None)
    runtime.dispatch(held, "load_exchange", case, None, None, None)
    return held


def control(key: str, holds: str, **changes: Any) -> dict[str, Any]:
    return {
        "key": key, "bus": holds, "v_set_pu": 1.0, "band_pu": 0.02, "step_pct": 1.0,
        "lowest": -10, "highest": 10, **changes,
    }


def run(engine: str, case: dict[str, Any], controls: list[dict[str, Any]]) -> dict[str, Any]:
    return run_routine(
        engine, state(engine, case), {"routine": "tap_control", "options": {"controls": controls}}
    )


def mismatch(case: dict[str, Any], answer: dict[str, Any]) -> float:
    """The largest power, in pu, by which the answer's voltages miss the loads of the case
    with the answer's ratios, by the equations of the pi model and nothing of an engine."""
    document = case["document"]
    place = {row["number"]: i for i, row in enumerate(document["buses"])}
    found = {row["key"]: row for row in answer["tables"]["buses"]}
    ratio = {row["key"]: row["ratio"] for row in answer["tables"]["taps"]}
    voltage = np.array(
        [
            (found[row["key"]]["v_pu"] or 0.0)
            * np.exp(1j * np.radians(found[row["key"]]["angle_deg"] or 0.0))
            for row in document["buses"]
        ]
    )
    admittance = np.zeros((len(place), len(place)), dtype=complex)
    for row in (*document["lines"], *document["transformers"]):
        if row.get("in_service") is False:
            continue
        base = (row.get("rate_mva") or 100.0) / 100.0
        series = base / complex(row["r_pu"], row["x_pu"])
        charging = 0.5j * (row["b_pu"] or 0.0) * base
        turns = ratio.get(row["key"], row.get("tap") or 1.0)
        a, b = place[row["from"]], place[row["to"]]
        admittance[a, a] += (series + charging) / turns**2
        admittance[b, b] += series + charging
        admittance[a, b] -= series / turns
        admittance[b, a] -= series / turns
    injected = voltage * np.conj(admittance @ voltage)
    for row in document["loads"]:
        injected[place[row["bus"]]] += complex(row["p_mw"], row["q_mvar"]) / 100.0
    held = {row["bus"] for row in document["generators"]}
    return float(max(abs(injected[i]) for number, i in place.items() if number not in held))
