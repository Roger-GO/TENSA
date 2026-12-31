"""One element of a case out of service at a time with PowerFlows, on copies of the System."""

from __future__ import annotations

import logging
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError, SiennaError
from tensa.engines.case_doc import CaseDocument, LineRecord, TransformerRecord
from tensa.engines.outage_series import DcNetwork
from tensa.engines.sienna.edit_log import make_set_field, ops_to_json

#: What the study does with a part an outage cuts off.
CUT_OFF = (
    "A part that an outage leaves without a reference bus has no supply and is not counted."
)


def held_document(state: Any) -> CaseDocument:
    """The case the state holds, its edits applied."""
    held: CaseDocument = state.case_document()
    return held


@contextmanager
def _without_notices() -> Iterator[None]:
    """PowerFlows speaks of every bus it finds alone, at every outage that leaves one."""
    notice = logging.getLogger("tensa.notice")
    before, notice.disabled = notice.disabled, True
    try:
        yield
    finally:
        notice.disabled = before


class Outages:
    """The network the outage studies solve, as ``outage_series.OutageNetwork`` asks.

    PowerFlows makes a bus of every part without a reference into one, with or without a unit
    there to give the power. Such a part is therefore taken out of service with the element
    that cut it off, which leaves the solution of the others as it is.
    """

    def __init__(self, state: Any, document: CaseDocument, solver: dict[str, Any]) -> None:
        self._state = state
        self._solver = solver
        self._spare: Any = None
        self.why = ""
        self.bus_keys = [bus.key for bus in document.buses]
        self._branches: list[LineRecord | TransformerRecord] = [
            *document.lines, *document.transformers,
        ]
        self.branch_keys: Sequence[str] = [branch.key for branch in self._branches]
        self.rates: Sequence[float | None] = [branch.rate_a_mva for branch in self._branches]
        self._at = {key: i for i, key in enumerate(self.branch_keys)}
        place = {bus.number: i for i, bus in enumerate(document.buses)}
        self._ends = np.array(
            [(place[branch.from_bus], place[branch.to_bus]) for branch in self._branches], dtype=int
        ).reshape(-1, 2)
        runs = np.array([bus.in_service and bus.type != "isolated" for bus in document.buses])
        self._live = np.array([branch.in_service for branch in self._branches], dtype=bool)
        self._live &= runs[self._ends].all(axis=1)
        self._references = runs & np.array([bus.type == "ref" for bus in document.buses])
        units = [(unit.key, unit.bus) for unit in document.generators if unit.in_service]
        loads = [(load.key, load.bus) for load in document.loads if load.in_service]
        self._injections = [(key, place[bus]) for key, bus in units + loads]
        self._on: dict[str, bool] = dict(zip(self.branch_keys, self._live.tolist(), strict=True))
        self._on |= {unit.key: unit.in_service for unit in document.generators}

    def is_on(self, key: str) -> bool:
        return self._on[key]

    def scale(self, factor: float) -> None:
        """Nothing: the study solves the case at its own loads."""

    def is_linear(self, out: str | None) -> bool:
        """The intact case alone stands on a line through two solutions, the same one twice;
        an outage the factors do not cover is solved once."""
        return out is None

    def dc_network(self) -> DcNetwork | None:
        ratio = np.array([getattr(branch, "tap", None) or 1.0 for branch in self._branches])
        reactance = np.array([branch.x_pu or 0.0 for branch in self._branches]) * ratio
        if np.any(reactance[self._live] == 0.0):
            return None
        return DcNetwork(
            ends=self._ends,
            susceptance=np.where(self._live, 1.0 / np.where(self._live, reactance, 1.0), 0.0),
            held=self._references,
        )

    def _supplied(self, out: str | None) -> Any:
        """Which buses are still joined to a reference."""
        from scipy.sparse import coo_matrix  # type: ignore[import-untyped]
        from scipy.sparse.csgraph import connected_components  # type: ignore[import-untyped]

        live = self._live.copy()
        if out in self._at:
            live[self._at[out]] = False
        ends, size = self._ends[live], len(self.bus_keys)
        graph = coo_matrix((np.ones(len(ends)), (ends[:, 0], ends[:, 1])), shape=(size, size))
        _count, part = connected_components(graph, directed=False)
        return np.isin(part, part[self._references])

    def _solve(self, out: str | None, *, dc: bool) -> tuple[Any, Any] | None:
        """PowerFlows' solution with ``out`` out of service, and which buses it holds for."""
        supplied = self._supplied(out)
        off = [] if out is None or not self._on[out] else [out]
        if not np.all(supplied):
            off += [key for key, place in self._injections if not supplied[place] and key != out]
            off += [
                branch.key
                for branch, (one, _other), live in zip(
                    self._branches, self._ends, self._live, strict=True
                )
                if live and not supplied[one] and branch.key != out
            ]
        # A lost unit can turn its bus into a load bus, and a part without a reference gets
        # one, and neither is undone by the element coming back.
        back = np.all(supplied) and (out is None or out in self._at)
        copy = self._spare if back and self._spare is not None else self._state.study_copy()
        self._spare = None
        self._switch(copy, off, on=False)
        try:
            with _without_notices():
                found = copy.run_pflow(**({"method": "dc"} if dc else self._solver))
        except SiennaError as exc:
            self.why = str(exc)
            return None
        if back:
            self._switch(copy, off, on=True)
            self._spare = copy
        if not found.converged:
            self.why = "PowerFlows found no solution"
            return None
        return found, supplied

    @staticmethod
    def _switch(copy: Any, keys: list[str], *, on: bool) -> None:
        if not keys:
            return
        book = copy.keys()
        edits = [make_set_field(book, key, "in_service", on) for key in keys]
        answer = copy._require_bridge().apply_edits(  # noqa: SLF001 - no edit of the session
            copy._require_session(), ops_to_json(edits)  # noqa: SLF001
        )
        refused = answer.get("refused") or []
        if refused:
            reasons = "; ".join(f"{row.get('key')}: {row.get('reason')}" for row in refused)
            raise ElementValidationError(f"Sienna cannot take these out of service: {reasons}")

    def _by_branch(self, found: Any, supplied: Any, out: str | None, name: str) -> Any:
        """One figure of the flow of each branch, not a number where it carries none."""
        flows = {
            found.keys["line"].get(str(idx)): getattr(flow, name)
            for idx, flow in found.line_flows.items()
        }
        values = [flows.get(key) for key in self.branch_keys]
        read = np.array([np.nan if value is None else value for value in values], dtype=float)
        read[~self._live | ~supplied[self._ends[:, 0]]] = np.nan
        if out in self._at:
            read[self._at[out]] = np.nan
        return read

    def solution(self, out: str | None) -> tuple[Any, list[float | None]] | None:
        """The loading of every branch in percent, not a number where it has none, and the
        voltage of every bus in pu, from the AC power flow; None without a solution."""
        if out is not None and self._alone(out):
            # The references are left, each at the voltage it holds in the intact case.
            whole = self.solution(None)
            lit = self._supplied(out)
            return whole and (
                np.full(len(self.branch_keys), np.nan),
                [volts if on else None for volts, on in zip(whole[1], lit, strict=True)],
            )
        solved = self._solve(out, dc=False)
        if solved is None:
            return None
        found, supplied = solved
        volts = {
            found.keys["bus"].get(str(idx)): float(value)
            for idx, value in found.bus_voltages.items()
        }
        voltages = [
            volts.get(key) if lit else None
            for key, lit in zip(self.bus_keys, supplied, strict=True)
        ]
        return self._by_branch(found, supplied, out, "loading_pct"), voltages

    def loadings(self, out: str | None) -> Any | None:
        found = self.solution(out)
        return None if found is None else found[0]

    def _alone(self, out: str | None) -> bool:
        """Whether no branch is left that joins two buses with supply. PowerFlows has nothing to
        solve then and fails, where the answer is that nothing flows."""
        left = self._live & self._supplied(out)[self._ends[:, 0]]
        if out in self._at:
            left[self._at[out]] = False
        return not left.any()

    def flows(self, out: str | None) -> Any | None:
        if self._alone(out):
            return np.full(len(self.branch_keys), np.nan)
        solved = self._solve(out, dc=True)
        return None if solved is None else self._by_branch(*solved, out, "p")


__all__ = ["CUT_OFF", "Outages", "held_document"]
