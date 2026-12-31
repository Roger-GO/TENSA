"""Networks made at random with every field a case has, solved by Sienna and held to equations
written from the document alone (``tests/_networks.py``).

One Julia runs in this process and no worker beside it. The bound of the power flow is 1e-6 pu
of the system base, two orders above what a run gives.
"""

from __future__ import annotations

import cmath
import math
import os
import random
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from tensa.engines.case_doc import CaseDocument, validate_case_document
from tensa.engines.language.holding import holding
from tensa.engines.sienna.bridge import JuliaBridge
from tensa.engines.sienna.environment import sienna_unavailable_reason
from tensa.engines.sienna.state import SiennaState
from tests._networks import admittance, mismatch, network

_REASON = sienna_unavailable_reason()
pytestmark = [
    pytest.mark.sienna,
    pytest.mark.integration,
    pytest.mark.skipif(_REASON is not None, reason=str(_REASON)),
]

SEEDS = range(40)


@pytest.fixture(scope="module")
def bridge() -> Iterator[JuliaBridge]:
    julia = JuliaBridge()
    julia.start()
    yield julia


@pytest.fixture()
def session(bridge: JuliaBridge, tmp_path: Path) -> Callable[[], SiennaState]:
    return lambda: SiennaState(str(tmp_path), "networks", os.getpid(), bridge)


def _network(seed: int) -> CaseDocument:
    """The network of ``seed`` with what a branch can have to earth beside equal charging."""
    document = network(seed)
    draw = random.Random(1000 + seed)
    for branch in (*document.lines, *document.transformers):
        size = (getattr(branch, "rate_mva", None) or document.base_mva) / document.base_mva
        for name, most in (("g", 0.004), ("g1", 0.002), ("g2", 0.003), ("b1", 0.01), ("b2", -0.006)):
            if draw.random() < 0.25:
                branch.more[name] = draw.uniform(0.0, most) / size
    return validate_case_document(document.model_dump(mode="json", by_alias=True))


def _live(document: CaseDocument) -> set[int]:
    return {bus.number for bus in document.buses if bus.in_service and bus.type != "isolated"}


def _running(document: CaseDocument) -> list[Any]:
    live = _live(document)
    return [
        branch for branch in (*document.lines, *document.transformers)
        if branch.in_service and {branch.from_bus, branch.to_bus} <= live
    ]  # fmt: skip


def _reactance(document: CaseDocument, branch: Any) -> tuple[float, float]:
    """The reactance with the ratio on it, per unit of the system base, and the shift in rad."""
    if not hasattr(branch, "tap"):
        return branch.x_pu, 0.0
    vn = {bus.number: bus.vn_kv for bus in document.buses}
    first = (branch.vn_from_kv or vn[branch.from_bus]) / vn[branch.from_bus]
    second = (branch.vn_to_kv or vn[branch.to_bus]) / vn[branch.to_bus]
    x = branch.x_pu * document.base_mva / (branch.rate_mva or document.base_mva) * first**2
    return x * (branch.tap or 1.0) * first / second, math.radians(branch.shift_deg or 0.0)


def _dc_angles(document: CaseDocument) -> dict[int, float]:
    """The angles of the DC power flow in rad, from the document: every voltage is 1 pu, a shunt
    draws its conductance and what a branch loses is left out."""
    buses = [bus for bus in document.buses if bus.number in _live(document)]
    at = {bus.number: i for i, bus in enumerate(buses)}
    matrix, given = np.zeros((len(at), len(at))), np.zeros(len(at))
    for branch in _running(document):
        x, shift = _reactance(document, branch)
        i, j = at[branch.from_bus], at[branch.to_bus]
        matrix[np.ix_([i, j], [i, j])] += np.array([[1.0, -1.0], [-1.0, 1.0]]) / x
        given[[i, j]] += np.array([shift, -shift]) / x
    for records, sign, field in (
        (document.generators, 1.0, "p_mw"), (document.loads, -1.0, "p_mw"), (document.shunts, -1.0, "g_mw"),
    ):  # fmt: skip
        for record in records:
            if record.in_service and record.bus in at:
                given[at[record.bus]] += sign * (getattr(record, field) or 0.0) / (document.base_mva or 1.0)
    held = [i for i, bus in enumerate(buses) if bus.type == "ref"]
    angles = np.zeros(len(at))
    angles[held] = [math.radians(buses[i].angle_deg or 0.0) for i in held]
    free = [i for i in range(len(at)) if i not in held]
    left = given[free] - matrix[np.ix_(free, held)] @ angles[held]
    angles[free] = np.linalg.solve(matrix[np.ix_(free, free)], left)
    return {bus.number: float(angles[i]) for bus, i in zip(buses, range(len(at)), strict=True)}


