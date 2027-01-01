"""Reading a matrix the Julia side wrote to a file.

The Julia modules (``TensaSiennaDyn`` for a reduced state matrix,
``TensaSiennaNet`` for the network matrices) write a dense matrix as raw
``Float64`` in column-major order (Julia's own order, ``write(io, matrix)``,
no header) to a file under the session's scratch folder. This module reads
such a file back, so every unit that takes a matrix from Julia shares the one
reader. Nothing here starts Julia or imports an engine.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

from tensa.core.errors import AndesAppError, EigComputationError


def matrix_notes(kind: str, rows: Sequence[Mapping[str, Any]]) -> list[str]:
    """What the reader of a matrix of PowerNetworkMatrices has to know about its values.

    ``rows`` is the axis with its keys: a row for the circuits between two buses together."""
    notes: list[str] = []
    shared = ["|".join(row["keys"]) for row in rows if len(row.get("keys") or ()) > 1]
    if shared:
        means = {
            "ptdf": "its factor is of what they carry together",
            "lodf": "its factors are of what they carry together, and its column of losing them all",
            "incidence": "it has their two ends once",
        }.get(kind, "it stands for them together")
        listed = ", ".join(shared[:5]) + (f" and {len(shared) - 5} more" if len(shared) > 5 else "")
        notes.append(
            f"PowerNetworkMatrices has the circuits between two buses as one row: {means}. "
            f"Here: {listed}."
        )
    if kind == "ybus":
        notes.append("PowerNetworkMatrices keeps the admittances in single precision, seven figures.")
    return notes


def outage_factors(matrix: npt.NDArray[np.float64]) -> list[list[float | None]]:
    """The rows of an outage factor matrix, null where the outage splits the network.

    PowerNetworkMatrices writes 0 there, which reads as an outage that moves nothing. What
    an outage takes off a branch goes over another way round, so a column without a factor
    off the diagonal is one with no other way."""
    values: list[list[float | None]] = matrix.tolist()
    others = matrix.copy()
    np.fill_diagonal(others, 0.0)
    for column in np.flatnonzero(~others.any(axis=0)).tolist():
        for row in values:
            row[column] = None
    return values


def read_matrix(
    path: Path,
    rows: int,
    cols: int,
    *,
    what: str = "state matrix",
    error: type[AndesAppError] = EigComputationError,
) -> npt.NDArray[np.float64]:
    """The ``rows`` by ``cols`` matrix held by ``path`` as raw Float64,
    column-major.

    Raises ``error`` (by default :class:`EigComputationError`, the failure of
    the analysis that wrote the file) naming ``what`` when the file is missing,
    not a whole number of Float64 values, or holds another count than
    ``rows * cols``: the file and the answer that named it disagree, so a
    truncated or swapped file is a clear error and not a mis-shaped answer.
    """
    try:
        data = np.fromfile(path, dtype=np.float64)
    except (OSError, ValueError) as exc:
        raise error(f"the {what} file could not be read: {exc}") from exc
    expected = rows * cols
    if data.size != expected:
        raise error(f"the {what} file holds {data.size} values, expected {expected}")
    return data.reshape((rows, cols), order="F")
