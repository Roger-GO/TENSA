"""Build a VeraGrid grid from an exchange and name its devices by TENSA key."""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

from tensa.core.errors import AndesAppError
from tensa.engines.case_doc import CaseDocument, system_base, validate_case_document
from tensa.engines.doc_raw import RAW_CHARGING, charging_shunts, on_system_base
from tensa.engines.file_numbers import numbered_for_files
from tensa.engines.keys import bus_key, generator_key, load_key, shunt_key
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


def _number(code: object) -> int:
    """The integer bus number held by a VeraGrid bus code."""
    try:
        return int(str(code).strip())
    except ValueError as exc:
        raise AndesAppError(f"VeraGrid returned a non-numeric bus code {code!r}") from exc


def _device_id(device: Any) -> str:
    """The final id component of the code VeraGrid gives a PSS/E device."""
    code = str(getattr(device, "code", "")).strip()
    if not code:
        raise AndesAppError(f"VeraGrid gave {device!r} no device id")
    return code.replace("-", "_").split("_")[-1]


def _put(mapping: dict[str, Any], key: str, device: Any) -> None:
    if key in mapping:
        raise AndesAppError(f"two VeraGrid devices have the key {key}")
    mapping[key] = device


def _check_document(document: CaseDocument, keys: KeyMap) -> None:
    """Refuse a translation that lost an element, naming the first missing key."""
    for key in [bus.key for bus in document.buses]:
        if key not in keys.buses:
            raise AndesAppError(f"the VeraGrid grid has no bus for document key {key}")
    branch_records: list[Any] = [*document.lines, *document.transformers]
    for record in branch_records:
        if record.key not in keys.branches:
            raise AndesAppError(f"the VeraGrid grid has no branch for document key {record.key}")
    for kind, records, mapping in (
        ("generator", document.generators, keys.generators),
        ("load", document.loads, keys.loads),
        ("shunt", document.shunts, keys.shunts),
    ):
        for record in records:
            if record.key not in mapping:
                raise AndesAppError(
                    f"the VeraGrid grid has no {kind} for document key {record.key}"
                )


def _map_branches(document: CaseDocument, grid: Any, keys: KeyMap, *, in_order: bool) -> None:
    """Match the branches by their ends and circuit, as the document's records give them.

    A key is not read for this: it can name the two buses the other way round than the
    record has them. A MATPOWER file names no circuit, and ``in_order`` takes the branches
    between two buses in the order of the document, which is the order the file was written
    in. So are two of one circuit, which some cases have. VeraGrid keeps lines and
    transformers in lists of their own, so a device is first looked for among the records
    of its kind.
    """
    records: list[tuple[Any, str]] = [(record, "Line") for record in document.lines]
    records += [(record, "Transformer") for record in document.transformers]
    waiting = dict(enumerate(records))
    for branch in grid.get_branches():
        ends = (_number(branch.bus_from.code), _number(branch.bus_to.code))
        between = [
            (type(branch).__name__.startswith(kind), -place)
            for place, (record, kind) in waiting.items()
            if (record.from_bus, record.to_bus) == ends
        ]
        found = between
        if not in_order:
            circuit = _device_id(branch)
            found = [item for item in between if str(waiting[-item[1]][0].ckt).strip() == circuit]
            if not found and len(between) == 1:
                found = between
        if not found:
            raise AndesAppError(
                f"VeraGrid has a branch from bus {ends[0]} to bus {ends[1]} the case does not have"
            )
        record, _kind = waiting.pop(-max(found)[1])
        _put(keys.branches, record.key, branch)


def _map_injections(
    records: list[Any],
    devices: list[Any],
    mapping: dict[str, Any],
    key_of: Any,
    kind: str,
    in_order: bool,
) -> None:
    """Match bus injections to the document's ids, allowing for per-bus renumbering.

    VeraGrid can number devices sequentially on a bus instead of retaining the PSS/E id.
    Its id is used when it agrees with the document. A single remaining device on the bus
    is unambiguous otherwise; an ambiguous mismatch is refused rather than misnamed. A
    MATPOWER file has no ids, and ``in_order`` takes the devices of a bus in the order of
    the document, which is the order the file was written in.
    """
    for device in devices:
        number = _number(device.bus.code)
        parsed_key = None if in_order else key_of(number, _device_id(device))
        candidates = [
            record
            for record in records
            if record.bus == number and record.key not in mapping
        ]
        record = next((item for item in candidates if item.key == parsed_key), None)
        if candidates and (in_order or (record is None and len(candidates) == 1)):
            record = candidates[0]
        if record is None:
            named = "" if in_order else f" with device id {_device_id(device)!r}"
            raise AndesAppError(
                f"VeraGrid has a {kind} on bus {number}{named} that the case does not have"
            )
        _put(mapping, record.key, device)


