"""Single-element contingency analysis with VeraGrid's Newton or DC power flow."""

from __future__ import annotations

from typing import Any

import numpy as np

from tensa.engines.case_doc import CaseDocument
from tensa.engines.outage_series import dc_outages, read_outages
from tensa.engines.routines import Answer
from tensa.engines.veragrid.outages import CUT_OFF, Outages


def _unsolved_row(key: str) -> dict[str, Any]:
    return {
        "key": key,
        "solved": False,
        "max_loading_pct": None,
        "max_loading_key": None,
        "v_min_pu": None,
        "v_min_key": None,
        "v_max_pu": None,
        "v_max_key": None,
        "violations": 0,
    }


class _Limits:
    """What counts as a violation: one loading limit, and each bus's own voltage limits with
    those of the request where the case has none."""

    def __init__(self, network: Outages, document: CaseDocument, options: dict[str, Any]) -> None:
        self.branch_keys = network.branch_keys
        self.bus_keys = network.flow.bus_keys
        self.loading = float(options["loading_limit_pct"])
        records = {bus.key: bus for bus in document.buses}
        self.low, self.high = (
            [
                options[name] if (own := getattr(records[key], name)) is None else own
                for key in self.bus_keys
            ]
            for name in ("v_min_pu", "v_max_pu")
        )

    def read(
        self, outage: str, loadings: Any, voltages: list[float | None] | None
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """The row of one solved outage and its violations."""
        row = {**_unsolved_row(outage), "solved": True}
        found: list[tuple[str, str, float, float]] = []
        if not np.all(np.isnan(loadings)):
            worst = int(np.nanargmax(loadings))
            row.update(max_loading_pct=loadings[worst], max_loading_key=self.branch_keys[worst])
        for place in np.flatnonzero(loadings > self.loading):
            found.append((self.branch_keys[place], "loading", loadings[place], self.loading))
        # A bus without supply has no voltage to check.
        for key, size, low, high in zip(
            self.bus_keys, voltages or [None] * len(self.bus_keys), self.low, self.high, strict=True
        ):
            if size is None:
                continue
            if row["v_min_pu"] is None or size < row["v_min_pu"]:
                row.update(v_min_pu=size, v_min_key=key)
            if row["v_max_pu"] is None or size > row["v_max_pu"]:
                row.update(v_max_pu=size, v_max_key=key)
            if low is not None and size < low:
                found.append((key, "v_min", size, float(low)))
            if high is not None and size > high:
                found.append((key, "v_max", size, float(high)))
        row["violations"] = len(found)
        return row, [
            {"outage": outage, "key": key, "quantity": quantity, "value": float(value), "limit": at}
            for key, quantity, value, at in found
        ]


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Take each requested element out of the intact case and list what goes past a limit."""
    _exchange, document, _grid, _keys = state.require()
    outages = read_outages(document, options["outages"])
    network = Outages(state)
    limits = _Limits(network, document, options)
    answers: dict[str, tuple[dict[str, Any], list[dict[str, Any]]]] = {}
    if options["method"] == "dc":
        model = (
            "outage factors, and a DC power flow where an outage leaves a bus without supply"
        )

        def take(_step: int, places: Any, loadings: Any) -> None:
            for place, row in zip(places, loadings, strict=True):
                answers[outages[place]] = limits.read(outages[place], row, None)

        intact = dc_outages(network, outages, [1.0], take)
    else:
        model = "Newton power flow"
        intact = network.solution(None, dc=False) is not None
        for key in outages if intact else []:
            solved = network.solution(key, dc=False)
            if solved is not None:
                answers[key] = limits.read(key, *solved)
    method = (
        f"VeraGrid takes each element out of the intact case with its {model}; "
        "the reference bus of each island meets the imbalance."
    )
    notes = [*state.notes, *network.flow.notes(), CUT_OFF]
    if not intact:
        return Answer(
            method=method,
            converged=False,
            status="the intact case has no solution",
            notes=notes,
        )
    rows = [answers[key][0] if key in answers else _unsolved_row(key) for key in outages]
    not_solved = len(outages) - len(answers)
    return Answer(
        method=method,
        status="solved" if not_solved == 0 else f"{not_solved} outage(s) did not solve",
        summary={
            "studied": len(rows),
            "with_violations": sum(row["violations"] > 0 for row in rows),
            "not_solved": not_solved,
        },
        tables={
            "outages": rows,
            "violations": [item for key in outages if key in answers for item in answers[key][1]],
        },
        notes=notes,
    )
