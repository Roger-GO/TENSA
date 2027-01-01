"""Any case file TENSA takes, as the open case.

A file is known by what is in it, and its extension only says where to look: an ``.xlsx`` can be
TENSA's own workbook or one of ANDES, a ``.json`` a case of ANDES, a network of pandapower or a
system of PowerSystems.
Whatever it was, what comes out is the document every engine is handed its system from.

ANDES's readers have every unit hold the voltage of its bus, whatever type the file gives the
bus. The one of PSS/E files also leaves out what a branch has to earth at one end (``GI``,
``BI``, ``GJ``, ``BJ``) and the voltage limits of a bus, and takes a load that follows the
voltage for one that does not. All of it is in the file and has a place in the document, so it
is put back here.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from tensa.core.errors import CaseLoadError
from tensa.engines.andes.read import ReadCase, read_with_andes
from tensa.engines.angle_limits import branches_of
from tensa.engines.case_doc import (
    BusRecord,
    CaseDocument,
    GeneratorRecord,
    LineRecord,
    TransformerRecord,
    ZipFractions,
    system_base,
    validate_case_document,
)
from tensa.engines.case_facts import CaseFactsError, TransformerFact, read_case_facts
from tensa.engines.doc_raw import on_system_base
from tensa.engines.keys import branch_key, generator_key, load_key, named
from tensa.engines.language.check import require_devices, with_unknown_names
from tensa.engines.language.held import HELD_MARK, book_of, follow_keys, from_dict, open_case
from tensa.engines.language.holding import without_fixed_set_points
from tensa.engines.language.saved import open_workbook
from tensa.engines.language.workbook import is_tensa_workbook
from tensa.engines.to_earth import line_scale, number

VERAGRID_SUFFIXES = (".veragrid", ".gridcal")
#: How much of a ``.json`` is read to tell whose it is: each says so at its head.
_HEAD = 4096
#: How a case document written as JSON begins, without the handles of an open case.
_DOCUMENT_MARK = b'"tensa_case"'
#: What every system of PowerSystems says at its head.
_SYSTEM_MARK = b'"data_format_version"'
#: What the name of the file it writes beside a system ends in, after the system's own.
_METADATA = "_metadata.json"
#: What the formats write for a power limit there is none of, in MW or MVAr, and the size from
#: which a number is one too.
_FILLERS = frozenset({9999.0, 99999.0})
_NO_LIMIT = 1e6
#: How near two ratios are the same one, written with the digits of a file.
_SAME_RATIO = 1e-9


def _pandapower(path: Path) -> CaseDocument:
    from tensa.engines.pandapower.read import read_pandapower_file

    return read_pandapower_file(path)


def _veragrid(path: Path) -> CaseDocument:
    from tensa.engines.veragrid.read import read_veragrid_file

    return read_veragrid_file(path)


def _sienna(path: Path) -> CaseDocument:
    from tensa.engines.sienna.read import read_sienna_file

    return read_sienna_file(path)


def _head(path: Path) -> bytes:
    with path.open("rb") as file:
        return file.read(_HEAD)


def reader_of(path: Path) -> Callable[[Path], CaseDocument] | None:
    """What reads a file of another program than ANDES into a document, ``None`` for one that is
    TENSA's own or is read by ANDES's readers."""
    suffix = path.suffix.lower()
    if suffix in VERAGRID_SUFFIXES:
        return _veragrid
    if suffix == ".json":
        head = _head(path)
        return _sienna if _SYSTEM_MARK in head else _pandapower if b"pandapower" in head else None
    return None


def system_of(path: Path) -> Path | None:
    """The system file of PowerSystems that ``path`` is the metadata of, going by its name, or
    ``None`` for any other file. PowerSystems writes the two together and reads the second with
    the first, so it is never named by itself."""
    whole = path.name.removesuffix(_METADATA)
    return None if whole == path.name else path.with_name(f"{whole}.json")


def _without_its_metadata(path: Path, addfiles: Sequence[Path]) -> list[Path]:
    """``addfiles`` without the metadata of the system ``path``, which is read with it. That of
    another system is refused, by the name of the file it belongs to."""
    left = []
    for file in addfiles:
        system = system_of(file)
        if system is None:
            left.append(file)
        elif system.name != path.name:
            raise CaseLoadError(str(path), f"{file.name} goes with {system.name} and is read with it")
    return left


def program_of(path: Path) -> str:
    """Whose format a case file is in, by name."""
    suffix = path.suffix.lower()
    if suffix in VERAGRID_SUFFIXES:
        return "VeraGrid"
    if suffix == ".raw":
        return "PSS/E"
    if suffix == ".m":
        return "MATPOWER"
    if suffix == ".xlsx":
        return "TENSA" if is_tensa_workbook(path) else "ANDES"
    head = _head(path)
    if _SYSTEM_MARK in head:
        return "PowerSystems"
    ours = HELD_MARK.encode() in head or _DOCUMENT_MARK in head
    return "TENSA" if ours else "pandapower" if b"pandapower" in head else "ANDES"


def _with_both_windings(
    transformer: TransformerRecord,
    fact: TransformerFact,
    buses: dict[int, BusRecord],
    base_mva: float,
) -> TransformerRecord:
    """``transformer`` with the ratio of its second winding, which ANDES's reader leaves out of
    the tap for two of the three ways a RAW file gives it, and of the impedance for all."""
    held = on_system_base(transformer, buses, base_mva)[1]
    changed: dict[str, Any] = {}
    if held and abs(fact.tap / held - 1.0) > _SAME_RATIO:
        changed["tap"] = (1.0 if transformer.tap is None else transformer.tap) * fact.tap / held
    if abs(fact.z_factor - 1.0) > _SAME_RATIO:
        changed |= {
            name: value * fact.z_factor
            for name in ("r_pu", "x_pu")
            if (value := getattr(transformer, name)) is not None
        }
    return transformer.model_copy(update=changed) if changed else transformer


def _as_phase_shifter(line: LineRecord, shift_deg: float) -> TransformerRecord:
    """The branch of a MATPOWER file with a ratio of 0 and a phase shift, which MATPOWER takes as
    a transformer at its nominal ratio. ANDES's reader makes a line of it, without the shift."""
    return TransformerRecord.model_validate(
        {
            **line.model_dump(by_alias=True),
            "tap": 1.0,
            "shift_deg": shift_deg,
            "more": {name: v for name, v in line.more.items() if name not in ("Sn", "Vn1", "Vn2")},
        }
    )


