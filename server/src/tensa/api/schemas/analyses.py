"""Request and response models of the analyses API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from tensa.api.schemas.compare import Tolerances
from tensa.engines.in_step import OutOfStep
from tensa.engines.ops import ENGINE_NAMES
from tensa.engines.results_doc import ResultsDocument
from tensa.engines.study_doc import Disturbance


class CaseChoice(BaseModel):
    """A value the case has for an option."""

    model_config = ConfigDict(extra="forbid")

    value: int | str = Field(description="What the request takes.")
    label: str = Field(description="What it is in the case.")


class AnalysisCell(BaseModel):
    """One column of the rows an option takes."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(description="The column's wire name.")
    label: str = Field(description="The column's human-readable label.")
    kind: str = Field(description="number, text or key.")
    unit: str = Field(description="The unit, empty when the value has none.")
    required: bool = Field(description="Whether every row must hold it.")
    choices: tuple[str, ...] = Field(description="The allowed values; empty when any will do.")
    elements: tuple[str, ...] = Field(description="The kinds of element a key names.")
    help: str = Field(description="When a row needs it and what it means.")
    choice_labels: dict[str, str] = Field(description="Each choice as a person reads it.")
    typical: Any = Field(description="A usual value to begin from; offered, never used by itself.")


class RequiredWith(BaseModel):
    """The values of another option of the same list with which this one is required."""

    model_config = ConfigDict(extra="forbid")

    option: str = Field(description="The name of the other option.")
    values: tuple[str, ...] = Field(description="Its values that need this one.")


class AnalysisOption(BaseModel):
    """One option a client can draw a form control from."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(description="The option's wire name.")
    label: str = Field(description="The option's human-readable label.")
    kind: str = Field(description="The control kind, from OptionKind.")
    unit: str = Field(description="The unit, empty when the value has none.")
    default: Any = Field(description="The value used when the option is omitted.")
    required: bool = Field(description="Whether the caller must supply a value.")
    required_with: RequiredWith | None = Field(
        description="A choice with which the option is required, null where there is none.",
    )
    minimum: float | None = Field(description="The inclusive lower bound, when there is one.")
    maximum: float | None = Field(description="The inclusive upper bound, when there is one.")
    choices: tuple[str, ...] = Field(description="The allowed values of a choice option.")
    help: str = Field(description="What the option changes and what omission means.")
    columns: tuple[AnalysisCell, ...] = Field(description="The columns of a rows option.")
    elements: tuple[str, ...] = Field(
        description="The kinds of element a key or keys option names, as elements of the listing has them."
    )
    step_minutes: int | None = Field(
        description="For a list of numbers that is one day of steps this long: it takes that many "
        "values. Null where any number of them fits.",
    )
    typical: Any = Field(
        description="A usual value to begin from. It is offered and never used where the option is left out.",
    )
    choice_labels: dict[str, str] = Field(
        description="Each choice as a person reads it; the request takes the choice."
    )
    case_choices: list[CaseChoice] = Field(
        description="What the open case has for the option: its areas to choose from, or the elements the option has to hold. Empty where any value fits.",
    )
    from_case: str = Field(
        description="What rows the case can give (POST /sessions/{id}/analyses/rows); empty where it gives none.",
    )
    rows_of: tuple[str, ...] = Field(
        description="The kinds of element those rows are made for, one each; empty where they are of the whole case.",
    )


class AnalysisEngine(BaseModel):
    """One engine's availability and private options for an analysis."""

    model_config = ConfigDict(extra="forbid")

    engine: str = Field(description="The engine's registry name.")
    available: bool = Field(description="Whether this server can start the engine and has the study.")
    reason: str | None = Field(description="Why it is unavailable, including an install command when relevant.")
    options: list[AnalysisOption] = Field(description="Options only this engine takes.")
    choices: dict[str, list[str]] = Field(
        default_factory=dict,
        description=(
            "The choices this engine has of an option all engines share, by option name. An "
            "option that is not here is one it has every choice of; a run with another choice "
            "is refused before it starts."
        ),
    )


class SuggestedValue(BaseModel):
    """A value that can be taken for a place, and where it comes from. It is never put in the
    case by itself."""

    model_config = ConfigDict(extra="forbid")

    value: bool | int | float | str = Field(description="The value, in the unit of the place.")
    source: str = Field(description="Where it comes from: another element of the case, or a reference.")


