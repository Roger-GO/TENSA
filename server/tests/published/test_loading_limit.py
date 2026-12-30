"""The most a network can carry: the nose of the continuation power flow."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pytest
from scipy.optimize import brentq

from tests.published._bench import CASES, Bench
from tests.published._net import Net
from tests.published._run import andes_case, column, outcomes

pytestmark = pytest.mark.integration

_MATPOWER = "MATPOWER 8.1, lib/t/t_cpf.m, https://github.com/MATPOWER/matpower"
_NEWTON = "the last loading at which Newton's method finds a solution, tests/published/_net.py"


def _nose(
    net: Net, *, generation: bool, q_limits: bool = False, pinned: bool = False, upto: float = math.inf
) -> tuple[float, Any]:
    """The highest loading factor with a solution (0 is the case itself), by halving the step.

    ``pinned`` is a path on which a unit that came to a limit never leaves it and the reference
    unit has limits as well. That path ends where the voltage of the reference would rise once
    its unit is at its highest output, since such a unit holds its set-point again.
    ``upto`` stops the path at a loading on the way.
    """
    held: dict[int, float] | None = {} if pinned else None
    at, step, start = 0.0, 0.02 if pinned else 0.1, net.solve(q_limits=q_limits, held_at=held)
    assert start is not None
    while step > 1e-7 and at < upto:
        there, trial = min(at + step, upto), None if held is None else dict(held)
        found = net.solve(load=1 + there, generation=1 + (there if generation else 0.0),
                          q_limits=q_limits, start=start, tolerance=1e-9, held_at=trial)
        over = trial and found is not None and trial.get(net.ref, 0) > 0
        if over and abs(found[net.ref]) > abs(start[net.ref]) + 1e-9:
            found = None
        if found is None or np.abs(found).min() < 0.3 or np.abs(found - start).max() > 0.3:
            step /= 2
        else:
            at, start, held = there, found, trial
    return at, start


@pytest.mark.parametrize(
    ("system", "file", "lam", "room"),
    [
        # The target of MATPOWER's runs is 2.5 times the case, so 1 there is 1.5 here.
        ("MATPOWER 9-bus of the CPF test", CASES / "cpf9.m", 0.99025, 1.5e-3),
        ("IEEE 14-bus", andes_case("matpower/case14.m"), 2.0401678, 1.5e-3),
    ],
)
def test_the_nose_matpower_finds(bench: Bench, system: str, file: Any, lam: float, room: float) -> None:
    bench.open(system, file)
    exact, _ = _nose(Net(file), generation=True)
    assert exact == pytest.approx(1.5 * lam, abs=room)
    for engine, tables in bench.run("cpf", options={"direction": "load_and_generation"}).items():
        study = tables["study"]
        assert study["summary"]["nose_found"], engine
        bench.check("cpf", engine, "highest loading, loads and units raised", study["summary"]["max_loading"],
                    1.5 * lam, abs=room, unit="1", source=_MATPOWER)


@pytest.mark.parametrize("direction", ["load", "load_and_generation"])
@pytest.mark.parametrize("q_limits", [False, True])
def test_the_nose_with_a_shifter_and_reactive_limits(
    bench: Bench, direction: str, q_limits: bool
) -> None:
    """A unit that reaches its reactive limit is held there, and the nose comes sooner. Two units
    of this case start at their lowest output and take the voltage up as the load grows. ANDES
    leaves them where they are and limits the reference unit too, which it has to say; its
    answer is held to that path."""
    bench.open("7 buses with a phase shifter", "shifter7.m")
    net = Net(CASES / "shifter7.m")
    generation = direction == "load_and_generation"
    free, _ = _nose(net, generation=generation, q_limits=q_limits)
    if q_limits:
        assert free < _nose(net, generation=generation)[0] - 0.01
    total = float(net.load.real.sum()) * net.base
    options = {"direction": direction, "enforce_q_limits": q_limits}
    for engine, tables in bench.run("cpf", options=options).items():
        study = tables["study"]
        assert study["summary"]["nose_found"], engine
        pinned = q_limits and engine == "andes"
        exact = free
        if pinned:
            exact, _ = _nose(net, generation=generation, q_limits=True, pinned=True)
            said = " ".join(study["notes"])
            assert "keeps it at the limit" in said and "reference unit is held" in said, said
        name = f"highest loading, {direction}{', reactive limits held' if q_limits else ''}"
        bench.check("cpf", engine, name, study["summary"]["max_loading"], exact, abs=2e-3,
                    unit="1", kind="independent", source=_NEWTON)
        bench.check("cpf", engine, f"load margin, {direction}{', limits' if q_limits else ''}",
                    study["summary"]["load_margin_mw"], exact * total, abs=2e-3 * total, unit="MW",
                    kind="independent", source=_NEWTON)
        # Every point of the curve on the way is a power flow of its own.
        curve = study["curves"]["voltage"]
        place = int(np.searchsorted(curve["x"], 0.7 * exact))
        factor = curve["x"][place]
        _, there = _nose(net, generation=generation, q_limits=q_limits, pinned=pinned, upto=factor)
        bench.check("cpf", engine, f"voltages on the way, {direction}{', limits' if q_limits else ''}",
                    {key: line[place] for key, line in curve["lines"].items()},
                    dict(zip(net.bus_keys(), np.abs(there).tolist(), strict=True)),
                    unit="pu", abs=1e-4, kind="independent", source=_NEWTON)


def test_the_nose_of_two_buses(bench: Bench) -> None:
    """A lossless line of reactance x at 1 pu carries a load of power factor cos(a) up to
    cos(a) / (2 x (1 + sin(a))), at a voltage of 1 / sqrt(2 (1 + sin(a)))."""
    bench.open("2 buses", "two2.m")
    x, p, q = 0.2, 0.8, 0.3
    size = math.hypot(p, q)
    sine, cosine = q / size, p / size
    most = cosine / (2 * x * (1 + sine))
    low = 1 / math.sqrt(2 * (1 + sine))
    # The same by the voltage equation, to be sure of the formula.
    def slack(load: float) -> float:
        r = load / cosine * sine
        return (2 * r * x - 1) ** 2 - 4 * x**2 * (load**2 + r**2)
    assert brentq(slack, 0.1, most * 1.05) == pytest.approx(most)
    for engine, tables in bench.run("cpf").items():
        study = tables["study"]
        bench.check("cpf", engine, "highest loading", study["summary"]["max_loading"], most / p - 1,
                    abs=2e-3, unit="1", kind="closed-form",
                    source="the largest load of a lossless line at 1 pu, worked out in the test")
        bench.check("cpf", engine, "voltage at the nose", column(study["tables"]["buses"], "v_pu")["bus:2"],
                    low, abs=0.03, unit="pu", kind="closed-form",
                    source="the largest load of a lossless line at 1 pu, worked out in the test")


def test_the_reference_unit_and_its_reactive_limit(bench: Bench) -> None:
    """MATPOWER's test with limits hands the reference to another unit when it is at its limit,
    which neither engine does. Each says what it does, and is held to that."""
    bench.open("MATPOWER 9-bus of the CPF test", "cpf9.m")
    net = Net(CASES / "cpf9.m")
    for engine, outcome in outcomes(bench, "cpf", options={
        "direction": "load_and_generation", "enforce_q_limits": True,
    }).items():
        assert outcome["ran"], (engine, outcome["problem"])
        said = " ".join(outcome["document"]["tables"]["study"]["notes"] + outcome["notes"])
        limited = engine == "andes"
        assert ("reference unit is held" if limited else "reference bus has no reactive limit") in said
        exact, _ = _nose(net, generation=True, q_limits=True, pinned=limited)
        bench.check("cpf", engine, "highest loading, reactive limits held",
                    outcome["document"]["tables"]["study"]["summary"]["max_loading"], exact, abs=2e-3,
                    unit="1", kind="independent", source=_NEWTON)
