"""VeraGrid's electromagnetic modes against formulas and against the network's own matrices."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from scipy.optimize import linear_sum_assignment

from tensa.core.errors import ElementValidationError
from tests._awkward import AWKWARD
from tests._emt_cases import (
    SEQUENCE,
    answer,
    awkward,
    bus,
    exchange,
    line,
    load,
    network_modes,
    phasors,
    shunt,
    transformer,
    unit,
    varied,
)
from tests._engines import need
from tests._exchange import andes_power_flow, make_exchange

need("veragrid")

_OMEGA = 2.0 * math.pi * 60.0


def _modes(result: dict[str, Any]) -> np.ndarray:
    return np.array([complex(row["real"], row["imag"]) for row in result["tables"]["modes"]])


def _ringing(r: float, x: float, b: float, g: float = 0.0) -> tuple[complex, complex]:
    """The modes of ``r`` and ``x`` in series that feed ``b`` and ``g`` in parallel:
    ``s^2 + (R/L + G/C) s + (1 + R G) / (L C) = 0``."""
    inductance, capacitance = x / _OMEGA, b / _OMEGA
    middle = (r / inductance + g / capacitance) / 2.0
    root = complex((1.0 + r * g) / (inductance * capacitance) - middle**2) ** 0.5
    return -middle + 1j * root, -middle - 1j * root


def _assert_same(found: np.ndarray, expected: Any, rel: float) -> None:
    """The same modes, each as often, paired so that the whole distance is least."""
    wanted = np.asarray(expected, dtype=complex)
    assert len(found) == len(wanted)
    apart = np.abs(found[:, None] - wanted[None, :])
    rows, columns = linear_sum_assignment(apart)
    worst = np.max(apart[rows, columns] / np.maximum(np.abs(wanted[columns]), 1.0))
    assert worst < rel, worst


def test_a_capacitor_behind_a_line_rings_at_its_resonance(tmp_path: Path) -> None:
    """Two axes with the line's own impedance, one with its zero-sequence one."""
    case = exchange(
        tmp_path,
        buses=[bus(1, 100.0, "ref"), bus(2, 100.0)],
        lines=[line(1, 2, 0.02, 0.1)],
        generators=[unit(1, "1", 0.0, 0.004, 0.2)],
        shunts=[shunt(2, "1", 0.0, 50.0)],
    )
    result = answer(case, "emt_eig")
    assert result["converged"], result["status"]
    plain = _ringing(0.024, 0.3, 0.5)
    zero = _ringing(0.004 + 3.0 * 0.02, 0.5 * 0.2 + 3.0 * 0.1, 0.5)
    _assert_same(_modes(result), [*plain, *plain, *zero, 0.0], 1e-8)
    row = next(m for m in result["tables"]["modes"]
               if m["imag"] == pytest.approx(plain[0].imag, rel=1e-6))
    assert row["frequency_hz"] == pytest.approx(plain[0].imag / (2.0 * math.pi), rel=1e-6)
    assert row["damping_pct"] == pytest.approx(
        -100.0 * plain[0].real / abs(plain[0]), rel=1e-6
    )
    assert result["summary"]["unstable"] == 0
    assert result["summary"]["states"] >= len(_modes(result))


@pytest.mark.parametrize("power", [40.0, -40.0])
def test_a_load_damps_the_resonance_and_one_that_feeds_power_leaves_it(
    tmp_path: Path, power: float
) -> None:
    case = exchange(
        tmp_path,
        buses=[bus(1, 100.0, "ref"), bus(2, 100.0)],
        lines=[line(1, 2, 0.02, 0.1)],
        generators=[unit(1, "1", 0.0, 0.0, 0.2)],
        loads=[load(2, "1", power, 0.0)],
        shunts=[shunt(2, "1", 0.0, 50.0)],
    )
    result = answer(case, "emt_eig")
    # v = 1 - z conj(s / v) for the source at 1 pu and what bus 2 draws in all.
    v = 1.0 + 0.0j
    for _ in range(200):
        v = 1.0 - complex(0.02, 0.1) * (np.conj(power / 100.0 / v) + 0.5j * v)
    g = max(power, 0.0) / 100.0 / abs(v) ** 2
    plain, zero = _ringing(0.02, 0.3, 0.5, g), _ringing(0.06, 0.4, 0.5, g)
    angles = [0.0] if power > 0.0 else [0.0, 0.0]
    _assert_same(_modes(result), [*plain, *plain, *zero, *angles], 1e-7)
    assert result["summary"]["unstable"] == 0


