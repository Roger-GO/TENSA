"""List and run the analyses of an open case on any engines that have them."""

from __future__ import annotations

import asyncio
import contextlib
import difflib
import importlib.util
import time
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field
from typing import Annotated, Any, Final

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import ValidationError

from tensa.api._run_as_job import _run_as_job
from tensa.api.analysis_runs import EngineAnalysisOutcome, finite_json, run_on_engine, said_of_a_run
from tensa.api.error_mapping import map_worker_error
from tensa.api.routes.compare import _pair_out, _row_out, _series_out
from tensa.api.schemas import (
    AnalysisCell,
    AnalysisDisturbance,
    AnalysisElements,
    AnalysisEngine,
    AnalysisListEntry,
    AnalysisListResponse,
    AnalysisMissing,
    AnalysisOption,
    AnalysisOutcome,
    AnalysisRowsRequest,
    AnalysisRowsResponse,
    AnalysisRunRequest,
    AnalysisRunResponse,
    AnalysisSoFarResponse,
    CaseChoice,
    CompareResponse,
    CoveredOut,
    EnginesStartRequest,
    EnginesStartResponse,
    EngineUnsolved,
    FillChoice,
    FillPlace,
    MatrixComparisonOut,
    MatrixEntryDifferenceOut,
    NotComparableOut,
    ObjectiveDifferenceOut,
    OpfComparisonOut,
    PflowComparisonOut,
    ProblemDetails,
    RequiredWith,
    ShortCircuitComparisonOut,
    UnmatchedKeysOut,
)
from tensa.core.errors import ElementValidationError, EngineUnavailableError
from tensa.core.session import SessionExpiredError, SessionManager, WorkerError
from tensa.core.session.side import SideSessionsFullError
from tensa.engines import routine_unavailable_reason
from tensa.engines.analyses import (
    ANALYSES,
    ENGINE_OPTIONS,
    Analysis,
    Readiness,
    analysis,
    areas_of,
    check_engine_choices,
    check_key,
    check_keys,
    elements_of,
    engine_choices,
    readiness,
)
from tensa.engines.case_doc import CaseDocument
from tensa.engines.case_rows import case_rows, row_kinds
from tensa.engines.compare import CompareError, ComparisonInput, ComparisonResult, compare_documents
from tensa.engines.distributed_slack import island_of_each
from tensa.engines.language.fill import FIELDS
from tensa.engines.language.running import as_it_runs
from tensa.engines.needs import Missing, Place
from tensa.engines.results_doc import ResultsDocument
from tensa.engines.routines import (
    AREA_OPTIONS,
    REFERENCE_OPTIONS,
    Cell,
    Option,
    check_values,
    choice_name,
    compare_answers,
)
from tensa.engines.routines import routine as study_routine
from tensa.engines.study_doc import DISTURBANCE_KINDS
from tensa.engines.unsolved import why_unsolved

router = APIRouter()

#: How many keys of each kind of element the listing shows.
_FIRST_KEYS = 5


@dataclass
class _Going:
    """A run that has not ended: what it was asked, and the outcomes there are."""

    item: Analysis
    body: AnalysisRunRequest
    #: The island of each bus and unit of the case, by key.
    islands: Mapping[str, int]
    done: dict[str, EngineAnalysisOutcome] = field(default_factory=dict)


def _runs_going(request: Request) -> dict[tuple[str, str], _Going]:
    """The runs that have not ended, by session and job, the newest last."""
    going: dict[tuple[str, str], _Going] | None = getattr(
        request.app.state, "analysis_runs_going", None
    )
    if going is None:
        going = request.app.state.analysis_runs_going = {}
    return going


def _manager(request: Request) -> SessionManager:
    manager = getattr(request.app.state, "session_manager", None)
    if manager is None:
        raise HTTPException(status_code=500, detail="session manager is not configured")
    assert isinstance(manager, SessionManager)
    return manager


def _choice_labels(choices: tuple[str, ...]) -> dict[str, str]:
    return {choice: choice_name(choice) for choice in choices}


