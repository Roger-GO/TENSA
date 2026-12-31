"""An ANDES workbook or JSON file that TENSA wrote opens as the case it was written from.

ANDES has no column for some values and one of its own for others that the case leaves out; a
sheet of TENSA's beside its own has them (``tensa.engines.andes.files.write_the_rest``).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tensa.core.wrapper import Wrapper
from tensa.engines.andes.files import REST_SHEET
from tensa.engines.case_doc import CaseDocument
from tensa.engines.language.differences import Difference, differences
from tensa.engines.language.held import open_case
from tensa.engines.open_file import read_case_file
from tests._varied import varied_document
from tests._whole import whole_system

pytestmark = pytest.mark.integration


def _written(document: CaseDocument, path: Path) -> Path:
    wrapper = Wrapper(workspace=path.parent)
    wrapper.load_document(document)
    wrapper.save_case(path.suffix[1:], str(path))
    return path


@pytest.mark.parametrize("ending", ["xlsx", "json"])
@pytest.mark.parametrize("make", [whole_system, varied_document])
@pytest.mark.parametrize("seed", range(3))
def test_every_value_comes_back(ending: str, make: Any, seed: int, tmp_path: Path) -> None:
    document = open_case(make(seed)).document
    path = _written(document, tmp_path / f"case.{ending}")
    assert list(differences(document, read_case_file(path).held.document)) == []


def test_a_value_changed_in_the_file_is_taken(tmp_path: Path) -> None:
    """The sheet speaks of the file it was written with, and not of one edited since."""
    document = open_case(whole_system(1)).document
    path = _written(document, tmp_path / "case.json")
    held = json.loads(path.read_text(encoding="utf-8"))
    beside = {row["key"] for row in held[REST_SHEET] if row["field"] == "x_source_pu"}
    unit = next(row for row in held["PV"] if f"gen:{row['bus']}-1" in beside)
    key = f"gen:{unit['bus']}-1"
    unit["xs"] = 0.17
    path.write_text(json.dumps(held), encoding="utf-8")
    found = list(differences(document, read_case_file(path).held.document))
    assert found == [Difference("generators", key, "x_source_pu", None, 0.17)]
