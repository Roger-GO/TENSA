"""The dynamic models of a VeraGrid grid, from the devices of the case document.

VeraGrid puts the models of a unit together in its reader of PSS/E dynamic records and nowhere
else: which of two limits holds, what a speed input is, how an exciter starts. So the document's
devices are written as such records, given to that reader and matched to the units and loads
the grid has already.

A record belongs to a release of PSS/E. The reader takes some models from one release only, and
some as the record of a user model with its header. Each record is therefore offered in the first
release the reader takes it from. What the reader refuses, what it does not use of a record
and what it takes otherwise is answered in words.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass, field
from importlib import import_module
from typing import Any

from tensa.engines.case_doc import (
    BusRecord,
    CaseDocument,
    DeviceRecord,
    GeneratorRecord,
    LoadRecord,
)
from tensa.engines.doc_raw import with_raw_ids
from tensa.engines.fidelity import difference_entry, model_notes
from tensa.engines.keys import named
from tensa.engines.lacking import is_studied
from tensa.engines.language import kinds
from tensa.engines.language.psse import write_records
from tensa.engines.left_without import units_left_without
from tensa.engines.veragrid.beside import (
    CONVERTERS,
    carriers,
    devices_lacking,
    not_run,
    taken_as,
    with_own_values,
)
from tensa.engines.veragrid.keymap import KeyMap
from tensa.engines.veragrid.stand_ins import STAND_INS, injects_at_rest, notes_of

#: The releases whose records the reader knows, in the order they are tried.
_RELEASES = (33, 35, 34, 36)

#: The bus, the model, the id and the values of a record.
_RECORD = re.compile(r"\s*(\d+)\s+'([^']*)'\s+('[^']*'|\S+)\s*(.*)", re.S)

#: How the reader begins the reason it did not put the models of a unit together.
_NOT_READ = re.compile(r"^\S+ assembly (?:not activated: )?")


def why_not_run(kind: str) -> str | None:
    """Why VeraGrid runs no study with a model of ``kind``, or None where it does.

    The catalogue lists VeraGrid for the kinds that passed the trial of
    ``scripts/try_veragrid_kinds.py`` and gives the reason for those that did not.
    """
    if "veragrid" in kinds()[kind]["engines"]:
        return None
    reason = not_run(kind)
    return f"VeraGrid does not run it: {reason}" if reason else "VeraGrid has no such model"


class _Constant:
    """A constant of a record that counts how often the reader looks at it."""

    __slots__ = ("_value", "name", "seen")

    def __init__(self, name: str, value: float) -> None:
        self.name, self._value, self.seen = name, value, 0

    @property
    def value(self) -> float:
        self.seen += 1
        return self._value


@dataclass
class _Record:
    """One device as a record: what it is on, the name of its model in the record, and the
    releases it can be offered in, each with the header of a user model where the release has it
    as one."""

    device: str
    kind: str
    name: str
    bus: str
    ident: str
    values: str
    releases: list[tuple[int, Any]] = field(default_factory=list)
    reordered: bool = False
    parsed: Any = None
    unread: str = ""
    """What the reader said when it could not make out the record."""

    def headers(self) -> list[str]:
        """What comes before the values, in each way the release has it."""
        schema = self.releases[0][1] if self.releases else None
        if schema is None:
            return [f"{self.bus} '{self.name}' {self.ident}"]
        integers = len(schema.layout.icon_names)
        first = f"{int(schema.model_type)} {schema.call_type}"
        rest = f"{len(schema.layout.parameters)} {schema.state_count} {schema.variable_count}"
        if schema.reserved_icon_count is not None:
            rest += f" {schema.reserved_icon_count}"
        keyword = "USRLOD" if schema.model_type.name.startswith("LOAD") else "USRMDL"
        name = f"{self.bus} '{keyword}' {self.ident} '{self.name}'"
        # Some models of release 33 leave the number of integers out where they have none.
        return [
            f"{name} {first} {integers} {rest}",
            *([] if integers else [f"{name} {first} {rest}"]),
        ]


def _empty(version: int) -> Any:
    """The reader's own document of a release, with no record in it."""
    module = import_module(f"VeraGridEngine.IO.raw.versioned.v{version}.dyr")
    return getattr(module, f"RawDyrV{version}")(source=f"release {version}")