def _cell_out(column: Cell) -> AnalysisCell:
    # What a column says of a result (``alarm``, ``none``) is not for a value that is asked for.
    asked = {name: value for name, value in vars(column).items() if name in AnalysisCell.model_fields}
    return AnalysisCell(**asked, choice_labels=_choice_labels(column.choices))


def _megawatts(value: float) -> str:
    """Whole megawatts for a large area, and three figures for one a megawatt matters in."""
    return f"{value:.0f}" if abs(value) >= 100.0 else f"{value:.3g}"


def _areas(document: CaseDocument) -> list[CaseChoice]:
    """The areas of the case, each with what is in it."""
    buses = Counter(bus.area for bus in document.buses if bus.area is not None)
    where = {bus.number: bus.area for bus in document.buses}
    load: dict[int | None, float] = {}
    for one in document.loads:
        if one.in_service:
            load[where.get(one.bus)] = load.get(where.get(one.bus), 0.0) + (one.p_mw or 0.0)
    return [
        CaseChoice(
            value=area,
            label=f"Area {area}: {count} {'bus' if count == 1 else 'buses'}, "
            f"{_megawatts(load.get(area, 0.0))} MW of load",
        )
        for area, count in sorted(buses.items())
    ]


def _references(document: CaseDocument) -> list[CaseChoice]:
    """The reference buses in service, which an equivalent has to keep."""
    return [
        CaseChoice(value=bus.key, label=f"{bus.key} (reference bus)")
        for bus in document.buses
        if bus.type == "ref" and bus.in_service
    ]


def _case_choices(option: Option, document: CaseDocument) -> list[CaseChoice]:
    if option.name in AREA_OPTIONS:
        return _areas(document)
    return _references(document) if option.name in REFERENCE_OPTIONS else []


def _option_out(option: Option, routine: str, document: CaseDocument) -> AnalysisOption:
    needed = option.required_for is None or option.required_for(document)
    choice = option.required_with if needed else None
    of_the_case = option.case_help(document) if option.case_help is not None else ""
    return AnalysisOption(
        name=option.name,
        label=option.label,
        kind=option.kind,
        unit=option.unit,
        default=option.default,
        required=option.required
        or (needed and choice is None and option.required_for is not None),
        required_with=None
        if choice is None
        else RequiredWith(option=choice[0], values=choice[1]),
        minimum=option.minimum,
        maximum=option.maximum,
        choices=option.choices,
        help=f"{of_the_case} {option.help}".strip(),
        columns=tuple(_cell_out(column) for column in option.columns),
        elements=option.elements,
        step_minutes=option.step_minutes,
        typical=option.typical,
        choice_labels=_choice_labels(option.choices),
        case_choices=_case_choices(option, document),
        from_case=option.from_case,
        rows_of=row_kinds(routine, option.name) if option.from_case else (),
    )


def _study_available(engine: str, routine: str) -> bool:
    """Look for the module without importing the engine or the study itself."""
    try:
        return importlib.util.find_spec(f"tensa.engines.{engine}.routines.{routine}") is not None
    except (ImportError, ModuleNotFoundError):
        return False


def _engine_out(item: Analysis, engine: str, document: CaseDocument) -> AnalysisEngine:
    reason = routine_unavailable_reason(engine, item.routine)
    available = reason is None
    if available and item.study and not _study_available(engine, item.routine):
        available = False
        reason = "This study is not part of this version yet."
    return AnalysisEngine(
        engine=engine,
        available=available,
        reason=reason,
        options=[
            _option_out(option, item.routine, document)
            for option in ENGINE_OPTIONS.get((engine, item.routine), ())
        ],
        choices={
            option: list(names) for option, names in engine_choices(engine, item.routine).items()
        },
    )


def missing_out(row: Missing, engines: tuple[str, ...], *, places: bool) -> AnalysisMissing:
    """One need of an analysis on ``engines``, with its places or their number alone."""
    return AnalysisMissing(
        need=row.need,
        detail=row.detail,
        id=row.id,
        enough=row.enough,
        values=row.values,
        engines=[engine for engine in engines if engine in row.engines],
        when=row.when,
        settled_by=row.settled_by,
        count=len(row.places),
        places=[_place_out(place) for place in row.places] if places else [],
    )


