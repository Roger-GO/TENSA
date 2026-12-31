"""The engines the server can run an analysis on: ``GET /engines``."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class EngineFormats(BaseModel):
    """The case file formats an engine's own package has a part in."""

    read: list[str] = Field(
        ...,
        description=(
            "Always empty: a case file is read by TENSA, whatever engine runs on it. "
            "``POST /sessions/{id}/case`` has the formats."
        ),
    )
    write: list[str] = Field(
        ...,
        description=(
            "The formats of ``GET /export-formats`` that the engine's own package writes. "
            "Empty for an engine that is not available."
        ),
    )


class EngineCapabilities(BaseModel):
    """What one engine can do, as ``GET /engines`` reports it (spec section 7)."""

    name: str = Field(
        ...,
        description="The engine's name (``andes``, ``sienna``, ``pandapower``, ``veragrid``).",
    )
    available: bool = Field(
        ...,
        description="Whether an analysis can run on the engine here.",
    )
    unavailable_reason: str | None = Field(
        ...,
        description="Why the engine cannot run, or null when it can.",
    )
    slow_start: bool = Field(
        default=False,
        description=(
            "Whether the engine takes long and gigabytes of memory to start (Sienna, "
            "which starts Julia), so that a client starts it for a run and not ahead of one."
        ),
    )
    slow_reason: str | None = Field(
        default=None,
        description=(
            "Why the first run of each kind takes minutes here where it need not, with the "
            "command that makes it quick (Sienna without its compiled Julia modules), or null."
        ),
    )
    versions: dict[str, str] = Field(
        ...,
        description=(
            "The versions the engine runs with, by package (``andes`` for the ANDES "
            "engine). Empty for an engine that is not available."
        ),
    )
    formats: EngineFormats = Field(..., description="The case files the engine's own package writes.")
    routines: list[str] = Field(
        ...,
        description=(
            "The routines the engine runs (``pflow``, ``tds``, ``eig``, ``cpf``, ``se``). "
            "A routine an engine lacks is absent here and refused with a 409 that names "
            "the engines that have it."
        ),
    )
    routine_options: dict[str, dict[str, Any]] = Field(
        default_factory=dict,
        description=(
            "Per routine, what the engine takes where the engines differ, "
            "so a client offers only that: for ``tds``, whether runs "
            "stream (``streaming``) and can be aborted (``abort``), the "
            "disturbance kinds it takes (``disturbances``: ``branch_trip``, "
            "``bus_fault``, ``gen_trip``) and its options with their values "
            "(``options``: ``load_model``). ``fields`` names the fields of the request that not "
            "every engine takes; ``pflow`` among those of an analysis is the settings of the power "
            "flow it starts from. Empty for an engine that is not available."
        ),
    )
    ops: list[str] = Field(
        ...,
        description="Every calculation the engine has, by the name of its worker op, sorted. Empty for an engine that is not available.",
    )


class EngineList(BaseModel):
    """Response shape for ``GET /engines``."""

    engines: list[EngineCapabilities] = Field(
        ...,
        description="Every engine the server knows, available or not, in a fixed order.",
    )
