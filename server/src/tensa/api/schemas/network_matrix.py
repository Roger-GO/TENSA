"""Response models for the network matrix route."""

from __future__ import annotations

from pydantic import BaseModel, Field

from tensa.api.schemas.engine_choice import RanInAnEngine


class NetworkMatrixBusSchema(BaseModel):
    """One bus of a matrix axis, with its key."""

    bus: int = Field(description="Bus number.")
    key: str = Field(
        description="The bus's key, as GET /sessions/{id}/keys gives it."
    )


class NetworkMatrixArcSchema(BaseModel):
    """One arc of a matrix axis, with the keys of its branches."""

    from_bus: int = Field(alias="from", description="Bus number of the arc's from end.")
    to_bus: int = Field(alias="to", description="Bus number of the arc's to end.")
    keys: list[str] = Field(
        description=(
            "The key of every branch on this arc, as GET /sessions/{id}/keys "
            "gives them; parallel circuits share an arc."
        )
    )


class NetworkMatrixEntrySchema(BaseModel):
    """One nonzero of a complex matrix (ybus), as the ANDES ybus entry."""

    row: int = Field(description="Row of the entry, from 0.")
    col: int = Field(description="Column of the entry, from 0.")
    re: float = Field(description="Real part, in per unit on the system base.")
    im: float = Field(description="Imaginary part, in per unit on the system base.")


class NetworkMatrixResponse(RanInAnEngine):
    """One network matrix of the loaded case."""

    kind: str = Field(description="ptdf, lodf, ybus, incidence, or another the engine has.")
    n_rows: int = Field(description="Number of rows of the matrix.")
    n_cols: int = Field(description="Number of columns of the matrix.")
    n_entries: int = Field(
        description="n_rows times n_cols for a real matrix; the nonzero count for a complex one."
    )
    complex_: bool = Field(alias="complex", description="True for the complex kinds, such as ybus.")
    base_mva: float = Field(description="The system MVA base the per-unit values are on.")
    rows: list[NetworkMatrixBusSchema] | list[NetworkMatrixArcSchema] = Field(
        description="Row axis: a list of buses (ybus) or of branches (ptdf, lodf, incidence)."
    )
    cols: list[NetworkMatrixBusSchema] | list[NetworkMatrixArcSchema] = Field(
        description="Column axis: a list of buses (ptdf, ybus, incidence) or of branches (lodf)."
    )
    ref_buses: list[str] | None = Field(
        default=None,
        description="Keys of the reference buses the matrix was built against; absent where it has none.",
    )
    distributed_slack: bool = Field(description="Always false; no distributed slack is applied.")
    values: list[list[float | None]] | None = Field(
        default=None,
        description="The matrix, row by row, for a real kind; absent for a complex one. "
        "Null where an outage has no factor.",
    )
    entries: list[NetworkMatrixEntrySchema] | None = Field(
        default=None,
        description="The nonzero entries of a complex kind; absent for a real one.",
    )
    notes: list[str] = Field(
        default_factory=list,
        description="What to know of the values, such as the circuits that share a row.",
    )
