"""The per-session state of the pandapower analysis engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from tensa.core.errors import NoCaseLoadedError
from tensa.engines.case_doc import CaseDocument
from tensa.engines.pandapower.network import BuiltNetwork


@dataclass
class PandapowerState:
    """The loaded document, its net, load notes and the most recent run."""

    workspace: str | None = None
    session_id: str | None = None
    owner_pid: int | None = None
    document: CaseDocument | None = None
    #: The case as it was handed over; `document` has it as it runs.
    given: CaseDocument | None = None
    built: BuiltNetwork | None = None
    notes: list[str] = field(default_factory=list)
    last_run: dict[str, Any] | None = None

    def require_built(self) -> BuiltNetwork:
        """The loaded net, or the same refusal as the other engine states."""
        if self.built is None:
            raise NoCaseLoadedError("no case is loaded; call load_exchange first")
        return self.built
