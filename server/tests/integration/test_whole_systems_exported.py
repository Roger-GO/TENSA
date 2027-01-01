"""Whole systems written in every format, opened again and studied: the results hold.

``tests/_whole.py`` makes the systems, with machines, controllers, converters, costs, limits and
loads that follow the voltage. What a format has a place for has to come back: the power flow of
the network, the modes of the machines where the format holds dynamic models, and the cheapest
dispatch where it holds costs. ANDES and VeraGrid write their own files, as an export does.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import cache
from pathlib import Path

import numpy as np
import pytest

from tensa.engines.case_doc import CaseDocument
from tensa.engines.export_formats import EXPORT_FORMATS
from tensa.engines.language.held import open_case
from tensa.engines.language.psse import write_records
from tensa.engines.open_file import read_case_file
from tests._alike import RUNTIMES, answers, apart, options_for, shares, states
from tests._engines import need, needs
from tests._whole import whole_system
from tests.integration.test_exports_reopen import _FORMATS, _holds, _without_constant_current

pytestmark = pytest.mark.integration

_SEEDS = range(5)


def _andes(form: str) -> Callable[[CaseDocument, Path], None]:
    def write(document: CaseDocument, path: Path) -> None:
        from tensa.core.wrapper import Wrapper

        wrapper = Wrapper(workspace=path.parent)
        wrapper.load_document(document)
        wrapper.save_case(form, str(path))

    return write


def _veragrid(document: CaseDocument, path: Path) -> None:
    need("veragrid")
    runtime = RUNTIMES["veragrid"]()
    state = runtime.make_state(None, None, None)
    given = {"document": document.model_dump(mode="json", by_alias=True)}
    runtime.dispatch(state, "load_exchange", given, None, None, None)
    runtime.dispatch(state, "export_case", {"path": str(path)}, None, None, None)


WRITERS = {
    **_FORMATS,
    "xlsx": ("andes.xlsx", _andes("xlsx")),
    "andes-json": ("andes.json", _andes("json")),
    "veragrid": ("case.veragrid", _veragrid),
}
_HOLD_DYNAMICS = ["tensa", "tensa-case", "psse", "xlsx", "andes-json"]
_HOLD_COSTS = ["tensa", "tensa-case", "matpower", "pandapower", "xlsx", "andes-json", "veragrid"]


def test_every_format_is_here() -> None:
    # Julia writes the last one, which tests/integration/test_sienna_case_builder.py holds.
    assert {*WRITERS, "sienna"} == {item.format for item in EXPORT_FORMATS}


def _open(seed: int) -> CaseDocument:
    """The system as TENSA has it once it is open, which is what an export writes."""
    return open_case(whole_system(seed)).document


def _case(form: str, seed: int) -> CaseDocument:
    document = _open(seed)
    return _without_constant_current(document) if form == "matpower" else document


def _again(form: str, document: CaseDocument, folder: Path) -> tuple[Path, list[Path]]:
    name, write = WRITERS[form]
    write(document, folder / name)
    if form != "psse":
        return folder / name, []
    dynamics = folder / "case.dyr"
    dynamics.write_text(write_records(document).text, encoding="utf-8")
    return folder / name, [dynamics]


@needs("pandapower")
@pytest.mark.parametrize("form", WRITERS)
@pytest.mark.parametrize("seed", _SEEDS)
def test_the_power_flow_holds(form: str, seed: int, tmp_path: Path) -> None:
    document = _case(form, seed)
    path, _beside = _again(form, document, tmp_path)
    # ANDES adds 1e-8 pu to every branch in its equations, and a file of it that has the voltages
    # it finds is as far from the case as that takes them.
    _holds(document, path, 1e-6 if form in ("xlsx", "andes-json") else 1e-8)


@cache
def _modes(seed: int) -> np.ndarray:
    return _modes_of(_open(seed))


def _modes_of(document: CaseDocument, folder: Path | None = None) -> np.ndarray:
    from tensa.core.wrapper import Wrapper

    wrapper = Wrapper(workspace=folder)
    wrapper.load_document(document, folder=None if folder is None else str(folder))
    assert wrapper.run_pflow(tolerance=1e-10).converged
    found = np.array([complex(value.real, value.imag) for value in wrapper.run_eig().eigenvalues])
    return np.asarray(found[np.lexsort((found.imag.round(6), found.real.round(6)))])


@pytest.mark.parametrize("form", _HOLD_DYNAMICS)
@pytest.mark.parametrize("seed", _SEEDS)
def test_the_modes_hold(form: str, seed: int, tmp_path: Path) -> None:
    path, beside = _again(form, _open(seed), tmp_path)
    ours, read = _modes(seed), _modes_of(read_case_file(path, beside).held.document, tmp_path)
    assert len(read) == len(ours)
    # Each to its nearest, since two that are equal can change places.
    nearest = np.array([np.min(np.abs(read - value)) for value in ours])
    assert np.max(nearest / np.maximum(1.0, np.abs(ours))) < 1e-4


@needs("pandapower")
@pytest.mark.parametrize("form", _HOLD_COSTS)
@pytest.mark.parametrize("seed", _SEEDS)
def test_the_cheapest_dispatch_holds(form: str, seed: int, tmp_path: Path) -> None:
    document = _case(form, seed)
    path, _beside = _again(form, document, tmp_path)
    read = read_case_file(path).held.document
    options = options_for(document, "opf_series")
    if form == "matpower":
        # It has the constant impedance of a load as a shunt, which no loading scales and which
        # is not counted as load.
        options = {name: [1.0] if value == [0.6, 0.8, 1.0, 0.9] else value for name, value in options.items()}
    told = {}
    for name, case in (("case", document), ("file", read)):
        folder = tmp_path / name
        folder.mkdir()
        engine = states(case, folder)["pandapower"]
        told[name] = answers({"pandapower": engine}, "opf_series", options)["pandapower"]
        assert not isinstance(told[name], Exception), told[name]
    if not told["case"]["converged"]:
        assert not told["file"]["converged"]
        return
    (comparison,) = apart(told).values()
    far = {name: found for name, found in shares(comparison).items() if found[0] > 1e-4}
    if form == "matpower":
        far.pop("steps.load_mw", None)
    assert far == {}
