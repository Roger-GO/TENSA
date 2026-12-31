"""What the loads of a case are in a time-domain run and an eigenvalue analysis, the same in every
engine that runs one: a load follows the shares of constant impedance, current and power the case
gives it and is a constant impedance without any, unless one of the two is asked for all.

Each engine's run is held to the law of the load by the equations of the lines at its bus, and to
the other engines' runs.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from tests._load_laws import (
    FAULT,
    PLAIN,
    SHARED,
    SHARES,
    Run,
    drawn,
    furthest,
    law,
    load_step,
    modes,
    run,
    system,
)

IMPEDANCE = {"p": [1.0, 0.0, 0.0], "q": [1.0, 0.0, 0.0]}
POWER = {"p": [0.0, 0.0, 1.0], "q": [0.0, 0.0, 1.0]}
LAWS = {None: SHARES, "as-case": SHARES, "impedance": IMPEDANCE, "power": POWER}
OTHERS = ["veragrid", pytest.param("sienna", marks=pytest.mark.sienna)]
ENGINES = ["andes", *OTHERS]
#: The runs of the tests, each a run of the shared load that goes off, comes back and is stepped.
EVENTS = {
    "fault": [FAULT],
    "step": [load_step(100.0, 45.0)],
    "off and on": [load_step(0.0, 0.0), load_step(70.0, 30.0, 1.0)],
    "other": [load_step(80.0, 0.0, target=PLAIN)],
}
Runs = Callable[[str, "str | None", str], Run]


@pytest.fixture(autouse=True)
def _engine(request: pytest.FixtureRequest) -> None:
    pytest.importorskip("andes")
    if "engine" in request.fixturenames:
        engine = request.getfixturevalue("engine")
        if engine == "veragrid":
            pytest.importorskip("VeraGridEngine")


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Runs:
    made: dict[tuple[str, str | None, str], Run] = {}

    def of(engine: str, load_model: str | None, name: str) -> Run:
        key = (engine, load_model, name)
        if key not in made:
            made[key] = run(engine, system(), tmp_path_factory.mktemp("run"), load_model, EVENTS[name])
        return made[key]

    return of


@pytest.mark.parametrize("load_model", [None, "impedance", "power"])
@pytest.mark.parametrize("engine", ENGINES)
def test_a_load_draws_by_its_law_through_a_fault(runs: Runs, engine: str, load_model: str | None) -> None:
    """The load is within 2e-6 pu of its law in ANDES, 2e-7 in VeraGrid and 4e-5 in Sienna."""
    ran = runs(engine, load_model, "fault")
    power, volts = drawn(ran)
    # Whatever is asked, a run starts from the power flow, which follows the shares of the case.
    z, i, p = np.array([SHARES["p"], SHARES["q"]]).T
    assert power[0] == pytest.approx(complex(*np.array([0.7, 0.3]) * (z * volts[0] ** 2 + i * volts[0] + p)), abs=1e-5)
    expected = law(LAWS[load_model], volts / volts[0], volts[0])
    gap = np.abs(power.real - power[0].real * expected.real) + np.abs(power.imag - power[0].imag * expected.imag)
    assert volts.min() < 0.8
    assert gap.max() < 1e-4
    others = [LAWS[name] for name in (None, "impedance", "power") if name != load_model]
    for other in others:
        wrong = law(other, volts / volts[0], volts[0])
        assert np.abs(power.real - power[0].real * wrong.real).max() > 0.02


@pytest.mark.parametrize("name", list(EVENTS))
@pytest.mark.parametrize("load_model", [None, "impedance", "power"])
@pytest.mark.parametrize("engine", OTHERS)
def test_the_engines_agree(runs: Runs, engine: str, load_model: str | None, name: str) -> None:
    """Against ANDES the voltages are within 6.5e-5 pu in VeraGrid and 2.4e-4 in Sienna, and the
    angles within 1.5e-5 and 3.9e-4 rad."""
    gaps = furthest(runs("andes", load_model, name), runs(engine, load_model, name), EVENTS[name])
    assert max(gaps.values()) < {"veragrid": 1e-4, "sienna": 5e-4}[engine]
    # What the load model changes is far more than that.
    if name == "fault" and load_model is not None:
        moved = furthest(runs(engine, None, name), runs(engine, load_model, name), EVENTS[name])
        assert moved["voltage|bus:3"] > 1e-2


@pytest.mark.parametrize("engine", ENGINES)
def test_a_step_gives_the_load_its_new_powers_in_the_shares_it_had(runs: Runs, engine: str) -> None:
    for name, (p, q) in (("step", (1.0, 0.45)), ("off and on", (0.7, 0.3))):
        power, volts = drawn(runs(engine, None, name))
        later = runs(engine, None, name)[0] > 1.05
        expected = law(SHARES, volts / volts[0], volts[0])[later]
        assert np.abs(power[later].real - p * expected.real).max() < 1e-4
        assert np.abs(power[later].imag - q * expected.imag).max() < 1e-4
    times = runs(engine, None, "off and on")[0]
    assert np.abs(power[(times > 0.55) & (times < 0.95)]).max() < 1e-4


@pytest.mark.parametrize("engine", ENGINES)
def test_as_case_is_what_nothing_asked_is(runs: Runs, engine: str) -> None:
    one, other = runs(engine, None, "fault"), runs(engine, "as-case", "fault")
    assert max(furthest(one, other, [FAULT]).values()) == 0.0
    assert one[2] == other[2]


@pytest.mark.parametrize("engine", ENGINES)
def test_the_notes_say_what_the_loads_are(runs: Runs, engine: str, tmp_path: Path) -> None:
    follow = (
        "These loads follow the shares of constant impedance, current and power that the case gives "
        f"them: {SHARED}. The other loads are constant impedance"
    )
    unused = f"as asked. The shares the case gives these loads are not used: {SHARED}"
    assert follow in runs(engine, None, "fault")[2]
    assert f"Every load is a constant impedance, {unused}" in runs(engine, "impedance", "fault")[2]
    assert f"Every load is constant power, {unused}" in modes(engine, system(), tmp_path, "power")[1]
    assert follow in modes(engine, system(), tmp_path, None)[1]
    said = modes(engine, system(shares=None), tmp_path, None)[1]
    assert (
        "The case does not say how its loads vary with the voltage, so each is a constant impedance" in said
    )


def _modes(engine: str, folder: Path, load_model: str | None, shares: Any = SHARES) -> np.ndarray[Any, Any]:
    return np.array(modes(engine, system(shares=shares), folder, load_model)[0])


def _apart(one: np.ndarray[Any, Any], other: np.ndarray[Any, Any]) -> float:
    assert len(one) == len(other)
    return float(max(np.abs(other - value).min() for value in one))


@pytest.mark.parametrize("engine", OTHERS)
def test_the_eigenvalues_agree(engine: str, tmp_path: Path) -> None:
    """The furthest one is 1.1e-4 rad/s away in VeraGrid and 9e-7 in Sienna."""
    found = {}
    for load_model in (None, "as-case", "impedance", "power"):
        found[load_model] = _modes(engine, tmp_path, load_model)
        gap = _apart(_modes("andes", tmp_path, load_model), found[load_model])
        assert gap < 2e-4
    assert _apart(found[None], found["as-case"]) == 0.0
    assert _apart(found[None], found["impedance"]) > 0.05
    assert _apart(found[None], found["power"]) > 0.05


@pytest.mark.parametrize("engine", ENGINES)
def test_a_load_without_shares_is_no_load_of_constant_power(engine: str, tmp_path: Path) -> None:
    """The two are the same to a power flow. A run takes the first for a constant impedance."""
    unsaid, said = (_modes(engine, tmp_path, None, shares) for shares in (None, POWER))
    both = _modes(engine, tmp_path, "impedance", POWER)
    assert _apart(unsaid, both) < 1e-6
    assert _apart(unsaid, said) > 0.05
