"""The AC power flow methods of the Sienna engine, against the real Julia runtime.

Two buses worked by hand: bus 1 holds 1 pu, a lossless line of X = 0.1 pu ends at
bus 2, which draws P + jQ. With u the square of the voltage of bus 2, the two power
equations give ``u^2 + (2 Q X - 1) u + X^2 (P^2 + Q^2) = 0`` (the larger root), and
``sin(angle) = -P X / v``. One case of ANDES's holds each method to Newton's answer.
"""

from __future__ import annotations

import math
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

from tensa.core.examples import _andes_cases_dir
from tensa.core.open_case import OpenCase
from tensa.core.wrapper.results import PflowResult
from tensa.engines.sienna import environment
from tensa.engines.sienna.bridge import JuliaBridge
from tensa.engines.sienna.state import AC_PFLOW_METHODS, SiennaState
from tests._sienna import as_it_stands

pytestmark = [
    pytest.mark.integration,
    pytest.mark.sienna,
    pytest.mark.skipif(
        environment.sienna_unavailable_reason() is not None,
        reason="Sienna's Julia runtime is not available",
    ),
]

# The first-order method, which needs far more iterations than the others; the
# largest mismatch it is held to here is looser for the same reason.
_FIRST_ORDER = "gradient_descent"
_X = 0.1


@pytest.fixture(scope="module")
def bridge() -> Iterator[JuliaBridge]:
    started = JuliaBridge()
    started.start()
    yield started


def _state(bridge: JuliaBridge, folder: Path, path: Path) -> SiennaState:
    case = OpenCase(workspace=folder)
    case.load_case(path)
    return as_it_stands(case, SiennaState(str(folder), "test", None, bridge))


def _two_buses(folder: Path, load_mw: float, load_mvar: float, generator_at_2: bool = False) -> Path:
    second = "2 0 0 20 -20 1.0 100 1 0 0;" if generator_at_2 else ""
    path = folder / "two.m"
    path.write_text(
        f"""function mpc = two
mpc.version = '2';
mpc.baseMVA = 100;
mpc.bus = [
1 3 0 0 0 0 1 1.0 0 110 1 1.1 0.9;
2 {2 if generator_at_2 else 1} {load_mw} {load_mvar} 0 0 1 1.0 0 110 1 1.1 0.9;
];
mpc.gen = [
1 {load_mw} 0 500 -500 1.0 100 1 2000 0;
{second}
];
mpc.branch = [
1 2 0 {_X} 0 0 0 0 0 0 1 -360 360;
];
""",
        encoding="utf-8",
    )
    return path


def _by_hand(p: float, q: float) -> tuple[float, float]:
    b = 2 * q * _X - 1.0
    v = math.sqrt((-b + math.sqrt(b * b - 4 * _X**2 * (p * p + q * q))) / 2)
    return v, -math.asin(p * _X / v)


def _bus(result: PflowResult, number: int) -> tuple[float, float]:
    return result.bus_voltages[number], result.bus_angles[number]


@pytest.mark.parametrize("method", [None, "ac", *AC_PFLOW_METHODS])
def test_every_method_gives_the_voltage_worked_by_hand(
    bridge: JuliaBridge, tmp_path: Path, method: str | None
) -> None:
    state = _state(bridge, tmp_path, _two_buses(tmp_path, 100.0, 50.0))
    iterations = 20000 if method == _FIRST_ORDER else None
    result = state.run_pflow(method=method, max_iterations=iterations)
    assert result.converged, result
    # u^2 - 0.9 u + 0.0125 = 0: v = 0.941217 pu, sin(angle) = -0.1 / v.
    assert _bus(result, 2) == pytest.approx(_by_hand(1.0, 0.5), abs=1e-7)
    assert _bus(result, 2)[0] == pytest.approx(0.941217, abs=1e-6)


@pytest.mark.parametrize("method", AC_PFLOW_METHODS)
def test_a_method_without_a_solution_says_so(
    bridge: JuliaBridge, tmp_path: Path, method: str
) -> None:
    # The line can carry V^2 / (2 X) = 5 pu at most, and this load asks for 6.
    state = _state(bridge, tmp_path, _two_buses(tmp_path, 600.0, 0.0))
    result = state.run_pflow(method=method)
    assert result.converged is False
    assert result.bus_voltages == {}


def test_a_generator_at_its_limit_leaves_its_setpoint_and_comes_back(
    bridge: JuliaBridge, tmp_path: Path
) -> None:
    state = _state(bridge, tmp_path, _two_buses(tmp_path, 100.0, 50.0, generator_at_2=True))
    held = state.run_pflow(enforce_q_limits=True)
    # Holding 1 pu asks for more than its 20 MVAr, so 30 MVAr come over the line.
    assert _bus(held, 2) == pytest.approx(_by_hand(1.0, 0.3), abs=1e-7)
    generator = next(
        output
        for idx, output in held.generator_outputs.items()
        if held.keys["generator"][str(idx)] == "gen:2-1"
    )
    assert generator.q == pytest.approx(20.0, abs=1e-6)
    free = state.run_pflow()
    assert _bus(free, 2)[0] == pytest.approx(1.0, abs=1e-12)
    # And the setpoint it came back to is what the next limited run starts from.
    again = state.run_pflow(method="trust_region", enforce_q_limits=True)
    assert _bus(again, 2) == pytest.approx(_bus(held, 2), abs=1e-8)


def test_the_methods_agree_with_newton_on_a_real_case(bridge: JuliaBridge, tmp_path: Path) -> None:
    cases = _andes_cases_dir()
    assert cases is not None
    path = Path(shutil.copy(cases / "ieee39" / "ieee39.raw", tmp_path / "ieee39.raw"))
    state = _state(bridge, tmp_path, path)
    for limited in (False, True):
        newton = state.run_pflow(method="newton", enforce_q_limits=limited)
        assert newton.converged
        for method in AC_PFLOW_METHODS:
            # A few steps of a first-order method solve no network of this size. It
            # ran just after a solve, so starting from that answer would hide it.
            result = state.run_pflow(method=method, enforce_q_limits=limited)
            assert result.converged is (method != _FIRST_ORDER), method
            for number in result.bus_voltages:
                assert _bus(result, number) == pytest.approx(_bus(newton, number), abs=1e-8), method
