"""Read a VeraGrid grid into the case document.

The grid may come from any program: a bus can have a name for a number, a branch can join two
nominal voltages and a device can be left at the values VeraGrid gives a new one. What VeraGrid
solves is what the document states, so the power flow of a grid built from the document has the
voltages of the grid itself. The meaning of each attribute follows
``VeraGridEngine/Compilers/circuit_to_data.py``, which makes the equations of a grid.

Units:

- VeraGrid holds the impedance of every branch per unit on the grid's ``Sbase`` and on the
  *rated* voltage of its windings, which can differ from the nominal voltage of the buses. With
  ``vf`` and ``vt`` the rated voltages over the nominal ones and ``m`` the tap module, the same
  branch per unit of the buses has the impedance ``z vt^2``, the charging ``b / vt^2`` and the
  ratio ``m vf / vt``. A line of the document has these. A transformer has them on its own
  rating and first winding: ``r = R vt^2 rate / (Sbase vf^2)``.
- The resistance is the one at the operating temperature, ``R (1 + alpha (T - Tbase))``, and a
  tap changer's table corrects it, as VeraGrid's power flow has it.
- Powers are in MW and MVAr, and in kW and kVAr for a device with ``use_kw``.
- A load draws ``P + Ir V + G V^2`` and ``Q - Ii V - B V^2``, all given at 1 pu.
- The machine impedances ``R1`` and ``X1`` are on ``Sbase``; the document has them on the rating
  of the machine. Ramps are in MW per hour; the document has MW per minute.

What the document has no field for stays under ``ext["veragrid"]`` by VeraGrid's own names, and
the notes say what that is.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Final, Literal

from tensa.engines.case_doc import (
    BusRecord,
    CaseDocument,
    CaseDocumentError,
    CaseSource,
    GeneratorRecord,
    LineRecord,
    LoadRecord,
    ShuntRecord,
    TransformerRecord,
    ZipFractions,
    validate_case_document,
)
from tensa.engines.keys import branch_key, bus_key, generator_key, load_key, shunt_key
from tensa.engines.op_series import CaseSeries, CostCurveRecord, GeneratorOp, SeriesProfile

#: VeraGrid writes "nothing" as this or less, so that it never divides by zero.
_NOTHING: Final = 1e-19
#: VeraGrid writes "no limit" as this in MW, MVAr, MVA and MWh, and as 1e20 for a ramp.
_NO_LIMIT: Final = 9999.0
#: VeraGrid's own angle limits (6.28 rad) stand for a full turn, which limits nothing.
_FULL_TURN_RAD: Final = 6.28
#: The rating VeraGrid gives a transformer whose rating nobody stated, in MVA.
_NO_RATING_MVA: Final = 0.001
#: Two parts of a load that cancel to less than this share of their size have no fractions.
#: What a load of VeraGrid is that says nothing of how it varies: the case leaves it open.
_CONSTANT_POWER = ZipFractions(p=[0.0, 0.0, 1.0], q=[0.0, 0.0, 1.0])
_CANCELS: Final = 1e-6

_IDENTITY: Final = frozenset({"idtag", "name", "code"})
#: Kept with the element and not worth a sentence: how VeraGrid draws and files it.
_UNSPOKEN: Final = _IDENTITY | {
    "rdfid", "color", "diff_changes", "bus_pos", "bus_from_pos", "bus_to_pos",
    "selected_to_merge", "action", "graphic_type", "internal", "ysh", "ys", "use_kw",
}
#: Where a bus is drawn. A device can have a reactance of the name ``x``.
_PLACE: Final = frozenset({"x", "y", "h", "w"})
#: What a tap changer holds and where. Its values are kept even at VeraGrid's own defaults,
#: as are those of the other tables, because without them the control cannot be read.
_TAP_CONTROL: Final = (
    "tap_module_control_mode", "tap_phase_control_mode", "regulation_bus", "vset", "Qset", "Pset",
)
_STEPS: Final = ("control_mode", "Vset", "step", "b_steps", "g_steps")
_STORAGE: Final = (
    "Enom", "soc_0", "min_soc", "max_soc", "charge_efficiency", "discharge_efficiency",
)
#: The lists read one by one below; every other list of a grid is kept whole.
_READ_LISTS: Final = (
    "BusDevice", "AreaDevice", "ZoneDevice", "GeneratorDevice", "BatteryDevice", "LoadDevice",
    "StaticGeneratorDevice", "ExternalGridDevice", "ShuntDevice", "ControllableShuntDevice",
    "CurrentInjectionDevice", "LineDevice", "DCLineDevice", "WindingDevice",
    "Transformer2WDevice", "SeriesReactanceDevice", "HVDCLineDevice", "VscDevice", "LccDevice",
    "UpfcDevice", "TcscDevice", "SsscDevice", "IpfcDevice", "StatcomDevice", "SvcDevice",
    "SynchronousCompensatorDevice", "SwitchDevice",
)


def _plain(value: Any) -> Any:
    """A value of VeraGrid as JSON has it. A number JSON cannot hold becomes its name."""
    if isinstance(value, Enum):
        return _plain(value.value)
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return float(value) if math.isfinite(value) else repr(float(value))
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_plain(item) for item in value]
    if isinstance(value, complex):
        return [_plain(value.real), _plain(value.imag)]
    if hasattr(value, "tolist"):
        return _plain(value.tolist())
    return str(value)


def _something(value: float) -> float:
    """The value, with what VeraGrid writes for nothing as an exact zero."""
    return 0.0 if abs(value) <= _NOTHING else float(value)


def _given(value: float) -> float | None:
    """The value, or None for what VeraGrid writes where nothing was given. A zero is a value."""
    return None if 0.0 < abs(value) <= _NOTHING else float(value)


def _stated(elm: Any, name: str, value: float) -> float | None:
    """``value``, which was worked out from an attribute of a device, or None where the device
    is at what VeraGrid writes there for nothing."""
    held = getattr(elm, name, None)
    return None if held is None or _given(float(held)) is None else value


def _limit(value: float, scale: float = 1.0) -> float | None:
    """A limit in the document's unit, or None for VeraGrid's "no limit"."""
    return None if abs(value) >= _NO_LIMIT else float(value) * scale


def _name(elm: Any, key: str) -> str | None:
    """The name of a device, or None where it goes by its key, as one the case does not name."""
    return str(elm.name) if elm.name and elm.name != key else None


def _emergency(elm: Any, name: str, rate: float) -> float | None:
    """An emergency rating in MVA, which VeraGrid holds as a share of the normal one, or None
    for the share it gives a new branch."""
    share, fresh = float(getattr(elm, name)), {"contingency_factor": 1.0, "protection_rating_factor": 1.4}
    return None if share == fresh[name] or not rate else share * rate


def _ordered(low: float | None, high: float | None) -> tuple[float | None, float | None]:
    """A pair of limits as VeraGrid uses it: an upper one under the lower is raised to it."""
    if low is not None and high is not None and high < low:
        return low, low
    return low, high


def _spellings() -> Iterator[str]:
    """Ids of one and two characters, which every file format keeps: 1 to 99, then letters."""
    yield from (str(number) for number in range(1, 100))
    signs = "123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    yield from (first + second for first in signs[9:] for second in signs)


def _between(numbers: Sequence[int]) -> dict[str, Any]:
    """The two ends of a branch, by the names its record has them under."""
    return {"from": numbers[0], "to": numbers[1]}


@dataclass
class _Node:
    """One bus of the grid while it is read: what holds it and what it became."""

    bus: Any
    index: int
    active: bool
    slack: bool
    holds: list[tuple[float, bool]] = field(default_factory=list)
    """The voltage set points at the bus in the order VeraGrid takes them, and whether each
    lets the bus be the reference of a part that has none."""
    p_mw: float = 0.0
    number: int = 0
    root: int = 0
    direct: bool = False
    """Whether an HVDC line ends here."""

    @property
    def rank(self) -> int:
        """How strongly the bus is held, which decides between buses that are joined: as the
        reference, by a unit alone, where an HVDC line ends, by a compensator, or not at all."""
        if self.slack:
            return 4
        if any(promotes for _volts, promotes in self.holds):
            return 2 if self.direct else 3
        return 1 if self.holds else 0


@dataclass
class _Unit:
    """A generator record on its way in, and whether it holds the voltage of its bus."""

    record: GeneratorRecord
    holds: bool


@dataclass
class _Pi:
    """A branch per unit of the system base and the nominal voltages of its buses."""

    r: float
    x: float
    b: float
    g: float
    ratio: float
    shift_rad: float
    vf: float = 1.0
    vt: float = 1.0
    tap: float = 1.0

    @property
    def plain(self) -> bool:
        """Whether it is a line: no ratio and no phase shift."""
        return abs(self.ratio - 1.0) <= 1e-12 and self.shift_rad == 0.0


class _Reader:
    """One reading of one grid."""

    def __init__(self, grid: Any, name: str) -> None:
        from VeraGridEngine.Utils.Symbolic.symbolic_io import BlockSaver

        self.grid = grid
        self.base = float(grid.Sbase)
        if not (math.isfinite(self.base) and self.base > 0.0):
            raise CaseDocumentError(f"the grid has a system base of {self.base:g} MVA; it must be above 0")
        self.document = CaseDocument(name=name, base_mva=self.base, freq_hz=float(grid.fBase))
        self.saver = BlockSaver(grid.var_factory)
        self.ext: dict[str, Any] = {}
        self.said: dict[str, list[str]] = {}
        self.extra: dict[str, dict[str, int]] = {}
        self.defaults: dict[type, dict[str, Any]] = {}
        self.nodes: dict[int, _Node] = {}
        self.bus_keys: dict[str, str] = {}
        self.ids: dict[tuple[str, tuple[int, ...]], set[str]] = {}
        self.units: list[_Unit] = []
        self.links: list[tuple[int, int]] = []
        self.models: list[str] = []
        self.profiles: list[str] = []
        self.sources: set[int] = set()
        self.merged: set[int] = set()
        self.joining: list[tuple[int, Any]] = []

    # What is said and what is kept

    def say(self, sentence: str, *about: str) -> None:
        """Note ``sentence`` once, with everything it is about after it."""
        self.said.setdefault(sentence, []).extend(about)

    def notes(self) -> list[str]:
        """The sentences, each naming at most ten elements; ``ext`` has them all."""
        answer = []
        for sentence, about in self.said.items():
            names = list(dict.fromkeys(about))
            shown = ", ".join(names[:10]) + (f" and {len(names) - 10} more" if len(names) > 10 else "")
            answer.append(f"{sentence}: {shown}." if names else f"{sentence}.")
        return answer

    def values(
        self, elm: Any, used: Iterable[str] = (), always: Iterable[str] = ()
    ) -> dict[str, Any]:
        """The values of a device that are not VeraGrid's own for a new one, but for ``used``,
        and those of ``always``.

        A profile is kept when it says something else than the value itself. A bus that a device
        names is there by its key.
        """
        from VeraGridEngine.IO.veragrid.pack_unpack import veragrid_object_to_json

        kind = type(elm)
        if kind not in self.defaults:
            try:
                fresh = _plain(veragrid_object_to_json(kind(), self.saver))
            except (TypeError, ValueError):
                # A kind that cannot be made without its values has no defaults: all are kept.
                fresh = {}
            self.defaults[kind] = fresh
        default = self.defaults[kind]
        held = _plain(veragrid_object_to_json(elm, self.saver))
        leave = set(used) - set(always)
        wanted = _IDENTITY | set(always)
        answer: dict[str, Any] = {}
        for name, prop in elm.registered_properties.items():
            if name in ("rms_model", "emt_model"):
                block = elm.get_snapshot_value(prop)
                if block is not None and not block.empty():
                    answer[name] = _plain(self.saver.get_blocks()[block.uid])
                    self.models.append(str(elm.name))
                continue
            value = held.get(name)
            if name not in leave and (name in wanted or value != default.get(name)):
                refers = name != "idtag" and isinstance(value, str)
                answer[name] = self.bus_keys.get(value, value) if refers else value
            if prop.has_profile() and f"{name}_prof" not in leave:
                profile = elm.get_profile_by_prop(prop)
                now = elm.get_snapshot_value(prop)
                if profile.size() and any(item != now for item in _flat(profile)):
                    answer[f"{name}_prof"] = held[f"{name}_prof"]
                    self.profiles.append(f"{name} of {elm.name}")
        return answer

    def keep(
        self, group: str, key: str, elm: Any, used: Iterable[str], always: Iterable[str] = ()
    ) -> None:
        """Keep under ``key`` what the record of ``elm`` has no field for."""
        found = self.values(elm, used, always)
        self.ext.setdefault(group, {})[key] = found
        counts = self.extra.setdefault(group, {})
        for name in found:
            if name not in _UNSPOKEN and not (group == "buses" and name in _PLACE):
                counts[name] = counts.get(name, 0) + 1

    def keep_whole(self, elm: Any, sentence: str) -> None:
        """Keep a device that gets no record, and say why."""
        kind = str(elm.device_type.value)
        found = self.values(elm)
        for end in ("bus", "bus_from", "bus_to"):
            place = getattr(elm, end, None)
            if place is not None:
                found[end] = self.bus_keys.get(place.idtag, str(place.name))
        self.ext.setdefault("not_held", {}).setdefault(kind, []).append(found)
        self.say(sentence, f"{kind} {elm.name}")

    def id_of(self, kind: str, ends: tuple[int, ...], elm: Any) -> str:
        """An id for a device that no other of its kind has between or on the same buses.

        VeraGrid codes a device of a PSS/E file by its buses and its id, ``7_8_1``; that id is
        kept. Any other device gets the next free one.
        """
        taken = self.ids.setdefault((kind, tuple(sorted(ends))), set())
        code = str(elm.code).strip()
        found = re.fullmatch("[_-]".join(str(end) for end in ends) + r"[_-](\S+)", code)
        if found is not None and found[1] not in taken:
            taken.add(found[1])
            return found[1]
        for spelling in _spellings():
            if spelling not in taken:
                taken.add(spelling)
                return spelling
        raise CaseDocumentError(f"bus {ends[0]} has more than {len(taken)} devices of the kind {kind}")

    # Buses

    def read_buses(self) -> None:
        """Number the buses, find what holds each and join those a closed switch makes one."""
        grid = self.grid
        buses = list(grid.buses)
        known = {id(bus) for bus in buses}
        for winding in grid.windings:
            for bus in (winding.bus_from, winding.bus_to):
                if bus is not None and id(bus) not in known:
                    known.add(id(bus))
                    buses.append(bus)
        direct = [bus for bus in buses if bus.is_dc]
        for index, bus in enumerate(bus for bus in buses if not bus.is_dc):
            self.nodes[id(bus)] = _Node(bus, index, bool(bus.active), bool(bus.is_slack), root=index)
        self.number_buses()
        for bus in direct:
            self.keep_whole(bus, "The case holds the AC network only, so these DC buses are not in it")
        self.find_holders()
        self.join_buses()
        self.write_buses()

    def number_buses(self) -> None:
        """A bus keeps its code, or its name, where that is a number no bus before it has."""
        taken: set[int] = set()
        waiting = list(self.nodes.values())
        for attribute in ("code", "name"):
            left = []
            for node in waiting:
                text = str(getattr(node.bus, attribute)).strip()
                number = int(text) if re.fullmatch(r"[0-9]{1,9}", text) else 0
                if number > 0 and number not in taken:
                    taken.add(number)
                    node.number = number
                else:
                    left.append(node)
            waiting = left
        following = 1
        for node in waiting:
            while following in taken:
                following += 1
            taken.add(following)
            node.number = following
        for node in self.nodes.values():
            self.bus_keys[node.bus.idtag] = bus_key(node.number)
        if waiting:
            self.say(
                "These buses have no number of their own in the VeraGrid grid, so each got a free one",
                *(f"{bus_key(node.number)} is {node.bus.name}" for node in waiting),
            )

    def node(self, bus: Any) -> _Node | None:
        return None if bus is None else self.nodes.get(id(bus))

    def hold(self, elm: Any, volts: float, promotes: bool = True) -> None:
        """A device in service that holds the voltage of its bus, or of the one it names."""
        node = self.node(elm.bus)
        if node is None or not elm.active:
            return
        node.holds.append((float(volts), promotes))
        away = self.node(getattr(elm, "control_bus", None))
        if away is not None and away is not node:
            self.say(
                "These devices hold the voltage of another bus. The case names that bus as the one "
                "each regulates; an engine that has every unit hold its own bus differs there",
                f"{elm.name} holds {bus_key(away.number)}",
            )

    def find_holders(self) -> None:
        """Every voltage set point of the grid, in the order in which VeraGrid takes them.

        Of two on one bus VeraGrid follows the first.
        """
        from VeraGridEngine.enumerations import (
            ExternalGridMode,
            GeneratorControlMode,
            ShuntControlMode,
        )

        grid = self.grid
        for unit in [*grid.generators, *grid.batteries]:
            if unit.control_mode == GeneratorControlMode.V:
                self.hold(unit, _set_point(unit))
        for shunt in grid.controllable_shunts:
            if shunt.control_mode == ShuntControlMode.Continuous:
                self.hold(shunt, _set_point(shunt))
        for source in [*grid.statcoms, *grid.svcs, *grid.synchronous_compensators]:
            if _holds_voltage(source):
                self.hold(source, source.Vset, promotes=False)
        for other in grid.external_grids:
            if other.mode == ExternalGridMode.PQ or other.r != 0.0 or other.x != 0.0:
                continue
            node = self.node(other.bus)
            if node is not None and other.active and other.mode == ExternalGridMode.VD:
                node.slack = True
            self.hold(other, other.Vm)
        for link in grid.hvdc_lines:
            ends = (self.node(link.bus_from), self.node(link.bus_to))
            if link.active and all(ends):
                for node, volts in zip(ends, (link.Vset_f, link.Vset_t), strict=True):
                    assert node is not None
                    node.direct = True
                    node.holds.append((float(volts), True))

    def join_buses(self) -> None:
        """Make one of the buses that a closed switch, or a branch without impedance, joins.

        VeraGrid solves them as one bus and takes the voltage of the one with the strongest
        control, the first of several. A transformer that has a ratio stays a transformer.
        """
        nodes = list(self.nodes.values())
        through: dict[int, list[str]] = {}

        def root(index: int) -> int:
            while nodes[index].root != index:
                index = nodes[index].root
            return index

        for elm in self.branches():
            ends = (self.node(elm.bus_from), self.node(elm.bus_to))
            if ends[0] is None or ends[1] is None or not (ends[0].active and ends[1].active):
                continue
            if not _is_closed(elm):
                continue
            pi = _pi_of(elm)
            if not (elm.reducible or (pi.r == 0.0 and pi.x == 0.0)):
                continue
            if _is_transformer(elm) and not pi.plain:
                if elm.reducible and (pi.r or pi.x):
                    self.say(
                        "VeraGrid is told to join the two buses of these transformers and to "
                        "leave out their ratio and impedance; the case keeps both",
                        str(elm.name),
                    )
                continue
            first, second = sorted((root(ends[0].index), root(ends[1].index)))
            # The star point of a three-winding transformer gives way to a bus of the network.
            if getattr(nodes[first].bus, "internal", False) and not getattr(
                nodes[second].bus, "internal", False
            ):
                first, second = second, first
            nodes[second].root = first
            self.joining.append((first, elm))
        groups: dict[int, list[_Node]] = {}
        for node in nodes:
            node.root = root(node.index)
            groups.setdefault(node.root, []).append(node)
        for place, elm in self.joining:
            through.setdefault(root(place), []).append(str(elm.name))
        for index, group in groups.items():
            if len(group) == 1:
                continue
            kept = nodes[index]
            kept_key = bus_key(kept.number)
            best = min(group, key=lambda node: (-node.rank, node.index))
            free = [(self.free_voltage(best), False)] if best.slack and not best.holds else []
            kept.holds = [
                *free, *best.holds, *(held for node in group if node is not best for held in node.holds)
            ]
            kept.slack = best.slack
            self.ext.setdefault("joined", {})[kept_key] = {
                "buses": [self.values(node.bus) for node in group if node is not kept],
                "through": [self.values(elm) for place, elm in self.joining if root(place) == index],
            }
            self.merged.update(id(node.bus) for node in group if node is not kept)
            for node in group:
                node.number = kept.number
                self.bus_keys[node.bus.idtag] = kept_key
            others = ", ".join(str(node.bus.name) for node in group if node is not kept)
            self.say(
                "Closed switches and branches without impedance make one bus of the buses they "
                "join, as in VeraGrid's own power flow",
                f"{kept_key} is also {others} (through {', '.join(through[index])})",
            )

    def free_voltage(self, node: _Node) -> float:
        """The voltage VeraGrid keeps at a reference bus where no device states one.

        It starts from the rated voltage over the nominal one of the last branch at the bus.
        """
        volts = 1.0
        for elm in self.branches():
            vf, vt = elm.get_virtual_taps()
            volts = float(vf) if elm.bus_from is node.bus else float(vt) if elm.bus_to is node.bus else volts
        return volts

    def write_buses(self) -> None:
        """One record for each bus that is left, with the areas and zones as numbers."""
        numbers = {
            "area": self.number_groups("areas", self.grid.areas),
            "zone": self.number_groups("zones", self.grid.zones),
        }
        used = {
            "Vnom", "Vm0", "Va0", "Vmin", "Vmax", "active", "is_slack", "is_dc", "area", "zone",
        }
        for node in self.nodes.values():
            if node.root != node.index:
                continue
            bus = node.bus
            key = bus_key(node.number)
            low, high = _ordered(
                None if bus.Vmin <= _NOTHING else float(bus.Vmin),
                None if bus.Vmax <= _NOTHING else _limit(bus.Vmax),
            )
            kind: Literal["ref", "pv", "pq"] = "ref" if node.slack else "pv" if node.holds else "pq"
            self.document.buses.append(BusRecord(
                key=key,
                number=node.number,
                name=_name(bus, key),
                vn_kv=float(bus.Vnom) if bus.Vnom > 0.0 else None,
                type=kind,
                v_pu=float(bus.Vm0),
                angle_deg=math.degrees(bus.Va0),
                v_max_pu=high,
                v_min_pu=low,
                area=numbers["area"].get(id(bus.area)),
                zone=numbers["zone"].get(id(bus.zone)),
                in_service=node.active,
            ))
            self.keep("buses", key, bus, used)

    def number_groups(self, group: str, members: Iterable[Any]) -> dict[int, int]:
        """A number for each area or zone: its code or name where that is one, else the next."""
        answer: dict[int, int] = {}
        members = list(members)
        for member in members:
            for text in (str(member.code).strip(), str(member.name).strip()):
                if re.fullmatch(r"[0-9]{1,9}", text) and int(text) > 0 and int(text) not in answer.values():
                    answer[id(member)] = int(text)
                    break
        named = []
        following = 1
        for member in members:
            if id(member) not in answer:
                while following in answer.values():
                    following += 1
                answer[id(member)] = following
                named.append(f"{following} is {member.name}")
            self.ext.setdefault(group, {})[str(answer[id(member)])] = self.values(member)
        if named:
            self.say(f"VeraGrid names these {group}, and the case numbers them", *named)
        return answer

    # Branches

    def branches(self) -> Iterator[Any]:
        """Every branch that VeraGrid's power flow sees as an impedance, in its order."""
        grid = self.grid
        for held in (
            grid.lines, grid.transformers2w, grid.windings, grid.upfc_devices, grid.tcsc_devices,
            grid.sssc_devices, grid.ipfc_devices, grid.series_reactances, grid.switch_devices,
        ):
            yield from held

    def read_branches(self) -> None:
        """A line for each branch without a ratio, a transformer for each with one."""
        joined = {id(elm) for _place, elm in self.joining}
        switches = {id(elm) for elm in self.grid.switch_devices}
        controlled = {
            id(elm)
            for held in (
                self.grid.upfc_devices, self.grid.sssc_devices, self.grid.ipfc_devices,
                [e for e in self.grid.tcsc_devices if e.control_mode.idx() == 0],
            )
            for elm in held
        }
        for elm in self.branches():
            ends = (self.node(elm.bus_from), self.node(elm.bus_to))
            if ends[0] is None or ends[1] is None:
                direct = any(getattr(bus, "is_dc", False) for bus in (elm.bus_from, elm.bus_to))
                self.keep_whole(elm, (
                    "The case holds the AC network only, so these branches of a DC bus are not in it"
                    if direct else "These branches are not connected at both ends, so the case leaves them out"
                ))
                continue
            if id(elm) in switches and not _is_closed(elm):
                self.keep_whole(elm, "These switches are open, so the case has no branch there")
                if any(_poles(elm)) and elm.active:
                    self.say(
                        "These switches are open in some phases only. The case is of balanced "
                        "phases and takes them as open",
                        str(elm.name),
                    )
                continue
            pi = _pi_of(elm)
            if ends[0].number == ends[1].number:
                self.read_loop(elm, pi, known=id(elm) in joined)
                continue
            key = self.read_branch(elm, pi, (ends[0], ends[1]))
            if id(elm) in controlled:
                self.say(
                    "These devices control the flow or the voltage of a branch in VeraGrid. The "
                    "case holds only their impedance, so its power flow differs from VeraGrid's",
                    f"{key} ({elm.device_type.value})",
                )
        for held in (self.grid.dc_lines, self.grid.vsc_devices, self.grid.lcc_devices):
            for elm in held:
                self.keep_whole(elm, (
                    "The case holds the AC network only. These DC lines and converters are not in "
                    "it, nor is the power they exchange with the AC side"
                ))
        self.read_three_windings()

    def read_branch(self, elm: Any, pi: _Pi, ends: tuple[_Node, _Node]) -> str:
        """The record of a branch between two buses, and its key."""
        start, finish = ends
        numbers = (start.number, finish.number)
        ckt = self.id_of("branch", numbers, elm)
        key = branch_key(*numbers, ckt)
        in_service = _is_closed(elm)
        rate = _limit(elm.rate) or 0.0
        low, high = _angle_limits(elm)
        used = {
            "bus_from", "bus_to", "active", "rate", "R", "X", "B", "G", "angle_min", "angle_max",
            "reducible", "tap_module", "tap_phase", "vector_group_number", "HV", "LV", "Sn",
            "monitor_loading",
        }
        emergency: dict[str, Any] = {}
        if hasattr(elm, "contingency_factor"):
            emergency = {
                "rate_b_mva": _emergency(elm, "contingency_factor", rate),
                "rate_c_mva": _emergency(elm, "protection_rating_factor", rate),
            }
            used |= {"contingency_factor", "protection_rating_factor"} if rate else set()
        warm = getattr(elm, "temp_oper", None) != getattr(elm, "temp_base", None)
        if warm:
            used -= {"R"}
            self.say(
                "The resistance of these branches is the one at their operating temperature, which "
                "VeraGrid's power flow uses; ext has the one at the base temperature",
                key,
            )
        changer = getattr(elm, "tap_changer", None)
        if changer is not None and changer.get_impedance_correction() != (1.0, 1.0):
            used -= {"R", "X"}
            self.say(
                "The impedance of these transformers is the one at the present tap, corrected by "
                "the table of the tap changer; ext has the nominal one",
                key,
            )
        if pi.plain and not _is_transformer(elm):
            self.document.lines.append(LineRecord(
                key=key, ckt=ckt, name=_name(elm, key), **_between(numbers), **emergency,
                r_pu=_stated(elm, "R", pi.r), x_pu=pi.x, b_pu=_stated(elm, "B", pi.b), rate_a_mva=rate,
                angle_min_deg=low, angle_max_deg=high, in_service=in_service,
            ))
            group = "lines"
        else:
            # A joined bus is rated by the bus that is left, so the ratio is taken through it.
            vn = [self.nominal(node) for node in ends]
            own = float(getattr(elm, "Sn", 0.0) or 0.0)
            rate_mva = own if own > _NO_RATING_MVA and own < _NO_LIMIT else self.base
            onto = rate_mva / self.base / pi.vf**2
            self.document.transformers.append(TransformerRecord(
                key=key, ckt=ckt, name=_name(elm, key), **_between(numbers), **emergency,
                r_pu=_stated(elm, "R", pi.r * onto), x_pu=pi.x * onto,
                b_pu=_stated(elm, "B", pi.b / onto),
                rate_mva=rate_mva, vn_from_kv=pi.vf * vn[0], vn_to_kv=pi.vt * vn[1],
                tap=pi.tap, shift_deg=math.degrees(pi.shift_rad), rate_a_mva=rate,
                angle_min_deg=low, angle_max_deg=high, in_service=in_service,
            ))
            group = "transformers"
            if not _is_transformer(elm):
                self.say(
                    "These branches join buses of different nominal voltages without a "
                    "transformer. VeraGrid rates them by their first bus, and the case has each "
                    "as a transformer of that ratio",
                    key,
                )
        if pi.r == 0.0 and pi.x == 0.0:
            self.say(
                "These branches have no impedance. VeraGrid joins their buses; an engine that "
                "needs an impedance refuses them",
                key,
            )
        self.keep(group, key, elm, used, _TAP_CONTROL if self.say_control(elm, key) else ())
        if in_service and start.active and finish.active:
            self.links.append(numbers)
        if pi.g:
            parts = (pi.g / 2.0 / pi.ratio**2, pi.g / 2.0)
            for number, part in zip(numbers, parts, strict=True):
                self.add_shunt(elm, number, part * self.base, 0.0, in_service)
            self.ext[group][key]["G"] = _plain(elm.G)
            self.say(
                "A branch of the case has no shunt conductance, so the losses in the core or the "
                "insulation of these branches are fixed shunts at their two buses",
                key,
            )
        return key

    def nominal(self, node: _Node) -> float:
        """The nominal voltage, in kV, of the bus a node became (1 where it has none)."""
        kept = list(self.nodes.values())[node.root] if node.root != node.index else node
        return float(kept.bus.Vnom) if kept.bus.Vnom > 0.0 else 1.0

    def say_control(self, elm: Any, key: str) -> bool:
        """Say what a tap changer does in VeraGrid that a record cannot, and whether it does."""
        moves = False
        for name, what in (("tap_module_control_mode", "ratio"), ("tap_phase_control_mode", "phase shift")):
            mode = getattr(elm, name, None)
            if mode is not None and str(mode.value) != "Fixed":
                moves = True
                self.say(
                    f"These transformers move their {what} during VeraGrid's power flow to hold a "
                    "target. The case has the present position, and ext has the target",
                    f"{key} ({mode.value})",
                )
        return moves

    def read_loop(self, elm: Any, pi: _Pi, *, known: bool) -> None:
        """A branch whose two ends are one bus, which VeraGrid leaves out with its charging."""
        if not known:
            self.keep_whole(elm, "Both ends of these branches are one bus, so the case leaves them out")
        if pi.b or pi.g:
            self.say(
                "The charging of these branches, whose two ends are one bus, is not in the case, "
                "as VeraGrid's power flow leaves it out",
                str(elm.name),
            )

    def read_three_windings(self) -> None:
        """Say which transformers of three or more windings the case holds as a star."""
        for elm in [*self.grid.transformers3w, *self.grid.transformers_nw]:
            star = self.node(elm.bus0)
            where = bus_key(star.number) if star is not None else str(elm.bus0.name)
            self.ext.setdefault("star_transformers", {})[where] = {
                **self.values(elm),
                "windings": [str(winding.idtag) for winding in _windings(elm)],
            }
            self.say(
                "The case has no transformer of three windings. Each of these is a star of "
                "two-winding transformers, as VeraGrid solves it, and its centre is a bus of the case",
                f"{elm.name} meets at {where}",
            )
            if not elm.active and any(winding.active for winding in _windings(elm)):
                self.say(
                    "These transformers are marked out of service while their windings are not. "
                    "VeraGrid's power flow goes by the windings, and so does the case",
                    str(elm.name),
                )

    # Devices on a bus

    def placed(self, elm: Any) -> _Node | None:
        """The bus of a device, or None once a device without one has been kept aside."""
        node = self.node(elm.bus)
        if node is None:
            self.keep_whole(elm, (
                "The case holds the AC network only, so these devices of a DC bus are not in it"
                if getattr(elm.bus, "is_dc", False)
                else "These devices are on no bus, so the case leaves them out"
            ))
        return node

    def add_shunt(self, elm: Any, number: int, g_mw: float, b_mvar: float, in_service: bool) -> str:
        ident = self.id_of("shunt", (number,), elm)
        key = shunt_key(number, ident)
        self.document.shunts.append(ShuntRecord(
            key=key, bus=number, id=ident, name=_name(elm, key), g_mw=_given(g_mw), b_mvar=_given(b_mvar),
            in_service=in_service,
        ))
        return key

    def add_unit(
        self, elm: Any, node: _Node, *, holds: bool, weighs: bool = True, **values: Any
    ) -> str:
        """A generator record. One that does not hold its bus has both reactive limits at its
        output, which is how a unit of fixed reactive power is told from another. ``weighs``
        says whether its power counts where VeraGrid looks for a reference bus."""
        ident = self.id_of("generator", (node.number,), elm)
        key = generator_key(node.number, ident)
        if not holds and values.get("q_mvar") is not None:
            values |= {"q_min_mvar": values["q_mvar"], "q_max_mvar": values["q_mvar"]}
        in_service = bool(values.pop("in_service", elm.active))
        away = self.node(getattr(elm, "control_bus", None)) if holds else None
        if away is not None and away.number != node.number:
            values["regulated_bus"] = away.number
        self.units.append(_Unit(
            GeneratorRecord(
                key=key, bus=node.number, id=ident, name=_name(elm, key),
                in_service=in_service, **values,
            ), holds
        ))
        if in_service and weighs:
            node.p_mw += values.get("p_mw") or 0.0
        return key

    def read_generators(self) -> None:
        """Generators and batteries, which VeraGrid solves alike."""
        from VeraGridEngine.enumerations import GeneratorControlMode, GeneratorType

        used = {
            "bus", "active", "P", "Q", "Pmin", "Pmax", "Qmin", "Qmax", "Vset", "Snom", "R1", "X1",
            "Cost", "Cost2", "Cost0", "startup_cost", "shutdown_cost", "min_time_up",
            "min_time_down", "ramp_up", "ramp_down", "control_mode",
        }
        batteries = {id(elm) for elm in self.grid.batteries}
        for elm in [*self.grid.generators, *self.grid.batteries]:
            node = self.placed(elm)
            if node is None:
                continue
            scale = 0.001 if elm.use_kw else 1.0
            holds = elm.control_mode == GeneratorControlMode.V
            droop = elm.control_mode == GeneratorControlMode.QVDroop
            if elm.use_reactive_power_curve:
                limits = (elm.q_curve.get_qmin(elm.P), elm.q_curve.get_qmax(elm.P))
            else:
                limits = (elm.Qmin, elm.Qmax)
            q_low, q_high = _ordered(_limit(limits[0], scale), _limit(limits[1], scale))
            rating = _limit(elm.Snom, scale) or None
            onto = (rating or self.base) / self.base
            r_machine, x_machine = _given(elm.R1), _given(elm.X1) or None
            x_machine = None if x_machine is None else x_machine * onto
            keep = set(used)
            if not elm.use_reactive_power_curve:
                keep.add("q_curve")
            if not holds and (elm.Qmin, elm.Qmax) != (elm.Q, elm.Q):
                keep -= {"Qmin", "Qmax"}
            key = self.add_unit(
                elm, node, holds=holds,
                p_mw=float(elm.P) * scale,
                q_mvar=None if droop else float(elm.Q) * scale,
                v_set_pu=float(_set_point(elm)) if holds else None,
                q_min_mvar=q_low, q_max_mvar=q_high, mbase_mva=rating,
                r_source_pu=None if r_machine is None else r_machine * onto,
                x_source_pu=x_machine, x_subtransient_pu=x_machine,
                op=self.operation(elm, scale),
            )
            always = [*_STORAGE] if id(elm) in batteries else []
            always += ["Vset", "k_droop"] if droop else []
            always += [] if holds or "Qmin" in keep else ["Qmin", "Qmax"]
            self.keep("generators", key, elm, keep, always)
            if not holds and not droop:
                self.say(
                    "These units have a fixed reactive output, so both of their reactive limits are "
                    "that output; ext has the range VeraGrid states",
                    key,
                )
            if droop:
                self.say(
                    "The reactive output of these units follows the voltage by a droop in VeraGrid. "
                    "The case has no field for one, so it states no reactive output for them",
                    key,
                )
            if elm.tpe == GeneratorType.Asynchronous:
                self.say(
                    "These are asynchronous generators, whose reactive power follows the voltage and "
                    "the slip in VeraGrid. The case holds them as generators of the stated output",
                    key,
                )
            if id(elm) in batteries:
                self.say(
                    "The case holds these batteries as generators at their present output. Their "
                    "energy, state of charge and efficiencies are in ext",
                    key,
                )
        self.settle_costs()

    def settle_costs(self) -> None:
        """Take the costs out again where no unit has another than VeraGrid gives a new one.

        VeraGrid holds a cost of 1 $/MWh for a unit nobody gave a cost. In a grid where another
        unit has one, that may be a price like any other, and it stays.
        """
        fresh = CostCurveRecord(
            kind="polynomial", coefficients=[0.0, 1.0, 0.0], startup_usd=0.0, shutdown_usd=0.0
        )
        costed = [unit.record for unit in self.units if unit.record.op is not None]
        if not costed or any(unit.op.cost != fresh for unit in costed if unit.op is not None):
            return
        for unit in costed:
            assert unit.op is not None
            unit.op.cost = None
            if unit.op == GeneratorOp():
                unit.op = None
        self.say(
            "Every unit has the cost VeraGrid gives a new one, 1 $/MWh, so the case states no costs"
        )

    def operation(self, elm: Any, scale: float) -> GeneratorOp:
        """What a dispatch reads of a unit. VeraGrid divides the costs of a unit in kW as its
        own optimal power flow does."""
        low, high = _ordered(_limit(elm.Pmin, scale), _limit(elm.Pmax, scale))
        return GeneratorOp(
            p_min_mw=low,
            p_max_mw=high,
            ramp_up_mw_per_min=None if elm.ramp_up >= _NO_LIMIT else float(elm.ramp_up) / 60.0,
            ramp_down_mw_per_min=None if elm.ramp_down >= _NO_LIMIT else float(elm.ramp_down) / 60.0,
            min_up_h=float(elm.min_time_up) or None,
            min_down_h=float(elm.min_time_down) or None,
            cost=CostCurveRecord(
                kind="polynomial",
                coefficients=[float(elm.Cost2) * scale**2, float(elm.Cost) * scale, float(elm.Cost0)],
                startup_usd=float(elm.startup_cost),
                shutdown_usd=float(elm.shutdown_cost),
            ),
        )

    def read_static_generators(self) -> None:
        """Sources of a stated power, which hold no voltage."""
        used = {"bus", "active", "P", "Q", "Snom"}
        for elm in self.grid.static_generators:
            node = self.placed(elm)
            if node is None:
                continue
            scale = 0.001 if elm.use_kw else 1.0
            key = self.add_unit(
                elm, node, holds=False, p_mw=float(elm.P) * scale, q_mvar=float(elm.Q) * scale,
                mbase_mva=_limit(elm.Snom, scale) or None,
            )
            droop = str(elm.control_mode.value) != "PQ"
            self.keep("generators", key, elm, used, ("Snom", "Vset", "droop") if droop else ())
            if droop:
                self.say(
                    "The reactive output of these units follows the voltage by a droop in VeraGrid; "
                    "the case has the output at the set point",
                    key,
                )

    def add_load(
        self, elm: Any, node: _Node, power: complex, current: complex, impedance: complex
    ) -> list[str]:
        """The records of a load from its three parts, each in MVA drawn at 1 pu.

        Where parts cancel, as a capacitor does the reactive power of a motor, no fraction of
        the total says what they are, and each part becomes a load of its own.
        """
        parts = (impedance, current, power)
        shares = []
        for values in ([part.real for part in parts], [part.imag for part in parts]):
            total, size = sum(values), sum(abs(value) for value in values)
            if size == 0.0:
                shares.append((0.0, [0.0, 0.0, 1.0]))
            elif abs(total) > _CANCELS * size:
                shares.append((total, [value / total for value in values]))
            else:
                break
        records = []
        if len(shares) == 2:
            records.append((shares[0][0], shares[1][0], ZipFractions(p=shares[0][1], q=shares[1][1])))
        else:
            for place, part in enumerate(parts):
                if part:
                    pure = [float(place == other) for other in range(3)]
                    records.append((part.real, part.imag, ZipFractions(p=pure, q=pure)))
        keys = []
        for p_mw, q_mvar, fractions in records:
            ident = self.id_of("load", (node.number,), elm)
            keys.append(load_key(node.number, ident))
            self.document.loads.append(LoadRecord(
                key=keys[-1], bus=node.number, id=ident, name=_name(elm, keys[-1]),
                p_mw=p_mw, q_mvar=q_mvar,
                zip=None if fractions == _CONSTANT_POWER else fractions,
                in_service=bool(elm.active),
            ))
        if len(keys) > 1:
            self.say(
                "The constant power, current and impedance parts of these loads cancel at 1 pu, so "
                "each part is a load of its own",
                f"{elm.name} is {', '.join(keys)}",
            )
        if elm.active:
            node.p_mw -= power.real
        return keys

    def read_loads(self) -> None:
        """Loads, current injections and the external grids that only exchange a power."""
        from VeraGridEngine.enumerations import LoadModelType

        parts = {"P", "Q", "Ir", "Ii", "G", "B"}
        for elm in self.grid.loads:
            node = self.placed(elm)
            if node is None:
                continue
            scale = 0.001 if elm.use_kw else 1.0
            power = complex(elm.P, elm.Q)
            used = parts | {"bus", "active"}
            phases = complex(elm.Pa + elm.Pb + elm.Pc, elm.Qa + elm.Qb + elm.Qc)
            if power == 0 and phases != 0:
                power = phases
                self.say(
                    "These loads state a power for each phase and no total; the case has the sum, "
                    "shared equally by the three phases",
                    str(elm.name),
                )
            drawn = [power, complex(elm.Ir, -elm.Ii), complex(elm.G, -elm.B)]
            follows = elm.load_model == LoadModelType.EXPONENTIAL
            if follows and {elm.alpha, elm.beta} <= {0.0, 1.0, 2.0}:
                drawn[0] = 0j
                for exponent, part in ((elm.alpha, complex(power.real)), (elm.beta, 1j * power.imag)):
                    drawn[int(exponent)] += part
                used |= {"load_model", "alpha", "beta"}
                follows = False
            drawn = [complex(_something(part.real), _something(part.imag)) * scale for part in drawn]
            keys = self.add_load(elm, node, drawn[0], drawn[1], drawn[2])
            if follows:
                self.say(
                    "These loads follow a power of the voltage that is neither 0, 1 nor 2. The case "
                    "has no field for the exponent and holds them at constant power",
                    f"{keys[0]} (P by {elm.alpha:g}, Q by {elm.beta:g})",
                )
            if self.add_series(elm, keys, parts):
                used |= {f"{name}_prof" for name in (*parts, "active")}
            self.keep("loads", keys[0], elm, used, ("alpha", "beta") if follows else ())
        for elm in self.grid.current_injections:
            node = self.placed(elm)
            if node is None:
                continue
            scale = 0.001 if elm.use_kw else 1.0
            keys = self.add_load(elm, node, 0j, complex(elm.Ir, -elm.Ii) * scale, 0j)
            used = {"Ir", "Ii", "bus", "active"}
            if self.add_series(elm, keys, {"Ir", "Ii"}):
                used |= {"Ir_prof", "Ii_prof", "active_prof"}
            self.keep("loads", keys[0], elm, used)
            self.say("The case holds these current injections as loads of constant current", keys[0])

    def read_external_grids(self) -> None:
        """The networks beyond the grid: a source that holds a bus, a source behind an
        impedance, or a power exchanged."""
        from VeraGridEngine.Compilers.circuit_to_data import compute_dangling_line_zip
        from VeraGridEngine.enumerations import ExternalGridMode

        for elm in self.grid.external_grids:
            node = self.placed(elm)
            if node is None:
                continue
            scale = 0.001 if elm.use_kw else 1.0
            power = complex(elm.P, elm.Q) * scale
            behind = elm.r != 0.0 or elm.x != 0.0
            used = {"bus", "active", "mode", "P", "Q"}
            if elm.mode == ExternalGridMode.PQ:
                current, admittance = 0j, 0j
                if behind or elm.g != 0.0 or elm.b != 0.0:
                    power, current, admittance = compute_dangling_line_zip(elm, self.base, None, 0)
                    used -= {"P", "Q"}
                    self.say(
                        "These external grids exchange a power behind a line. The case has what "
                        "that draws from the bus, as VeraGrid does",
                        str(elm.name),
                    )
                # VeraGrid states the current and the admittance as they feed the bus.
                keys = self.add_load(elm, node, power, current.conjugate(), admittance.conjugate())
                self.keep("loads", keys[0], elm, used)
                self.say("The case holds these external grids as loads of the power they take", keys[0])
                continue
            at = self.source_bus(elm, node) if behind else node
            if behind:
                used |= {"r", "x", "g", "b", "Vm", "Va"}
                if power:
                    self.add_load(elm, node, power, 0j, 0j)
                if elm.g != 0.0 or elm.b != 0.0:
                    self.add_shunt(elm, node.number, elm.g * self.base, elm.b * self.base, bool(elm.active))
            key = self.add_unit(
                elm, at, holds=True, p_mw=0.0 if behind else -power.real,
                q_mvar=None if behind else -power.imag, v_set_pu=float(elm.Vm),
            )
            self.keep("generators", key, elm, used | {"Vm"})
            self.say("The case holds these external grids as generators that hold a voltage", key)

    def source_bus(self, elm: Any, node: _Node) -> _Node:
        """The bus behind the impedance of an external grid, which VeraGrid leaves out.

        The source has the angle ``Va`` there whatever happens, so the bus is a reference.
        """
        number = max(item.number for item in self.nodes.values()) + 1
        key = bus_key(number)
        at = _Node(node.bus, len(self.nodes), node.active, True, number=number, root=len(self.nodes))
        at.holds.append((float(elm.Vm), True))
        self.nodes[-number] = at
        self.sources.add(number)
        self.document.buses.append(BusRecord(
            key=key, number=number, name=f"{elm.name} source",
            vn_kv=float(node.bus.Vnom) if node.bus.Vnom > 0.0 else None, type="ref",
            v_pu=float(elm.Vm), angle_deg=math.degrees(elm.Va), in_service=node.active,
        ))
        numbers = (node.number, number)
        ckt = self.id_of("branch", numbers, elm)
        self.document.lines.append(LineRecord(
            key=branch_key(*numbers, ckt), ckt=ckt, **_between(numbers),
            r_pu=_given(elm.r), x_pu=float(elm.x), rate_a_mva=0.0, in_service=bool(elm.active),
        ))
        if elm.active and node.active:
            self.links.append(numbers)
        self.say(
            "These external grids are a source behind an impedance. The case has a bus for the "
            "source, and the impedance is a line to it",
            f"{elm.name} is at {key}",
        )
        return at

    def read_shunts(self) -> None:
        """Fixed shunts, and the devices VeraGrid regulates with a susceptance or a converter."""
        from VeraGridEngine.enumerations import ShuntControlMode

        used = {"bus", "active", "G", "B"}
        for elm in self.grid.shunts:
            node = self.placed(elm)
            if node is None:
                continue
            scale = 0.001 if elm.use_kw else 1.0
            key = self.add_shunt(elm, node.number, elm.G * scale, elm.B * scale, bool(elm.active))
            self.keep("shunts", key, elm, used)
        for elm in self.grid.controllable_shunts:
            node = self.placed(elm)
            if node is None:
                continue
            scale = 0.001 if elm.use_kw else 1.0
            mode = elm.control_mode
            fixed = complex(elm.G, elm.B)
            if mode == ShuntControlMode.Discrete:
                on = int(elm.step)
                on = on if 0 <= on <= len(elm.b_steps) else 0
                fixed = complex(sum(elm.g_steps[:on]), sum(elm.b_steps[:on]))
            if mode == ShuntControlMode.Continuous:
                limits = _ordered(_limit(elm.Bmin, scale), _limit(elm.Bmax, scale))
                key = self.add_unit(
                    elm, node, holds=True, p_mw=0.0, q_mvar=_something(elm.B) * scale,
                    v_set_pu=float(_set_point(elm)), q_min_mvar=limits[0], q_max_mvar=limits[1],
                )
                self.keep("generators", key, elm, used | {"Vset", "control_mode", "Bmin", "Bmax"})
                self.say(
                    "These shunts are regulated without steps to hold a voltage. The case has each "
                    "as a generator of no active power, whose reactive limits are the susceptance "
                    "limits at 1 pu",
                    key,
                )
                if _something(elm.G):
                    self.add_shunt(elm, node.number, elm.G * scale, 0.0, bool(elm.active))
                continue
            key = self.add_shunt(elm, node.number, fixed.real * scale, fixed.imag * scale, bool(elm.active))
            self.keep("shunts", key, elm, used, _STEPS if mode != ShuntControlMode.Locked else ())
            if mode != ShuntControlMode.Locked:
                self.say(
                    "These shunts are switched or regulated in VeraGrid. The case has the "
                    "susceptance they have now, and ext has their steps and targets",
                    f"{key} ({mode.value})",
                )

    def read_compensators(self) -> None:
        """STATCOMs, SVCs and synchronous compensators, by what each holds."""
        svcs = {id(elm) for elm in self.grid.svcs}
        for elm in [*self.grid.statcoms, *self.grid.svcs, *self.grid.synchronous_compensators]:
            node = self.placed(elm)
            if node is None:
                continue
            susceptance = id(elm) in svcs
            kind = str(elm.device_type.value)
            used = {"bus", "active", "Vset", "Qset", "Bset", "is_controlled", "Snom", "Qmin", "Qmax", "Bmin", "Bmax"}
            if susceptance and not _holds_voltage(elm):
                key = self.add_shunt(elm, node.number, 0.0, elm.Bset, bool(elm.active))
                self.keep("shunts", key, elm, used, ("Vset", "droop") if elm.is_controlled else ())
                self.say(
                    "The case holds these SVCs as shunts of the susceptance they are set to",
                    f"{key} (follows the voltage by a droop in VeraGrid)" if elm.is_controlled else key,
                )
                continue
            holds = _holds_voltage(elm)
            limits = (elm.Bmin, elm.Bmax) if susceptance else (elm.Qmin, elm.Qmax)
            low, high = _ordered(_limit(limits[0]), _limit(limits[1]))
            key = self.add_unit(
                elm, node, holds=holds, p_mw=0.0,
                q_mvar=float(elm.Bset if susceptance else elm.Qset),
                v_set_pu=float(elm.Vset) if holds else None, q_min_mvar=low, q_max_mvar=high,
                mbase_mva=None if susceptance else _limit(elm.Snom) or None,
            )
            self.keep("generators", key, elm, used)
            self.say("The case holds these compensators as generators of no active power", f"{key} ({kind})")

    def is_controlled(self) -> bool:
        """Whether VeraGrid solves the grid with the power flow it has for controlled devices."""
        from VeraGridEngine.enumerations import GeneratorType

        grid = self.grid
        facts = [
            *grid.upfc_devices, *grid.tcsc_devices, *grid.sssc_devices, *grid.ipfc_devices,
            *grid.statcoms, *grid.svcs, *grid.synchronous_compensators, *grid.lcc_devices,
            *grid.vsc_devices,
        ]
        droops = [u for u in grid.static_generators if str(u.control_mode.value) != "PQ"]
        droops += [u for u in grid.generators if str(u.control_mode.value) not in ("V", "Q")]
        machines = [u for u in grid.generators if u.tpe == GeneratorType.Asynchronous]
        taps = (
            getattr(elm, name, None)
            for elm in self.branches()
            for name in ("tap_module_control_mode", "tap_phase_control_mode")
        )
        return any(elm.active for elm in (*facts, *droops, *machines)) or any(
            mode is not None and str(mode.value) != "Fixed" for mode in taps
        )

    def read_hvdc(self) -> None:
        """An HVDC line as two units: one takes its power out of a bus, the other gives what
        the line does not lose to the other bus. Both hold the voltage, as in VeraGrid.

        The loss is ``r I^2``. VeraGrid's plain power flow takes the current at the set voltage of
        the sending end and has that end give the stated power. The one it runs for a grid with
        controlled devices takes the current at the voltage of the first bus, and that bus gives
        the stated power whichever way it flows.
        """
        from VeraGridEngine.enumerations import HvdcControlType

        controlled = self.is_controlled()
        for elm in self.grid.hvdc_lines:
            ends = (self.node(elm.bus_from), self.node(elm.bus_to))
            if ends[0] is None or ends[1] is None:
                self.keep_whole(elm, "These HVDC lines are not connected at both ends, so the case leaves them out")
                continue
            power = float(elm.Pset)
            sending, volts = (elm.bus_from, elm.Vset_f) if power > 0.0 else (elm.bus_to, elm.Vset_t)
            if controlled:
                sending = elm.bus_from
                volts = next((v for v, _p in ends[0].holds), float(elm.Vset_f))
            loss = _something(elm.r) * (power / (sending.Vnom * volts)) ** 2 if power else 0.0
            at_start = power > 0.0 or controlled
            injected = (-power, power - loss) if at_start else (-power - loss, power)
            lost = [str(bus.name) for bus in (elm.bus_from, elm.bus_to) if id(bus) in self.merged]
            if lost and power and elm.active and not controlled:
                self.say(
                    f"VeraGrid {_version()} leaves the power of an HVDC line out of its power flow at "
                    "a bus that a closed switch joins to another. The case has that power, so its "
                    "power flow differs from VeraGrid's there",
                    f"{elm.name} at {' and '.join(lost)}",
                )
            reactive = elm.get_q_limits(P=power)
            keys = []
            for place, node in enumerate(ends):
                assert node is not None
                low, high = _ordered(float(reactive[2 * place]), float(reactive[2 * place + 1]))
                keys.append(self.add_unit(
                    elm, node, holds=True, weighs=False, p_mw=injected[place],
                    v_set_pu=float((elm.Vset_f, elm.Vset_t)[place]),
                    q_min_mvar=low, q_max_mvar=high,
                    op=GeneratorOp(p_min_mw=injected[place], p_max_mw=injected[place]),
                ))
            self.ext.setdefault("hvdc_lines", {})[keys[0]] = {
                **self.values(elm, {"bus_from", "bus_to"}), "other_end": keys[1],
            }
            self.say(
                "The case has no HVDC line. Each of these is two generators, one that takes the "
                "power of the line from a bus and one that gives it to the other",
                f"{elm.name} is {keys[0]} and {keys[1]}",
            )
            if elm.control_mode == HvdcControlType.type_0_free:
                self.say(
                    "The power of these HVDC lines follows the angle between their buses in "
                    "VeraGrid. The case has the power they are set to",
                    str(elm.name),
                )

    # Series

    def add_series(self, elm: Any, keys: list[str], parts: set[str]) -> bool:
        """The profile of a load as factors, where one factor scales every part of it.

        Answers whether everything its profiles say is in the document.
        """
        times = self.grid.time_profile
        profiles = {
            name: elm.get_profile_by_prop(elm.registered_properties[name]) for name in (*parts, "active")
        }
        steps = {profile.size() for profile in profiles.values() if profile.size()}
        if times is None or not steps:
            return True
        varies = {
            name: _flat(profile)
            for name, profile in profiles.items()
            if profile.size() and any(value != getattr(elm, name) for value in _flat(profile))
        }
        if not varies:
            return True
        resolution = self.resolution()
        factors = self.factors(elm, profiles, parts) if resolution is not None else None
        if factors is None or any(profile.n_cols > 1 for profile in profiles.values()):
            self.say(
                "The profiles of these loads cannot be one factor for each equal step of time, "
                "which is what the case has a place for; they are in ext",
                keys[0],
            )
            return False
        assert resolution is not None
        if self.document.series is None:
            self.document.series = CaseSeries(start=times[0].isoformat())
        self.document.series.load.extend(
            SeriesProfile(applies_to=key, resolution_s=resolution, factors=factors) for key in keys
        )
        return True

    def resolution(self) -> float | None:
        """The seconds between two points of the grid's time profile, or None when they vary."""
        times = self.grid.time_profile
        gaps = {(after - before).total_seconds() for before, after in zip(times[:-1], times[1:], strict=True)}
        return gaps.pop() if len(gaps) == 1 and min(gaps) > 0.0 else None

    def factors(self, elm: Any, profiles: dict[str, Any], parts: set[str]) -> list[float] | None:
        """The factor of each step that takes every part from its value to its profile."""
        steps = len(self.grid.time_profile)
        answer: list[float] | None = None
        for name in sorted(parts):
            now = float(getattr(elm, name))
            profile = profiles[name]
            values = [float(v) for v in _flat(profile)] if profile.size() else [now] * steps
            if len(values) != steps:
                return None
            if now == 0.0:
                if any(values):
                    return None
                continue
            found = [value / now for value in values]
            if answer is None:
                answer = found
            elif not all(math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12) for a, b in zip(answer, found, strict=True)):
                return None
        if answer is None or any(factor < 0.0 for factor in answer):
            return None
        on = _flat(profiles["active"]) if profiles["active"].size() else [elm.active] * steps
        if not elm.active and any(on):
            return None
        return [factor if running or not elm.active else 0.0 for factor, running in zip(answer, on, strict=True)]

    # What ties it together

    def settle_units(self) -> None:
        """Order the units so that the first on a bus is the one VeraGrid takes the voltage
        from, and give a source to a reference bus where no unit holds the voltage."""
        units: dict[int, list[_Unit]] = {}
        nodes = {node.number: node for node in self.nodes.values() if node.root == node.index}
        for unit in self.units:
            units.setdefault(unit.record.bus, []).append(unit)
        for number, node in nodes.items():
            here = units.get(number, [])
            holding = [unit for unit in here if unit.holds and unit.record.in_service]
            if node.active and node.slack:
                volts = node.holds[0][0] if node.holds else self.free_voltage(node)
                if not any(unit.record.v_set_pu == volts for unit in holding):
                    ident = self.id_of("generator", (number,), node.bus)
                    source = GeneratorRecord(
                        key=generator_key(number, ident), bus=number, id=ident, v_set_pu=volts
                    )
                    units[number] = here = [_Unit(source, True), *here]
                    self.say(
                        "These reference buses have no unit that holds the voltage. VeraGrid "
                        "supplies them with whatever is missing, and the case has a generator that does",
                        f"{source.key} at {volts:g} pu",
                    )
            if not node.holds or not here:
                continue
            volts = node.holds[0][0]
            here.sort(key=lambda unit: (
                not (unit.holds and unit.record.in_service and unit.record.v_set_pu == volts),
                not (unit.holds and unit.record.in_service),
            ))
            if len({unit.record.v_set_pu for unit in holding}) > 1:
                self.say(
                    "The units of these buses have different voltage set points. VeraGrid takes one, "
                    "and that unit is the first of the bus in the case",
                    f"{bus_key(number)} at {volts:g} pu",
                )
        self.document.generators.extend(
            unit.record for number in units for unit in units[number]
        )

    def settle_references(self) -> None:
        """Mark the reference VeraGrid takes in a part of the network that names none.

        It is the bus with the most active power among those a unit holds the voltage of.
        """
        records = {bus.number: bus for bus in self.document.buses}
        nodes = {node.number: node for node in self.nodes.values() if node.root == node.index}
        near: dict[int, list[int]] = {}
        for first, second in self.links:
            near.setdefault(first, []).append(second)
            near.setdefault(second, []).append(first)
        power: dict[int, float] = {}
        for node in self.nodes.values():
            power[node.number] = power.get(node.number, 0.0) + node.p_mw
        declared = str(getattr(self.grid.island_reference_policy, "name", "")) == "DeclaredReference"
        seen: set[int] = set()
        for number, record in records.items():
            if number in seen or not record.in_service:
                continue
            seen.add(number)
            part, waiting = [number], [number]
            while waiting:
                for other in near.get(waiting.pop(), []):
                    if other not in seen:
                        seen.add(other)
                        part.append(other)
                        waiting.append(other)
            if any(records[item].type == "ref" and item not in self.sources for item in part):
                continue
            able = sorted(
                (item for item in part if item not in self.sources and any(p for _v, p in nodes[item].holds)),
                key=lambda item: nodes[item].index,
            )
            shown = f"the part of {record.key} ({len(part)} {'bus' if len(part) == 1 else 'buses'})"
            if not able or declared:
                self.say((
                    "The only reference of these parts of the network is behind an impedance. "
                    "VeraGrid leaves them without voltage, where the case has the source feed them"
                    if self.sources.intersection(part)
                    else "No bus of these parts of the network is a reference, and VeraGrid leaves "
                    "them without voltage"
                ), shown)
                continue
            chosen = max(able, key=lambda item: power[item])
            records[chosen].type = "ref"
            self.say(
                "No bus of these parts of the network is marked as the reference. The case marks "
                "the one VeraGrid takes, which gives the most power, and angles are measured from it",
                f"{records[chosen].key} for {shown}",
            )

    def read_rest(self) -> None:
        """Keep every other list of the grid as VeraGrid writes it."""
        from VeraGridEngine.enumerations import DeviceType

        read = {getattr(DeviceType, name) for name in _READ_LISTS}
        read |= {DeviceType.Transformer3WDevice, DeviceType.TransformerNwDevice}
        blank = type(self.grid)()
        for templates in self.grid.template_objects_dict.values():
            for template in templates:
                kind = template.device_type
                if kind in read:
                    continue
                read.add(kind)
                members = self.grid.get_elements_by_type(kind)
                # A new grid has a scenario of its own, which says nothing.
                if len(members) <= len(blank.get_elements_by_type(kind)):
                    continue
                self.ext.setdefault("other", {})[str(kind.value)] = [self.values(elm) for elm in members]
                self.say(
                    "The case has no place for these lists of the VeraGrid grid, which are in ext",
                    f"{kind.value} ({len(members)})",
                )
        if self.grid.diagrams:
            self.say(f"The drawings of the VeraGrid file are not read ({len(self.grid.diagrams)})")
        self.ext["grid"] = _plain(self.grid.to_dict())
        self.ext["about"] = (
            f"Values of VeraGrid {_version()} by its own names and in its own units. A value of a "
            "device that is not here is the one VeraGrid gives a new device."
        )
        if self.profiles and self.grid.time_profile is not None:
            self.ext["time"] = [moment.isoformat() for moment in self.grid.time_profile]
            self.say(
                "The case has a profile for the power of a load only. These profiles are in ext, "
                "with their times",
                *self.profiles,
            )
        if self.models:
            self.say("The dynamic models of these devices are kept in ext and are not in the case", *self.models)

    def say_extra(self) -> None:
        """Say which values of VeraGrid the records have no field for."""
        for group, counts in self.extra.items():
            for name in list(counts):
                if name.endswith("_prof") or name in ("rms_model", "emt_model"):
                    del counts[name]
            if counts:
                self.say(
                    f"The case has no field for these values of the {group}, which are in ext by "
                    "VeraGrid's names",
                    *(f"{name} ({count})" for name, count in sorted(counts.items(), key=lambda i: -i[1])),
                )

    def read(self) -> CaseDocument:
        self.read_buses()
        self.read_branches()
        self.read_generators()
        self.read_shunts()
        self.read_compensators()
        self.read_external_grids()
        self.read_static_generators()
        self.read_hvdc()
        self.read_loads()
        if not self.nodes:
            self.say("The VeraGrid grid has no AC bus, so the case is empty")
        self.settle_units()
        self.settle_references()
        self.read_rest()
        self.say_extra()
        self.document.notes = self.notes()
        self.document.ext = {"veragrid": self.ext}
        return validate_case_document(self.document.model_dump(by_alias=True))


