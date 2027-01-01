"""Response models for the fidelity route (spec section 8)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class FidelityEntry(BaseModel):
    """One element of the loaded case whose fidelity is not exact."""

    key: str = Field(
        description="The element's key, as GET /sessions/{id}/keys gives it."
    )
    model: str = Field(description="The TENSA kind of the dynamic model, e.g. TGOV1.")
    state: str = Field(
        description=(
            "The fidelity state: known-difference:<id>, unverified or unsupported. "
            "Elements that are exact are not listed."
        )
    )
    handling: str | None = Field(
        default=None,
        description="Only on an unsupported entry: what becomes of it in a run, dropped.",
    )
    reason: str | None = Field(
        default=None,
        description="Only on an unsupported entry: why the engine cannot hold the model.",
    )
    detail: str | None = Field(
        default=None,
        description="What the difference is: the register's summary of a known one, or the model a device is run as where the engine has none of its kind.",
    )


class FidelityReport(BaseModel):
    """The elements of the loaded case whose fidelity is not exact."""

    session_id: str = Field(description="The session this report is for.")
    engine: str = Field(description="The engine the states are of.")
    entries: list[FidelityEntry] = Field(
        description="One entry per element that is not exact, sorted by key."
    )