def _find_releases(record: _Record, documents: dict[int, Any]) -> None:
    """The releases that have ``record`` with as many values as it has."""
    count = len(re.findall(r"'[^']*'|[^\s']+", record.values))
    orders = set()
    for version in _RELEASES:
        layout, user = documents[version].get_model_schema(record.name), None
        if layout is None:
            user = documents[version].get_user_model_schema(record.name)
            layout = user and user.layout
        if layout is not None and count - len(layout.icon_names) in (
            len(layout.parameters),
            *layout.alternative_parameter_counts,
        ):
            record.releases.append((version, user))
            orders.add(tuple(name.upper() for name in (*layout.icon_names, *layout.parameters)))
    record.reordered = len(orders) > 1


def _parse(record: _Record, line: int) -> None:
    """Have the reader make out ``record`` in the release it is offered in."""
    from VeraGridEngine.IO.raw.dyr_parser import parse_dyr
    from VeraGridEngine.IO.raw.versioned.base.auxiliary import RecordStatus

    version = record.releases[0][0] if record.releases else _RELEASES[0]
    for header in record.headers():
        document = parse_dyr(f"{header} {record.values} /", version=version)
        record.parsed = document.records[0] if document.records else None
        said = [
            str(row.get("Message", ""))
            for row in document.logger.to_df().to_dict(orient="records")
            if str(row.get("Severity", "")).lower().startswith("error")
        ]
        record.unread = "; ".join(dict.fromkeys(said))
        if record.parsed is not None and record.parsed.status != RecordStatus.INVALID:
            break
    if record.parsed is None:
        record.unread = record.unread or "the record could not be read"
        return
    record.parsed.line_number = line
    record.parsed.parameters = tuple(_Constant(p.name, p.value) for p in record.parsed.parameters)


class _Point:
    """The operating point the models start from, solved the first time the assembler asks.

    Most models find their start in the study. A motor, a static compensator and a wind unit are
    put together around a voltage and a power, and the document's own can be a schedule, not a
    solution. Where the power flow has none, those of the document stand.
    """

    def __init__(self, document: CaseDocument, grid: Any, keys: KeyMap) -> None:
        self._case = (grid, keys, document)
        self._solved: dict[str, Any] | None = None

    def _answer(self, quantity: str, key: str) -> Any:
        if self._solved is None:
            from tensa.engines.veragrid.static import run_pflow

            grid, keys, document = self._case
            solved = run_pflow(grid, keys, document)
            self._solved = solved if solved["converged"] else {}
        return self._solved.get(quantity, {}).get(key)

    def voltage(self, bus: BusRecord) -> tuple[float, float]:
        """The magnitude in per unit and the angle in degrees."""
        v, angle = self._answer("bus_voltages", bus.key), self._answer("bus_angles", bus.key)
        if v is not None and angle is not None:
            return float(v), math.degrees(float(angle))
        return (1.0 if bus.v_pu is None else bus.v_pu), bus.angle_deg or 0.0

    def output(self, unit: GeneratorRecord) -> tuple[float, float]:
        """The active and the reactive power in MW and MVAr."""
        found = self._answer("generator_outputs", unit.key)
        if found is not None and found["p"] is not None and found["q"] is not None:
            p, q = float(found["p"]), float(found["q"])
            scheduled = unit.p_mw or 0.0
            return (scheduled if math.isclose(p, scheduled, abs_tol=1e-6) else p), q
        return unit.p_mw or 0.0, unit.q_mvar or 0.0


def _circuit(document: CaseDocument, grid: Any, keys: KeyMap, point: _Point) -> Any:
    """What the reader asks of the static data: the voltage each bus starts from and the loads."""
    from VeraGridEngine.IO.raw.psse_circuit import PsseCircuit
    from VeraGridEngine.IO.raw.versioned.v33.bus import RawBusV33
    from VeraGridEngine.IO.raw.versioned.v33.load import RawLoadV33

    class Place(RawBusV33):  # type: ignore[misc]
        """A bus whose voltage is that of the operating point."""

        __slots__ = ("of",)
        VM = property(lambda self: point.voltage(self.of)[0])
        VA = property(lambda self: point.voltage(self.of)[1])

    source = PsseCircuit()
    # The reader takes a composite load only where the network itself is of this release.
    source.REV, source.SBASE, source.BASFRQ = 35, float(grid.Sbase), float(grid.fBase)
    records = {bus.number: bus for bus in document.buses}
    for bus in document.buses:
        place = Place()
        place.I, place.NAME, place.BASKV = bus.number, bus.name or "", bus.vn_kv or 1.0
        place.of = bus
        source.buses.append(place)
    for load in document.loads:
        device, drawn = keys.loads[load.key], RawLoadV33()
        drawn.I, drawn.ID, drawn.STATUS = load.bus, str(load.id).strip(), int(load.in_service)
        drawn.AREA, drawn.ZONE = records[load.bus].area or 1, records[load.bus].zone or 1
        drawn.PL, drawn.QL = device.P, device.Q
        drawn.IP, drawn.IQ, drawn.YP, drawn.YQ = device.Ir, -device.Ii, device.G, device.B
        source.loads.append(drawn)
    return source


