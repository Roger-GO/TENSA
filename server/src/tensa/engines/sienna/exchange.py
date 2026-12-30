"""A Sienna session's case for the engines of an analysis."""

from __future__ import annotations

from typing import Any

from tensa.engines.exchange import Exchange, as_disturbance, fingerprint
from tensa.engines.sienna.state import SiennaState


def export_exchange(state: SiennaState) -> dict[str, Any]:
    """The open case, read off the session without changing it."""
    document = state.case_document()
    case_path = state.case_document_parts()[5]
    folder = case_path.parent if case_path is not None else state._workspace  # noqa: SLF001
    return Exchange(
        document=document.model_dump(mode="json", by_alias=True),
        held=None,
        fingerprint=fingerprint(document),
        # A Sienna run goes through what the session added; the event records of a
        # .dyr file act in no Sienna run, and the load report says so.
        leave_out_unsupported=state._on_unsupported == "drop",  # noqa: SLF001
        acting=[as_disturbance(item.neutral) for item in state._pending_disturbances],  # noqa: SLF001
        case_path=str(case_path) if case_path is not None else None,
        folder=str(folder) if folder is not None else None,
    ).as_dict()


__all__ = ["export_exchange"]
