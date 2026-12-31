"""Systems with a model no engine has beside two machines, for the tests of what a run does without
it (``tensa.engines.left_without``)."""

from __future__ import annotations

from typing import Any

from tensa.engines.case_doc import CaseDocument, validate_case_document
from tests._load_laws import SHARED, system

#: The unit whose models change from one test to the next, on a bus of its own.
UNIT = "gen:5-1"
#: What it gives in the power flow, in MW.
GIVES = 30.0


def device(kind: str, on: str = UNIT, **params: Any) -> dict[str, Any]:
    """A model of ``kind`` for a unit, a machine or a load, as a record of a case."""
    ref = "gen" if on.startswith("gen:") and "/" not in on else "syn"
    refs = {"bus": "bus:3"} if on.startswith("load:") else {ref: on}
    if ref == "gen" and not on.startswith("load:"):
        refs["bus"] = f"bus:{on.removeprefix('gen:').split('-')[0]}"
    name = {"syn": "governor", "gen": "plant"}[ref] if not on.startswith("load:") else "motor"
    return {"key": f"{on.split('/')[0]}/{name}", "kind": kind, "refs": refs, "params": params}


def with_unit(*devices: dict[str, Any], **changes: Any) -> CaseDocument:
    """The system of the load tests with a third unit at a bus of its own, and ``devices``."""
    given = system().model_dump(mode="json", by_alias=True, exclude_none=True)
    given["buses"].append({"key": "bus:5", "number": 5, "vn_kv": 138.0, "type": "pv"})
    given["lines"].append(
        {"key": "branch:4-5-1", "from": 4, "to": 5, "ckt": "1", "r_pu": 0.01, "x_pu": 0.1, "b_pu": 0.02}
    )
    unit = {
        "key": UNIT, "bus": 5, "id": "1", "p_mw": GIVES, "q_mvar": 0.0, "v_set_pu": 0.99,
        "mbase_mva": 100.0, "q_min_mvar": -200.0, "q_max_mvar": 200.0,
    }  # fmt: skip
    given["generators"].append(unit | changes)
    given["devices"] += devices
    return validate_case_document(given)


def with_devices(*devices: dict[str, Any]) -> CaseDocument:
    """The system of the load tests with ``devices`` beside what its units have."""
    given = system().model_dump(mode="json", by_alias=True, exclude_none=True)
    given["devices"] += devices
    return validate_case_document(given)


#: By what is left out, a case with it. No engine has any of these three kinds.
LACKED_BY_ALL = {
    "the converter of a unit": with_unit(device("WT4G1")),
    "the governor of a machine": with_devices(device("WESGOV", "gen:1-1/machine")),
    "the motor of a load": with_devices(device("CIM5AL", SHARED)),
}

def _reference_left_out() -> CaseDocument:
    """The unit of the reference bus has a model no engine has, and the third unit a machine."""
    given = system().model_dump(mode="json", by_alias=True, exclude_none=True)
    (machine,) = (d for d in given["devices"] if d["key"] == "gen:1-1/machine")
    more = with_unit(
        dict(machine, key=f"{UNIT}/machine", refs={"bus": "bus:5", "gen": UNIT}), device("WT4G1", "gen:1-1")
    )
    kept = [d for d in more.devices if d.key == "gen:1-1/plant" or not d.key.startswith("gen:1-1/")]
    return more.model_copy(update={"devices": kept})


LACKED_BY_ALL["the unit of the reference bus"] = _reference_left_out()

#: Shorts on the bus of the unit and next to it.
BOLTED = {"kind": "bus_fault", "bus": "bus:5", "t_on": 0.5, "t_clear": 0.6, "r_pu": 0.0, "x_pu": 1e-4}
NEAR = {"kind": "bus_fault", "bus": "bus:4", "t_on": 0.5, "t_clear": 0.6, "r_pu": 0.0, "x_pu": 0.05}
