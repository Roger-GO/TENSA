"""The VeraGrid grid of an exchange, with its devices by TENSA key and its dynamic models."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from tensa.core.errors import AndesAppError
from tensa.engines.case_doc import DYNAMICS_NOTE, CaseDocument, validate_case_document
from tensa.engines.file_numbers import numbered_for_files
from tensa.engines.language.plain import BRANCH_SHUNTS_LEFT_OUT, SWITCHED_SHUNT_FIXED
from tensa.engines.veragrid.build import NO_FREQUENCY, GridBuilder
from tensa.engines.veragrid.keymap import KeyMap


def _logger_sentences(logger: Any, severity: str) -> list[str]:
    """Read one severity from VeraGrid's file logger without relying on column order."""
    try:
        records = logger.to_df().to_dict(orient="records")
    except (AttributeError, TypeError, ValueError):
        return []
    sentences: list[str] = []
    for record in records:
        level = str(record.get("Severity", record.get("severity", ""))).lower()
        if severity not in level:
            continue
        text = str(record.get("Comment", record.get("Message", record))).strip()
        device = str(record.get("Device", "")).strip()
        if device and device not in text:
            text = f"{device}: {text}"
        if text:
            sentences.append(text)
    return list(dict.fromkeys(sentences))  # a study of several steps says a thing at each


#: A line of VeraGrid's log inside the text of an exception: the time, the severity, what it says.
_LOG_LINE = re.compile(r"\d{2}:\d{2}:\d{2} (\w+): *(.*?) *(?=\n|$|\d{2}:\d{2}:\d{2} \w+:)")


def reason_of(exc: BaseException) -> str:
    """What an exception of VeraGrid says, with the log it carries cut to its errors."""
    text = str(exc)
    logged = _LOG_LINE.findall(text)
    if not logged:
        return text.strip()
    said = text[: _LOG_LINE.search(text).start()].strip()  # type: ignore[union-attr]
    errors = dict.fromkeys(line for severity, line in logged if severity.lower() == "error")
    return " ".join([said, *errors]).strip()


#: How VeraGrid's reader begins the reason it left the dynamic records of a unit out.
_NOT_READ = re.compile(r"^DYR assembly (?:not activated: )?")


def _records_by_line(dyr: str) -> dict[int, tuple[int, str, str]]:
    """The bus, the machine id and the model of each record of a .dyr file, by its first line."""
    found: dict[int, tuple[int, str, str]] = {}
    waiting: list[str] = []
    first = 0
    for number, line in enumerate(Path(dyr).read_text(encoding="utf-8").splitlines(), start=1):
        parts = line.split("/")
        for place, part in enumerate(parts):
            words = part.replace("'", " ").replace(",", " ").split()
            if words and not waiting:
                first = number
            waiting += words
            if place < len(parts) - 1:
                if len(waiting) >= 3 and waiting[0].isdigit():
                    found[first] = (int(waiting[0]), waiting[2], waiting[1])
                waiting = []
    return found


def _units_left_out(logger: Any, dyr: str | None) -> dict[tuple[int, str], tuple[list[str], str]]:
    """The units whose dynamic records VeraGrid left out: their models, and the reason it gave.

    It leaves out every record of a unit for a fault in one, says so once a record, and
    names the record by its line in the file alone.
    """
    if dyr is None:
        return {}
    by_line = _records_by_line(dyr)
    left: dict[tuple[int, str], tuple[list[str], str]] = {}
    for row in logger.to_df().to_dict(orient="records"):
        message = str(row.get("Message", ""))
        if row.get("Class") != "DYR" or not _NOT_READ.match(message):
            continue
        try:
            bus, ident, model = by_line[int(row["Value"])]
        except (KeyError, TypeError, ValueError):
            continue
        models, _reason = left.setdefault((bus, ident), ([], _NOT_READ.sub("", message)))
        models.append(model)
    return left


