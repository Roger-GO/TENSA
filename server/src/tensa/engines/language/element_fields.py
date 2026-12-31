"""The elements of the network in TENSA's own words: what a form asks for and an edit can say.

The case document holds a load as ``p_mw`` and ``q_mvar``, and an engine in names and bases of
its own (``p0``, per unit of the system). :data:`ELEMENT_FIELDS` says which fields each kind of
element has, in the order a person thinks of them, with the words the workbook has for them, and
the page, the MCP tools and the schema of the API all read it. :func:`in_model_terms` turns a
request written in them into the one the engine's side takes, through the same two functions a
case is read and built with (``params_of`` and ``record_of``), so there is no second set of
conversions. :func:`fields_of` is the other way: what the case says of an element.

A request can also name a value as the engine does. What a line or a transformer is given by
instead of its impedance per unit (``length_km``, ``vk_percent``) is in ``branch_data.py``.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, replace
from functools import cache
from typing import TYPE_CHECKING, Any, Final, Literal

from pydantic import ValidationError

from tensa.core.errors import ElementValidationError
from tensa.engines.andes.elements import HELD_BY_FIELD, Record, params_of
from tensa.engines.case_doc import (
    BusRecord,
    CaseDocument,
    GeneratorOp,
    GeneratorRecord,
    LineRecord,
    LoadRecord,
    ShuntRecord,
    TransformerRecord,
)
from tensa.engines.language.branch_data import (
    LINE_DATA,
    TRANSFORMER_DATA,
    line_per_unit,
    transformer_per_unit,
)
from tensa.engines.language.fill import EDIT_NAME_OF, FIELDS, FilledKind, field_text, value_of
from tensa.engines.language.workbook import (
    BUSES,
    GENERATORS,
    LINES,
    LOADS,
    SHUNTS,
    TRANSFORMERS,
    column_text,
)

if TYPE_CHECKING:
    from tensa.engines.language.held import HeldCase

FieldKind = Literal["string", "number", "bus_idx", "bool"]
#: The kind of a transformer, which an engine that has one model for every branch calls a line.
TRANSFORMER: Final = "Transformer"


@dataclass(frozen=True)
class ElementField:
    """One field of an element of the network.

    ``param`` is what the engine's side calls it. ``given_as`` are the ways of giving an
    impedance the field belongs to, empty for a field that is always asked. ``more`` marks one
    that is seldom set, and ``operation`` what a unit costs and how it may move.
    """

    name: str
    kind: FieldKind = "number"
    param: str | None = None
    required: bool = False
    more: bool = False
    operation: bool = False
    given_as: tuple[str, ...] = ()
    default: float | str | None = None
    label: str = ""
    unit: str = ""
    help: str = ""


@dataclass(frozen=True)
class GivenAs:
    """A way to give the impedance of a branch."""

    name: str
    label: str


#: The ways of giving the impedance of a branch, the one a form opens with first.
WAYS: Final[Mapping[str, tuple[GivenAs, ...]]] = {
    "Line": (
        GivenAs("length", "By its length, in ohm/km"),
        GivenAs("ohm", "In ohm, for the whole line"),
        GivenAs("pu", "Per unit"),
    ),
    TRANSFORMER: (
        GivenAs("nameplate", "From the nameplate, with the losses in kW"),
        GivenAs("nameplate_r", "From the nameplate, with the resistance per unit"),
        GivenAs("pu", "Per unit"),
    ),
}

_SHEET: Final = {
    "Bus": BUSES, "Line": LINES, TRANSFORMER: TRANSFORMERS, "PQ": LOADS, "PV": GENERATORS,
    "Slack": GENERATORS, "Shunt": SHUNTS,
}
_FILLED: Final[Mapping[str, FilledKind]] = {
    "Bus": "bus", "Line": "line", TRANSFORMER: "transformer", "PQ": "load", "PV": "generator",
    "Slack": "generator",
}
_RECORD: Final[Mapping[str, type[Any]]] = {
    "Bus": BusRecord, "Line": LineRecord, TRANSFORMER: TransformerRecord, "PQ": LoadRecord,
    "PV": GeneratorRecord, "Slack": GeneratorRecord, "Shunt": ShuntRecord,
}
#: What a person calls a kind, for one who does not know the engine's name of it.
CALLED: Final[Mapping[str, str]] = {
    "load": "PQ", "generator": "PV", "grid": "Slack", "reference generator": "Slack",
    "grid or reference generator": "Slack", "transformer": TRANSFORMER, "bus": "Bus", "line": "Line",
    "shunt": "Shunt",
}  # fmt: skip

_F = ElementField
_NAME = _F("name", "string", "name", label="Name", help="What you call it. Results and tables show it.")
_IDX = _F(
    "idx", "string", "idx", more=True, label="ID",
    help="What the tables, a saved diagram and a script call it. The next free one is filled in.",
)
_ON = _F("in_service", "bool", "u", more=True, default=1.0)
_BUS = _F("bus", "bus_idx", "bus", required=True)
_ENDS = (
    _F("from_bus", "bus_idx", "bus1", required=True),
    _F("to_bus", "bus_idx", "bus2", required=True),
)
_OHM_KM = "of one kilometre, from the data sheet of the cable or the line."
_RATINGS = (
    _F("rate_a_mva", param="rate_a", help="What it can carry for long. Its loading is read against "
       "this. Left empty, it is not checked for overload."),
    _F("rate_b_mva", param="rate_b", more=True),
    _F("rate_c_mva", param="rate_c", more=True),
)  # fmt: skip
_OPERATION = tuple(
    _F(name, param=param, operation=True)
    for name, param in (
        ("cost_c1", "cost_c1"), ("cost_c2", "cost_c2"), ("cost_c0", "cost_c0"),
        ("startup_usd", "cost_startup"), ("shutdown_usd", "cost_shutdown"),
        ("ramp_up_mw_per_min", "ramp_up"), ("ramp_down_mw_per_min", "ramp_down"),
        ("min_up_h", "min_up"), ("min_down_h", "min_down"),
    )
)  # fmt: skip
_LIMITS_AND_RATING = (
    _F("p_min_mw", param="pmin", help="The least it can give. Left empty beside an upper limit, it is 0."),
    _F("p_max_mw", param="pmax", help="The most it can give."),
    _F("q_min_mvar", param="qmin", help="The most reactive power it can absorb, as a negative number."),
    _F("q_max_mvar", param="qmax", help="The most reactive power it can give."),
    _F("mbase_mva", param="Sn", help="The rated power of the machine."),
)
_SOURCE = (
    _F("regulated_bus", "bus_idx", "busr", more=True),
    _F("r_source_pu", param="ra", more=True),
    _F("x_source_pu", param="xs", more=True),
)

_LISTED: Final[Mapping[str, tuple[ElementField, ...]]] = {
    "Bus": (
        _NAME,
        _F("vn_kv", param="Vn", required=True, help="The nominal voltage of the bus, line to line."),
        _F("v_min_pu", param="vmin"),
        _F("v_max_pu", param="vmax"),
        _IDX,
        _F("area", "string", "area", more=True),
        _F("zone", "string", "zone", more=True),
        _F("owner", "string", "owner", more=True),
        _F("v_pu", param="v0", more=True, help="Where a power flow starts from. 1 where it is empty."),
        _F("angle_deg", param="a0", more=True, help="Where a power flow starts from. 0 where it is empty."),
        _ON,
    ),
    "Line": (
        _NAME, *_ENDS,
        _F("length_km", given_as=("length",), required=True, label="Length", unit="km"),
        _F("r_ohm_per_km", given_as=("length",), required=True, label="Resistance", unit="ohm/km",
           help=f"The series resistance {_OHM_KM}"),
        _F("x_ohm_per_km", given_as=("length",), required=True, label="Reactance", unit="ohm/km",
           help=f"The series reactance {_OHM_KM}"),
        _F("c_uf_per_km", given_as=("length",), label="Capacitance", unit="uF/km",
           help="The capacitance to earth of one kilometre. Left empty: none, as for a short overhead line."),
        _F("r_ohm", given_as=("ohm",), required=True, label="Resistance", unit="ohm",
           help="The series resistance of the whole line."),
        _F("x_ohm", given_as=("ohm",), required=True, label="Reactance", unit="ohm",
           help="The series reactance of the whole line."),
        _F("c_uf", given_as=("ohm",), label="Capacitance", unit="uF",
           help="The capacitance to earth of the whole line. Left empty: none."),
        _F("r_pu", param="r", given_as=("pu",), required=True,
           help="The series resistance, per unit of the system base and the base voltage of the bus it leaves."),
        _F("x_pu", param="x", given_as=("pu",), required=True, help="The series reactance, on the same base."),
        _F("b_pu", param="b", given_as=("pu",),
           help="The charging of the whole line, on the same base. Left empty: none."),
        *_RATINGS, _IDX, _ON,
    ),
    TRANSFORMER: (
        _NAME, *_ENDS,
        _F("rate_mva", param="Sn", required=True,
           help="The rated power on its nameplate. Its impedance is per unit of it."),
        _F("vk_percent", given_as=("nameplate", "nameplate_r"), required=True, label="Short-circuit voltage", unit="%",
           help="Also called its impedance, in percent of the rated voltage."),
        _F("pk_kw", given_as=("nameplate",), label="Load losses", unit="kW",
           help="The losses at the rated current, also called copper losses. Left empty: no resistance."),
        _F("r_pu", param="r", given_as=("nameplate_r", "pu"), required=True,
           help="The series resistance, per unit of its rated power and voltage."),
        _F("x_pu", param="x", given_as=("pu",), required=True, help="The series reactance, on the same base."),
        _F("vn_from_kv", param="Vn1", help="Left empty: the base voltage of the bus on that side."),
        _F("vn_to_kv", param="Vn2", help="Left empty: the base voltage of the bus on that side."),
        _F("tap", param="tap", default=1.0,
           help="The ratio off the nominal one, on the from side. 1 is the ratio of the rated voltages."),
        _F("shift_deg", param="phi", default=0.0, help="0 for a transformer that shifts none."),
        *_RATINGS, _IDX,
        _F("b_pu", param="b", more=True,
           help="What it draws to magnetise, as a negative number on the same base. Left empty: none."),
        _ON,
    ),
    "PQ": (
        _NAME, _BUS,
        _F("p_mw", param="p0", required=True, help="What it draws."),
        _F("q_mvar", param="q0", required=True,
           help="What it draws. A negative number for a load that gives reactive power."),
        _IDX, _ON,
    ),
    "PV": (
        _NAME, _BUS,
        _F("p_mw", param="p0", required=True, help="What it gives."),
        _F("v_set_pu", param="v0", required=True, default=1.0,
           help="The voltage it holds at its bus: 1 is the base voltage."),
        *_LIMITS_AND_RATING, *_OPERATION, _IDX,
        _F("q_mvar", param="q0", more=True), *_SOURCE, _ON,
    ),
    "Slack": (
        _NAME, _BUS,
        _F("v_set_pu", param="v0", required=True, default=1.0,
           help="The voltage it holds at its bus: 1 is the base voltage."),
        _F("angle_set_deg", param="a0", default=0.0, help="The angle the others are measured from."),
        *_LIMITS_AND_RATING, *_OPERATION, _IDX,
        _F("p_mw", param="p0", more=True,
           help="What it is scheduled for. A power flow gives it whatever the rest of the system needs."),
        _F("q_mvar", param="q0", more=True), *_SOURCE, _ON,
    ),
    "Shunt": (
        _NAME, _BUS,
        _F("b_mvar", param="b", required=True,
           help="What it gives at the base voltage: positive for a capacitor, negative for a reactor."),
        _F("g_mw", param="g", help="What it draws at the base voltage. Left empty: none."),
        _IDX, _ON,
    ),
}  # fmt: skip


def _worded(kind: str, item: ElementField) -> ElementField:
    """``item`` with the words the workbook has for it, where it has none of its own."""
    if item.label and item.help:
        return item
    filled = FIELDS.get(_FILLED[kind], {}) if kind in _FILLED else {}
    if item.name in filled:
        said: Any = field_text(_FILLED[kind], item.name)
    elif item.label:
        return item
    else:
        said = column_text(_SHEET[kind], item.name)
    unit = (said.unit or "").replace("p.u.", "pu")
    return replace(
        item, label=item.label or said.label, unit=item.unit or unit, help=item.help or said.help
    )


@cache
def element_fields() -> Mapping[str, tuple[ElementField, ...]]:
    """The fields of each kind of element of the network, in the order a form asks for them."""
    return {kind: tuple(_worded(kind, item) for item in items) for kind, items in _LISTED.items()}


def kind_called(name: str) -> str | None:
    """The kind of :data:`WAYS` and :func:`element_fields` a person means by ``name``, or ``None``."""
    return name if name in _LISTED else CALLED.get(name.strip().lower())


@cache
def _by_name(kind: str) -> Mapping[str, ElementField]:
    return {item.name: item for item in _LISTED[kind]}


# --- what the case says ----------------------------------------------------------------------


def fields_of(record: Any) -> dict[str, Any]:
    """What the case gives of an element, by the case's own names. What it does not give is left out."""
    if isinstance(record, LineRecord):
        kind = "Line"
    elif isinstance(record, TransformerRecord):
        kind = TRANSFORMER
    else:
        kinds = ((BusRecord, "Bus"), (GeneratorRecord, "Slack"), (LoadRecord, "PQ"), (ShuntRecord, "Shunt"))
        kind = next((name for held, name in kinds if isinstance(record, held)), "")
        if not kind:
            return {}
    found: dict[str, Any] = {}
    for name, item in _by_name(kind).items():
        if name in ("idx", "name") or item.kind == "bus_idx" or (item.given_as and item.param is None):
            continue
        value = value_of(record, name)
        if value is not None:
            found[name] = value
    return found


