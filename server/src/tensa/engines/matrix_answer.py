"""The network matrices, the engines that have each, and one shape for their answers.

The shape is that of the Sienna runtime's answer (``NetworkMatrixResponse``): the axes name
buses, or arcs with the keys of the branches on them, a real matrix comes row by row and a
complex one as its nonzero entries. Everything is per unit on ``base_mva``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import CaseDocument, LineRecord, TransformerRecord, system_base


@dataclass(frozen=True)
class MatrixKind:
    """One matrix: what its two axes are, and the engines whose package makes it."""

    text: str
    rows: str
    cols: str
    engines: tuple[str, ...]
    complex: bool = False


_ALL = ("sienna", "pandapower", "veragrid")
_TWO = ("pandapower", "veragrid")

KINDS: dict[str, MatrixKind] = {
    "ptdf": MatrixKind(
        "the flow on each branch for power put in at each bus and taken out at the reference",
        "branch", "bus", _ALL),
    "lodf": MatrixKind(
        "the share of the flow of the branch lost (column) that each branch takes over",
        "branch", "branch", _ALL),
    "otdf": MatrixKind(
        "the PTDF as it is with one branch, named in outage, out of service",
        "branch", "bus", ("pandapower",)),
    "ybus": MatrixKind(
        "bus admittances: the current put in at each bus for the voltages",
        "bus", "bus", _ALL, complex=True),
    "yf": MatrixKind(
        "the current into each branch at its from end for the voltages",
        "branch", "bus", _TWO, complex=True),
    "yt": MatrixKind(
        "the current into each branch at its to end for the voltages",
        "branch", "bus", _TWO, complex=True),
    "incidence": MatrixKind(
        "1 at the from bus of each branch and -1 at its to bus",
        "branch", "bus", _ALL),
    "bbus": MatrixKind(
        "the DC power flow's matrix, from angles to power at the buses (ABA, reference included)",
        "bus", "bus", _TWO),
    "bf": MatrixKind(
        "from the angles of the buses to the DC flow of each branch (BA, transposed)",
        "branch", "bus", _TWO),
    "adjacency": MatrixKind(
        "how many branches in service join two buses, and on the diagonal how many end at one",
        "bus", "bus", ("veragrid",)),
}

#: The most values one answer holds. As JSON this many take about 200 MB.
MAX_VALUES = 10_000_000


#: Why there are no factors: they are for one place where the power is taken out.
SEVERAL_REFERENCES = (
    "a connected part of the network has more than one reference bus, and the factors of a "
    "transfer or an outage are for one"
)


def kinds_of(engine: str) -> tuple[str, ...]:
    """The matrices ``engine`` makes."""
    return tuple(name for name, kind in KINDS.items() if engine in kind.engines)


def check_kind(kind: object, engine: str) -> str:
    """``kind`` as given, or a refusal that says who has it or what there is."""
    if not isinstance(kind, str) or kind not in KINDS:
        raise ElementValidationError(f"unknown network matrix {kind!r}; one of {', '.join(KINDS)}")
    if engine not in KINDS[kind].engines:
        raise ElementValidationError(
            f"{engine} has no {kind} matrix ({' and '.join(KINDS[kind].engines)} does); "
            f"it has {', '.join(kinds_of(engine))}"
        )
    return kind


def check_outage(document: CaseDocument, kind: str, outage: object) -> str | None:
    """The branch an OTDF is for: one in service, and none for any other matrix."""
    if kind != "otdf":
        if outage is not None:
            raise ElementValidationError(f"outage is for the otdf matrix alone, not for {kind}")
        return None
    if outage is None:
        raise ElementValidationError("the otdf matrix needs outage, the branch out of service")
    branches: list[LineRecord | TransformerRecord] = [*document.lines, *document.transformers]
    for branch in branches:
        if branch.key == outage:
            if not branch.in_service:
                raise ElementValidationError(f"{outage} is out of service already")
            return branch.key
    raise ElementValidationError(f"the case has no branch {outage!r}")


def check_size(document: CaseDocument, kind: str) -> None:
    """Refuse, before it is made, a matrix with more values than one answer holds."""
    count = {
        "bus": len(document.buses),
        "branch": len(document.lines) + len(document.transformers),
    }
    n_rows, n_cols = count[KINDS[kind].rows], count[KINDS[kind].cols]
    if n_rows * n_cols > MAX_VALUES:
        raise ElementValidationError(
            f"the {kind} matrix of this case has {n_rows} rows and {n_cols} columns, more than "
            f"the {MAX_VALUES} values one answer holds"
        )


def without_another_way(factors: Any, from_at: Any, to_at: Any) -> Any:
    """Whether each branch is the only way between its ends, by the PTDF of the network.

    Then the whole of a transfer between the two flows on it, and its outage has no factors.
    """
    row = np.arange(len(from_at))
    return np.abs(1.0 - (factors[row, from_at] - factors[row, to_at])) < 1e-8


def matrix_answer(
    document: CaseDocument,
    kind: str,
    matrix: Any,
    *,
    bus_keys: list[str],
    branch_keys: list[str],
) -> dict[str, Any]:
    """The answer for ``matrix``, whose rows and columns are in the order of the keys.

    A factor that has no value (the outage of a branch that nothing else carries the flow
    of) is null.
    """
    from scipy import sparse  # type: ignore[import-untyped]

    what = KINDS[kind]
    numbers = {bus.key: bus.number for bus in document.buses}
    branches: list[LineRecord | TransformerRecord] = [*document.lines, *document.transformers]
    ends = {branch.key: (branch.from_bus, branch.to_bus) for branch in branches}
    axes: dict[str, list[Any]] = {
        "bus": [{"bus": numbers[key], "key": key} for key in bus_keys],
        "branch": [
            {"from": ends[key][0], "to": ends[key][1], "keys": [key]} for key in branch_keys
        ],
    }
    rows, cols = axes[what.rows], axes[what.cols]
    if matrix.shape != (len(rows), len(cols)):
        raise ElementValidationError(
            f"the {kind} matrix is {matrix.shape} for {len(rows)} rows and {len(cols)} columns"
        )
    answer: dict[str, Any] = {
        "kind": kind,
        "n_rows": len(rows),
        "n_cols": len(cols),
        "complex": what.complex,
        "base_mva": system_base(document),
        "rows": rows,
        "cols": cols,
        "ref_buses": None,
        "distributed_slack": False,
        "values": None,
        "entries": None,
    }
    if what.complex:
        found = sparse.csr_matrix(matrix)
        found.sum_duplicates()
        found.eliminate_zeros()
        found = found.tocoo()
        answer["entries"] = [
            {"row": i, "col": j, "re": value.real, "im": value.imag}
            for i, j, value in zip(
                found.row.tolist(), found.col.tolist(), found.data.tolist(), strict=True
            )
        ]
        answer["n_entries"] = len(answer["entries"])
        return answer
    if kind in ("ptdf", "otdf"):
        answer["ref_buses"] = [bus.key for bus in document.buses if bus.type == "ref"]
    data = matrix.toarray() if sparse.issparse(matrix) else np.asarray(matrix)
    data = data.astype(float)
    values: list[list[float | None]] = data.tolist()
    for i, j in np.argwhere(~np.isfinite(data)).tolist():
        values[i][j] = None
    answer["values"] = values
    answer["n_entries"] = len(rows) * len(cols)
    return answer


__all__ = [
    "KINDS",
    "MAX_VALUES",
    "SEVERAL_REFERENCES",
    "MatrixKind",
    "check_kind",
    "check_outage",
    "check_size",
    "kinds_of",
    "matrix_answer",
    "without_another_way",
]