def _attach_dynamics(document: CaseDocument, grid: Any, keys: KeyMap, dyr: str) -> list[str]:
    """Give the units the dynamic models of a ``.dyr`` file, and answer what VeraGrid says of it.

    VeraGrid puts the models of a unit together from its records as it reads them: which of two
    limits holds, what a speed input is, how an exciter starts. Nothing but its reader of such
    files does that, so the file is read, and its records are matched to the devices the grid
    has already by the bus and the id. The rest of the source is what the reader asks of the
    static data: the output, the rating and the source impedance of each machine, the voltage
    each bus starts from, and the loads.
    """
    from VeraGridEngine.basic_structures import Logger
    from VeraGridEngine.IO.raw.auxiliary_to_veragrid import PsseAuxiliaryConverter
    from VeraGridEngine.IO.raw.psse_circuit import PsseCircuit
    from VeraGridEngine.IO.raw.versioned.v33.bus import RawBusV33
    from VeraGridEngine.IO.raw.versioned.v33.generator import RawGeneratorV33
    from VeraGridEngine.IO.raw.versioned.v33.load import RawLoadV33

    source = PsseCircuit()
    source.REV, source.SBASE, source.BASFRQ = 33, float(grid.Sbase), float(grid.fBase)
    records = {bus.number: bus for bus in document.buses}
    for bus in document.buses:
        place = RawBusV33()
        place.I, place.NAME, place.BASKV = bus.number, bus.name or "", bus.vn_kv or 1.0
        place.VM = 1.0 if bus.v_pu is None else bus.v_pu
        place.VA = bus.angle_deg or 0.0
        source.buses.append(place)
    for load in document.loads:
        device, drawn = keys.loads[load.key], RawLoadV33()
        drawn.I, drawn.ID, drawn.STATUS = load.bus, str(load.id).strip(), int(load.in_service)
        drawn.AREA, drawn.ZONE = records[load.bus].area or 1, records[load.bus].zone or 1
        drawn.PL, drawn.QL = device.P, device.Q
        drawn.IP, drawn.IQ, drawn.YP, drawn.YQ = device.Ir, -device.Ii, device.G, device.B
        source.loads.append(drawn)
    for unit in document.generators:
        machine = RawGeneratorV33()
        machine.I, machine.ID, machine.STAT = unit.bus, str(unit.id).strip(), int(unit.in_service)
        machine.PG, machine.QG = unit.p_mw or 0.0, unit.q_mvar or 0.0
        machine.MBASE = unit.mbase_mva or source.SBASE
        machine.ZR = unit.r_source_pu or 0.0
        # PSS/E's own value for a machine whose record leaves the reactance out.
        machine.ZX = 1.0 if unit.x_source_pu is None else unit.x_source_pu
        machine.RT, machine.XT = 0.0, 0.0
        source.generators.append(machine)
    source.read_auxiliary_file(dyr)
    logger = Logger()
    logger += source.auxiliary_logger
    buses = {bus.number: keys.buses[bus.key] for bus in document.buses}
    converter = PsseAuxiliaryConverter(source, grid, buses, logger)
    branches: list[Any] = [*document.lines, *document.transformers]
    for branch in branches:
        ends = (branch.from_bus, branch.to_bus, str(branch.ckt).strip())
        converter.branches.setdefault(ends, []).append(keys.branches[branch.key])
    converter.convert()
    errors = _logger_sentences(logger, "error")
    if errors:
        raise AndesAppError("VeraGrid refused the dynamic models: " + "; ".join(errors))
    left_out = _units_left_out(logger, dyr)
    for record in document.generators:
        if (found := left_out.get((record.bus, str(record.id).strip()))) is not None:
            models, reason = found
            keys.left_out[record.key] = f"{', '.join(models)}: {reason}"
    return [
        *(text for text in _logger_sentences(logger, "warning") if "DYR assembly" not in text),
        *(
            f"VeraGrid left out the dynamic models of {key} ({said})."
            for key, said in keys.left_out.items()
        ),
    ]


def _of_the_case(
    exchange: dict[str, Any], document: CaseDocument, *, dynamics: bool, steps: bool
) -> list[str]:
    """What the case itself says of what an engine is given of it.

    The notes on the files of the exchange are left alone, since the grid is not read from
    them, but for those on the dynamic models, which are. ``steps`` is whether the grid has the
    steps of the switched shunts, of which the builder then says what there is to say.
    """
    taken = (BRANCH_SHUNTS_LEFT_OUT, SWITCHED_SHUNT_FIXED) if steps else (BRANCH_SHUNTS_LEFT_OUT,)
    own = [
        note
        for note in document.notes
        if note != DYNAMICS_NOTE and not note.startswith(taken)
    ]
    return [*own, *(str(note) for note in exchange.get("dynamics_notes") or [] if dynamics)]


