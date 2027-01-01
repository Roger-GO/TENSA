"""What a file comes back without is named by the export that wrote it.

A format holds less than a case does. The writer says what it leaves out, in its notes, and the
file read back says what it did leave out. Here the second is held to the first, for the systems
of ``tests/_whole.py``, so a value cannot go without a word, whether the writer or the reader of
the file loses it.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from tensa.engines.case_doc import CaseDocument
from tensa.engines.doc_matpower import write_matpower_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.language import kinds
from tensa.engines.language.differences import SECTIONS, differences
from tensa.engines.language.held import open_case
from tensa.engines.left_out import BOOKKEEPING, starts_from_another_state
from tensa.engines.open_file import read_case_file
from tensa.engines.to_earth import TO_EARTH
from tests._alike import RUNTIMES
from tests._dynamic_kinds import network
from tests._engines import need
from tests._whole import whole_system

pytestmark = pytest.mark.integration


def _pandapower(document: CaseDocument, path: Path) -> list[str]:
    need("pandapower")
    import pandapower as pp

    from tensa.engines.pandapower.write import network_for_file

    network, notes = network_for_file(document)
    pp.to_json(network, str(path))
    return notes


def _veragrid(document: CaseDocument, path: Path) -> list[str]:
    need("veragrid")
    runtime = RUNTIMES["veragrid"]()
    state = runtime.make_state(None, None, None)
    given = {"document": document.model_dump(mode="json", by_alias=True)}
    loaded = runtime.dispatch(state, "load_exchange", given, None, None, None)
    answer = runtime.dispatch(state, "export_case", {"path": str(path)}, None, None, None)
    return [*(loaded or {}).get("notes", []), *(answer or {}).get("notes", [])]


_WRITERS: dict[str, tuple[str, Callable[[CaseDocument, Path], list[str]]]] = {
    "psse": ("case.raw", write_raw_document),
    "matpower": ("case.m", write_matpower_document),
    "pandapower": ("case.json", _pandapower),
    "veragrid": ("case.veragrid", _veragrid),
}

#: The words a note has for a field, any of them. A field that is not here has to come back.
_SAID = {
    "area": ("areas",),
    "zone": ("zones",),
    "owner": ("owner",),
    "name": ("names of",),
    "rate_b_mva": ("rates B and C",),
    "rate_c_mva": ("rates B and C",),
    "angle_min_deg": ("limits of the angle across",),
    "angle_max_deg": ("limits of the angle across",),
    "zip": ("follow the voltage", "constant power only", "constant power in a simulation", "power is zero"),
    "angle_set_deg": ("the angle a unit holds", "the angle generators at a reference bus hold"),
    "op.cost": ("cost curves",),
    "op.startup_usd": ("starting and stopping",),
    "op.min_up_h": ("shortest times",),
    "op.min_down_h": ("shortest times",),
    "op.ramp_up_mw_per_min": ("how fast generators",),
    "op.ramp_down_mw_per_min": ("how fast generators",),
    "op.initial": ("commitment start",),
    "mbase_mva": ("MVA base",),
    "rated_power_factor": ("rated power factors",),
    "r_source_pu": ("source",),
    "x_source_pu": ("source",),
    "x_subtransient_pu": ("subtransient",),
    # What stands for no limit.
    "q_min_mvar": ("reactive limits at the set value",),
    "q_max_mvar": ("reactive limits at the set value",),
}


def _lost(case: Any, file: Any, at: str = "") -> Iterator[str]:
    """The fields the case gives and the file does not."""
    if isinstance(case, dict) and (file is None or isinstance(file, dict)):
        for name, value in case.items():
            yield from _lost(value, (file or {}).get(name), f"{at}.{name}" if at else name)
    elif case is not None and file is None:
        yield at


@pytest.mark.parametrize("form", _WRITERS)
@pytest.mark.parametrize("seed", range(6))
def test_what_a_file_comes_back_without_is_named(form: str, seed: int, tmp_path: Path) -> None:
    document = open_case(whole_system(seed)).document
    name, write = _WRITERS[form]
    notes = " ".join(write(document, tmp_path / name))
    read = read_case_file(tmp_path / name).held.document
    records = {one.key: one for section in SECTIONS for one in getattr(document, section)}

    unsaid = []
    for found in differences(document, read):
        if found.section == "devices" or found.field == "":
            continue
        for field in _lost(found.case, found.file, found.field):
            unit = records[found.key]
            if field.startswith("op.initial") and not starts_from_another_state(unit):
                continue
            # A machine of the classical model has one reactance, which is both.
            if field == "x_source_pu" and unit.x_source_pu == unit.x_subtransient_pu:
                continue
            words = next((said for start, said in _SAID.items() if field.startswith(start)), ())
            if not any(word in notes for word in words):
                unsaid.append((found.key, field, found.case))
    assert unsaid == []


@pytest.mark.parametrize("seed", range(3))
def test_a_matpower_file_says_only_what_it_says(seed: int, tmp_path: Path) -> None:
    """Names and ratings are the file's own, and what it has no column for is not given."""
    document = open_case(whole_system(seed)).document
    write_matpower_document(document, tmp_path / "case.m")
    read = read_case_file(tmp_path / "case.m").held.document
    assert {bus.key: bus.name for bus in read.buses} == {bus.key: bus.name for bus in document.buses}
    base = document.base_mva or 100.0
    rated = sorted((unit.bus, unit.mbase_mva or base) for unit in document.generators)
    assert sorted((unit.bus, unit.mbase_mva) for unit in read.generators) == rated
    for unit in read.generators:
        assert (unit.name, unit.r_source_pu, unit.x_source_pu) == (None, None, None)
    assert {one.name for one in (*read.lines, *read.transformers, *read.loads, *read.shunts)} <= {None}