def _place_out(place: Place) -> FillPlace:
    field = FIELDS[place.kind][place.field]
    choice = None
    if field.choices:
        value, act = field.choice_for(place.suggestion.value if place.suggestion else None)
        choice = FillChoice(value=value, label=act)
    return FillPlace.model_validate({**asdict(place), "choice": choice})


def _listing(
    item: Analysis, document: CaseDocument, state: Readiness, *, places: bool
) -> AnalysisListEntry:
    study = study_routine(item.routine) if item.study else None
    return AnalysisListEntry(
        routine=item.routine,
        label=item.label,
        group=item.group,
        description=item.description,
        study=item.study,
        ready=state.ready,
        missing=[missing_out(row, item.engines, places=places) for row in state.missing],
        conditional=[missing_out(row, item.engines, places=places) for row in state.conditional],
        assumed=[missing_out(row, item.engines, places=places) for row in state.assumed],
        comparable=item.comparable,
        options=[_option_out(option, item.routine, document) for option in item.options],
        takes=item.takes,
        result=item.result,
        engines=[_engine_out(item, engine, document) for engine in item.engines],
        summary=[column.__dict__ for column in study.summary] if study is not None else [],
        tables=[table.__dict__ for table in study.tables] if study is not None else [],
        curves=[curve.__dict__ for curve in study.curves] if study is not None else [],
    )


async def case_document_of(manager: SessionManager, session_id: str) -> CaseDocument:
    """The open case as it runs; runs of the analyses that ask at once take turns."""
    try:
        async with manager.case_writing(session_id):
            payload = await manager.invoke(session_id, "case_document", {})
        return as_it_runs(CaseDocument.model_validate(payload))
    except SessionExpiredError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except WorkerError as exc:
        raise map_worker_error(exc) from exc
    except ValidationError as exc:
        raise HTTPException(status_code=500, detail=f"invalid case document: {exc}") from exc


@router.get(
    "/sessions/{session_id}/analyses",
    openapi_extra={"x-tensa-gui-location": "run-controls"},
    operation_id="listAnalyses",
    summary="List every analysis, its readiness and the engines that can run it.",
    response_model=AnalysisListResponse,
    responses={
        404: {"model": ProblemDetails, "description": "Session not found or already closed."},
        409: {"model": ProblemDetails, "description": "No case has been loaded into this session."},
        422: {"model": ProblemDetails, "description": "The session id or request is malformed."},
    },
)
async def list_analyses(
    session_id: str,
    request: Request,
    routine: Annotated[
        str | None,
        Query(description="List this analysis alone, with every place its missing data goes to."),
    ] = None,
) -> AnalysisListResponse:
    """Whether the open case has the data for each analysis. ``missing`` is what an analysis
    cannot do without, ``conditional`` what only some engines or options wait for and
    ``assumed`` what is taken where the case says nothing. With ``routine`` each of them has its
    ``places``: the element, the field, the unit, the column of the workbook and, where there is
    an honest one, a suggestion with its source. ``POST /sessions/{id}/analyses/fill`` takes the
    values."""
    if routine is not None:
        known_routine(routine)
    manager = _manager(request)
    document = await case_document_of(manager, session_id)
    return await asyncio.to_thread(listing_of, document, routine)


def listing_of(document: CaseDocument, routine: str | None) -> AnalysisListResponse:
    """The listing of an open case: every analysis, or one with its places."""
    states = {row.routine: row for row in readiness(document)}
    return AnalysisListResponse(
        can_fill=True,
        can_fill_reason=None,
        analyses=[
            _listing(item, document, states[item.routine], places=routine is not None)
            for item in ANALYSES
            if routine in (None, item.routine)
        ],
        elements={
            kind: AnalysisElements(count=len(keys), first=keys[:_FIRST_KEYS])
            for kind, keys in elements_of(document).items()
        },
        areas=areas_of(document),
        disturbances=[
            AnalysisDisturbance(
                kind=name,
                text=kind.text,
                elements=kind.elements,
                required=kind.required,
                optional=kind.optional,
            )
            for name, kind in DISTURBANCE_KINDS.items()
        ],
    )


