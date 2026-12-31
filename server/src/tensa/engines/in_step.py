"""Whether the machines of a time-domain result stayed in step, by one rule for every engine.

Two machines of one network whose rotor angles are more than half a turn apart no longer pull
each other back: they have fallen out of step. One engine ends its run there, and the others go
on and answer a run that looks like any other, so it is read here off the angles of the result
itself. Machines in networks that are apart, from the start or since a branch opened, drift with
nothing wrong, and a unit that was lost keeps no step with any: neither is compared.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from math import inf, pi

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from tensa.engines.case_doc import CaseDocument
from tensa.engines.distributed_slack import island_of_each
from tensa.engines.results_doc import ResultsDocument
from tensa.engines.study_doc import Disturbance

_LIMIT = pi


class OutOfStep(BaseModel):
    """The first instant at which two machines of one network were half a turn apart."""

    model_config = ConfigDict(extra="forbid")

    t: float = Field(..., description="When, in seconds of the run.")
    ahead: str = Field(..., description="The key of the unit whose rotor was ahead.")
    behind: str = Field(..., description="The key of the unit whose rotor was behind.")


def out_of_step(
    result: ResultsDocument, case: CaseDocument, acting: Iterable[Disturbance] = ()
) -> OutOfStep | None:
    """The first two machines of ``result`` to fall out of step, or None."""
    angles = {
        series.of: (
            np.asarray(series.t, dtype=float),
            np.asarray([np.nan if y is None else y for y in series.y], dtype=float),
        )
        for series in result.series
        if series.quantity == "rotor_angle" and series.t
    }
    if len(angles) < 2:
        return None
    changes = sorted(
        (item for item in acting if item.t is not None and item.target is not None),
        key=lambda item: item.t or 0.0,
    )
    times = sorted({0.0, *(item.t or 0.0 for item in changes)})
    for start, end in zip(times, [*times[1:], inf], strict=True):
        for item in changes:
            if item.t == start:
                case = _after(case, item)
        found = _first_apart(angles, case, start, end)
        if found is not None:
            return found
    return None


def _after(case: CaseDocument, item: Disturbance) -> CaseDocument:
    """``case`` with a branch opened or closed, or a unit lost, by ``item``."""
    if item.kind == "gen_trip":
        units = [
            unit.model_copy(update={"in_service": False}) if unit.key == item.target else unit
            for unit in case.generators
        ]
        return case.model_copy(update={"generators": units})
    if item.kind not in ("branch_trip", "branch_close"):
        return case
    state = {"in_service": item.kind == "branch_close"}
    return case.model_copy(
        update={
            kind: [
                branch.model_copy(update=state) if branch.key == item.target else branch
                for branch in getattr(case, kind)
            ]
            for kind in ("lines", "transformers")
        }
    )


def _first_apart(
    angles: dict[str, tuple[np.ndarray, np.ndarray]], case: CaseDocument, start: float, end: float
) -> OutOfStep | None:
    island = island_of_each(case)
    networks: dict[int, list[str]] = {}
    for unit in case.generators:
        if unit.in_service and unit.key in angles and unit.key in island:
            networks.setdefault(island[unit.key], []).append(unit.key)
    first: OutOfStep | None = None
    for units in networks.values():
        times = angles[units[0]][0]
        times = times[(times >= start) & (times < end)]
        if len(units) < 2 or not times.size:
            continue
        together = np.vstack([np.interp(times, *angles[unit]) for unit in units])
        apart = np.flatnonzero(np.ptp(together, axis=0) >= _LIMIT)
        if apart.size and (first is None or times[apart[0]] < first.t):
            at = apart[0]
            first = OutOfStep(
                t=float(times[at]),
                ahead=units[int(np.argmax(together[:, at]))],
                behind=units[int(np.argmin(together[:, at]))],
            )
    return first


def what_to_say(found: OutOfStep, case: CaseDocument, *, ended: bool = False) -> str:
    """What the reader has to know, with the units by the names the case has.

    ``ended`` is for a run that its engine ended there.
    """
    after = (
        "The run ended there."
        if ended
        else "The values after that are of machines that no longer run together."
    )
    return (
        f"The machines fell out of step: at t = {found.t:.4g} s the rotors of "
        f"{_name(found.ahead, case)} and {_name(found.behind, case)} were more than half a turn "
        f"(180 degrees) apart. {after}"
    )


#: How long after the last step a solver reached the event it could not pass may be, in seconds.
_A_STEP = 0.05


def beside_a_short(
    case: CaseDocument, acting: Iterable[Disturbance], load_model: str | None, at: float
) -> str | None:
    """Why a run may have ended at ``at``: a fault is on there, and loads draw constant power.

    Beside a short that takes most of the voltage such a load wants a current no network gives,
    so the equations have no solution, whatever the solver.
    """
    fault = next(
        (
            item for item in acting
            if item.kind == "bus_fault" and item.t_on is not None and item.t_clear is not None
            and item.t_on - _A_STEP <= at <= item.t_clear + _A_STEP
        ),
        None,
    )
    if fault is None or load_model == "impedance":
        return None
    if load_model != "power" and not any(
        load.in_service and load.zip is not None and (load.zip.p[2] or load.zip.q[2])
        for load in case.loads
    ):
        return None
    return (
        f"The fault at {fault.bus} was on then, and loads of the case draw constant power, which "
        "can have no solution at the low voltage beside a fault. Run it with the loads as "
        "constant impedance, or with a larger reactance of the fault."
    )


def _name(key: str, case: CaseDocument) -> str:
    name = next((unit.name for unit in case.generators if unit.key == key), None)
    return f"{name} ({key})" if name else key


__all__: Sequence[str] = ["OutOfStep", "beside_a_short", "out_of_step", "what_to_say"]