def _converter(document: CaseDocument, grid: Any, keys: KeyMap) -> Any:
    """VeraGrid's assembler, which knows the units and branches of ``grid`` by the document's
    buses and ids."""
    from VeraGridEngine.basic_structures import Logger
    from VeraGridEngine.IO.raw.auxiliary_to_veragrid import PsseAuxiliaryConverter
    from VeraGridEngine.IO.raw.versioned.v33.generator import RawGeneratorV33

    point = _Point(document, grid, keys)

    class Machine(RawGeneratorV33):  # type: ignore[misc]
        """A unit whose power is that of the operating point."""

        __slots__ = ("of",)
        PG = property(lambda self: point.output(self.of)[0])
        QG = property(lambda self: point.output(self.of)[1])

    source = _circuit(document, grid, keys, point)
    buses = {bus.number: keys.buses[bus.key] for bus in document.buses}
    converter = PsseAuxiliaryConverter(source, grid, buses, Logger())
    for unit in document.generators:
        machine = Machine()
        machine.I, machine.ID, machine.STAT = unit.bus, str(unit.id).strip(), int(unit.in_service)
        machine.of = unit
        machine.MBASE = unit.mbase_mva or source.SBASE
        machine.ZR = unit.r_source_pu or 0.0
        # PSS/E's own value for a machine whose record leaves the reactance out.
        machine.ZX = 1.0 if unit.x_source_pu is None else unit.x_source_pu
        machine.RT, machine.XT = 0.0, 0.0
        source.generators.append(machine)
        converter.generators[machine.I, machine.ID] = keys.generators[unit.key]
        converter.raw_generators[machine.I, machine.ID] = machine
    branches: list[Any] = [*document.lines, *document.transformers]
    for branch in branches:
        ends = (branch.from_bus, branch.to_bus, str(branch.ckt).strip())
        converter.branches.setdefault(ends, []).append(keys.branches[branch.key])
    return converter


def _give(converter: Any, records: list[_Record]) -> None:
    """Hand the records over, those of one release as one document."""
    documents: dict[int, Any] = {}
    for record in records:
        version = record.releases[0][0] if record.releases else _RELEASES[0]
        document = documents.setdefault(version, _empty(version))
        document.records = (*document.records, record.parsed)
    converter.source.dyr_files = list(documents.values())


def _choose_releases(document: CaseDocument, records: dict[int, _Record]) -> None:
    """Offer each record in the first release the assembler takes it from.

    Which that is, the assembler knows alone. It is asked with no unit and no load for the
    records to act on: it then answers of each that there is nothing to put it on, or that it
    does not take it.
    """
    import VeraGridEngine as vg
    from VeraGridEngine.IO.raw.psse_conversion_report import PsseConversionStatus

    waiting = {line: record for line, record in records.items() if record.parsed is not None}
    while waiting:
        probe = _converter(CaseDocument(name="probe"), vg.MultiCircuit(), KeyMap())
        probe.buses = {bus.number: None for bus in document.buses}
        _give(probe, list(waiting.values()))
        probe.convert()
        refused = {
            entry.line
            for entry in probe.entries
            if entry.status == PsseConversionStatus.UNSUPPORTED
        }
        waiting = {
            line: record
            for line, record in waiting.items()
            if line in refused and len(record.releases) > 1
        }
        for line, record in waiting.items():
            record.releases.pop(0)
            _parse(record, line)
        waiting = {line: record for line, record in waiting.items() if record.parsed is not None}