#: Each kind of network record: the model the catalogue has its further parameters under. A bus
#: and a shunt have a field for each of theirs.
_MORE = {"lines": "Line", "transformers": "Line", "generators": "PV", "loads": "PQ"}
#: The parameters a record has a field for, in the field's own unit.
_IN_A_FIELD = {
    "Sn", "Vn", "Vn1", "Vn2", "fn", "p0", "q0", "v0", "pmax", "pmin", "qmax", "qmin", "ra", "xs",
    "r", "x", "b", "g", "tap", "phi", "rate_a", "rate_b", "rate_c",
}


def _off_its_default(item: dict[str, Any]) -> Any:
    if item["type"] == "text":
        return "some text"
    default = item["default"] if isinstance(item["default"], int | float) else 0.0
    return 1 - int(default) if item["type"] == "flag" else default + 1.0


@pytest.mark.parametrize("form", _WRITERS)
@pytest.mark.parametrize("section", _MORE)
def test_every_further_parameter_of_a_record_comes_back_or_is_named(
    form: str, section: str, tmp_path: Path
) -> None:
    """The parameters of the catalogue that a record has no field for, on the last record."""
    document = open_case(whole_system(1)).document
    records = getattr(document, section)
    assert records, section
    given = {
        name: _off_its_default(item)
        for name, item in kinds()[_MORE[section]]["params"].items()
        if item["type"] != "reference" and name not in {"u", "name", *BOOKKEEPING}
        # An admittance to earth goes in as shunts at the buses, which carry the same current.
        and name not in _IN_A_FIELD.union(TO_EARTH)
    }
    changed = records[-1].model_copy(update={"more": given})
    document = document.model_copy(update={section: [*records[:-1], changed]})
    file, write = _WRITERS[form]
    words = set(" ".join(write(document, tmp_path / file)).replace(",", " ").split())
    read = {one.key: one for one in getattr(read_case_file(tmp_path / file).held.document, section)}
    back = read[changed.key].more if changed.key in read else {}
    assert [name for name in given if back.get(name) != given[name] and name not in words] == []


@pytest.mark.parametrize("form", ["matpower", "pandapower"])
def test_every_model_a_file_of_the_network_lacks_is_named(form: str, tmp_path: Path) -> None:
    file, write = _WRITERS[form]
    silent = []
    for kind, item in kinds().items():
        if not item.get("psse") or kind == "STBSVC":
            continue
        document = network(kind)
        if not any(kind in note for note in write(document, tmp_path / file)):
            silent.append(kind)
    assert silent == []
