"""Tests of pandapower's case diagnosis through the shared routine interface."""

from __future__ import annotations

import copy
import re
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError, NoCaseLoadedError
from tensa.engines.pandapower.routines.diagnostic import CHECKS
from tensa.engines.pandapower.runtime import pandapower_runtime
from tensa.engines.routines import run_routine
from tests._engines import need
from tests._exchange import make_exchange

need("pandapower")


def _state(document: dict[str, Any]) -> Any:
    runtime = pandapower_runtime()
    state = runtime.make_state(None, "test", None)
    runtime.dispatch(state, "load_exchange", {"document": document}, None, None, None)
    return state


def _run(state: Any) -> dict[str, Any]:
    return run_routine("pandapower", state, {"routine": "diagnostic", "options": {}})


def _small_document() -> dict[str, Any]:
    """A nonconsecutive-bus case with an island and several other awkward features."""
    return {
        "tensa_case": 1,
        "name": "diagnostic-small",
        "base_mva": 100.0,
        "freq_hz": 60.0,
        "buses": [
            {"key": "bus:7", "number": 7, "vn_kv": 110.0, "type": "ref"},
            {"key": "bus:8", "number": 8, "vn_kv": 110.0, "type": "pq"},
            {"key": "bus:9", "number": 9, "vn_kv": 110.0, "type": "pq"},
        ],
        "lines": [
            {
                "key": "branch:7-8-1",
                "from": 7,
                "to": 8,
                "ckt": "1",
                "r_pu": -0.01,
                "x_pu": 0.1,
                "b_pu": 0.0,
                "rate_a_mva": None,
            },
            {
                "key": "branch:8-9-1",
                "from": 8,
                "to": 9,
                "ckt": "1",
                "r_pu": 0.01,
                "x_pu": 0.1,
                "b_pu": 0.0,
                "in_service": False,
            },
        ],
        "generators": [
            {"key": "gen:7-1", "bus": 7, "id": "1", "p_mw": 0.0, "v_set_pu": 1.0},
            {"key": "gen:7-2", "bus": 7, "id": "2", "p_mw": 0.0, "v_set_pu": 1.0},
        ],
        "loads": [
            {"key": "load:8-1", "bus": 8, "id": "1", "p_mw": -5.0, "q_mvar": 1.0},
            {"key": "load:9-1", "bus": 9, "id": "1", "p_mw": 2.0, "q_mvar": 0.5},
        ],
    }


def _rows(answer: dict[str, Any], check: str) -> list[dict[str, Any]]:
    return [row for row in answer["tables"]["findings"] if row["check"] == CHECKS[check]]


def test_small_case_findings_worked_out_from_the_data() -> None:
    state = _state(_small_document())

    answer = _run(state)

    assert answer["converged"] is True
    assert answer["status"] == "diagnosed"
    # By hand, opening branch:8-9-1 leaves bus 9 and its load without a reference.
    # The out-of-service branch itself is not part of that in-service section.
    assert {row["key"] for row in _rows(answer, "disconnected_elements")} == {
        "bus:9",
        "load:9-1",
    }
    # A load consumes positive P, so only the -5 MW load has the wrong reference sign.
    assert [row["key"] for row in _rows(answer, "wrong_reference_system")] == ["load:8-1"]

    invalid = _rows(answer, "invalid_values")
    assert [row["key"] for row in invalid] == ["branch:7-8-1"]
    match = re.search(r"r_ohm_per_km = ([-+0-9.eE]+)", invalid[0]["detail"])
    assert match is not None
    # Independently, Zbase = 110^2 / 100 ohm and R = -0.01 * Zbase = -1.21 ohm.
    # The 1e-12 ohm tolerance only allows floating-point representation differences.
    assert float(match.group(1)) == pytest.approx(-1.21, abs=1e-12)

    # Every check pandapower has ran, and each is named in words.
    assert not any("could not run" in row["detail"] for row in answer["tables"]["findings"])
    from pandapower.diagnostic.diagnostic_functions import default_diagnostic_functions

    assert {name for name, _, _ in default_diagnostic_functions} <= set(CHECKS)

    # The diagnostic's trial solves and edits must not touch the session's network.
    assert state.require_built().net.res_bus.empty
    assert state.require_built().net.line.at[0, "r_ohm_per_km"] == pytest.approx(-1.21)


@pytest.fixture(scope="module")
def ieee14_case(tmp_path_factory: pytest.TempPathFactory) -> tuple[Any, dict[str, Any]]:
    folder = tmp_path_factory.mktemp("pandapower-diagnostic-ieee14")
    exchange = make_exchange(folder, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    state = _state(exchange["document"])
    return state, _run(state)


def test_ieee14_against_an_independent_solve_and_graph_walk(
    ieee14_case: tuple[Any, dict[str, Any]],
) -> None:
    state, answer = ieee14_case
    import pandapower as pp

    net = copy.deepcopy(state.require_built().net)
    pp.runpp(net, trafo_model="pi", numba=False)
    assert net.converged
    # A separately converged base case cannot produce pandapower's overload finding.
    assert _rows(answer, "overload") == []

    # Independently walk in-service branches from the reference generators. This does
    # not use pandapower's topology or any diagnostic result.
    document = state.require_built().document
    adjacent = {bus.number: set() for bus in document.buses}
    for branch in [*document.lines, *document.transformers]:
        if branch.in_service:
            adjacent[branch.from_bus].add(branch.to_bus)
            adjacent[branch.to_bus].add(branch.from_bus)
    references = {
        generator.bus
        for generator in document.generators
        if generator.in_service and document.buses and generator.bus in adjacent
    }
    reached = set(references)
    pending = list(references)
    while pending:
        number = pending.pop()
        for other in adjacent[number] - reached:
            reached.add(other)
            pending.append(other)
    expected = sorted(
        bus.key for bus in document.buses if bus.in_service and bus.number not in reached
    )
    actual = sorted(
        row["key"] for row in _rows(answer, "disconnected_elements") if row["key"].startswith("bus:")
    )
    assert actual == expected == []


def test_unknown_option_is_refused() -> None:
    state = _state(_small_document())
    with pytest.raises(ElementValidationError, match="has no option 'buses'"):
        run_routine(
            "pandapower",
            state,
            {"routine": "diagnostic", "options": {"buses": ["bus:7"]}},
        )


def test_missing_case_is_refused() -> None:
    state = pandapower_runtime().make_state(None, "test", None)
    with pytest.raises(NoCaseLoadedError, match="no case is loaded"):
        _run(state)
