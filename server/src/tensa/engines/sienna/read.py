"""Read a system of PowerSystems into the neutral case document.

``document_from_system`` is the way back of ``julia/TensaSiennaCase.jl`` and takes any system
``to_json`` wrote, not only the ones TENSA built. It is plain Python and starts no Julia. How
each component is held:

- PowerSystems keeps a value per unit of the component's own ``base_power``, and of the system
  base for a line, a branch without a base of its own and an admittance. The document has MW,
  MVAr, degrees and, for a branch, per unit of the bases its record states.
- PowerSystems leaves the rated voltages of a transformer out of its arithmetic, so its ``r``,
  ``x`` and ratio stand on the voltages of the buses. The document refers them to the rated
  voltages: with ``s = vn_from / vn of the bus``, ``r`` and ``x`` are divided by ``s**2``, and
  ``tap`` is the ratio times ``(vn_to / vn of its bus) / s``.
- A three-winding transformer is three transformers to its star bus, each on the MVA base of its
  winding. What a branch has to earth beside equal charging at its ends is in its ``more``.
- Every component that makes or takes power at its bus is a generator, whatever its type.
- A dynamic model is the kind of the catalogue whose map names the types PowerSystems has for
  it (``sienna`` of a kind in ``language/catalogue.json``), with the parameters by their names.

``ext["tensa"]`` of a component is what the builder kept: ``left`` has the fields PowerSystems
has no place for, and ``held`` those it had to give another value, each with the document's own
value and the one the component got. The own value comes back only while the component still has
the one it got, so a change made in Sienna is read as it is.

What the document has no field for is in ``ext["sienna"]``: ``elements`` has, for a key, the type
of the component and its other fields, and ``components`` the ones that are no element of the
document at all.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from tensa.engines.case_doc import (
    CaseDocument,
    CaseDocumentError,
    CaseSource,
    LineRecord,
    validate_case_document,
)
from tensa.engines.keys import (
    branch_key,
    bus_key,
    generator_key,
    load_key,
    shunt_key,
    unit_model_key,
)
from tensa.engines.language import kinds, kinds_in, references
from tensa.engines.roles import role_of_model
from tensa.engines.to_earth import TO_EARTH, alike, line_scale

Row = dict[str, Any]

#: What PowerSystems puts for a limit there is not, per unit; the builder's own is half of it.
_NO_RATING_PU: Final = 5e5
_NO_ANGLE_DEG: Final = 360.0

#: Fields that say how a component is stored or how the last run went, and nothing of the case.
_BOOKKEEPING: Final = frozenset(
    {"__metadata__", "internal", "ext", "name", "available", "dynamic_injector", "bus", "arc"}
    | {"active_power_flow", "reactive_power_flow", "states", "n_states", "states_types"}
    | {"base_power", "P_ref", "Q_ref", "V_ref", "ω_ref", "saturation_coeffs", "eq_p"}
    | {"γ_d1", "γ_q1", "γ_d2", "γ_q2", "γ_qd"}
)

#: Values PowerSystems gives a field nobody set.
_USUAL: Final[Mapping[str, tuple[Any, ...]]] = {
    "services": ([],),
    "conformity": ("UNDEFINED",),
    "time_at_status": (10000.0,),
    "must_run": (False,),
    "fuel": ("OTHER",),
    "prime_mover_type": ("OT",),
    "power_factor": (1.0,),
    "control_objective": ("UNDEFINED",),
    "winding_group_number": ("UNDEFINED",),
    "tap_limits": ({"min": 0.9, "max": 1.1},),
    "number_of_tap_positions": (33,),
    "regulated_bus_number": (0,),
    "voltage_setpoint": (1.0,),
    "phase_angle_limits": ({"min": -3.1416, "max": 3.1416}, {"min": -math.pi, "max": math.pi}),
    "discrete_branch_type": ("OTHER",),
    "branch_status": ("CLOSED",),
    "control_mode": ("FIXED",),
}

#: Parts of a dynamic model that stand for one that is not there.
_STAND_INS: Final = frozenset(
    {"AVRFixed", "TGFixed", "PSSFixed", "FixedFrequency", "FixedDCSource", "Nothing"}
)
_SYNCHRONOUS: Final = ("machine", "shaft", "avr", "prime_mover", "pss")
_LINES: Final = frozenset(
    {"Line", "MonitoredLine", "GenericArcImpedance", "DiscreteControlledACBranch"}
)
_TRANSFORMERS: Final = frozenset({"Transformer2W", "TapTransformer", "PhaseShiftingTransformer"})
_THREE_WINDINGS: Final = frozenset({"Transformer3W", "PhaseShiftingTransformer3W"})
_LOADS: Final = frozenset(
    {"PowerLoad", "StandardLoad", "ExponentialLoad", "InterruptiblePowerLoad", "MotorLoad"}
    | {"InterruptibleStandardLoad", "ShiftablePowerLoad"}
)
_SHUNTS: Final = frozenset({"FixedAdmittance", "SwitchedAdmittance"})
_THERMAL: Final = frozenset({"ThermalStandard", "ThermalMultiStart"})
_GENERATORS: Final = _THERMAL | frozenset(
    {"RenewableDispatch", "RenewableNonDispatch", "RenewableFix", "HydroDispatch"}
    | {"HydroTurbine", "HydroPumpTurbine", "HydroEnergyReservoir", "HydroPumpedStorage"}
    | {"EnergyReservoirStorage", "GenericBattery", "SynchronousCondenser", "Source"}
)
#: Components others point to, which have no record of their own.
_POINTED_AT: Final = frozenset({"Arc", "Area", "LoadZone"})


def _same(a: Any, b: Any) -> bool:
    """Whether two values of a file are the same but for the rounding of a change of base."""
    if isinstance(a, bool) or isinstance(b, bool) or a is None or b is None:
        return a is b or a == b
    if isinstance(a, int | float) and isinstance(b, int | float):
        return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)
    if isinstance(a, list | tuple) and isinstance(b, list | tuple):
        return len(a) == len(b) and all(map(_same, a, b))
    if isinstance(a, Mapping) and isinstance(b, Mapping):
        return a.keys() == b.keys() and all(_same(a[name], b[name]) for name in a)
    return bool(a == b)


def _tidy(value: float) -> float:
    """``value`` without the last bits a change of base leaves: 47.8 for 47.800000000000004."""
    short = float(f"{value:.12g}")
    return short if math.isclose(short, value, rel_tol=1e-15, abs_tol=0.0) else value


def _times(value: Any, factor: float) -> float | None:
    """A number on another base; None stays None."""
    return None if value is None else _tidy(float(value) * factor)


def _degrees(value: Any) -> float | None:
    return None if value is None else _tidy(math.degrees(float(value)))


def _complex(value: Any) -> complex:
    """A complex number as PowerSystems writes one, or a plain one."""
    if isinstance(value, Mapping):
        return complex(float(value.get("real", 0.0)), float(value.get("imag", 0.0)))
    return complex(float(value or 0.0))


def _bounds(value: Any, names: tuple[str, str] = ("min", "max")) -> tuple[Any, Any]:
    """The two values of a pair of limits, or of up and down."""
    return (value.get(names[0]), value.get(names[1])) if isinstance(value, Mapping) else (None, None)


def _type_of(component: Any) -> str:
    """The name of a component's type, without its module or its parameters."""
    held = component.get("__metadata__") if isinstance(component, Mapping) else None
    return str(held.get("type", "")).split("{")[0].split(".")[-1] if held else ""


def _says_nothing(value: Any) -> bool:
    """Whether a value is what a field has that is not used: nothing, zero or empty."""
    if isinstance(value, Mapping):
        return all(_says_nothing(item) for item in value.values())
    if isinstance(value, list | tuple):
        return all(_says_nothing(item) for item in value)
    return value is None or value is False or value == 0 or value == ""


def _set(record: Row, path: str, value: Any) -> None:
    *way, last = path.split(".")
    for name in way:
        if not isinstance(record.get(name), dict):
            record[name] = {}
        record = record[name]
    record[last] = value


def _get(record: Mapping[str, Any], path: str) -> Any:
    held: Any = record
    for name in path.split("."):
        held = held.get(name) if isinstance(held, Mapping) else None
    return held