def known_routine(routine: str) -> Analysis:
    """The analysis of that name, or a 422 that says which there are."""
    try:
        return analysis(routine)
    except KeyError:
        near = difflib.get_close_matches(routine, [row.routine for row in ANALYSES], 1, 0.5)
        meant = f"; did you mean {near[0]!r}?" if near else "."
        names = ", ".join(row.routine for row in ANALYSES)
        raise HTTPException(
            status_code=422,
            detail=f"unknown analysis {routine!r}{meant} The analyses are {names}.",
        ) from None


def _known(body: AnalysisRunRequest) -> Analysis:
    """The analysis of a request that every engine named in it has."""
    item = known_routine(body.routine)
    for engine in body.engines:
        if engine not in item.engines:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"{engine} has no {item.label} ({body.routine}). "
                    f"The engines that have it: {', '.join(item.engines)}."
                ),
            )
    return item


def _check_places(item: Analysis, body: AnalysisRunRequest) -> None:
    """Refuse what was sent in the wrong part of the request, and say where it belongs."""
    for name, given in (("load_model", body.load_model), ("disturbances", body.disturbances)):
        if given is not None and name not in item.takes:
            takers = [row.routine for row in ANALYSES if name in row.takes]
            raise ElementValidationError(
                f"{item.label} takes no {name}; {' and '.join(takers)} "
                f"{'does' if len(takers) == 1 else 'do'}"
            )
    common = {option.name for option in item.options}
    for name in body.options:
        owners = [
            engine for engine in item.engines
            if any(option.name == name for option in ENGINE_OPTIONS.get((engine, item.routine), ()))
        ]
        if name not in common and owners:
            asked = next((engine for engine in body.engines if engine in owners), owners[0])
            raise ElementValidationError(
                f"{name} is not an option every engine takes, only {', '.join(owners)}: send it "
                f"in engine_options under the engine's name, as "
                f'{{"{asked}": {{"{name}": ...}}}}'
            )
    for engine, options in body.engine_options.items():
        own = {option.name for option in ENGINE_OPTIONS.get((engine, item.routine), ())}
        for name in options:
            if name in common and name not in own:
                raise ElementValidationError(
                    f"{name} is an option every engine of {item.label} takes: send it in options, "
                    "not in engine_options"
                )


def _checked(body: AnalysisRunRequest) -> tuple[Analysis, AnalysisRunRequest]:
    """The analysis and the request with every option checked, before anything starts."""
    item = _known(body)
    try:
        _check_places(item, body)
        options = check_values(item.label, item.options, body.options)
        engine_options = {
            engine: check_values(
                f"{item.label} on {engine}",
                ENGINE_OPTIONS.get((engine, body.routine), ()),
                body.engine_options.get(engine, {}),
            )
            for engine in body.engines
        }
        for engine in body.engines:
            check_engine_choices(engine, body.routine, options)
    except ElementValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return item, body.model_copy(update={"options": options, "engine_options": engine_options})


def _check_names(item: Analysis, body: AnalysisRunRequest, document: CaseDocument) -> None:
    """Refuse a key or an area of a checked request that the open case does not have."""
    try:
        check_keys(item.options, body.options, document)
        for engine, options in body.engine_options.items():
            check_keys(ENGINE_OPTIONS.get((engine, item.routine), ()), options, document)
        for place, acting in enumerate(body.disturbances or [], start=1):
            target = str(acting.bus if acting.bus is not None else acting.target)
            if acting.kind == "set":
                # A model of a unit, as gen:1-1/exciter, is named by its unit's key and its role.
                target = target.partition("/")[0]
            check_key(
                f"disturbance {place} ({acting.kind})",
                target,
                DISTURBANCE_KINDS[acting.kind].elements,
                elements_of(document),
            )
    except ElementValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _compared(
    reference: ResultsDocument,
    other: ResultsDocument,
    body: AnalysisRunRequest,
    islands: Mapping[str, int],
) -> ComparisonResult:
    return compare_documents(
        ComparisonInput.from_document(reference),
        ComparisonInput.from_document(other),
        tolerances=body.tolerances.quantities,
        freq_tolerance_hz=body.tolerances.frequency_hz,
        damping_tolerance=body.tolerances.damping_ratio,
        max_mode_distance=body.tolerances.max_mode_distance,
        islands=islands,
    )


