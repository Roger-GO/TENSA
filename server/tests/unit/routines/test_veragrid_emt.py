"""VeraGrid's waveforms against phasors and against the transient of an RL circuit."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from tensa.core.errors import ElementValidationError
from tests._awkward import AWKWARD
from tests._emt_cases import (
    answer,
    awkward,
    bus,
    exchange,
    line,
    load,
    phasors,
    transformer,
    unit,
    varied,
)
from tests._engines import need
from tests._exchange import andes_power_flow, make_exchange

need("veragrid")

_OMEGA = 2.0 * math.pi * 60.0
_PERIOD = 1.0 / 60.0


def _waves(result: dict[str, Any]) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    curves = result["curves"]["voltage"]
    return np.asarray(curves["x"]), {k: np.asarray(v) for k, v in curves["lines"].items()}


def _balanced(t: np.ndarray, size: float, angle: float, phase: str, omega: float) -> np.ndarray:
    """The voltage of a phase in the steady state, per unit of the nominal peak."""
    return size * np.sin(omega * t + angle - 2.0 * math.pi / 3.0 * "abc".index(phase))


@pytest.fixture(scope="module")
def ieee14(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    return make_exchange(
        tmp_path_factory.mktemp("emt_ieee14"), "ieee14/ieee14.raw", "ieee14/ieee14.dyr"
    )


def test_ieee14_stays_on_the_phasors_of_andes(
    ieee14: dict[str, Any], tmp_path: Path
) -> None:
    result = answer(ieee14, "emt", t_end=0.1, step=1e-4)
    assert result["converged"], result["status"]
    assert result["summary"]["final_t"] == pytest.approx(0.1, abs=1e-12)
    t, waves = _waves(result)
    assert len(t) == 1001 and len(waves) == 3 * 14
    solved = andes_power_flow(tmp_path, "ieee14/ieee14.raw")["bus"]
    for name, wave in waves.items():
        key, phase = name.split("|")
        expected = _balanced(t, *solved[key], phase, _OMEGA)
        assert np.max(np.abs(wave - expected)) < 1e-3, name


@pytest.mark.parametrize("connection", ["YNyn", "Dyn", "YNd"])
def test_a_case_with_one_of_everything_stays_in_its_steady_state(
    tmp_path: Path, connection: str
) -> None:
    case = varied(tmp_path)
    result = answer(case, "emt", t_end=0.04, step=5e-5, transformer_connection=connection)
    assert result["converged"], result["status"]
    t, waves = _waves(result)
    solved = {f"bus:{number}": v for number, v in phasors(case).items()}
    assert {name.split("|")[0] for name in waves} == {f"bus:{n}" for n in range(1, 7)}
    for name, wave in waves.items():
        key, phase = name.split("|")
        v = solved[key]
        expected = _balanced(t, abs(v), np.angle(v), phase, 2.0 * math.pi * 50.0)
        assert np.max(np.abs(wave - expected)) < 1e-3, name
    said = " ".join(result["notes"])
    assert "branch:5-4-2" in said and "gen:6-3" in said and "load:8-1" in said
    assert "bus:7, bus:8, bus:9" in said and f"connected {connection}" in said


@pytest.mark.parametrize("name", sorted(AWKWARD))
def test_an_awkward_system_stays_on_the_phasors_of_andes(tmp_path: Path, name: str) -> None:
    case, solved = awkward(tmp_path, name)
    result = answer(case, "emt", t_end=0.02, step=1e-4)
    assert result["converged"], result["status"]
    t, waves = _waves(result)
    document = case["document"]
    keys = {record["key"]: record["number"] for record in document["buses"]}
    assert {line.split("|")[0] for line in waves} == {k for k, n in keys.items() if n in solved}
    for line_name, wave in waves.items():
        key, phase = line_name.split("|")
        v = solved[keys[key]]
        omega = 2.0 * math.pi * document["freq_hz"]
        expected = _balanced(t, abs(v), float(np.angle(v)), phase, omega)
        assert np.max(np.abs(wave - expected)) < 1e-3, line_name


# A machine with no load behind a line: nothing flows until the far end is faulted.
_R_SOURCE, _X_SOURCE, _R_LINE, _X_LINE = 0.002, 0.2, 0.03, 0.1
_START, _CLEAR = 0.01, 0.06


@pytest.fixture(scope="module")
def faulted(tmp_path_factory: pytest.TempPathFactory) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    case = exchange(
        tmp_path_factory.mktemp("emt_rl"),
        buses=[bus(1, 100.0, "ref"), bus(2, 100.0)],
        lines=[line(1, 2, _R_LINE, _X_LINE)],
        generators=[unit(1, "1", 0.0, _R_SOURCE, _X_SOURCE)],
        loads=[],
        shunts=[],
    )
    result = answer(
        case, "emt", t_end=0.1, step=2e-5,
        fault_bus="bus:2", fault_start=_START, fault_end=_CLEAR,
    )
    assert result["converged"], result["status"]
    return _waves(result)


def test_the_faulted_bus_has_no_voltage_during_the_fault(
    faulted: tuple[np.ndarray, dict[str, np.ndarray]],
) -> None:
    t, waves = faulted
    before, during = t < _START - 1e-9, (t > _START + 1e-4) & (t < _CLEAR)
    for phase in "abc":
        wave = waves[f"bus:2|{phase}"]
        assert np.max(np.abs(wave[before])) > 0.86
        # The current, about 3 pu with its offset below 7, through 1e-4 pu.
        assert np.max(np.abs(wave[during])) < 8e-4


def test_the_other_end_follows_the_transient_of_an_rl_circuit(
    faulted: tuple[np.ndarray, dict[str, np.ndarray]],
) -> None:
    """Each phase is a source behind R and L closed on a short circuit at ``_START``, whose
    current has the closed form of the steady state less its value at the closing, decaying
    with L / R; the end of the line has its R i + L di/dt."""
    t, waves = faulted
    during = (t > _START + 1e-3) & (t < _CLEAR)
    since = t[during] - _START
    r = _R_SOURCE + _R_LINE + 1e-4
    z = complex(r, _X_SOURCE + _X_LINE)
    tau = z.imag / _OMEGA / r
    for k, phase in enumerate("abc"):
        turn = _OMEGA * _START - 2.0 * math.pi * k / 3.0
        angle = turn - float(np.angle(z))
        steady = np.exp(1j * (_OMEGA * since + angle)) / abs(z)
        offset = math.sin(angle) / abs(z) * np.exp(-since / tau)
        current = steady.imag - offset
        slope = _OMEGA * steady.real + offset / tau
        expected = (_R_LINE + 1e-4) * current + _X_LINE / _OMEGA * slope
        assert np.max(np.abs(waves[f"bus:1|{phase}"][during] - expected)) < 1e-3, phase


def test_the_offset_decays_with_l_over_r(
    faulted: tuple[np.ndarray, dict[str, np.ndarray]],
) -> None:
    """The mean of a period leaves the offset alone, and falls by exp(-T R / L) in the next."""
    t, waves = faulted
    span = round(_PERIOD / 2e-5)
    first = round((_START + 1e-3) / 2e-5)
    r, x = _R_SOURCE + _R_LINE + 1e-4, _X_SOURCE + _X_LINE
    assert len(t) == 5001
    for phase in "ab":
        wave = waves[f"bus:1|{phase}"]

        def mean(start: int, wave: np.ndarray = wave) -> float:
            # A period is 833.33 steps: whole ones and the part that is left.
            part = _PERIOD / 2e-5 - span
            return float(wave[start : start + span].sum() + part * wave[start + span])

        ratio = mean(first + span) / mean(first)
        expected = math.exp(-span * 2e-5 * r * _OMEGA / x)
        assert ratio == pytest.approx(expected, rel=0.03), phase


def test_the_voltage_comes_back_when_the_fault_is_cleared(
    faulted: tuple[np.ndarray, dict[str, np.ndarray]],
) -> None:
    """Each phase opens within a period of the clearing, and nothing flows after it."""
    t, waves = faulted
    after = t > _CLEAR + _PERIOD
    for phase in "abc":
        wave = waves[f"bus:2|{phase}"]
        assert abs(wave[np.searchsorted(t, _CLEAR + 1e-9)]) < 8e-4
        expected = _balanced(t[after], 1.0, 0.0, phase, _OMEGA)
        assert np.max(np.abs(wave[after] - expected)) < 2e-3, phase


def _small(folder: Path, **changes: Any) -> dict[str, Any]:
    lists: dict[str, Any] = {
        "buses": [bus(1, 20.0, "ref"), bus(2, 100.0), bus(3, 100.0)],
        "lines": [line(2, 3, 0.01, 0.1)],
        "transformers": [transformer(1, 2, 20.0, 100.0, 0.0, 0.1)],
        "generators": [unit(1, "1", 0.0, 0.0, 0.2)],
        "loads": [load(3, "1", 10.0, 0.0)],
    }
    return exchange(folder, **{**lists, **changes})


def test_the_buses_asked_are_the_ones_answered(tmp_path: Path) -> None:
    result = answer(
        _small(tmp_path), "emt", t_end=1e-3, step=1e-4, record_buses=["bus:3", "bus:1"]
    )
    assert list(result["curves"]["voltage"]["lines"]) == [
        f"bus:{n}|{phase}" for n in (3, 1) for phase in "abc"
    ]


def test_with_no_bus_asked_the_faulted_one_comes_first(tmp_path: Path) -> None:
    result = answer(
        _small(tmp_path), "emt", t_end=2e-3, step=1e-4,
        fault_bus="bus:3", fault_start=5e-4, fault_end=1e-3,
    )
    assert list(result["curves"]["voltage"]["lines"]) == [
        f"bus:{n}|{phase}" for n in (3, 1, 2) for phase in "abc"
    ]


@pytest.mark.parametrize(
    ("options", "sentence"),
    [
        ({"fault_bus": "bus:9"}, "bus 'bus:9' is not in the part"),
        ({"fault_bus": "bus:3", "fault_start": 0.05, "fault_end": 0.05}, "cleared after it starts"),
        ({"fault_bus": "bus:3", "fault_start": 0.2, "fault_end": 0.3}, "after the end of the run"),
        ({"fault_bus": "bus:3", "fault_start": 0.02, "fault_end": 0.020001}, "less than the step"),
        ({"record_buses": ["bus:3", "bus:9"]}, "record_buses names 'bus:9'"),
        ({"t_end": 1e-3, "step": 1e-3}, "gives 1 points"),
        ({"t_end": 100.0, "step": 1e-6}, "more than the engine can keep in memory"),
        ({"machine_x2_x1": 1.2}, "machine_x2_x1 must be 1"),
        ({"machine_x0_x1": 0.0}, "machine_x0_x1 must be above zero"),
    ],
)
def test_options_that_cannot_be_met_are_refused(
    tmp_path: Path, options: dict[str, Any], sentence: str
) -> None:
    with pytest.raises(ElementValidationError, match=sentence):
        answer(_small(tmp_path), "emt", **options)


@pytest.mark.parametrize(
    ("changes", "sentence"),
    [
        ({"generators": [unit(1, "1", 0.0, 0.0, None)]}, "no generator in service has a subtr"),
        (
            {"generators": [unit(1, "1", 0.0, 0.0, 0.2), unit(1, "2", 0.0, 0.0, None)]},
            "no subtransient reactance: gen:1-2. Every unit",
        ),
        ({"generators": [unit(1, "1", 0.0, 0.0, 0.2, in_service=False)]}, "no generator is in"),
        ({"lines": [line(2, 3, 0.01, -0.1)]}, "branch:2-3-1 has a series reactance of -0.1"),
    ],
)
def test_a_case_that_lacks_what_the_engine_needs_is_refused(
    tmp_path: Path, changes: dict[str, Any], sentence: str
) -> None:
    with pytest.raises(ElementValidationError, match=sentence):
        answer(_small(tmp_path, **changes), "emt")


@pytest.mark.parametrize("connection", ["Yy", "YNd"])
def test_a_part_cut_off_from_ground_runs_and_is_named(tmp_path: Path, connection: str) -> None:
    result = answer(
        _small(tmp_path, loads=[]), "emt", t_end=0.02, step=1e-4, transformer_connection=connection
    )
    assert result["converged"], result["status"]
    assert any("ground together: bus:2, bus:3." in note for note in result["notes"])
    t, waves = _waves(result)
    assert np.max(np.abs(waves["bus:3|c"] - _balanced(t, 1.0, 0.0, "c", _OMEGA))) < 1e-3


def test_a_power_flow_with_no_solution_is_told_and_not_raised(tmp_path: Path) -> None:
    case = _small(tmp_path, loads=[load(3, "1", 9000.0, 0.0)])
    result = answer(case, "emt")
    assert not result["converged"]
    assert "power flow did not converge" in result["status"]


def test_the_waves_start_at_the_angle_of_the_reference_bus(tmp_path: Path) -> None:
    """The offset of a fault current depends on where on the wave the fault falls."""
    case = exchange(
        tmp_path,
        buses=[{**bus(1, 100.0, "ref"), "angle_deg": 40.0}, bus(2, 100.0)],
        lines=[line(1, 2, _R_LINE, _X_LINE)],
        generators=[unit(1, "1", 0.0, _R_SOURCE, _X_SOURCE)],
        loads=[],
        shunts=[],
    )
    t, waves = _waves(answer(case, "emt", t_end=0.02, step=5e-5))
    for phase in "abc":
        expected = _balanced(t, 1.0, math.radians(40.0), phase, _OMEGA)
        assert np.max(np.abs(waves[f"bus:1|{phase}"] - expected)) < 1e-3
