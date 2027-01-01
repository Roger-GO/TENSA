"""Every file TENSA writes of a case is opened again and solved, and gives the case back.

The measure is the case that was written and no engine's own answer: the voltages found in the
file that was read are put in the equations of the case (``left_over``), and what flows through
each branch is compared with what the case has there.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tensa.core.examples import _andes_cases_dir
from tensa.engines.case_doc import CaseDocument
from tensa.engines.doc_matpower import write_matpower_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.language.held import open_case
from tensa.engines.language.saved import save_workbook
from tensa.engines.open_file import read_case_file
from tensa.engines.pandapower.network import build_network
from tests._engines import need, needs
from tests._varied import branch_ends, left_over, solved, varied_document

pytestmark = pytest.mark.integration

_CLOSE_PU = 1e-8
_EXAMPLES = Path(__file__).parents[2] / "src" / "tensa" / "examples" / "cases"
_REAL = (
    "ieee14/ieee14.raw",
    "ieee39/ieee39.raw",
    "matpower/case118.m",
    "RTS-GMLC.RAW",
    "pglib_opf_case24_ieee_rts.m",
    "case89pegase.m",
)
_SEEDS = range(6)


def _raw(document: CaseDocument, path: Path) -> None:
    write_raw_document(document, path)


def _matpower(document: CaseDocument, path: Path) -> None:
    write_matpower_document(document, path)


def _workbook(document: CaseDocument, path: Path) -> None:
    save_workbook(open_case(document), path)


def _json(document: CaseDocument, path: Path) -> None:
    path.write_text(json.dumps(document.model_dump(mode="json", by_alias=True)), encoding="utf-8")


def _pandapower(document: CaseDocument, path: Path) -> None:
    need("pandapower")
    import pandapower as pp

    from tensa.engines.pandapower.write import network_for_file

    pp.to_json(network_for_file(document)[0], str(path))


_FORMATS: dict[str, tuple[str, Callable[[CaseDocument, Path], None]]] = {
    "tensa": ("case.xlsx", _workbook),
    "tensa-case": ("case.tensa.json", _json),
    "psse": ("case.raw", _raw),
    "matpower": ("case.m", _matpower),
    "pandapower": ("case.json", _pandapower),
}


def _real(name: str) -> CaseDocument:
    cases = _andes_cases_dir()
    assert cases is not None
    path = _EXAMPLES / name
    return read_case_file(path if path.exists() else cases / name).held.document


def _voltages(document: CaseDocument) -> dict[int, complex]:
    """The voltages pandapower finds, by bus number, where there are any."""
    found = solved(build_network(document).net)
    return {number: voltage for number, voltage in found.items() if voltage == voltage}


def _through(document: CaseDocument, voltages: dict[int, complex]) -> dict[tuple[int, int], complex]:
    """What the series elements between two buses carry together, per unit."""
    found: dict[tuple[int, int], complex] = {}
    for branch in (*document.lines, *document.transformers):
        ends = (branch.from_bus, branch.to_bus)
        if branch.in_service and all(bus in voltages for bus in ends):
            transfer = branch_ends(document, branch)[1]
            flow = voltages[ends[0]] * (transfer * voltages[ends[1]]).conjugate()
            found[ends] = found.get(ends, 0j) + flow
    return found


def _holds(written: CaseDocument, path: Path, close_pu: float = _CLOSE_PU) -> CaseDocument:
    """``path`` read and solved, held to ``written``."""
    read = read_case_file(path).held.document
    voltages = _voltages(read)
    assert left_over(written, voltages) < close_pu
    of_file, of_case = _through(read, voltages), _through(written, _voltages(written))
    assert of_file.keys() == of_case.keys()
    assert max((abs(of_file[ends] - of_case[ends]) for ends in of_case), default=0.0) < close_pu
    return read


def _without_constant_current(document: CaseDocument) -> CaseDocument:
    """The loads with their constant-current part as constant power: MATPOWER has no other place."""
    loads: list[Any] = []
    for load in document.loads:
        if load.zip is not None:
            shares = {
                name: [part[0], 0.0, part[1] + part[2]]
                for name, part in (("p", load.zip.p), ("q", load.zip.q))
            }
            load = load.model_copy(update={"zip": load.zip.model_copy(update=shares)})
        loads.append(load)
    return document.model_copy(update={"loads": loads})


@needs("pandapower")
@pytest.mark.parametrize("form", _FORMATS)
@pytest.mark.parametrize("seed", _SEEDS)
def test_a_varied_case_comes_back(form: str, seed: int, tmp_path: Path) -> None:
    """Bases other than 100 MVA, parallel circuits, phase shifters, conductance to earth, loads
    that follow the voltage, elements out of service and values nobody gave."""
    document = varied_document(seed)
    if form == "matpower":
        document = _without_constant_current(document)
    name, write = _FORMATS[form]
    write(document, tmp_path / name)
    read = _holds(document, tmp_path / name)
    if form != "matpower":
        assert {bus.key for bus in read.buses} == {bus.key for bus in document.buses}
        assert {unit.key for unit in read.generators} == {unit.key for unit in document.generators}
        assert {load.key for load in read.loads} == {load.key for load in document.loads}


@needs("pandapower")
@pytest.mark.parametrize("form", _FORMATS)
@pytest.mark.parametrize("name", _REAL)
def test_a_published_case_comes_back(form: str, name: str, tmp_path: Path) -> None:
    document = _real(name)
    file, write = _FORMATS[form]
    write(document, tmp_path / file)
    _holds(document, tmp_path / file)


@pytest.mark.parametrize("form", ["tensa", "tensa-case"])
@pytest.mark.parametrize("seed", _SEEDS)
def test_tensas_own_files_hold_all_of_it(form: str, seed: int, tmp_path: Path) -> None:
    document = varied_document(seed)
    name, write = _FORMATS[form]
    write(document, tmp_path / name)
    read = read_case_file(tmp_path / name).held.document

    def said(of: CaseDocument) -> dict[str, Any]:
        whole = of.model_dump(mode="json", by_alias=True)
        whole["ext"].pop("workbook", None)
        return whole

    assert said(read) == said(document)
