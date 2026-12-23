"""Request and response models of the export of a case to an engine's format."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class ExportFormatOut(BaseModel):
    """One format a case can be written in."""

    model_config = ConfigDict(extra="forbid")

    format: str = Field(description="The format's name, as an export request gives it.")
    label: str = Field(description="The format's name for a reader.")
    extensions: list[str] = Field(description="The files' extensions, one for each file.")
    read_by: list[str] = Field(description="The engines that open the file.")
    available: bool = Field(description="Whether this installation can write it.")
    reason: str | None = Field(description="Why it cannot, with what to install; null when it can.")
    keeps: list[str] = Field(description="What of a case the files hold.")
    leaves_out: list[str] = Field(description="What of a case they have no place for.")


class ExportFormatsResponse(BaseModel):
    """Response of ``GET /export-formats``."""

    formats: list[ExportFormatOut] = Field(description="Every format, in a fixed order.")


class ExportCaseRequest(BaseModel):
    """Body of ``POST /sessions/{id}/export``."""

    model_config = ConfigDict(extra="forbid")

    format: str = Field(description="A format of ``GET /export-formats``.")
    filename: str = Field(
        min_length=1,
        max_length=512,
        description="Where to write in the workspace. The extension is added when it is left out; "
        "a format of two files writes the second beside the first.",
    )
    overwrite: bool = Field(default=False, description="Replace files that are there already.")


class ExportCaseResponse(BaseModel):
    """Response of ``POST /sessions/{id}/export``."""

    files: list[str] = Field(description="The files written, relative to the workspace.")
    notes: list[str] = Field(description="What of this case the files do not hold as it was.")


__all__ = ["ExportCaseRequest", "ExportCaseResponse", "ExportFormatOut", "ExportFormatsResponse"]
