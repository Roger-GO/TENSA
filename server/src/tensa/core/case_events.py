"""The timed events a case carries that its client did not schedule.

A case file can define events of its own, and so can its add-on files: ANDES's bundled
``kundur_full.xlsx`` has a ``Toggle`` that trips ``Line_8`` at 2 s, and ``ieee14.dyr``
trips ``Line_1`` at 1 s and recloses it at 1.1 s, so a time-domain run of either swings
with nothing scheduled in the UI. A bundle or a snapshot that is imported or restored
replays the disturbances it recorded onto the new System in the same way. None of these
is in the list the client keeps, so the topology names them for it:

- ``source="case"``: a ``Fault``, ``Toggle`` or ``Alter`` device the case file (or an
  add-on file) defines;
- ``source="restored"``: a disturbance a bundle import or a snapshot restore replayed.

What a client commits itself (``POST /sessions/{id}/disturbances``) is not reported:
the client already holds it.

An event that never acts is left out: one that is out of service, or that has no time or one
below zero.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from tensa.core.disturbance import AlterSpec, DisturbanceSpec, FaultSpec, ToggleSpec

EventSource = Literal["case", "restored"]
EventKind = Literal["fault", "toggle", "alter"]


@dataclass
class CaseEvent:
    """One timed event the next time-domain run will apply, besides the client's own.

    ``t`` is when it starts (a fault's ``tf``). The other fields depend on ``kind``:
    a fault has ``tc`` and names its bus as ``dev_idx`` (``model`` is ``"Bus"``), a
    toggle names the device it flips, and an alter also has the parameter ``src``
    changed by ``method`` and ``amount``.
    """

    source: EventSource
    kind: EventKind
    t: float
    name: str | None = None
    tc: float | None = None
    model: str | None = None
    dev_idx: int | str | None = None
    src: str | None = None
    method: str | None = None
    amount: float | None = None
    #: The event as a disturbance of a study document, which every engine reads.
    disturbance: dict[str, Any] | None = None


def event_from_spec(spec: DisturbanceSpec) -> CaseEvent:
    """The event a disturbance spec a bundle or snapshot replayed amounts to."""
    if isinstance(spec, FaultSpec):
        return CaseEvent(
            source="restored",
            kind="fault",
            t=spec.tf,
            tc=spec.tc if spec.tc >= 0 else None,
            model="Bus",
            dev_idx=spec.bus_idx,
        )
    if isinstance(spec, ToggleSpec):
        return CaseEvent(
            source="restored",
            kind="toggle",
            t=spec.t,
            model=spec.model,
            dev_idx=spec.dev_idx,
        )
    assert isinstance(spec, AlterSpec)
    return CaseEvent(
        source="restored",
        kind="alter",
        t=spec.t,
        model=spec.model,
        dev_idx=spec.dev_idx,
        src=spec.src,
        method=spec.method,
        amount=spec.amount,
    )
