"""The case can be changed after a run as before it, in every way it can be changed at all.

A run sets the engine's System up, and ANDES takes nothing more on one that is. The case is
TENSA's own document, so a change builds the System again: nothing has to be reset, nothing
that was edited or scheduled before is lost, and the next run is of the changed case. What each
of these holds is that the answer after "run, change, run" is the one "change, run" gives.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import andes
import pytest

from tensa.core.disturbance import FaultSpec, ToggleSpec
from tensa.core.errors import (
    CpfPrerequisiteError,
    EigPrerequisiteError,
    ElementNotFoundError,
    ElementValidationError,
)
from tensa.core.wrapper import Wrapper

CASES = Path(andes.__file__).parent / "cases"


def _open(tmp_path: Path, *files: str) -> Wrapper:
    copied = [Path(shutil.copy(CASES / file, tmp_path)) for file in files]
    wrapper = Wrapper(workspace=tmp_path, session_id="after")
    wrapper.load_case(copied[0], addfiles=[str(file) for file in copied[1:]] or None)
    return wrapper


@pytest.fixture
def kundur(tmp_path: Path) -> Wrapper:
    return _open(tmp_path, "kundur/kundur_full.xlsx")


def _voltages(wrapper: Wrapper) -> dict[Any, float]:
    result = wrapper.run_pflow()
    assert result.converged
    return result.bus_voltages


def _first(wrapper: Wrapper, model: str) -> Any:
    ss = wrapper._ss
    assert ss is not None
    return getattr(ss, model).idx.v[0]


def _run(wrapper: Wrapper, what: str) -> None:
    if what == "pflow":
        assert wrapper.run_pflow().converged
    elif what == "tds":
        assert wrapper.run_tds(tf=0.5).converged
    elif what == "eig":
        assert wrapper.run_eig().mode_count > 0
    else:
        wrapper.compute_connectivity()


@pytest.mark.parametrize("ran", ["pflow", "tds", "eig", "connectivity"])
def test_an_edit_after_a_run_gives_what_the_edit_before_it_gives(tmp_path: Path, ran: str) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    after = _open(tmp_path / "a", "kundur/kundur_full.xlsx")
    before = _open(tmp_path / "b", "kundur/kundur_full.xlsx")
    load = _first(after, "PQ")
    _run(after, ran)
    for wrapper in (after, before):
        assert wrapper.edit_element("PQ", load, {"p0": 9.0}).params["p0"] == 9.0
    changed = _voltages(before)
    assert _voltages(after) == pytest.approx(changed, abs=1e-12)
    assert changed != pytest.approx(_voltages(_open(tmp_path, "kundur/kundur_full.xlsx")), abs=1e-6)


def test_every_change_can_be_made_after_a_run_and_taken_back(kundur: Wrapper) -> None:
    was = _voltages(kundur)
    ss = kundur._ss
    assert ss is not None
    bus = ss.PQ.bus.v[0]
    kundur.add_element("PQ", {"idx": "PQ_new", "bus": bus, "p0": 1.0, "q0": 0.2, "Vn": 230.0})
    with_load = _voltages(kundur)
    assert with_load != pytest.approx(was, abs=1e-6)
    kundur.delete_element("PQ", "PQ_new")
    assert _voltages(kundur) == pytest.approx(was, abs=1e-9)
    kundur.undo_last_edit()
    assert _voltages(kundur) == pytest.approx(with_load, abs=1e-9)
    kundur.undo_last_edit()
    assert _voltages(kundur) == pytest.approx(was, abs=1e-9)
    kundur.redo_edit()
    assert _voltages(kundur) == pytest.approx(with_load, abs=1e-9)


def test_the_edits_made_before_a_run_stay_through_a_change_after_it(kundur: Wrapper) -> None:
    load = _first(kundur, "PQ")
    kundur.edit_element("PQ", load, {"p0": 9.0})
    _voltages(kundur)
    kundur.add_disturbance(FaultSpec(bus_idx=_first(kundur, "Bus"), tf=1.0, tc=1.1, xf=0.01))
    ss = kundur._ss
    assert ss is not None
    assert ss.PQ.p0.v[0] == 9.0


def test_a_disturbance_after_a_run_joins_the_ones_before_it(kundur: Wrapper) -> None:
    bus, line = _first(kundur, "Bus"), _first(kundur, "Line")
    of_the_case = 1  # kundur_full trips a line of its own
    kundur.add_disturbance(FaultSpec(bus_idx=bus, tf=0.1, tc=0.15, xf=0.1))
    _run(kundur, "tds")
    kundur.add_disturbance(ToggleSpec(model="Line", dev_idx=line, t=0.3))
    ss = kundur._ss
    assert ss is not None
    assert (ss.Fault.n, ss.Toggle.n) == (1, of_the_case + 1)
    assert [spec.kind for spec in kundur.list_disturbances()] == ["fault", "toggle"]
    _run(kundur, "tds")
    kundur.clear_disturbances()
    ss = kundur._ss
    assert ss is not None
    assert (ss.Fault.n, ss.Toggle.n) == (0, of_the_case)
    assert kundur.list_disturbances() == []


def test_a_change_that_is_refused_leaves_the_run_and_its_results(kundur: Wrapper) -> None:
    assert kundur.run_eig().mode_count > 0
    ss = kundur._ss
    with pytest.raises(ElementNotFoundError):
        kundur.edit_element("PQ", "no such load", {"p0": 1.0})
    with pytest.raises(ElementValidationError):
        kundur.edit_element("PQ", _first(kundur, "PQ"), {"p0": "much"})
    assert kundur._ss is ss
    assert kundur.eig_participation(0) is not None


def test_a_power_flow_can_follow_an_eigenvalue_analysis_and_a_run(kundur: Wrapper) -> None:
    was = _voltages(kundur)
    for ran in ("eig", "tds"):
        _run(kundur, ran)
        assert _voltages(kundur) == pytest.approx(was, abs=1e-9)
    # An initialisation is of the case as it stands, however often it is asked for.
    assert kundur.init_tds().test_ok is kundur.init_tds().test_ok


def test_an_analysis_of_a_changed_case_starts_from_its_own_power_flow(kundur: Wrapper) -> None:
    kundur.run_pflow(tolerance=1e-9)
    first = kundur.run_eig()
    machine = _first(kundur, "GENROU")
    kundur.edit_element("GENROU", machine, {"M": 6.0})
    second = kundur.run_eig()
    assert max(abs(a.real - b.real) for a, b in zip(first.eigenvalues, second.eigenvalues, strict=True)) > 1e-3
    asked = kundur._pflow_settings
    assert asked is not None
    assert asked[1].tolerance == 1e-9
    kundur.edit_element("PQ", _first(kundur, "PQ"), {"p0": 9.0})
    assert len(kundur.run_cpf().lambdas) > 1


def test_a_case_that_does_not_solve_is_refused_with_the_reason(kundur: Wrapper) -> None:
    kundur.edit_element("PQ", _first(kundur, "PQ"), {"p0": 500.0})
    for run, refusal in ((kundur.run_eig, EigPrerequisiteError), (kundur.run_cpf, CpfPrerequisiteError)):
        with pytest.raises(refusal, match="does not converge"):
            run()
    # Put right, it runs: the failed attempt left nothing behind.
    kundur.undo_last_edit()
    assert kundur.run_eig().mode_count > 0


def test_a_reload_goes_back_to_the_file_or_only_to_before_the_run(kundur: Wrapper) -> None:
    load = _first(kundur, "PQ")
    kundur.edit_element("PQ", load, {"p0": 9.0})
    kundur.add_disturbance(FaultSpec(bus_idx=_first(kundur, "Bus"), tf=1.0, tc=1.1, xf=0.01))
    _voltages(kundur)
    kept = kundur.reload_case(keep_edits=True)
    assert (kept.state, kundur.list_disturbances()) == ("pre-setup", [])
    assert next(e for e in kept.loads if e.idx == load).params["p0"] == 9.0
    kundur.undo_last_edit()
    kundur.redo_edit()
    back = kundur.reload_case()
    assert next(e for e in back.loads if e.idx == load).params["p0"] != 9.0
    with pytest.raises(ElementValidationError, match="no edits to undo"):
        kundur.undo_last_edit()


def test_a_sweep_is_of_the_case_with_its_edits(kundur: Wrapper) -> None:
    load = _first(kundur, "PQ")
    kundur.edit_element("PQ", load, {"p0": 9.0})
    other = Wrapper()
    other.adopt_sweep_source(kundur.sweep_source())
    other.reload_case(keep_edits=True)
    ss = other._ss
    assert ss is not None
    assert ss.PQ.p0.v[0] == 9.0
