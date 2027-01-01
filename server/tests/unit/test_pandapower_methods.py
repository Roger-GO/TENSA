"""Every pandapower power-flow method, checked against Newton and hand arithmetic."""

from __future__ import annotations

import math
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.analyses import ENGINE_OPTIONS
from tests._engines import need
from tests._exchange import make_exchange

need("pandapower")

_ALGORITHMS = {
    "newton": "nr",
    "iwamoto": "iwamoto_nr",
    "backward_forward_sweep": "bfsw",
    "gauss_seidel": "gs",
    "fast_decoupled_bx": "fdbx",
    "fast_decoupled_xb": "fdxb",
}


def _loaded(exchange: dict[str, Any]) -> tuple[Any, Any]:
    from tensa.engines.pandapower.runtime import pandapower_runtime

    runtime = pandapower_runtime()
    state = runtime.make_state(None, "test", None)
    runtime.dispatch(state, "load_exchange", exchange, None, None, None)
    return runtime, state


def _run(runtime: Any, state: Any, args: dict[str, Any]) -> Any:
    return runtime.dispatch(state, "run_pflow", args, None, None, None)


@pytest.fixture(scope="module")
def ieee14(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """The IEEE 14 exchange, shared by the method comparisons."""
    folder = tmp_path_factory.mktemp("pandapower-methods")
    return make_exchange(folder, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")


def test_method_table_covers_every_advertised_method() -> None:
    """A method cannot be added to the public choices without a numerical test."""
    option = ENGINE_OPTIONS[("pandapower", "pflow")][0]
    assert set(option.choices or ()) == set(_ALGORITHMS)


#: The sweep is made for radial networks and does not converge on IEEE 14's loops.
_FOR_MESHED = {name: code for name, code in _ALGORITHMS.items() if name != "backward_forward_sweep"}


@pytest.mark.parametrize(("method", "algorithm"), sorted(_FOR_MESHED.items()))
def test_ieee14_method_matches_newton_and_reaches_its_solver(
    ieee14: dict[str, Any], method: str, algorithm: str
) -> None:
    """Each nonlinear method solves the same equations to 1e-5 pu and radian."""
    runtime, state = _loaded(ieee14)
    newton = _run(runtime, state, {"method": "newton"})
    answer = _run(runtime, state, {"method": method, "max_iterations": 10000})
    assert newton["converged"] and answer["converged"]
    # This is pandapower's own record of the algorithm option used for the run.
    assert state.built.net._options["algorithm"] == algorithm  # noqa: SLF001
    assert set(answer["bus_voltages"]) == set(newton["bus_voltages"])
    for key, expected_voltage in newton["bus_voltages"].items():
        assert answer["bus_voltages"][key] == pytest.approx(expected_voltage, abs=1e-5)
        difference = answer["bus_angles"][key] - newton["bus_angles"][key]
        wrapped = (difference + math.pi) % (2.0 * math.pi) - math.pi
        assert wrapped == pytest.approx(0.0, abs=1e-5)


def _radial_two_bus_document() -> dict[str, Any]:
    return {
        "tensa_case": 1,
        "name": "radial-two-bus",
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
                "r_pu": 0.0,
                "x_pu": 0.1,
                "b_pu": 0.0,
                "rate_a_mva": 0.0,
            }
        ],
        "transformers": [],
        "generators": [
            {
                "key": "gen:1-1",
                "bus": 1,
                "id": "1",
                "p_mw": 0.0,
                "q_mvar": 0.0,
                "v_set_pu": 1.0,
                "mbase_mva": 100.0,
                "r_source_pu": 0.0,
                "x_subtransient_pu": 0.2,
            }
        ],
        "loads": [
            {"key": "load:2-1", "bus": 2, "id": "1", "p_mw": 10.0, "q_mvar": 0.0}
        ],
        "shunts": [],
        "dynamics": [],
        "events": [],
        "notes": [],
        "ext": {},
    }


@pytest.mark.parametrize("method", sorted(_ALGORITHMS))
def test_method_matches_hand_solution(method: str) -> None:
    """A lossless radial feeder has a closed-form voltage and angle."""
    runtime, state = _loaded({"document": _radial_two_bus_document()})
    answer = _run(
        runtime,
        state,
        {"method": method, "tolerance": 1e-12, "max_iterations": 10000},
    )
    assert answer["converged"]
    # With p = 0.1 pu, X = 0.1 pu and V1 = 1, the receiving-end equations give
    # V2 = cos(delta) and p = -sin(2 delta) / (2 X).
    expected_angle = -0.5 * math.asin(2.0 * 0.1 * 0.1)
    expected_voltage = math.cos(expected_angle)
    assert answer["bus_voltages"]["bus:2"] == pytest.approx(expected_voltage, abs=1e-10)
    assert answer["bus_angles"]["bus:2"] == pytest.approx(expected_angle, abs=1e-10)
    assert answer["bus_voltages"]["bus:1"] == pytest.approx(1.0, abs=1e-12)
    assert answer["bus_angles"]["bus:1"] == pytest.approx(0.0, abs=1e-12)


def test_unknown_method_is_refused(ieee14: dict[str, Any]) -> None:
    """An unknown public name is never passed through to pandapower."""
    runtime, state = _loaded(ieee14)
    with pytest.raises(ElementValidationError, match="unknown pandapower power-flow method"):
        _run(runtime, state, {"method": "not-a-method"})


@pytest.mark.parametrize("method", sorted(_FOR_MESHED))
def test_every_method_holds_the_same_reactive_limits(ieee14: dict[str, Any], method: str) -> None:
    """With a unit's upper limit under what it gives, every method holds it there."""
    runtime, state = _loaded(ieee14)
    free = _run(runtime, state, {})
    unit = next(row for row in state.built.generators if row.table == "gen" and row.in_service)
    limit = 0.5 * free["generator_outputs"][unit.key]["q"]
    assert limit > 1.0
    state.built.net.gen.loc[unit.index, ["min_q_mvar", "max_q_mvar"]] = [-limit, limit]
    answer = _run(
        runtime, state, {"method": method, "enforce_q_limits": True, "max_iterations": 10000}
    )
    assert answer["converged"]
    assert answer["generator_outputs"][unit.key]["q"] == pytest.approx(limit, abs=1e-3)
    assert answer["bus_voltages"][f"bus:{unit.bus}"] < free["bus_voltages"][f"bus:{unit.bus}"]


def test_a_sweep_that_fails_on_a_meshed_network_says_what_it_is_for(ieee14: dict[str, Any]) -> None:
    runtime, state = _loaded(ieee14)
    answer = _run(runtime, state, {"method": "backward_forward_sweep"})
    assert answer["converged"] is False
    assert answer["bus_voltages"] == {}
    assert "radial" in answer["notes"][1]


def test_non_newton_non_convergence_has_no_invented_solution(
    ieee14: dict[str, Any],
) -> None:
    """A failed sweep reports failure and names the method that failed."""
    runtime, state = _loaded(ieee14)
    answer = _run(runtime, state, {"method": "gauss_seidel", "max_iterations": 1})
    assert answer["converged"] is False
    assert answer["bus_voltages"] == {}
    assert answer["bus_angles"] == {}
    assert answer["notes"] == [
        "The gauss_seidel power flow did not converge; no previous solution is returned."
    ]
