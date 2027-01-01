"""The stand-in for Julia the Sienna tests use answers as Julia did for the recorded cases."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import pytest

from tensa.engines.language.plain import plain_document
from tensa.engines.open_file import read_case_file
from tensa.engines.sienna.case_builder import build_session
from tests._sienna import StandInBridge, sample

pytestmark = pytest.mark.unit

_CASES: dict[str, tuple[str, str | None]] = {
    "kundur": ("kundur/kundur.raw", None),
    "kundur_dyr": ("kundur/kundur.raw", "kundur/kundur_full.dyr"),
    "ieee14": ("ieee14/ieee14.raw", None),
    "ieee14_dyr": ("ieee14/ieee14.raw", "ieee14/ieee14.dyr"),
    "ieee39": ("ieee39/ieee39.raw", None),
    "wscc9": ("wscc9/wscc9.raw", None),
    "npcc": ("npcc/npcc.raw", None),
    "wecc": ("wecc/wecc.raw", None),
    "case14_m": ("matpower/case14.m", None),
}


def _rows(topology: dict[str, Any], part: str, *fields: str) -> list[tuple[Any, ...]]:
    return sorted(tuple(row[field] for field in fields) for row in topology[part])


@pytest.mark.parametrize("name", _CASES)
def test_the_stand_in_answers_as_julia_did(name: str, tmp_path: Path) -> None:
    spec = importlib.util.find_spec("andes")
    if spec is None or spec.origin is None:
        pytest.skip("the cases are ANDES's")
    folder = Path(spec.origin).parent / "cases"
    file, dynamic = _CASES[name]
    held = read_case_file(folder / file, [folder / dynamic] if dynamic else None).held
    bridge = StandInBridge()
    session, built = build_session(bridge, plain_document(held.document), tmp_path)  # type: ignore[arg-type]
    recorded = sample(name, "build")

    def named(rows: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
        return sorted((row["key"], row["bucket"], row["model"], str(row["idx"])) for row in rows)

    assert named(built["names"]) == named(recorded["names"])
    gone = [
        sorted((row["model"], row["bus"], str(row["id"])) for row in answer["unsupported"])
        for answer in (built, recorded)
    ]
    assert gone[0] == gone[1]

    mine, theirs = bridge.topology(session), sample(name, "topology")
    assert (mine["base_mva"], mine["freq_hz"]) == (theirs["base_mva"], theirs["freq_hz"])
    for part, fields in {
        "buses": ("number", "name", "type", "available"),
        "branches": ("name", "from", "to", "ckt", "kind", "available"),
        "generators": ("name", "bus", "id", "kind", "available", "has_dynamics"),
        "loads": ("name", "bus", "id", "available"),
        "shunts": ("name", "bus", "kind", "available"),
        "dynamics": ("bus", "id", "model", "generator"),
    }.items():
        assert _rows(mine, part, *fields) == _rows(theirs, part, *fields), part
    for part, field in (("generators", "p_mw"), ("loads", "q_mvar"), ("shunts", "b_mvar")):
        assert dict(_rows(mine, part, "name", field)) == pytest.approx(
            dict(_rows(theirs, part, "name", field)), abs=1e-6
        )