def _acts(kind: str) -> bool:
    """Whether an element of ``kind`` is of a group VeraGrid has dynamic models of."""
    return kinds()[kind]["group"] in _groups()


def _groups() -> set[str]:
    return {
        str(kind["group"])
        for kind in kinds().values()
        if "veragrid" in kind["engines"] or "veragrid" in kind.get("not_run", {})
    }


def _name_beside(kind: str, others: set[str]) -> str:
    """The name the record of a model of ``kind`` goes by beside the ``others`` of its unit.

    REPCA1 and REPCAU1 are one model with one list of constants, under the names of two releases.
    Beside a REECB1 the reader looks for the second name alone.
    """
    return "REPCAU1" if kind == "REPCA1" and others & {"REECB1", "REECBU1"} else kind


def attach_dynamics(document: CaseDocument, grid: Any, keys: KeyMap) -> list[str]:
    """Give the units and loads of ``grid`` their dynamic models, and answer what there is to say.

    A model of a kind VeraGrid has not is left out and named. The rest of a unit or a load it
    takes whole or not at all, since with a record it cannot read the unit would run with other
    equations than the case has. ``keys.left_out`` says of each that has no models why. A study in
    time is refused for what is in ``keys.lacking``, or goes without it where it was told to.
    """
    case = document
    taken = taken_as(with_raw_ids(document))
    document = taken.document
    written = write_records(document)
    notes = written.said(for_a_run=True)
    on = carriers(document)
    devices = {record.key: record for record in document.devices}
    records: dict[int, _Record] = {}
    refused: dict[str, dict[str, list[str]]] = {}

    def refuse(device: str, kind: str, reason: str) -> None:
        refused.setdefault(on.get(device, device), {}).setdefault(reason, []).append(kind)

    for named_only in document.dynamics:
        if named_only.key not in devices:
            on[named_only.key] = named_only.unit
            refuse(named_only.key, named_only.model, "the case has its name and not its constants")
    beside: dict[str, set[str]] = {}
    for device in document.devices:
        beside.setdefault(on.get(device.key, device.key), set()).add(device.kind)
    without: dict[str, dict[str, str]] = {}
    alike: dict[str, list[str]] = {}
    for key, reason in written.left_out.items():
        record = devices[key]
        if not record.in_service or not _acts(record.kind):
            continue
        if (why := why_not_run(record.kind)) is not None:
            without.setdefault(on.get(key, key), {})[record.kind] = why
        else:
            refuse(key, record.kind, reason)
    texts = [text for text in written.text.split(" /\n") if text]
    documents = {version: _empty(version) for version in _RELEASES} if texts else {}
    for line, (key, text) in enumerate(zip(written.written, texts, strict=True), start=1):
        found = _RECORD.match(text)
        if found is None:
            raise ValueError(f"the record of {key} is not one: {text}")
        bus, kind, ident, values = found.groups()
        if not _acts(kind):
            continue
        if (why := why_not_run(kind)) is not None:
            without.setdefault(on.get(key, key), {})[kind] = why
            notes.append(f"{key}: not in the study, since {why}.")
            continue
        name = _name_beside(kind, beside.get(on.get(key, key), set()))
        given, own = with_own_values(devices[key], re.findall(r"'[^']*'|[^\s']+", values))
        if own:
            alike.setdefault(", ".join(own), []).append(key)
        one = records[line] = _Record(key, kind, name, bus, ident, " ".join(given))
        _find_releases(one, documents)
        _parse(one, line)
        if one.parsed is None:
            refuse(key, kind, one.unread)
    records = {
        n: one for n, one in records.items() if on.get(one.device, one.device) not in refused
    }
    notes += [
        f"{named(who)}: the case gives no {what}, which VeraGrid has in no equation, and its own "
        "value is in the record."
        for what, who in alike.items()
    ]
    incomplete = {
        place: unit.detail
        for place, unit in taken.incomplete.items()
        if place not in refused
    }
    records = {
        n: one for n, one in records.items() if on.get(one.device, one.device) not in incomplete
    }
    if records:
        _choose_releases(document, records)
        for one in records.values():
            if one.parsed is None:
                refuse(one.device, one.kind, one.unread)
        records = {
            n: one for n, one in records.items() if on.get(one.device, one.device) not in refused
        }
        notes += _convert(_converter(document, grid, keys), records, refuse)
    for place, whys in without.items():
        unit = keys.generators.get(place)
        if unit is not None and unit.rms_model.empty():
            refused[place] = {why: [kind] for kind, why in whys.items()} | refused.get(place, {})
    for place, reasons in refused.items():
        said = "; ".join(f"{', '.join(who)}: {why}" for why, who in reasons.items())
        keys.left_out[place] = f"it could not take the models of {place} ({said})"
        notes.append(f"VeraGrid left out the dynamic models of {place} ({said}).")
    for place, said in incomplete.items():
        keys.left_out[place] = said
        notes.append(f"VeraGrid left out the dynamic models of {place}: {said}.")
    keys.lacking = _lacking(case, on, keys.left_out)
    keys.powers = units_left_without(case, keys.lacking)
    left = {key for key in devices if on.get(key, key) in keys.left_out}
    differing: list[Mapping[str, Any]] = []
    for key, device in devices.items():
        if key in left or not device.in_service:
            continue
        kind = taken.stood_in[key][0] if key in taken.stood_in else device.kind
        if kind in CONVERTERS and device.params.get("Lvplsw", 1) == 1:
            differing.append(difference_entry("regca1-lvpl-lag", key))
        elif kind in STAND_INS:
            differing.append(difference_entry("reecb1-measured-voltage", key))
    return [
        *notes_of(taken.stood_in, taken.idle, left),
        *_injecting_at_rest(document, _Point(document, grid, keys), taken.stood_in, on, left),
        *notes,
        *model_notes("VeraGrid", differing),
    ]