def _place_loads_and_shunts(document: CaseDocument, grid: Any, keys: KeyMap) -> list[str]:
    """Put the loads and shunts of the case on a grid that was read from a MATPOWER file.

    The file has one demand and one shunt a bus and nothing of what is out of service, so what
    it gave is taken off again. An optimal power flow has loads of constant power: each takes
    what it does at 1 pu.
    """
    from VeraGridEngine.Devices.Injections.load import Load
    from VeraGridEngine.Devices.Injections.shunt import Shunt

    for load in list(grid.get_loads()):
        grid.delete_load(load)
    for shunt in list(grid.get_shunts()):
        grid.delete_shunt(shunt)
    buses = {bus.number: keys.buses[bus.key] for bus in document.buses}
    depends = 0
    for record in document.loads:
        p_part = q_part = 1.0
        if record.zip is not None:
            p_part, q_part = sum(record.zip.p), sum(record.zip.q)
            depends += record.in_service and any((*record.zip.p[:2], *record.zip.q[:2]))
        device = Load(
            name=record.key,
            P=(record.p_mw or 0.0) * p_part,
            Q=(record.q_mvar or 0.0) * q_part,
            active=record.in_service,
        )
        _put(keys.loads, record.key, grid.add_load(bus=buses[record.bus], api_obj=device))
    for held in document.shunts:
        made = Shunt(
            name=held.key, G=held.g_mw or 0.0, B=held.b_mvar or 0.0, active=held.in_service
        )
        _put(keys.shunts, held.key, grid.add_shunt(bus=buses[held.bus], api_obj=made))
    if not depends:
        return []
    return [
        f"Loads that depend on the voltage: {depends}. The optimal power flow takes them as constant, "
        "at what they take at 1 pu."
    ]


def _drop_charging_shunts(document: CaseDocument, grid: Any) -> None:
    """Take out the shunts that stand for the charging of transformers in the RAW file.

    VeraGrid has a place for that charging on the transformer, which
    :func:`_hold_branches` fills.
    """
    standing = {(bus, ident) for _key, bus, ident, _mvar, _on in charging_shunts(document)}
    if not standing:
        return
    for shunt in list(grid.get_shunts()):
        if (_number(shunt.bus.code), _device_id(shunt)) in standing:
            grid.delete_shunt(shunt)


def _hold_branches(document: CaseDocument, grid: Any, keys: KeyMap) -> None:
    """Give every branch the impedance, charging, ratio and rating the case has.

    VeraGrid makes a transformer of a line between two buses of different nominal
    voltages, with a ratio of its own, and a RAW transformer record has no place for
    charging. A phase shift is only checked: one that came in differently is refused.
    """
    buses = {bus.number: bus for bus in document.buses}
    base_mva = system_base(document)
    values: dict[str, tuple[Any, float, float, float]] = {
        line.key: (line, 1.0, 1.0, 0.0) for line in document.lines
    }
    for record in document.transformers:
        scale, ratio = on_system_base(record, buses, base_mva)
        values[record.key] = (record, scale, ratio, record.shift_deg or 0.0)
    for key, branch in list(keys.branches.items()):
        held, scale, ratio, shift_deg = values[key]
        if held.x_pu is None:
            raise AndesAppError(f"branch {key} has no reactance in the case")
        branch.R = (held.r_pu or 0.0) * scale
        branch.X = held.x_pu * scale
        branch.B = (held.b_pu or 0.0) / scale
        branch.rate = held.rate_a_mva or 0.0
        # VeraGrid's optimizations hold a watched branch to its rating, and no rating is a rating
        # of 0 MVA to them.
        branch.monitor_loading = bool(held.rate_a_mva)
        if (
            not hasattr(branch, "delete_virtual_taps")
            and branch.bus_from.Vnom != branch.bus_to.Vnom
        ):
            # A line between buses of different nominal voltages has a ratio in VeraGrid,
            # which only a transformer lets be set.
            made = grid.convert_line_to_transformer(branch)
            if made is None:
                raise AndesAppError(f"VeraGrid cannot hold branch {key} between its buses")
            made.code = branch.code
            branch = keys.branches[key] = made
        if hasattr(branch, "delete_virtual_taps"):
            branch.delete_virtual_taps()
            branch.tap_module = ratio
            phase = float(branch.tap_phase)
        else:
            phase = 0.0
            if abs(ratio - 1.0) > 1e-9:
                raise AndesAppError(f"VeraGrid took branch {key} for a line; its ratio is {ratio:g}")
        if abs(phase - math.radians(shift_deg)) > 1e-6:
            raise AndesAppError(
                f"VeraGrid read the phase shift of branch {key} as {math.degrees(phase):g} "
                f"degrees; the case has {shift_deg:g}"
            )