class _Said:
    """What is said of the system: one sentence for each kind of thing, with what it is about."""

    def __init__(self) -> None:
        self._texts: dict[str, list[str]] = {}

    def __call__(self, about: str, text: str) -> None:
        named = self._texts.setdefault(text, [])
        if about not in named:
            named.append(about)

    def words(self) -> list[str]:
        """The sentences, in the order they first came."""
        return [
            ", ".join(named[:8]) + (f" and {len(named) - 8} more" if len(named) > 8 else "") + f": {text}"
            for text, named in self._texts.items()
        ]


@dataclass
class _Unit:
    """A generator that was read, and the component it came from."""

    record: Row
    component: Mapping[str, Any]


@dataclass
class LoadProfile:
    """One time series of a load as its file has it: values that ``scaled`` ones multiply the
    largest power of the load, and others are the power itself, per unit of the system base."""

    owner: str
    start: str
    resolution_s: float
    values: list[float]
    scaled: bool


@dataclass
class _Reader:
    data: Mapping[str, Any]
    name: str
    said: _Said = field(default_factory=_Said)
    document: Row = field(default_factory=dict)
    taken: set[str] = field(default_factory=set)
    bus_of: dict[str, Row] = field(default_factory=dict)
    units: dict[str, _Unit] = field(default_factory=dict)
    elements: dict[str, Row] = field(default_factory=dict)
    others: list[Row] = field(default_factory=list)
    load_of: dict[str, list[tuple[Row, float]]] = field(default_factory=dict)
    #: The voltage the file has for each bus, by its number.
    magnitude_of: dict[int, float | None] = field(default_factory=dict)

    def __post_init__(self) -> None:
        held = self.data.get("data")
        components = held.get("components") if isinstance(held, Mapping) else None
        if isinstance(components, Mapping):  # a list for each type, in the first versions
            components = [item for items in components.values() for item in items]
        settings = self.data.get("units_settings") or {}
        base = settings.get("base_value", self.data.get("base_power"))
        if not isinstance(components, list) or base is None:
            raise CaseDocumentError(
                f"{self.name} is not a system PowerSystems wrote: it has no components or no base power"
            )
        self.base = float(base)
        self.components: list[Mapping[str, Any]] = [
            # A line with dynamics of its own is the line it holds.
            item["branch"] if _type_of(item) == "DynamicBranch" else item
            for item in components
        ]
        for item in components:
            if _type_of(item) == "DynamicBranch":
                self.said(
                    str(item["branch"].get("name", "")),
                    "a line with differential equations in Sienna. The document has the line; "
                    "that a run solves its equations is a setting of the run",
                )
        self.by_uuid = {self._uuid(item): item for item in self.components}
        internal = self.data.get("internal") or {}
        self.kept: Mapping[str, Any] = (internal.get("ext") or {}).get("tensa") or {}

    # -- what everything reads with ------------------------------------------------------

    @staticmethod
    def _uuid(item: Mapping[str, Any]) -> str:
        held = (item.get("internal") or {}).get("uuid")
        return str(held.get("value") if isinstance(held, Mapping) else held)

    def _to(self, reference: Any) -> Mapping[str, Any] | None:
        """The component a reference leads to."""
        value = reference.get("value") if isinstance(reference, Mapping) else reference
        return self.by_uuid.get(str(value))

    def _key(self, wanted: str) -> str:
        """``wanted``, or it with a suffix where another element has it."""
        key, number = wanted, 2
        while key in self.taken:
            key, number = f"{wanted}~{number}", number + 1
        self.taken.add(key)
        return key

    def _finish(self, record: Row, component: Mapping[str, Any], read: Iterable[str]) -> Row:
        """``record`` with what TENSA kept of it, and the rest of the component in ``ext``."""
        ours = self._ours(component)
        # The parts of a value before the value: a cost is compared as its parts are held.
        held = sorted((ours.get("held") or {}).items(), key=lambda item: -item[0].count("."))
        for path, (own, stood) in held:
            found = _get(record, path)
            if isinstance(found, Mapping) and isinstance(stood, Mapping):
                found = {name: found.get(name) for name in stood}
            if _same(found, stood):
                _set(record, path, own)
        for path, value in (ours.get("left") or {}).items():
            _set(record, path, value)
        named = ours.get("name")
        if named is not None and named[1] == component.get("name"):
            record["name"] = named[0]
        self._keep(record["key"], component, read)
        return record

    @staticmethod
    def _ours(component: Mapping[str, Any]) -> Mapping[str, Any]:
        held = (component.get("ext") or {}).get("tensa")
        return held if isinstance(held, Mapping) else {}

    def _plain(self, value: Any) -> Any:
        """``value`` without what is PowerSystems' own way to store it: a component it points to
        by its name."""
        if isinstance(value, Mapping):
            if value.keys() == {"value"}:
                other = self._to(value)
                return other.get("name") if other is not None else value["value"]
            return {k: self._plain(v) for k, v in value.items() if k not in ("internal", "__metadata__")}
        if isinstance(value, list | tuple):
            return [self._plain(item) for item in value]
        return value

    def _keep(self, key: str, component: Mapping[str, Any], read: Iterable[str]) -> None:
        """Put the fields of a component nothing has read yet in ``ext``."""
        known = _BOOKKEEPING.union(read)
        rest = {
            name: self._plain(value)
            for name, value in component.items()
            if name not in known
            and value is not None
            and not any(_same(value, usual) for usual in _USUAL.get(name, ()))
        }
        ext = {
            name: self._plain(value)
            for name, value in (component.get("ext") or {}).items()
            if name not in ("tensa", "z_source", "r", "x")
        }
        if ext:
            rest["ext"] = ext
        if rest or _type_of(component) not in _OWN_TYPES:
            self.elements.setdefault(key, {}).update({"type": _type_of(component), **rest})

    # -- the network ---------------------------------------------------------------------

    def _numbers_of(self, type_name: str) -> dict[str, int]:
        """The number of each area or zone, by its uuid. One whose name is no number gets one."""
        found = [item for item in self.components if _type_of(item) == type_name]
        names = {self._uuid(item): str(item.get("name", "")).strip() for item in found}
        numbers = {uuid: int(name) for uuid, name in names.items() if re.fullmatch(r"-?\d+", name)}
        free = 1
        for uuid, name in names.items():
            if uuid in numbers:
                continue
            while free in numbers.values():
                free += 1
            numbers[uuid] = free
            what = "area" if type_name == "Area" else "zone"
            self.said(name or what, f"an {what} is known by a number here" if what == "area" else "a zone is known by a number here")
            self.elements[f"{what}:{free}"] = {"type": type_name, "name": name}
        return numbers

    def buses(self) -> list[Row]:
        areas, zones = self._numbers_of("Area"), self._numbers_of("LoadZone")
        out = []
        for item in self.components:
            if _type_of(item) not in ("ACBus", "Bus"):
                continue
            number = int(item["number"])
            name = str(item.get("name") or "").strip()
            low, high = _bounds(item.get("voltage_limits"))
            area = item.get("area") and self._uuid_in(item["area"])
            zone = item.get("load_zone") and self._uuid_in(item["load_zone"])
            kind = str(item.get("bustype") or "PQ").upper()
            record: Row = {
                "key": self._key(self._ours(item).get("key") or bus_key(number)),
                "number": number,
                "name": None if name in ("", str(number)) else name,
                "vn_kv": _times(item.get("base_voltage"), 1.0),
                "type": {"SLACK": "ref", "REF": "ref", "PV": "pv", "PQ": "pq"}.get(kind, "isolated"),
                "v_pu": _times(item.get("magnitude"), 1.0),
                "angle_deg": _degrees(item.get("angle")),
                "v_min_pu": low,
                "v_max_pu": high,
                "area": areas.get(area) if area else None,
                "zone": zones.get(zone) if zone else None,
                "in_service": item.get("available", True) is not False and kind != "ISOLATED",
            }
            self.bus_of[self._uuid(item)] = record
            self.magnitude_of[number] = record["v_pu"]
            read = ("number", "bustype", "angle", "magnitude", "voltage_limits", "base_voltage")
            out.append(self._finish(record, item, (*read, "area", "load_zone")))
        return out

    @staticmethod
    def _uuid_in(reference: Any) -> str:
        return str(reference.get("value") if isinstance(reference, Mapping) else reference)

    def _ends(self, component: Mapping[str, Any], arc: str = "arc") -> tuple[Row, Row]:
        held = self._to(component[arc])
        ends = [self.bus_of.get(self._uuid_in(held[end])) for end in ("from", "to")] if held else [None]
        if any(end is None for end in ends):
            raise CaseDocumentError(f"branch {component.get('name')!r} is on a bus the system does not have")
        return ends[0], ends[1]  # type: ignore[return-value]

    def _branch(self, item: Mapping[str, Any], ends: tuple[Row, Row], ckts: dict[Any, set[str]]) -> Row:
        """What every branch record begins with. The circuit id is the one in a name PowerSystems'
        own reader makes (``<from>-<to>-i_<circuit>``), and otherwise the next free number."""
        ours, name = self._ours(item), str(item.get("name") or "")
        pair = tuple(sorted((ends[0]["number"], ends[1]["number"])))
        used = ckts.setdefault(pair, set())
        found = re.fullmatch(r".*-i_(\S+)", name)
        ckt = str(ours.get("ckt") or (found.group(1) if found else ""))
        number = 1
        while not ckt or (ckt in used and "ckt" not in ours):
            ckt, number = ("" if str(number) in used else str(number)), number + 1
        used.add(ckt)
        return {
            "key": self._key(ours.get("key") or branch_key(ends[0]["number"], ends[1]["number"], ckt)),
            "from": ends[0]["number"],
            "to": ends[1]["number"],
            "ckt": ckt,
            "name": None if found or not name else name,
            "in_service": item.get("available", True) is not False,
        }

    def _rated(self, record: Row) -> Row:
        """``record`` without the ratings and the angles that stand for no limit."""
        for name in ("rate_a_mva", "rate_b_mva", "rate_c_mva"):
            value = record.get(name)
            if value is not None and value >= _NO_RATING_PU * self.base * (1 - 1e-9):
                record[name] = None
        for name in ("angle_min_deg", "angle_max_deg"):
            value = record.get(name)
            if value is not None and abs(value) >= _NO_ANGLE_DEG * (1 - 1e-9):
                record[name] = None
        return record

    def _to_earth(
        self,
        record: Row,
        item: Mapping[str, Any],
        found: Sequence[complex],
        ends: Sequence[complex],
        whole: float,
        apart: float,
    ) -> None:
        """What a branch has to earth, in its charging and in ``more``.

        ``found`` is what the System holds at the two ends. While that is what TENSA put there,
        the words of the document it was made of come back. Otherwise ``ends``, which is that
        behind the ratio, is written afresh: what both ends have alike as the charging, times
        ``whole`` for its base, and the rest of each end as its own, times ``apart``.
        """
        ours = self._ours(item).get("earth")
        if ours is not None and _same([[y.real, y.imag] for y in found], ours["stood"]):
            record["b_pu"] = ours["b_pu"]
            return
        shared = alike(ends[0].imag, ends[1].imag)
        if record["b_pu"] is not None:
            record["b_pu"] = _tidy(2 * shared * whole)
        more = {name: value for name, value in (record.get("more") or {}).items() if name not in TO_EARTH}
        for number, y in enumerate(ends, start=1):
            rest = 0.0 if _same(y.imag, shared) else y.imag - shared
            more |= {f"{name}{number}": _tidy(value * apart) for name, value in (("g", y.real), ("b", rest)) if value}
        if more or "more" in record:
            record["more"] = more

    def _free_id(self, kind: str, bus: int, wanted: str = "") -> str:
        """An id nothing else of ``kind`` has at ``bus``."""
        used = self._ids.setdefault((kind, bus), set())
        ident, number = wanted, 1
        while not ident or ident in used:
            ident, number = str(number), number + 1
        used.add(ident)
        return ident

    def lines(self) -> list[Row]:
        out = []
        for item in self.components:
            if _type_of(item) not in _LINES:
                continue
            ends = self._ends(item)
            record = self._branch(item, ends, self._ckts)
            half, g = item.get("b") or {}, item.get("g") or {}
            at = [complex(float(g.get(end) or 0.0), float(half.get(end) or 0.0)) for end in ("from", "to")]
            low, high = _bounds(item.get("angle_limits"))
            flow = item.get("flow_limits")
            rating = item.get("rating", item.get("max_flow"))
            if rating is None and isinstance(item.get("rate"), int | float):
                rating = item["rate"]  # its name in the first versions
            record |= {
                "r_pu": item.get("r"),
                "x_pu": item.get("x"),
                "b_pu": 0.0 if "b" in item else None,
                "rate_a_mva": _times(rating, self.base),
                "rate_b_mva": _times(item.get("rating_b"), self.base),
                "rate_c_mva": _times(item.get("rating_c"), self.base),
                "angle_min_deg": _degrees(low),
                "angle_max_deg": _degrees(high),
            }
            if item.get("branch_status") == "OPEN":
                record["in_service"] = False
            read = ["r", "x", "b", "g", "rating", "rate", "rating_b", "rating_c", "angle_limits", "max_flow"]
            if flow:
                self.said(
                    record["key"],
                    "a monitored line with a flow limit for each direction, which is in ext. The "
                    "rating of the line is its limit here",
                )
            out.append(self._rated(self._finish(record, item, read)))
            # What it has at one end alone is on the line's own base, where the case gives one.
            own = line_scale(LineRecord.model_validate(record), ends[0]["vn_kv"], self.base)
            self._to_earth(record, item, at, at, 1.0, own)
        return out

    def _group_shift(self, group: Any) -> float:
        """The phase shift a vector group stands for: 30 degrees back for each hour."""
        found = re.search(r"(\d+)$", str(group)) if group not in (None, "UNDEFINED") else None
        return -30.0 * int(found.group(1)) if found else 0.0

    def _wound(
        self, record: Row, ends: tuple[Row, Row], rated: tuple[Any, Any], ratio: float
    ) -> tuple[float, Row]:
        """The rated voltages, the ratio on them and the square its impedance is divided by."""
        steps = [
            float(own) / bus["vn_kv"] if own and bus["vn_kv"] else 1.0
            for own, bus in zip(rated, ends, strict=True)
        ]
        record |= {
            "vn_from_kv": rated[0],
            "vn_to_kv": rated[1],
            "tap": _tidy(ratio * steps[1] / steps[0]),
        }
        return steps[0] ** 2, record

    def transformers(self, charging: Mapping[str, Mapping[str, Any]]) -> list[Row]:
        """``charging`` has the admittance the builder put at the second bus, by the branch."""
        out = []
        for item in self.components:
            if _type_of(item) not in _TRANSFORMERS:
                continue
            ends = self._ends(item)
            record = self._branch(item, ends, self._ckts)
            base = float(item.get("base_power") or self.base)
            ratio = float(item.get("tap") or 1.0)
            rated = (item.get("base_voltage_primary"), item.get("base_voltage_secondary"))
            square, record = self._wound(record, ends, rated, ratio)
            shift = _degrees(item["α"]) if item.get("α") is not None else None
            if shift is None:
                shift = self._group_shift(item.get("winding_group_number"))
            at_from = _complex(item.get("primary_shunt"))
            other = charging.get(str(item.get("name")))
            at_to = _complex(other["Y"]) * self.base / base if other is not None else 0j
            rating = item.get("rating", item.get("rate"))
            record |= {
                "r_pu": _times(item.get("r"), 1 / square),
                "x_pu": _times(item.get("x"), 1 / square),
                "b_pu": 0.0,
                "rate_mva": base,
                "shift_deg": shift,
                "rate_a_mva": _times(rating, base),
                "rate_b_mva": _times(item.get("rating_b"), base),
                "rate_c_mva": _times(item.get("rating_c"), base),
            }
            read = ("r", "x", "tap", "α", "primary_shunt", "rating", "rate", "rating_b", "rating_c")
            voltages = ("base_voltage_primary", "base_voltage_secondary", "winding_group_number")
            out.append(self._rated(self._finish(record, item, (*read, *voltages))))
            # The first end behind the ratio, both on the rated voltage of the first winding.
            behind = (at_from * ratio**2, at_to)
            found = (at_from, at_to * base / self.base)
            self._to_earth(record, item, found, behind, square, square)
        return out + self._three_windings()

    def _three_windings(self) -> list[Row]:
        out = []
        for item in self.components:
            if _type_of(item) not in _THREE_WINDINGS:
                continue
            bases = {"primary": "12", "secondary": "23", "tertiary": "13"}
            keys = []
            for side, pair in bases.items():
                ends = self._ends(item, f"{side}_star_arc")
                record = self._branch({"name": ""}, ends, self._ckts)
                base = float(item.get(f"base_power_{pair}") or self.base)
                rated = (item.get(f"base_voltage_{side}"), ends[1]["vn_kv"])
                ratio = float(item.get(f"{side}_turns_ratio") or 1.0)
                square, record = self._wound(record, ends, rated, ratio)
                shift = _degrees(item.get(f"α_{side}"))
                if shift is None:
                    shift = self._group_shift(item.get(f"{side}_group_number"))
                on = item.get("available", True) and item.get(f"available_{side}", True)
                record |= {
                    "name": f"{item.get('name')} {side}",
                    "r_pu": _times(item.get(f"r_{side}"), 1 / square),
                    "x_pu": _times(item.get(f"x_{side}"), 1 / square),
                    "b_pu": 0.0,
                    "rate_mva": base,
                    "shift_deg": shift,
                    # Zero is PowerSystems' value for a winding without a rating.
                    "rate_a_mva": _times(item.get(f"rating_{side}") or item.get("rating"), base),
                    "in_service": on is not False,
                }
                out.append(self._rated(record))
                keys.append(record["key"])
                if side == "primary":
                    y = complex(float(item.get("g") or 0.0), float(item.get("b") or 0.0)) * ratio**2
                    self._to_earth(record, {}, (y, 0j), (y, 0j), square, square)
            self.said(
                ", ".join(keys),
                f"the three windings of the transformer {item.get('name')}, each to its star bus",
            )
            read = {f"{name}_{side}" for name in ("r", "x", "α", "available", "rating") for side in bases}
            read |= {f"{side}_{name}" for name in ("star_arc", "turns_ratio", "group_number") for side in bases}
            read |= {f"base_power_{pair}" for pair in bases.values()} | {"g", "b", "star_bus", "rating"}
            read |= {f"{name}_power_flow_{side}" for name in ("active", "reactive") for side in bases}
            self._keep(keys[0], item, read | {f"base_voltage_{side}" for side in bases})
        return out

    # -- what is on a bus ----------------------------------------------------------------

    def _on(self, item: Mapping[str, Any]) -> Row:
        bus = self.bus_of.get(self._uuid_in(item.get("bus")))
        if bus is None:
            raise CaseDocumentError(f"{item.get('name')!r} is on a bus the system does not have")
        return bus

    def _ident(self, kind: str, item: Mapping[str, Any], bus: int, pattern: str) -> tuple[str, str | None]:
        """The id of a component on its bus and its name. A name PowerSystems' own reader makes
        of the bus and the id holds nothing more, so it is not a name."""
        ours, name = self._ours(item), str(item.get("name") or "").strip()
        found = re.fullmatch(pattern.format(bus=re.escape(str(bus))), name)
        wanted = str(ours.get("id") or (found.group(1) if found and found.group(1) else ""))
        return self._free_id(kind, bus, wanted), None if found or not name else name

    def loads(self) -> list[Row]:
        out = []
        for item in self.components:
            if _type_of(item) in _LOADS:
                out += self._load(item, _type_of(item))
        return out

    def _load(self, item: Mapping[str, Any], type_name: str) -> list[Row]:
        bus = self._on(item)["number"]
        ident, name = self._ident("load", item, bus, r"load{bus}(\S*)")
        base = float(item.get("base_power") or self.base)
        key = self._key(self._ours(item).get("key") or load_key(bus, ident))
        read = {"active_power", "reactive_power", "α", "β"}
        ways = ("impedance", "current", "constant")
        read |= {f"{way}_{what}_power" for way in ways for what in ("active", "reactive")}
        parts: dict[str, list[float]] = {}
        for axis, what, exponent in (("p", "active", "α"), ("q", "reactive", "β")):
            whole = float(item.get(f"{what}_power") or 0.0)
            if "StandardLoad" in type_name:
                parts[axis] = [float(item.get(f"{way}_{what}_power") or 0.0) for way in ways]
            else:
                power = float(item.get(exponent) or 0.0) if type_name == "ExponentialLoad" else 0.0
                parts[axis] = [whole * (power == 2), whole * (power == 1), whole * (power not in (1, 2))]
                if power not in (0, 1, 2):
                    self.said(
                        key,
                        "its power goes with a power of the voltage that is not 0, 1 or 2, which the "
                        "document does not have. It is a constant power here, and the exponents are in ext",
                    )
                    read -= {"α", "β"}
        largest = 0.0
        for names in (("max_active_power", "active_power"), *((f"max_{w}_active_power", f"{w}_active_power") for w in ways)):
            most = item.get(names[0])
            largest += float(most if most is not None else item.get(names[1]) or 0.0) * base / self.base
        for what in ("active", "reactive"):
            for way in ("", *(f"{way}_" for way in ways)):
                # The largest power is only worth a word where it is not the power itself.
                if _same(float(item.get(f"max_{way}{what}_power") or 0.0), float(item.get(f"{way}{what}_power") or 0.0)):
                    read.add(f"max_{way}{what}_power")
        record = self._load_record(item, bus, ident, key, name, parts, base)
        if record is not None:
            self.load_of[self._uuid(item)] = [(record, largest)]
            constant = not any((*record["zip"]["p"][:2], *record["zip"]["q"][:2]))
            if constant and type_name != "ExponentialLoad" and not self._ours(item):
                # What PowerSystems has where nobody said how the load follows the voltage. A load
                # of TENSA's says in its ext whether the case did.
                record["zip"] = None
            return [self._finish(record, item, read)]
        # Parts that add up to nothing have no fractions of a power.
        self.said(key, "the parts of the load cancel out at 1 pu, so each is a load of its own")
        out: list[Row] = []
        for place, way in enumerate(ways):
            only = {axis: [v * (n == place) for n, v in enumerate(values)] for axis, values in parts.items()}
            if any(any(values) for values in only.values()):
                own = ident if not out else self._free_id("load", bus)
                own_key = key if not out else self._key(load_key(bus, own))
                part = self._load_record(item, bus, own, own_key, f"{name or key} {way}", only, base)
                if part is not None:
                    out.append(part)
        self._keep(key, item, read)
        return out

    @staticmethod
    def _load_record(
        item: Mapping[str, Any], bus: int, ident: str, key: str, name: str | None,
        parts: Mapping[str, list[float]], base: float,
    ) -> Row | None:  # fmt: skip
        """The record of a load from its parts per unit of ``base``, or None where they cancel."""
        fractions, total = {}, {}
        for axis, values in parts.items():
            total[axis] = sum(values)
            size = max(map(abs, values))
            if size == 0:
                fractions[axis] = [0.0, 0.0, 1.0]
            elif abs(total[axis]) < 1e-9 * size:
                return None
            else:
                fractions[axis] = [_tidy(value / total[axis]) for value in values]
        return {
            "key": key,
            "bus": bus,
            "id": ident,
            "name": name,
            "p_mw": _tidy(total["p"] * base),
            "q_mvar": _tidy(total["q"] * base),
            "zip": fractions,
            "in_service": item.get("available", True) is not False,
        }

    def shunts(self, charging: Iterable[Mapping[str, Any]]) -> list[Row]:
        out = []
        passed = {self._uuid(item) for item in charging}
        # The fixed part of a switched shunt the case has as a device.
        passed |= {self._uuid(item) for item in self.components if self._ours(item).get("stands_for")}
        for item in self.components:
            if _type_of(item) not in _SHUNTS or self._uuid(item) in passed:
                continue
            bus = self._on(item)["number"]
            ident, name = self._ident("shunt", item, bus, r"{bus}(?:-(\S+))?")
            key = self._key(self._ours(item).get("key") or shunt_key(bus, ident))
            y = _complex(item.get("Y"))
            if _type_of(item) == "SwitchedAdmittance":
                steps = zip(item.get("initial_status") or [], item.get("Y_increase") or [], strict=False)
                y += sum((count * _complex(step) for count, step in steps), 0j)
                self.said(key, "a switched shunt, held here at the steps it has on. The steps are in ext")
            record = {
                "key": key,
                "bus": bus,
                "id": ident,
                "name": name,
                "g_mw": _tidy(y.real * self.base),
                "b_mvar": _tidy(y.imag * self.base),
                "in_service": item.get("available", True) is not False,
            }
            read = ("Y",) if _type_of(item) == "FixedAdmittance" else ()
            out.append(self._finish(record, item, read))
        return out

    # -- generators ----------------------------------------------------------------------

    def generators(self) -> list[Row]:
        out = []
        for item in self.components:
            if _type_of(item) in _GENERATORS:
                out.append(self._generator(item, _type_of(item)))
        return out

    def _generator(self, item: Mapping[str, Any], type_name: str) -> Row:
        at = self._on(item)
        bus = at["number"]
        ident, name = self._ident("generator", item, bus, r"generator-{bus}-(\S+)")
        base = float(item.get("base_power") or self.base)
        key = self._key(self._ours(item).get("key") or generator_key(bus, ident))
        read = {"active_power", "reactive_power", "active_power_limits", "reactive_power_limits"}
        read |= {"rating", "ramp_limits", "time_limits", "operation_cost", "status"}
        low, high = _bounds(item.get("active_power_limits"))
        p = item.get("active_power")
        if type_name not in _THERMAL:
            low, high, p = self._other_power(item, type_name, key, low, high, p, read)
        q_low, q_high = _bounds(item.get("reactive_power_limits"))
        up, down = _bounds(item.get("ramp_limits"), ("up", "down"))
        on, off = _bounds(item.get("time_limits"), ("up", "down"))
        status = item.get("status")
        op: Row = {
            "p_min_mw": _times(low, base),
            "p_max_mw": _times(high, base),
            "ramp_up_mw_per_min": _times(up, base),
            "ramp_down_mw_per_min": _times(down, base),
            "min_up_h": on,
            "min_down_h": off,
            "cost": self._cost(item.get("operation_cost"), key, base),
            "initial_status": None if status is None else "on" if status else "off",
        }
        ext: Mapping[str, Any] = item.get("ext") or {}
        apart = ext.get("z_source")
        source: Mapping[str, Any] = apart if isinstance(apart, Mapping) else ext
        impedance = {n: source.get(n) for n in ("r", "x")} if not self._ours(item) else {}
        if type_name == "Source":
            impedance = {"r": item.get("R_th"), "x": item.get("X_th")}
            read |= {"R_th", "X_th"}
        holds = at["type"] in ("pv", "ref") and not self._ours(item).get("gives_q")
        record: Row = {
            "key": key,
            "bus": bus,
            "id": ident,
            "name": name,
            "p_mw": _times(p or 0.0, base),
            "q_mvar": _times(item.get("reactive_power"), base),
            "v_set_pu": self.magnitude_of[at["number"]] if holds else None,
            "q_min_mvar": _times(q_low, base),
            "q_max_mvar": _times(q_high, base),
            "mbase_mva": base,
            "r_source_pu": _number(impedance.get("r")),
            "x_source_pu": _number(impedance.get("x")),
            "op": op,
            "in_service": item.get("available", True) is not False,
        }
        if type_name == "Source":
            record["v_set_pu"] = _number(item.get("internal_voltage")) if not holds else record["v_set_pu"]
        stood = self._ours(item).get("rating")
        limits = max(abs(low or 0.0), abs(high or 0.0)), max(abs(q_low or 0.0), abs(q_high or 0.0))
        rating = item.get("rating")
        # What the limits give, or one TENSA filled in, says nothing of its own.
        if rating is not None and not _same(rating, stood) and not _same(rating, math.hypot(*limits)):
            read.discard("rating")
        self._finish(record, item, read)
        if isinstance(record["op"], dict) and record["op"] and all(v is None for v in record["op"].values()):
            record["op"] = None
        self.units[key] = _Unit(record, item)
        return record

    def _other_power(
        self, item: Mapping[str, Any], type_name: str, key: str, low: Any, high: Any, p: Any, read: set[str]
    ) -> tuple[Any, Any, Any]:  # fmt: skip
        """The limits and the output of a unit that is no thermal one, per unit of its base."""
        self.said(key, f"a {type_name} in Sienna. It is a generator here, and what else it has is in ext")
        if type_name == "SynchronousCondenser":
            losses = item.get("active_power_losses")
            read.add("active_power_losses")
            return 0.0, 0.0, -float(losses or 0.0)
        if type_name == "HydroPumpTurbine":
            pumped = _bounds(item.get("active_power_limits_pump"))[1]
            p = float(p or 0.0) - float(item.get("active_power_pump") or 0.0)
            return (-float(pumped) if pumped else low), high, p
        out, into = item.get("output_active_power_limits"), item.get("input_active_power_limits")
        if out or into:
            return -float(_bounds(into)[1] or 0.0), _bounds(out)[1], p
        if high is None and type_name.startswith("Renewable"):
            # What it can make is its rating and its power factor.
            factor = item.get("power_factor")
            most = float(item.get("rating") or 0.0) * float(1.0 if factor is None else factor)
            return (most if type_name != "RenewableDispatch" else 0.0) if most else None, most or None, p
        return low, high, p

    def _cost(self, held: Any, key: str, base: float) -> Row | None:
        """The cost of a unit in $/h over MW, or None for one the document cannot hold."""
        if not isinstance(held, Mapping):
            return None
        variable = held.get("variable")
        if not isinstance(variable, Mapping):
            self.elements.setdefault(key, {})["operation_cost"] = self._plain(held)
            self.said(key, f"its cost is a {_type_of(held) or 'cost'}, which the document has no field for. It is in ext")
            return None
        curve = self._curve(variable, key, base)
        if curve is None:
            self.elements.setdefault(key, {})["operation_cost"] = self._plain(held)
            return None
        fixed = float(held.get("fixed") or 0.0)
        if "coefficients" in curve:
            curve["coefficients"][-1] = _tidy(curve["coefficients"][-1] + fixed)
        elif fixed:
            curve["points"] = [[p, _tidy(c + fixed)] for p, c in curve["points"]]
        for name, own in (("startup_usd", "start_up"), ("shutdown_usd", "shut_down")):
            value = held.get(own)
            if isinstance(value, Mapping | list):
                stages = [float(v) for v in (value.values() if isinstance(value, Mapping) else value) if isinstance(v, int | float)]
                value = max(stages, default=None)
                self.said(key, "it starts at a cost that depends on how long it was off. The largest is held here")
                self.elements.setdefault(key, {})[own] = self._plain(held[own])
            curve[name] = _number(value)
        extra = {n: self._plain(v) for n, v in held.items() if n not in ("variable", "fixed", "start_up", "shut_down", "__metadata__")}
        if any(not _says_nothing(v) for v in _numbers(extra)):
            self.elements.setdefault(key, {})["operation_cost"] = extra
            self.said(key, "its cost has parts the document has no field for, which are in ext")
        return curve

    def _curve(self, variable: Mapping[str, Any], key: str, base: float) -> Row | None:
        """A cost or fuel curve of PowerSystems as coefficients or points in MW and $/h.

        The curve says the unit of its power: MW, or per unit of the system or of the machine.
        A curve of the slope is summed up from its first value, and one of the average cost is
        multiplied by the power, as InfrastructureSystems does it."""
        per = {"NATURAL_UNITS": 1.0, "SYSTEM_BASE": self.base, "DEVICE_BASE": base}
        unit = per.get(str(variable.get("power_units", "NATURAL_UNITS")).split(".")[-1])
        curve = variable.get("value_curve")
        function = curve.get("function_data") if isinstance(curve, Mapping) else None
        price: Any = 1.0
        if _type_of(variable) == "FuelCurve":
            price = variable.get("fuel_cost")
        if unit is None or not isinstance(function, Mapping) or not isinstance(price, int | float):
            self.said(key, "its cost cannot be read, because it is in time or in a form TENSA does not know. It is in ext")
            return None
        assert isinstance(curve, Mapping)
        shape = _type_of(curve)
        first = float(curve.get("initial_input") or 0.0)
        a, b, c = (float(function.get(f"{n}_term") or 0.0) for n in ("quadratic", "proportional", "constant"))
        found: Row
        if "x_coords" in function:
            xs, ys = [float(x) for x in function["x_coords"]], [float(y) for y in function["y_coords"]]
            costs = [first]
            for n, y in enumerate(ys):
                costs.append(costs[-1] + y * (xs[n + 1] - xs[n]) if shape.startswith("Incremental") else y * xs[n + 1])
            found = {"kind": "piecewise", "points": [list(point) for point in zip(xs, costs, strict=True)]}
        elif "points" in function:
            found = {"kind": "piecewise", "points": [list(_point(point)) for point in function["points"]]}
        elif shape.startswith("Incremental"):
            found = {"kind": "polynomial", "coefficients": [b / 2, c, first]}
        elif shape.startswith("Average"):
            found = {"kind": "polynomial", "coefficients": [b, c, first]}
        else:
            found = {"kind": "polynomial", "coefficients": [a, b, c]}
        added = ((variable.get("vom_cost") or {}).get("function_data") or {}).get("proportional_term")
        slope = float(added or 0.0)
        if found["kind"] == "piecewise":
            found["points"] = [[_tidy(p * unit), _tidy(price * cost + slope * p)] for p, cost in found["points"]]
        else:
            a, b, c = found["coefficients"]
            found["coefficients"] = [_tidy(price * a / unit**2), _tidy((price * b + slope) / unit), _tidy(price * c)]
        return found

    # -- dynamic models ------------------------------------------------------------------

    def devices(self) -> list[Row]:
        out: list[Row] = []
        for key, unit in self.units.items():
            source = self._ours(unit.component).get("source")
            reference = unit.component.get("dynamic_injector")
            injector = self._to(reference) if reference is not None else None
            listed = None
            if injector is not None:
                parts = _parts_of(injector)
                listed = self._ours(injector).get("devices")
            elif source is not None:
                parts = _source_parts(source["r"], source["x"], source["d"])
                listed = source["devices"]
            elif _type_of(unit.component) == "Source":
                parts = _source_parts(unit.component.get("R_th"), unit.component.get("X_th"), 0.0)
            else:
                continue
            found = self._listed(unit, parts, listed) if listed else self._matched(key, unit, parts)
            out += found
            if injector is not None:
                held = self._ours(injector) or not found
                extra = None if held else {n: v for n, v in (injector.get("ext") or {}).items() if v}
                if extra:
                    self.elements.setdefault(key, {}).setdefault("dynamics", {})["ext"] = self._plain(extra)
        return out + [dict(device) for device in self.kept.get("devices") or []]

    def _listed(self, unit: _Unit, parts: Mapping[str, Row], listed: Iterable[Mapping[str, Any]]) -> list[Row]:
        """The devices TENSA made a dynamic model of, with the parameters it has now."""
        out: list[Row] = []
        taken: set[str] = set()
        for held in listed:
            kind = held["kind"]
            entry = _map_of(kind)
            own = {part: item for part, item in entry.items() if "type" in item}
            if any(part not in parts or _type_of(parts[part]) != item["type"] for part, item in own.items()):
                self.said(held["key"], f"the {kind} was replaced by another model in Sienna")
                continue
            taken.update(own)
            params, refs = self._params(kind, own, parts, unit)
            kept = dict(held.get("held") or {})
            left = dict(held.get("left") or {})
            bases = held.get("bases") or {}
            factors = bases.get("factors") or {}
            if factors and not _same(unit.record["mbase_mva"], bases["mbase_mva"]):
                # The unit has another rating now, and every value is per unit of that.
                for name in (*factors, "Sn", "Vn", "Tn"):
                    kept.pop(name, None)
                    left.pop(name, None)
                factors = {}
            for name, factor in factors.items():
                if name in params and not (name in kept and _same(params[name], kept[name][1])):
                    params[name] = _times(params[name], 1 / factor)
            for name, (given, stood) in kept.items():
                if _same(params.get(name), stood):
                    params[name] = given
            params |= left
            on = held.get("in_service")
            out.append(
                {
                    "key": self._key(held["key"]),
                    "kind": kind,
                    "name": held.get("name"),
                    "refs": {**(held.get("refs") or {}), **refs},
                    "params": {name: value for name, value in params.items() if value is not None},
                    "in_service": unit.record["in_service"] if on is None else on,
                }
            )
        rest = {part: item for part, item in parts.items() if part not in taken}
        self._unmatched(unit.record["key"], rest)
        return out

    def _params(
        self, kind: str, own: Mapping[str, Any], parts: Mapping[str, Row], unit: _Unit
    ) -> tuple[Row, dict[str, str]]:
        """The parameters and the references of a kind, read off the parts it is made of."""
        params: Row = {}
        refs: dict[str, str] = {}
        ends: dict[str, dict[str, Any]] = {}
        for part, item in own.items():
            for name, spec in item["fields"].items():
                value = parts[part].get(name)
                values = _flat(value) if isinstance(spec, list) else [value]
                for one, number in zip(spec if isinstance(spec, list) else [spec], values, strict=True):
                    if isinstance(one, str):
                        params[one] = number
                    elif "param" in one:
                        params[one["param"]] = _times(number, 1 / one.get("times", 1.0))
                    elif "bus" in one:
                        found = self._bus_key(number)
                        if found:
                            refs[one["bus"]] = found
                    elif "branch" in one:
                        ends.setdefault(one["branch"], {})[one["end"]] = number
                    elif "unit" in one and unit.record.get(one["unit"]) is None:
                        unit.record[one["unit"]] = number
        for ref, end in ends.items():
            found = self._branch_between(end)
            if found:
                refs[ref] = found
        # Two parameters PowerSystems has one field for.
        for name, twin in (_map_of(kind).get("same") or {}).items():
            params[name] = params.get(twin)
        entry = kinds()[kind]["params"]
        if "Sn" in entry:
            params["Sn"] = unit.record["mbase_mva"]
        return params, refs

    def _bus_key(self, number: Any) -> str | None:
        return next((bus["key"] for bus in self.bus_of.values() if number and bus["number"] == number), None)

    def _branch_between(self, ends: Mapping[str, Any]) -> str | None:
        wanted = {ends.get("from"), ends.get("to")}
        for record in (*self.document["lines"], *self.document["transformers"]):
            if {record["from"], record["to"]} == wanted and record["ckt"] == str(ends.get("circuit")).strip():
                return str(record["key"])
        return None

    def _matched(self, key: str, unit: _Unit, parts: Mapping[str, Row]) -> list[Row]:
        """The devices of a dynamic model TENSA did not make, by the types of its parts.

        Of the kinds that share a type (a governor with a deadband and the one without) the one
        that leaves the least unsaid is taken, and of those the one more engines have.
        """
        possible: list[tuple[int, int, str]] = []
        for kind, entry in kinds().items():
            own = {part: item for part, item in _map_of(kind).items() if "type" in item}
            if not own or "sienna" not in entry["engines"]:
                continue
            if all(part in parts and _type_of(parts[part]) == item["type"] for part, item in own.items()):
                unsaid = sum(len(_unsaid(parts[part], item["fields"])) for part, item in own.items())
                possible.append((unsaid, -len(entry["engines"]), kind))
        chosen: list[str] = []
        covered: dict[str, set[str]] = {}
        for _, _, kind in sorted(possible):
            fields = {part: set(item["fields"]) for part, item in _map_of(kind).items() if "type" in item}
            if not any(fields[part] & covered.get(part, set()) for part in fields):
                chosen.append(kind)
                for part, names in fields.items():
                    covered.setdefault(part, set()).update(names)
        # One whose exciter or machine is of a type TENSA does not have acts on nothing here.
        settled = False
        while not settled:
            groups = {str(kinds()[kind]["group"]) for kind in chosen}
            lost = [k for k in chosen if any(t not in groups for t in _needs(k))]
            chosen = [k for k in chosen if k not in lost]
            settled = not lost
        by_group = {str(kinds()[kind]["group"]): kind for kind in chosen}
        keys = {
            kind: self._key(unit_model_key(key, role_of_model(kind), kind if role_of_model(kind) in ("renewable", "other") else None))
            for kind in chosen
        }
        out = []
        held: dict[str, Row] = {}
        for kind in chosen:
            own = {part: item for part, item in _map_of(kind).items() if "type" in item}
            params, refs = self._params(kind, own, parts, unit)
            off = _map_of(kind).get("off")
            if off and all(not params.get(name) for name in off["params"]):
                params |= dict(zip(off["params"], off["values"], strict=True))
            for name, item in references(kind).items():
                target = str(item.get("to"))
                if name in refs or not item.get("required"):
                    continue
                if target in ("Bus", "ACNode", "ACTopology"):
                    refs[name] = str(self._bus_key(unit.record["bus"]))
                elif target == "StaticGen":
                    refs[name] = key
                else:
                    refs[name] = keys[by_group[target]]
            for part, item in own.items():
                held.setdefault(part, {}).update(item["fields"])
            out.append(
                {
                    "key": keys[kind],
                    "kind": kind,
                    "refs": refs,
                    "params": {name: value for name, value in params.items() if value is not None},
                    "in_service": unit.record["in_service"],
                }
            )
        if _type_of(unit.component) == "Source" and out:
            self.said(key, "a voltage source behind its impedance. It is a classical machine without inertia here")
        rest = {part: item for part, item in parts.items() if part not in held}
        for part, fields in held.items():
            unread = _unsaid(parts[part], fields)
            if unread:
                self.elements.setdefault(key, {}).setdefault("dynamics", {})[part] = self._plain(unread)
                self.said(key, f"{', '.join(unread)} of its {_type_of(parts[part])} has no parameter in TENSA. It is in ext")
        self._unmatched(key, rest)
        return out

    def _unmatched(self, key: str, parts: Mapping[str, Row]) -> None:
        """Keep the parts of a dynamic model that are of no kind TENSA has, or act on one."""
        for part, item in parts.items():
            type_name = _type_of(item)
            if type_name in _STAND_INS:
                continue
            if type_name == "RLFilter" and _says_nothing([item.get("rf"), item.get("lf")]):
                continue
            kept = {n: self._plain(v) for n, v in item.items() if n not in _BOOKKEEPING}
            self.elements.setdefault(key, {}).setdefault("dynamics", {})[part] = {"type": type_name, **kept}
            self.said(key, f"its {type_name} cannot be in the document as a model of its own. It is in ext")

    # -- load profiles -------------------------------------------------------------------

    def series(self, profiles: Iterable[LoadProfile]) -> Row | None:
        """The load profiles of the document from the time series of the loads."""
        found = []
        for profile in profiles:
            for record, largest in self.load_of.get(profile.owner, []):
                power = float(record["p_mw"] or 0.0) / self.base
                scale = largest if profile.scaled else 1.0
                if power == 0.0 or any(value * scale / power < 0 for value in profile.values):
                    self.said(record["key"], "its time series is left out, because it is no multiple of the power of the load")
                    continue
                factors = [_tidy(value * (scale / power)) for value in profile.values]
                found.append((record["key"], profile.start, profile.resolution_s, factors))
        kept = self.kept.get("series")
        if kept and self._still(kept, found):
            return dict(kept)
        if not found:
            return None
        start = min(item[1] for item in found)
        load = []
        for key, begins, resolution, factors in found:
            if begins != start:
                self.said(key, f"its time series begins later than {start}, where the others do, and is left out")
                continue
            load.append({"applies_to": key, "resolution_s": resolution, "factors": factors})
        return {"start": start, "load": load}

    def _still(self, kept: Mapping[str, Any], found: list[tuple[str, str, float, list[float]]]) -> bool:
        """Whether the series are the ones TENSA wrote of the profiles it kept."""
        own = {item["applies_to"]: item for item in kept["load"]}
        want = {record["key"]: own.get(record["key"], own.get("*")) for record in self.document["loads"]}
        have = {key: (resolution, factors) for key, _, resolution, factors in found}
        for key, item in want.items():
            if item is None or key not in have:
                if item is not None and any(r["key"] == key and r["p_mw"] for r in self.document["loads"]):
                    return False
                continue
            factors = item["factors"] * 2 if len(item["factors"]) == 1 else item["factors"]
            if not _same([item["resolution_s"], factors], list(have[key])):
                return False
        return True

    # -- the whole -----------------------------------------------------------------------

    def read(self, profiles: Iterable[LoadProfile]) -> CaseDocument:
        self._ids: dict[tuple[str, int], set[str]] = {}
        self._ckts: dict[Any, set[str]] = {}
        kept = self.kept
        metadata = self.data.get("metadata") or {}
        self.document = {
            "name": kept.get("name") or metadata.get("name") or self.name,
            "base_mva": kept.get("base_mva", self.base),
            "freq_hz": kept.get("freq_hz", self.data.get("frequency")),
            "source": kept.get("source"),
            "lines": [],
            "transformers": [],
            "shunts": [],
            "dynamics": kept.get("dynamics") or [],
            "events": kept.get("events") or [],
        }
        # Everything else is on the buses.
        self.document["buses"] = self.buses()
        charging = self._charging()
        # The shunts of the file first, so that what a branch loses takes the ids that are left.
        self.document["shunts"] = self.shunts(charging.values())
        self.document["lines"] = self.lines()
        self.document["transformers"] = self.transformers(charging)
        self.document["loads"] = self.loads()
        self.document["generators"] = self.generators()
        self.document["devices"] = self.devices()
        self.document["series"] = self.series(profiles)
        self._the_rest()
        for name in ("buses", "lines", "transformers", "generators", "loads", "shunts", "devices"):
            order = {key: place for place, key in enumerate(kept.get(f"order_of_{name}") or [])}
            self.document[name].sort(key=lambda record, order=order: order.get(record["key"], len(order)))
        ext = dict(kept.get("ext") or {})
        sienna = dict(ext.pop("sienna", None) or {})
        elements = {key: {**(sienna.get("elements") or {}).get(key, {}), **own} for key, own in self.elements.items()}
        elements = {**(sienna.get("elements") or {}), **elements}
        components = [*(sienna.get("components") or []), *self.others]
        sienna |= {n: v for n, v in (("elements", elements), ("components", components)) if v}
        if sienna:
            ext["sienna"] = sienna
        self.document["ext"] = ext
        self.document["notes"] = [*(kept.get("notes") or []), *self.said.words()]
        return validate_case_document(self.document)

    def _charging(self) -> dict[str, Mapping[str, Any]]:
        """The half of the charging of each transformer that PowerSystems has no field for, by
        the name of the transformer: an admittance at its second bus, under a name of TENSA's."""
        admittances = {
            str(item.get("name")): item
            for item in self.components
            if _type_of(item) == "FixedAdmittance"
        }
        found = {}
        for item in self.components:
            if _type_of(item) not in _TRANSFORMERS:
                continue
            name = str(item.get("name"))
            first, second = self._ends(item)
            ckt = name.rsplit("-i_", 1)[-1]
            half = admittances.get(f"charging-{first['number']}-{second['number']}-{ckt}")
            if half is not None and self._on(half) is second:
                found[name] = half
        return found

    def _the_rest(self) -> None:
        """Keep every component that is no element of the document, and say so."""
        dynamic = {
            self._uuid_in(item["dynamic_injector"])
            for item in self.components
            if item.get("dynamic_injector") is not None and _type_of(item) in _GENERATORS
        }
        known = _LINES | _TRANSFORMERS | _THREE_WINDINGS | _LOADS | _SHUNTS | _GENERATORS | _POINTED_AT
        for item in self.components:
            type_name = _type_of(item)
            if type_name in known | {"ACBus", "Bus"} or self._uuid(item) in dynamic:
                continue
            rest = {n: self._plain(v) for n, v in item.items() if n not in ("internal", "__metadata__") and v is not None}
            self.others.append({"type": type_name, **rest})
            loss = "The power flow is without it" if item.get("arc") or item.get("bus") else "It is kept in ext"
            self.said(str(item.get("name", type_name)), f"a {type_name}, which the document has no place for. {loss}")
        held = self.data["data"]
        for name, what in (("masked_components", "components it does not show"), ("subsystems", "subsystems")):
            if held.get(name):
                self.said("the system", f"it has {what}, which are left out")
        attached = held.get("supplemental_attribute_manager") or {}
        if any(attached.get(name) for name in ("attributes", "associations")):
            self.said("the system", "what is attached to its components (outages, places on a map) is left out")


