"""Request and response models of the analyses API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from tensa.api.schemas.compare import Tolerances
from tensa.engines.ops import ENGINE_NAMES
from tensa.engines.results_doc import ResultsDocument
from tensa.engines.study_doc import Disturbance


class AnalysisOption(BaseModel):
    """One option a client can draw a form control from."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(description="The option's wire name.")
    label: str = Field(description="The option's human-readable label.")
    kind: str = Field(description="The control kind, from OptionKind.")
    unit: str = Field(description="The unit, empty when the value has none.")
    default: Any = Field(description="The value used when the option is omitted.")
    required: bool = Field(description="Whether the caller must supply a value.")
    minimum: float | None = Field(description="The inclusive lower bound, when there is one.")
    maximum: float | None = Field(description="The inclusive upper bound, when there is one.")
    choices: tuple[str, ...] = Field(description="The allowed values of a choice option.")
    help: str = Field(description="What the option changes and what omission means.")
    columns: tuple[dict[str, Any], ...] = Field(description="The columns of a rows option.")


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
    engines: list[AnalysisEngine] = Field(description="The engines in the analysis table's order.")
    summary: list[dict[str, Any]] = Field(description="Summary columns of a study; empty otherwise.")
    tables: list[dict[str, Any]] = Field(description="Result tables of a study; empty otherwise.")
    curves: list[dict[str, Any]] = Field(description="Curve declarations of a study; empty otherwise.")


class AnalysisListResponse(BaseModel):
    """The answer of GET /sessions/{id}/analyses."""

    model_config = ConfigDict(extra="forbid")

    analyses: list[AnalysisListEntry] = Field(description="Every analysis, in contract table order.")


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
                raise ValueError(f"unknown engine {engine!r}")
        for engine in self.engine_options:
            if engine not in self.engines:
                raise ValueError(f"engine_options names {engine!r}, which was not asked to run")
        if self.load_model is not None and self.routine not in ("eig", "tds"):
            raise ValueError("load_model belongs to eig and tds")
        if self.disturbances is not None and self.routine != "tds":
            raise ValueError("disturbances belong to tds")
        return self


class EnginesStartRequest(BaseModel):
    """The body of POST /sessions/{id}/analyses/engines."""

    model_config = ConfigDict(extra="forbid")

    engines: list[str] = Field(min_length=1, description="Engines to start.")

    @model_validator(mode="after")
    def _check_request(self) -> EnginesStartRequest:
        for engine in self.engines:
            if engine not in ENGINE_NAMES:
                raise ValueError(f"unknown engine {engine!r}")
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
    notes: list[str] = Field(description="Everything the exchange or run could not represent.")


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
    "AnalysisRunRequest",
    "AnalysisRunResponse",
    "AnalysisSoFarResponse",
]