def build_grid(
    exchange: dict[str, Any], *, for_opf: bool = False
) -> tuple[Any, KeyMap, list[str]]:
    """Read the exchange into a new grid and check its identity against the document.

    An OPF reads the MATPOWER file because that is where the exchange carries costs.
    Other studies read PSS/E, with the dynamic file supplied through FileOpenOptions.
    File-open errors are refusals rather than a partially identified grid.
    """
    document = numbered_for_files(validate_case_document(exchange["document"]))
    if for_opf:
        filename = exchange.get("matpower")
        if filename is None:
            raise AndesAppError("this exchange has no MATPOWER file, so VeraGrid cannot run an OPF")
        options = None
    else:
        filename = exchange.get("raw")
        if filename is None:
            raise AndesAppError("the exchange has no PSS/E raw file")
        from VeraGridEngine.IO.file_open import FileOpenOptions

        options = FileOpenOptions(psse_dyr_file=str(exchange.get("dyr") or ""))

    from VeraGridEngine.IO.file_open import FileOpen

    opener = FileOpen(str(filename), options=options)
    grid = opener.open()
    if grid is None:
        raise AndesAppError(f"VeraGrid could not open {filename}")
    errors = _logger_sentences(opener.logger, "error")
    if errors:
        raise AndesAppError("VeraGrid refused the case: " + "; ".join(errors))
    # A tap that falls between two steps of a tap changer the case does not describe is
    # kept as it is, and _hold_branches undoes what the other remark is about, so neither
    # tells a user anything. Records of the .dyr file it left out are told by unit below.
    remarks = [
        text
        for text in _logger_sentences(opener.logger, "warning")
        if "tap position is not integer" not in text
        and "DYR assembly" not in text
        and "due to excessive nominal voltage difference" not in text
    ]
    # What the file read here leaves out, but for the charging, which _hold_branches puts
    # back on the transformers.
    left_out = exchange.get("matpower_notes" if for_opf else "notes", [])
    notes = [*(note for note in left_out if not note.startswith(RAW_CHARGING)), *remarks]
    without_models = {} if for_opf else _units_left_out(opener.logger, exchange.get("dyr"))

    controlled_buses = {bus.number for bus in document.buses if bus.type in ("pv", "ref")}
    for generator in grid.get_generators():
        if _number(generator.bus.code) in controlled_buses:
            # Equal reactive limits otherwise make VeraGrid treat the unit as fixed Q.
            generator.is_controlled = True

    if not for_opf:
        _drop_charging_shunts(document, grid)
        # An optimal power flow takes only the angle from its reference bus.
        drop_empty_references(grid)
    keys = KeyMap()
    held = {bus.number: bus.key for bus in document.buses}
    for bus in grid.buses:
        number = _number(bus.code)
        _put(keys.buses, held.get(number, bus_key(number)), bus)
        if bus.Vmax == 0.0:
            # No limit, as the exchange writes it. VeraGrid holds every bus to a pair, and a
            # study that reads the limits takes them from the case or the request.
            bus.Vmin, bus.Vmax = 0.9, 1.1
    _map_branches(document, grid, keys, in_order=for_opf)
    _map_injections(document.generators, grid.get_generators(), keys.generators, generator_key, "generator", for_opf)
    for record in document.generators:
        if (found := without_models.get((record.bus, str(record.id).strip()))) is not None:
            models, reason = found
            keys.left_out[record.key] = f"{', '.join(models)}: {reason}"
    notes.extend(
        f"VeraGrid left out the dynamic models of {key} ({said})." for key, said in keys.left_out.items()
    )
    if for_opf:
        notes.extend(_place_loads_and_shunts(document, grid, keys))
    else:
        _map_injections(document.loads, grid.get_loads(), keys.loads, load_key, "load", False)
        _map_injections(document.shunts, grid.get_shunts(), keys.shunts, shunt_key, "shunt", False)

    _check_document(document, keys)
    _hold_branches(document, grid, keys)
    conductance = sum(shunt.g_mw or 0.0 for shunt in document.shunts if shunt.in_service)
    if conductance:
        notes.append(
            f"VeraGrid's DC power flow leaves out the {conductance:.4g} MW the shunts draw."
        )
    return grid, keys, notes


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