def _version() -> str:
    """The version of the VeraGrid that read the grid, whose defaults ``ext`` leaves out."""
    from importlib.metadata import version

    return version("veragridengine")


def _flat(profile: Any) -> list[Any]:
    """The values of a profile, one a step (of its first scenario when it has several)."""
    values = profile.toarray()
    return [row[0] for row in values.tolist()] if values.ndim == 2 else list(values.tolist())


def _set_point(elm: Any) -> float:
    """The voltage a device holds: its facility's where the device follows it."""
    if elm.facility is not None and elm.use_facility_control:
        return float(elm.facility.Vset)
    return float(elm.Vset)


def _holds_voltage(elm: Any) -> bool:
    """Whether a STATCOM, an SVC or a synchronous compensator holds the voltage of its bus.

    An SVC with a droop follows the voltage instead.
    """
    return bool(elm.is_controlled) and elm.Vset > 0.0 and getattr(elm, "droop", 0.0) <= 0.0


def _poles(elm: Any) -> tuple[bool, ...]:
    """The poles of a switch that are closed; one closed pole for any other branch."""
    if not hasattr(elm, "phase_a_closed"):
        return (True,)
    return bool(elm.phase_a_closed), bool(elm.phase_b_closed), bool(elm.phase_c_closed)


def _is_closed(elm: Any) -> bool:
    return bool(elm.active) and all(_poles(elm))


