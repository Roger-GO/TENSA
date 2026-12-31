"""What the export to a file of PowerSystems says of the models PowerSystems lacks."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tensa.engines.case_doc import CaseDocument
from tensa.engines.sienna.case_builder import write_sienna_file


class _Bridge:
    """A Julia that writes an empty file and says what it was told to."""

    def __init__(self, left_out: dict[str, str]) -> None:
        self.left_out = left_out

    def export_case(self, _document: str, _rules: str, path: Path, _scratch: Path) -> dict[str, Any]:
        path.write_text("{}", encoding="utf-8")
        return {"notes": [], "dynamics_notes": [], "left_out": self.left_out, "unsupported": []}


@pytest.mark.parametrize(
    ("left_out", "kept"), [({}, False), ({"area:1": "PowerSystems has no model Area"}, True)]
)
def test_what_the_file_keeps_beside_the_system_is_said(
    tmp_path: Path, left_out: dict[str, str], kept: bool
) -> None:
    document = CaseDocument(name="made up", base_mva=100.0)
    notes = write_sienna_file(document, tmp_path / "case.json", bridge=_Bridge(left_out))  # type: ignore[arg-type]
    assert [note for note in notes if "area:1 is not in the System" in note] == (
        ["area:1 is not in the System: PowerSystems has no model Area"] if kept else []
    )
    assert any("TENSA reads it back" in note for note in notes) is kept