def _lacking(
    document: CaseDocument, on: Mapping[str, str], left_out: Mapping[str, str]
) -> list[dict[str, str]]:
    """The models no study runs with: those known from the case alone, and those of a unit or a
    load whose record VeraGrid's reader did not take, with what it had against it."""
    rows = devices_lacking(document)
    known = {(row["model"], row["bus"], row["id"]) for row in rows}
    kind_of = {device.key: device.kind for device in document.devices if device.in_service}
    kind_of |= {named.key: named.model for named in document.dynamics if named.key not in kind_of}
    carrying: list[GeneratorRecord | LoadRecord] = [*document.generators, *document.loads]
    for record in carrying:
        if record.key not in left_out or not record.in_service:
            continue
        for key, kind in kind_of.items():
            if kind in kinds() and not is_studied(kind):
                continue
            row = {"model": kind, "bus": str(record.bus), "id": str(record.id).strip()}
            if on.get(key) == record.key and tuple(row.values()) not in known:
                rows.append(row | {"why": left_out[record.key]})
    return rows


def _injecting_at_rest(
    document: CaseDocument,
    point: _Point,
    stood_in: Mapping[str, tuple[str, DeviceRecord]],
    on: Mapping[str, str],
    left: set[str],
) -> list[str]:
    """The controls whose reference is not the voltage the unit starts from, by more than their
    dead band. The case then has no state of rest, and a run moves before anything happens."""
    buses = {bus.number: bus for bus in document.buses}
    at = {unit.key: buses[unit.bus] for unit in document.generators}
    keys = [
        key
        for key, (_kind, record) in stood_in.items()
        if key not in left and injects_at_rest(record, point.voltage(at[on[key]])[0])
    ]
    if not keys:
        return []
    return [
        f"{named(keys)}: Vref0 is further from the voltage of the power flow than the dead band, so "
        "reactive current is injected from the start and a run moves before anything happens."
    ]


def _each_once(model: Any) -> str | None:
    """Take out of ``model`` the parts it has twice, and say what is wrong where not every unknown
    has one equation after that.

    The assembler puts some exciters into a unit a second time, with the same variables. The
    study then has more equations than unknowns, and its solver no answer to give.
    """
    known: set[int] = set()

    def is_new(block: Any) -> bool:
        own = {variable.uid for variable in (*block.state_vars, *block.algebraic_vars)}
        if own and own <= known:
            return False
        known.update(own)
        block.children = [child for child in block.children if is_new(child)]
        return True

    is_new(model)
    blocks = model.get_all_blocks()
    unknown = [v.uid for block in blocks for v in (*block.state_vars, *block.algebraic_vars)]
    equations = sum(len(block.state_eqs) + len(block.algebraic_eqs) for block in blocks)
    if (spare := len(set(unknown)) - equations) > 0:
        return f"VeraGrid put it together with {spare} quantities that nothing gives a value"
    return "VeraGrid put it together with an equation too many" if spare else None


