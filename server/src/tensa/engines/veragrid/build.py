"""Make a VeraGrid grid of a case document, device by device.

This is the inverse of ``read.py``, whose text says what each value means to VeraGrid. The grid
of a study holds every branch at the nominal voltages of its buses, with the whole ratio in the
tap module: VeraGrid's AC power flow would take a rated voltage that differs from the bus's as a
part of the ratio, and its DC power flow, its factors and its linear optimal power flow would
not. With ``rate``, ``vf`` and ``vt`` the rating of a transformer in MVA and its rated voltages
over the nominal ones,

    R = r_pu (Sbase / rate) vf^2        tap_module = tap vf / vt

and the charging ``b_pu`` goes the other way. ``for_file`` asks for the grid as a person opens
it: with the rated voltages of the windings, the batteries, the steps of the switched shunts,
the load profiles, and an open limit where the case gives none.

What VeraGrid holds a unit to is not a field of the document. A unit holds a voltage where its
bus is a ``pv`` or a ``ref`` bus and it has a set point. Any other gives its stated reactive
power.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Any, Final

from tensa.core.errors import AndesAppError
from tensa.engines.andes.elements import on_unit_base
from tensa.engines.case_doc import (
    BusRecord,
    CaseDocument,
    DeviceRecord,
    GeneratorRecord,
    LineRecord,
    TransformerRecord,
    system_base,
)
from tensa.engines.doc_raw import on_system_base
from tensa.engines.veragrid.keymap import KeyMap

#: What VeraGrid writes for a limit that is not given, in MW, MVAr and MVA.
NO_LIMIT: Final = 9999.0
#: What is said of the units whose least power the case does not give.
NO_LEAST_POWER: Final = (
    "The case does not give the least power of these units. None is taken to draw power that it "
    "does not draw now"
)
#: The frequency a PSS/E file without one is read at, in Hz.
_NEW_CASE_HZ: Final = 60.0
#: When a series that gives no start begins, as the other engines have it.
_SERIES_START: Final = "2026-01-01T00:00:00"
#: How the note on a missing frequency begins, for a study that reads none.
NO_FREQUENCY: Final = "The case has no frequency"
#: The voltage limits VeraGrid gives a new bus. A study that reads limits takes them from the
#: case or the request, never from these.
_NEW_BUS_LIMITS: Final = (0.9, 1.1)
#: What a branch of the catalogue has to ground besides its charging.
_END_SHUNTS: Final = ("g", "g1", "g2", "b1", "b2")
#: Values of a tap changer that only VeraGrid's own file states, by VeraGrid's names.
_TAP_LIMITS: Final = ("tap_module_min", "tap_module_max", "tap_phase_min", "tap_phase_max")
_TAP_TARGETS: Final = ("vset", "Pset", "Qset")
_SEQUENCES: Final = ("R0", "X0", "G0", "B0", "R2", "X2", "G2", "B2")
_STORAGE: Final = (
    "Enom", "soc_0", "min_soc", "max_soc", "charge_efficiency", "discharge_efficiency",
)
#: What the reader kept of a VeraGrid grid that a file gets again, and what is no value.
_WRITTEN_BACK: Final = frozenset({
    *_TAP_LIMITS, *_TAP_TARGETS, *_SEQUENCES, *_STORAGE, "tap_module_control_mode",
    "tap_phase_control_mode", "regulation_bus", "conn_f", "conn_t", "b_steps", "g_steps", "Vset",
    "idtag", "rdfid", "name", "code", "color", "ys", "ysh", "G", "Qmin", "Qmax",
})


def named(keys: Iterable[str]) -> str:
    """The first ten keys, and how many more there are."""
    keys = list(dict.fromkeys(keys))
    return ", ".join(keys[:10]) + (f" and {len(keys) - 10} more" if len(keys) > 10 else "")


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


class GridBuilder:
    """One grid, made of one document whose bus numbers a file can hold."""

    def __init__(self, document: CaseDocument, *, for_file: bool = False) -> None:
        from VeraGridEngine.Devices.multi_circuit import MultiCircuit

        self.document = document
        self.for_file = for_file
        self.base = system_base(document)
        frequency = document.freq_hz or _NEW_CASE_HZ
        self.grid = MultiCircuit(name=document.name, Sbase=self.base, fbase=frequency)
        self.keys = KeyMap()
        self.records = {bus.number: bus for bus in document.buses}
        self.bus: dict[int, Any] = {}
        self.said: dict[str, list[str]] = {}
        if not document.freq_hz:
            self.say(f"{NO_FREQUENCY}, and {frequency:g} Hz is taken")
        self.devices: dict[str, list[DeviceRecord]] = {}
        for device in document.devices:
            self.devices.setdefault(device.kind, []).append(device)
        held = document.ext.get("veragrid")
        self.ext: dict[str, Any] = held if isinstance(held, dict) else {}

    def say(self, sentence: str, *about: str) -> None:
        """Note ``sentence`` once, with everything it is about after it."""
        self.said.setdefault(sentence, []).extend(about)

    def notes(self) -> list[str]:
        return [f"{text}: {named(about)}." if about else f"{text}." for text, about in self.said.items()]

    def kept(self, group: str, key: str) -> dict[str, Any]:
        """What the reader of a VeraGrid file kept of a device beside its record."""
        found = (self.ext.get(group) or {}).get(key)
        return found if isinstance(found, dict) else {}

    def build(self) -> tuple[Any, KeyMap, list[str]]:
        self.add_buses()
        self.add_branches()
        self.add_generators()
        self.add_loads()
        self.add_shunts()
        if self.for_file:
            self.add_profiles()
            self.say_what_the_file_lacks()
        else:
            self.say_what_a_study_lacks()
        return self.grid, self.keys, self.notes()

    # Buses

    def add_buses(self) -> None:
        from VeraGridEngine import Devices as dev

        areas = self.groups("Area", "A", (bus.area for bus in self.document.buses), dev.Area)
        zones = self.groups("Zone", "Z", (bus.zone for bus in self.document.buses), dev.Zone)
        for area in areas.values():
            self.grid.add_area(area)
        for zone in zones.values():
            self.grid.add_zone(zone)
        without = []
        for record in self.document.buses:
            if not record.vn_kv:
                without.append(record.key)
            low, high = self.voltage_limits(record)
            bus = dev.Bus(
                name=record.name or record.key,
                code=str(record.number),
                Vnom=record.vn_kv or 1.0,
                vmin=low,
                vmax=high,
                active=record.in_service and record.type != "isolated",
                is_slack=record.type == "ref",
                area=areas.get(record.area),
                zone=zones.get(record.zone),
                Vm0=1.0 if record.v_pu is None else record.v_pu,
                Va0=math.radians(record.angle_deg or 0.0),
            )
            self.grid.add_bus(bus)
            self.bus[record.number] = bus
            self.keys.buses[record.key] = bus
        if without:
            self.say("These buses have no base voltage in the case, and 1 kV is taken", *without)

    def groups(
        self, kind: str, letter: str, numbers: Iterable[int | None], make: Any
    ) -> dict[int | None, Any]:
        """The areas or the zones the buses are in, by number, with the name the case gives."""
        names = {
            device.key.partition(":")[2]: device.name
            for device in self.devices.get(kind, [])
            if device.name
        }
        return {
            number: make(name=names.get(str(number), f"{letter}{number}"), code=str(number))
            for number in dict.fromkeys(numbers)
            if number is not None
        }

    def voltage_limits(self, record: BusRecord) -> tuple[float, float]:
        """The limits of a bus. One that is not given is open in a file; a study is given
        VeraGrid's own for a new bus, which holds nothing in it."""
        low, high = (0.0, NO_LIMIT) if self.for_file else _NEW_BUS_LIMITS
        return (
            low if record.v_min_pu is None else record.v_min_pu,
            high if record.v_max_pu is None else record.v_max_pu,
        )

    def nominal(self, number: int) -> float:
        return float(self.bus[number].Vnom)

    # Branches

    def add_branches(self) -> None:
        """Lines and transformers, each list in the order of the case.

        VeraGrid takes a line between two nominal voltages for a transformer of that ratio,
        so one the case has there is a transformer of ratio 1.
        """
        across = []
        for line in self.document.lines:
            if self.nominal(line.from_bus) == self.nominal(line.to_bus):
                self.grid.add_line(self.line(line))
            else:
                across.append(line)
        for transformer in self.document.transformers:
            self.grid.add_transformer2w(self.transformer(transformer))
        for line in across:
            self.grid.add_transformer2w(self.line_as_transformer(line))
        codes = {id(device): key for key, device in self.keys.branches.items()}
        self.keys.branches = {
            codes[id(device)]: device for device in self.grid.get_branches() if id(device) in codes
        }

    def reactance(self, record: LineRecord | TransformerRecord) -> float:
        if record.x_pu is None:
            raise AndesAppError(f"branch {record.key} has no reactance in the case")
        return record.x_pu

    def common(self, record: LineRecord | TransformerRecord) -> dict[str, Any]:
        """What a line and a transformer have alike: the ends, the names and the ratings."""
        rate = record.rate_a_mva or 0.0
        values: dict[str, Any] = {
            "bus_from": self.bus[record.from_bus],
            "bus_to": self.bus[record.to_bus],
            "name": record.name or record.key,
            "code": f"{record.from_bus}_{record.to_bus}_{record.ckt}",
            "active": record.in_service,
            "rate": rate,
            # A branch without a rating has a loading of nothing.
            "monitor_loading": bool(rate),
            "contingency_factor": 1.0,
        }
        if not self.for_file:
            # VeraGrid gives a new branch 1.4, which is a rating the case does not state.
            values["protection_rating_factor"] = 1.0
        emergency = (
            ("contingency_factor", record.rate_b_mva), ("protection_rating_factor", record.rate_c_mva),
        )
        for name, value in emergency:
            if value and rate:
                values[name] = value / rate
            elif value:
                self.say(
                    "VeraGrid holds an emergency rating as a share of the normal one, which these "
                    "branches do not have, so theirs is left out",
                    record.key,
                )
        return values

    def stated(self, r: float | None, b: float | None) -> dict[str, float]:
        """The resistance and the charging of a branch. One the case does not give is zero to a
        study. A file has VeraGrid's own mark for it, which its reader tells from a zero."""
        given = {"r": r, "b": b}
        return {
            name: value or 0.0 for name, value in given.items() if value is not None or not self.for_file
        }

    def to_ground(
        self, record: LineRecord | TransformerRecord, factor: float, ratio: float
    ) -> tuple[float, float]:
        """The conductance and the charging of a branch from what it has to ground at each end.

        ``factor`` takes them to the system base. VeraGrid holds one of each for the branch,
        half at an end. What one end has more than the other is a fixed shunt at that bus.
        """
        more = {name: _number(record.more.get(name)) or 0.0 for name in _END_SHUNTS}
        if not any(more.values()):
            return 0.0, 0.0
        conductance = 2.0 * min(more["g1"], more["g2"], key=abs)
        charging = 2.0 * min(more["b1"], more["b2"], key=abs)
        # The first winding stands behind the ratio.
        ends = ((record.from_bus, "1", 1.0 / ratio**2), (record.to_bus, "2", 1.0))
        for number, end, seen in ends:
            g = (more[f"g{end}"] - conductance / 2.0) * factor * seen
            b = (more[f"b{end}"] - charging / 2.0) * factor * seen
            if g or b:
                self.end_shunt(record, number, g * self.base, b * self.base)
        return (more["g"] + conductance) * factor, charging * factor

    def end_shunt(
        self, record: LineRecord | TransformerRecord, number: int, g_mw: float, b_mvar: float
    ) -> None:
        from VeraGridEngine import Devices as dev

        if not record.in_service and not self.for_file:
            return  # nothing flows there, and a study in time takes a device that is off for one
        self.grid.add_shunt(self.bus[number], dev.Shunt(
            name=f"{record.key} at {number}", code=f"{number}_{record.key}", G=g_mw, B=b_mvar,
            active=record.in_service,
        ))
        self.say(
            "These branches have more to ground at one end than at the other. VeraGrid has one "
            "value for both, so the difference is a fixed shunt at the bus, which stays there when "
            "a study opens the branch",
            record.key,
        )

    def line(self, record: LineRecord) -> Any:
        from VeraGridEngine import Devices as dev

        g, b = self.to_ground(record, self.line_factor(record), 1.0)
        values = self.common(record) | {"x": self.reactance(record), "g": g} | self.stated(
            record.r_pu, None if record.b_pu is None and not b else (record.b_pu or 0.0) + b
        )
        for name, limit in (("angle_min", record.angle_min_deg), ("angle_max", record.angle_max_deg)):
            if limit is not None:
                values[name] = math.radians(limit)
        device = dev.Line(**values)
        self.restore_sequences("lines", record.key, device)
        self.keys.branches[record.key] = device
        return device

    def line_factor(self, record: LineRecord) -> float:
        """What takes the shunts of a line's ends, which are on its own base, to the system's."""
        vn = self.records[record.from_bus].vn_kv
        return 1.0 / on_unit_base(
            _number(record.more.get("Sn")) or self.base,
            _number(record.more.get("Vn1")) or vn, self.base, vn,
        )

    def line_as_transformer(self, record: LineRecord) -> Any:
        g, b = self.to_ground(record, self.line_factor(record), 1.0)
        self.refuse_angle_limits(record)
        return self.two_windings(
            record, record.r_pu, self.reactance(record), g,
            None if record.b_pu is None and not b else (record.b_pu or 0.0) + b, 1.0, 0.0,
        )

    def transformer(self, record: TransformerRecord) -> Any:
        scale, ratio = on_system_base(record, self.records, self.base)
        g, b = self.to_ground(record, 1.0 / scale, ratio)
        self.refuse_angle_limits(record)
        device = self.two_windings(
            record,
            None if record.r_pu is None else record.r_pu * scale,
            self.reactance(record) * scale,
            g,
            None if record.b_pu is None and not b else (record.b_pu or 0.0) / scale + b,
            ratio,
            math.radians(record.shift_deg or 0.0),
        )
        if record.rate_mva is not None:
            device.Sn = record.rate_mva
        if self.for_file:
            self.rate_windings(record, device)
            self.restore_tap_changer(record.key, device)
        return device

    def two_windings(
        self,
        record: LineRecord | TransformerRecord,
        r: float | None,
        x: float,
        g: float,
        b: float | None,
        ratio: float,
        shift: float,
    ) -> Any:
        """A transformer of VeraGrid at the nominal voltages of its two buses."""
        from VeraGridEngine import Devices as dev

        volts = (self.nominal(record.from_bus), self.nominal(record.to_bus))
        values = self.common(record) | {
            "HV": max(volts), "LV": min(volts), "x": x, "tap_module": ratio, "tap_phase": shift,
            "nominal_power": self.base, "g": g,
        } | self.stated(r, b)
        device = dev.Transformer2W(**values)
        self.restore_sequences("transformers", record.key, device)
        self.keys.branches[record.key] = device
        return device

    def refuse_angle_limits(self, record: LineRecord | TransformerRecord) -> None:
        if record.angle_min_deg is not None or record.angle_max_deg is not None:
            self.say(
                "A transformer of VeraGrid has no limit of the angle across it, so those of these "
                "branches are left out",
                record.key,
            )

    def rate_windings(self, record: TransformerRecord, device: Any) -> None:
        """Give a transformer the rated voltages of its windings, and the tap that is left.

        VeraGrid decides by the voltages which winding is at which bus. Where it would take
        them the other way round, the ratio stays in the tap as in a study. A bus without a base
        voltage has that of the winding, as in ``on_system_base``.
        """
        ends = ((record.from_bus, record.vn_from_kv), (record.to_bus, record.vn_to_kv))
        volts = [self.nominal(number) for number, _rated in ends]
        vf, vt = (
            (rated or held) / held if (held := self.records[number].vn_kv) else 1.0
            for number, rated in ends
        )
        if (vf, vt) == (1.0, 1.0):
            return
        before = device.HV, device.LV
        rated = vf * volts[0], vt * volts[1]
        for high, low in (rated, rated[::-1]):
            device.HV, device.LV = high, low
            taps = device.get_virtual_taps()
            if all(math.isclose(a, b, rel_tol=1e-12) for a, b in zip(taps, (vf, vt), strict=True)):
                break
        else:
            device.HV, device.LV = before
            self.say(
                "VeraGrid would take the windings of these transformers the other way round, so "
                "their rated voltages are in the tap",
                record.key,
            )
            return
        device.R, device.X = device.R / vt**2, device.X / vt**2
        device.G, device.B = device.G * vt**2, device.B * vt**2
        device.tap_module = 1.0 if record.tap is None else record.tap

    def restore_sequences(self, group: str, key: str, device: Any) -> None:
        """The zero and negative sequence of a branch, where a VeraGrid file stated them.

        They are per unit of the windings' ratings there, which only a file has again.
        """
        if not self.for_file:
            return
        held = self.kept(group, key)
        for name in _SEQUENCES:
            if (value := _number(held.get(name))) is not None and hasattr(device, name):
                setattr(device, name, value)
        if hasattr(device, "conn_f"):
            for name in ("conn_f", "conn_t"):
                restore_choice(device, name, held.get(name))

    def restore_tap_changer(self, key: str, device: Any) -> None:
        """What a VeraGrid file stated of the tap changer of a transformer."""
        held = self.kept("transformers", key)
        for name in (*_TAP_LIMITS, *_TAP_TARGETS):
            if (value := _number(held.get(name))) is not None:
                setattr(device, name, value)
        for name in ("tap_module_control_mode", "tap_phase_control_mode"):
            restore_choice(device, name, held.get(name))
        regulated = self.keys.buses.get(str(held.get("regulation_bus")))
        if regulated is not None:
            device.regulation_bus = regulated

    # Units

    def holding(self) -> set[str]:
        """The units that hold a voltage.

        One without a set point stands back for one beside it that has one. Where no unit of
        a held bus has any, the first takes 1 pu.
        """
        at: dict[int, list[GeneratorRecord]] = {}
        for unit in self.document.generators:
            at.setdefault(unit.bus, []).append(unit)
        holding: set[str] = set()
        for number, units in at.items():
            bus = self.records[number]
            stated = [unit for unit in units if unit.v_set_pu is not None]
            if bus.type not in ("pv", "ref"):
                if running := [unit.key for unit in stated if unit.in_service]:
                    self.say(
                        "These units have a voltage set-point, but the case has their bus as one "
                        "whose voltage no unit holds, so each gives its stated reactive power",
                        *running,
                    )
                continue
            holding.update(unit.key for unit in stated)
            if any(unit.in_service for unit in stated) or not any(unit.in_service for unit in units):
                continue
            for unit in units:
                if unit.v_set_pu is None:
                    holding.add(unit.key)
                    if unit.in_service:
                        self.say("These units have no voltage set-point, and 1 pu is taken", unit.key)
        return holding

    def add_generators(self) -> None:
        from VeraGridEngine import Devices as dev
        from VeraGridEngine.enumerations import GeneratorControlMode

        holding = self.holding()
        batteries = self.batteries() if self.for_file else {}
        for record in self.document.generators:
            onto = self.base / (record.mbase_mva or self.base)
            op = record.op
            values: dict[str, Any] = {
                "name": record.name or record.key,
                "code": f"{record.bus}_{str(record.id).strip()}",
                "active": record.in_service,
                "P": record.p_mw or 0.0,
                "Q": record.q_mvar or 0.0,
                "vset": 1.0 if record.v_set_pu is None else record.v_set_pu,
                "control_mode": (
                    GeneratorControlMode.V if record.key in holding else GeneratorControlMode.Q
                ),
                "Qmin": -NO_LIMIT if record.q_min_mvar is None else record.q_min_mvar,
                "Qmax": NO_LIMIT if record.q_max_mvar is None else record.q_max_mvar,
                # A unit whose least power is not given is not taken to draw any.
                "Pmin": (
                    min(0.0, record.p_mw or 0.0) if op is None or op.p_min_mw is None else op.p_min_mw
                ),
                "Pmax": NO_LIMIT if op is None or op.p_max_mw is None else op.p_max_mw,
                "Snom": record.mbase_mva or NO_LIMIT,
            }
            if record.r_source_pu is not None:
                values["r1"] = record.r_source_pu * onto
            reactance = (
                record.x_source_pu if record.x_subtransient_pu is None else record.x_subtransient_pu
            )
            if reactance is not None:
                values["x1"] = reactance * onto
            stored = batteries.get(record.key)
            device = dev.Generator(**values) if stored is None else dev.Battery(**values)
            for name, value in (stored or {}).items():
                setattr(device, name, value)
            self.put_operation(record, device)
            place = self.bus[record.bus]
            if stored is None:
                self.grid.add_generator(place, device)
            else:
                self.grid.add_battery(place, device)
            if record.regulated_bus is not None and record.regulated_bus != record.bus:
                device.control_bus = self.bus[record.regulated_bus]
            self.keys.generators[record.key] = device

    def put_operation(self, record: GeneratorRecord, device: Any) -> None:
        """The costs, the ramps and the minimum times. A ramp is in MW per hour there."""
        op = record.op
        if op is None:
            return
        for name, ramp in (("ramp_up", op.ramp_up_mw_per_min), ("ramp_down", op.ramp_down_mw_per_min)):
            if ramp is not None:
                setattr(device, name, ramp * 60.0)
        device.min_time_up = op.min_up_h or 0.0
        device.min_time_down = op.min_down_h or 0.0
        cost = op.cost
        if cost is None:
            return
        device.startup_cost = cost.startup_usd or 0.0
        device.shutdown_cost = cost.shutdown_usd or 0.0
        curve = quadratic_curve(record)
        if curve is None:
            self.say(
                "VeraGrid holds the cost of a unit as a polynomial of degree 2 or less. The cost "
                "curves of these units are something else and are left out",
                record.key,
            )
        else:
            device.Cost2, device.Cost, device.Cost0 = curve

    def batteries(self) -> dict[str, dict[str, float]]:
        """The energy, the charge and the efficiencies of each unit that is a battery.

        They are those of its ``ESD1``, or those a VeraGrid file stated.
        """
        answer: dict[str, dict[str, float]] = {}
        for record in self.document.generators:
            held = self.kept("generators", record.key)
            values = {name: _number(held.get(name)) for name in _STORAGE}
            if values["Enom"] is not None:
                answer[record.key] = {name: v for name, v in values.items() if v is not None}
        stores: dict[str, list[DeviceRecord]] = {}
        for device in self.devices.get("ESD1", []):
            unit = device.refs.get("gen")
            if isinstance(unit, str) and device.in_service:
                stores.setdefault(unit, []).append(device)
        names = dict(zip(_STORAGE, ("En", "SOCinit", "SOCmin", "SOCmax", "EtaC", "EtaD"), strict=True))
        for unit, devices in stores.items():
            if len(devices) > 1:
                self.say(
                    "A battery of VeraGrid is one store. These units have several in the case, so "
                    "each is a generator in the file and its stores are left out",
                    unit,
                )
                continue
            given = {name: _number(devices[0].params.get(param)) for name, param in names.items()}
            answer[unit] = {name: v for name, v in given.items() if v is not None}
        return answer

    # Loads and shunts

    def add_loads(self) -> None:
        """A load from its power at 1 pu and the share of it that varies with the voltage."""
        from VeraGridEngine import Devices as dev

        for record in self.document.loads:
            p, q = record.p_mw or 0.0, record.q_mvar or 0.0
            shares = record.zip
            zp = [0.0, 0.0, 1.0] if shares is None else shares.p
            zq = [0.0, 0.0, 1.0] if shares is None else shares.q
            device = dev.Load(
                name=record.name or record.key,
                code=f"{record.bus}_{str(record.id).strip()}",
                active=record.in_service,
                P=p * zp[2], Q=q * zq[2], Ir=p * zp[1], Ii=-q * zq[1], G=p * zp[0], B=-q * zq[0],
            )
            self.grid.add_load(self.bus[record.bus], device)
            self.keys.loads[record.key] = device

    def add_shunts(self) -> None:
        from VeraGridEngine import Devices as dev

        switched = self.switched() if self.for_file else {}
        for record in self.document.shunts:
            values: dict[str, Any] = {
                "name": record.name or record.key,
                "code": f"{record.bus}_{str(record.id).strip()}",
                "active": record.in_service,
                "G": record.g_mw or 0.0,
                "B": record.b_mvar or 0.0,
            }
            place = self.bus[record.bus]
            if record.key in switched:
                device = self.with_steps(values, switched[record.key])
                self.grid.add_controllable_shunt(place, device)
            else:
                device = dev.Shunt(**values)
                self.grid.add_shunt(place, device)
            self.keys.shunts[record.key] = device

    def switched(self) -> dict[str, dict[str, Any]]:
        """The steps and the target of each switched shunt, in MW and MVAr at 1 pu."""
        answer: dict[str, dict[str, Any]] = {}
        for record in self.document.shunts:
            held = self.kept("shunts", record.key)
            if isinstance(held.get("b_steps"), list) and isinstance(held.get("g_steps"), list):
                answer[record.key] = {"b": held["b_steps"], "g": held["g_steps"], "v": held.get("Vset")}
        numbers = {bus.key: bus.number for bus in self.document.buses}
        for device in self.devices.get("ShuntSw", []):
            given: dict[str, Any] = {name: device.params.get(name) for name in ("bs", "gs", "ns")}
            number = numbers.get(str(device.refs.get("bus")))
            if number is None or not all(isinstance(value, list) for value in given.values()):
                continue
            own = on_unit_base(
                _number(device.params.get("Sn")), _number(device.params.get("Vn")), self.base,
                self.nominal(number),
            )
            blocks: dict[str, list[float]] = {"b": [], "g": []}
            for b, g, count in zip(given["bs"], given["gs"], given["ns"], strict=False):
                blocks["b"] += [float(b) * self.base / own] * int(count)
                blocks["g"] += [float(g) * self.base / own] * int(count)
            if blocks["b"]:
                answer[device.key] = {**blocks, "v": _number(device.params.get("vref"))}
        kinds = [device for kind in ("ShuntSw", "ShuntTD") for device in self.devices.get(kind, [])]
        if fixed := [device.key for device in kinds if device.key not in answer]:
            self.say("These switched shunts have no steps that a file can hold and are fixed", *fixed)
        return answer

    def with_steps(self, values: dict[str, Any], steps: dict[str, Any]) -> Any:
        """A shunt with steps, locked at what the case has in now.

        Left to switch, it would move in VeraGrid's first power flow and the file would not
        solve as the case does.
        """
        import numpy as np
        from VeraGridEngine import Devices as dev
        from VeraGridEngine.enumerations import ShuntControlMode

        device = dev.ControllableShunt(
            **values, control_mode=ShuntControlMode.Locked, number_of_steps=len(steps["b"]), step=0
        )
        device.b_steps = np.array(steps["b"], dtype=float)
        device.g_steps = np.array(steps["g"], dtype=float)
        device.G, device.B = values["G"], values["B"]
        if (volts := _number(steps.get("v"))) is not None:
            device.Vset = volts
        self.say(
            "These switched shunts are locked at what the case has in now. Their steps and the "
            "voltage they aim at are in the file for whoever lets them switch",
            values["name"],
        )
        return device

    # The file alone

    def add_profiles(self) -> None:
        """The load profiles of the case, on the one time axis a VeraGrid grid has."""
        import numpy as np
        import pandas as pd  # type: ignore[import-untyped]

        series = self.document.series
        if series is None or not series.load:
            return
        steps = {profile.resolution_s for profile in series.load}
        if len(steps) > 1:
            self.say(
                "The load profiles of the case have different steps, and a VeraGrid grid has one "
                "time axis, so they are left out"
            )
            return
        resolution = steps.pop()
        count = max(len(profile.factors) for profile in series.load)
        start = pd.Timestamp(series.start or _SERIES_START)
        self.grid.format_profiles(
            pd.DatetimeIndex([start + pd.Timedelta(seconds=resolution * i) for i in range(count)])
        )
        # The last factor of a shorter profile holds to the end.
        factors = {
            profile.applies_to: np.pad(
                np.array(profile.factors), (0, count - len(profile.factors)), mode="edge"
            )
            for profile in series.load
        }
        for key, load in self.keys.loads.items():
            factor = factors.get(key, factors.get("*"))
            if factor is None:
                continue
            for name in ("P", "Q", "Ir", "Ii", "G", "B"):
                setattr(load, f"{name}_prof", float(getattr(load, name)) * factor)

    def say_what_the_file_lacks(self) -> None:
        """What the case holds and no device of VeraGrid has a place for."""
        document = self.document
        open_ended = [
            unit.key for unit in document.generators
            if None in (unit.q_min_mvar, unit.q_max_mvar) or unit.op is None or unit.op.p_max_mw is None
        ]
        if open_ended:
            self.say(
                "VeraGrid writes 9999 MW or MVAr for a limit that is not given. These units lack a "
                "reactive limit or a largest power",
                *open_ended,
            )
        least = [
            unit.key for unit in document.generators if unit.op is None or unit.op.p_min_mw is None
        ]
        if least:
            self.say(NO_LEAST_POWER, *least)
        loose = [bus.key for bus in document.buses if None in (bus.v_min_pu, bus.v_max_pu)]
        if loose:
            self.say(
                "These buses lack a voltage limit, and the file has 0 or 9999 pu for it, which "
                "limits nothing",
                *loose,
            )
        unpriced = [
            unit.key for unit in document.generators if unit.op is None or unit.op.cost is None
        ]
        if unpriced:
            self.say("These units have no cost in the case. VeraGrid gives each 1 $/MWh", *unpriced)
        lacking = (
            ("an owner", [bus.key for bus in document.buses if bus.owner is not None]),
            ("the interchange slack of an area", [b.key for b in document.buses if b.area_slack]),
            (
                "the angle a unit holds",
                [unit.key for unit in document.generators if unit.angle_set_deg is not None],
            ),
            (
                "the output and the state a unit commitment starts from",
                [
                    unit.key for unit in document.generators
                    if unit.op is not None
                    and (unit.op.initial_p_mw is not None or unit.op.initial_status is not None)
                ],
            ),
            (
                "a source reactance beside the subtransient one",
                [
                    unit.key for unit in document.generators
                    if unit.x_source_pu is not None and unit.x_subtransient_pu is not None
                    and unit.x_source_pu != unit.x_subtransient_pu
                ],
            ),
        )
        for what, about in lacking:
            if about:
                self.say(f"VeraGrid has no place for {what}, so it is not in the file", *about)
        kept = {
            name
            for group in ("buses", "lines", "transformers", "generators", "loads", "shunts")
            for values in (self.ext.get(group) or {}).values()
            if isinstance(values, dict)
            for name in values
            if name not in _WRITTEN_BACK
        }
        kept |= {name for name in ("other", "not_held", "hvdc_lines", "star_transformers") if self.ext.get(name)}
        if kept:
            self.say(
                "The case was read from a VeraGrid grid and keeps values of it that no record has a "
                "field for. These are not written back to the file",
                *sorted(kept),
            )

    def say_what_a_study_lacks(self) -> None:
        """What the DC power flow of VeraGrid leaves out of the grid it is given."""
        conductance = sum(s.g_mw or 0.0 for s in self.document.shunts if s.in_service)
        if conductance:
            self.say(f"VeraGrid's DC power flow leaves out the {conductance:.4g} MW the shunts draw")


def quadratic_curve(record: GeneratorRecord) -> tuple[float, float, float] | None:
    """The cost of a unit as VeraGrid has it, in $/MW2h, $/MWh and $/h, or None where it is a
    curve VeraGrid cannot hold. Zeros before the highest degree say nothing."""
    cost = record.op.cost if record.op is not None else None
    if cost is None or cost.kind != "polynomial":
        return None
    coefficients = [0.0, 0.0, 0.0, *(cost.coefficients or [])]
    if any(coefficients[:-3]):
        return None
    second, first, constant = coefficients[-3:]
    return second, first, constant


def restore_choice(device: Any, name: str, value: Any) -> None:
    """Set an option of a device from the word a VeraGrid file has for it."""
    if value is None:
        return
    kind = type(getattr(device, name))
    for choice in kind:
        if str(choice.value) == str(value):
            setattr(device, name, choice)
            return


__all__ = ["NO_FREQUENCY", "NO_LEAST_POWER", "NO_LIMIT", "GridBuilder", "named", "quadratic_curve"]
