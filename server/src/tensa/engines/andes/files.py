"""A case written in ANDES's own formats, its workbook and its JSON.

Such a file says less than the case. A unit of the case that holds no voltage gives the
reactive power it is set to, and ANDES has no static generator of that kind: a ``PV`` holds the
voltage it is set to. So the file has such a unit at the voltage the power flow finds, where
holding that voltage takes the reactive power the unit is set to, and a note says so. A
sheet of TENSA's own beside it has what the case says, for TENSA to read back. A load
that varies with the voltage has its power at 1 pu in the case, and in the file at the voltage
the power flow finds, where ANDES takes it to be. ANDES has no id of a circuit, a unit, a load
or a shunt either, so another sheet has the key of each: the file read again has every element
under the name it had.

What else ANDES has no column for, or has a value of its own for where the case gives none, goes
in one more sheet (:func:`write_the_rest`): the file is read back once it is written, and every
value that came back as another is a row, with what the case has and what the file reads as. A
row counts for as long as the file still reads as that, so a value changed in the file is taken.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any

from tensa.core.own_sheets import PREFIX, read_sheet, write_sheet
from tensa.core.pflow_options import fixed_q
from tensa.engines.andes.bases import numbers_of_andes
from tensa.engines.andes.keys import is_transformer_row, keyed_as_a_device
from tensa.engines.andes.loads import VoltageLoads, voltage_loads
from tensa.engines.keys import KeyEntry, named
from tensa.engines.language.differences import SECTIONS, Difference, differences, same
from tensa.engines.language.workbook import SHEET_OF, column_text
from tensa.engines.left_out import BOOKKEEPING

#: The sheet, or the key of a JSON file, with the units that hold no voltage. ANDES skips it.
SHEET = f"{PREFIX}FixedQ"

#: The same with the key of each element but the buses and the events, by the model and the idx that has it.
KEYS_SHEET = f"{PREFIX}Keys"

#: The same with the values of the case that ANDES's own sheets read back as another.
REST_SHEET = f"{PREFIX}Case"

#: What a key of each model is made of: the kind it begins with, the bucket of the book of the
#: keys, and the params with the buses it names.
_KEYED = {
    "Line": ("branch", "line", ("bus1", "bus2")),
    "PV": ("gen", "generator", ("bus",)),
    "Slack": ("gen", "generator", ("bus",)),
    "PQ": ("load", "load", ("bus",)),
    "Shunt": ("shunt", "shunt", ("bus",)),
    "ShuntSw": ("shunt", "shunt", ("bus",)),
    "ShuntTD": ("shunt", "shunt", ("bus",)),
}

if TYPE_CHECKING:
    from tensa.engines.case_doc import CaseDocument
    from tensa.engines.keys import KeyBook
    from tensa.engines.language.held import Handle


def _solved(document: CaseDocument, handles: Mapping[str, Handle]) -> Any | None:
    """A System of its own at the power flow of the case; ``None`` without a solution."""
    from tensa.core.wrapper import Wrapper

    beside = Wrapper()
    beside.load_document(document, handles)
    return beside._require_loaded() if beside.run_pflow(tolerance=1e-10).converged else None


def take_the_keys_of(ss: Any, path: Path, book: KeyBook) -> dict[tuple[str, str], str]:
    """Give the elements of ``ss``, which was read from ``path``, the keys the file has for them.
    Answers the keys of its devices, by model and idx, for ``assign_andes_keys``, which knows
    the unit each works for.

    A row that no longer tells what it did is passed over: ANDES may have written the file
    since, with an element deleted, or moved to another bus than its key names.
    """
    devices: dict[tuple[str, str], str] = {}
    for row in read_sheet(path, KEYS_SHEET):
        name, key = str(row.get("model")), str(row.get("key"))
        if name not in _KEYED:
            devices[name, str(row.get("idx"))] = key
            continue
        if (model := ss.models.get(name)) is None:
            continue
        at = {str(idx): place for place, idx in enumerate(model.idx.v)}.get(str(row.get("idx")))
        if at is None or book.entry_of(key) is not None:
            continue
        kind, bucket, ends = _KEYED[name]
        buses = {"-".join(str(getattr(model, end).v[at]) for end in way) for way in (ends, ends[::-1])}
        if any(key.startswith(f"{kind}:{bus}-") for bus in buses):
            if name == "Line" and is_transformer_row(ss, at):
                bucket = "transformer"
            book.assign(KeyEntry(key, bucket, name, model.idx.v[at], "file"))
    return devices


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
    from andes.io import json as andes_json
    from andes.io import xlsx

    loads, fixed = voltage_loads(ss), fixed_q(ss)
    solved = _solved(document, handles) if loads is not None or fixed else None
    notes: list[str] = []
    if fixed:
        listed = ", ".join(str(idx) for _, idx in fixed)
        notes.append(
            f"ANDES has no unit that gives a set reactive power and holds no voltage ({listed}): "
            + (
                "the file has it at the voltage the power flow finds, which gives the same power flow"
                if solved is not None
                else "the power flow does not converge, so the file has it at the voltage it was set to"
            )
        )
    with _saying(ss, _found(solved, loads) if solved is not None else {}), numbers_of_andes(ss):
        (xlsx if path.suffix == ".xlsx" else andes_json).write(ss, str(path), overwrite=True)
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
    write_sheet(
        path,
        KEYS_SHEET,
        [
            {"model": name, "idx": idx, "key": key}
            for key, (name, idx) in handles.items()
            if (name in _KEYED or keyed_as_a_device(name))
            and name in ss.models
            and idx in ss.models[name].idx.v
        ],
    )
    return notes


@contextmanager
def _in_silence() -> Iterator[None]:
    """Without the messages of a file that is read back: they are of no case that was opened."""
    before = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        yield
    finally:
        logging.disable(before)


def _names_in(found: Difference, kinds_of: Mapping[str, str]) -> Iterator[str]:
    """What of ``found`` the case gives, in words: a field, or the values of one that has several."""
    what = kinds_of.get(found.key) or found.section
    if found.case is None:
        return
    if not isinstance(found.case, dict):
        own = found.section == "devices"
        yield f"{found.field if own else column_text(SHEET_OF[found.section], found.field).label.lower()} of {what}"
        return
    there = found.file if isinstance(found.file, dict) else {}
    for name, value in found.case.items():
        if found.field == "more" and name in BOOKKEEPING:
            continue
        if value is not None and not same(value, there.get(name)):
            yield f"{name} of {what}"


def _said_of_the_rest(
    document: CaseDocument, found: Sequence[Difference], said: Sequence[str]
) -> tuple[list[str], list[str]]:
    """What an ANDES file has only in the part of TENSA's own, and what it has not at all and
    ``said`` does not tell of."""
    kinds_of = {device.key: device.kind for device in document.devices}
    beside: dict[str, list[str]] = {}
    absent: dict[str, list[str]] = {}
    for one in found:
        if one.field:
            for name in _names_in(one, kinds_of):
                beside.setdefault(name, []).append(one.key)
        elif not any(one.key in note for note in said):
            absent.setdefault(kinds_of.get(one.key) or one.section, []).append(one.key)
    kept, lost = [], []
    if beside:
        listed = "; ".join(f"{name} ({named(keys)})" for name, keys in beside.items())
        kept.append(
            "ANDES has no place for these values of the case, or another value in it. The file keeps them "
            f"in a part of TENSA's own, which TENSA reads back and ANDES does not: {listed}."
        )
    if absent:
        listed = "; ".join(f"{name} ({named(keys)})" for name, keys in absent.items())
        lost.append(f"ANDES has no element for these of the case, so they are not in the file: {listed}.")
    return kept, lost


def write_the_rest(
    path: Path, document: CaseDocument, said: Sequence[str] = ()
) -> tuple[list[str], list[str]]:
    """Read the file at ``path`` back and put beside it what it says otherwise than ``document``.
    Answers what of the case only that part has, and what no part of the file has beside what
    the notes in ``said`` tell already.

    To be called when everything else is in the file.
    """
    from tensa.engines.andes.read import read_with_andes

    with _in_silence():
        read = read_with_andes(path).held.document
    otherwise = list(differences(document, read))
    write_sheet(
        path,
        REST_SHEET,
        [
            {
                "key": found.key,
                "field": found.field,
                "case": json.dumps(found.case),
                "file": json.dumps(found.file),
            }
            for found in otherwise
            if found.field
        ],
    )
    return _said_of_the_rest(document, otherwise, said)


def with_the_rest_of(document: CaseDocument, path: Path) -> CaseDocument:
    """``document``, read from ``path``, with what :func:`write_the_rest` put beside it."""
    rows: dict[str, list[tuple[str, Any, Any]]] = {}
    for row in read_sheet(path, REST_SHEET):
        said = (str(row["field"]), json.loads(str(row["case"])), json.loads(str(row["file"])))
        rows.setdefault(str(row["key"]), []).append(said)
    if not rows:
        return document
    changed: dict[str, Any] = {}
    for section in SECTIONS:
        records = []
        for record in getattr(document, section):
            held = record.model_dump(mode="json", by_alias=True) if record.key in rows else {}
            given = {
                field: case
                for field, case, file in rows.get(record.key, ())
                if field in held and same(held[field], file)
            }
            records.append(type(record).model_validate(held | given) if given else record)
        changed[section] = records
    return document.model_copy(update=changed)


__all__ = ["with_the_rest_of", "write_andes_file", "write_the_rest"]