def _start_from_the_power_flow(model: Any) -> None:
    """Take out the voltage and the power some templates give their own terminals to start from.

    They are an example of the template (1 pu, 0.8 pu of power), and VeraGrid works the rotor
    angle out from them in place of the solved power flow, so the unit starts out of balance.
    """
    from VeraGridEngine.Utils.Symbolic.symbolic import Const

    for block in model.get_all_blocks():
        # By identifier: a variable that was connected to its bus is no longer found by its hash.
        terminals = {terminal.uid for terminal in block.external_mapping.values()}
        block.init_eqs = {
            variable: value
            for variable, value in block.init_eqs.items()
            if variable.uid not in terminals or not isinstance(value, Const)
        }


def _draws_what_it_says(model: Any) -> None:
    """Turn the sign of the power a motor takes.

    VeraGrid's network adds up what is given to a bus, also for a load, and its motors hand over
    what they draw. A motor would feed the network with its load.
    """
    from VeraGridEngine.enumerations import VarPowerFlowReferenceType

    for block in model.get_all_blocks():
        ports = block.external_mapping
        power = {
            ports[kind].uid
            for kind in (VarPowerFlowReferenceType.P, VarPowerFlowReferenceType.Q)
            if kind in ports
        }
        for i, variable in enumerate(block.algebraic_vars):
            if variable.uid in power:
                block.algebraic_eqs[i] = block.algebraic_eqs[i].subs({variable: -variable})
        for variable, value in block.init_eqs.items():
            if variable.uid in power:
                block.init_eqs[variable] = -value


def _without_empty_constants(model: Any) -> None:
    """Take out the constants a template lists without a value: those of another form of it, which
    no equation has. VeraGrid does not start a study with one."""
    for block in model.get_all_blocks():
        for constant in [
            name for name, value in block.event_dict.items() if getattr(value, "value", 0.0) is None
        ]:
            del block.event_dict[constant]


def _turbine_at_its_speed(model: Any) -> None:
    """Start a wind turbine at the speed its own control asks for at the power it gives.

    VeraGrid starts every one at 1 pu, and the control then takes it to its speed, with the
    power of the unit going up and down for it.
    """
    blocks = model.get_all_blocks()
    asked = [
        value
        for block in blocks
        for variable, value in block.init_eqs.items()
        if variable.name.startswith("SpeedReferencePu")
    ]
    if len(asked) == 1:
        for block in blocks:
            for constant in block.event_dict:
                if constant.name.startswith("InitialSpeedPu"):
                    block.event_dict[constant] = asked[0]


def _hold_open_inputs(models: list[Any]) -> None:
    """Hold an input that nothing gives a value at what it is before anything happens.

    The assembler leaves the reference of some regulators and the torque of some machines open:
    it says what they start at and not what they are after that. Both stay as they are.
    """
    blocks = [block for model in models for block in model.get_all_blocks()]
    given = {
        variable.uid
        for block in blocks
        for kept in (block.state_vars, block.algebraic_vars, block.event_dict, block.mode_dict)
        for variable in kept
    }
    # The network gives the voltage of the bus.
    given |= {terminal.uid for block in blocks for terminal in block.external_mapping.values()}
    for block in blocks:
        for variable in block.in_vars:
            start = next((v for k, v in block.init_eqs.items() if k.uid == variable.uid), None)
            if variable.uid not in given and start is not None:
                block.event_dict[variable] = start
                block.init_eqs = {k: v for k, v in block.init_eqs.items() if k.uid != variable.uid}
                given.add(variable.uid)


