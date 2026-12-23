"""The answer of ``network_matrix``, one shape for every engine that computes a matrix.

It is the shape of the Sienna runtime's answer (``NetworkMatrixResponse``): the axes name
buses, or arcs with the keys of the branches on them, a real matrix comes row by row and
an admittance matrix as its nonzero entries.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import CaseDocument, LineRecord, TransformerRecord, system_base

KINDS: tuple[str, ...] = ("ptdf", "lodf", "ybus")


def check_kind(kind: object) -> str:
    """``kind`` as given, or a refusal that lists what there is."""
    if kind not in KINDS:
        raise ElementValidationError(f"unknown network matrix {kind!r}; one of {', '.join(KINDS)}")
    return str(kind)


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
    numbers = {bus.key: bus.number for bus in document.buses}
    branches: list[LineRecord | TransformerRecord] = [*document.lines, *document.transformers]
    ends = {branch.key: (branch.from_bus, branch.to_bus) for branch in branches}
    buses = [{"bus": numbers[key], "key": key} for key in bus_keys]
    arcs = [{"from": ends[key][0], "to": ends[key][1], "keys": [key]} for key in branch_keys]
    rows: list[Any] = buses if kind == "ybus" else arcs
    cols: list[Any] = arcs if kind == "lodf" else buses
    data = np.asarray(matrix)
    if data.shape != (len(rows), len(cols)):
        raise ElementValidationError(
            f"the {kind} matrix is {data.shape} for {len(rows)} rows and {len(cols)} columns"
        )
    answer: dict[str, Any] = {
        "kind": kind,
        "n_rows": len(rows),
        "n_cols": len(cols),
        "complex": kind == "ybus",
        "base_mva": system_base(document),
        "rows": rows,
        "cols": cols,
        "ref_buses": None,
        "distributed_slack": False,
        "values": None,
        "entries": None,
    }
    if kind == "ybus":
        answer["entries"] = [
            {"row": int(i), "col": int(j), "re": float(data[i, j].real), "im": float(data[i, j].imag)}
            for i, j in zip(*np.nonzero(data), strict=True)
        ]
        answer["n_entries"] = len(answer["entries"])
        return answer
    if kind == "ptdf":
        answer["ref_buses"] = [bus.key for bus in document.buses if bus.type == "ref"]
    answer["values"] = [
        [float(value) if math.isfinite(value) else None for value in row] for row in data
    ]
    answer["n_entries"] = len(rows) * len(cols)
    return answer


__all__ = ["KINDS", "check_kind", "matrix_answer"]
