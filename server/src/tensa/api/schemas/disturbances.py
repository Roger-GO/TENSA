"""Disturbances: ``POST /sessions/{id}/disturbances``."""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

# The wrapper-level discriminated-union types, used here as the request body.
# They are Pydantic v2 models already, so they slot into FastAPI request bodies
# directly.
from tensa.core.disturbance import AlterSpec, FaultSpec, ToggleSpec
from tensa.engines.study_doc import Disturbance

#: A disturbance as a client gives one: of an element by its model and idx, or one of a study
#: document, by the key of the element.
GivenDisturbance = Annotated[
    FaultSpec | ToggleSpec | AlterSpec | Disturbance, Field(discriminator="kind")
]


def worker_form(given: FaultSpec | ToggleSpec | AlterSpec | Disturbance) -> dict[str, Any]:
    """A disturbance as the worker and a snapshot take it: that of a study document by itself."""
    if isinstance(given, Disturbance):
        return {"neutral": given.model_dump(mode="json", exclude_none=True)}
    return given.model_dump()


class AddDisturbancesRequest(BaseModel):
    """Request body for ``POST /sessions/{id}/disturbances``.

    Accepts a list so a caller can register multiple disturbances in one
    request — useful for the v0.2 timeline editor that wants to commit a
    full study scenario at once. They act in the
    next run, whether or not something has run already.
    """

    model_config = ConfigDict(extra="forbid")

    disturbances: list[GivenDisturbance] = Field(
        ...,
        description=(
            "What happens in the next run, told apart by ``kind``. ``fault``, ``toggle`` and "
            "``alter`` name an element by its model and idx. The kinds of a study document "
            "(``bus_fault``, ``branch_trip``, ``branch_close``, ``gen_trip``, ``load_step``, "
            "``setpoint``, ``set``) name it by its key, with powers in MW and MVAr."
        ),
        min_length=1,
    )


class DisturbanceAck(BaseModel):
    """One entry in the response to ``POST /sessions/{id}/disturbances``."""

    kind: str = Field(..., description="The ``kind`` it was sent with.")
    idx: int | str = Field(
        ...,
        description=(
            "The idx the disturbance goes by."
        ),
    )


class AddDisturbancesResponse(BaseModel):
    """Response body for ``POST /sessions/{id}/disturbances``."""

    accepted: list[DisturbanceAck] = Field(
        ..., description="One ack entry per accepted disturbance, in input order."
    )
    job_id: str | None = Field(
        default=None,
        description=(
            "Job-registry id mirroring the disturbance-commit routine (kind "
            "``disturbance-commit``). One job covers the whole "
            "batch; ``null`` on legacy responses."
        ),
    )