#: The types the builder makes, which need no word in ``ext`` about what they were.
_OWN_TYPES: Final = frozenset(
    {"ACBus", "Bus", "Line", "StandardLoad", "PowerLoad", "FixedAdmittance", "ThermalStandard"}
) | _TRANSFORMERS


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _numbers(value: Any) -> list[Any]:
    """Every value inside ``value`` that is not a name of a type or a unit."""
    if isinstance(value, Mapping):
        return [item for held in value.values() for item in _numbers(held)]
    if isinstance(value, list | tuple):
        return [item for held in value for item in _numbers(held)]
    return [] if isinstance(value, str) else [value]


def _point(value: Any) -> tuple[float, float]:
    if isinstance(value, Mapping):
        return float(value["x"]), float(value["y"])
    return float(value[0]), float(value[1])


def _flat(value: Any) -> list[Any]:
    """The numbers of a pair of limits, a tuple or a list of points, in their order."""
    if isinstance(value, Mapping):
        names = next(n for n in (("min", "max"), ("up", "down"), ("from", "to")) if n[0] in value)
        return [value[name] for name in names]
    if isinstance(value, list | tuple):
        return [one for item in value for one in _flat(item)]
    return [value]


def _map_of(kind: str) -> dict[str, Any]:
    """How PowerSystems has ``kind``: the map of the kind it is written as."""
    entry = kinds()[kind].get("sienna") or {}
    return dict(kinds()[entry["as"]]["sienna"] if "as" in entry else entry)


