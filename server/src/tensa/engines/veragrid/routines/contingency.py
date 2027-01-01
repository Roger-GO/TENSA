"""Single-element contingency analysis with VeraGrid's Newton or DC power flow."""

from __future__ import annotations

from typing import Any

from tensa.engines.outage_series import OutageReader, dc_outages, outage_answer, read_outages
from tensa.engines.routines import Answer
from tensa.engines.veragrid.outages import CUT_OFF, Outages


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Take each requested element out of the intact case and list what goes past a limit."""
    _exchange, document, _grid, _keys = state.require()
    outages = read_outages(document, options["outages"])
    network = Outages(state, dc=options["method"] == "dc")
    reader = OutageReader(network.branch_keys, network.flow.bus_keys, document, options)
    answers: dict[str, tuple[dict[str, Any], list[dict[str, Any]]]] = {}
    if options["method"] == "dc":
        model = (
            "outage factors, and a DC power flow where an outage leaves a bus without supply"
        )

        def take(_step: int, places: Any, loadings: Any) -> None:
            for place, row in zip(places, loadings, strict=True):
                answers[outages[place]] = reader.read(outages[place], row, None)

        intact = dc_outages(network, outages, [1.0], take)
    else:
        model = "Newton power flow"
        intact = network.solution(None, dc=False) is not None
        for key in outages if intact else []:
            solved = network.solution(key, dc=False)
            if solved is not None:
                answers[key] = reader.read(key, *solved)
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
    return outage_answer(document, outages, answers, method=method, notes=notes)