class FillChoice(BaseModel):
    """The one value a place takes, where it is a choice and not a number."""

    model_config = ConfigDict(extra="forbid")

    value: bool | str = Field(description="The value to send.")
    label: str = Field(description="What sending it does.")


class FillPlace(BaseModel):
    """One value of one element that an analysis waits for, and where it goes."""

    model_config = ConfigDict(extra="forbid")

    key: str = Field(description="The element's key, or system for a value of the whole case.")
    kind: Literal["system", "bus", "line", "transformer", "generator", "load"] = Field(
        description="The kind of element."
    )
    name: str = Field(description="The element as a person tells it from the others.")
    field: str = Field(description="The field's name in a fill request.")
    label: str = Field(description="What the field is called.")
    unit: str = Field(description="The unit the value is in; empty for one without.")
    sheet: str = Field(description="The sheet of TENSA's workbook the value goes on.")
    column: str = Field(description="The header of its column there.")
    why: str = Field(description="What the value is for; empty for one that is optional.")
    suggestion: SuggestedValue | None = Field(description="A value that can be taken, when there is one.")
    now: bool | int | float | str | None = Field(
        description="What the case has there, when it has a value that will not do."
    )
    choice: FillChoice | None = Field(
        default=None, description="The value it takes, for a place that takes no number."
    )


class AnalysisMissing(BaseModel):
    """One thing the case lacks for an analysis."""

    model_config = ConfigDict(extra="forbid")

    need: str = Field(description="The kind of data.")
    detail: str = Field(description="What the case lacks and how to add it.")
    id: str = Field(description="The name of the rule, one for each thing that can be missing.")
    enough: Literal["one", "all"] = Field(
        description="Whether one element with its values does, or all of them need theirs."
    )
    values: int = Field(description="The least number of values that meets it; 0 when no value does.")
    engines: list[str] = Field(
        description="The engines that wait for it; empty when every engine of the analysis does."
    )
    when: str = Field(description="What has to be asked for it to matter; empty when it always does.")
    settled_by: str = Field(
        description="The option of its engines that lets them run all the same once it is turned on; "
        "empty when there is none."
    )
    count: int = Field(description="How many places there are to fill in.")
    places: list[FillPlace] = Field(
        description="The places, in the listing of one analysis (?routine=) and in a refused run; "
        "empty in the listing of all of them."
    )


class AnalysisListEntry(BaseModel):
    """The listing of one analysis, independent of any engine implementation."""

    model_config = ConfigDict(extra="forbid")

    routine: str = Field(description="The routine's wire name.")
    label: str = Field(description="The routine's human-readable label.")
    group: str = Field(description="The group the run controls show it under.")
    description: str = Field(description="What the analysis calculates.")
    study: bool = Field(description="Whether it runs through run_routine.")
    ready: bool = Field(
        description="Whether the loaded case meets every requirement. The options that are "
        "``required`` are still to be given with the run."
    )
    missing: list[AnalysisMissing] = Field(description="Unmet requirements; empty when ready.")
    conditional: list[AnalysisMissing] = Field(
        description="What only some of its engines or some of its options wait for. It does not "
        "make the analysis unready."
    )
    assumed: list[AnalysisMissing] = Field(
        description="What the case does not say, and what is taken in its place."
    )
    comparable: bool = Field(description="Whether two engines' answers can be compared.")
    options: list[AnalysisOption] = Field(description="Options accepted by every listed engine.")
    takes: tuple[str, ...] = Field(
        description="What a request can hold beside options: load_model, disturbances."
    )
    result: str = Field(description="Where in an outcome's document the answer is.")
    engines: list[AnalysisEngine] = Field(description="The engines in the analysis table's order.")
    summary: list[dict[str, Any]] = Field(description="Summary columns of a study; empty otherwise.")
    tables: list[dict[str, Any]] = Field(description="Result tables of a study; empty otherwise.")
    curves: list[dict[str, Any]] = Field(description="Curve declarations of a study; empty otherwise.")


class AnalysisElements(BaseModel):
    """The elements of one kind in the open case."""

    model_config = ConfigDict(extra="forbid")

    count: int = Field(description="How many there are.")
    first: list[str] = Field(
        description="The keys of the first ones. GET /sessions/{id}/keys lists them all."
    )