def _needs(kind: str) -> list[str]:
    """The groups of the devices a kind has to be connected to."""
    outside = ("Bus", "ACNode", "ACTopology", "StaticGen")
    targets = [str(item.get("to")) for item in references(kind).values() if item.get("required")]
    return [target for target in targets if target not in outside and kinds_in(target)]


def _unsaid(part: Mapping[str, Any], fields: Iterable[str]) -> Row:
    """The fields of a part no parameter of the kind holds and that say something."""
    known = _BOOKKEEPING.union(fields)
    return {n: v for n, v in part.items() if n not in known and not _says_nothing(v) and n != "base_machine"}


def _parts_of(injector: Mapping[str, Any]) -> dict[str, Row]:
    """The parts of a dynamic model by the names of the catalogue."""
    type_name = _type_of(injector)
    if type_name == "DynamicGenerator":
        parts = {part: dict(injector[part]) for part in _SYNCHRONOUS}
        # A machine with saturation keeps the machine without it inside.
        inner = parts["machine"].get("base_machine")
        if isinstance(inner, Mapping):
            parts["machine"] = {**inner, **parts["machine"]}
        return parts
    if type_name == "DynamicInverter":
        outer = injector["outer_control"]
        names = ("converter", "inner_control", "dc_source", "freq_estimator", "filter")
        parts = {name: dict(injector[name]) for name in names}
        for name in ("active_power_control", "reactive_power_control"):
            parts[name] = dict(outer[name])
        if isinstance(injector.get("limiter"), Mapping):
            parts["limiter"] = dict(injector["limiter"])
        return parts
    return {"dynamic_injection": dict(injector)}


