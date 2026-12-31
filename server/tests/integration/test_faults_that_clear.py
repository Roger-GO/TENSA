"""A fault that clears: the run goes on, from a voltage that can be.

ANDES by itself stops on the clearing time of some faults, and after others leaves a bus at zero
volts for the rest of the run and reports it as solved (``tensa.core.fault_clearing`` and
``tensa.core.sound_steps`` say why). Each fault here does one or the other without them, which
the last test holds.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import andes
import numpy as np
import pytest

from tensa.core.disturbance import FaultSpec
from tensa.core.sound_steps import _impossible
from tensa.core.wrapper import Wrapper

pytestmark = pytest.mark.integration

_PUBLISHED = Path(__file__).parents[1] / "published" / "cases"


def _wscc9() -> Wrapper:
    wrapper = Wrapper(workspace=_PUBLISHED, session_id="clearing")
    wrapper.load_case(_PUBLISHED / "wscc9_classical.raw", addfiles=[_PUBLISHED / "wscc9_damped.dyr"])
    return wrapper


def _ieee39() -> Wrapper:
    cases = Path(andes.utils.paths.get_case("ieee39/ieee39_full.xlsx")).parent
    wrapper = Wrapper(workspace=cases, session_id="clearing")
    wrapper.load_case(cases / "ieee39_full.xlsx")
    return wrapper


def _feeder() -> Wrapper:
    """A 69 kV source, a 12.47 kV feeder whose lines have as much resistance as reactance, and a
    small unit at its end."""
    wrapper = Wrapper(workspace=_PUBLISHED, session_id="clearing")
    wrapper.create_blank()
    for number, kv in ((1, 69.0), (2, 12.47), (3, 12.47), (4, 12.47), (5, 12.47)):
        wrapper.add_element("Bus", {"idx": number, "name": f"B{number}", "Vn": kv})
    for one, other, r, x in ((1, 2, 0.0, 0.8), (2, 3, 0.55, 0.5), (3, 4, 0.7, 0.4), (2, 5, 0.4, 0.4)):
        wrapper.add_element("Line", {
            "bus1": one, "bus2": other, "r": r, "x": x, "b": 0.0,
            "Vn1": 69.0 if one == 1 else 12.47, "Vn2": 12.47})
    wrapper.add_element("Slack", {"idx": "grid", "bus": 1, "v0": 1.02, "Vn": 69.0, "Sn": 100.0})
    wrapper.add_element("PV", {"idx": "unit", "bus": 5, "v0": 1.0, "p0": 0.012, "Vn": 12.47, "Sn": 100.0})
    for bus, p, q in ((3, 0.04, 0.015), (4, 0.012, 0.003), (5, 0.008, 0.0025)):
        wrapper.add_element("PQ", {"bus": bus, "p0": p, "q0": q, "Vn": 12.47})
    for bus, gen, kv in ((1, "grid", 69.0), (5, "unit", 12.47)):
        wrapper.add_element("GENCLS", {
            "bus": bus, "gen": gen, "Vn": kv, "Sn": 100.0, "M": 6.0, "xd1": 0.3, "D": 0.0})
    return wrapper


def _run(wrapper: Wrapper, bus: Any, clear: float, *, x: float, step: float | None = 0.005) -> tuple[Any, bool]:
    """The System after a fault at 0.1 s that lasts ``clear`` seconds, and whether it got there."""
    wrapper.add_disturbance(FaultSpec(bus_idx=bus, tf=0.1, tc=0.1 + clear, xf=x, rf=0.0))
    wrapper.run_pflow()
    result = wrapper.run_tds(tf=1.0, h=step)
    return wrapper._ss, bool(result.converged and result.final_t == pytest.approx(1.0))


#: The case, the bus, how long the fault lasts, its reactance, and the step (None is ANDES's own).
_FAULTS: dict[str, tuple[Callable[[], Wrapper], Any, float, float, float | None]] = {
    "a feeder, at its end": (_feeder, 4, 0.1, 0.05, 0.005),
    "nine buses, for long": (_wscc9, 4, 0.3, 1e-3, 0.005),
    "39 buses, for three cycles": (_ieee39, 19, 0.05, 1e-3, None),
}


@pytest.mark.parametrize("name", _FAULTS)
def test_the_run_goes_on_with_voltages_that_can_be(name: str) -> None:
    make, bus, clear, x, step = _FAULTS[name]
    system, finished = _run(make(), bus, clear, x=x, step=step)
    assert finished
    times = np.asarray(system.dae.ts.t)
    after = np.asarray(system.dae.ts.y)[times > 0.1 + clear + 1e-6][:, np.asarray(system.Bus.v.a)]
    assert after.min() > 0.2
    assert after[-1].min() > 0.6


def _by_hand(system: Any, bus: int, clear: float, x: float, end: float) -> tuple[Any, Any]:
    """The same run from the swing equations of the classical model: the network as an admittance
    matrix, the loads as admittances, each machine a constant voltage behind its reactance."""
    from scipy.integrate import solve_ivp

    count = system.Bus.n
    place = {idx: i for i, idx in enumerate(system.Bus.idx.v)}
    volts = np.asarray(system.dae.ts.y)[0][np.asarray(system.Bus.v.a)] * np.exp(
        1j * np.asarray(system.dae.ts.y)[0][np.asarray(system.Bus.a.a)])
    y = np.zeros((count, count), dtype=complex)
    line = system.Line
    for i in range(line.n):
        a, b = place[line.bus1.v[i]], place[line.bus2.v[i]]
        series = 1.0 / complex(line.r.v[i], line.x.v[i])
        half, ratio = 0.5j * line.b.v[i], line.tap.v[i] * np.exp(1j * line.phi.v[i])
        y[a, a] += (series + half) / abs(ratio) ** 2
        y[b, b] += series + half
        y[a, b] -= series / np.conj(ratio)
        y[b, a] -= series / ratio
    injected = y @ volts
    for i in range(system.PQ.n):
        at = place[system.PQ.bus.v[i]]
        load = complex(system.PQ.p0.v[i], -system.PQ.q0.v[i]) / abs(volts[at]) ** 2
        y[at, at] += load
        injected[at] += load * volts[at]
    unit = system.GENCLS
    at = np.array([place[one] for one in unit.bus.v])
    tie = 1.0 / (1j * np.asarray(unit.xd1.v))
    inner = volts[at] + injected[at] / tie
    y[at, at] += tie
    size, angle = np.abs(inner), np.angle(inner)
    inertia, damping = np.asarray(unit.M.v), np.asarray(unit.D.v)
    grid = {False: np.linalg.inv(y)}
    fault = y.copy()
    fault[place[bus], place[bus]] += 1.0 / (1j * x)
    grid[True] = np.linalg.inv(fault)

    def network(delta: Any, on: bool) -> tuple[Any, Any]:
        source = size * np.exp(1j * delta)
        drive = np.zeros(count, dtype=complex)
        drive[at] = tie * source
        there = grid[on] @ drive
        return there, np.real(source * np.conj(tie * (source - there[at])))

    power = network(angle, False)[1]
    turn = 2.0 * np.pi * system.config.freq

    def swing(_t: float, state: Any, on: bool) -> Any:
        delta, speed = np.split(state, 2)
        return np.concatenate(
            [turn * speed, (power - network(delta, on)[1] - damping * speed) / inertia])

    state = np.concatenate([angle, np.zeros(len(angle))])
    for on, start, stop in ((True, 0.1, 0.1 + clear), (False, 0.1 + clear, end)):
        state = solve_ivp(swing, (start, stop), state, args=(on,), rtol=1e-10, atol=1e-12).y[:, -1]
    delta = state[: len(angle)]
    return delta, np.abs(network(delta, False)[0])


def test_the_run_after_a_long_fault_is_the_one_the_swing_equations_give() -> None:
    system, finished = _run(_wscc9(), 4, 0.3, x=1e-3)
    assert finished
    delta, volts = _by_hand(system, 4, 0.3, 1e-3, 1.0)
    there = np.asarray(system.dae.x)[np.asarray(system.GENCLS.delta.a)]
    # The trapezoidal rule at 5 ms against an integration to ten digits.
    assert there - there[0] == pytest.approx(delta - delta[0], abs=5e-3)
    assert np.asarray(system.dae.y)[np.asarray(system.Bus.v.a)] == pytest.approx(volts, abs=5e-3)


@pytest.mark.parametrize("name", _FAULTS)
def test_andes_by_itself_does_not_get_there(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """What the two modules are for. When this fails, ANDES has mended it and they can go."""
    from tensa.core.wrapper import tds

    monkeypatch.setattr(tds, "start_from_before_the_fault", lambda _system: None)
    monkeypatch.setattr(tds, "keep_voltages_sound", lambda _system: None)
    make, bus, clear, x, step = _FAULTS[name]
    system, finished = _run(make(), bus, clear, x=x, step=step)
    assert not finished or _impossible(system).any()
