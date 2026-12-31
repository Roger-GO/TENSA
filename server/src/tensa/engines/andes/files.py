"""A case written in ANDES's own formats, its workbook and its JSON.

Such a file says less than the case. A unit of the case that holds no voltage gives the
reactive power it is set to, and ANDES has no static generator of that kind: a ``PV`` holds the
voltage it is set to. So the file has such a unit at the voltage the power flow finds, where
holding that voltage takes the reactive power the unit is set to, and a note says so. A
sheet of TENSA's own beside it has what the case says, for TENSA to read back. A load
that varies with the voltage has its power at 1 pu in the case, and in the file at the voltage
the power flow finds, where ANDES takes it to be.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any

from tensa.core.own_sheets import PREFIX, read_sheet, write_sheet
from tensa.core.pflow_options import fixed_q
from tensa.engines.andes.loads import VoltageLoads, voltage_loads

#: The sheet, or the key of a JSON file, with the units that hold no voltage. ANDES skips it.
SHEET = f"{PREFIX}FixedQ"

if TYPE_CHECKING:
    from tensa.engines.case_doc import CaseDocument
    from tensa.engines.language.held import Handle


def _solved(document: CaseDocument, handles: Mapping[str, Handle]) -> Any | None:
    """A System of its own at the power flow of the case; ``None`` without a solution."""
    from tensa.core.wrapper import Wrapper

    beside = Wrapper()
    beside.load_document(document, handles)
    return beside._require_loaded() if beside.run_pflow(tolerance=1e-10).converged else None


def with_units_that_hold_nothing(
    document: CaseDocument, path: Path, handles: Mapping[str, Handle]
) -> CaseDocument:
    """``document``, read from ``path``, with the units that hold no voltage as the case had them."""
    rows = {(str(row["model"]), str(row["idx"])): row for row in read_sheet(path, SHEET)}
    if not rows:
        return document
    units, types = [], {}
    for unit in document.generators:
        name, idx = handles.get(unit.key, ("", ""))
        if (row := rows.get((name, str(idx)))) is not None:
            unit = unit.model_copy(update={"v_set_pu": row["v_set_pu"]})
            types[unit.bus] = row["bus_type"]
        units.append(unit)
    buses = [
        bus.model_copy(update={"type": types[bus.number]}) if types.get(bus.number) else bus
        for bus in document.buses
    ]
    return document.model_copy(update={"generators": units, "buses": buses})


#: The params of a load the voltage of the power flow is in, by the model that has them.
_OF_A_LOAD = {"PQ": ("p0", "q0"), "ZIP": ("kpz", "kpi", "kpp", "kqz", "kqi", "kqp")}


def _found(solved: Any, loads: VoltageLoads | None) -> dict[tuple[str, Any, str], float]:
    """What the file is to say of the units that hold no voltage and the loads that follow it."""
    values = {
        (name, idx, "v0"): float(solved.Bus.get("v", getattr(solved, name).get("bus", idx)))
        for name, idx in fixed_q(solved)
    }
    # The units of a bus share what is left over their set values, so with the output found as
    # the set value of each there is nothing left, and the one that holds no voltage keeps its own.
    shared = {solved.models[name].get("bus", idx) for name, idx in fixed_q(solved)}
    for name in ("PV", "Slack"):
        model = solved.models[name]
        for idx, bus, output in zip(model.idx.v, model.bus.v, model.q.v, strict=True):
            if bus in shared and model.get("u", idx):
                values[name, idx, "q0"] = float(output)
    for model, idxes in (("PQ", loads.pq), ("ZIP", loads.zip)) if loads is not None else ():
        for param in _OF_A_LOAD[model]:
            found = getattr(solved, model).get(param, idxes)
            values |= {(model, idx, param): float(v) for idx, v in zip(idxes, found, strict=True)}
    return values


@contextmanager
def _saying(ss: Any, values: Mapping[tuple[str, Any, str], float]) -> Iterator[None]:
    """``ss`` with those values of those params, and as it was afterwards."""
    before: list[tuple[Any, str, int, float]] = []
    try:
        for (name, idx, own), value in values.items():
            model = getattr(ss, name)
            at, param = model.idx2uid(idx), getattr(model, own)
            for kept in ("v", "vin"):
                held = getattr(param, kept, None)
                if held is not None and len(held) > at:
                    before.append((param, kept, at, held[at]))
                    held[at] = value
        yield
    finally:
        for param, kept, at, value in reversed(before):
            getattr(param, kept)[at] = value


def write_andes_file(
    ss: Any, path: Path, document: CaseDocument, handles: Mapping[str, Handle]
) -> list[str]:
    """Write ``ss``, which was built from ``document``, as the ``.xlsx`` or ``.json`` ``path``.
    Answers what the file says that the case does not."""
    from andes.io import json, xlsx

    loads, fixed = voltage_loads(ss), fixed_q(ss)
    solved = _solved(document, handles) if loads is not None or fixed else None
    notes: list[str] = []
    if fixed:
        named = ", ".join(str(idx) for _, idx in fixed)
        notes.append(
            f"ANDES has no unit that gives a set reactive power and holds no voltage ({named}): "
            + (
                "the file has it at the voltage the power flow finds, which gives the same power flow"
                if solved is not None
                else "the power flow does not converge, so the file has it at the voltage it was set to"
            )
        )
    with _saying(ss, _found(solved, loads) if solved is not None else {}):
        (xlsx if path.suffix == ".xlsx" else json).write(ss, str(path), overwrite=True)
    units = {handles[unit.key]: unit for unit in document.generators if unit.key in handles}
    types = {bus.number: bus.type for bus in document.buses}
    write_sheet(
        path,
        SHEET,
        [
            {"model": name, "idx": idx, "v_set_pu": unit.v_set_pu, "bus_type": types[unit.bus]}
            for (name, idx), unit in units.items()
            if (name, idx) in fixed
        ],
    )
    return notes


__all__ = ["write_andes_file"]