class AnalysisDisturbance(BaseModel):
    """One kind of disturbance and the fields it takes."""

    model_config = ConfigDict(extra="forbid")

    kind: str = Field(description="The value of the disturbance's kind.")
    text: str = Field(description="What it does.")
    elements: tuple[str, ...] = Field(description="The kinds of element it acts on; empty for any.")
    required: tuple[str, ...] = Field(description="The fields it needs.")
    optional: tuple[str, ...] = Field(description="The fields it can have.")


class AnalysisListResponse(BaseModel):
    """The answer of GET /sessions/{id}/analyses."""

    model_config = ConfigDict(extra="forbid")

    analyses: list[AnalysisListEntry] = Field(description="Every analysis, in contract table order.")
    elements: dict[str, AnalysisElements] = Field(
        description="What keys the case has, by the kind of element an option names."
    )
    areas: list[int] = Field(description="The area numbers of the case's buses.")
    disturbances: list[AnalysisDisturbance] = Field(
        description="The kinds of disturbance a time-domain run takes, with their fields."
    )
    can_fill: bool = Field(
        description="Whether POST /sessions/{id}/analyses/fill can put values into the case, which it always can."
    )
    can_fill_reason: str | None = Field(description="Always null.")


class FillRequest(BaseModel):
    """The body of POST /sessions/{id}/analyses/fill."""

    model_config = ConfigDict(extra="forbid")

    values: dict[str, dict[str, bool | int | float | str]] = Field(
        min_length=1,
        description="The values by the key of the element and the name of the field, each in the "
        "unit of its place. All are taken or none.",
        examples=[{"gen:1-1": {"cost_c1": 20.0, "p_min_mw": 0.0, "p_max_mw": 250.0}}],
    )
    routine: str | None = Field(
        default=None, description="Answer the readiness of this analysis alone, with its places."
    )


class FilledValueOut(BaseModel):
    """One value that was put in the case."""

    model_config = ConfigDict(extra="forbid")

    key: str = Field(description="The element's key.")
    field: str = Field(description="The field.")
    value: bool | int | float | str = Field(description="The value it has now.")
    before: bool | int | float | str | None = Field(description="What it was; null for nothing.")


class FillResponse(BaseModel):
    """What a fill did, and the readiness of the analyses after it."""

    model_config = ConfigDict(extra="forbid")

    filled: list[FilledValueOut] = Field(description="Every value that was put in the case.")
    reset: bool = Field(
        description="Whether something had run on the case. What it found is of the case as it was "
        "before the values: run it again. The edits and the disturbances stay."
    )
    readiness: AnalysisListResponse = Field(description="The listing of the analyses, as it is now.")
    job_id: str | None = Field(default=None, description="The job this ran as.")


def _unknown_engine(engine: str) -> str:
    return f"unknown engine {engine!r}; the engines are {', '.join(ENGINE_NAMES)}"


class AnalysisRunRequest(BaseModel):
    """The body of POST /sessions/{id}/analyses."""

    model_config = ConfigDict(extra="forbid")

    routine: str = Field(description="The analysis to run.")
    engines: list[str] = Field(min_length=1, description="Engines to run, in outcome order.")
    options: dict[str, Any] = Field(default_factory=dict, description="Options common to every engine.")
    engine_options: dict[str, dict[str, Any]] = Field(
        default_factory=dict, description="Options for one named engine."
    )
    load_model: Literal["impedance", "power"] | None = Field(
        default=None, description="The load model of an eigenvalue or time-domain run."
    )
    disturbances: list[Disturbance] | None = Field(
        default=None,
        description="What acts in a time-domain run; null keeps the open case's events and disturbances.",
    )
    tolerances: Tolerances = Field(
        default_factory=Tolerances, description="Tolerances of the comparisons."
    )

    @model_validator(mode="after")
    def _check_request(self) -> AnalysisRunRequest:
        if len(set(self.engines)) != len(self.engines):
            raise ValueError("an engine is named twice")
        for engine in self.engines:
            if engine not in ENGINE_NAMES:
                raise ValueError(_unknown_engine(engine))
        for engine in self.engine_options:
            if engine not in self.engines:
                raise ValueError(
                    f"engine_options names {engine!r}, which was not asked to run; its keys are "
                    f"among the engines of the request: {', '.join(self.engines)}"
                )
        return self


