"""An element keeps its key through a file of ANDES's own format, which has no ids of circuits,
units, loads or shunts (``tensa.engines.andes.files``)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tensa.core.wrapper import Wrapper
from tensa.engines.case_doc import CaseDocument
from tensa.engines.open_file import read_case_file
from tests._whole import whole_system


def _written(document: CaseDocument, path: Path) -> Path:
    wrapper = Wrapper(workspace=path.parent)
    wrapper.load_document(document)
    wrapper.save_case(path.suffix[1:], str(path))
    return path


def _keys(document: CaseDocument) -> dict[str, tuple[object, ...]]:
    """The key of each element of the network, and what tells it from another."""
    branches = {b.key: (b.from_bus, b.to_bus, b.x_pu) for b in (*document.lines, *document.transformers)}
    units = {u.key: (u.bus, u.p_mw) for u in document.generators}
    loads = {one.key: (one.bus,) for one in document.loads}
    shunts = {one.key: (one.bus, one.b_mvar) for one in document.shunts}
    return {**branches, **units, **loads, **shunts}


@pytest.mark.parametrize("form", ["xlsx", "json"])
def test_every_element_has_its_key_again(form: str, tmp_path: Path) -> None:
    document = whole_system(0)
    keys = _keys(document)
    assert "gen:10-WIND1" in keys, "an id that no numbering would give"
    read = read_case_file(_written(document, tmp_path / f"case.{form}")).held.document
    again = _keys(read)
    assert set(again) == set(keys)
    for key, told in keys.items():
        assert again[key] == pytest.approx(told), key


def test_a_key_the_file_has_outgrown_is_passed_over(tmp_path: Path) -> None:
    """ANDES may have written the file since: a unit moved to another bus is not named for its old
    one, and a row for an element that is gone names nothing."""
    path = _written(whole_system(0), tmp_path / "case.json")
    held = json.loads(path.read_text(encoding="utf-8"))
    row = next(row for row in held["TENSA_Keys"] if row["key"] == "gen:10-WIND1")
    unit = next(unit for unit in held[row["model"]] if unit["idx"] == row["idx"])
    unit["bus"] = 90
    held["TENSA_Keys"].append({"model": "PQ", "idx": "PQ_gone", "key": "load:10-GONE"})
    path.write_text(json.dumps(held), encoding="utf-8")
    keys = _keys(read_case_file(path).held.document)
    assert "gen:10-WIND1" not in keys
    assert "load:10-GONE" not in keys
    assert any(key.startswith("gen:90-") for key in keys)


@pytest.mark.parametrize("form", ["xlsx", "json"])
def test_every_device_has_its_key_again_and_what_it_refers_to(form: str, tmp_path: Path) -> None:
    wrapper = Wrapper(workspace=tmp_path)
    wrapper.load_document(whole_system(0))
    wrapper.add_element("BusFreq", {"idx": "meter", "bus": 10})
    before = {device.key: (device.kind, device.refs) for device in wrapper.held.document.devices}
    assert "busfreq:meter" in before, "a key no numbering of its bus would give"
    wrapper.save_case(form, str(tmp_path / f"case.{form}"))
    read = read_case_file(tmp_path / f"case.{form}").held.document
    again = {device.key: (device.kind, device.refs) for device in read.devices}
    assert {key: told for key, told in again.items() if key in before} == again
    assert again["busfreq:meter"] == before["busfreq:meter"]