def _is_transformer(elm: Any) -> bool:
    return hasattr(elm, "vector_group_number")


def _windings(elm: Any) -> list[Any]:
    """The windings of a transformer of three windings or of any number."""
    if hasattr(elm, "winding1"):
        return [elm.winding1, elm.winding2, elm.winding3]
    return list(elm.windings)


def _angle_limits(elm: Any) -> tuple[float | None, float | None]:
    """The limits of the angle across a branch in degrees, None for a full turn."""
    held = [getattr(elm, name, None) for name in ("angle_min", "angle_max")]
    low, high = (
        None if value is None or abs(value) >= _FULL_TURN_RAD else math.degrees(value) for value in held
    )
    return _ordered(low, high)


def _pi_of(elm: Any) -> _Pi:
    """The equivalent of a branch as VeraGrid's power flow has it (see the module's text)."""
    r, x = float(elm.R), float(elm.X)
    if hasattr(elm, "alpha") and hasattr(elm, "temp_oper") and not hasattr(elm, "phase_a_closed"):
        r *= 1.0 + elm.alpha * (elm.temp_oper - elm.temp_base)
    phase = float(getattr(elm, "tap_phase", 0.0))
    if _is_transformer(elm):
        factors = elm.tap_changer.get_impedance_correction()
        r, x = r * factors[0], x * factors[1]
        phase += round(elm.get_clock_phase() / (math.pi / 6.0)) * math.pi / 6.0
    vf, vt = (float(value) for value in elm.get_virtual_taps())
    tap = float(getattr(elm, "tap_module", 1.0))
    return _Pi(
        r=_something(r) * vt**2,
        x=_something(x) * vt**2,
        b=_something(float(getattr(elm, "B", 0.0))) / vt**2,
        g=_something(float(getattr(elm, "G", 0.0))) / vt**2,
        ratio=tap * vf / vt,
        shift_rad=phase,
        vf=vf,
        vt=vt,
        tap=tap,
    )