def _source_parts(r: Any, x: Any, d: Any) -> dict[str, Row]:
    """A voltage source behind its impedance as the parts of a machine without inertia."""
    machine = {"__metadata__": {"type": "BaseMachine"}, "R": r or 0.0, "Xd_p": x or 0.0}
    return {"machine": machine, "shaft": {"__metadata__": {"type": "SingleMass"}, "H": 0.0, "D": d or 0.0}}


def document_from_system(
    data: Mapping[str, Any], name: str, profiles: Iterable[LoadProfile] = ()
) -> CaseDocument:
    """The case document of a system as ``to_json`` of PowerSystems writes it.

    ``name`` is the case's where the system has none. ``profiles`` are the time series of its
    loads, which are not in ``data`` but in the file beside it.
    """
    return _Reader(data, name).read(profiles)


# ---------------------------------------------------------------------------
# The files
# ---------------------------------------------------------------------------

_DURATION = re.compile(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?)?")


def _seconds(duration: str) -> float | None:
    """The length of an ISO 8601 duration without months or years, in seconds."""
    found = _DURATION.fullmatch(duration)
    if found is None or not any(found.groups()):
        return None
    days, hours, minutes, seconds = (float(part or 0) for part in found.groups())
    return ((days * 24 + hours) * 60 + minutes) * 60 + seconds


