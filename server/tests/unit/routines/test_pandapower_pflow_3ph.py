"""Tests of pandapower's three-phase power-flow routine."""

from __future__ import annotations

import cmath
import copy
import math
from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.pandapower.runtime import pandapower_runtime
from tensa.engines.routines import run_routine
from tests._engines import need
from tests._exchange import make_exchange

need("pandapower")


def _document() -> dict[str, Any]:
    """Two buses, an unrated line, and a zero-output second unit on the load bus."""
    return {
        "tensa_case": 1,
        "name": "three-phase-two-bus",
        "base_mva": 100.0,
        "freq_hz": 60.0,
        "buses": [
            {"key": "bus:1", "number": 1, "vn_kv": 110.0, "type": "ref", "v_pu": 1.0},
            {"key": "bus:2", "number": 2, "vn_kv": 110.0, "type": "pq", "v_pu": 1.0},
        ],
        "lines": [
            {
                "key": "branch:1-2-1",
                "from": 1,
                "to": 2,
                "ckt": "1",
                "r_pu": 0.01,
                "x_pu": 0.1,
                "b_pu": 0.0,
                "rate_a_mva": None,
            }
        ],
        "generators": [
            {
                "key": "gen:1-1",
                "bus": 1,
                "id": "1",
                "p_mw": 0.0,
                "q_mvar": 0.0,
                "v_set_pu": 1.0,
                "mbase_mva": 100.0,
                "r_source_pu": 0.01,
                "x_subtransient_pu": 0.2,
            },
            {
                "key": "gen:2-1",
                "bus": 2,
                "id": "1",
                "p_mw": 0.0,
                "q_mvar": 0.0,
                "mbase_mva": 50.0,
                "r_source_pu": 0.01,
                "x_subtransient_pu": 0.25,
            },
        ],
        "loads": [{"key": "load:2-1", "bus": 2, "id": "1", "p_mw": 30.0, "q_mvar": 6.0}],
    }


def _options(shares: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "load_shares": shares
        if shares is not None
        else [{"key": "load:2-1", "a": 1.0 / 3.0, "b": 1.0 / 3.0, "c": 1.0 / 3.0}],
        "line_r0_r1": 3.0,
        "line_x0_x1": 3.0,
        "line_b0_b1": 1.0,
        "transformer_connection": "YNyn",
        "transformer_x0_x1": 1.0,
        "machine_x2_x1": 1.0,
        "machine_x0_x1": 1.0,
    }


def _state(document: dict[str, Any]) -> Any:
    runtime = pandapower_runtime()
    state = runtime.make_state(None, "test", None)
    runtime.dispatch(state, "load_exchange", {"document": document}, None, None, None)
    return state


def _run(state: Any, options: dict[str, Any]) -> dict[str, Any]:
    return run_routine("pandapower", state, {"routine": "pflow_3ph", "options": options})


@pytest.fixture(scope="module")
def small_state() -> Any:
    return _state(_document())


