"""ANDES solves the equations of the case, without what its own models add to them.

By hand, for a source ``E`` behind an impedance ``jX`` and a load ``P`` at unity power factor,
the voltage at the load is the larger root of ``V^4 - E^2 V^2 + X^2 P^2 = 0``.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import pytest

from tensa.core.wrapper import Wrapper
from tensa.engines.case_doc import validate_case_document

pytestmark = pytest.mark.integration


def _by_hand(x: float, p: float) -> float:
    return math.sqrt((1.0 + math.sqrt(1.0 - 4.0 * (x * p) ** 2)) / 2.0)


def _solved(
    folder: Path, x: float, p: float, of_the_load: dict[str, float] | None = None, **line: Any
) -> tuple[Wrapper, float]:
    document = validate_case_document({
        "tensa_case": 1, "name": "short", "base_mva": 100.0, "freq_hz": 60.0,
        "buses": [
            {"key": "bus:1", "number": 1, "vn_kv": 110.0, "type": "ref"},
            {"key": "bus:2", "number": 2, "vn_kv": 110.0, "type": "pq"},
        ],
        "lines": [{"key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1", "r_pu": 0.0, "x_pu": x, **line}],
        "generators": [{"key": "gen:1-1", "bus": 1, "id": "1", "v_set_pu": 1.0}],
        "loads": [{"key": "load:2-1", "bus": 2, "id": "1", "p_mw": 100.0 * p, "q_mvar": 0.0,
                   "more": of_the_load or {}}],
    })  # fmt: skip
    wrapper = Wrapper(workspace=folder)
    wrapper.load_document(document)
    result = wrapper.run_pflow(tolerance=1e-10)
    assert result.converged
    key = next(idx for idx, key in result.keys["bus"].items() if key == "bus:2")
    return wrapper, next(v for idx, v in result.bus_voltages.items() if str(idx) == str(key))


def test_a_short_line_has_the_impedance_of_the_case(tmp_path: Path) -> None:
    """ANDES's ``Line`` adds 1e-8 pu to it, here a thousandth, which this load shows."""
    x, p = 1e-5, 2.0e4
    wrapper, v = _solved(tmp_path, x, p)
    assert v == pytest.approx(_by_hand(x, p), abs=1e-9)
    assert abs(_by_hand(x + 1e-8, p) - _by_hand(x, p)) > 1e-5
    # What the System was given is the number of the case.
    assert list(wrapper._require_loaded().Line.x.vin) == [x]  # noqa: SLF001


def test_a_line_of_no_impedance_joins_its_buses(tmp_path: Path) -> None:
    assert _solved(tmp_path, 0.0, 0.5)[1] == pytest.approx(1.0, abs=1e-7)


def test_a_load_takes_its_power_at_any_voltage(tmp_path: Path) -> None:
    x, p = 0.97, 0.5
    assert _by_hand(x, p) < 0.8
    assert _solved(tmp_path, x, p)[1] == pytest.approx(_by_hand(x, p), abs=1e-8)


def test_a_load_the_case_gives_a_range_is_an_impedance_outside_it(tmp_path: Path) -> None:
    """The load is then ``p / vmin**2`` of conductance, and the voltage that of a divider."""
    x, p = 0.97, 0.5
    _wrapper, v = _solved(tmp_path, x, p, {"vmin": 0.8})
    assert v == pytest.approx(1.0 / math.hypot(1.0, x * p / 0.8**2), abs=1e-8)
