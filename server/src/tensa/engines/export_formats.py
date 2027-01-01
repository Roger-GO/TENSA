"""The files a case can be exported to, as data (section 8 of analyses.md)."""

from __future__ import annotations

from dataclasses import dataclass

from tensa.engines.registry import engine_unavailable_reason

_NETWORK = "Network, loads, shunts and generators"
_DYNAMICS = "Dynamic models"
_EVENTS = "Events of the case"
_COSTS = "Generation costs"
_LIMITS = "Voltage and power limits"
_SERIES = "Time series"
_LAYOUT = "Diagram layout"
_ANGLES = "Angle limits of branches"

#: The parts of a case ``doc_raw.beyond_the_network`` names, as the formats list them.
EXPORT_PARTS = {
    "dynamics": _DYNAMICS,
    "events": _EVENTS,
    "series": _SERIES,
    "costs": _COSTS,
    "angle_limits": _ANGLES,
}


@dataclass(frozen=True)
class ExportFormat:
    """One format: what it holds, which engines read it and which engine writes it."""

    format: str
    label: str
    extensions: tuple[str, ...]
    read_by: tuple[str, ...]
    keeps: tuple[str, ...]
    leaves_out: tuple[str, ...]
    #: The engine whose package writes the file, where that is not TENSA itself.
    written_by: str | None = None
    #: Whether the writer names every loss itself, with the elements it concerns.
    says_losses: bool = False

    def unavailable_reason(self) -> str | None:
        """Why this installation cannot write the format, or ``None`` when it can."""
        return None if self.written_by is None else engine_unavailable_reason(self.written_by)


EXPORT_FORMATS: tuple[ExportFormat, ...] = (
    ExportFormat(
        "tensa", "TENSA workbook", (".xlsx",), (),
        (_NETWORK, _LIMITS, _ANGLES, _COSTS, _DYNAMICS, _EVENTS, _SERIES, _LAYOUT), (),
    ),
    ExportFormat(
        "xlsx", "ANDES workbook", (".xlsx",), ("andes",),
        (_NETWORK, _LIMITS, _ANGLES, _COSTS, _DYNAMICS, _EVENTS, _LAYOUT), (_SERIES,), "andes",
    ),
    ExportFormat(
        "andes-json", "ANDES JSON", (".json",), ("andes",),
        (_NETWORK, _LIMITS, _ANGLES, _COSTS, _DYNAMICS, _EVENTS, _LAYOUT), (_SERIES,), "andes",
    ),
    ExportFormat(
        "psse", "PSS/E RAW and DYR", (".raw", ".dyr"), ("andes", "sienna", "veragrid"),
        (_NETWORK, _LIMITS, _DYNAMICS, _LAYOUT), (_EVENTS, _COSTS, _ANGLES, _SERIES),
    ),
    ExportFormat(
        "matpower", "MATPOWER", (".m",), ("andes", "sienna", "pandapower", "veragrid"),
        (_NETWORK, _LIMITS, _ANGLES, _COSTS), (_DYNAMICS, _EVENTS, _SERIES, _LAYOUT),
    ),
    ExportFormat(
        "pandapower", "pandapower network", (".json",), ("pandapower",),
        (_NETWORK, _LIMITS, _COSTS), (_DYNAMICS, _EVENTS, _ANGLES, _SERIES, _LAYOUT), "pandapower",
        says_losses=True,
    ),
    ExportFormat(
        "veragrid", "VeraGrid grid", (".veragrid",), ("veragrid",),
        (_NETWORK, _LIMITS, _ANGLES, _COSTS, _DYNAMICS, _SERIES), (_EVENTS, _LAYOUT), "veragrid",
    ),
    # The metadata and, for a case with profiles, the series are in files of their own beside it.
    ExportFormat(
        "sienna", "Sienna system", (".json", "_metadata.json", "_time_series_storage.h5"), ("sienna",),
        (_NETWORK, _LIMITS, _ANGLES, _COSTS, _DYNAMICS, _EVENTS, _SERIES), (_LAYOUT,), "sienna",
        says_losses=True,
    ),
    ExportFormat(
        "tensa-case", "TENSA case document", (".tensa.json",), (),
        (_NETWORK, _LIMITS, _ANGLES, _COSTS, _DYNAMICS, _EVENTS, _SERIES), (_LAYOUT,),
    ),
)


_BY_NAME = {item.format: item for item in EXPORT_FORMATS}


def export_format(name: str) -> ExportFormat:
    """The row of ``name``; an unknown format raises ``KeyError``."""
    return _BY_NAME[name]


__all__ = ["EXPORT_FORMATS", "EXPORT_PARTS", "ExportFormat", "export_format"]
