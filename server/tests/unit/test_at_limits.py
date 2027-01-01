"""What stands at a limit in the answer of an optimisation is said by one rule, whichever engine
gave the answer."""

from __future__ import annotations

import asyncio
import contextlib
from types import SimpleNamespace
from typing import Any

import pytest

from tensa.api import analysis_runs
from tensa.engines.at_limits import branch_limit, unit_limit
from tensa.engines.case_doc import CaseDocument, GeneratorOp
from tensa.engines.results_doc import EngineBlock, opf_document, study_document
from tensa.engines.routines import Answer, compare_answers, finish, routine
from tests._bare_cases import whole_case

pytestmark = pytest.mark.unit

_ENGINE = EngineBlock(name="pandapower", versions={})


def _case(low: float | None, high: float | None, **over: Any) -> CaseDocument:
    """A case whose units all have these limits, and whose branches are rated for 100 MVA."""
    whole = whole_case(machines=False)
    op = GeneratorOp(p_min_mw=low, p_max_mw=high)
    return whole.model_copy(update={
        "generators": [unit.model_copy(update={"op": op, **over}) for unit in whole.generators],
        "lines": [line.model_copy(update={"rate_a_mva": 100.0}) for line in whole.lines],
    })


@pytest.mark.parametrize(
    ("low", "high", "p_mw", "said"),
    [
        (10.0, 110.0, 110.0, "Highest output"),
        (10.0, 110.0, 109.95, "Highest output"),  # a solver stops a little short
        (10.0, 110.0, 109.0, None),
        (10.0, 110.0, 10.05, "Lowest output"),
        (10.0, 110.0, 60.0, None),
        (-50.0, 50.0, -50.0, "Lowest output"),
        (-50.0, 50.0, 0.0, None),
        (None, 110.0, 0.0, "Lowest output"),  # an upper limit alone goes down to 0
        (None, None, 0.0, None),
        (40.0, 40.0, 40.0, None),  # it can give nothing else
        (0.0, 0.0, 0.0, None),
        (10.0, 110.0, None, None),
    ],
)
def test_the_limit_a_unit_stands_at(low: float | None, high: float | None, p_mw: float | None, said: str | None) -> None:
    assert unit_limit(_case(low, high).generators[0], p_mw) == said


def test_where_a_branch_stands_to_its_rating() -> None:
    assert [branch_limit(value) for value in (None, 0.0, 99.5, 99.95, 100.05, 104.0)] == [
        None, None, None, "At its rating", "At its rating", "Above its rating",
    ]


def _outcome(document: Any, case: CaseDocument, name: str, monkeypatch: pytest.MonkeyPatch) -> Any:
    """What a run answers when its engine gives ``document``; no engine is started."""
    class Manager:
        async def side_session(self, *_: Any) -> Any:
            return SimpleNamespace(lock=asyncio.Lock(), session_id="s", solved=None, ran={}, notes=[],
                                   dynamics_notes=[], left_out=[])

        async def get_ready(self, *_: Any) -> float:
            return 0.0

        async def forget_stop(self, *_: Any) -> None: ...

        async def hand_over(self, *_: Any) -> None: ...

        def telling(self, *_: Any) -> Any:
            return contextlib.nullcontext()

    async def answered(*_: Any) -> Any:
        return analysis_runs._Answered(document, [])

    monkeypatch.setattr(analysis_runs, "routine_unavailable", lambda *_: None)
    monkeypatch.setattr(analysis_runs, "refuse_unfit", lambda *_, **__: [])
    monkeypatch.setattr(analysis_runs, "_document_for_run", answered)
    request = SimpleNamespace(routine=name, engine_options={}, options={}, load_model=None)
    exchange = {"document": case.model_dump(mode="json", by_alias=True)}
    outcome = asyncio.run(analysis_runs.run_on_engine(Manager(), "one", "pandapower", request, exchange))  # type: ignore[arg-type]
    assert outcome.ran, outcome.problem
    return outcome.document.tables


@pytest.mark.parametrize("given", [100.0, None])
def test_an_optimal_power_flow_marks_its_units_and_its_branches(
    given: float | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The loading is worked out from the case where the engine gives the flows alone."""
    case = _case(0.0, 80.0)
    unit, line = case.generators[0].key, case.lines[0].key
    answer = {
        "status": "OPTIMAL", "network_model": "dc", "buses": [],
        "generators": [{"key": unit, "p_mw": 80.0}],
        "branches": [{"key": line, "p_from_mw": -100.0, "loading_pct": given}],
    }
    opf = _outcome(opf_document(answer, engine=_ENGINE, study=None), case, "opf", monkeypatch).opf
    assert opf.generators[0].at_limit == "Highest output"
    assert opf.branches[0].at_limit == "At its rating"
    assert opf.branches[0].loading_pct == pytest.approx(100.0)

    off = _case(0.0, 80.0, in_service=False)
    answer["generators"] = [{"key": unit, "p_mw": 0.0}]
    opf = _outcome(opf_document(answer, engine=_ENGINE, study=None), off, "opf", monkeypatch).opf
    assert opf.generators[0].at_limit is None


def test_a_unit_commitment_marks_the_units_that_run(monkeypatch: pytest.MonkeyPatch) -> None:
    case = _case(0.0, 80.0)
    key = case.generators[0].key

    def answer(*outputs: tuple[bool, float]) -> dict[str, Any]:
        rows = [{"key": key, "step": step, "on": on, "p_mw": p} for step, (on, p) in enumerate(outputs)]
        return finish(routine("uc"), Answer("by hand", tables={"units": rows}, curves={"dispatch": {"x": [], "lines": {}}}))

    found = answer((True, 80.0), (True, 0.0), (False, 0.0), (True, 40.0))
    study = _outcome(study_document(found, engine=_ENGINE, study=None), case, "uc", monkeypatch).study
    assert [row["at_limit"] for row in study["tables"]["units"]] == ["Highest output", "Lowest output", None, None]
    # Two engines a rounding apart do not disagree over it: their outputs are compared.
    other = answer((True, 80.0), (True, 0.0), (False, 0.0), (True, 40.0))
    assert compare_answers(study, other)["disagreements"] == []
