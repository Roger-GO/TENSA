"""A matrix whose non-zero entries moved gets a symbolic factorisation of its own.

ANDES's KLU solver keeps the symbolic factorisation of the first matrix it solves and
reuses it for the ones after. It counts on ``klu.numeric`` to raise ``ValueError`` when
the entries of a later one lie elsewhere. KVXOPT does not: it reads past the end of the old
factorisation, a segmentation fault that takes the worker, and the session, with it. The
matrix ANDES builds leaves its zeros out, so an entry that is zero at the starting point
and not after it is enough. An induction motor that starts from standstill has one, and so
has a generator that changes from PV to PQ.

``factorise_new_patterns`` has the solver compare the two patterns first, which costs a
small part of the numeric factorisation that follows. A matrix with the same pattern is
solved as before, digit for digit.
"""

from __future__ import annotations

from typing import Any

import numpy as np


def _pattern(matrix: Any) -> tuple[Any, Any]:
    """Where the entries of a sparse matrix are: its column pointers and its rows."""
    columns, rows, _ = matrix.CCS
    return np.array(columns), np.array(rows)


def _same(a: tuple[Any, Any], b: tuple[Any, Any] | None) -> bool:
    return b is not None and all(np.array_equal(x, y) for x, y in zip(a, b, strict=True))


def factorise_new_patterns() -> None:
    """Make ANDES's KLU solver compare patterns, for this process. Once is enough."""
    from andes.linsolvers.suitesparse import KLUSolver

    if getattr(KLUSolver, "_tensa_compares_patterns", False):
        return
    solve = KLUSolver.solve

    def solve_with_pattern(self: Any, A: Any, b: Any) -> Any:  # noqa: N803 - ANDES's names
        pattern = _pattern(A)
        if not _same(pattern, getattr(self, "_tensa_pattern", None)):
            self.factorize = True
            self._tensa_pattern = pattern
        return solve(self, A, b)

    KLUSolver.solve = solve_with_pattern
    KLUSolver._tensa_compares_patterns = True  # noqa: SLF001 - marks the class as done


__all__ = ["factorise_new_patterns"]
