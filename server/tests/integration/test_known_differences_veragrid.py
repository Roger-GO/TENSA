"""The evidence of the known differences between ANDES and VeraGrid, and what is left where neither
has a part: a unit behind a converter with the controls of a solar plant (``tests/_solar_unit.py``),
through a fault in both engines.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests._load_laws import FAULT, run
from tests._load_laws import furthest as apart
from tests._solar_unit import solar

pytestmark = pytest.mark.integration
pytest.importorskip("andes")
pytest.importorskip("VeraGridEngine")

#: The bus of the unit goes down to 0.79 and to 0.32 pu.
SHALLOW, DEEP = {**FAULT, "x_pu": 0.8}, {**FAULT, "x_pu": 0.1}
#: No low voltage logic, and a voltage measured without delay: neither difference has a part.
NO_LVPL, AT_ONCE = {"Lvplsw": 0}, {"Trv": 0.001}


def _apart(folder: Path, fault: dict[str, Any], *kinds: str, **given: dict[str, Any]) -> tuple[float, float]:
    """The largest difference of a voltage and of an angle between the engines."""
    case = solar(*kinds, **given)
    gaps = apart(*(run(engine, case, folder, "impedance", [fault]) for engine in ("andes", "veragrid")), [fault])
    return (
        max(gap for name, gap in gaps.items() if name.startswith("voltage")),
        max(gap for name, gap in gaps.items() if "angle" in name),
    )


def test_regca1_lvpl_lag(tmp_path: Path) -> None:
    """3.2e-3 pu and 3.4e-3 rad with the logic, 7.0e-4 pu and 1.9e-4 rad without."""
    control = {**AT_ONCE, "Vref0": 0.0}
    volts, angles = _apart(tmp_path, DEEP, "REGCA1", "REECB1", REGCA1={"Lvplsw": 1}, REECB1=control)
    without = _apart(tmp_path, DEEP, "REGCA1", "REECB1", REGCA1=NO_LVPL, REECB1=control)
    assert without[0] < 1e-3 and without[1] < 3e-4
    assert volts > 3 * without[0] and angles > 10 * without[1]
    assert volts < 5e-3 and angles < 5e-3


def test_reecb1_measured_voltage(tmp_path: Path) -> None:
    """1.7e-3 pu where the measured voltage is behind by 0.02 s, 1.2e-4 pu where it is not."""
    behind, at_once = (
        _apart(tmp_path, SHALLOW, "REGCA1", "REECB1", REGCA1=NO_LVPL, REECB1={"Trv": lag, "Vref0": 0.0})[0]
        for lag in (0.02, AT_ONCE["Trv"])
    )
    assert at_once < 2e-4
    assert 5 * at_once < behind < 3e-3


def test_a_converter_with_no_control_agrees(tmp_path: Path) -> None:
    """4.8e-5 pu."""
    volts, angles = _apart(tmp_path, SHALLOW, "REGCA1")
    assert volts < 1e-4 and angles < 1e-4


@pytest.mark.parametrize("kinds", [("REGCA1", "REECB1"), ("REGCA1", "REECB1", "REPCA1")], ids=["alone", "plant"])
def test_a_solar_plant_with_its_defaults_agrees(kinds: tuple[str, ...], tmp_path: Path) -> None:
    """VeraGrid runs the REECB1 as a REECA1 here: 2.0e-4 pu alone, 1.0e-3 pu with the plant control."""
    volts, angles = _apart(tmp_path, SHALLOW, *kinds, REGCA1=NO_LVPL, REECB1=AT_ONCE)
    assert volts < (3e-4 if len(kinds) == 2 else 1.5e-3) and angles < 5e-4


@pytest.mark.parametrize("reference", [0.0, 1.0], ids=["its own REECB1", "as a REECA1"])
def test_the_rates_of_a_solar_plant_are_the_same(reference: float, tmp_path: Path) -> None:
    """The limited rates act in both, 1.3e-4 and 2.5e-4 pu apart: without them the unit gives its
    current back at once."""
    rates = {"Iqrmax": 0.5, "Iqrmin": -0.5, "Rrpwr": 1.0}
    control = {**AT_ONCE, "Vref0": reference, "Kqv": 3.0}
    volts, _ = _apart(tmp_path, DEEP, "REGCA1", "REECB1", REGCA1={**NO_LVPL, **rates}, REECB1=control)
    assert volts < 5e-4
    case, free = (solar("REGCA1", "REECB1", REGCA1=own, REECB1=control) for own in (
        {**NO_LVPL, **rates}, {**NO_LVPL, "Iqrmax": 999.0, "Iqrmin": -999.0, "Rrpwr": 999.0},
    ))  # fmt: skip
    for engine in ("andes", "veragrid"):
        moved = apart(*(run(engine, one, tmp_path, "impedance", [DEEP]) for one in (case, free)), [DEEP])
        assert moved["voltage|bus:4"] > 5 * volts
