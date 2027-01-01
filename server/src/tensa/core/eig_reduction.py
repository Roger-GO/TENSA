"""The state matrix of a System with a constraint between its states.

A block whose time constants are zero leaves an equation without its unknown. An IEEEST whose
filter is switched off with A1 = A2 = 0 reads ``0 = u - y`` and ``dy/dt = x``, and ``x`` is in no
algebraic equation: the algebraic Jacobian ``gy`` has a column of zeros and cannot be
eliminated. ANDES 2.0.0 (``EIG._regularize_dead_columns``) then writes a 1 on its diagonal, which
makes the equation ``0 = u - y + x``: a mode of its own near +1 1/s that is coupled to the
others, so its IEEE 14-bus case has its swing mode in the wrong place and a stable system can
come out unstable. For a row of zeros it drops the unknown, which is right only when the state
it then eliminates is the one the unknown drives.

What such a block means is had by differentiating the constraint. ``state_matrix`` writes the
System as ::

    dx/dt = A x + B z,    0 = C x + D z

with the few unknowns ``z`` whose row or column is empty, takes from the constraints the ``z``
they determine, differentiates the ones that hold states alone, and does so until every ``z`` is
known. What is left is the state matrix on the states the constraints leave free, with no
approximation. A System without such a row or column keeps ANDES's own reduction.

``gy`` holds something else that is not in the equations. ANDES adds 1e-8 (``diag_eps``) to the
diagonal of the outputs of its lead-lags and washouts, and of a few more unknowns, so that a row
whose own coefficient is zero can be solved with. A Newton iteration only takes a direction from
``gy`` and ends in the same place, but the state matrix is made of its numbers. A second-order
block writes its output as ``T2 y = ...``, so with T2 = 1e-4 the sum makes the gain of the block
1.0001, and with T2 = 1e-6 it is 1 % off. ``without_added_diagonal`` takes it off wherever the row
has a coefficient of its own.
"""

from __future__ import annotations

import logging
from importlib import import_module
from typing import Any

import numpy as np
from numpy.typing import NDArray

log = logging.getLogger(__name__)

Matrix = NDArray[np.float64]

#: What counts as zero beside the largest entry of a small matrix.
_RELATIVE_ZERO = 1e-9


def _rank(values: NDArray[np.float64], scale: float) -> int:
    return int(np.count_nonzero(values > _RELATIVE_ZERO * max(scale, 1.0)))


def reduce_constrained(
    a: Matrix, b: Matrix, c: Matrix, d: Matrix
) -> tuple[Matrix, NDArray[np.intp]] | None:
    """The state matrix of ``dx/dt = a x + b z, 0 = c x + d z`` and the states it is in.

    ``None`` where differentiating does not settle ``z``: the equations then have no single
    solution. An unknown that nothing holds and that drives a state is taken as unchanged."""
    a = a.copy()
    held = np.zeros((0, a.shape[0]))
    while True:
        u, s, vt = np.linalg.svd(d) if d.size else (np.eye(len(d)), np.zeros(0), np.eye(d.shape[1]))
        rank = _rank(s, float(np.abs(d).max(initial=0.0)))
        # The unknowns the constraints determine, put into the states' equations.
        turned = u.T @ c
        across = b @ vt.T
        a -= across[:, :rank] @ (turned[:rank] / s[:rank, None])
        b = across[:, rank:]
        # The constraints left hold states alone. The ones that say nothing new are done.
        c = turned[rank:]
        c = c[np.abs(c).max(axis=1, initial=0.0) > _RELATIVE_ZERO]
        if len(c):
            _, s, vt = np.linalg.svd(np.vstack([held, c]), full_matrices=False)
            news = _rank(s, float(s.max())) - len(held)
            if news < len(c):
                # Rows that follow from the others: keep as many independent ones.
                rest = c - (c @ np.linalg.pinv(held) @ held if len(held) else 0.0)
                _, s, vt = np.linalg.svd(rest, full_matrices=False)
                c = vt[: _rank(s, float(s.max(initial=0.0)))]
        if not len(c):
            break
        if len(held) + len(c) > a.shape[0]:
            return None
        held = np.vstack([held, c])
        if not b.shape[1]:
            # Nothing is left to keep the states on a constraint but the states themselves.
            follow = c @ a
            follow -= follow @ np.linalg.pinv(held) @ held
            if np.abs(follow).max() > _RELATIVE_ZERO * max(1.0, float(np.abs(a).max())):
                c, d = follow, np.zeros((len(follow), 0))
                continue
            break
        c, d = c @ a, c @ b

    # Each constraint takes one state out, the one with the largest part in it.
    free = np.ones(a.shape[0], dtype=bool)
    rows = held.copy()
    for k in range(len(rows)):
        pivot = int(np.argmax(np.where(free, np.abs(rows[k]), 0.0)))
        if abs(rows[k, pivot]) <= _RELATIVE_ZERO:
            return None
        free[pivot] = False
        rows[k] /= rows[k, pivot]
        for other in range(len(rows)):
            if other != k:
                rows[other] -= rows[other, pivot] * rows[k]
    kept = np.flatnonzero(free)
    back = np.zeros((a.shape[0], len(kept)))
    back[kept, np.arange(len(kept))] = 1.0
    for row in rows:
        out = int(np.flatnonzero(~free)[np.argmax(np.abs(row[~free]))])
        back[out] = -row[kept]
    return a[kept] @ back, kept


