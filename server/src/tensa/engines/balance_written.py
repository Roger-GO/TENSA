"""The output of a unit that meets the balance of its bus, for a file that cannot leave it open.

A case gives no output for the unit that takes what a reference bus is short of, and the other
units there give what is stated for them (``language/holding.py``). A RAW, MATPOWER, pandapower or
VeraGrid file has a number for every unit. With 0 there a reader takes every unit of the bus for
one with a stated output, and they share the balance. With what the unit gives in the power flow
of the case nothing is left to share, and each gives what it gave.
"""

from __future__ import annotations

from collections.abc import Mapping

from tensa.engines.case_doc import CaseDocument
from tensa.engines.keys import named
from tensa.engines.language.holding import holding

#: The formats that have a number for the output of every unit.
STATE_EVERY_OUTPUT = frozenset({"psse", "matpower", "pandapower", "veragrid"})


def open_beside_stated(document: CaseDocument) -> list[str]:
    """The units with no stated output that meet the balance beside one that has one."""
    held = holding(document)
    running = [unit for unit in document.generators if unit.in_service and unit.key in held.volts]
    stated = {unit.bus for unit in running if unit.p_mw is not None}
    return [
        unit.key
        for unit in running
        if unit.p_mw is None and unit.key in held.balance and unit.bus in stated
    ]


def with_outputs(
    document: CaseDocument, given: Mapping[str, float | None] | None
) -> tuple[CaseDocument, list[str]]:
    """The case with what those units give in its power flow, in MW by key, and what is said of it.

    ``given`` is ``None`` for a case whose power flow has no solution.
    """
    units = open_beside_stated(document)
    if not units:
        return document, []
    found = {key: value for key in units if (value := (given or {}).get(key)) is not None}
    notes = []
    if found:
        listed = ", ".join(f"{key} {value:.6g} MW" for key, value in found.items())
        notes.append(
            "The case leaves the output of these units open, since they meet the balance of their "
            f"bus. The file has what they give in the power flow of the case: {listed}."
        )
    if lost := [key for key in units if key not in found]:
        notes.append(
            f"{named(lost)}: the case leaves the output open, since the unit meets the balance of "
            "its bus, and its power flow gave no answer to write. The file has 0, so a program that "
            "reads it can share the balance among the units of the bus in another way."
        )
    generators = [
        unit.model_copy(update={"p_mw": found[unit.key]}) if unit.key in found else unit
        for unit in document.generators
    ]
    return document.model_copy(update={"generators": generators}), notes


__all__ = ["STATE_EVERY_OUTPUT", "open_beside_stated", "with_outputs"]
