"""What ANDES has no place for is named when a case is written in its formats.

TENSA keeps such a value in a part of its own in the file and reads it back, so nothing is lost
to TENSA; whoever opens the file in ANDES has to be told.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tensa.core.first_save import open_what_was_saved
from tensa.core.wrapper import Wrapper
from tensa.engines.case_doc import CaseDocument
from tensa.engines.language import kinds
from tensa.engines.language.differences import differences
from tensa.engines.open_file import read_case_file
from tests._dynamic_kinds import network

pytestmark = pytest.mark.integration


def _saved(document: CaseDocument, path: Path) -> Wrapper:
    wrapper = Wrapper(workspace=path.parent)
    wrapper.load_document(document)
    wrapper.save_case(path.suffix[1:], str(path))
    return wrapper


def _with(document: CaseDocument, bucket: str, key: str, **update: Any) -> CaseDocument:
    records = [
        record.model_copy(update=update) if record.key == key else record
        for record in getattr(document, bucket)
    ]
    return document.model_copy(update={bucket: records})


@pytest.mark.parametrize("ending", ["xlsx", "json"])
@pytest.mark.parametrize(
    ("field", "value", "words"),
    [("x_subtransient_pu", 0.19, "subtransient reactance"), ("rated_power_factor", 0.85, "rated power factor")],
)
def test_a_value_of_a_unit_is_named(ending: str, field: str, value: float, words: str, tmp_path: Path) -> None:
    document = network("SEXS").model_copy(update={"dynamics": [], "devices": []})
    document = _with(document, "generators", "gen:2-1", **{field: value})
    path = tmp_path / f"case.{ending}"
    wrapper = _saved(document, path)
    assert any(words in note and "gen:2-1" in note for note in wrapper.save_notes)
    read = next(unit for unit in read_case_file(path).held.document.generators if unit.key == "gen:2-1")
    assert getattr(read, field) == value


def test_a_file_that_reads_back_as_the_case_becomes_the_open_one(tmp_path: Path) -> None:
    """A note on what ANDES does not see is no difference between the file and the case."""
    document = network("SEXS").model_copy(update={"dynamics": [], "devices": []})
    document = _with(document, "generators", "gen:2-1", rated_power_factor=0.85)
    path = tmp_path / "case.xlsx"
    wrapper = _saved(document, path)
    assert wrapper.save_notes
    assert open_what_was_saved(wrapper, path, "xlsx")


@pytest.mark.parametrize("kind", ["IEEEG1", "GENROU", "SEXS", "IEEEST", "CIM5AL", "AC7B", "UEL1"])
def test_every_parameter_of_a_model_comes_back_or_is_named(kind: str, tmp_path: Path) -> None:
    document = network(kind).model_copy(update={"dynamics": []})
    device = next(item for item in document.devices if item.kind == kind)
    params = dict(device.params)
    for name, item in kinds()[kind]["params"].items():
        if item["type"] == "number" and params.get(name) is None:
            params[name] = 1.25
    document = _with(document, "devices", device.key, params=params | {"unheard_of": 2.5})
    path = tmp_path / "case.json"
    said = " ".join(_saved(document, path).save_notes)
    read = read_case_file(path).held.document
    lost = [one.key for one in differences(document, read) if one.section == "devices"]
    assert [key for key in lost if key not in said] == []
    assert "unheard_of" in said or device.key in lost
