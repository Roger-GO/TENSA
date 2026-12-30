"""The reduction of a System whose states hold a constraint, against the pencil it comes from.

The finite eigenvalues of the pencil ``([[A, B], [C, D]], diag(I, 0))`` are those of the System
however its constraints are eliminated, and SciPy finds them with no reduction at all.
"""

from __future__ import annotations

import numpy as np
import pytest
from scipy.linalg import eigvals

from tensa.core.eig_reduction import reduce_constrained


def _sorted(values: np.ndarray) -> np.ndarray:
    return np.array(sorted(values, key=lambda z: (round(z.real, 5), round(z.imag, 5))))


def _of_the_pencil(a: np.ndarray, b: np.ndarray, c: np.ndarray, d: np.ndarray) -> np.ndarray:
    n = len(a)
    mass = np.zeros((n + len(c),) * 2)
    mass[:n, :n] = np.eye(n)
    top, bottom = eigvals(np.block([[a, b], [c, d]]), mass, homogeneous_eigvals=True)
    finite = np.abs(bottom) > 1e-5 * np.maximum(np.abs(top), 1e-12)
    return top[finite] / bottom[finite]


def _agree(a: np.ndarray, b: np.ndarray, c: np.ndarray, d: np.ndarray) -> np.ndarray:
    found = reduce_constrained(a, b, c, d)
    assert found is not None
    reduced, kept = found
    assert reduced.shape == (len(kept), len(kept))
    np.testing.assert_allclose(
        _sorted(np.linalg.eigvals(reduced)), _sorted(_of_the_pencil(a, b, c, d)), atol=1e-4
    )
    return kept


@pytest.mark.parametrize("seed", range(6))
def test_unknowns_the_constraints_determine_and_ones_they_do_not(seed: int) -> None:
    rng = np.random.default_rng(seed)
    a, b, c = rng.normal(size=(7, 7)), rng.normal(size=(7, 3)), rng.normal(size=(3, 7))
    assert len(_agree(a, b, c, rng.normal(size=(3, 3)))) == 7
    assert len(_agree(a, b, c, np.zeros((3, 3)))) == 4
    half = np.zeros((3, 3))
    half[0, :] = rng.normal(size=3)
    assert len(_agree(a, b, c, half)) == 5


def test_a_constraint_that_has_to_be_differentiated_twice() -> None:
    """x1' = x2, x2' = -x2 + z, 0 = x1 - x3: z is known from the second derivative of x1."""
    a = np.array([[0.0, 1.0, 0.0, 0.0], [0.0, -1.0, 0.0, 0.0], [0.0, 0.0, -2.0, 1.0], [0.5, 0.0, 0.0, -3.0]])
    b, c = np.array([[0.0], [1.0], [0.0], [0.0]]), np.array([[1.0, 0.0, -1.0, 0.0]])
    assert len(_agree(a, b, c, np.zeros((1, 1)))) == 2


def test_the_same_constraint_twice_counts_once() -> None:
    rng = np.random.default_rng(3)
    a, b, c = rng.normal(size=(5, 5)), rng.normal(size=(5, 1)), rng.normal(size=(1, 5))
    alone = reduce_constrained(a, b, c, np.zeros((1, 1)))
    twice = reduce_constrained(a, np.hstack([b, np.zeros((5, 1))]), np.vstack([c, c]), np.zeros((2, 2)))
    assert alone is not None and twice is not None
    np.testing.assert_allclose(alone[0], twice[0], atol=1e-9)


def test_an_unknown_nothing_holds_leaves_the_states_as_they_are() -> None:
    a = np.diag([-1.0, -2.0])
    found = reduce_constrained(a, np.ones((2, 1)), np.zeros((1, 2)), np.zeros((1, 1)))
    assert found is not None
    np.testing.assert_allclose(found[0], a)
