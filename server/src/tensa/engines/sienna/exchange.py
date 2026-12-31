"""A Sienna session's case for the engines of an analysis."""

from __future__ import annotations

from typing import Any

from tensa.engines.exchange import Exchange, fingerprint
from tensa.engines.language.held import as_dict
from tensa.engines.sienna.state import SiennaState


def export_exchange(state: SiennaState) -> dict[str, Any]:
    """The open case, read off the session without changing it."""
    document = state.case_document()
    case_path = state._case_path  # noqa: SLF001
    folder = case_path.parent if case_path is not None else state._workspace  # noqa: SLF001
    acting, acting_notes = state.acting()
    return Exchange(
        document=document.model_dump(mode="json", by_alias=True),
        held=as_dict(state.held),
        fingerprint=fingerprint(document),
        leave_out_unsupported=state._on_unsupported == "drop",  # noqa: SLF001
        acting=acting,
        acting_notes=acting_notes,
        case_path=str(case_path) if case_path is not None else None,
        folder=str(folder) if folder is not None else None,
    ).as_dict()


__all__ = ["export_exchange"]
