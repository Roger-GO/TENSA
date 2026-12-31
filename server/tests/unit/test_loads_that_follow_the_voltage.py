"""A load that varies with the voltage draws the same in ANDES as the case says it does."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tensa.core.wrapper import Wrapper
from tensa.engines.andes.loads import MOST_ROUNDS
from tensa.engines.case_doc import CaseDocument, validate_case_document
from tensa.engines.pandapower.runtime import pandapower_runtime
from tests._whole import whole_system


def _varying(seed: int, more: float = 1.0) -> CaseDocument:
    """A generated system whose every load is part impedance, part current, part power."""
    document = whole_system(seed)
    told = document.model_dump(mode="json", by_alias=True)
    for number, load in enumerate(told["loads"]):
        load["p_mw"] = (load["p_mw"] or 0.0) * more
        load["q_mvar"] = (load["q_mvar"] or 0.0) * more
        load["zip"] = {
            "p": [[0.5, 0.3, 0.2], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]][number % 3],
            "q": [[0.2, 0.2, 0.6], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]][number % 3],
        }
    return validate_case_document(told)


def _wrapper(document: CaseDocument, folder: Path) -> Wrapper:
    wrapper = Wrapper(workspace=folder)
    wrapper.load_document(document)
    return wrapper


@pytest.mark.parametrize("seed", range(6))
def test_andes_finds_the_voltages_of_an_engine_that_solves_the_dependence(
    seed: int, tmp_path: Path
) -> None:
    document = _varying(seed)
    wrapper = _wrapper(document, tmp_path)
    ours = wrapper.run_pflow(tolerance=1e-9)
    assert ours.converged
    other_engine = pandapower_runtime()
    state = other_engine.make_state(None, None, None)

    def ask(op: str, args: dict[str, Any]) -> Any:
        return other_engine.dispatch(state, op, args, None, None, None)

    ask("load_exchange", {"document": document.model_dump(mode="json", by_alias=True)})
    theirs = ask("run_pflow", {"tolerance": 1e-9})
    keys = {str(idx): wrapper.keys().key_of("Bus", idx) for idx in ours.bus_voltages}
    found = {keys[str(idx)]: v for idx, v in ours.bus_voltages.items()}
    other = {theirs["keys"]["bus"][str(idx)]: v for idx, v in theirs["bus_voltages"].items()}
    assert set(other) <= set(found)
    off = {bus.key for bus in document.buses if not bus.in_service}
    for key, v in other.items():
        if key in off:
            continue
        assert found[key] == pytest.approx(v, abs=1e-6), key


def test_each_load_draws_what_the_case_says_at_its_voltage(tmp_path: Path) -> None:
    document = _varying(0)
    wrapper = _wrapper(document, tmp_path)
    solved = wrapper.run_pflow(tolerance=1e-9)
    volts = {int(str(idx)): v for idx, v in solved.bus_voltages.items()}
    drawn = {wrapper.keys().key_of("PQ", idx): value for idx, value in solved.load_consumption.items()}
    seen = 0
    for load in document.loads:
        if not load.in_service or load.zip is None:
            continue
        v = volts[load.bus]
        for name, whole, (z, i, p) in (("p", load.p_mw, load.zip.p), ("q", load.q_mvar, load.zip.q)):
            wanted = (whole or 0.0) * (z * v * v + i * v + p)
            assert getattr(drawn[load.key], name) == pytest.approx(wanted, abs=1e-4)
        seen += 1
    assert seen > 3


def test_a_second_run_finds_the_same_and_a_start_from_flat_too(tmp_path: Path) -> None:
    wrapper = _wrapper(_varying(1), tmp_path)
    first = wrapper.run_pflow(tolerance=1e-9).bus_voltages
    assert wrapper.run_pflow(tolerance=1e-9).bus_voltages == pytest.approx(first, abs=1e-8)
    assert wrapper.run_pflow(tolerance=1e-9, flat_start=True).bus_voltages == pytest.approx(first, abs=1e-6)


def test_a_run_in_time_starts_at_rest_from_it(tmp_path: Path) -> None:
    """The split of each load is that of the voltage found, or the run would start with a step."""
    wrapper = _wrapper(_varying(3), tmp_path)
    solved = wrapper.run_pflow(tolerance=1e-9)
    ss = wrapper._require_loaded()  # noqa: SLF001
    wrapper.run_tds(1.0, h=1 / 60)
    after = dict(zip(ss.Bus.idx.v, ss.Bus.v.v, strict=True))
    for idx, v in solved.bus_voltages.items():
        assert after[idx] == pytest.approx(v, abs=1e-4)


def test_loads_that_never_settle_are_said_to(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tensa.engines.andes import loads

    assert MOST_ROUNDS > 10
    monkeypatch.setattr(loads, "MOST_ROUNDS", 1)
    assert not _wrapper(_varying(0), tmp_path).run_pflow(tolerance=1e-9).converged


def test_the_tables_show_a_load_as_the_case_has_it_after_a_run_too(tmp_path: Path) -> None:
    wrapper = _wrapper(_varying(2), tmp_path)
    before = {(e.kind, str(e.idx)): dict(e.params) for e in wrapper.topology_snapshot().loads}
    assert any(kind == "ZIP" for kind, _ in before)
    assert wrapper.run_pflow().converged
    drawn = wrapper._ss.PQ.p0.v
    asked = [before["PQ", str(idx)]["p0"] for idx in wrapper._ss.PQ.idx.v]
    assert drawn != pytest.approx(asked, rel=1e-4)  # the run did write what each load draws
    after = {(e.kind, str(e.idx)): dict(e.params) for e in wrapper.topology_snapshot().loads}
    assert after == before
    for model, idx in before:
        entry = wrapper._lookup_topology_entry(model, idx)
        assert entry is not None and entry.params == before[model, idx]
