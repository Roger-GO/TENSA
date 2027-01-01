"""What a result says of the angle limits of a case that its engine does not hold."""

from __future__ import annotations

from typing import Any

import pytest

from tensa.engines.angle_limits import angle_limit_notes, limited_branches
from tensa.engines.case_doc import CaseDocument, LineRecord, TransformerRecord


def _case(*, second_circuit: bool = False) -> CaseDocument:
    def ends(key: str, a: int, b: int, ckt: str = "1") -> dict[str, Any]:
        return {"key": key, "from": a, "to": b, "ckt": ckt, "x_pu": 0.1}

    lines = [
        LineRecord(**ends("branch:1-2-1", 1, 2), angle_max_deg=30.0),
        LineRecord(**ends("branch:2-3-1", 2, 3)),
        LineRecord(**ends("branch:3-4-1", 3, 4), angle_min_deg=-30.0, in_service=False),
    ]
    if second_circuit:
        lines.append(LineRecord(**ends("branch:2-1-2", 2, 1, "2")))
    return CaseDocument(
        name="limits",
        base_mva=100.0,
        lines=lines,
        transformers=[TransformerRecord(**ends("branch:1-3-1", 1, 3), angle_min_deg=-30.0)],
    )


def test_the_branches_in_service_with_a_limit_are_the_limited_ones() -> None:
    assert limited_branches(_case()) == ["branch:1-2-1", "branch:1-3-1"]


@pytest.mark.parametrize(
    ("engine", "routine", "options", "named"),
    [
        ("pandapower", "opf", {"network_model": "ac"}, ["branch:1-2-1", "branch:1-3-1"]),
        ("veragrid", "uc", {"network_model": "dc"}, ["branch:1-3-1"]),
        ("veragrid", "opf", {"network_model": "ac"}, ["branch:1-2-1", "branch:1-3-1"]),
        ("veragrid", "sddp", {}, ["branch:1-2-1", "branch:1-3-1"]),
        ("veragrid", "uc", {"network_model": "copper_plate"}, []),
        ("veragrid", "sddp", {"network": "no_limits"}, []),
        ("sienna", "opf", {"network_model": "ac"}, ["branch:1-3-1"]),
        ("sienna", "uc", {"network_model": "ptdf"}, ["branch:1-2-1", "branch:1-3-1"]),
        ("pandapower", "opf_aims", {}, []),
        ("andes", "pflow", {}, []),
    ],
)
def test_a_run_names_the_limits_it_does_not_hold(
    engine: str, routine: str, options: dict[str, str], named: list[str]
) -> None:
    notes = angle_limit_notes(engine, routine, options, _case())
    assert len(notes) == bool(named)
    for note in notes:
        assert note.endswith(f"does not hold that limit: {', '.join(named)}.")


def test_sienna_holds_the_limit_of_a_line_with_a_second_circuit() -> None:
    (note,) = angle_limit_notes("sienna", "opf", {"network_model": "dc"}, _case(second_circuit=True))
    assert note.endswith("does not hold that limit: branch:1-3-1.")


def test_a_case_without_limits_says_nothing() -> None:
    bare = CaseDocument(name="bare", base_mva=100.0)
    assert angle_limit_notes("pandapower", "opf", {}, bare) == []