def with_fields(snapshot: Any, document: CaseDocument) -> Any:
    """``snapshot`` (a topology) with what ``document`` gives of each element of the network."""
    lists = ("buses", "lines", "transformers", "generators", "loads", "shunts")
    records = {record.key: record for name in lists for record in getattr(document, name)}
    for name in lists:
        for entry in getattr(snapshot, name):
            entry.fields = fields_of(records.get(entry.key))
    return snapshot


# --- a request in the case's words -----------------------------------------------------------


def _said(kind: str, name: str) -> str:
    item = next(item for item in element_fields()[kind] if item.name == name)
    return f"{item.label} ({name})"


def _number(kind: str, name: str, value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ElementValidationError(f"{_said(kind, name)} has to be a number; got {value!r}") from None
    if not math.isfinite(number):
        raise ElementValidationError(f"{_said(kind, name)} has to be a finite number; got {value!r}")
    return number


def _bus_idx(held: HeldCase, value: Any) -> Any:
    """A bus of a request, which can name it by its key, as the engine's side knows it."""
    if isinstance(value, str) and value.startswith("bus:") and value in held.handles:
        return held.handles[value][1]
    return value


def _is_flag(value: Any) -> bool:
    return str(value).strip().lower() not in ("0", "0.0", "false", "", "no")


def in_model_terms(
    held: HeldCase, model: str, params: Mapping[str, Any], idx: Any = None
) -> tuple[str, dict[str, Any]]:
    """An add or an edit written in TENSA's words, as the kind and the params an engine takes.

    ``idx`` names the element of an edit. A request without a word of TENSA's comes back as it
    was, so the names of the engine's side work as they did. Raises ``ElementValidationError``.
    """
    from tensa.engines.language import kinds

    if model == "GENCLS" and "H" in params:
        params = _with_starting_time(model, params)
    named = model if model in kinds() else kind_called(model) or model
    kind, sent = named, "Line" if named == TRANSFORMER else named
    key = held.key_of(sent, idx) if idx is not None and sent in _LISTED else None
    before = held.records.get(key) if key is not None else None
    if kind not in _LISTED:
        return model, dict(params)
    if isinstance(before, TransformerRecord) or (
        kind == "Line" and before is None and _marks_a_transformer(params)
    ):
        kind = TRANSFORMER
    fields = _by_name(kind)
    data = LINE_DATA if kind == "Line" else TRANSFORMER_DATA if kind == TRANSFORMER else frozenset()
    engine_names = HELD_BY_FIELD[sent] | {"idx", "name", "u"} | set(kinds()[sent]["params"])
    ours = {name for name in params if name in fields and (name not in engine_names or name == "tap")}
    if named != TRANSFORMER and not ours - {"tap"}:
        return sent, dict(params)

    out = {name: value for name, value in params.items() if name not in ours}
    twice = [
        f"{name} and {fields[name].param}" for name in sorted(ours)
        if fields[name].param in out and fields[name].param != name
    ]
    if twice:
        raise ElementValidationError(f"two names for one value: {', '.join(twice)}")

    asked: dict[str, Any] = {}
    for name in ours:
        item, value = fields[name], params[name]
        if item.operation:
            out[EDIT_NAME_OF.get(name, name)] = value
        elif item.kind == "bus_idx":
            out[item.param or name] = _bus_idx(held, value)
        elif item.kind == "bool":
            out[item.param or name] = int(_is_flag(value))
        elif value is None or value == "":
            raise ElementValidationError(f"{_said(kind, name)} is empty")
        else:
            asked[name] = _number(kind, name, value) if item.kind == "number" else value
    for name in ("bus", "bus1", "bus2"):
        if name in out:
            out[name] = _bus_idx(held, out[name])

    measured = {name: asked.pop(name) for name in list(asked) if name in data}
    record: Any = before if before is not None else _blank(held, kind, sent, out)
    if measured:
        asked |= _per_unit(held, kind, record, measured, asked)
    return sent, out | _converted(held, kind, sent, record, asked, new=before is None)


def _with_starting_time(model: str, params: Mapping[str, Any]) -> dict[str, Any]:
    """The params with the inertia constant ``H`` as ``M``, the starting time (2H) an engine holds."""

    def seconds(name: str) -> float:
        try:
            value = math.nan if isinstance(params[name], bool) else float(params[name])
        except (TypeError, ValueError):
            value = math.nan
        if not math.isfinite(value) or value <= 0.0:
            raise ElementValidationError(
                f"{model}: {name} must be a number above zero, got {params[name]!r}"
            )
        return value

    starting = 2.0 * seconds("H")
    if params.get("M") is not None and not math.isclose(seconds("M"), starting, rel_tol=1e-9):
        raise ElementValidationError(f"{model}: H and M disagree (M is 2H); give one of them")
    return {name: value for name, value in params.items() if name != "H"} | {"M": starting}


def _marks_a_transformer(params: Mapping[str, Any]) -> bool:
    """Whether a new branch is a transformer by what its request says."""
    own = {item.name for item in _LISTED[TRANSFORMER]} - {item.name for item in _LISTED["Line"]}
    return _is_flag(params.get("trans", 0)) or any(name in params for name in own - {"tap"})


def _blank(held: HeldCase, kind: str, sent: str, params: Mapping[str, Any]) -> Any:
    """The record of an element that is not in the case yet, on the buses its request names."""

    def number(name: str) -> int:
        value = params.get(name)
        found = held.numbers.get(str(value))
        if found is None:
            called = {"bus1": "from_bus", "bus2": "to_bus"}.get(name, name)
            if value is None or value == "":
                raise ElementValidationError(f"{_said(kind, called)} is missing")
            raise ElementValidationError(f"{_said(kind, called)}: the case has no bus {value!r}")
        return found

    ends: dict[str, Any]
    if sent == "Bus":
        ends = {"number": 0, "type": "pq"}
    elif sent == "Line":
        ends = {"from": number("bus1"), "to": number("bus2"), "ckt": "1"}
    else:
        ends = {"bus": number("bus"), "id": "1"}
    return _RECORD[kind].model_validate({"key": "new", **ends})


def _per_unit(
    held: HeldCase, kind: str, record: Any, measured: Mapping[str, float], asked: Mapping[str, Any]
) -> dict[str, float]:
    """The impedance per unit of a branch that was given in ohm or by its nameplate."""
    both = sorted({"r_pu", "x_pu", "b_pu"} & asked.keys())
    if kind == TRANSFORMER:
        both = [name for name in both if name == "x_pu"]
    if both:
        raise ElementValidationError(
            f"the impedance is given twice: {', '.join([*sorted(measured), *both])}"
        )
    network = held.network
    try:
        if kind == TRANSFORMER:
            rating = asked.get("rate_mva", record.rate_mva)
            return transformer_per_unit(measured, rate_mva=rating, r_pu=asked.get("r_pu"))
        return line_per_unit(
            measured, vn_kv=network.vn.get(record.from_bus), base_mva=network.base_mva,
            freq_hz=network.freq_hz,
        )
    except ValueError as exc:
        raise ElementValidationError(str(exc)) from exc


def _converted(
    held: HeldCase, kind: str, sent: str, record: Record, asked: Mapping[str, Any], *, new: bool
) -> dict[str, Any]:
    """The params ``asked`` changes on ``record``: for a new element, all it has."""
    fields = _by_name(kind)
    changed = {name: value for name, value in asked.items() if name not in ("p_min_mw", "p_max_mw")}
    if len(changed) != len(asked):
        op = getattr(record, "op", None) or GeneratorOp()
        limits = {name: value for name, value in asked.items() if name not in changed}
        changed["op"] = op.model_copy(update=limits)
    try:
        after = type(record).model_validate(
            record.model_dump(by_alias=True) | {**changed, "op": changed["op"].model_dump()}
            if "op" in changed else record.model_dump(by_alias=True) | changed
        )
    except ValidationError as exc:
        first = exc.errors()[0]
        raise ElementValidationError(f"{'.'.join(map(str, first['loc']))}: {first['msg']}") from exc
    network = held.network
    was = {} if new else params_of(record, network, sent)[1]
    now = params_of(after, network, sent)[1]
    wanted = {fields[name].param for name in asked}
    skip = {"bus", "bus1", "bus2"} | (set() if new else {"name"})
    return {
        name: value for name, value in now.items()
        if name not in skip and (name in wanted or new or was.get(name) != value)
    }


__all__ = [
    "CALLED",
    "TRANSFORMER",
    "WAYS",
    "ElementField",
    "GivenAs",
    "element_fields",
    "fields_of",
    "in_model_terms",
    "kind_called",
    "with_fields",
]