def _without_what_andes_puts_in(
    document: CaseDocument, found: dict[str, Any], bases: dict[tuple[int, str], float]
) -> dict[str, Any]:
    """The elements of a MATPOWER file but its buses, with what the file says of them alone.

    ANDES names every element, takes a rating of its own for a unit and gives it a source
    impedance, none of which such a file has. ``mBase`` is the rating.
    """
    told: dict[str, Any] = {}
    others = (*branches_of(document), *document.loads, *document.shunts)
    for record in others:
        told[record.key] = found.get(record.key, record).model_copy(update={"name": None})
    for unit in document.generators:
        told[unit.key] = unit.model_copy(
            update={
                "name": None,
                "mbase_mva": bases.get((unit.bus, unit.id)),
                "r_source_pu": None,
                "x_source_pu": None,
            }
        )
    return told


def _with_what_is_left_out(read: ReadCase, path: Path) -> ReadCase:
    """``read`` with what the file says of its buses, branches and loads and ANDES does not.

    The admittances of a file are on the system base, and those of a record on its own. The
    three parts of a load are given at 1 pu, as the document has them.
    """
    try:
        facts = read_case_facts(path, one_of_two=True)
    except (CaseFactsError, ValueError) as exc:
        logging.getLogger("tensa.notice").warning(
            "The types and voltage limits of buses, the admittances of branches to earth and the "
            "voltage dependence of loads could not be read from %s: %s",
            path.name,
            exc,
        )
        return read
    document = read.held.document
    base = system_base(document)
    buses = {bus.number: bus for bus in document.buses}
    found: dict[str, Any] = {}
    records: dict[str, Any] = {branch.key: branch for branch in branches_of(document)}
    records |= {load.key: load for load in document.loads}
    records |= {unit.key: unit for unit in document.generators}

    def record_of(key: str) -> Any:
        entry = read.book.entry_of(key)
        return records.get(entry.key) if entry is not None else None

    limits = facts.voltage_limits if path.suffix.lower() == ".raw" else {}
    matpower = path.suffix.lower() == ".m"
    for bus in document.buses:
        changed: dict[str, Any] = {"name": facts.bus_names.get(bus.number)} if matpower else {}
        if bus.type == "pv" and bus.number in facts.load_buses:
            changed["type"] = "pq"
        if bus.number in limits:
            changed["v_min_pu"], changed["v_max_pu"] = limits[bus.number]
        if changed:
            found[bus.key] = bus.model_copy(update=changed)
    if path.suffix.lower() == ".raw":
        for fact in facts.transformers:
            branch = record_of(branch_key(fact.from_bus, fact.to_bus, fact.ckt))
            if isinstance(branch, TransformerRecord):
                told = _with_both_windings(branch, fact, buses, base)
                if told is not branch:
                    found[branch.key] = records[branch.key] = told
    for ends_and_ckt, label in facts.branch_names.items():
        branch = record_of(branch_key(*ends_and_ckt))
        if branch is not None and not branch.name:
            found[branch.key] = records[branch.key] = branch.model_copy(update={"name": label})
    for (bus_number, gen_id), held_at in facts.remote_buses.items():
        unit = record_of(generator_key(bus_number, gen_id))
        if unit is not None and held_at in buses:
            found[unit.key] = unit.model_copy(update={"regulated_bus": held_at})
    for ends in facts.end_admittances:
        branch = record_of(branch_key(ends.from_bus, ends.to_bus, ends.ckt))
        if branch is None:
            continue
        scale = (
            line_scale(branch, buses[branch.from_bus].vn_kv, base)
            if isinstance(branch, LineRecord)
            else on_system_base(branch, buses, base)[0]
        )
        at_ends = {
            "g1": ends.at_from.real,
            "b1": ends.at_from.imag,
            "g2": ends.at_to.real,
            "b2": ends.at_to.imag,
        }
        beside = {
            name: number(branch.more.get(name)) + value * scale
            for name, value in at_ends.items()
            if value
        }
        found[branch.key] = branch.model_copy(update={"more": branch.more | beside})
    cancelled: list[str] = []
    for parts in facts.load_parts:
        load = record_of(load_key(parts.bus, parts.load_id))
        if load is None:
            continue
        whole = parts.power + parts.current + parts.impedance
        if (not whole.real and parts.impedance.real + parts.power.real) or (
            not whole.imag and parts.impedance.imag + parts.power.imag
        ):
            cancelled.append(load.key)
            continue
        split = [
            [z / at if at else 0.0, i / at if at else 0.0, p / at if at else 1.0]
            for z, i, p, at in (
                (parts.impedance.real, parts.current.real, parts.power.real, whole.real),
                (parts.impedance.imag, parts.current.imag, parts.power.imag, whole.imag),
            )
        ]
        found[load.key] = load.model_copy(
            update={
                "p_mw": whole.real,
                "q_mvar": whole.imag,
                "zip": ZipFractions(p=split[0], q=split[1]),
            }
        )

    if matpower:
        found |= _without_what_andes_puts_in(document, found, facts.machine_bases)
    shifters = {
        line.key: _as_phase_shifter(line, shift)
        for branch, shift in facts.shifts_of_no_ratio.items()
        if isinstance(line := record_of(branch_key(*branch)), LineRecord)
    }

    def put_back(held: Sequence[Any]) -> list[Any]:
        return [found.get(record.key, record) for record in held]

    if cancelled:
        logging.getLogger("tensa.notice").warning(
            "The parts of the loads %s cancel at 1 pu, which the case has no form for. They draw what "
            "they do at the voltages of the file, whatever the voltage.",
            named(cancelled),
        )
    document = document.model_copy(
        update={
            "buses": put_back(document.buses),
            "lines": [line for line in put_back(document.lines) if line.key not in shifters],
            "transformers": [*put_back(document.transformers), *shifters.values()],
            "generators": put_back(document.generators),
            "loads": put_back(document.loads),
            "shunts": put_back(document.shunts),
        }
    )
    held = open_case(document, read.held.handles)
    follow_keys(read.book, held)
    return ReadCase(held, read.book, read.identity)


