"""What the loads of a case are in a time-domain run and in an eigenvalue analysis.

One rule for every engine. A load the case gives shares of constant impedance, current and
power (``zip`` of its record) follows them, and one it gives none is a constant impedance. A
request that asks for ``impedance`` or ``power`` makes that of every load. The power flow
follows the shares whatever is asked, and takes a load with none as constant power.

So a load with no shares and one with shares of nothing but constant power are the same to a
power flow and not to a run, and the document of the case keeps them apart.
"""

from __future__ import annotations

from collections.abc import Collection

from tensa.engines.case_doc import CaseDocument
from tensa.engines.keys import in_order, named

_ASKED = {"impedance": "a constant impedance", "power": "constant power"}


def load_notes(
    document: CaseDocument, load_model: str | None, own: Collection[str] = ()
) -> list[str]:
    """What a result says of the loads: what they were, and what of the case was not used.

    ``load_model`` is what the request asked for, ``None`` or ``as-case`` where that is what the
    case says. ``own`` are the keys of the loads that have a dynamic model of their own, which
    no load model changes.
    """
    acting = [load for load in document.loads if load.in_service and load.key not in own]
    shared = sorted((load.key for load in acting if load.zip is not None), key=in_order)
    notes: list[str] = []
    if acting and load_model in _ASKED:
        told = f"Every load is {_ASKED[load_model]}, as asked"
        if shared:
            told += f". The shares the case gives these loads are not used: {named(shared)}"
        notes.append(told)
    elif shared:
        told = (
            "These loads follow the shares of constant impedance, current and power that the case "
            f"gives them: {named(shared)}"
        )
        if len(shared) < len(acting):
            told += ". The other loads are constant impedance"
        notes.append(told)
    elif acting:
        notes.append(
            "The case does not say how its loads vary with the voltage, so each is a constant impedance"
        )
    theirs = sorted((load.key for load in document.loads if load.in_service and load.key in own), key=in_order)
    if theirs:
        notes.append(f"These loads have a dynamic model of their own, which they keep: {named(theirs)}")
    return notes


__all__ = ["load_notes"]