def _comparison(
    reference: ResultsDocument,
    other: ResultsDocument,
    body: AnalysisRunRequest,
    islands: Mapping[str, int],
) -> dict[str, Any]:
    """Compare with the same function and wire shape as POST /compare.

    Two results that cannot be compared say why, beside the results themselves.
    """
    try:
        result = _compared(reference, other, body, islands)
    except CompareError as exc:
        nothing = CompareResponse(
            engine_reference=reference.engine,
            engine_comparison=other.engine,
            operating_point_differs=False,
            power_flow=None,
            series=[],
            not_comparable=[],
            unmatched_series_reference=[],
            unmatched_series_comparison=[],
            eigenvalues=[],
            unmatched_eigenvalues_reference=[],
            unmatched_eigenvalues_comparison=[],
            errors=[str(exc)],
        )
        return nothing.model_dump(mode="json")
    power_flow = None
    if result.power_flow is not None:
        power_flow = PflowComparisonOut(
            converged_reference=result.power_flow.converged_reference,
            converged_comparison=result.power_flow.converged_comparison,
            rows=[_row_out(row) for row in result.power_flow.rows],
            unmatched=UnmatchedKeysOut(**vars(result.power_flow.unmatched)),
            not_comparable=[NotComparableOut(**vars(row)) for row in result.power_flow.not_comparable],
        )
    opf = None
    if result.opf is not None:
        opf = OpfComparisonOut(
            rows=[_row_out(row) for row in result.opf.rows],
            unmatched=UnmatchedKeysOut(**vars(result.opf.unmatched)),
            not_comparable=[NotComparableOut(**vars(row)) for row in result.opf.not_comparable],
            objective=(
                ObjectiveDifferenceOut(**vars(result.opf.objective))
                if result.opf.objective is not None
                else None
            ),
            notes=result.opf.notes,
        )
    short_circuit = None
    if result.short_circuit is not None:
        short_circuit = ShortCircuitComparisonOut(
            rows=[_row_out(row) for row in result.short_circuit.rows],
            unmatched=UnmatchedKeysOut(**vars(result.short_circuit.unmatched)),
            notes=result.short_circuit.notes,
        )
    matrix = None
    if result.matrix is not None:
        matrix = MatrixComparisonOut(
            kind=result.matrix.kind,
            differences=[MatrixEntryDifferenceOut(**vars(row)) for row in result.matrix.differences],
            outside_tolerance=result.matrix.outside_tolerance,
            compared_entries=result.matrix.compared_entries,
            unmatched_rows=UnmatchedKeysOut(**vars(result.matrix.unmatched_rows)),
            unmatched_cols=UnmatchedKeysOut(**vars(result.matrix.unmatched_cols)),
            notes=result.matrix.notes,
        )
    response = CompareResponse(
        engine_reference=result.engine_reference,
        engine_comparison=result.engine_comparison,
        operating_point_differs=result.operating_point_differs,
        power_flow=power_flow,
        series=[_series_out(row) for row in result.series],
        not_comparable=[NotComparableOut(**vars(row)) for row in result.not_comparable],
        unmatched_series_reference=result.unmatched_series_reference,
        unmatched_series_comparison=result.unmatched_series_comparison,
        eigenvalues=[_pair_out(pair) for pair in result.eigenvalues],
        unmatched_eigenvalues_reference=result.unmatched_eigenvalues_reference,
        unmatched_eigenvalues_comparison=result.unmatched_eigenvalues_comparison,
        errors=result.errors,
        events=result.events,
        covered=None if result.covered is None else CoveredOut(**vars(result.covered)),
        opf=opf,
        short_circuit=short_circuit,
        matrix=matrix,
    )
    return response.model_dump(mode="json")