@pytest.fixture(scope="module")
def ieee14_state(tmp_path_factory: pytest.TempPathFactory) -> Any:
    folder = tmp_path_factory.mktemp("pflow-3ph-ieee14")
    exchange = make_exchange(folder, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    return _state(exchange["document"])


def test_balanced_matches_hand_solution_and_ordinary_power_flow(small_state: Any) -> None:
    answer = _run(small_state, _options())
    assert answer["converged"]

    # With no charging, S = V2 * conj((V1 - V2) / Z). Writing W = conj(Z) * S
    # and E = |V2|^2 for V1 = 1 gives V2 = E + W, hence the quadratic
    # E^2 + (2 Re(W) - 1) E + |W|^2 = 0. Its larger E is the physical solution.
    z = 0.01 + 0.1j
    s = (30.0 + 6.0j) / 100.0
    w = z.conjugate() * s
    discriminant = (1.0 - 2.0 * w.real) ** 2 - 4.0 * abs(w) ** 2
    e = (1.0 - 2.0 * w.real + math.sqrt(discriminant)) / 2.0
    v2 = e + w
    from_flow = ((1.0 - v2) / z).conjugate() * 100.0
    buses = {row["key"]: row for row in answer["tables"]["buses"]}
    branch = answer["tables"]["branches"][0]
    for phase in "abc":
        # 2e-6 pu and 3e-5 MW/MVAr cover the sequence solver's 3e-8 pu outer mismatch.
        assert buses["bus:2"][f"v{phase}_pu"] == pytest.approx(abs(v2), abs=2.0e-6)
        assert branch[f"p{phase}_mw"] == pytest.approx(from_flow.real / 3.0, abs=3.0e-5)
        assert branch[f"q{phase}_mvar"] == pytest.approx(from_flow.imag / 3.0, abs=3.0e-5)
        assert buses["bus:2"]["unbalance_pct"] == pytest.approx(0.0, abs=1.0e-7)

    import pandapower as pp

    ordinary_net = copy.deepcopy(small_state.built.net)
    pp.runpp(
        ordinary_net,
        algorithm="nr",
        calculate_voltage_angles=True,
        tolerance_mva=1.0e-6,
        trafo_model="pi",
        numba=False,
    )
    assert buses["bus:2"]["va_pu"] == pytest.approx(
        float(ordinary_net.res_bus.at[2, "vm_pu"]), abs=2.0e-6
    )
    assert branch["pa_mw"] == pytest.approx(
        float(ordinary_net.res_line.at[0, "p_from_mw"]) / 3.0, abs=3.0e-5
    )
    assert branch["qa_mvar"] == pytest.approx(
        float(ordinary_net.res_line.at[0, "q_from_mvar"]) / 3.0, abs=3.0e-5
    )


def test_unbalanced_ieee14_case(ieee14_state: Any) -> None:
    key = ieee14_state.built.document.loads[0].key
    answer = _run(ieee14_state, _options([{"key": key, "a": 0.7, "b": 0.2, "c": 0.1}]))
    assert answer["converged"], answer["status"]
    assert len(answer["tables"]["buses"]) == len(ieee14_state.built.buses)
    assert len(answer["tables"]["branches"]) == len(ieee14_state.built.branches)
    assert answer["summary"]["max_unbalance_pct"] > 0.0
    assert answer["summary"]["loss_mw"] > 0.0
    loaded_bus = f"bus:{ieee14_state.built.document.loads[0].bus}"
    rows = {row["key"]: row for row in answer["tables"]["buses"]}
    voltages = [rows[loaded_bus][f"v{phase}_pu"] for phase in "abc"]
    assert max(voltages) - min(voltages) > 1.0e-5


def _beside(path: complex, machine: complex) -> complex:
    return path if math.isinf(abs(machine)) else path * machine / (path + machine)


def _by_hand(
    series: list[complex],
    behind: list[complex],
    load: list[complex],
    machine: tuple[complex, complex] = (math.inf, math.inf),
) -> list[complex]:
    """The phase voltages of one wye load behind a reference held at 1 pu.

    `series` and `behind` are the impedances of the positive, negative and zero sequence, of the
    way to the load and of the source behind the reference bus; the load is per phase, in pu of a
    third of the base. The reference holds its positive-sequence voltage, so only the other two
    sequences see what is behind it.

    `machine` is the negative and zero-sequence impedance of a unit at the load that is set to
    give no power. What those two sequences bring into it, it gives back in the positive one.
    """
    a = cmath.exp(2j * math.pi / 3.0)
    volts = [1.0 + 0j, a * a, a]
    for _ in range(500):
        amps = [(s / v).conjugate() for s, v in zip(load, volts, strict=True)]
        i0 = sum(amps) / 3.0
        i1 = (amps[0] + a * amps[1] + a * a * amps[2]) / 3.0
        i2 = (amps[0] + a * a * amps[1] + a * amps[2]) / 3.0
        v2 = -_beside(series[1] + behind[1], machine[0]) * i2
        v0 = -_beside(series[2] + behind[2], machine[1]) * i0
        v1 = (volts[0] + a * volts[1] + a * a * volts[2]) / 3.0
        brought = v2 * (v2 / machine[0]).conjugate() + v0 * (v0 / machine[1]).conjugate()
        v1 = 1.0 - series[0] * (i1 - (brought / v1).conjugate())
        volts = [v0 + v1 + v2, v0 + a * a * v1 + a * v2, v0 + a * v1 + a * a * v2]
    return volts


_SHARES = [{"key": "load:2-1", "a": 0.6, "b": 0.3, "c": 0.1}]


@pytest.mark.parametrize("connection", ["line", "YNyn", "Dyn", "machine"])
def test_unbalanced_load_matches_the_sequence_networks_by_hand(connection: str) -> None:
    document = _document()
    del document["generators"][1]
    options = _options(_SHARES)
    options.update(machine_x2_x1=1.2, machine_x0_x1=0.4, transformer_x0_x1=0.8)
    z1 = 0.01 + 0.1j
    zero = 0.03 + 0.3j
    behind = [0.01 + 0.2j, 0.01 + 0.24j, 0.01 + 0.08j]
    machine: tuple[complex, complex] = (math.inf, math.inf)
    if connection == "machine":
        # A second machine at the load, 50 MVA with X0 = 0.4 x 0.25 and X2 = 1.2 x 0.25, earths
        # that bus as well and takes a share of the negative sequence.
        document["generators"].append(_document()["generators"][1])
        machine = (2.0 * (0.01 + 0.3j), 2.0 * (0.01 + 0.1j))
    elif connection != "line":
        line = document["lines"].pop()
        document["transformers"] = [
            {**{k: line[k] for k in ("key", "from", "to", "ckt", "r_pu", "x_pu")}, "rate_a_mva": None}
        ]
        options["transformer_connection"] = connection
        zero = 0.8 * z1
    if connection == "Dyn":
        behind[2] = 0.0  # the delta keeps the source out of the load's zero sequence
    load = [3.0 * share * (0.3 + 0.06j) for share in (0.6, 0.3, 0.1)]
    expected = _by_hand([z1, z1, zero], behind, load, machine)
    answer = _run(_state(document), options)
    assert answer["converged"], answer["status"]
    row = next(row for row in answer["tables"]["buses"] if row["key"] == "bus:2")
    got = [row["va_pu"], row["vb_pu"], row["vc_pu"]]
    assert got == pytest.approx([abs(v) for v in expected], abs=1.0e-6)


def test_a_connection_pandapower_does_not_have_is_refused() -> None:
    document = _document()
    line = document["lines"].pop()
    document["transformers"] = [
        {**{k: line[k] for k in ("key", "from", "to", "ckt", "r_pu", "x_pu")}, "rate_a_mva": None}
    ]
    options = _options()
    options["transformer_connection"] = "YNd"
    with pytest.raises(ElementValidationError, match="no YNd transformers; use YNyn or Dyn"):
        _run(_state(document), options)


def test_load_shares_must_sum_to_one(small_state: Any) -> None:
    options = _options([{"key": "load:2-1", "a": 0.5, "b": 0.2, "c": 0.2}])
    with pytest.raises(ElementValidationError, match="sum to.*not 1"):
        _run(small_state, options)


def test_unknown_load_key_is_refused(small_state: Any) -> None:
    options = _options([{"key": "load:99-1", "a": 1.0, "b": 0.0, "c": 0.0}])
    with pytest.raises(ElementValidationError, match="unknown load 'load:99-1'"):
        _run(small_state, options)


def test_a_run_that_diverges_is_not_called_solved(tmp_path: Path) -> None:
    """The machines of this case are weak against its loads, so an unbalance grows threefold in
    each of pandapower's rounds. They end on voltages that are no numbers, which it calls solved."""
    state = _state(make_exchange(tmp_path, "5bus/pjm5bus.xlsx")["document"])
    answer = _run(state, _options([{"key": "load:1-1", "a": 0.4, "b": 0.35, "c": 0.25}]))
    assert not answer["converged"]
    assert "found no solution" in answer["status"]
    assert answer["tables"]["buses"] == []


def test_a_bus_nothing_feeds_is_no_divergence() -> None:
    document = _document()
    document["buses"].append({"key": "bus:3", "number": 3, "vn_kv": 110.0, "type": "pq", "v_pu": 1.0})
    answer = _run(_state(document), _options())
    assert answer["converged"], answer["status"]
    volts = {row["key"]: row["va_pu"] for row in answer["tables"]["buses"]}
    assert volts["bus:3"] is None
    assert volts["bus:2"] is not None
