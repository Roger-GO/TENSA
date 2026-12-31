"""Sienna gives the answer of the other engines, on the systems of ``test_engines_alike.py``."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import asdict
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import EngineUnavailableError
from tensa.engines.language.held import open_case
from tensa.engines.language.running import as_it_runs, dead_buses
from tensa.engines.registry import engine_unavailable_reason
from tensa.engines.routines import ROUTINES
from tensa.engines.sienna.state import SiennaState
from tests._alike import RUNTIMES, answers, apart, options_for, shares, states
from tests._whole import whole_system

pytestmark = [pytest.mark.sienna, pytest.mark.integration]

SAME = 1.0e-5
SEEDS = range(4)
#: What Sienna and one of the others do.
SHARED = [
    item.routine for item in ROUTINES
    if "sienna" in item.engines and {"andes", *RUNTIMES} & set(item.engines)
]  # fmt: skip


@pytest.fixture(scope="module")
def folder(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    reason = engine_unavailable_reason("sienna")
    if reason is not None:
        pytest.skip(reason)
    yield tmp_path_factory.mktemp("alike")
    _held.cache_clear()


@cache
def _held(seed: int, folder: Path) -> tuple[Any, dict[str, Any]]:
    document = whole_system(seed)
    held = states(document, folder)
    sienna = SiennaState(workspace=str(folder), session_id=f"s{seed}", owner_pid=None)
    try:
        sienna.load_document(as_it_runs(document), "drop")
    except EngineUnavailableError as exc:
        pytest.skip(str(exc))
    return document, {"sienna": sienna, **held}


@pytest.mark.parametrize("seed", SEEDS)
def test_every_bus_unit_and_total_of_a_power_flow(seed: int, folder: Path) -> None:
    document, held = _held(seed, folder)
    ours = asdict(held["sienna"].run_pflow())
    theirs = RUNTIMES["pandapower"]().dispatch(held["pandapower"], "run_pflow", {}, None, None, None)
    assert ours["converged"] and theirs["converged"]

    def by_key(answer: dict[str, Any], kind: str, name: str) -> dict[str, Any]:
        return {answer["keys"][kind].get(str(idx), str(idx)): row for idx, row in answer[name].items()}

    size = document.base_mva or 100.0
    for name in ("bus_voltages", "bus_angles"):
        found = by_key(ours, "bus", name)
        assert len(found) == len(document.buses) - len(dead_buses(document))
        assert found == pytest.approx(by_key(theirs, "bus", name), abs=1e-6), name
    mine, other = (by_key(answer, "generator", "generator_outputs") for answer in (ours, theirs))
    for quantity in ("p", "q"):
        assert {key: row[quantity] for key, row in mine.items()} == pytest.approx(
            {key: other[key][quantity] for key in mine}, abs=SAME * size
        ), quantity
    assert ours["summary"] == pytest.approx(theirs["summary"], abs=SAME * size)


@pytest.mark.parametrize("routine", SHARED)
@pytest.mark.parametrize("seed", SEEDS)
def test_sienna_gives_the_answer_of_the_others(seed: int, routine: str, folder: Path) -> None:
    document, held = _held(seed, folder)
    if routine in ("uc", "opf_series"):
        # PowerSimulations' DC network takes x / (r^2 + x^2) for a branch and leaves its ratio out,
        # and its unit commitment the conductance of the shunts. The notes of the answers say so.
        document = document.model_copy(deep=True)
        for branch in (*document.lines, *document.transformers):
            branch.r_pu = 0.0
        for transformer in document.transformers:
            transformer.tap = None
        for shunt in document.shunts:
            shunt.g_mw = 0.0
        place = folder / f"{routine}{seed}"
        place.mkdir()
        sienna = SiennaState(workspace=str(folder), session_id=f"{routine}{seed}", owner_pid=None)
        sienna.load_document(as_it_runs(document), "drop")
        held = {"sienna": sienna, **states(document, place)}
    told = answers(held, routine, options_for(document, routine))
    refused = {name: str(answer) for name, answer in told.items() if isinstance(answer, Exception)}
    assert not refused
    for engine, comparison in apart(told).items():
        assert not any(comparison["only"].values()), (engine, comparison["only"])
        assert {n: found for n, found in shares(comparison).items() if found[0] > SAME} == {}, engine


@pytest.mark.parametrize("ranges", ["as in the case", "none", "passed"])
@pytest.mark.parametrize("seed", range(8))
def test_the_dynamics_of_each_system_run(seed: int, ranges: str, folder: Path) -> None:
    """With the machines the case lacks filled in and the models Sienna has not left out. A run
    starts from the power flow whatever the limits of the units are: they have none, or give more
    than theirs, or share a bus with others that do."""
    _held(0, folder)
    document = open_case(whole_system(seed)).document
    machines = {device.refs.get("gen") for device in document.devices if "gen" in device.refs}
    for unit in document.generators:
        if ranges == "none":
            unit.q_min_mvar = unit.q_max_mvar = None
        elif ranges == "passed":
            unit.q_min_mvar, unit.q_max_mvar = -0.01, 0.01
    state = SiennaState(workspace=str(folder), session_id=f"d{seed}{ranges[:4]}", owner_pid=None)
    state.load_document(document, "drop")
    without = [unit.key for unit in document.generators if unit.in_service and unit.key not in machines]
    if without:
        state.fill_values({key: {"GENCLS.M": 6.0, "GENCLS.xd1": 0.3} for key in without})
    solved = state.run_pflow()
    assert solved.converged
    assert state.run_eig().eigenvalues
    run = state.run_tds(tf=0.2)
    assert run["converged"], run
    for notes in (state.eig_notes, run["notes"]):
        assert any("outside its limits" in note for note in notes) or ranges != "passed"
    # The run begins at the voltages of the power flow.
    first = {trace["name"]: trace["values"][0] for trace in run["traces"]["variables"]}
    for idx, volts in solved.bus_voltages.items():
        assert first[f"voltage|{solved.keys['bus'][str(idx)]}"] == pytest.approx(volts, abs=1e-4)


@pytest.mark.parametrize("seed", range(8))
def test_the_swing_modes_of_classical_machines_are_those_of_andes(seed: int, folder: Path) -> None:
    """The network a simulation is made on is the one of the case, phase shifters and parallel
    circuits included: the modes of machines that are a voltage behind a reactance follow from it."""
    from tensa.core.wrapper import Wrapper

    _held(0, folder)
    document = as_it_runs(whole_system(seed))
    document.devices = []
    state = SiennaState(workspace=str(folder), session_id=f"m{seed}", owner_pid=None)
    state.load_document(document)
    units = [unit.key for unit in document.generators if unit.in_service]
    state.fill_values({key: {"GENCLS.M": 6.0 + i, "GENCLS.xd1": 0.3} for i, key in enumerate(units)})
    wrapper = Wrapper(workspace=folder)
    wrapper.load_document(state.case_document())
    modes = []
    for session in (state, wrapper):
        assert session.run_pflow().converged
        found = sorted(value.imag for value in session.run_eig().eigenvalues if value.imag > 0.5)
        modes.append(found)
    assert modes[0]
    assert modes[0] == pytest.approx(modes[1], rel=1e-3)
