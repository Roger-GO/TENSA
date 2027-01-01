"""An engine that found no solution is named, and is in no comparison."""

from __future__ import annotations

from typing import Any

import pytest

from tensa.api.analysis_runs import EngineAnalysisOutcome
from tensa.api.routes.analyses import _answer
from tensa.api.schemas import AnalysisRunRequest
from tensa.engines.analyses import ANALYSES
from tensa.engines.results_doc import EngineBlock, study_document
from tensa.engines.routines import ROUTINES, Answer, finish
from tensa.engines.unsolved import NO_NUMBERS, why_unsolved

ITEM = next(item for item in ROUTINES if item.routine == "cpf")


def _document(engine: str, answer: dict[str, Any]) -> Any:
    return study_document(answer, engine=EngineBlock(name=engine, versions={}), study=None)


def _solved(value: float) -> dict[str, Any]:
    """An answer of the study with ``value`` for every number of its summary."""
    empty = finish(ITEM, Answer(method="m", converged=False))
    summary = {c.name: value if c.kind == "number" else None for c in ITEM.summary}
    return {**empty, "converged": True, "status": "solved", "summary": summary}


def _open(status: str = "the base case has no solution") -> dict[str, Any]:
    return finish(ITEM, Answer(method="m", converged=False, status=status))


def _run(answers: dict[str, dict[str, Any]]) -> dict[str, Any]:
    outcomes = [
        EngineAnalysisOutcome(
            engine=engine, ran=True, seconds=1.0, document=_document(engine, answer), problem=None, notes=[]
        )
        for engine, answer in answers.items()
    ]
    item = next(entry for entry in ANALYSES if entry.routine == "cpf")
    body = AnalysisRunRequest(routine="cpf", engines=list(answers))
    return _answer(item, body, outcomes, {})


def test_the_rest_are_compared_with_the_first_that_has_a_solution() -> None:
    told = _run({"sienna": _open(), "andes": _solved(1.0), "pandapower": _solved(1.5)})
    assert told["unsolved"] == [{"engine": "sienna", "status": "the base case has no solution"}]
    assert [entry["engine"] for entry in told["comparisons"]] == ["pandapower"]
    study = told["comparisons"][0]["study"]
    assert study["disagreements"] == []
    assert {row["largest"] for row in study["quantities"]} == {0.5}


def test_one_solution_is_compared_with_nothing() -> None:
    told = _run({"andes": _solved(1.0), "sienna": _open()})
    assert told["comparisons"] == []
    assert [entry["engine"] for entry in told["unsolved"]] == ["sienna"]


@pytest.mark.parametrize(
    ("answer", "why"),
    [
        (_solved(0.0), None),
        (_open(), "the base case has no solution"),
        (_open(""), NO_NUMBERS),
        # It says it is solved and there is nothing in it.
        ({**_open(), "converged": True}, NO_NUMBERS),
        # An empty table beside a summary is an answer: nothing trips.
        ({**_solved(0.0), "tables": {table.name: [] for table in ITEM.tables}}, None),
    ],
)
def test_what_counts_as_a_solution(answer: dict[str, Any], why: str | None) -> None:
    assert why_unsolved(_document("andes", answer)) == why
