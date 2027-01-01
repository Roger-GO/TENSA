"""Which units stand at their lowest or highest output and which branches at their rating, in
the answer of an optimisation, by the one rule for every engine.

No engine says it. It is read off the answer and the limits of the case, once the answer has
TENSA's shape, and goes in the ``at_limit`` of a row, where a reader sees why the cost is what
it is.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, Literal

from tensa.engines.angle_limits import branches_of
from tensa.engines.case_doc import CaseDocument, GeneratorRecord
from tensa.engines.language.running import dead_buses, runs
from tensa.engines.loading import loading_pct
from tensa.engines.results_doc import ResultsDocument
from tensa.engines.routines import LimitColumn, routine

UnitLimit = Literal["Lowest output", "Highest output"]
BranchLimit = Literal["At its rating", "Above its rating"]

#: How near a limit counts as at it: this part of the range of a unit, or of a rating. A solver
#: stops a little short of a limit, by its own tolerance.
NEAR = 1.0e-3


def unit_limit(unit: GeneratorRecord, p_mw: float | None) -> UnitLimit | None:
    """The limit of its active power ``unit`` stands at. One with a single output it can give has
    no limit to stand at, and one with an upper limit alone can go down to 0."""
    if p_mw is None or unit.op is None or unit.op.p_max_mw is None:
        return None
    high = unit.op.p_max_mw
    low = 0.0 if unit.op.p_min_mw is None else unit.op.p_min_mw
    if high <= low:
        return None
    if p_mw >= high - NEAR * (high - low):
        return "Highest output"
    return "Lowest output" if p_mw <= low + NEAR * (high - low) else None


def branch_limit(loading: float | None) -> BranchLimit | None:
    """Where a branch of this loading, in percent, stands to its rating."""
    if loading is None or loading < 100.0 * (1.0 - NEAR):
        return None
    return "At its rating" if loading <= 100.0 * (1.0 + NEAR) else "Above its rating"


def mark_limits(document: ResultsDocument, case: CaseDocument) -> None:
    """Fill in the ``at_limit`` of the rows of an optimal power flow or a study that have one."""
    dead = dead_buses(case)
    units = {unit.key: unit for unit in case.generators if runs(unit, dead)}

    def of_unit(key: str, p_mw: float | None) -> UnitLimit | None:
        return unit_limit(units[key], p_mw) if key in units else None

    if (opf := document.tables.opf) is not None:
        for made in opf.generators:
            made.at_limit = of_unit(made.key, made.p_mw)
        ratings = {branch.key: branch.rate_a_mva for branch in branches_of(case)}
        for flow in opf.branches:
            loading = flow.loading_pct
            if loading is None and opf.network_model != "ac":
                # A lossless flow is the same at both ends.
                loading = loading_pct(ratings.get(flow.key), flow.p_from_mw, None, -flow.p_from_mw, None)
                flow.loading_pct = loading
            flow.at_limit = branch_limit(loading)
    if (study := document.tables.study) is not None:
        for table in routine(str(study["routine"])).tables:
            if any(isinstance(column, LimitColumn) for column in table.columns):
                for row in study["tables"][table.name]:
                    row["at_limit"] = _of_row(row, of_unit)


def _of_row(row: Mapping[str, Any], of_unit: Callable[[str, float | None], str | None]) -> str | None:
    if "loading_pct" in row:
        return branch_limit(row["loading_pct"])
    return None if row.get("on") is False else of_unit(row["key"], row["p_mw"])
