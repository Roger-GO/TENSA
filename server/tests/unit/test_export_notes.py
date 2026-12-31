"""What an export tells the user: of the file written, never of a file made on the way."""

from __future__ import annotations

from tensa.api.case_export import _of_the_file_written
from tensa.engines.case_doc import DYNAMICS_NOTE, BusRecord, CaseDocument, DynamicRecord
from tensa.engines.export_formats import export_format


def _document() -> CaseDocument:
    return CaseDocument(
        name="case",
        base_mva=100.0,
        buses=[BusRecord(key="bus:1", number=1, name="1", vn_kv=None, type="ref")],
        dynamics=[
            DynamicRecord(
                key="gen:1-1/machine", unit="gen:1-1", role="machine", model="GENROU",
                values=None, names=None,
            )
        ],
    )


def test_the_dynamics_a_file_lacks_are_told_of_once_and_with_their_models() -> None:
    notes = _of_the_file_written(
        export_format("matpower"), _document(), [DYNAMICS_NOTE, "a remark of the engine"]
    )
    assert notes == [
        "a remark of the engine",
        "The case has parts that are not in the file: dynamic models (GENROU 1).",
    ]


def test_what_a_format_leaves_out_is_said_without_a_raw_file_on_the_way() -> None:
    notes = _of_the_file_written(export_format("matpower"), _document(), [])
    assert notes == ["The case has parts that are not in the file: dynamic models (GENROU 1)."]
    # A writer that names every loss itself is not repeated.
    assert _of_the_file_written(export_format("pandapower"), _document(), ["its own"]) == ["its own"]
    # An ANDES file holds the dynamics, and nothing filled a value in on the way.
    assert _of_the_file_written(export_format("xlsx"), _document(), []) == []
