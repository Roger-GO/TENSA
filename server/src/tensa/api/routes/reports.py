"""Report endpoints (Unit 4 of the v2.0 plan; Unit 6 widened to ``eig``).

Hosts ``GET /sessions/{id}/report?routine={pflow|tds|eig}`` which
renders a human-readable plain-text report plus a structured table
list ready for LaTeX serialisation on the frontend.

Routines:

- ``pflow`` — requires a converged power-flow result (409 otherwise).
- ``tds`` — requires a completed TDS run (409 otherwise).
- ``eig`` — requires ``EIG.run()`` to have populated ``EIG.mu`` /
  ``EIG.As`` (409 otherwise). Added in Unit 6.

The structured table parser is best-effort — for any section the
parser can't recognise the frontend falls back to the verbatim plain
text. Per the plan's KTD: don't gate the endpoint on parser
completeness, the verbatim text is the source of truth.
"""

from __future__ import annotations

from enum import StrEnum

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from tensa.api.calculation import calculate, payload_dict
from tensa.api.error_mapping import map_worker_error
from tensa.api.schemas import ProblemDetails
from tensa.api.schemas.engine_choice import RanInAnEngine, RunEngineQuery
from tensa.core.session import WorkerError

router = APIRouter()


# ---- request / response schemas -------------------------------------------


class ReportRoutineEnum(StrEnum):
    """Routines that can be reported."""

    PFLOW = "pflow"
    TDS = "tds"
    EIG = "eig"


class ReportTableModel(BaseModel):
    """One tabular block of a routine's report.

    Matches :class:`tensa.core.report.ReportTable` 1:1. Each row's
    length always matches ``headers`` — the wrapper-side parser pads /
    truncates so the frontend's renderer doesn't have to think about
    ragged rows.
    """

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., description="Section title (e.g., ``BUS DATA``).")
    headers: list[str] = Field(..., description="Column names, in order.")
    rows: list[list[str]] = Field(
        ...,
        description=(
            "Rows of stringified cell values. Numeric columns are pre-formatted "
            "by the wrapper so the frontend can render verbatim without locale "
            "issues."
        ),
    )


class ReportStructured(BaseModel):
    """Structured-table envelope. Empty ``tables`` is valid — the frontend
    falls back to the plain-text view."""

    model_config = ConfigDict(extra="forbid")

    tables: list[ReportTableModel] = Field(
        default_factory=list,
        description=(
            "Best-effort parse of the plain-text report into tabular blocks. "
            "Empty when the parser couldn't recognise any sections; the "
            "``plain_text`` body remains the source of truth."
        ),
    )


class ReportResponse(RanInAnEngine):
    """Wire shape of ``GET /sessions/{id}/report``."""

    model_config = ConfigDict(extra="forbid")

    routine: ReportRoutineEnum = Field(
        ..., description="Echo of the requested routine."
    )
    plain_text: str = Field(
        ...,
        description=(
            "Report text — for ``pflow``, the file ANDES would "
            "have written to ``<case>_out.txt``; for ``tds``, "
            "``TDS.summary()``'s log output augmented with run statistics. "
            "It is ANDES's own text, except that the server's paths are taken "
            "out of it: the case file in the header reads relative to the "
            "workspace."
        ),
    )
    structured: ReportStructured = Field(
        ...,
        description="Structured tabular blocks parsed out of ``plain_text``.",
    )


# ---- helpers --------------------------------------------------------------


# ---- routes ---------------------------------------------------------------


@router.get(
    "/sessions/{session_id}/report",
    openapi_extra={"x-tensa-gui-location": "report-dialog"},
    operation_id="getReport",
    summary="Render a human-readable report from PFlow or TDS results.",
    response_model=ReportResponse,
    responses={
        404: {"model": ProblemDetails, "description": "Session not found or already closed."},
        409: {
            "model": ProblemDetails,
            "description": (
                "There is no such run of the case as it stands to report on: no converged "
                "power flow, no completed time-domain run or no eigenvalue analysis since "
                "the case was opened or last changed."
            ),
        },
        422: {
            "model": ProblemDetails,
            "description": (
                "The requested routine is outside the schema enum. "
                "Validation-layer rejection."
            ),
        },
        500: {
            "model": ProblemDetails,
            "description": (
                "ANDES's report writer failed. The detail carries the "
                "underlying ANDES error verbatim."
            ),
        },
    },
)
async def get_report(
    session_id: str,
    request: Request,
    routine: ReportRoutineEnum = Query(
        ...,
        description=(
            "Which routine to report on. ``pflow`` requires a converged "
            "power-flow result; ``tds`` requires a completed TDS run; "
            "``eig`` requires ``EIG.run()`` to have populated the "
            "eigenvalue vector."
        ),
    ),
    engine: RunEngineQuery = None,
) -> ReportResponse:
    """Produce a routine report and return ``{plain_text, structured}``.

    Routines: ``pflow``, ``tds``, ``eig``.
    """
    try:
        ran = await calculate(
            request, session_id, "generate_report", {"routine": routine.value}, engine=engine
        )
    except WorkerError as exc:
        raise map_worker_error(exc) from exc
    payload = payload_dict(ran, "generate_report")

    tables_raw = payload.get("tables") or []
    structured_tables = [
        ReportTableModel(
            title=str(t.get("title", "")),
            headers=[str(h) for h in (t.get("headers") or [])],
            rows=[[str(c) for c in row] for row in (t.get("rows") or [])],
        )
        for t in tables_raw
    ]
    return ReportResponse(
        engine=ran.engine,
        routine=routine,
        plain_text=str(payload.get("plain_text", "")),
        structured=ReportStructured(tables=structured_tables),
    )