def _build_converters_alone(converter: Any, records: dict[int, _Record]) -> None:
    """Build the converters that have no model beside them.

    VeraGrid has the model whole: its current orders stay what they are in the power flow until
    a control gives others. Its reader takes a converter with an electrical control only.
    """
    from VeraGridEngine.IO.raw.dyr_to_veragrid import named_parameter, validate_dynamic_parameters
    from VeraGridEngine.IO.raw.psse_conversion_report import PsseConversionStatus
    from VeraGridEngine.IO.raw.psse_file_type import PsseFileType
    from VeraGridEngine.Templates.Rms.renewable_controls.regca1_low_voltage import (
        Regca1LowVoltageSettings,
        build_regca1_low_voltage_template,
    )

    at: dict[tuple[int, str], list[int]] = {}
    for line, record in records.items():
        at.setdefault((int(record.bus), record.ident.strip("' ")), []).append(line)
    for place, lines in at.items():
        line, record = lines[0], records[lines[0]]
        if len(lines) > 1 or record.kind not in CONVERTERS or record.parsed is None:
            continue
        said, status = "", PsseConversionStatus.UNRESOLVED
        hosts: tuple[Any, ...] = ()
        generator = converter.generators[place]
        try:
            validate_dynamic_parameters(record.parsed)
            values = {
                name: named_parameter(record.parsed, name.upper())
                for name in Regca1LowVoltageSettings.__slots__
                if name != "lvplsw"
            }
            template = build_regca1_low_voltage_template(
                vf=converter.grid.var_factory,
                name=f"PSSE_{place[0]}_{place[1]}_{record.kind}",
                settings=Regca1LowVoltageSettings(**values, lvplsw=bool(record.parsed.icons[0])),
            )
            generator.rms_template = template
            converter.grid.add_rms_model(template)
            status, hosts = PsseConversionStatus.CONVERTED, (generator, template)
        except ValueError as exc:
            said = str(exc)
        converter.record("", line, PsseFileType.DYR, status, hosts, said)


def _convert(converter: Any, records: dict[int, _Record], refuse: Any) -> list[str]:
    """Have the models of ``records`` put together. ``refuse`` takes each that was not."""
    from VeraGridEngine.IO.raw.dyr_to_veragrid import validate_dynamic_parameters
    from VeraGridEngine.IO.raw.psse_conversion_report import PsseConversionStatus

    checked: dict[int, list[int]] = {}
    for line, record in records.items():
        with suppress(Exception):  # What it finds wrong is the reason it is refused with below.
            validate_dynamic_parameters(record.parsed)
        checked[line] = [item.seen for item in record.parsed.parameters]
    _give(converter, list(records.values()))
    failure = ""
    try:
        converter.convert()
    except Exception as exc:  # noqa: BLE001 - whatever stops the assembler is said of the units it left
        failure = f"VeraGrid stopped on it with {type(exc).__name__} ({exc})"
    _build_converters_alone(converter, records)
    given = {host for entry in converter.entries for host in entry.target_ids}
    unsolvable: dict[str, str] = {}
    units, loads = (
        [device for device in devices if device.idtag in given]
        for devices in (converter.grid.get_generators(), converter.grid.get_loads())
    )
    for device in (*units, *loads):
        _start_from_the_power_flow(device.rms_model)
        _without_empty_constants(device.rms_model)
        if wrong := _each_once(device.rms_model):
            unsolvable[device.idtag] = wrong
    for unit in units:
        _turbine_at_its_speed(unit.rms_model)
    for load in loads:
        _draws_what_it_says(load.rms_model)
    _hold_open_inputs([device.rms_model for device in (*units, *loads)])
    told = {entry.line: entry for entry in converter.entries if entry.line in records}
    alike: dict[str, list[str]] = {}
    for line, record in records.items():
        entry = told.get(line)
        if entry is None or entry.status != PsseConversionStatus.CONVERTED:
            said = record.unread or (
                _NOT_READ.sub("", entry.message) if entry is not None else failure
            )
            refuse(record.device, record.kind, said or "VeraGrid did not take it")
            continue
        wrong = next((unsolvable[host] for host in entry.target_ids if host in unsolvable), None)
        if wrong:
            refuse(record.device, record.kind, wrong)
            continue
        _first, _, otherwise = entry.message.partition("; ")
        if otherwise:
            alike.setdefault(f"{record.kind}: {otherwise}", []).append(record.device)
        unused = [
            item.name
            for item, before in zip(record.parsed.parameters, checked[line], strict=True)
            if item.seen == before and item.value
        ]
        if unused:
            alike.setdefault(
                f"VeraGrid's {record.kind} does not use {', '.join(unused)}", []
            ).append(record.device)
        if record.reordered:
            alike.setdefault(
                f"PSS/E's releases have the constants of {record.kind} in different orders, and they "
                f"are read as in release {record.releases[0][0]}",
                [],
            ).append(record.device)
    return [f"{named(devices)}: {what}." for what, devices in alike.items()]


__all__ = ["attach_dynamics", "why_not_run"]
