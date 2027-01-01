"""A fault with no impedance at all, which ANDES would divide by."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from tensa.core.disturbance import BOLTED_FAULT_PU, FaultSpec
from tensa.core.wrapper import Wrapper

pytestmark = pytest.mark.integration  # reads a case into a real ANDES System

_CASES = Path(__file__).parents[1] / "published" / "cases"


def _run(reactance: float) -> tuple[np.ndarray, np.ndarray]:
    """The angle between two machines and the lowest voltage of the faulted bus."""
    wrapper = Wrapper(workspace=_CASES, session_id="bolted")
    wrapper.load_case(_CASES / "wscc9_classical.raw", addfiles=[_CASES / "wscc9_damped.dyr"])
    wrapper.add_disturbance(FaultSpec(bus_idx=7, tf=0.1, tc=0.15, rf=0.0, xf=reactance))
    wrapper.run_pflow()
    result = wrapper.run_tds(tf=1.0)
    assert result.converged
    ss = wrapper._ss
    delta, voltage = ss.dae.ts.x[:, ss.GENCLS.delta.a], ss.dae.ts.y[:, ss.Bus.v.a]
    return delta[:, 1] - delta[:, 0], voltage[:, list(ss.Bus.idx.v).index(7)]


def test_a_bolted_fault_runs_and_is_the_limit_of_a_small_impedance() -> None:
    angle, voltage = _run(0.0)
    assert np.isfinite(angle).all()
    assert 0.0 <= voltage.min() < 100 * BOLTED_FAULT_PU
    near, _voltage = _run(1e-6)
    assert np.ptp(angle) > 0.5
    assert np.ptp(angle) == pytest.approx(np.ptp(near), rel=1e-3)
