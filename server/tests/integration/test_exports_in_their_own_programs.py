"""Exported files opened by the program they are for, with nothing of TENSA between.

The other tests of the exports read a file back with TENSA's own readers, so a writer and a
reader with the same mistake would agree. Here ANDES, pandapower and VeraGrid open the file by
themselves and solve it with their own power flow, and the voltage of every bus is the one
TENSA gives for the case. ``tests/_whole.py`` makes the systems.
"""

from __future__ import annotations

import cmath
import math
import re
import warnings
from collections.abc import Callable
from pathlib import Path

import pytest

from tensa.engines.case_doc import CaseDocument
from tensa.engines.doc_matpower import write_matpower_document
from tensa.engines.doc_raw import write_raw_document
from tests._engines import need
from tests.integration.test_whole_systems_exported import _again, _case

pytestmark = pytest.mark.integration

_SEEDS = range(5)
Voltages = dict[int, complex]


def _from_zero(document: CaseDocument) -> CaseDocument:
    """The case with 0 degrees at each reference: VeraGrid has no place for another angle."""
    units = [unit.model_copy(update={"angle_set_deg": None}) for unit in document.generators]
    buses = [bus.model_copy(update={"angle_deg": 0.0}) for bus in document.buses]
    return document.model_copy(update={"generators": units, "buses": buses})


def _as_programs_take_it(document: CaseDocument) -> CaseDocument:
    """The case on 100 MVA at 60 Hz, with no load that follows the voltage, no unit that gives a
    fixed reactive power and no letter in the id of a unit."""
    # The id a file has is the one in the key of the unit.
    renamed = re.sub(r"(gen:\d+-)[A-Za-z]\w*", r"\g<1>77", document.model_dump_json(by_alias=True))
    document = CaseDocument.model_validate_json(renamed)
    follows = {bus.number for bus in document.buses if bus.type == "pq"}
    return document.model_copy(
        update={
            "base_mva": 100.0,
            "freq_hz": 60.0,
            "loads": [load.model_copy(update={"zip": None}) for load in document.loads],
            "generators": [
                unit.model_copy(update={"in_service": unit.in_service and unit.bus not in follows})
                for unit in document.generators
            ],
        }
    )


def _solved(document: CaseDocument) -> Voltages:
    from tensa.core.wrapper import Wrapper

    wrapper = Wrapper(workspace=None)
    wrapper.load_document(document)
    found = wrapper.run_pflow(tolerance=1e-10)
    assert found.converged
    return {
        int(number): cmath.rect(v, found.bus_angles[number])
        for number, v in found.bus_voltages.items()
    }


def _andes(path: Path, beside: list[Path]) -> Voltages:
    import andes

    system = andes.load(
        str(path), addfile=str(beside[0]) if beside else None, setup=True, no_output=True, default_config=True
    )
    system.PFlow.config.tol = 1e-10
    assert system.PFlow.run()
    bus = system.Bus
    lit = zip(bus.idx.v, bus.v.v, bus.a.v, bus.u.v, strict=True)
    return {int(number): cmath.rect(v, a) for number, v, a, on in lit if on}


def _pandapower(path: Path, _beside: list[Path]) -> Voltages:
    import pandapower as pp

    net = pp.from_json(str(path))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        pp.runpp(net, calculate_voltage_angles=True, tolerance_mva=1e-8)
    return {
        int(number): cmath.rect(row.vm_pu, math.radians(row.va_degree))
        for number, row in net.res_bus.iterrows()
        if not math.isnan(row.vm_pu)
    }


def _veragrid(path: Path, _beside: list[Path]) -> Voltages:
    import VeraGridEngine.api as vg

    grid = vg.open_file(str(path))
    solved = vg.power_flow(grid, vg.PowerFlowOptions(tolerance=1e-10))
    return {
        int(bus.code or bus.name): complex(v)
        for bus, v in zip(grid.buses, solved.voltage, strict=True)
        if abs(v) > 0.0
    }


#: The program that opens a format, and what it opens it with.
_PROGRAMS: dict[tuple[str, str], Callable[[Path, list[Path]], Voltages]] = {
    ("xlsx", "andes"): _andes,
    ("andes-json", "andes"): _andes,
    ("pandapower", "pandapower"): _pandapower,
    ("veragrid", "veragrid"): _veragrid,
}
_AS_TEXT = {"psse": write_raw_document, "matpower": write_matpower_document}


def _apart(ours: Voltages, theirs: Voltages) -> float:
    """The largest difference of a voltage. A program can list a bus that is out of service."""
    assert ours.keys() <= theirs.keys()
    return max(abs(theirs[number] - v) for number, v in ours.items())


@pytest.mark.parametrize("seed", _SEEDS)
@pytest.mark.parametrize(("form", "program"), _PROGRAMS)
def test_a_program_finds_the_voltages_of_the_case(form: str, program: str, seed: int, tmp_path: Path) -> None:
    need(program)
    document = _case(form, seed)
    if program == "veragrid":
        document = _from_zero(document)
    path, beside = _again(form, document, tmp_path)
    assert _apart(_solved(document), _PROGRAMS[form, program](path, beside)) < 1e-5


@pytest.mark.parametrize("seed", _SEEDS)
@pytest.mark.parametrize("plain", [False, True])
@pytest.mark.parametrize("program", ["ANDES", "VeraGrid"])
@pytest.mark.parametrize("form", _AS_TEXT)
def test_a_text_file_says_when_a_program_reads_another_system(
    form: str, program: str, plain: bool, seed: int, tmp_path: Path
) -> None:
    """Said where the voltages differ, and not said where they are the same."""
    need(program.lower())
    document = _from_zero(_case(form, seed))
    if plain:
        document = _as_programs_take_it(document)
    notes = _AS_TEXT[form](document, tmp_path / "written")
    said = any(note.startswith(f"{program} reads another system") for note in notes)
    path, beside = _again(form, document, tmp_path)
    try:
        found = {"ANDES": _andes, "VeraGrid": _veragrid}[program](path, beside)
        same = _apart(_solved(document), found) < 1e-6
    except ValueError:
        same = False
    assert same is not said
    assert same or not plain