def test_a_delta_gives_the_far_side_its_own_path_to_ground(tmp_path: Path) -> None:
    """The zero sequence of bus 2 sees the transformer alone, and the machine's own is cut off
    by the delta: its current has no capacitance to ring with and no path to flow in."""
    case = exchange(
        tmp_path,
        buses=[bus(1, 20.0, "ref"), bus(2, 100.0)],
        transformers=[transformer(1, 2, 20.0, 100.0, 0.01, 0.08)],
        generators=[unit(1, "1", 0.0, 0.0, 0.2)],
        shunts=[shunt(2, "1", 0.0, 50.0)],
    )
    result = answer(case, "emt_eig", transformer_connection="Dyn", transformer_x0_x1=0.5)
    plain, zero = _ringing(0.0125, 0.3, 0.5), _ringing(0.00625, 0.05, 0.5)
    _assert_same(_modes(result), [*plain, *plain, *zero, 0.0], 1e-8)


@pytest.mark.parametrize("connection", ["YNyn", "Dyn", "YNd", "Yy"])
def test_a_case_with_one_of_everything_has_the_modes_of_its_matrices(
    tmp_path: Path, connection: str
) -> None:
    case = varied(tmp_path)
    options = {**SEQUENCE, "transformer_connection": connection}
    result = answer(case, "emt_eig", **options)
    assert result["converged"], result["status"]
    volts = {number: abs(v) for number, v in phasors(case).items()}
    _assert_same(_modes(result), network_modes(case["document"], volts, options), 1e-5)


def test_ieee14_has_the_modes_of_its_matrices(tmp_path: Path) -> None:
    case = make_exchange(tmp_path / "case", "ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    result = answer(case, "emt_eig")
    assert result["converged"], result["status"]
    solved = andes_power_flow(tmp_path, "ieee14/ieee14.raw")["bus"]
    volts = {int(key.split(":")[1]): v for key, (v, _angle) in solved.items()}
    expected = network_modes(case["document"], volts, SEQUENCE)
    _assert_same(_modes(result), expected, 1e-5)
    assert result["summary"]["unstable"] == 0
    assert any("a mode at zero: 5 in this case" in note for note in result["notes"])


@pytest.mark.parametrize("name", sorted(AWKWARD))
def test_an_awkward_system_has_the_modes_of_its_matrices(tmp_path: Path, name: str) -> None:
    """At the voltages of ANDES's power flow, whatever its buses are called or numbered."""
    case, solved = awkward(tmp_path, name)
    result = answer(case, "emt_eig")
    volts = {number: abs(v) for number, v in solved.items()}
    _assert_same(_modes(result), network_modes(case["document"], volts, SEQUENCE), 1e-5)


def test_a_line_between_two_nominal_voltages_stays_a_line(tmp_path: Path) -> None:
    """VeraGrid holds it as a transformer; the delta asked for transformers is not on it."""
    case = exchange(
        tmp_path,
        buses=[bus(1, 100.0, "ref"), bus(2, 110.0)],
        lines=[line(1, 2, 0.02, 0.1)],
        generators=[unit(1, "1", 0.0, 0.004, 0.2)],
        shunts=[shunt(2, "1", 0.0, 50.0)],
    )
    result = answer(case, "emt_eig", transformer_connection="Dyn")
    plain, zero = _ringing(0.024, 0.3, 0.5), _ringing(0.064, 0.4, 0.5)
    _assert_same(_modes(result), [*plain, *plain, *zero, 0.0], 1e-8)
    assert not any("connected Dyn" in note for note in result["notes"])


def test_a_machine_with_two_reactances_is_refused(tmp_path: Path) -> None:
    case = exchange(
        tmp_path, buses=[bus(1, 100.0, "ref")], generators=[unit(1, "1", 0.0, 0.0, 0.2)]
    )
    with pytest.raises(ElementValidationError, match="machine_x2_x1 must be 1"):
        answer(case, "emt_eig", machine_x2_x1=1.3)