def document_from_grid(grid: Any, name: str) -> CaseDocument:
    """The case document of a VeraGrid ``MultiCircuit``, whoever made it.

    The grid is only read. The document says what VeraGrid's power flow solves; its ``notes``
    say what it holds another way or not at all, and ``ext["veragrid"]`` has those values.
    """
    return _Reader(grid, name).read()


def read_veragrid_file(path: Path) -> CaseDocument:
    """The case document of a file that VeraGrid opens, with the file named as its source.

    What VeraGrid says was wrong in the file is in the notes. A file it cannot open is refused.
    """
    from VeraGridEngine.IO.file_open import FileOpen

    from tensa.engines.veragrid.grid import _logger_sentences

    try:
        content = path.read_bytes()
    except OSError as exc:
        raise CaseDocumentError(f"{path.name} cannot be read: {exc.strerror or exc}") from exc
    # VeraGrid's own open_file, which does not hand out what it logged.
    opener = FileOpen(str(path))
    try:
        grid = opener.open()
    except Exception as exc:  # the parsers of a dozen formats raise whatever they meet
        raise CaseDocumentError(f"VeraGrid could not open {path.name}: {exc}") from exc
    if grid is None:
        said = "; ".join(_logger_sentences(opener.logger, "error"))
        raise CaseDocumentError(f"VeraGrid could not open {path.name}" + (f": {said}" if said else ""))
    document = document_from_grid(grid, path.stem)
    document.source = CaseSource(
        format=path.suffix.lower().lstrip(".") or "veragrid",
        files=[path.name],
        sha256=[hashlib.sha256(content).hexdigest()],
    )
    faults = _logger_sentences(opener.logger, "error")
    document.notes = [*(f"VeraGrid said of the file: {fault}" for fault in faults), *document.notes]
    return document


__all__ = ["document_from_grid", "read_veragrid_file"]