def _load_profiles(path: Path, owners: Mapping[str, str], say: Callable[[str], None]) -> list[LoadProfile]:
    """The time series of the active power of the loads in the file beside a system.

    ``owners`` has the name of each load by its uuid. The file is HDF5: the values are under the
    uuid of each series, and what they are is in an SQLite database that one dataset holds.
    """
    try:
        import h5py  # type: ignore[import-untyped]
        import numpy
    except ImportError:
        say("the time series are left out, because h5py is not installed")
        return []
    import sqlite3

    found: list[LoadProfile] = []
    others: dict[str, int] = {}
    with h5py.File(path, "r") as store:
        if "time_series_metadata" not in store:
            say("the time series are left out: their file is of a version TENSA cannot read")
            return []
        database = sqlite3.connect(":memory:")
        try:
            database.deserialize(numpy.asarray(store["time_series_metadata"]).astype("uint8").tobytes())
            database.row_factory = sqlite3.Row
            rows = [dict(row) for row in database.execute("SELECT * FROM time_series_associations ORDER BY id")]
        finally:
            database.close()
        for row in rows:
            owner = str(row.get("owner_uuid"))
            resolution = _seconds(str(row.get("resolution") or ""))
            kind = str(row.get("time_series_type"))
            if (
                owner not in owners
                or row.get("name") != "max_active_power"
                or kind != "SingleTimeSeries"
                or resolution is None
                or str(row.get("features") or "") not in ("", "[]", "{}")
            ):
                what = f"{row.get('name')} of {row.get('owner_type')} ({kind})"
                others[what] = others.get(what, 0) + 1
                continue
            try:
                values = numpy.asarray(store["time_series"][str(row["time_series_uuid"])]["data"], dtype=float)
            except (OSError, KeyError, TypeError, ValueError) as exc:
                say(f"the time series of {owners[owner]} is left out, because it cannot be read: {exc}")
                continue
            scaled = str(row.get("scaling_factor_multiplier") or "")
            if values.ndim != 1 or (scaled and "get_max_active_power" not in scaled):
                say(f"the time series of {owners[owner]} is left out, because it is not one of its largest power")
                continue
            start = str(row["initial_timestamp"]).split(".")[0]
            found.append(LoadProfile(owner, start, resolution, values.tolist(), bool(scaled)))
    if others:
        listed = ", ".join(f"{count} of {what}" for what, count in sorted(others.items()))
        say(f"these time series have no place in the document and are left out: {listed}")
    return found


