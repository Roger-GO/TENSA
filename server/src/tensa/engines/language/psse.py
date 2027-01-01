"""The dynamic data of a case document as PSS/E ``.dyr`` records, and records read into it.

PSS/E's dynamic file is what Sienna, VeraGrid and ANDES can all read, so it is how a case
reaches them and how one saved by another program comes in. The layout of each record is in the
catalogue (``psse`` of a kind), so nothing here names a model and no engine is imported.

A record begins with the number of a bus and the id of a unit on it, which stand for the
machine, the exciter or the converter of that unit. It has no place for whether the element is
in service, and none for the base of a machine, its resistance or the voltages of its
transformer: those go in the ``.raw`` file beside it (``tensa.engines.doc_raw``).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from itertools import count
from typing import Any

from tensa.engines.case_doc import (
    CaseDocument,
    DeviceRecord,
    LineRecord,
    TransformerRecord,
    system_base,
)
from tensa.engines.file_numbers import numbered_for_files
from tensa.engines.keys import named
from tensa.engines.language import kinds, references
from tensa.engines.roles import IN_A_UNIT

#: How a saturation is switched off by the ANDES names of its params. In a record the same
#: numbers are a saturation; there it is switched off with zeros.
_SATURATION_OFF: tuple[tuple[tuple[str, ...], tuple[float, ...]], ...] = (
    (("S10", "S12"), (0.0, 1.0)),
    (("E1", "SE1", "E2", "SE2"), (0.0, 0.0, 1.0, 1.0)),
)
#: A kind PSS/E does not have, written as one with the same parameters, and what differs.
_WRITTEN_AS = {
    "TGOV1N": ("TGOV1", "its reference is summed before the droop there and after it here"),
}
#: The params a record has one constant for with another one: the subtransient reactance of a
#: round rotor machine is the same on both axes there.
_ONE_CONSTANT: Mapping[str, Mapping[str, str]] = {"GENROU": {"xq2": "xd2"}}


#: The groups whose elements are of the network, which the ``.raw`` file is for, or only watch it.
_NOT_DYNAMIC = frozenset(
    {"Calculation", "Collection", "FreqMeasurement", "Information", "OutputSelect", "PhasorMeasurement"}
    | {"StaticShunt"}
)


class _Bases:
    """What a constant given on the ratings of an element is in a record.

    A record has no rating: its constants are on the MVA base the unit has in the ``.raw`` file
    and on the voltage of its bus. A machine or a turbine rated otherwise has them converted.
    """

    def __init__(self, document: CaseDocument) -> None:
        self._devices = {device.key: device for device in document.devices}
        self._power = {
            unit.key: unit.mbase_mva or system_base(document) for unit in document.generators
        }
        self._volts = {bus.key: bus.vn_kv for bus in document.buses}

    def _machine_of(self, device: DeviceRecord) -> DeviceRecord | None:
        """The machine or converter ``device`` acts on, itself where it is one."""
        seen: set[str] = set()
        waiting = [device]
        while waiting:
            at = waiting.pop(0)
            if at.key in seen:
                continue
            seen.add(at.key)
            if str(at.refs.get("gen")) in self._power:
                return at
            named_there = (at.refs.get(param) for param in references(at.kind))
            waiting += [self._devices[key] for key in named_there if isinstance(key, str) and key in self._devices]
        return None

    def ratios(self, device: DeviceRecord) -> tuple[float, float, float]:
        """The power of the machine, the power of the turbine and the voltage ``device`` is rated
        for, each as a multiple of what its record is on. A rating not given is the one there."""
        machine = self._machine_of(device)
        if machine is None:
            return 1.0, 1.0, 1.0
        power = self._power[str(machine.refs["gen"])]
        volts = self._volts.get(str(machine.refs.get("bus")))
        own, of_turbine = machine.params.get("Sn"), device.params.get("Tn")
        rated = machine.params.get("Vn")
        s = float(own) / power if isinstance(own, int | float) and own else 1.0
        t = float(of_turbine) / power if isinstance(of_turbine, int | float) and of_turbine else s
        v = float(rated) / volts if isinstance(rated, int | float) and rated and volts else 1.0
        return s, t, v

    def times(self, device: DeviceRecord, quantity: str | None) -> float:
        """What a constant per unit of ``quantity`` is multiplied by in the record of ``device``."""
        s, t, v = self.ratios(device)
        one = (quantity or "").removeprefix("1 / ")
        scale = {
            "machine power": s,
            "turbine power": t,
            "machine current": s / v,
            "machine impedance": v * v / s,
        }.get(one, 1.0)
        return 1.0 / scale if quantity != one and quantity else scale


def ratings_of_their_own(document: CaseDocument) -> dict[str, list[str]]:
    """The devices with a rating other than that of their unit and its bus, by the parameter.

    A program that has a model on the base of its unit gets the constants converted, and has no
    place for the rating itself.
    """
    bases = _Bases(document)
    found: dict[str, list[str]] = {}
    for device in document.devices:
        _machine, turbine, voltage = bases.ratios(device)
        for name, off in (
            ("Tn", not math.isclose(turbine, 1.0, rel_tol=1e-9)),
            ("Vn", not math.isclose(voltage, 1.0, rel_tol=1e-9)),
            ("fn", document.freq_hz is not None and device.params.get("fn") != document.freq_hz),
        ):
            if off and device.params.get(name) and name in kinds()[device.kind]["params"]:
                found.setdefault(f"{name} of {device.kind}", []).append(device.key)
    return found


@dataclass
class WrittenRecords:
    """A dynamic file and what could not be put in it."""

    text: str
    written: list[str] = field(default_factory=list)
    left_out: dict[str, str] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    with_a_name: list[str] = field(default_factory=list)

    def said(self, *, for_a_run: bool = False) -> list[str]:
        """What is not in the file and what is written another way, a sentence each.

        A name changes nothing ``for_a_run``, so nothing is said of names there.
        """
        by_reason: dict[str, list[str]] = {}
        for key, reason in self.left_out.items():
            by_reason.setdefault(reason, []).append(key)
        return [
            *(f"{named(keys)}: not in the .dyr file, since {reason}" for reason, keys in by_reason.items()),
            *self.notes,
            *(
                [f"{named(self.with_a_name)}: a .dyr record has no name, so theirs are not in the file"]
                if self.with_a_name and not for_a_run
                else []
            ),
        ]


@dataclass
class ReadRecords:
    """The elements of a dynamic file, and the records that could not be read."""

    devices: list[DeviceRecord] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def _token(value: Any) -> str:
    """One value, so that reading it gives the same number."""
    if isinstance(value, str):
        return f"'{value.replace(chr(39), ' ')}'"
    number = float(value)
    if not math.isfinite(number):
        return "0"
    return str(int(number)) if number == int(number) and abs(number) < 1e15 else repr(number)


def _lines(tokens: list[str]) -> str:
    """A record on lines under a hundred characters, the last with its slash."""
    lines = [""]
    for token in tokens:
        if len(lines[-1]) + len(token) > 90:
            lines.append("")
        lines[-1] = f"{lines[-1]} {token}" if lines[-1] else token
    return "\n".join(lines) + " /\n"


def _is_reference_to_bus(kind: str, param: str) -> bool:
    return references(kind).get(param, {}).get("to") in ("Bus", "ACNode", "ACTopology")


def _branches(document: CaseDocument) -> dict[tuple[int, int, str], str]:
    """The key of each branch by its two buses and its circuit."""
    branches: list[LineRecord | TransformerRecord] = [*document.lines, *document.transformers]
    return {(item.from_bus, item.to_bus, item.ckt.strip()): item.key for item in branches}


def write_records(document: CaseDocument, taken: Callable[[str], bool] | None = None) -> WrittenRecords:
    """The dynamic elements of ``document`` as the text of a ``.dyr`` file.

    ``taken`` says which kinds the program the file is for can read; the others are left out
    and named, as is an element PSS/E has no record for, and one that acts on an element left
    out: the record would name a unit on which there is nothing for it. A unit goes by the id it
    has in the ``.raw`` file beside this one, which is not always the one of the case.
    """
    from tensa.engines.doc_raw import with_raw_ids

    document = with_raw_ids(numbered_for_files(document))
    devices = {record.key: record for record in document.devices}
    units = {unit.key: (unit.bus, unit.id) for unit in document.generators}
    running = {unit.key: unit.in_service for unit in document.generators}
    buses = {bus.key: bus.number for bus in document.buses}
    branches = {key: ends for ends, key in _branches(document).items()}
    done = WrittenRecords("")
    bases = _Bases(document)

    def place_of(key: str, seen: frozenset[str] = frozenset()) -> tuple[int, str] | None:
        """The bus and the unit a device is on, along what it is connected to."""
        if key in units:
            return units[key]
        if key not in devices or key in seen:
            return None
        named = devices[key].refs
        own = references(devices[key].kind)
        # The unit first: a remote bus is also a reference, and says nothing of where it is.
        for param in own:
            if (
                isinstance(named.get(param), str)
                and not _is_reference_to_bus(devices[key].kind, param)
                and (found := place_of(str(named[param]), seen | {key})) is not None
            ):
                return found
        bus = named.get("bus")
        if isinstance(bus, str) and bus in buses:
            return buses[bus], str(devices[key].params.get("id", "1"))
        return None

    def lacking(key: str, seen: frozenset[str] = frozenset()) -> str:
        """Why a device cannot be written, or an empty text."""
        record = devices[key]
        name = _WRITTEN_AS.get(record.kind, (record.kind, ""))[0]
        # Whether a unit is in service is in the ``.raw``, and its machine follows it.
        if not record.in_service and (name not in _MACHINES or running.get(str(record.refs.get("gen")))):
            return "a record cannot say that it is out of service"
        if "psse" not in kinds().get(name, {}):
            return f"PSS/E has no record for {record.kind}"
        if taken is not None and not taken(name):
            return f"{name} is not read"
        for param, item in references(record.kind).items():
            other = record.refs.get(param)
            if (
                item.get("required")
                and isinstance(other, str)
                and other in devices.keys() - seen
                and lacking(other, seen | {key})
            ):
                return f"it acts on {other}, which is left out"
        return ""

    parts: list[str] = []
    told: dict[str, set[str]] = {}
    for record in document.devices:
        name, difference = _WRITTEN_AS.get(record.kind, (record.kind, ""))
        layout = kinds().get(name, {}).get("psse")
        if kinds()[record.kind]["group"] in _NOT_DYNAMIC:
            continue
        said = told.setdefault(record.key, set())
        if reason := lacking(record.key):
            done.left_out[record.key] = reason
            continue
        place = place_of(record.key)
        if place is None:
            done.left_out[record.key] = "it is on no unit and no bus of the case"
            continue
        if layout is None and record.values is None:
            done.left_out[record.key] = "its constants are not given"
            continue
        off = {
            param
            for names, values in _SATURATION_OFF
            if tuple(record.params.get(item) for item in names) == values
            for param in names
        }
        said |= off
        params = kinds().get(name, {}).get("params", {})
        # A record that has the rating of the turbine is on it, and is written as it is.
        on_its_own = "Tn" in (layout or ())
        converted: list[str] = []

        def in_the_record(
            param: str,
            value: Any,
            record: DeviceRecord = record,
            params: Mapping[str, Any] = params,
            on_its_own: bool = on_its_own,
            converted: list[str] = converted,
        ) -> Any:
            times = 1.0 if on_its_own else bases.times(record, params[param].get("per_unit_of"))
            if not value or math.isclose(times, 1.0, rel_tol=1e-9):
                return value
            converted.append(param)
            return float(value) * times

        values: list[Any] = []
        missing: list[str] = []
        for item in layout or ():
            if isinstance(item, str):
                value: Any = record.params.get(item, kinds()[name]["params"][item]["default"])
                if value is None:
                    missing.append(item)
                    value = 0
                if item in off or (item == "VCL" and float(value) < 0):
                    # A lower voltage threshold no voltage is under is none, which is a zero there.
                    value = 0
                    said.add(item)
                value = in_the_record(item, value)
            elif "param" in item:
                value = record.params.get(item["param"], kinds()[name]["params"][item["param"]]["default"])
                value = in_the_record(item["param"], float(value or 0) * item["times"])
            elif "bus" in item:
                value = buses.get(str(record.refs.get(item["bus"])), 0)
            elif "unit" in item:
                other = place_of(str(record.refs.get(item["unit"])))
                value = 0 if other is None else _id(other[1]) if item["take"] == "id" else other[0]
            else:
                ends = branches.get(str(record.refs.get(item["branch"])))
                value = ("0" if item["end"] == "circuit" else 0) if ends is None else (
                    ends[("from", "to", "circuit").index(item["end"])]
                )
            values.append(value)
        for own, alike in _ONE_CONSTANT.get(name, {}).items():
            given, written = record.params.get(own), record.params.get(alike)
            if given is not None and written is not None and given != written:
                said.add(own)
                done.notes.append(
                    f"{record.key}: {name} has one constant for {alike} and {own}; {own} is "
                    f"{given:g} here and is read back as {written:g}"
                )
        if converted:
            done.notes.append(
                f"{record.key}: {', '.join(converted)} of {name} are written on the MVA base of the unit "
                "and the voltage of its bus, since a record has no rating of its own"
            )
        if not math.isclose(bases.ratios(record)[2], 1.0, rel_tol=1e-9) and {"S10", "S12"} & set(params):
            done.notes.append(
                f"{record.key}: S10 and S12 of {name} are at the rated voltage of the machine here "
                "and are read back at the voltage of its bus"
            )
        if missing:
            done.notes.append(f"{record.key}: {', '.join(missing)} of {name} is not given and is written as 0")
        if difference:
            done.notes.append(f"{record.key}: {record.kind} is written as {name}; {difference}")
        said.update(converted, missing)
        parts.append(
            _lines([_token(place[0]), f"'{name}'", _token(_id(place[1])), *map(_token, values or record.values or [])])
        )
        done.written.append(record.key)
    done.text = "".join(parts)
    done.notes += _without_a_place(document, done, told)
    done.with_a_name = [key for key in done.written if devices[key].name]
    return done


def _as_written(one: Any, other: Any) -> bool:
    """Whether a value given and a value read back are the same one."""
    if isinstance(one, int | float) and isinstance(other, int | float):
        return one == other or math.isclose(one, other, rel_tol=1e-9)
    return str(one).strip() == str(other).strip()


def _without_a_place(
    document: CaseDocument, done: WrittenRecords, told: Mapping[str, set[str]]
) -> Iterator[str]:
    """What the elements written have and their records read back do not, a sentence for each kind.

    ``told`` has the constants of each element a sentence of their own says something of.
    """
    numbers = count()
    back = read_records(done.text, document, lambda kind, place: str(next(numbers))).devices
    own_keys = {read.key: key for read, key in zip(back, done.written, strict=True)}
    devices = {record.key: record for record in document.devices}
    lost: dict[tuple[str, str], list[str]] = {}
    for read in back:
        record = devices[own_keys[read.key]]
        known = kinds()[record.kind]["params"]
        for name, value in record.params.items():
            there = read.params.get(name)
            if there is None:
                there = known.get(name, {}).get("default")
            if value is not None and name not in told[record.key] and not _as_written(value, there):
                lost.setdefault((record.kind, name), []).append(record.key)
        for name, target in record.refs.items():
            there = read.refs.get(name)
            if target != (own_keys.get(there, there) if isinstance(there, str) else there):
                lost.setdefault((record.kind, name), []).append(record.key)
    alike: dict[tuple[str, tuple[str, ...]], list[str]] = {}
    for (kind, name), keys in lost.items():
        alike.setdefault((kind, tuple(keys)), []).append(name)
    for (kind, without), names in alike.items():
        yield f"{named(without)}: a .dyr record has no place for what the case gives as {', '.join(names)} of {kind}"


def _id(value: str) -> int | str:
    """The id of a unit as a record has it: a number where it is one, its text otherwise."""
    return int(value) if value.isdigit() and str(int(value)) == value else value


_MACHINES = frozenset(
    name for name, kind in kinds().items() if kind["group"] in ("SynGen", "RenGen", "DG")
)


def split_records(text: str) -> list[list[str]]:
    """The tokens of each record of a ``.dyr`` file, quotes taken off.

    A record goes on to its slash, over as many lines as it takes. What is on the line after
    the slash is a remark, and so is a line that begins with ``//`` or ``@!``.
    """
    records: list[list[str]] = []
    pending: list[str] = []
    for line in text.splitlines():
        if line.lstrip().startswith(("//", "@!")):
            continue
        token, quote, ended = "", "", False
        started = False
        for char in line:
            if quote:
                if char == quote:
                    quote = ""
                else:
                    token += char
                continue
            if char in "'\"":
                quote, started = char, True
            elif char == "/":
                ended = True
                break
            elif char.isspace() or char == ",":
                if token or started:
                    pending.append(token.strip())
                token, started = "", False
            else:
                token += char
        if token or started:
            pending.append(token.strip())
        if ended:
            if pending:
                records.append(pending)
            pending = []
    if pending:
        records.append(pending)
    return records


def _value(token: str) -> float | int | str:
    try:
        return int(token)
    except ValueError:
        pass
    try:
        return float(token.upper().replace("D", "E"))
    except ValueError:
        return token


def read_records(text: str, document: CaseDocument, key_for: Callable[[str, str], str]) -> ReadRecords:
    """The elements of the ``.dyr`` file ``text`` on the units of ``document``.

    ``key_for`` gives a new key for a kind on the unit (or bus) with a key. Every record is
    accounted for: read, or named among the problems with the reason.
    """
    found = ReadRecords()
    units = {(unit.bus, unit.id.strip()): unit for unit in document.generators}
    buses = {bus.number: bus.key for bus in document.buses}
    volts = {bus.number: bus.vn_kv for bus in document.buses}
    branches = _branches(document)
    on_unit: dict[tuple[int, str], dict[str, str]] = {}
    waiting: list[tuple[str, tuple[int, str], DeviceRecord, list[tuple[str, tuple[int, str]]]]] = []
    for tokens in split_records(text):
        label = " ".join(tokens[:3])
        if len(tokens) < 3 or not tokens[0].lstrip("-").isdigit():
            found.problems.append(f"{label}: this is not a record of a dynamic file")
            continue
        number, name, unit_id = int(tokens[0]), tokens[1].upper(), tokens[2].strip()
        place = (number, unit_id)
        kind = kinds().get(name)
        if kind is None or "psse" not in kind:
            found.problems.append(f"{label}: TENSA does not know this record")
            continue
        if number not in buses:
            found.problems.append(f"{label}: the case has no bus {number}")
            continue
        given = [_value(token) for token in tokens[3:]]
        record = DeviceRecord(key="", kind=name)
        later: list[tuple[str, tuple[int, str]]] = []
        layout = kind["psse"]
        if layout is None:
            record.values = [v if isinstance(v, str) else float(v) for v in given]
        else:
            if len(given) != len(layout):
                found.problems.append(
                    f"{label}: the record has {len(given)} values and {name} has {len(layout)}"
                )
            other_unit: dict[str, Any] = {}
            ends: dict[str, Any] = {}
            for item, value in zip(layout, given, strict=False):
                if isinstance(item, str):
                    record.params[item] = value
                elif "param" in item:
                    if isinstance(value, str):
                        found.problems.append(f"{label}: {value!r} is not a number")
                    else:
                        record.params[item["param"]] = value / item["times"]
                elif "bus" in item:
                    if value and value in buses:
                        record.refs[item["bus"]] = buses[int(value)]
                    elif value:
                        found.problems.append(f"{label}: the case has no bus {value}")
                elif "unit" in item:
                    other_unit[item["take"]] = value
                else:
                    ends[item["end"]] = value
            if other_unit.get("bus"):
                later.append(("syn2", (int(other_unit["bus"]), str(other_unit.get("id", "1")))))
            if ends.get("from"):
                asked = (int(ends["from"]), int(ends["to"]), str(ends.get("circuit", "1")).strip())
                branch = branches.get(asked) or branches.get((asked[1], asked[0], asked[2]))
                if branch is None:
                    found.problems.append(f"{label}: the case has no branch {asked[0]}-{asked[1]}, circuit {asked[2]}")
                else:
                    record.refs["line"] = branch
        unit = units.get(place)
        if unit is not None and kind["group"] in ("SynGen", "RenGen"):
            record.in_service = unit.in_service
            of_the_unit = {
                "Sn": unit.mbase_mva,
                "Vn": volts[number],
                "ra": unit.r_source_pu,
                # The reactance of a classical machine is that of its generator's source.
                "xd1": unit.x_source_pu,
                **{own: record.params.get(like) for own, like in _ONE_CONSTANT.get(name, {}).items()},
            }
            record.params |= {
                own: value
                for own, value in of_the_unit.items()
                if value is not None and own in kind["params"] and own not in record.params
            }
        elif unit is None and "bus" in references(name):
            record.params["id"] = unit_id
        record.key = key_for(name, unit.key if unit is not None else buses[number])
        on_unit.setdefault(place, {}).setdefault(str(kind["group"]), record.key)
        waiting.append((label, place, record, later))
    # What a record is connected to can come after it in the file.
    for label, place, record, later in waiting:
        own = references(record.kind)
        for param, item in own.items():
            if param in record.refs or not item.get("required"):
                continue
            target = item.get("to")
            if _is_reference_to_bus(record.kind, param):
                record.refs[param] = buses[place[0]]
            elif target == "StaticGen" and place in units:
                record.refs[param] = units[place].key
            elif target in on_unit.get(place, {}):
                record.refs[param] = on_unit[place][str(target)]
            else:
                found.problems.append(f"{label}: there is no {_IN_WORDS.get(str(target), target)} for it at {place[0]}")
        for param, other in later:
            key = on_unit.get(other, {}).get("SynGen")
            if key is None:
                found.problems.append(f"{label}: there is no machine {other[1]} at bus {other[0]}")
            else:
                record.refs[param] = key
        found.devices.append(record)
    return found


_IN_WORDS: Mapping[str, str] = {"StaticGen": "generator", **IN_A_UNIT}


__all__ = [
    "ReadRecords", "WrittenRecords", "ratings_of_their_own", "read_records", "split_records",
    "write_records",
]