def _stated(limit: float | None) -> float | None:
    """A power limit of a RAW or MATPOWER file, ``None`` for the numbers that stand for none."""
    if limit is None or abs(limit) in _FILLERS or abs(limit) >= _NO_LIMIT:
        return None
    return limit


def _with_stated_limits(unit: GeneratorRecord) -> GeneratorRecord:
    """``unit`` without the limits its file has only because the format wants a number there.

    An analysis that needs one asks for it then, where it would have run on 9999 MW.
    """
    changed: dict[str, Any] = {
        name: _stated(getattr(unit, name)) for name in ("q_min_mvar", "q_max_mvar")
    }
    if unit.op is not None:
        changed["op"] = unit.op.model_copy(
            update={name: _stated(getattr(unit.op, name)) for name in ("p_min_mw", "p_max_mw")}
        )
    return unit.model_copy(update=changed)


def _with_fault_reactances(document: CaseDocument) -> CaseDocument:
    """``document``, of a RAW file, with the reactance of a unit in a fault.

    PSS/E has one for a unit, ZSOURCE, and takes it as the subtransient reactance in a fault. A
    unit with dynamic data has those of its models. 1 pu is what the format puts where none is given.
    """
    modelled = {device.refs.get("gen") for device in document.devices}

    def told(unit: GeneratorRecord) -> GeneratorRecord:
        source = unit.x_source_pu
        if unit.x_subtransient_pu is not None or unit.key in modelled or source in (None, 0.0, 1.0):
            return unit
        return unit.model_copy(update={"x_subtransient_pu": source})

    return document.model_copy(update={"generators": [told(unit) for unit in document.generators]})


