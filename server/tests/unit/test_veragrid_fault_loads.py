"""A three-phase fault in VeraGrid against the network solved from the case document alone."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from tensa.engines.case_doc import CaseDocument, validate_case_document
from tensa.engines.language.running import as_it_runs
from tensa.engines.registry import load_runtime
from tests._alike import options_for
from tests._engines import need
from tests._exchange import loaded_state
from tests._networks import admittance
from tests._whole import whole_system

need("veragrid")


def _solve(document: CaseDocument, op: str, args: dict[str, Any]) -> dict[str, Any]:
    state = loaded_state("veragrid", {"document": document.model_dump(mode="json", by_alias=True)})
    answer: dict[str, Any] = load_runtime("veragrid").dispatch(state, op, args, None, None, None)
    return answer


def _by_hand(document: CaseDocument, fault: complex, *, impedances: bool) -> dict[str, float]:
    """The current at each bus, per unit, the whole network solved with the fault on it.

    A machine is a source behind its impedance, and all else that a bus drew before the fault is a
    constant current. With ``impedances`` the loads are taken out of that and into the network.
    """
    document = as_it_runs(document)
    before = _solve(document, "run_pflow", {})
    base = document.base_mva or 100.0
    at = {bus.number: i for i, bus in enumerate(document.buses)}
    volts = np.array([
        before["bus_voltages"].get(bus.key, 0.0) * np.exp(1j * before["bus_angles"].get(bus.key, 0.0))
        for bus in document.buses
    ])  # fmt: skip
    network = admittance(document).astype(complex)
    if impedances:
        for load in document.loads:
            if load.in_service and abs(volts[at[load.bus]]) > 0.0:
                power = complex(load.p_mw, load.q_mvar or 0.0) / base
                network[at[load.bus], at[load.bus]] += power.conjugate() / abs(volts[at[load.bus]]) ** 2
    for unit in document.generators:
        if unit.in_service and unit.x_subtransient_pu:
            own = complex(unit.r_source_pu or 0.0, unit.x_subtransient_pu)
            network[at[unit.bus], at[unit.bus]] += (unit.mbase_mva or base) / base / own
    live = [i for i in range(len(volts)) if abs(volts[i]) > 0.0]
    # With this injected everywhere the voltages before the fault are the solution.
    given = network[np.ix_(live, live)] @ volts[live]
    found = {}
    for place, i in enumerate(live):
        faulted = network[np.ix_(live, live)].copy()
        faulted[place, place] += 1.0 / fault
        after = np.linalg.solve(faulted, given)
        found[document.buses[i].key] = float(abs(after[place] / fault))
    return found


@pytest.mark.parametrize("seed", range(6))
def test_the_loads_go_on_drawing_their_current_in_a_fault(seed: int) -> None:
    document = whole_system(seed)
    asked = {"r_fault_pu": 0.01, "x_fault_pu": 0.04}
    answer = _solve(document, "run_short_circuit", asked)
    base = document.base_mva or 100.0
    got = {row["key"]: row["sk_mva"] / base for row in answer["buses"] if row["sk_mva"] is not None}
    expected = _by_hand(document, 0.01 + 0.04j, impedances=False)
    for key, value in expected.items():
        assert got[key] == pytest.approx(value, rel=1e-5), key
    other = _by_hand(document, 0.01 + 0.04j, impedances=True)
    assert max(abs(other[key] / value - 1.0) for key, value in expected.items()) > 1e-3
    assert any(note.startswith("Each load goes on drawing the current") for note in answer["notes"])


def _two(**second: Any) -> CaseDocument:
    return validate_case_document({
        "tensa_case": 1, "name": "two", "base_mva": 100.0, "freq_hz": 60.0,
        "buses": [
            {"key": "bus:1", "number": 1, "vn_kv": 100.0, "type": "ref", "v_pu": 1.0},
            {"key": "bus:2", "number": 2, "vn_kv": 100.0, **second},
        ],
        "generators": [
            {"key": "gen:1-1", "bus": 1, "id": "1", "p_mw": 0.0, "v_set_pu": 1.0, "mbase_mva": 50.0,
             "x_subtransient_pu": 0.2},
        ],
    })  # fmt: skip


@pytest.mark.parametrize("second", [{"type": "pq"}, {"type": "isolated", "in_service": False}])
def test_a_bus_alone_and_a_bus_nothing_feeds(second: dict[str, Any]) -> None:
    answer = _solve(_two(**second), "run_short_circuit", {})
    got = {row["key"]: row["sk_mva"] for row in answer["buses"]}
    # 50 MVA behind 0.2.
    assert got["bus:1"] == pytest.approx(250.0, rel=1e-4)
    assert got["bus:2"] is None
    assert "A bus that no machine in service feeds has no fault current to give." in answer["notes"]


def test_a_fault_to_earth_says_how_it_has_the_loads() -> None:
    document = whole_system(1)
    answer = _solve(
        document, "run_routine",
        {"routine": "unbalanced_fault", "options": options_for(document, "unbalanced_fault")},
    )  # fmt: skip
    assert any(note.startswith("Each load goes on drawing the current") for note in answer["notes"])
