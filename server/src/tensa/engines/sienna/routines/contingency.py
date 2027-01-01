"""Single-element contingency analysis with PowerFlows' AC or DC power flow."""

from __future__ import annotations

from typing import Any

from tensa.core.errors import ElementValidationError
from tensa.engines.outage_series import OutageReader, dc_outages, outage_answer, read_outages
from tensa.engines.routines import Answer
from tensa.engines.sienna.operations import running_case
from tensa.engines.sienna.outages import CUT_OFF, Outages


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Take each requested element out of the intact case and list what goes past a limit."""
    dc = options["method"] == "dc"
    if dc and options["enforce_q_limits"]:
        raise ElementValidationError(
            "enforce_q_limits needs method ac: a DC power flow has no reactive power"
        )
    document = running_case(state)
    outages = read_outages(document, options["outages"])
    network = Outages(
        state,
        document,
        {"method": options["solver"], "enforce_q_limits": options["enforce_q_limits"]},
    )
    reader = OutageReader(network.branch_keys, network.bus_keys, document, options)
    answers: dict[str, tuple[dict[str, Any], list[dict[str, Any]]]] = {}
    if dc:
        model = (
            "DC power flow; the outages that leave every bus supplied follow from the intact "
            "one by outage factors"
        )

        def take(_step: int, places: Any, loadings: Any) -> None:
            for place, row in zip(places, loadings, strict=True):
                answers[outages[place]] = reader.read(outages[place], row, None)

        intact = dc_outages(network, outages, [1.0], take)
    else:
        model = f"AC power flow ({options['solver'].replace('_', ' ')})"
        intact = network.solution(None) is not None
        for key in outages if intact else []:
            solved = network.solution(key)
            if solved is not None:
                answers[key] = reader.read(key, *solved)
    method = (
        f"PowerFlows solves the intact case with each element out in turn, by its {model}; "
        "the units of the reference bus meet the imbalance."
    )
    if not intact:
        return Answer(
            method=method,
            converged=False,
            status=f"the intact case has no solution: {network.why}",
        )
    return outage_answer(document, outages, answers, method=method, notes=[CUT_OFF])