def _by_key(found: Any) -> dict[str, dict[str, float]]:
    """The voltages of an answer by the key of the bus."""
    keys = found.keys["bus"]
    return {
        field: {keys[str(bus)]: value for bus, value in getattr(found, field).items()}
        for field in ("bus_voltages", "bus_angles")
    }


def _carried(document: CaseDocument, branch: Any, voltage: Any) -> tuple[complex, complex]:
    """What goes in at each end of a branch in MVA, with all it has to earth."""
    name = "lines" if branch in document.lines else "transformers"
    alone = document.model_copy(update={"lines": [], "transformers": [], "shunts": [], name: [branch]})
    power = voltage * np.conj(admittance(alone) @ voltage) * document.base_mva
    place = {bus.number: i for i, bus in enumerate(document.buses)}
    return power[place[branch.from_bus]], power[place[branch.to_bus]]


def _phasors(document: CaseDocument, answer: dict[str, dict[str, float]]) -> Any:
    volts, angles = answer["bus_voltages"], answer["bus_angles"]
    return np.array([cmath.rect(volts[bus.key], angles[bus.key]) for bus in document.buses])


@pytest.mark.parametrize("seed", SEEDS)
def test_the_power_flow_is_that_of_the_document(seed: int, session: Any) -> None:
    """Every bus is balanced, a unit that holds a voltage holds it, and a branch carries what its
    equations give, with all it has to earth."""
    document = _network(seed)
    state = session()
    state.load_document(document)
    found = state.run_pflow(tolerance=1e-11)
    assert found.converged
    answer, volts = _by_key(found), holding(document).volts
    assert mismatch(document, answer, set(volts)) / document.base_mva < 1e-6
    for unit in document.generators:
        if unit.key in volts:
            assert found.bus_voltages[unit.bus] == pytest.approx(volts[unit.key], abs=1e-9)
    voltage = _phasors(document, answer)
    flows = {key: found.line_flows[idx] for idx, key in found.keys["line"].items()}
    for branch in _running(document):
        first, second = _carried(document, branch, voltage)
        there = flows[branch.key]
        assert complex(there.p, there.q) == pytest.approx(first, abs=1e-6 * document.base_mva), branch.key
        assert complex(there.p_to, there.q_to) == pytest.approx(second, abs=1e-6 * document.base_mva), branch.key


@pytest.mark.parametrize("method", ["dc", "ptdf-dc"])
@pytest.mark.parametrize("seed", SEEDS)
def test_the_dc_power_flow_is_that_of_the_document(seed: int, method: str, session: Any) -> None:
    document = _network(seed)
    state = session()
    state.load_document(document)
    found = state.run_pflow(method=method)
    expected = _dc_angles(document)
    for bus, angle in expected.items():
        assert found.bus_angles[bus] == pytest.approx(angle, abs=1e-7), bus
    flows = {key: found.line_flows[idx] for idx, key in found.keys["line"].items()}
    for branch in _running(document):
        x, shift = _reactance(document, branch)
        p = (expected[branch.from_bus] - expected[branch.to_bus] - shift) / x * document.base_mva
        # PowerNetworkMatrices keeps seven figures of a susceptance.
        assert flows[branch.key].p == pytest.approx(p, abs=1e-6 * document.base_mva), branch.key
    # A unit that holds nothing gives what it states, on a reference bus too.
    volts = holding(document).volts
    given = {key: found.generator_outputs[idx].p for idx, key in found.keys["generator"].items()}
    for unit in document.generators:
        if unit.in_service and unit.key not in volts:
            assert given[unit.key] == pytest.approx(unit.p_mw, abs=1e-6), unit.key