def _unsolved(outcomes: list[AnalysisOutcome]) -> list[EngineUnsolved]:
    """The engines that ran and found no solution, each with what it says of it."""
    reasons = [
        (outcome.engine, why_unsolved(outcome.document))
        for outcome in outcomes
        if outcome.ran and outcome.document is not None
    ]
    return [
        EngineUnsolved(engine=engine, status=reason)
        for engine, reason in reasons
        if reason is not None
    ]


def _comparisons(
    item: Analysis,
    outcomes: list[AnalysisOutcome],
    body: AnalysisRunRequest,
    islands: Mapping[str, int],
    model_notes: Mapping[str, list[str]],
) -> list[dict[str, Any]]:
    """The solutions after the first compared with it, each with what the two engines model
    otherwise than each other as far as TENSA knows it. An engine that found no solution is
    in no comparison: ``_unsolved`` names it."""
    ran = [
        outcome
        for outcome in outcomes
        if outcome.ran and outcome.document is not None and why_unsolved(outcome.document) is None
    ]
    if len(ran) < 2 or not item.comparable:
        return []
    reference = ran[0]
    assert reference.document is not None
    answer: list[dict[str, Any]] = []
    for outcome in ran[1:]:
        assert outcome.document is not None
        if item.study:
            assert reference.document.tables.study is not None
            assert outcome.document.tables.study is not None
            answer.append(
                {
                    "engine": outcome.engine,
                    "study": compare_answers(
                        reference.document.tables.study,
                        outcome.document.tables.study,
                        body.options.get("t_end"),
                    ),
                }
            )
        else:
            answer.append(
                {
                    "engine": outcome.engine,
                    **_comparison(reference.document, outcome.document, body, islands),
                    "model_notes": list(
                        dict.fromkeys(
                            [*model_notes[reference.engine], *model_notes[outcome.engine]]
                        )
                    ),
                }
            )
    return answer


@router.post(
    "/sessions/{session_id}/analyses/rows",
    openapi_extra={"x-tensa-gui-location": "run-controls"},
    operation_id="analysisRows",
    summary="Rows for a table an analysis asks for, made of what the open case holds.",
    response_model=AnalysisRowsResponse,
    responses={
        404: {"model": ProblemDetails, "description": "Session not found or already closed."},
        409: {"model": ProblemDetails, "description": "No case has been loaded into this session."},
        422: {
            "model": ProblemDetails,
            "description": "An analysis, an option or an element that is not there, or an option the case has no rows for.",
        },
    },
)
async def analysis_rows(
    session_id: str, body: AnalysisRowsRequest, request: Request
) -> AnalysisRowsResponse:
    """Read the case document and answer; nothing runs, and a run uses only what it is sent."""
    try:
        item = analysis(body.routine)
    except KeyError:
        raise HTTPException(status_code=422, detail=f"unknown analysis {body.routine!r}") from None
    if not item.study:
        raise HTTPException(status_code=422, detail=f"{body.routine} asks for no table")
    document = await case_document_of(_manager(request), session_id)
    try:
        found = case_rows(document, body.routine, body.option, body.keys)
    except ElementValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return AnalysisRowsResponse(rows=found.rows, notes=found.notes)


@router.post(
    "/sessions/{session_id}/analyses/engines",
    openapi_extra={"x-tensa-gui-location": "run-controls"},
    operation_id="startAnalysisEngines",
    summary="Start engines ahead of a run, so that their first run waits less.",
    response_model=EnginesStartResponse,
    responses={
        404: {"model": ProblemDetails, "description": "Session not found or already closed."},
        422: {"model": ProblemDetails, "description": "An engine this program does not know."},
    },
)
async def start_analysis_engines(
    session_id: str, body: EnginesStartRequest, request: Request
) -> EnginesStartResponse:
    """Start the worker of each engine and answer at once, while they load their packages.

    A run starts what it needs by itself, so this changes how long it takes and nothing else.
    An engine that runs already is left as it is.
    """
    manager = _manager(request)
    started: list[str] = []
    reasons: dict[str, str] = {}
    for engine in dict.fromkeys(body.engines):
        try:
            await manager.side_session(session_id, engine)
        except SessionExpiredError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (EngineUnavailableError, SideSessionsFullError) as exc:
            reasons[engine] = str(exc)
        else:
            started.append(engine)
    return EnginesStartResponse(started=started, not_started=reasons)