def read_sienna_file(path: Path) -> CaseDocument:
    """Read a system file of PowerSystems, with the load profiles of the file beside it."""
    try:
        text = path.read_bytes()
        data = json.loads(text)
    except (OSError, ValueError) as exc:
        raise CaseDocumentError(f"{path.name} cannot be read as JSON: {exc}") from exc
    if not isinstance(data, Mapping):
        raise CaseDocumentError(f"{path.name} is not a system PowerSystems wrote")
    reader = _Reader(data, path.stem)
    held = data["data"]
    named = held.get("time_series_storage_file")
    # Only a file beside this one: the name in a file of someone else is not a path to follow.
    beside = path.parent / Path(str(named)).name if named else None
    profiles: list[LoadProfile] = []
    if beside is not None and beside.is_file():
        owners = {
            reader._uuid(item): str(item.get("name"))
            for item in reader.components
            if _type_of(item) in _LOADS
        }
        profiles = _load_profiles(beside, owners, lambda text: reader.said("the system", text))
    elif beside is not None:
        reader.said("the system", f"its time series are left out, because {beside.name} is not beside the file")
    document = reader.read(profiles)
    if document.source is None:
        digest = hashlib.sha256(text).hexdigest()
        document.source = CaseSource(format="sienna-json", files=[path.name], sha256=[digest])
    return document


__all__ = ["LoadProfile", "document_from_system", "read_sienna_file"]
