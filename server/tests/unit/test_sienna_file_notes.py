"""What the export to a file of PowerSystems says of the models PowerSystems lacks."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

from tensa.engines.case_doc import (
    BusRecord,
    CaseDocument,
    GeneratorRecord,
    LineRecord,
    LoadRecord,
    ShuntRecord,
    TransformerRecord,
)
from tensa.engines.sienna import case_builder
from tensa.engines.sienna.case_builder import write_sienna_file
from tests._dynamic_kinds import network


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


@pytest.mark.parametrize(
    ("bucket", "update", "words"),
    [
        ("generators", {"x_subtransient_pu": 0.19}, "subtransient reactances of generators (gen:2-1)"),
        ("generators", {"rated_power_factor": 0.85}, "rated power factors of generators (gen:2-1)"),
        ("generators", {"x_source_pu": 0.21}, "source impedances of generators"),
        ("buses", {"owner": 6}, "the owner of buses"),
        ("buses", {"area_slack": True}, "interchange slack"),
        ("loads", {"more": {"vmax": 1.3}}, "vmax of 1 loads"),
    ],
)
def test_a_value_only_the_ext_of_a_component_has_is_named(
    tmp_path: Path, bucket: str, update: dict[str, Any], words: str
) -> None:
    document = network("IEEEG1")
    records = getattr(document, bucket)
    changed = [*records[:-1], records[-1].model_copy(update=update)]
    document = document.model_copy(update={bucket: changed})
    notes = write_sienna_file(document, tmp_path / "case.json", bridge=_Bridge({}))  # type: ignore[arg-type]
    assert any("another program does not look" in note and words in note for note in notes)


def test_a_rating_other_than_that_of_the_unit_is_named(tmp_path: Path) -> None:
    document = network("IEEEG1")
    governor = next(device for device in document.devices if device.kind == "IEEEG1")
    governor.params["Tn"] = 75.0
    notes = write_sienna_file(document, tmp_path / "case.json", bridge=_Bridge({}))  # type: ignore[arg-type]
    assert any(f"Tn of IEEEG1 ({governor.key})" in note for note in notes)
    governor.params["Tn"] = 110.0
    notes = write_sienna_file(document, tmp_path / "case.json", bridge=_Bridge({}))  # type: ignore[arg-type]
    assert not any("Tn of IEEEG1" in note for note in notes)


def test_every_field_the_module_has_no_place_for_is_known_here() -> None:
    """``_keep_others!`` puts every other field of a record beside its component. One that holds
    data of the network has a sentence in the notes of the export (``_only_in_ext``), so a field
    a record gains is looked at before it is in this list."""
    text = (Path(case_builder.__file__).parent / "julia" / "TensaSiennaCase.jl").read_text(encoding="utf-8")
    placed = {
        name: set(re.findall(r'"(\w+)"', fields))
        for name, fields in re.findall(r"^const _(\w+)_FIELDS = (.*?\]\))$", text, re.MULTILINE | re.DOTALL)
    }
    placed["TRANSFORMER"] |= placed["BRANCH"]
    records: dict[str, type[BaseModel]] = {
        "BUS": BusRecord, "BRANCH": LineRecord, "TRANSFORMER": TransformerRecord,
        "GENERATOR": GeneratorRecord, "LOAD": LoadRecord, "SHUNT": ShuntRecord,
    }
    assert set(placed) == set(records)
    beside = {
        name: {field.alias or own for own, field in record.model_fields.items()} - placed[name]
        for name, record in records.items()
    }
    assert beside == {
        "BUS": {"area_slack", "more", "owner"},
        "BRANCH": {"more"},
        "TRANSFORMER": {"more"},
        "GENERATOR": {
            "angle_set_deg", "more", "r_source_pu", "rated_power_factor", "x_source_pu", "x_subtransient_pu",
        },
        "LOAD": {"more"},
        "SHUNT": {"more"},
    }