#: How long a time-domain run that was asked to stop has to give what it calculated. One that
#: has not begun, whose engine still compiles, looks at no flag and is ended with its worker.
STOP_GRACE_SECONDS: Final = 8.0


async def _stop_sides(
    manager: SessionManager, owner_id: str, engines: Iterable[str], *, cooperative: bool
) -> None:
    """Stop what the side workers of ``engines`` are doing, and start none."""
    for engine in engines:
        with contextlib.suppress(Exception):
            await manager.stop_side_session(owner_id, engine, cooperative=cooperative)


#: The folders of the runs that go now, by name.
async def _run_engines(
    manager: SessionManager,
    owner_id: str,
    body: AnalysisRunRequest,
    exchange: dict[str, Any],
    request: Request,
    job_id: str,
    going: _Going,
) -> list[EngineAnalysisOutcome]:
    """Run the engines together, and stop them when the job is cancelled or the client left.

    Each outcome goes into ``going`` as it comes, and moves the progress of the job, which
    tells a client that there is more to read of the run.
    """

    async def one(engine: str) -> EngineAnalysisOutcome:
        before = manager.last_message(owner_id)
        outcome = await run_on_engine(manager, owner_id, engine, body, exchange)
        with contextlib.suppress(SessionExpiredError):  # closed meanwhile, with its messages
            manager.say(owner_id, engine, body.routine, said_of_a_run(outcome), before)
        going.done[engine] = outcome
        registry = manager.session_job_registry(owner_id)
        registry.update_progress(job_id, len(going.done) / len(body.engines))
        record = registry.get_job(job_id)
        if record is not None and record.status == "running":
            manager.broadcast_job_event(owner_id, record)
        return outcome

    runs = asyncio.gather(*(one(engine) for engine in body.engines))
    stopped_at: float | None = None
    # A run looks at its flag, but only one that has begun: it is asked until it has ended.
    cooperative = body.routine == "tds"

    async def stop(*, ask: bool) -> None:
        going_on = [engine for engine in body.engines if engine not in going.done]
        await _stop_sides(manager, owner_id, going_on, cooperative=ask)

    try:
        while not runs.done():
            await asyncio.wait([runs], timeout=0.25)
            if runs.done():
                continue
            if stopped_at is not None:
                if cooperative:
                    await stop(ask=time.monotonic() - stopped_at < STOP_GRACE_SECONDS)
                continue
            record = manager.session_job_registry(owner_id).get_job(job_id)
            if (record is not None and record.status == "cancelled") or await request.is_disconnected():
                stopped_at = time.monotonic()
                # The outcomes still come: each engine says it was stopped, and a
                # time-domain run keeps what it had calculated.
                await stop(ask=cooperative)
        return list(await runs)
    except asyncio.CancelledError:
        await stop(ask=cooperative)
        runs.cancel()
        await asyncio.wait([runs])
        raise