def build_grid(
    exchange: dict[str, Any], *, for_opf: bool = False, for_file: bool = False
) -> tuple[Any, KeyMap, list[str]]:
    """The VeraGrid grid of the exchange's document, its devices by key, and what to say of it.

    One grid serves every study. An optimal power flow (``for_opf``) reads no dynamic models
    and takes each load as constant. ``for_file`` is the grid of the ``.veragrid`` file, which
    holds more than a study is given (see ``build.py``).
    """
    document = numbered_for_files(validate_case_document(exchange["document"]))
    grid, keys, said = GridBuilder(document, for_file=for_file).build()
    dyr = None if for_opf else exchange.get("dyr")
    notes = _of_the_case(exchange, document, dynamics=not for_opf, steps=for_file)
    if dyr:
        notes.extend(_attach_dynamics(document, grid, keys, str(dyr)))
    notes.extend(said)
    if for_opf:
        notes = [note for note in notes if not note.startswith(NO_FREQUENCY)]
        notes.extend(_loads_at_nominal(keys))
    elif not for_file:
        # An optimal power flow takes only the angle from its reference bus.
        drop_empty_references(grid)
    return grid, keys, list(dict.fromkeys(notes))


def _loads_at_nominal(keys: KeyMap) -> list[str]:
    """Make each load one of constant power, at what it takes at 1 pu, which is what a dispatch
    serves."""
    varying = 0
    for load in keys.loads.values():
        current, admittance = complex(load.Ir, -load.Ii), complex(load.G, -load.B)
        if not current and not admittance:
            continue
        total = complex(load.P, load.Q) + current + admittance
        load.P, load.Q = total.real, total.imag
        load.Ir = load.Ii = load.G = load.B = 0.0
        varying += 1
    if not varying:
        return []
    return [
        f"Loads that depend on the voltage: {varying}. The optimal power flow takes them as "
        "constant, at what they take at 1 pu."
    ]


def drop_empty_references(grid: Any) -> list[Any]:
    """Takes the reference off each bus that has no unit in service, and answers those buses.

    A reference bus is a source for VeraGrid with or without a unit. One without holds
    nothing here, so no power comes from a unit the case does not have.
    """
    supplied = {id(unit.bus) for unit in grid.get_generators() if unit.active}
    dropped = [bus for bus in grid.buses if bus.is_slack and id(bus) not in supplied]
    for bus in dropped:
        bus.is_slack = False
    return dropped


def leave_out_unreferenced(grid: Any, keys: KeyMap) -> list[str]:
    """Switch off each part of the network without a reference bus that has a unit in service,
    and answer the keys of its buses that were in service.

    For a study that measures from the reference buses. Where a part has none, VeraGrid's
    power flow lets a unit there that holds a voltage take the place, or gives the part no
    voltage at all, and a method that then solves for every other bus has nothing to hold.
    """
    drop_empty_references(grid)
    near: dict[int, list[Any]] = {}
    for branch in grid.get_branches():
        first, second = branch.bus_from, branch.bus_to
        if branch.active and first.active and second.active:
            near.setdefault(id(first), []).append(second)
            near.setdefault(id(second), []).append(first)
    waiting = [bus for bus in grid.buses if bus.active and bus.is_slack]
    reached = {id(bus) for bus in waiting}
    while waiting:
        for bus in near.get(id(waiting.pop()), []):
            if id(bus) not in reached:
                reached.add(id(bus))
                waiting.append(bus)
    left_out = [key for key, bus in keys.buses.items() if bus.active and id(bus) not in reached]
    for key in left_out:
        keys.buses[key].active = False
    return left_out


def splitting_branches(grid: Any) -> set[int]:
    """The branches (by ``id``) whose loss alone splits the network."""
    import networkx as nx

    graph = nx.MultiGraph()
    for branch in grid.get_branches():
        first, second = branch.bus_from, branch.bus_to
        if branch.active and first.active and second.active and first is not second:
            graph.add_edge(id(first), id(second), key=id(branch))
    simple = nx.Graph(graph)
    return {
        next(iter(graph[first][second]))
        for first, second in nx.bridges(simple)
        if graph.number_of_edges(first, second) == 1
    }


__all__ = ["build_grid", "drop_empty_references", "splitting_branches"]
