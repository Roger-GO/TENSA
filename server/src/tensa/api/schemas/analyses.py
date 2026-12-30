"""Request and response models of the analyses API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from tensa.api.schemas.compare import Tolerances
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


class AnalysisMissing(BaseModel):
    """One case requirement that is not met."""

    model_config = ConfigDict(extra="forbid")

    need: str = Field(description="The requirement's name.")
    detail: str = Field(description="What the case lacks and how to add it.")


class AnalysisListEntry(BaseModel):
    """The listing of one analysis, independent of any engine implementation."""

    model_config = ConfigDict(extra="forbid")

    routine: str = Field(description="The routine's wire name.")
    label: str = Field(description="The routine's human-readable label.")
    group: str = Field(description="The group the run controls show it under.")
    description: str = Field(description="What the analysis calculates.")
    study: bool = Field(description="Whether it runs through run_routine.")
    ready: bool = Field(description="Whether the loaded case meets every requirement.")
    missing: list[AnalysisMissing] = Field(description="Unmet requirements; empty when ready.")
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
    seconds: float = Field(description="Wall-clock seconds spent on this outcome.")
    document: ResultsDocument | None = Field(description="The results document, or null on failure.")
    problem: dict[str, Any] | None = Field(
        description="The failure's status, category, detail and recovery, or null on success."
    )
    notes: list[str] = Field(
        description="Everything the exchange or run could not represent. Where the status of the "
        "document is not completed, the first says why the run ended."
    )


class AnalysisRunResponse(BaseModel):
    """The answer of POST /sessions/{id}/analyses."""

    model_config = ConfigDict(extra="forbid")

    routine: str = Field(description="The routine that ran.")
    outcomes: list[AnalysisOutcome] = Field(description="One outcome per requested engine, in request order.")
    comparisons: list[dict[str, Any]] = Field(
        description="Each running outcome after the first compared with the first that ran."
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
    "AnalysisOption",
    "AnalysisOutcome",
    "AnalysisRowsRequest",
    "AnalysisRowsResponse",
    "AnalysisRunRequest",
    "AnalysisRunResponse",
    "AnalysisSoFarResponse",
    "CaseChoice",
]
