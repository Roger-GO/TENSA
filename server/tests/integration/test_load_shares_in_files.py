"""A load the case says nothing of stays one through every file, and one it gives shares keeps them.

A run takes the two differently (``tensa.engines.load_shares``), and to a power flow a load with no
shares and one the case says is constant power are the same. So each format that can be written is
written here and read back, and what a format cannot tell apart has to be said in the notes of the
export.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tensa.engines.case_doc import CaseDocument, LoadRecord
from tensa.engines.doc_matpower import write_matpower_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.export_formats import EXPORT_FORMATS
from tensa.engines.language.held import open_case
from tensa.engines.language.psse import write_records
from tensa.engines.language.saved import save_workbook
from tensa.engines.open_file import read_case_file
from tensa.engines.registry import load_runtime
from tests._engines import needs
from tests._load_laws import SHARES, modes, system

pytestmark = pytest.mark.integration

UNSAID, SHARED, CONSTANT, NOTHING_DRAWN = "load:3-1", "load:4-1", "load:2-1", "load:1-1"
_POWER = {"p": [0.0, 0.0, 1.0], "q": [0.0, 0.0, 1.0]}
_LOADS = {
    UNSAID: (70.0, 30.0, None),
    SHARED: (20.0, 10.0, SHARES),
    CONSTANT: (30.0, 10.0, _POWER),
    # An active power of zero has no parts a file could show the shares of.
    NOTHING_DRAWN: (0.0, 5.0, SHARES),
}


def _case() -> CaseDocument:
    loads = [
        {"key": key, "bus": int(key[5]), "id": key[7:], "p_mw": p, "q_mvar": q, "zip": shares}
        for key, (p, q, shares) in _LOADS.items()
    ]
    return open_case(system(loads=loads)).document


def _by_engine(engine: str) -> Callable[[CaseDocument, Path], list[str]]:
    def write(document: CaseDocument, path: Path) -> list[str]:
        runtime = load_runtime(engine)
        state = runtime.make_state(str(path.parent), "files", None)
        given = document.model_dump(mode="json", by_alias=True)
        asked: dict[str, Any] = {"path": str(path)}
        said: dict[str, Any] = {}
        if engine == "sienna":
            asked["document"] = given
        else:
            said = runtime.dispatch(state, "load_exchange", {"document": given}, None, None, None) or {}
        answer = runtime.dispatch(state, "export_case", asked, None, None, None)
        return [*said.get("notes", []), *answer["notes"]]

    return write


def _sienna(document: CaseDocument, path: Path) -> list[str]:
    from tensa.engines.sienna.state import SiennaState

    state = SiennaState(workspace=str(path.parent), session_id="files", owner_pid=None)
    return state.write_system(document, path)


def _andes(document: CaseDocument, path: Path) -> list[str]:
    from tensa.core.wrapper import Wrapper

    wrapper = Wrapper(workspace=path.parent)
    wrapper.load_document(document)
    wrapper.save_case(path.suffix[1:], str(path))  # type: ignore[arg-type]
    return []


def _psse(document: CaseDocument, path: Path) -> list[str]:
    path.with_suffix(".dyr").write_text(write_records(document).text, encoding="utf-8")
    return write_raw_document(document, path)


def _workbook(document: CaseDocument, path: Path) -> list[str]:
    save_workbook(open_case(document), path)
    return []


def _document(document: CaseDocument, path: Path) -> list[str]:
    path.write_text(json.dumps(document.model_dump(mode="json", by_alias=True)), encoding="utf-8")
    return []


#: By format, the file, its writer and whether it tells constant power from nothing said.
_FILES: dict[str, tuple[str, Callable[[CaseDocument, Path], list[str]], bool]] = {
    "tensa": ("case.xlsx", _workbook, True),
    "tensa-case": ("case.tensa.json", _document, True),
    "xlsx": ("case.xlsx", _andes, True),
    "andes-json": ("case.json", _andes, True),
    "sienna": ("case.json", _sienna, True),
    "psse": ("case.raw", _psse, False),
    "veragrid": ("case.veragrid", _by_engine("veragrid"), False),
    "pandapower": ("case.json", _by_engine("pandapower"), False),
    "matpower": ("case.m", write_matpower_document, False),
}
#: The formats whose files bring no dynamic models back.
_NETWORK_ONLY = ("matpower", "pandapower", "veragrid")
_NEEDS = {"veragrid": "VeraGridEngine", "pandapower": "pandapower"}
FORMATS = [
    pytest.param(name, marks=[pytest.mark.sienna, needs("sienna")]) if name == "sienna" else name
    for name in _FILES
]


def _through(form: str, folder: Path) -> tuple[CaseDocument, list[str]]:
    pytest.importorskip("andes")
    if form in _NEEDS:
        pytest.importorskip(_NEEDS[form])
    name, write, _ = _FILES[form]
    path = folder / name
    notes = write(_case(), path)
    beside = path.with_suffix(".dyr")
    return read_case_file(path, [beside] if beside.exists() else None).held.document, notes


def test_every_format_is_here() -> None:
    assert set(_FILES) == {item.format for item in EXPORT_FORMATS}


@pytest.mark.parametrize("form", FORMATS)
def test_a_load_comes_back_with_what_the_case_says_of_it(form: str, tmp_path: Path) -> None:
    read, notes = _through(form, tmp_path)
    loads: dict[str, LoadRecord] = {load.key: load for load in read.loads}
    told = " ".join(notes)
    # MATPOWER has one load for a bus, so what is at one bus is one there.
    if form != "matpower":
        assert loads[UNSAID].zip is None
        shared = loads[SHARED].zip
        assert shared is not None
        assert shared.p == pytest.approx(SHARES["p"], abs=1e-9)
        assert shared.q == pytest.approx(SHARES["q"], abs=1e-9)
    else:
        assert all(load.zip is None for load in read.loads)

    stated = "the statement that loads are constant power in a simulation too"
    if _FILES[form][2]:
        assert loads[CONSTANT].zip is not None
        assert loads[CONSTANT].zip.constant_power()
        assert stated not in told
    else:
        said = next(note for note in notes if stated in note)
        assert CONSTANT in said
        assert not any(key in said for key in (UNSAID, SHARED, NOTHING_DRAWN))
    kept = loads[NOTHING_DRAWN].zip if NOTHING_DRAWN in loads else None
    if kept is None or kept.p != pytest.approx(SHARES["p"], abs=1e-9):
        assert any("whose power is zero" in note and NOTHING_DRAWN in note for note in notes)


@pytest.mark.parametrize("form", [name for name in FORMATS if name not in _NETWORK_ONLY])
def test_the_case_read_back_has_the_eigenvalues_of_the_case(form: str, tmp_path: Path) -> None:
    """Of every format that holds the dynamic models. Where the file cannot say that a load is
    constant power, those of the case without the statement, as the note says."""
    read, _ = _through(form, tmp_path)
    case = _case()
    unstated = case.model_copy(
        update={
            "loads": [
                load.model_copy(update={"zip": None}) if load.key == CONSTANT else load
                for load in case.loads
            ]
        }
    )
    folders = [tmp_path / name for name in ("one", "other", "back")]
    for folder in folders:
        folder.mkdir()
    whole, without = (modes("andes", one, folder, None)[0] for one, folder in zip((case, unstated), folders, strict=False))
    assert max(abs(a - b) for a, b in zip(whole, without, strict=True)) > 0.05
    back = modes("andes", read, folders[2], None)[0]
    expected = whole if _FILES[form][2] else without
    assert max(abs(a - b) for a, b in zip(back, expected, strict=True)) < 1e-4
