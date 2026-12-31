"""Whether a results document holds a solution, which is asked before two are compared.

An engine can run an analysis to its end and find no solution. What it then answers is no set
of values: compared, every element would count as one the engines answer differently.
"""

from __future__ import annotations

from tensa.engines.results_doc import ResultsDocument

NO_NUMBERS = "the answer has no numbers"
PFLOW_OPEN = "the power flow did not converge"


def why_unsolved(document: ResultsDocument) -> str | None:
    """What the engine says of having found no solution, or None when it found one.

    A study can answer an empty table and mean it: no relay trips, no outage breaks a limit.
    Its summary then has values. One with a summary that is empty throughout, and no row and
    no curve, holds nothing to compare whatever it says of itself.
    """
    pflow = document.tables.pflow
    if pflow is not None and not pflow.converged:
        return PFLOW_OPEN
    study = document.tables.study
    if study is None:
        return None
    if not study.get("converged", True):
        return str(study.get("status") or "") or NO_NUMBERS
    summary = study.get("summary") or {}
    held = (
        any(value is not None for value in summary.values())
        or any(study.get("tables", {}).values())
        or any(curves["x"] for curves in study.get("curves", {}).values())
    )
    return None if held or not summary else NO_NUMBERS