def _with_what_it_states(read: ReadCase) -> ReadCase:
    """``read`` with no limit where its file has a number that stands for none, and no voltage
    held by a unit whose limits leave it no reactive power to hold one with."""
    document = read.held.document
    units = [_with_stated_limits(unit) for unit in document.generators]
    stated = without_fixed_set_points(document.model_copy(update={"generators": units}))
    held = open_case(stated, read.held.handles)
    follow_keys(read.book, held)
    return ReadCase(held, read.book, read.identity)


def read_case_file(path: Path, addfiles: Sequence[Path] | None = None) -> ReadCase:
    """The open case of ``path``, with its dynamic data files where the format takes them.

    What the file says in names TENSA does not have is kept, and is among the notes of the case.
    The dynamic models are the ``devices`` of the document: its ``dynamics`` is the list an
    engine is given (:func:`~tensa.engines.language.plain.plain_document`) and is empty here.
    Raises :class:`CaseLoadError` for a file that cannot be read.
    """
    read = _read(path, addfiles)
    document = with_unknown_names(read.held.document)
    if document is read.held.document:
        return read
    return replace(read, held=open_case(document, read.held.handles))


def _own_document(data: Mapping[str, Any]) -> CaseDocument:
    """A document of TENSA's own language, which a person or any program can have written."""
    document = validate_case_document(data)
    require_devices(document)
    return document


def _read(path: Path, addfiles: Sequence[Path] | None) -> ReadCase:
    if not path.exists():
        raise CaseLoadError(str(path), "file does not exist")
    addfiles = _without_its_metadata(path, addfiles or ()) or None
    system = system_of(path)
    if system is not None and system.exists() and reader_of(system) is _sienna:
        raise CaseLoadError(
            str(path), f"this file goes with {system.name} and is read with it, so open {system.name}"
        )
    if addfiles and path.suffix.lower() != ".raw":
        # The other formats have the dynamic models of a case in its one file.
        raise CaseLoadError(str(path), "a dynamic data file goes with a PSS/E .raw file only")
    try:
        if path.suffix.lower() == ".json" and HELD_MARK.encode() in _head(path):
            data = json.loads(path.read_text(encoding="utf-8"))
            _own_document(data["document"])
            held = from_dict(data)
            return ReadCase(held, book_of(held))
        if path.suffix.lower() == ".json" and _DOCUMENT_MARK in _head(path):
            held = open_case(_own_document(json.loads(path.read_text(encoding="utf-8"))))
            return ReadCase(held, book_of(held))
        if path.suffix.lower() == ".xlsx" and is_tensa_workbook(path):
            held = open_workbook(path)
            return ReadCase(held, book_of(held))
        read = reader_of(path)
        if read is None:
            found = read_with_andes(path, addfiles)
            if path.suffix.lower() not in (".raw", ".m"):
                return found
            whole = _with_what_it_states(_with_what_is_left_out(found, path))
            if path.suffix.lower() != ".raw":
                return whole
            told = _with_fault_reactances(whole.held.document)
            return ReadCase(open_case(told, whole.held.handles), whole.book, whole.identity)
        held = open_case(read(path))
    except CaseLoadError:
        raise
    except Exception as exc:  # noqa: BLE001 - whatever a reader raises, the file is not opened
        raise CaseLoadError(str(path), str(exc)) from exc
    return ReadCase(held, book_of(held))


__all__ = ["VERAGRID_SUFFIXES", "program_of", "read_case_file", "reader_of"]
