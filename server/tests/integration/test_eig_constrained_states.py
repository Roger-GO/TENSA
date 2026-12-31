"""The eigenvalues of a case whose stabiliser has its filter switched off, through the wrapper.

ANDES's IEEE 14-bus case gives its IEEEST A1 to A4 as zero. The modes are held to what the same
case gives as the two lags shrink to nothing, which ANDES's own reduction handles, and to the
pencil of the System's Jacobians, which needs no reduction (``core/eig_reduction.py``).
"""

from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np
import pytest
from scipy.linalg import eigvals

from tensa.core.wrapper import Wrapper


@pytest.fixture()
def wrapper(tmp_path: Path) -> Wrapper:
    andes = pytest.importorskip("andes")
    for name in ("ieee14.raw", "ieee14.dyr"):
        shutil.copy2(Path(andes.__file__).parent / "cases" / "ieee14" / name, tmp_path / name)
    wrapper = Wrapper()
    wrapper.load_case(tmp_path / "ieee14.raw", addfiles=[tmp_path / "ieee14.dyr"])
    return wrapper


def _modes(result: object) -> np.ndarray:
    return np.array([complex(z.real, z.imag) for z in result.eigenvalues])  # type: ignore[attr-defined]


def _farthest(these: np.ndarray, others: np.ndarray) -> float:
    return max(float(np.abs(others - z).min() / max(1.0, abs(z))) for z in these)


def test_a_filter_switched_off_with_zeros_is_the_limit_of_a_short_one(wrapper: Wrapper) -> None:
    wrapper.run_pflow()
    result = wrapper.run_eig()
    modes = _modes(result)

    ss = wrapper._ss  # noqa: SLF001
    n, m = ss.dae.n, ss.dae.m
    from kvxopt import matrix

    whole = np.block(
        [
            [np.array(matrix(ss.dae.fx)), np.array(matrix(ss.dae.fy))],
            [np.array(matrix(ss.dae.gx)), np.array(matrix(ss.dae.gy))],
        ]
    )
    mass = np.zeros((n + m, n + m))
    mass[range(n), range(n)] = ss.dae.Tf
    top, bottom = eigvals(whole, mass, homogeneous_eigvals=True)
    finite = np.abs(bottom) > 1e-7 * np.abs(top)
    of_the_pencil = (top[finite] / bottom[finite])[np.abs(top[finite] / bottom[finite]) < 1e4]
    assert len(of_the_pencil) == len(modes)
    assert _farthest(modes, of_the_pencil) < 1e-5 and _farthest(of_the_pencil, modes) < 1e-5

    swing = modes[np.abs(modes - (-1.3964 + 6.4541j)).argmin()]
    assert swing == pytest.approx(-1.3964 + 6.4541j, abs=1e-3)

    # The states the modes are read in keep their names.
    assert "omega GENROU 1" in result.state_names
    names = [row["state_name"] for row in wrapper.eig_participation(0)["participation"]]
    assert names == result.state_names

    wrapper.reload_case()
    for param in ("A1", "A3"):
        getattr(wrapper._ss.IEEEST, param).v[0] = 1e-5  # noqa: SLF001
    wrapper.run_pflow()
    short = _modes(wrapper.run_eig())
    slow = short[np.abs(short) < 1e3]
    assert len(slow) == len(modes) and _farthest(modes, slow) < 1e-4


def test_a_filter_gives_the_same_modes_in_either_place_of_a_stabiliser(wrapper: Wrapper) -> None:
    """The two filters of an IEEEST stand one after the other, so which of them holds a filter is
    the same to the system. ANDES writes the second one's output times its A4, with 1e-8 added on
    the diagonal of the Jacobian: left in the state matrix that is 1 % of its gain at A4 = 1e-6."""
    found = {}
    for place in (("A1", "A2"), ("A3", "A4")):
        wrapper.reload_case()
        for param, value in zip(place, (1e-2, 1e-6), strict=True):
            getattr(wrapper._ss.IEEEST, param).v[0] = value  # noqa: SLF001
        wrapper.run_pflow()
        modes = _modes(wrapper.run_eig())
        found[place] = modes[np.abs(modes) < 60.0]
    first, second = found.values()
    assert len(first) == len(second) > 40
    assert _farthest(first, second) < 1e-6 and _farthest(second, first) < 1e-6