class AnalysisRowsRequest(BaseModel):
    """The body of POST /sessions/{id}/analyses/rows."""

    model_config = ConfigDict(extra="forbid")

    routine: str = Field(description="The analysis the rows are for.")
    option: str = Field(description="Its option of kind rows.")
    keys: list[str] | None = Field(
        default=None,
        description="The elements to make a row for; null is every one in service of the kinds in rows_of.",
    )


class AnalysisRowsResponse(BaseModel):
    """Rows to begin from, made of what the case holds."""

    model_config = ConfigDict(extra="forbid")

    rows: list[dict[str, Any]] = Field(
        description="A row each, with every column of the option; null where the case and the usual values have nothing."
    )
    notes: list[str] = Field(description="What was worked out, and what still has to be given.")


class EnginesStartRequest(BaseModel):
    """The body of POST /sessions/{id}/analyses/engines."""

    model_config = ConfigDict(extra="forbid")

    engines: list[str] = Field(min_length=1, description="Engines to start.")

    @model_validator(mode="after")
    def _check_request(self) -> EnginesStartRequest:
        for engine in self.engines:
            if engine not in ENGINE_NAMES:
                raise ValueError(_unknown_engine(engine))
        return self


class EnginesStartResponse(BaseModel):
    """Which engines are started, and why another is not."""

    started: list[str] = Field(description="Engines whose worker runs, or is starting now.")
    not_started: dict[str, str] = Field(
        description="Why an engine is not started, by its name; a run says the same."
    )


class AnalysisOutcome(BaseModel):
    """One engine's result or problem."""

    model_config = ConfigDict(extra="forbid")

    engine: str = Field(description="The engine's registry name.")
    ran: bool = Field(description="Whether the engine produced a results document.")
    seconds: float = Field(
        description="Wall-clock seconds the engine took to read the case and calculate."
    )
    start_seconds: float = Field(
        default=0.0,
        description="Seconds this run waited before that for the engine to start, which it does "
        "once in a session. Zero where it had started.",
    )
    document: ResultsDocument | None = Field(description="The results document, or null on failure.")
    result: dict[str, Any] | None = Field(
        default=None,
        description="The same answer as the engine's own route gives it, by the idx of the elements: "
        "what `POST /sessions/{id}/pflow` answers for a power flow and `POST /sessions/{id}/eig` for "
        "an eigenvalue analysis. Null for the others.",
    )
    problem: dict[str, Any] | None = Field(
        description="The failure's status, category, detail and recovery, or null on success."
    )
    notes: list[str] = Field(
        description="Everything the exchange or run could not represent. Where the status of the "
        "document is not completed, or out_of_step is given, the first says so in words."
    )
    out_of_step: OutOfStep | None = Field(
        default=None,
        description="Where the rotors of two machines of one network were first half a turn apart "
        "in a time-domain run, by one rule for every engine. Null where they stayed in step.",
    )


class EngineUnsolved(BaseModel):
    """An engine that ran and found no solution."""

    model_config = ConfigDict(extra="forbid")

    engine: str = Field(description="The engine's registry name.")
    status: str = Field(description="What the engine says of it.")


class AnalysisRunResponse(BaseModel):
    """The answer of POST /sessions/{id}/analyses."""

    model_config = ConfigDict(extra="forbid")

    routine: str = Field(description="The routine that ran.")
    outcomes: list[AnalysisOutcome] = Field(description="One outcome per requested engine, in request order.")
    unsolved: list[EngineUnsolved] = Field(
        description="The engines that ran and found no solution. They are in no comparison."
    )
    comparisons: list[dict[str, Any]] = Field(
        description="Each solution after the first compared with the first."
    )


class AnalysisSoFarResponse(AnalysisRunResponse):
    """The answers a run that is still going has already."""

    outcomes: list[AnalysisOutcome] = Field(
        description="The outcomes of the engines that have answered, in request order."
    )
    waiting: list[str] = Field(description="The engines that have not answered yet.")


__all__ = [
    "AnalysisEngine",
    "AnalysisListEntry",
    "AnalysisListResponse",
    "AnalysisMissing",
    "EngineUnsolved",
    "FillPlace",
    "FillRequest",
    "FillResponse",
    "FilledValueOut",
    "SuggestedValue",
    "AnalysisOption",
    "AnalysisOutcome",
    "AnalysisRowsRequest",
    "AnalysisRowsResponse",
    "AnalysisRunRequest",
    "AnalysisRunResponse",
    "AnalysisSoFarResponse",
    "CaseChoice",
]
