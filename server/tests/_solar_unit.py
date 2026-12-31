"""A unit behind a converter in the small system of ``_load_laws``, with the controls of a solar
plant on it, for the tests that hold VeraGrid's plant to that of ANDES."""

from __future__ import annotations

from typing import Any

from tensa.engines.case_doc import CaseDocument, validate_case_document
from tests._load_laws import system

UNIT = "gen:4-1"
FLAGS = {
    "REECB1": {"PFFLAG": 0, "VFLAG": 1, "QFLAG": 0, "PQFLAG": 1},
    "REPCA1": {"VCFlag": 0, "RefFlag": 0, "Fflag": 0, "Rc": 0.0, "Xc": 0.0},
}
_ON = {"REGCA1": {"bus": "bus:4", "gen": UNIT}, "REECB1": {"reg": "converter"}, "REPCA1": {"ree": "control"}}
_KEYS = {"REGCA1": "converter", "REECB1": "control", "REPCA1": "plant"}


def solar(*kinds: str, **given: dict[str, Any]) -> CaseDocument:
    """The unit with models of ``kinds``, all of them where none is named. ``given`` has the
    constants of a kind that are not left at their defaults. The rating is not the system's base."""
    case = system(shares=None).model_dump(mode="json", by_alias=True)
    case["generators"].append(
        {
            "key": UNIT, "bus": 4, "id": "1", "p_mw": 25.0, "q_mvar": 4.0, "v_set_pu": 1.0,
            "mbase_mva": 40.0, "q_min_mvar": -20.0, "q_max_mvar": 20.0,
        }
    )  # fmt: skip
    case["buses"][3]["type"] = "pv"
    for kind in kinds or tuple(_ON):
        params = {**({"Sn": 40.0} if kind == "REGCA1" else {}), **FLAGS.get(kind, {}), **given.get(kind, {})}
        case["devices"].append({"key": _KEYS[kind], "kind": kind, "refs": _ON[kind], "params": params})
    return validate_case_document(case)
