"""What the studies on PowerSimulations share: what they refuse, and how a failure reads."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from tensa.core.errors import ElementValidationError, SiennaError
from tensa.engines.case_doc import CaseDocument
from tensa.engines.costs import convex_polynomial, convex_segments
from tensa.engines.language.running import as_it_runs

# How PowerSimulations ends when no operation keeps the limits: after the solve, or while it
# builds a model that starts from the solution of another. A build that fails for any other
# reason says nothing of the limits.
_NO_SOLUTION = ("did not solve", "failed to initialize")

_FIELDS = {
    "ramp_up_mw_per_min": "ramp rate up",
    "ramp_down_mw_per_min": "ramp rate down",
    "min_up_h": "minimum time on",
    "min_down_h": "minimum time off",
}


def running_case(state: Any) -> CaseDocument:
    """The case the state holds, its edits applied, with what stands on a dead bus off."""
    return as_it_runs(state.case_document())


def named(keys: list[str]) -> str:
    more = f" and {len(keys) - 5} more" if len(keys) > 5 else ""
    return ", ".join(keys[:5]) + more


def check_case(document: CaseDocument, network_model: str, *, commits: bool) -> list[str]:
    """Refuse by name what the models cannot take, and say which data the case lacks.

    ``commits`` is for a study that starts and stops units, which has ramps and minimum times.
    """
    units = [unit for unit in document.generators if unit.in_service]
    if not units:
        raise ElementValidationError("the case has no generator in service")
    missing: list[str] = []
    for unit in units:
        op = unit.op
        if op is None or op.cost is None or op.p_min_mw is None or op.p_max_mw is None:
            missing.append(unit.key)
        elif op.cost.kind == "piecewise":
            convex_segments(unit)
        else:
            convex_polynomial(unit)
    if missing:
        raise ElementValidationError(
            "this study needs a cost curve and both active-power limits of every generator in "
            f"service; missing on {named(missing)}"
        )
    if network_model == "ptdf":
        shifters = [
            branch.key for branch in document.transformers if branch.in_service and branch.shift_deg
        ]
        if shifters:
            raise ElementValidationError(
                "PowerSimulations' ptdf network model has no angle of a phase-shifting transformer, "
                f"which the case has in service: {named(shifters)}. Its "
                + ("dc model has it" if commits else "dc and ac models have it")
            )
    if not commits:
        return []
    lacking: dict[tuple[str, ...], list[str]] = {}
    for field, words in _FIELDS.items():
        keys = tuple(u.key for u in units if u.op is not None and getattr(u.op, field) is None)
        if keys:
            lacking.setdefault(keys, []).append(words)
    return [
        f"The case gives {named(list(keys))} no {' and no '.join(words)}, so none holds there."
        for keys, words in lacking.items()
    ]


def pieces_note(document: CaseDocument, pieces: int) -> list[str]:
    """What cutting the quadratic costs does to the answer, where there are any."""
    curved = any(
        unit.in_service and unit.op and unit.op.cost and unit.op.cost.kind != "piecewise"
        and convex_polynomial(unit)[0] != 0.0
        for unit in document.generators
    )
    return [
        f"HiGHS, the solver, takes each quadratic cost in {pieces} straight pieces, so the "
        "operation can cost slightly more than the least there is. The cost given here is by the "
        "curves themselves."
    ] if curved else []


def said(notes: list[str]) -> list[str]:
    """The notes of a run, without what Sienna's packages log about their own work."""
    return [note for note in dict.fromkeys(notes) if not note.startswith("Overwriting ")]


def every_unit(document: CaseDocument, found: Any) -> None:
    """Refuse an answer that has no output for a unit in service."""
    absent = [u.key for u in document.generators if u.in_service and u.key not in found]
    if absent:
        raise ElementValidationError(
            f"PowerSimulations has no model for these generators of the case: {named(absent)}"
        )


def attempt[T](solve: Callable[[], T]) -> tuple[T | None, str]:
    """The answer of a solve, or None and how Sienna ended when no operation was found."""
    try:
        return solve(), ""
    except SiennaError as exc:
        text = str(exc).splitlines()[0] if str(exc) else ""
        if not any(ending in text for ending in _NO_SOLUTION):
            raise
        return None, text.partition(":")[0]


__all__ = ["attempt", "check_case", "every_unit", "named", "pieces_note", "running_case", "said"]