def _empty_rows_and_columns(gy: Any, tolerance: float) -> NDArray[np.intp]:
    size = gy.size[0]
    rows, columns = np.zeros(size), np.zeros(size)
    values = np.square(np.asarray(gy.V, dtype=float).ravel())
    np.add.at(rows, np.asarray(gy.I, dtype=int).ravel(), values)
    np.add.at(columns, np.asarray(gy.J, dtype=int).ravel(), values)
    return np.flatnonzero((np.sqrt(rows) < tolerance) | (np.sqrt(columns) < tolerance))


def without_added_diagonal(system: Any) -> Any:
    """A copy of the System's ``gy`` without what ANDES added to its diagonal.

    What was added is read from the models' generated code (the constant entries of ``gy`` that
    ``calls.need_diag_eps`` names). A diagonal that holds nothing else keeps it."""
    spmatrix: Any = import_module("kvxopt").spmatrix
    gy = system.dae.gy
    added = np.zeros(gy.size[0])
    for model in system.models.values():
        calls = model.calls
        if not model.n or not calls.need_diag_eps:
            continue
        rows, columns = list(model.cache.algebs_and_ext), list(model.cache.all_vars)
        constants = zip(calls.ijac["gyc"], calls.jjac["gyc"], calls.vjac["gyc"], strict=True)
        for row, column, value in constants:
            name = rows[row]
            if name == columns[column] and name in calls.need_diag_eps:
                np.add.at(added, np.asarray(model.cache.all_vars[name].a, dtype=int), float(value))
    where = np.flatnonzero(added)
    own = np.array([gy[int(i), int(i)] for i in where]) - added[where]
    taken = [(int(i), float(added[i])) for i, left in zip(where, own, strict=True) if left != 0.0]
    if not taken:
        return +gy
    diagonal = [i for i, _ in taken]
    return gy - spmatrix([value for _, value in taken], diagonal, diagonal, gy.size)


def use_exact_reduction(eig: Any) -> None:
    """Have ``eig`` (a System's ``EIG`` routine) find its state matrix as above."""

    def calc_as(dense: bool = True) -> Any:
        dae = eig.system.dae
        with_added = dae.gy
        dae.gy = without_added_diagonal(eig.system)
        try:
            return state_matrix(dense)
        finally:
            dae.gy = with_added

    own = type(eig).calc_As

    def state_matrix(dense: bool) -> Any:
        kvxopt: Any = import_module("kvxopt")
        matrix, spmatrix = kvxopt.matrix, kvxopt.spmatrix
        dae = eig.system.dae
        eig.find_zero_states()
        eig.x_name = np.array(dae.x_name)
        eig.x_tex_name = np.array(dae.x_tex_name)
        fx, fy, gx, gy, tf = dae.fx, dae.fy, dae.gx, dae.gy, dae.Tf
        if len(eig.zstate_idx):
            fx, fy, gx, gy, tf = eig._fold_zstates(fx, fy, gx, gy, tf)  # noqa: SLF001
        empty = _empty_rows_and_columns(gy, float(eig.config.gy_tol))
        if not len(empty):
            return own(eig, dense)
        # With a 1 on the diagonal of each, gy can be solved with, and what that 1 adds to its
        # equation is taken off again as the unknown z.
        filled = spmatrix(gy.V, gy.I, gy.J, gy.size)
        for j in empty:
            filled[int(j), int(j)] = 1.0
        right = matrix(0.0, (gy.size[0], fx.size[1] + len(empty)))
        right[:, : fx.size[1]] = matrix(gx)
        for k, j in enumerate(empty):
            right[int(j), fx.size[1] + k] = 1.0
        eig.solver.linsolve(filled, right)
        solved = np.array(right)
        states, unknowns = solved[:, : fx.size[1]], solved[:, fx.size[1] :]
        through = np.array(matrix(fy))
        per_t = 1.0 / np.asarray(tf, dtype=float)[:, None]
        found = reduce_constrained(
            per_t * (np.array(matrix(fx)) - through @ states),
            per_t * (through @ unknowns),
            -states[empty],
            unknowns[empty] - np.eye(len(empty)),
        )
        if found is None or not np.isfinite(found[0]).all():
            log.warning(
                "the eigenvalues are ANDES's own: a constraint between states could not be reduced"
            )
            return own(eig, dense)
        reduced, kept = found
        eig.x_name, eig.x_tex_name = eig.x_name[kept], eig.x_tex_name[kept]
        eig.As = kvxopt.matrix(reduced) if dense else kvxopt.sparse(kvxopt.matrix(reduced))
        return eig.As

    eig.calc_As = calc_as
