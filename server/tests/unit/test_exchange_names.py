"""What an engine calls the elements of a case it reads from a written file.

Every element carries a value of its own, so which one an engine means by a key is read
from that value and not from the table under test.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tensa.core.wrapper import Wrapper
from tensa.engines.andes.case_doc import build_case_document
from tensa.engines.case_doc import CaseDocument, CaseDocumentError, validate_case_document
from tensa.engines.doc_matpower import write_matpower_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.exchange_names import (
    names_by_handle,
    names_in_file,
    renamed,
    reversed_names,
)


def _document() -> CaseDocument:
    """Keys that the records do not give: branches named the other way round and by an
    ordinal, two of one circuit, and ids no MATPOWER file has a place for."""
    def bus(number: int, kv: float, kind: str) -> dict[str, Any]:
        return {"key": f"bus:{number}", "number": number, "vn_kv": kv, "type": kind, "v_pu": 1.0}

    def branch(key: str, ends: tuple[int, int], ckt: str, x: float, **extra: Any) -> dict[str, Any]:
        return {
            "key": key, "from": ends[0], "to": ends[1], "ckt": ckt,
            "r_pu": 0.001, "x_pu": x, "b_pu": 0.0, "in_service": True, **extra,
        }

    ratio = {"rate_mva": 100.0, "vn_from_kv": 138.0, "vn_to_kv": 69.0, "tap": 1.02, "shift_deg": 0.0}
    return validate_case_document({
        "tensa_case": 1,
        "name": "names",
        "base_mva": 100.0,
        "freq_hz": 60.0,
        "buses": [bus(5, 69.0, "ref"), bus(6, 138.0, "pq"), bus(7, 69.0, "pv")],
        "lines": [
            branch("branch:5-7-1", (7, 5), "1", 0.11),
            branch("branch:5-7-BL", (5, 7), "BL", 0.12),
            branch("branch:5-7-BL~2", (5, 7), "BL", 0.13),
        ],
        "transformers": [
            branch("branch:5-6-1", (6, 5), "1", 0.21, **ratio),
            branch("branch:5-6-4", (6, 5), "4", 0.22, **ratio),
            # With charging and at its nominal ratio, a branch record in a RAW file.
            {**branch("branch:5-6-8", (6, 5), "8", 0.23, **ratio), "b_pu": 0.02, "tap": 1.0},
        ],
        "generators": [
            {"key": f"gen:{number}-{ident}", "bus": number, "id": ident, "p_mw": p,
             "v_set_pu": 1.0, "mbase_mva": 100.0, "in_service": True}
            for number, ident, p in ((5, "H", 10.0), (7, "3", 20.0), (7, "S", 30.0))
        ],
        "loads": [
            {"key": f"load:{number}-{ident}", "bus": number, "id": ident, "p_mw": p,
             "q_mvar": 1.0, "in_service": True}
            for number, ident, p in ((6, "7", 40.0),)
        ],
        "shunts": [],
        "dynamics": [],
        "events": [],
        "notes": [],
    })


@pytest.mark.parametrize("ending", ["raw", "m"])
def test_the_names_are_those_the_engine_gives(ending: str, tmp_path: Path) -> None:
    document = _document()
    path = tmp_path / f"case.{ending}"
    (write_raw_document if ending == "raw" else write_matpower_document)(document, path)
    names = names_in_file(document, path)
    wrapper = Wrapper(workspace=tmp_path)
    wrapper.load_case(path)
    read = build_case_document(wrapper)

    in_engine = {
        round(record.x_pu or 0.0, 6): record.key for record in (*read.lines, *read.transformers)
    }
    for record in (*document.lines, *document.transformers):
        assert names.get(record.key, record.key) == in_engine[round(record.x_pu or 0.0, 6)]
    for held, found in ((document.generators, read.generators), (document.loads, read.loads)):
        by_power = {round(row.p_mw or 0.0, 6): row.key for row in found}
        for row in held:
            assert names.get(row.key, row.key) == by_power[round(row.p_mw or 0.0, 6)]
    assert names["branch:5-6-1"] == "branch:6-5-1"
    if ending == "raw":
        assert "branch:5-7-BL" not in names and "gen:7-S" not in names
    else:
        assert names["gen:7-S"] == "gen:7-2"


def test_loads_of_one_bus_that_a_file_adds_up_are_not_named(tmp_path: Path) -> None:
    document = _document()
    second = document.loads[0].model_copy(update={"key": "load:6-8", "id": "8"})
    document = document.model_copy(update={"loads": [*document.loads, second]})
    write_matpower_document(document, tmp_path / "case.m")
    assert not any(key.startswith("load:") for key in names_in_file(document, tmp_path / "case.m"))


def test_a_file_of_another_case_is_refused(tmp_path: Path) -> None:
    document = _document()
    write_raw_document(document, tmp_path / "case.raw")
    fewer = document.model_copy(update={"lines": document.lines[1:]})
    with pytest.raises(CaseDocumentError, match="branches of the case"):
        names_in_file(fewer, tmp_path / "case.raw")


def test_every_place_a_key_can_stand_is_renamed_at_once() -> None:
    names = {"branch:5-6-1": "branch:5-6-2", "branch:5-6-2": "branch:5-6-1", "gen:7-S": "gen:7-2"}
    given = {
        "rows": [{"key": "branch:5-6-1"}, {"key": "branch:5-6-10"}],
        "series|branch:5-6-2": 1.0,
        "unit": "gen:7-S/exciter",
        "note": "branch:5-6-1, gen:7-S and branch:5-6-2.",
        "bus": "bus:7",
    }
    answer = renamed(given, names)
    assert answer == {
        "rows": [{"key": "branch:5-6-2"}, {"key": "branch:5-6-10"}],
        "series|branch:5-6-1": 1.0,
        "unit": "gen:7-2/exciter",
        "note": "branch:5-6-2, gen:7-2 and branch:5-6-1.",
        "bus": "bus:7",
    }
    assert renamed(answer, reversed_names(names)) == given


def test_a_file_with_the_engines_handles_is_matched_by_them() -> None:
    def rows(*keys: str) -> list[dict[str, Any]]:
        return [{"key": key, "model": "Line", "idx": i} for i, key in enumerate(keys)]

    assert names_by_handle(rows("branch:1-2-2", "branch:2-3-1"), rows("branch:1-2-1", "branch:2-3-1")) == {
        "branch:1-2-2": "branch:1-2-1"
    }


def test_a_key_of_what_an_engine_added_is_renamed_like_any_other() -> None:
    names = {
        "engine:andes:Bus:10": "bus:10",
        "engine:andes:Line:Line_1": "branch:4-10-1",
        "engine:andes:Line:Line_12": "branch:6-10-1",
        "bus:North End": "bus:3",
    }
    value = {
        "engine:andes:Line:Line_12": ["engine:andes:Bus:10", 1.0],
        "note": "engine:andes:Line:Line_1 runs from bus:North End to engine:andes:Bus:10.",
        "other": "engine:andes:Line:Line_123 and engine:andes:Bus:10-2",
    }
    there = renamed(value, names)
    assert there == {
        "branch:6-10-1": ["bus:10", 1.0],
        "note": "branch:4-10-1 runs from bus:3 to bus:10.",
        "other": value["other"],
    }
    assert renamed(there, reversed_names(names)) == value
