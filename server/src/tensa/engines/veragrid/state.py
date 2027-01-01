"""The case held by one VeraGrid side session."""

from __future__ import annotations

from dataclasses import dataclass, field
from importlib import import_module
from typing import Any, cast

from tensa.core.errors import NoCaseLoadedError
from tensa.engines.case_doc import CaseDocument, validate_case_document
from tensa.engines.file_numbers import numbered_for_files
from tensa.engines.joined import Joined, join
from tensa.engines.language.running import as_it_runs
from tensa.engines.veragrid.grid import build_grid
from tensa.engines.veragrid.keymap import KeyMap


@dataclass
class VeraGridState:
    """One exchange, its document and the reusable steady-state grid.

    Eigenvalue and time-domain runs receive fresh grids because their RMS setup and
    events mutate the grid. A side session holds no user-facing open case.
    """

    workspace: str | None = None
    session_id: str | None = None
    owner_pid: int | None = None
    exchange: dict[str, Any] | None = None
    document: CaseDocument | None = None
    #: The case as it was handed over, and which of its buses a closed jumper makes one. The two
    #: above have it as it runs.
    given: CaseDocument | None = None
    joined: Joined | None = None
    grid: Any = None
    keys: KeyMap | None = None
    notes: list[str] = field(default_factory=list)

    def load_exchange(self, exchange: dict[str, Any]) -> dict[str, Any]:
        """Replace the held exchange and build its first steady-state grid."""
        given = validate_case_document(exchange["document"])
        # Everything but the file is made from the document as it runs, with the joined buses as one.
        document, joined = join(as_it_runs(given))
        held = exchange | {"document": document.model_dump(mode="json", by_alias=True)}
        grid, keys, notes = build_grid(held)
        self.given = given
        self.joined = joined
        self.exchange = held
        self.document = numbered_for_files(document)
        self.grid = grid
        self.keys = keys
        if joined is not None:
            notes = [*notes, *joined.notes]
        self.notes = notes
        return {
            "notes": list(notes),
            "dynamics_notes": list(keys.dynamics_notes),
            "left_out": list(keys.lacking),
        }

    def require(self) -> tuple[dict[str, Any], CaseDocument, Any, KeyMap]:
        if self.exchange is None or self.document is None or self.grid is None or self.keys is None:
            raise NoCaseLoadedError("no case has been handed to VeraGrid")
        return self.exchange, self.document, self.grid, self.keys

    def members(self, key: str) -> list[str]:
        """The buses of the case that a bus of the grid is, more than one behind a closed jumper."""
        return [key] if self.joined is None else self.joined.members(key)

    def fresh_grid(
        self, *, for_opf: bool = False, for_dc: bool = False, for_factors: bool = False
    ) -> tuple[Any, KeyMap]:
        exchange, _document, _grid, _keys = self.require()
        grid, keys, notes = build_grid(
            exchange, for_opf=for_opf, for_dc=for_dc, for_factors=for_factors
        )
        self.notes = notes if self.joined is None else [*notes, *self.joined.notes]
        return grid, keys

    def run_eig(self, *, load_model: str | None) -> dict[str, Any]:
        """Linearise a fresh grid, leaving the steady-state grid untouched."""
        rms = import_module("tensa.engines.veragrid.rms")

        _exchange, document, _grid, _keys = self.require()
        grid, keys = self.fresh_grid()
        return cast(dict[str, Any], rms.run_eig(
            grid, keys, document=document, load_model=load_model
        ))

    def run_tds(
        self,
        *,
        t_end: float,
        step: float,
        disturbances: list[dict[str, Any]],
        load_model: str | None,
        abort_event: Any = None,
    ) -> dict[str, Any]:
        """Integrate a fresh grid so its events cannot affect a later study."""
        rms = import_module("tensa.engines.veragrid.rms")

        exchange, document, _grid, _keys = self.require()
        del exchange
        grid, keys = self.fresh_grid()
        return cast(dict[str, Any], rms.run_tds(
            grid,
            keys,
            document=document,
            t_end=t_end,
            step=step,
            disturbances=disturbances,
            load_model=load_model,
            abort_event=abort_event,
        ))


__all__ = ["VeraGridState"]
