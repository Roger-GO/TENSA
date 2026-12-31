"""The request and answer of ``POST /sessions/{id}/tds/in-step``."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from tensa.api.schemas.tds import TdsTraces
from tensa.engines.in_step import OutOfStep


class InStepRequest(BaseModel):
    """The rotor angles of a run, as the engine that ran names them."""

    model_config = ConfigDict(extra="forbid")

    engine: str = Field(..., description="The engine that ran, which names the series.")
    traces: TdsTraces = Field(
        ..., description="The run's rotor angles, in radians. Other series are not read."
    )


class InStepResponse(BaseModel):
    """Where the machines of a run fell out of step, if they did."""

    out_of_step: OutOfStep | None = Field(
        ...,
        description=(
            "Where the rotors of two machines of one network were first half a turn apart, by "
            "the rule of ``POST /sessions/{id}/analyses``. Null where they stayed in step, and "
            "where fewer than two angles were sent."
        ),
    )
