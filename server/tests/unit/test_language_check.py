"""What a document says in names the catalogue lacks, and what is connected to the wrong element."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import CaseLoadError
from tensa.engines.case_doc import CaseDocument, DeviceRecord
from tensa.engines.language import kinds
from tensa.engines.language.check import expected_kinds, misplaced, not_there, unknown_names
from tensa.engines.language.held import as_dict, open_case
from tensa.engines.language.saved import save_workbook
from tensa.engines.language.workbook import WorkbookError, read_workbook, write_workbook
from tensa.engines.open_file import read_case_file
from tests._dynamic_kinds import network


def _with(kind: str, **update: Any) -> tuple[CaseDocument, DeviceRecord]:
    """The case of ``kind`` with the fields of its element merged with ``update``."""
    document = network(kind)
    device = next(item for item in document.devices if item.kind == kind)
    changed = device.model_copy(
        update={name: getattr(device, name) | value for name, value in update.items()}
    )
    devices = [changed if item.key == device.key else item for item in document.devices]
    return document.model_copy(update={"devices": devices, "dynamics": []}), changed


def _json(document: CaseDocument, path: Path) -> Path:
    path.write_text(json.dumps(document.model_dump(mode="json", by_alias=True)), encoding="utf-8")
    return path


def _held(document: CaseDocument, path: Path) -> Path:
    path.write_text(json.dumps(as_dict(open_case(document))), encoding="utf-8")
    return path


def _workbook(document: CaseDocument, path: Path) -> Path:
    save_workbook(open_case(document), path)
    return path


_FORMS = {"case.tensa.json": _json, "held.json": _held, "case.xlsx": _workbook}


@pytest.mark.parametrize("name", _FORMS)
def test_a_parameter_the_catalogue_lacks_is_named_and_kept(name: str, tmp_path: Path) -> None:
    document, device = _with("IEEEG1", params={"PMAXX": 1.1})
    document.loads[0].more["pzero"] = 3.0
    read = read_case_file(_FORMS[name](document, tmp_path / name)).held.document
    said = [note for note in read.notes if "not a parameter TENSA knows" in note]
    assert any("PMAXX of IEEEG1" in note and "Did you mean PMAX?" in note for note in said)
    assert any("pzero of a load" in note for note in said)
    assert next(item for item in read.devices if item.key == device.key).params["PMAXX"] == 1.1

    again = read_case_file(_FORMS[name](read, tmp_path / f"again-{name}")).held.document
    assert [note for note in again.notes if "not a parameter TENSA knows" in note] == said


def test_a_case_in_the_names_of_the_catalogue_says_nothing(tmp_path: Path) -> None:
    document = network("IEEEG1").model_copy(update={"dynamics": []})
    assert unknown_names(document) == []
    assert read_case_file(_json(document, tmp_path / "a.json")).held.document.notes == document.notes


@pytest.mark.parametrize("name", ["case.tensa.json", "held.json"])
@pytest.mark.parametrize(
    ("refs", "words"),
    [
        ({"syn": "load:3-1"}, ("which is a load", "a synchronous machine goes there")),
        ({"syn": "gen:9-9"}, ("which is no element of the case",)),
    ],
)
def test_a_document_with_a_wrong_connection_is_refused(
    name: str, refs: dict[str, str], words: tuple[str, ...], tmp_path: Path
) -> None:
    document, device = _with("IEEEG1", refs=refs)
    good, _ = _with("IEEEG1")
    path = _FORMS[name](good, tmp_path / name)
    data = json.loads(path.read_text(encoding="utf-8"))
    inner = data.get("document", data)
    inner["devices"] = document.model_dump(mode="json", by_alias=True)["devices"]
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(CaseLoadError) as refused:
        read_case_file(path)
    for word in (f"syn of {device.key} names {refs['syn']}", *words):
        assert word in str(refused.value)


def test_a_device_of_no_kind_and_a_key_used_twice_are_refused_together(tmp_path: Path) -> None:
    document = network("IEEEG1")
    first, second = document.devices[:2]
    devices = [first.model_copy(update={"kind": "GENROUX"}), second.model_copy(update={"key": "bus:1"})]
    path = _json(document.model_copy(update={"devices": devices, "dynamics": []}), tmp_path / "a.json")
    with pytest.raises(CaseLoadError, match="GENROUX, which TENSA does not have; did you mean GENROU.*two elements have the key bus:1"):
        read_case_file(path)


def test_a_workbook_with_a_wrong_connection_names_its_row(tmp_path: Path) -> None:
    from openpyxl import load_workbook

    document, device = _with("IEEEG1")
    path = tmp_path / "case.xlsx"
    write_workbook(document, path)
    book = load_workbook(path)
    sheet = book["IEEEG1"]
    cell = next(cell for row in sheet.iter_rows() for cell in row if cell.value == device.refs["syn"])
    cell.value = "load:3-1"
    book.save(path)
    with pytest.raises(WorkbookError) as refused:
        read_workbook(path)
    [problem] = refused.value.problems
    assert (problem.sheet, problem.row) == ("IEEEG1", cell.row)
    assert "is a load" in str(problem)
    assert "a synchronous machine" in str(problem)


@pytest.mark.parametrize("kind", kinds())
def test_every_connection_of_every_kind_is_held_to_its_target(kind: str) -> None:
    """A load goes where a load is asked for, and nowhere else."""
    document = network("IEEEG1")
    for param, item in kinds()[kind]["params"].items():
        if item["type"] != "reference":
            continue
        params = {item["kind_in"]: "Bus"} if item.get("kind_in") else {}
        device = DeviceRecord(key="one", kind=kind, refs={param: "load:3-1"}, params=params)
        found = list(misplaced(document.model_copy(update={"devices": [device]})))
        allowed, _words = expected_kinds(kind, param, params)
        assert bool(found) == ("PQ" not in allowed), param


def test_every_reference_that_finds_nothing_says_in_plain_words_what_there_is() -> None:
    """Of every parameter of the catalogue that names another element."""
    for kind, item in kinds().items():
        for param, known in item["params"].items():
            if known.get("type") != "reference" or not known.get("to"):
                continue
            target = sorted(expected_kinds(kind, param, {})[0])[0]
            others = {f"key {n}": (target, n) for n in range(1, 13)}
            said = not_there(others, kind, param, {}, 99)
            assert said.startswith("the case has no ") and "element of" not in said, (kind, param)
            assert said.endswith(" 99. It has 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 and 2 more."), said
            assert not_there({}, kind, param, {}, 99).endswith(" 99. It has none.")
