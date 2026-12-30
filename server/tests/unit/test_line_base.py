"""The lines of a file that is not on 100 MVA keep the impedance the file gives them."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from tensa.core.wrapper import Wrapper

pytestmark = pytest.mark.integration  # reads cases into a real ANDES System

_RAW = Path(__file__).parents[1] / "published" / "cases" / "kundur13_1.raw"
_M = """function mpc = two
mpc.version = '2';
mpc.baseMVA = 50;
mpc.bus = [
1 3 0 0 0 0 1 1.0 0 100 1 1.1 0.9;
2 1 25 10 0 0 1 1.0 0 100 1 1.1 0.9;
3 1 5 0 0 0 1 1.0 0 20 1 1.1 0.9;
];
mpc.gen = [
1 25 0 100 -100 1.0 50 1 100 0;
];
mpc.branch = [
1 2 0.01 0.1 0.02 0 0 0 0 0 1 -360 360;
2 3 0.0 0.2 0.0 0 0 0 0.98 0 1 -360 360;
];
"""


def _system_reactances(wrapper: Wrapper) -> dict[tuple[int, int], float]:
    wrapper._ensure_setup()
    line = wrapper._ss.Line
    return {
        (int(a), int(b)): float(x)
        for a, b, x in zip(line.bus1.v, line.bus2.v, line.x.v, strict=True)
    }


def test_a_raw_file_on_another_base(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    wrapper = Wrapper(workspace=tmp_path, session_id="base")
    case = tmp_path / _RAW.name
    case.write_bytes(_RAW.read_bytes())
    with caplog.at_level(logging.WARNING, logger="tensa.notice"):
        wrapper.load_case(case)
    assert "2220 MVA" in caplog.text
    wrapper._ensure_setup()
    assert sorted(wrapper._ss.Line.x.v) == pytest.approx([0.15, 0.5, 0.93])
    assert wrapper.run_pflow().converged


def test_a_matpower_file_on_another_base(tmp_path: Path) -> None:
    case = tmp_path / "two.m"
    case.write_text(_M, encoding="utf-8")
    wrapper = Wrapper(workspace=tmp_path, session_id="base")
    wrapper.load_case(case)
    assert _system_reactances(wrapper) == pytest.approx({(1, 2): 0.1, (2, 3): 0.2})


def test_a_file_on_100_mva_is_left_alone(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    case = tmp_path / "two.m"
    case.write_text(_M.replace("baseMVA = 50", "baseMVA = 100"), encoding="utf-8")
    wrapper = Wrapper(workspace=tmp_path, session_id="base")
    with caplog.at_level(logging.WARNING, logger="tensa.notice"):
        wrapper.load_case(case)
    assert "base of" not in caplog.text
    assert _system_reactances(wrapper) == pytest.approx({(1, 2): 0.1, (2, 3): 0.2})


def test_the_shunts_of_a_matpower_file_on_another_base(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """ANDES's reader leaves them on 100 MVA: at bus 2 there were twice the 3 MW and 5 MVAr."""
    case = tmp_path / "two.m"
    case.write_text(_M.replace("2 1 25 10 0 0 1", "2 1 25 10 3 5 1"), encoding="utf-8")
    wrapper = Wrapper(workspace=tmp_path, session_id="base")
    with caplog.at_level(logging.WARNING, logger="tensa.notice"):
        wrapper.load_case(case)
    assert "1 of them the base of the file" in caplog.text
    wrapper._ensure_setup()
    shunt = wrapper._ss.Shunt
    assert (float(shunt.g.v[0]), float(shunt.b.v[0])) == pytest.approx((3 / 50, 5 / 50))
