"""The modes of a simulated response: known signals, and the eigenvalues of the case."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.routines import run_routine
from tensa.engines.veragrid.routines.ring_down import find_modes
from tests._engines import need
from tests._exchange import loaded_state, make_exchange

need("veragrid")


def _signal(
    times: Any, modes: list[tuple[float, float, list[float]]], channels: int
) -> Any:
    """Decaying cosines of a real part and a frequency, with a size on each channel."""
    return np.column_stack([
        sum(
            sizes[c] * np.exp(real * times) * np.cos(2 * np.pi * hz * times + 0.4 * c)
            for real, hz, sizes in modes
        )
        for c in range(channels)
    ])


@pytest.mark.parametrize("channels", [1, 3])
def test_known_modes_are_found(channels: int) -> None:
    times = np.arange(0.0, 9.0, 0.02)
    modes = [
        (-0.05, 0.6, [1.0, -0.6, 0.2]),
        # Closer to the next than the half hertz at which VeraGrid's own settings join two.
        (-0.3, 1.1, [0.5, 0.5, -0.9]),
        (-0.15, 1.4, [0.3, -0.8, 0.1]),
        # Gone in a second, which VeraGrid's own settings leave out.
        (-3.0, 2.0, [0.8, 0.3, 0.4]),
    ]
    signals = 1e-4 * (_signal(times, modes, channels) + 0.7)
    rows = find_modes(times, signals, 0.1, 5.0)
    assert [row["mode"] for row in rows] == [1, 2, 3, 4]
    found = sorted((row["frequency_hz"], row["real"]) for row in rows)
    for (hz, real), (expected, hertz, _sizes) in zip(found, modes, strict=True):
        assert hz == pytest.approx(hertz, abs=1e-6) and real == pytest.approx(expected, abs=1e-5)
    slow = min(rows, key=lambda row: row["frequency_hz"])
    assert slow["damping_pct"] == pytest.approx(100 * 0.05 / math.hypot(0.05, 1.2 * math.pi), rel=1e-4)
    fast = max(rows, key=lambda row: row["frequency_hz"])
    assert fast["damping_pct"] == pytest.approx(100 * 3.0 / math.hypot(3.0, 4 * math.pi), rel=1e-4)
    assert math.fsum(row["energy_pct"] for row in rows) == pytest.approx(100.0)
    assert [row["energy_pct"] for row in rows] == sorted((r["energy_pct"] for r in rows), reverse=True)
    # Only what was asked for is listed, and its shares add up again.
    some = find_modes(times, signals, 1.0, 1.5)
    assert sorted(round(row["frequency_hz"], 3) for row in some) == [1.1, 1.4]
    assert math.fsum(row["energy_pct"] for row in some) == pytest.approx(100.0)


def test_a_growing_swing_noise_and_nothing_at_all() -> None:
    times = np.arange(0.0, 9.0, 0.02)
    rows = find_modes(times, _signal(times, [(0.2, 0.8, [1.0])], 1), 0.1, 5.0)
    assert len(rows) == 1 and rows[0]["real"] == pytest.approx(0.2) and rows[0]["damping_pct"] < 0.0
    noise = np.random.default_rng(1).normal(0.0, 1e-3, (len(times), 1))
    rows = find_modes(times, _signal(times, [(-0.2, 0.8, [1.0])], 1) + noise, 0.1, 5.0)
    assert rows[0]["frequency_hz"] == pytest.approx(0.8, rel=2e-3)
    assert rows[0]["real"] == pytest.approx(-0.2, rel=2e-2)
    assert rows[0]["energy_pct"] > 99.0
    assert find_modes(times, np.zeros((len(times), 2)), 0.1, 5.0) == []


def _run(state: Any, **options: Any) -> dict[str, Any]:
    return run_routine("veragrid", state, {"routine": "ring_down", "options": options})


def _swings(state: Any, load_model: str = "impedance") -> list[complex]:
    """The oscillating eigenvalues of the same model, by linearising it."""
    values = state.run_eig(load_model=load_model)["eigenvalues"]
    return [complex(v["real"], v["imag"]) for v in values if v["imag"] > 0.05]


@pytest.fixture(scope="module")
def kundur(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    return make_exchange(
        tmp_path_factory.mktemp("kundur"), "kundur/kundur.raw", "kundur/kundur_gencls.dyr"
    )


def test_kundur_has_its_three_swings(kundur: dict[str, Any]) -> None:
    # Four classical machines without damping: three swings, one between the areas and one in
    # each, that neither grow nor decay.
    state = loaded_state("veragrid", kundur)
    before = [float(load.P) for load in state.grid.loads]
    answer = _run(state, load="load:7-2")
    rows = answer["tables"]["modes"]
    expected = _swings(state)
    assert len(rows) == len(expected) == 3
    assert answer["summary"]["modes"] == 3
    assert answer["summary"]["least_damping_pct"] == min(row["damping_pct"] for row in rows)
    for row in rows:
        nearest = min(expected, key=lambda pole: abs(pole.imag - row["imag"]))
        assert row["frequency_hz"] == pytest.approx(nearest.imag / (2 * math.pi), rel=5e-3)
        assert abs(row["damping_pct"]) < 0.1
    # The step on one side of the tie moves the areas against each other the most.
    assert rows[0]["frequency_hz"] == min(row["frequency_hz"] for row in rows)
    assert [float(load.P) for load in state.grid.loads] == before
    assert any("each is a constant impedance" in note for note in answer["notes"])


def test_ieee14_damped_swings_are_those_of_the_eigenvalues(tmp_path: Path) -> None:
    state = loaded_state("veragrid", make_exchange(tmp_path, "ieee14/ieee14.raw", "ieee14/ieee14.dyr"))
    answer = _run(state, load="load:2-1", t_end=8.0, from_hz=0.7, to_hz=3.0)
    rows = answer["tables"]["modes"]
    expected = _swings(state)
    assert rows
    # Swings that decay by a factor of e in two thirds of a second, among others close to them.
    for row in rows:
        pole = complex(row["real"], row["imag"])
        assert min(abs(pole - one) / abs(one) for one in expected) < 0.06
        assert row["damping_pct"] > 10.0


def test_refusals(tmp_path: Path, kundur: dict[str, Any]) -> None:
    state = loaded_state("veragrid", kundur)
    for match, options in (
        ("unknown load key 'load:9-9'", {"load": "load:9-9"}),
        ("from_hz 3 must be below to_hz 2", {"load": "load:7-2", "from_hz": 3.0, "to_hz": 2.0}),
        ("nothing swings", {"load": "load:7-2", "load_step_pct": 0.0}),
    ):
        with pytest.raises(ElementValidationError, match=match):
            _run(state, **options)
    state.keys.loads["load:7-2"].active = False
    try:
        with pytest.raises(ElementValidationError, match="load load:7-2 is out of service"):
            _run(state, load="load:7-2")
    finally:
        state.keys.loads["load:7-2"].active = True


def test_a_unit_without_a_machine_gives_its_power(kundur: dict[str, Any]) -> None:
    """It has nothing to swing with, so the modes are of the rest, and the answer says so."""
    document = kundur["document"]
    models = [one for one in document["devices"] if not one["key"].startswith("gen:3-1/")]
    answer = _run(loaded_state("veragrid", {"document": {**document, "devices": models}}), load="load:7-2")
    assert answer["tables"]["modes"]
    assert any("Without a dynamic model in this run" in note and "gen:3-1" in note for note in answer["notes"])


@pytest.mark.parametrize(
    ("name", "apart"), [("5bus/pjm5bus.xlsx", None), ("ieee14/ieee14_island.xlsx", "bus:14, bus:8")]
)
def test_the_swings_of_a_network_are_those_of_andes(
    tmp_path: Path, name: str, apart: str | None
) -> None:
    """One case has machines rated apart from their generators, the other a bus with a load
    and no supply and a unit that no branch joins to the rest."""
    import andes

    system = andes.load(andes.get_case(name), setup=True, no_output=True, default_config=True)
    system.PFlow.run()
    system.EIG.run()
    swings = [mode for mode in system.EIG.mu if 0.9 < mode.imag / (2 * np.pi) < 2.0]
    assert len(swings) == 3
    state = loaded_state("veragrid", make_exchange(tmp_path, name))
    answer = _run(state, load="load:3-1", load_step_pct=2.0, t_end=10.0)
    assert answer["converged"], answer["status"]
    rows = answer["tables"]["modes"]
    for mode in swings:
        nearest = min(rows, key=lambda row: abs(complex(row["real"], row["imag"]) - mode))
        found = complex(nearest["real"], nearest["imag"])
        assert abs(found - mode) < 0.05 * abs(mode), (mode, found)
    said = [note for note in answer["notes"] if note.startswith("Left out, with")]
    assert [note.rsplit(": ", 1)[1] for note in said] == ([f"{apart}."] if apart else [])


def test_machines_that_lose_synchronism_are_not_given_modes(kundur: dict[str, Any]) -> None:
    state = loaded_state("veragrid", kundur)
    answer = _run(state, load="load:8-1", load_step_pct=300.0, t_end=10.0)
    assert not answer["converged"]
    assert "lose synchronism" in answer["status"], answer["status"]
    assert not answer.get("tables", {}).get("modes")


def test_the_lag_of_the_solver_is_taken_out() -> None:
    """The trapezoidal rule turns a pole s into the pole z = (1 + s h/2) / (1 - s h/2)."""
    solved, real, hz = 0.01, -0.2, 4.0
    pole = complex(real, 2.0 * math.pi * hz)
    ratio = (1 + pole * solved / 2) / (1 - pole * solved / 2)
    times = np.arange(0.0, 9.0, 2 * solved)
    signal = (ratio ** np.round(times / solved)).real[:, None]
    (plain,) = find_modes(times, signal, 0.1, 5.0)
    assert plain["frequency_hz"] < 0.996 * hz
    (row,) = find_modes(times, signal, 0.1, 5.0, solved)
    assert row["frequency_hz"] == pytest.approx(hz, rel=1e-6)
    assert row["real"] == pytest.approx(real, rel=1e-4)