@pytest.mark.parametrize("seed", SEEDS)
def test_the_network_matrices_are_those_of_the_document(seed: int, session: Any) -> None:
    document = _network(seed)
    state = session()
    state.load_document(document)
    place = {bus.key: i for i, bus in enumerate(document.buses)}
    size, live = len(place), _live(document)

    answer = state.network_matrix("ybus")
    found = np.zeros((size, size), complex)
    rows, cols = ([place[entry["key"]] for entry in answer[axis]] for axis in ("rows", "cols"))
    for entry in answer["entries"]:
        found[rows[entry["row"]], cols[entry["col"]]] = complex(entry["re"], entry["im"])
    running = [i for i, bus in enumerate(document.buses) if bus.number in live]
    expected = admittance(document)
    # PowerNetworkMatrices keeps seven figures.
    off = np.abs(found - expected)[np.ix_(running, running)]
    assert off.max() <= 1e-6 * np.abs(expected).max()

    # What an injection at a bus, taken out at the reference of its island, puts on a branch.
    held = {bus.number for bus in document.buses if bus.type == "ref"}
    free = [i for i in running if document.buses[i].number not in held]
    matrix = np.zeros((size, size))
    by_arc: dict[frozenset[str], dict[str, float]] = {}
    numbers = {bus.number: i for i, bus in enumerate(document.buses)}
    for branch in _running(document):
        x, _ = _reactance(document, branch)
        i, j = numbers[branch.from_bus], numbers[branch.to_bus]
        matrix[np.ix_([i, j], [i, j])] += np.array([[1.0, -1.0], [-1.0, 1.0]]) / x
        arc = by_arc.setdefault(frozenset((document.buses[i].key, document.buses[j].key)), {})
        arc[branch.key] = 1.0 / x
    angles = np.zeros((size, size))
    angles[np.ix_(free, free)] = np.linalg.inv(matrix[np.ix_(free, free)])
    answer = state.network_matrix("ptdf")
    cols = [place[entry["key"]] for entry in answer["cols"]]
    keys = {bus.number: bus.key for bus in document.buses}
    assert len(answer["rows"]) == len(by_arc)
    for row, entry in zip(answer["values"], answer["rows"], strict=True):
        one, other = keys[entry["from"]], keys[entry["to"]]
        together = by_arc[frozenset((one, other))]
        assert set(entry["keys"]) == set(together)
        factors = sum(together.values()) * (angles[place[one]] - angles[place[other]])
        assert np.asarray(row) == pytest.approx(factors[cols], abs=1e-5), entry


def _with_costs(seed: int) -> CaseDocument:
    """A network a dispatch has room in: the loads are of power, and every unit has limits."""
    document = network(seed, costs=True)
    given = _network(seed)
    for field in ("lines", "transformers"):
        for branch, other in zip(getattr(document, field), getattr(given, field), strict=True):
            branch.more = other.more
            branch.rate_a_mva = branch.rate_b_mva = branch.rate_c_mva = None
            if field == "lines":
                branch.angle_min_deg = branch.angle_max_deg = None
            else:  # PowerSimulations has no phase shifter, and says so.
                branch.shift_deg = None
    for load in document.loads:
        load.zip = None
    for unit in document.generators:
        unit.q_min_mvar, unit.q_max_mvar = -document.base_mva, document.base_mva
        # The unit of the island has to carry its load by itself.
        unit.op.p_max_mw = max(unit.op.p_max_mw, 5.0)
    return validate_case_document(document.model_dump(mode="json", by_alias=True))


@pytest.mark.parametrize("seed", range(6))
def test_an_ac_dispatch_is_of_the_same_network(seed: int, session: Any) -> None:
    """The answer balances every bus with the outputs it gives, a branch carries what its
    equations give, and the power is accounted for: load, losses and what the shunts draw."""
    document = _with_costs(seed)
    state = session()
    state.load_document(document)
    found = state.run_dispatch("ac", v_min_pu=0.9, v_max_pu=1.1)
    place = {bus.number: i for i, bus in enumerate(document.buses)}
    voltage = np.zeros(len(place), complex)
    for row in found.buses.values():
        voltage[place[row.bus]] = cmath.rect(row.v_pu, row.angle_rad)
    power = voltage * np.conj(admittance(document) @ voltage) * document.base_mva
    for load in document.loads:
        if load.in_service:
            power[place[load.bus]] += complex(load.p_mw or 0.0, load.q_mvar or 0.0)
    for name, output in found.generators.items():
        unit = next(unit for unit in document.generators if unit.key == found.keys["generator"][name])
        power[place[unit.bus]] -= complex(output.p_mw, output.q_mvar)
    live = [place[number] for number in _live(document)]
    assert np.abs(power[live]).max() / document.base_mva < 1e-5
    for name, row in found.branches.items():
        branch = next(
            branch for branch in (*document.lines, *document.transformers) if branch.key == found.keys["branch"][name]
        )
        if branch in _running(document):
            first, second = _carried(document, branch, voltage)
            assert row.p_from_mw == pytest.approx(first.real, abs=1e-3), branch.key
            assert row.p_to_mw == pytest.approx(second.real, abs=1e-3), branch.key


@pytest.mark.parametrize("seed", range(6))
def test_a_dc_dispatch_is_of_the_same_network(seed: int, session: Any) -> None:
    """The flows are those of a DC power flow with the outputs the answer gives."""
    document = _with_costs(seed)
    state = session()
    state.load_document(document)
    found = state.run_dispatch("dc")
    for name, output in found.generators.items():
        unit = next(unit for unit in document.generators if unit.key == found.keys["generator"][name])
        unit.p_mw = output.p_mw
    angles = _dc_angles(document)
    for branch in _running(document):
        x, _ = _reactance(document, branch)
        p = (angles[branch.from_bus] - angles[branch.to_bus]) / x * document.base_mva
        assert found.flows_mw[branch.key] == pytest.approx(p, abs=1e-4 * document.base_mva), branch.key