@router.post(
    "/sessions/{session_id}/analyses",
    openapi_extra={"x-tensa-gui-location": "run-controls"},
    operation_id="runAnalyses",
    summary="Run one analysis on several engines and compare their answers.",
    response_model=AnalysisRunResponse,
    responses={
        404: {"model": ProblemDetails, "description": "Session not found or already closed."},
        409: {"model": ProblemDetails, "description": "No case is loaded, or the session is busy."},
        422: {
            "model": ProblemDetails,
            "description": "Unknown routine or engine, invalid options, or an unready case; missing lists its needs.",
        },
    },
)
async def run_analyses(
    session_id: str, body: AnalysisRunRequest, request: Request
) -> AnalysisRunResponse:
    """Read the open case once, then run every engine on it at once."""
    manager = _manager(request)
    item, checked = _checked(body)
    document = await case_document_of(manager, session_id)
    state = next(row for row in readiness(document) if row.routine == body.routine)
    if not state.ready:
        raise HTTPException(
            status_code=422,
            detail={
                "detail": f"the case is not ready for {item.label}",
                "missing": [
                    missing_out(row, item.engines, places=True).model_dump(mode="json")
                    for row in state.missing
                ],
            },
        )
    _check_names(item, checked, document)
    islands = island_of_each(document)
    try:
        async with _run_as_job(
            manager,
            session_id,
            "analysis",
            request_summary=body.model_dump(mode="json", exclude={"tolerances"}),
            can_cancel=True,
        ) as job_id:
            async with manager.case_writing(session_id):
                exchange = await manager.invoke(session_id, "export_exchange", {}, timeout=600.0)
            going = _runs_going(request)[session_id, job_id] = _Going(
                item, checked, islands
            )
            try:
                raw_outcomes = await _run_engines(
                    manager, session_id, checked, dict(exchange), request, job_id, going
                )
            finally:
                _runs_going(request).pop((session_id, job_id), None)
    except SessionExpiredError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except WorkerError as exc:
        raise map_worker_error(exc) from exc
    # Comparing the series of a large case takes a while, and other requests go on meanwhile.
    answer = await asyncio.to_thread(_answer, item, checked, raw_outcomes, islands)
    return AnalysisRunResponse.model_validate(answer)


def _answer(
    item: Analysis,
    body: AnalysisRunRequest,
    raw_outcomes: list[EngineAnalysisOutcome],
    islands: Mapping[str, int],
) -> dict[str, Any]:
    """The outcomes and what comparing them gives, as the response holds them."""
    outcomes = [
        AnalysisOutcome(
            engine=outcome.engine,
            ran=outcome.ran,
            seconds=outcome.seconds,
            start_seconds=outcome.start_seconds,
            document=outcome.document,
            result=outcome.result,
            problem=outcome.problem,
            notes=outcome.notes,
            out_of_step=outcome.out_of_step,
        )
        for outcome in raw_outcomes
    ]
    answer = AnalysisRunResponse(
        routine=body.routine,
        outcomes=outcomes,
        unsolved=_unsolved(outcomes),
        comparisons=_comparisons(
            item,
            outcomes,
            body,
            islands,
            {outcome.engine: outcome.model_notes for outcome in raw_outcomes},
        ),
    )
    # In particular a VeraGrid dynamic answer can carry NaN after a failed step.
    read: dict[str, Any] = finite_json(answer.model_dump(mode="json"))
    return read


@router.get(
    "/sessions/{session_id}/analyses/{routine}/so-far",
    openapi_extra={"x-tensa-gui-location": "results"},
    operation_id="readAnalysisSoFar",
    summary="Read the answers a run that is still going has already.",
    response_model=AnalysisSoFarResponse,
    responses={
        404: {"model": ProblemDetails, "description": "The session has no such run going."},
    },
)
async def read_analysis_so_far(
    session_id: str, routine: str, request: Request
) -> AnalysisSoFarResponse:
    """The outcomes of the engines that have answered, compared with each other, and the
    engines still to come.

    An engine that starts for the first time can take a minute longer than another, and
    ``POST /sessions/{id}/analyses`` answers when the last one is done. The progress of the
    run's job (``/jobs/events``) moves each time an engine answers. A run that has ended is
    not here any more: its request has the whole answer.
    """
    going = next(
        (
            run
            for (owner, _), run in reversed(_runs_going(request).items())
            if owner == session_id and run.body.routine == routine
        ),
        None,
    )
    if going is None:
        raise HTTPException(status_code=404, detail=f"no run of {routine!r} is going in this session")
    engines = going.body.engines
    done = [going.done[engine] for engine in engines if engine in going.done]
    waiting = [engine for engine in engines if engine not in going.done]
    answer = await asyncio.to_thread(_answer, going.item, going.body, done, going.islands)
    return AnalysisSoFarResponse(
        **answer,
        waiting=waiting,
    )
