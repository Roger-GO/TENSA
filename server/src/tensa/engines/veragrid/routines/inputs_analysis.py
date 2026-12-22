"""Generation, load and limits by area or zone, summed by VeraGrid's inputs analysis."""

from __future__ import annotations

from typing import Any

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import CaseDocument
from tensa.engines.routines import Answer
from tensa.engines.veragrid.keymap import KeyMap


def _regroup(grid: Any, keys: KeyMap, document: CaseDocument, by: str) -> dict[int | None, str]:
    """Give the buses the areas (or zones) of the case, and answer the name of each.

    The PSS/E file has to name one for every bus, so a bus of a case without them is in
    area 1 on the grid as it was read.
    """
    from VeraGridEngine.Devices.Aggregation.area import Area
    from VeraGridEngine.Devices.Aggregation.zone import Zone

    numbers = {bus.key: getattr(bus, by) for bus in document.buses}
    if all(number is None for number in numbers.values()):
        raise ElementValidationError(f"the case gives no bus {'an area' if by == 'area' else 'a zone'}")
    order = sorted(set(numbers.values()), key=lambda number: (number is None, number or 0))
    names = {number: f"no {by}" if number is None else str(number) for number in order}
    make = Area if by == "area" else Zone
    groups = {number: make(name=name) for number, name in names.items()}
    setattr(grid, f"{by}s", list(groups.values()))
    for key, number in numbers.items():
        setattr(keys.buses[key], by, groups[number])
    return names


def _hold_injections(keys: KeyMap, document: CaseDocument, by: str) -> set[int | None]:
    """Give every injection what the case says of it; the groups with a unit of no limits.

    VeraGrid sums the limits of units out of service too, counts only the constant power
    of a load, and has 9999 MW where the case names no limit.
    """
    buses = {bus.number: bus for bus in document.buses}
    for load in document.loads:
        device = keys.loads[load.key]
        device.P = load.p_mw or 0.0
        device.active = load.in_service and buses[load.bus].in_service
    for shunt in document.shunts:
        keys.shunts[shunt.key].active = shunt.in_service and buses[shunt.bus].in_service
    unlimited: set[int | None] = set()
    for record in document.generators:
        unit, bus = keys.generators[record.key], buses[record.bus]
        unit.active = record.in_service and bus.in_service
        low = record.op.p_min_mw if record.op is not None else None
        high = record.op.p_max_mw if record.op is not None else None
        if unit.active and (low is None or high is None):
            unlimited.add(getattr(bus, by))
        unit.Pmin = (low or 0.0) if unit.active else 0.0
        unit.Pmax = (high or 0.0) if unit.active else 0.0
    return unlimited


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Sum what is in service in every area or zone, before anything is solved."""
    from VeraGridEngine.Simulations.InputsAnalysis.inputs_analysis_driver import (
        InputsAnalysisDriver,
    )

    by = str(options["by"])
    _exchange, document, _grid, _keys = state.require()
    grid, keys = state.fresh_grid()
    names = _regroup(grid, keys, document, by)
    unlimited = _hold_injections(keys, document, by)
    totals = InputsAnalysisDriver(grid=grid).results.group_by("Area" if by == "area" else "Zone")
    rows: list[dict[str, Any]] = []
    for number, name in names.items():
        values = totals.loc[name]
        limited = number not in unlimited
        rows.append({
            "group": name,
            "generation_mw": float(values["Pgen"]),
            "load_mw": float(values["Pload"]),
            "balance_mw": float(values["P"]),
            "p_min_mw": float(values["Pmin"]) if limited else None,
            "p_max_mw": float(values["Pmax"]) if limited else None,
        })
    notes = list(state.notes)
    shunts = float(totals["Pshunt"].sum())
    if shunts:
        notes.append(
            f"The balance also takes off the {shunts:.4g} MW the shunts draw at 1.0 pu voltage."
        )
    if unlimited:
        named = ", ".join(name for number, name in names.items() if number in unlimited)
        notes.append(
            f"The case has units without active power limits, so there is no total for {by} {named}."
        )
    return Answer(
        method=(
            "VeraGrid's inputs analysis sums the scheduled output and the limits of the units, and "
            "the loads at 1.0 pu voltage, of what is in service on the buses of each group. "
            "Nothing is solved: the reference unit counts as scheduled, and losses are not in it."
        ),
        tables={"groups": rows},
        notes=notes,
    )
