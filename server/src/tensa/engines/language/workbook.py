"""The TENSA workbook: a case document written as an ``.xlsx`` a person can read and edit.

``write_workbook`` and ``read_workbook`` are exact inverses. The design is the section "The
sheets" of ``design/multiengine/hub.md``. What a reader of this module needs to know:

- No value is converted. A column states the unit and the base the document holds its value
  on, and a header with another unit is refused.
- An empty cell was not given. A list or a block that was given and holds nothing is ``[]`` or
  ``none``.
- Text between double quotes is taken as it stands between them (JSON's escapes), which is how
  a text with spaces at its ends, an empty text and a text that reads as a number come back.
- A device names a bus by its number where the catalogue says the reference is to a bus, and
  any other element by its key.
- A value no cell can hold (longer than a cell may be, or of another type than its column) is
  written to the sheet ``Notes`` as JSON and its cell says so.
- Sheets, columns and properties TENSA does not know are held in ``ext["workbook"]``:
  ``sheets`` (title, cell address, value), ``columns`` (sheet, header, key of the row, value)
  and ``properties`` (name, value). A value that JSON has no type for is ``{"date": ...}``,
  ``{"time": ...}``, ``{"duration_s": ...}``, ``{"formula": ...}`` or ``{"error": ...}``.
- A document that ``read_workbook`` would refuse is refused by ``write_workbook`` with the
  same problems, before anything is written, so no file is made that cannot be opened again.
"""

from __future__ import annotations

import json
import math
import re
import types
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from copy import copy
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from functools import cache, lru_cache
from io import BytesIO
from pathlib import Path
from typing import Any, Final, Literal, Union, get_args, get_origin
from uuid import uuid4

from pydantic import BaseModel, ValidationError

from tensa.engines.case_doc import (
    TENSA_CASE_VERSION,
    BusRecord,
    CaseDocument,
    CaseDocumentError,
    CaseSource,
    CostCurveRecord,
    DeviceRecord,
    DynamicRecord,
    GeneratorOp,
    GeneratorRecord,
    LineRecord,
    LoadRecord,
    ShuntRecord,
    TransformerRecord,
    ZipFractions,
    validate_case_document,
)
from tensa.engines.language import kinds, kinds_in, unit_text
from tensa.engines.language.check import NETWORK_KINDS, expected_kinds, near
from tensa.engines.op_series import CaseSeries, SeriesProfile
from tensa.engines.study_doc import Disturbance

__all__ = [
    "AnalysisReadiness",
    "ColumnText",
    "Problem",
    "SHEET_OF",
    "WorkbookError",
    "column_text",
    "is_tensa_workbook",
    "read_workbook",
    "write_workbook",
]


@dataclass(frozen=True)
class AnalysisReadiness:
    """Whether the case holds what one analysis needs, one row of the sheet ``Analyses``.

    ``sheet`` and ``column`` say where the missing data goes. ``column`` is the header (with or
    without its unit) or the document's own name of the field. ``keys`` are the elements it is
    missing on, whose cells are coloured; without them every empty cell of the column is. An
    analysis that waits for several columns has a row for each. ``note`` marks a row that says
    what is assumed: it asks for nothing, so its cells are not coloured and it has no yes or no.
    """

    label: str
    ready: bool
    missing: str
    sheet: str | None
    column: str | None
    keys: frozenset[str] | None = None
    note: bool = False


@dataclass(frozen=True)
class ColumnText:
    """What a column of the workbook is called: the words the page and the MCP tools use too."""

    sheet: str
    header: str
    label: str
    unit: str | None
    help: str


@dataclass(frozen=True)
class Problem:
    """One mistake in a workbook: where it is, what is wrong and what would be right."""

    sheet: str
    row: int | None
    column: str | None
    wrong: str
    right: str

    def __str__(self) -> str:
        place = f"Sheet {self.sheet}"
        if self.row is not None:
            place += f", row {self.row}"
        if self.column is not None:
            place += f", column {self.column}"
        said = [f"{part}{'' if part.endswith(('.', '?')) else '.'}" for part in (self.wrong, self.right)]
        return f"{place}: {' '.join(said)}"


class WorkbookError(ValueError):
    """A workbook that cannot be read, or a document no readable workbook can be made of."""

    def __init__(self, problems: Sequence[Problem]) -> None:
        self.problems = list(problems)
        super().__init__("\n".join(str(problem) for problem in self.problems))


# --- the sheets and their labels -------------------------------------------------------------

README: Final = "Read me"
SYSTEM: Final = "System"
BUSES: Final = "Buses"
LINES: Final = "Lines"
TRANSFORMERS: Final = "Transformers"
GENERATORS: Final = "Generators"
LOADS: Final = "Loads"
SHUNTS: Final = "Shunts"
COSTS: Final = "Generator costs"
DYNAMICS: Final = "Dynamic models"
PROFILES: Final = "Load profiles"
EVENTS: Final = "Events"
ANALYSES: Final = "Analyses"
NOTES: Final = "Notes"

#: The columns that say what the app calls a row (``tensa.engines.language.saved``).
ID_HEADER: Final = "TENSA ID"
KIND_HEADER: Final = "TENSA model"
SPLIT_HEADER: Final = "TENSA ID of the split"
_OURS: Final = {
    ID_HEADER: "What the tables of the app, a saved diagram and a script call this row. A row you "
    "add needs none.",
    KIND_HEADER: "PV for a unit that holds its power and its voltage, Slack for one that "
    "balances the system. Only the units that differ from the type of their bus say so.",
    SPLIT_HEADER: "What a script calls the split of the load by how it varies with the voltage.",
}

_NETWORK: Final = (BUSES, LINES, TRANSFORMERS, GENERATORS, LOADS, SHUNTS)
_LISTS: Final = {
    BUSES: "buses",
    LINES: "lines",
    TRANSFORMERS: "transformers",
    GENERATORS: "generators",
    LOADS: "loads",
    SHUNTS: "shunts",
    DYNAMICS: "dynamics",
}
#: The sheet of each list of a document.
SHEET_OF: Final = {bucket: sheet for sheet, bucket in _LISTS.items()}
_MODELS: Final[dict[str, type[BaseModel]]] = {
    BUSES: BusRecord,
    LINES: LineRecord,
    TRANSFORMERS: TransformerRecord,
    GENERATORS: GeneratorRecord,
    LOADS: LoadRecord,
    SHUNTS: ShuntRecord,
    COSTS: GeneratorOp,
    DYNAMICS: DynamicRecord,
}
_OTHER_SHEETS: Final = (README, SYSTEM, COSTS, DYNAMICS, PROFILES, EVENTS, ANALYSES, NOTES)
_ABOUT: Final = {
    README: "This page.",
    SYSTEM: "The name of the system, its base power and frequency, and the files it came from.",
    BUSES: "The buses.",
    LINES: "The lines and cables: every branch that is not a transformer.",
    TRANSFORMERS: "The two-winding transformers.",
    GENERATORS: "The generators as the power flow sees them. Their machines and controllers "
    "have sheets of their own.",
    LOADS: "The loads.",
    SHUNTS: "The fixed shunts.",
    COSTS: "What dispatch and unit commitment need of each generator: limits, ramps, minimum "
    "times and cost.",
    DYNAMICS: "The dynamic models of the generators as they were listed, with the parameters "
    "that came with the list.",
    PROFILES: "What the loads are multiplied by in each step of time, one column for a load.",
    EVENTS: "What happens in time: faults, trips, steps.",
    ANALYSES: "Which analyses this system has the data for, what the others are missing, and "
    "what is assumed where the system says nothing. Written for you. TENSA does not read it back.",
    NOTES: "What TENSA has to say about the data, and what no other sheet has a place for.",
}

# Sheet, field of the document, label, unit. A field inside a block of the record is
# ``block.field``.
_LABELS: Final[tuple[tuple[str, str, str, str | None], ...]] = (
    (BUSES, "key", "Key", None),
    (BUSES, "number", "Number", None),
    (BUSES, "name", "Name", None),
    (BUSES, "vn_kv", "Base voltage", "kV"),
    (BUSES, "type", "Type", None),
    (BUSES, "v_pu", "Voltage magnitude", "p.u."),
    (BUSES, "angle_deg", "Voltage angle", "deg"),
    (BUSES, "v_max_pu", "Upper voltage limit", "p.u."),
    (BUSES, "v_min_pu", "Lower voltage limit", "p.u."),
    (BUSES, "area", "Area", None),
    (BUSES, "zone", "Zone", None),
    (BUSES, "owner", "Owner", None),
    (BUSES, "area_slack", "Area slack", None),
    (BUSES, "in_service", "In service", None),
    (LINES, "key", "Key", None),
    (LINES, "from_bus", "From bus", None),
    (LINES, "to_bus", "To bus", None),
    (LINES, "ckt", "Circuit", None),
    (LINES, "name", "Name", None),
    (LINES, "r_pu", "Resistance", "p.u."),
    (LINES, "x_pu", "Reactance", "p.u."),
    (LINES, "b_pu", "Charging susceptance", "p.u."),
    (LINES, "rate_a_mva", "Flow limit", "MVA"),
    (LINES, "rate_b_mva", "Short-term flow limit", "MVA"),
    (LINES, "rate_c_mva", "Emergency flow limit", "MVA"),
    (LINES, "angle_min_deg", "Least angle difference", "deg"),
    (LINES, "angle_max_deg", "Largest angle difference", "deg"),
    (LINES, "in_service", "In service", None),
    (TRANSFORMERS, "key", "Key", None),
    (TRANSFORMERS, "from_bus", "From bus", None),
    (TRANSFORMERS, "to_bus", "To bus", None),
    (TRANSFORMERS, "ckt", "Circuit", None),
    (TRANSFORMERS, "name", "Name", None),
    (TRANSFORMERS, "r_pu", "Resistance", "p.u."),
    (TRANSFORMERS, "x_pu", "Reactance", "p.u."),
    (TRANSFORMERS, "b_pu", "Charging susceptance", "p.u."),
    (TRANSFORMERS, "rate_mva", "Rated power", "MVA"),
    (TRANSFORMERS, "vn_from_kv", "Rated voltage, from side", "kV"),
    (TRANSFORMERS, "vn_to_kv", "Rated voltage, to side", "kV"),
    (TRANSFORMERS, "tap", "Turns ratio", "p.u."),
    (TRANSFORMERS, "shift_deg", "Phase shift", "deg"),
    (TRANSFORMERS, "rate_a_mva", "Flow limit", "MVA"),
    (TRANSFORMERS, "rate_b_mva", "Short-term flow limit", "MVA"),
    (TRANSFORMERS, "rate_c_mva", "Emergency flow limit", "MVA"),
    (TRANSFORMERS, "angle_min_deg", "Least angle difference", "deg"),
    (TRANSFORMERS, "angle_max_deg", "Largest angle difference", "deg"),
    (TRANSFORMERS, "in_service", "In service", None),
    (GENERATORS, "key", "Key", None),
    (GENERATORS, "bus", "Bus", None),
    (GENERATORS, "id", "ID", None),
    (GENERATORS, "name", "Name", None),
    (GENERATORS, "p_mw", "Active power", "MW"),
    (GENERATORS, "q_mvar", "Reactive power", "MVAr"),
    (GENERATORS, "v_set_pu", "Voltage setpoint", "p.u."),
    (GENERATORS, "regulated_bus", "Regulated bus", None),
    (GENERATORS, "angle_set_deg", "Angle setpoint", "deg"),
    (GENERATORS, "q_min_mvar", "Lower reactive limit", "MVAr"),
    (GENERATORS, "q_max_mvar", "Upper reactive limit", "MVAr"),
    (GENERATORS, "mbase_mva", "Rated power", "MVA"),
    (GENERATORS, "r_source_pu", "Source resistance", "p.u."),
    (GENERATORS, "x_source_pu", "Source reactance", "p.u."),
    (GENERATORS, "x_subtransient_pu", "Subtransient reactance", "p.u."),
    (GENERATORS, "rated_power_factor", "Rated power factor", None),
    (GENERATORS, "in_service", "In service", None),
    (LOADS, "key", "Key", None),
    (LOADS, "bus", "Bus", None),
    (LOADS, "id", "ID", None),
    (LOADS, "name", "Name", None),
    (LOADS, "p_mw", "Active power", "MW"),
    (LOADS, "q_mvar", "Reactive power", "MVAr"),
    (LOADS, "zip.p", "Active power shares", "Z; I; P"),
    (LOADS, "zip.q", "Reactive power shares", "Z; I; P"),
    (LOADS, "in_service", "In service", None),
    (SHUNTS, "key", "Key", None),
    (SHUNTS, "bus", "Bus", None),
    (SHUNTS, "id", "ID", None),
    (SHUNTS, "name", "Name", None),
    (SHUNTS, "g_mw", "Active power drawn", "MW"),
    (SHUNTS, "b_mvar", "Reactive power supplied", "MVAr"),
    (SHUNTS, "in_service", "In service", None),
    (COSTS, "key", "Key", None),
    (COSTS, "p_min_mw", "Lower active limit", "MW"),
    (COSTS, "p_max_mw", "Upper active limit", "MW"),
    (COSTS, "ramp_up_mw_per_min", "Ramp up", "MW/min"),
    (COSTS, "ramp_down_mw_per_min", "Ramp down", "MW/min"),
    (COSTS, "min_up_h", "Minimum up time", "h"),
    (COSTS, "min_down_h", "Minimum down time", "h"),
    (COSTS, "cost.kind", "Cost curve", None),
    (COSTS, "cost.values", "Cost values", None),
    (COSTS, "cost.startup_usd", "Start-up cost", "$"),
    (COSTS, "cost.shutdown_usd", "Shut-down cost", "$"),
    (COSTS, "initial_p_mw", "Initial output", "MW"),
    (COSTS, "initial_status", "Initial status", None),
    (DYNAMICS, "key", "Key", None),
    (DYNAMICS, "unit", "Generator", None),
    (DYNAMICS, "role", "Role", None),
    (DYNAMICS, "model", "Model", None),
    (DYNAMICS, "vocabulary", "Names are those of", None),
    (DYNAMICS, "values", "Values", None),
    (DYNAMICS, "names", "Names of the values", None),
    (DYNAMICS, "params", "Parameters", None),
)

_EVENT_LABELS: Final[tuple[tuple[str, str, str | None], ...]] = (
    ("kind", "Kind", None),
    ("target", "Element", None),
    ("bus", "Bus", None),
    ("t", "Time", "s"),
    ("t_on", "Start", "s"),
    ("t_clear", "End", "s"),
    ("r_pu", "Fault resistance", "p.u."),
    ("x_pu", "Fault reactance", "p.u."),
    ("p_mw", "Active power", "MW"),
    ("q_mvar", "Reactive power", "MVAr"),
    ("signal", "Signal", None),
    ("param", "Parameter", None),
    ("value", "Value", None),
    ("method", "Method", None),
)

# What the groups of the catalogue are called by a power engineer.
_GROUPS: Final = {
    "ACLine": "Line or transformer", "ACNode": "AC bus", "ACShort": "Closed switch between buses",
    "Calculation": "Computed quantity", "Collection": "Area", "DCLink": "Element between DC nodes",
    "DCTopology": "DC node", "DG": "Distributed generator or storage",
    "DGProtection": "Protection of a distributed generator", "DataSeries": "Values that change in time",
    "DynLoad": "Load that depends on voltage or frequency", "DynShaft": "Shaft of a turbine and generator",
    "Exciter": "Exciter and voltage regulator", "FreqMeasurement": "Frequency measurement",
    "Information": "Description of the system", "Interface": "Interface between networks",
    "Motor": "Motor", "OutputSelect": "Choice of what is recorded",
    "OverexcitationLimiter": "Overexcitation limiter", "PLL": "Phase-locked loop",
    "PSS": "Power system stabiliser", "PhasorMeasurement": "Phasor measurement unit",
    "RenAerodynamics": "Wind turbine aerodynamics", "RenExciter": "Electrical control of a converter plant",
    "RenGen": "Converter of a wind, solar or storage plant", "RenGovernor": "Wind turbine drive train",
    "RenMechanical": "Wind turbine mechanics", "RenPitch": "Wind turbine pitch control",
    "RenPlant": "Plant controller of a converter plant", "RenTorque": "Wind turbine torque control",
    "StaticACDC": "AC/DC converter", "StaticGen": "Generator of the power flow", "StaticLoad": "Load",
    "StaticShunt": "Shunt", "SynGen": "Synchronous or induction machine", "TimedEvent": "Event at a set time",
    "TurbineGov": "Turbine and governor", "TurbineLoadController": "Turbine load controller",
    "UnderexcitationLimiter": "Underexcitation limiter", "VoltComp": "Voltage compensator",
}
# The groups that belong to a generating unit, and the end of the key of one.
_UNIT_ROLES: Final = {
    "SynGen": "machine", "Exciter": "exciter", "TurbineGov": "governor", "PSS": "pss",
    "RenGen": "renewable", "RenExciter": "renewable", "RenPlant": "renewable",
}

_KEY_HELP: Final = (
    "The name the rest of the file and TENSA use for this element. Every element has one of "
    "its own, and no two are the same. A new row needs one, such as {example}."
)
_KEY_EXAMPLES: Final = {
    BUSES: "bus:7",
    LINES: "branch:7-8-1 (from bus, to bus, circuit)",
    TRANSFORMERS: "branch:7-8-1 (from bus, to bus, circuit)",
    GENERATORS: "gen:7-1 (bus, ID)",
    LOADS: "load:7-1 (bus, ID)",
    SHUNTS: "shunt:7-1 (bus, ID)",
    DYNAMICS: "gen:7-1/exciter (generator, role)",
}
_CHOICE_WORDS: Final = {"slack": "ref", "reference": "ref"}


# --- columns ---------------------------------------------------------------------------------

Form = Literal[
    "text", "int", "number", "flag", "yesno", "choice", "numbers", "texts", "list",
    "pairs", "cost", "ref", "bus", "free", "start",
]


@dataclass(frozen=True)
class _Column:
    """One column of a sheet: the field it holds, its header and how its cells are written.

    ``into`` is the block of the record the field is in, empty for the record itself.
    """

    field: str
    label: str
    form: Form
    unit: str | None = None
    into: str = ""
    help: str = ""
    required: bool = False
    needed: bool = False
    options: tuple[str, ...] = ()
    aliases: tuple[str, ...] = ()
    #: A number's column whose field can hold a text as well, which is then between quotes.
    texts_too: bool = False

    @property
    def header(self) -> str:
        return self.label if self.unit is None else f"{self.label} ({self.unit})"

    @property
    def place(self) -> tuple[str, str]:
        return self.into, self.field


def _form_of(annotation: Any) -> tuple[Form, tuple[str, ...]]:
    """How a field of the document is written, from its type."""
    if get_origin(annotation) in {Union, types.UnionType}:
        rest = [item for item in get_args(annotation) if item is not type(None)]
        return _form_of(rest[0]) if len(rest) == 1 else ("free", ())
    if get_origin(annotation) is Literal:
        return "choice", tuple(str(item) for item in get_args(annotation))
    simple: dict[Any, Form] = {
        str: "text", int: "int", float: "number", bool: "yesno",
        list[float]: "numbers", list[str]: "texts", dict[str, float]: "pairs",
    }
    return simple.get(annotation, "free"), ()


_BLOCKS: Final[dict[str, type[BaseModel]]] = {"zip": ZipFractions, "cost": CostCurveRecord}


def _in_words(text: str, labels: Mapping[str, str]) -> str:
    """A field's description for someone who sees headers and empty cells, not JSON."""
    text = re.sub(r"^True for\b", "Yes for", re.sub(r"\bnull\b", "empty", text))
    for name, label in labels.items():
        if "_" in name:
            text = re.sub(rf"`*\b{re.escape(name)}\b`*", f'"{label}"', text)
    return text


@lru_cache(maxsize=1)
def _record_columns() -> Mapping[str, tuple[_Column, ...]]:
    """The columns of every sheet that holds records of the document.

    A field of a record that the table of labels misses gets a column under its own name, so
    one that is added to the document is never left out of the file.
    """
    held: dict[str, tuple[_Column, ...]] = {}
    for sheet, model in _MODELS.items():
        rows = [(name, label, unit) for title, name, label, unit in _LABELS if title == sheet]
        named = {name.partition(".")[0] for name, _, _ in rows}
        rows += [(n, n, None) for n in model.model_fields if n not in named and n not in ("op", "more")]
        labels = {name.rpartition(".")[2]: label for name, label, _ in rows}
        labels["base_mva"] = "Base power (sheet System)"
        columns = []
        for name, label, unit in rows:
            into, _, short = name.rpartition(".")
            owner = _BLOCKS.get(into, model)
            if name == "cost.values":
                form: Form = "cost"
                options: tuple[str, ...] = ()
                text = (
                    "For a polynomial curve the coefficients, highest degree first: "
                    "0.11; 5; 150 is 0.11 P^2 + 5 P + 150, in $/h with P in MW. For a "
                    "piecewise curve the points as MW, $/h: 0, 0; 100, 2500; 200, 5600."
                )
                required = False
            elif short == "key":
                form, options, required = "text", (), True
                text = (
                    "The key of the generator, as in the sheet Generators."
                    if sheet == COSTS
                    else _KEY_HELP.format(example=_KEY_EXAMPLES[sheet])
                )
            else:
                info = owner.model_fields[short]
                form, options = _form_of(info.annotation)
                text = _in_words(info.description or "", labels)
                required = info.is_required() and not into
            columns.append(
                _Column(short, label, form, unit, into, text, required, required, options)
            )
        held[sheet] = tuple(columns)
    return held


@lru_cache(maxsize=1)
def _event_columns() -> tuple[_Column, ...]:
    """The columns of the fields an event of TENSA has. Any other field has its own name."""
    columns = []
    for name, label, unit in _EVENT_LABELS:
        info = Disturbance.model_fields[name]
        form: Form = "number" if _form_of(info.annotation)[0] == "number" else "free"
        columns.append(
            _Column(
                name, label, "bus" if name == "bus" else form, unit,
                help=_in_words((info.description or "").replace("``", ""), {}), aliases=(name,),
                texts_too=True,
            )
        )
    return tuple(columns)


_SYSTEM_COLUMNS: Final = (
    _Column("form", "Form", "int", help="The version of this file's form. TENSA writes it.",
            required=True),
    _Column("name", "Name", "text", help="The name of the system.", required=True),
    _Column("base_mva", "Base power", "number", "MVA",
            help="The system base that every per-unit value on the system base is on."),
    _Column("freq_hz", "Frequency", "number", "Hz", help="The nominal frequency."),
    _Column("start", "Load profiles start", "start",
            help="When the load profiles begin, as 2026-01-01T00:00:00."),
    _Column("format", "Source format", "text", into="source",
            help="The format of the file the system came from. Empty for one built in TENSA."),
    _Column("files", "Source files", "texts", into="source",
            help="The files the system came from, the case file first."),
    _Column("sha256", "Source SHA-256", "texts", into="source",
            help="The SHA-256 digest of each source file, in the same order."),
)

def _parameter_column(name: str, item: Mapping[str, Any]) -> _Column:
    """The column of one parameter of the catalogue."""
    needed = bool(item.get("required"))
    text = str(item.get("help") or "").strip().replace("`", "")
    if item["type"] == "reference":
        text = re.sub(r"\s+(idx|index|id)\b", "", re.sub(r"^idx of ", "", text, flags=re.I), flags=re.I)
    text = f"{text[:1].upper()}{text[1:]}" if text else "The catalogue has no description of it."
    if not text.endswith((".", "!", "?")):
        text += "."
    if item["type"] == "reference":
        target = item.get("to")
        to_bus = isinstance(target, str) and kinds_in(target) == ["Bus"]
        text += " Write the number of the bus." if to_bus else " Write the key of the element."
        return _Column(name, f"Connected to: {name}", "bus" if to_bus else "ref", into="refs",
                       help=text, needed=needed, aliases=(name,))
    if item.get("per_unit_of"):
        text += f" Per unit of: {item['per_unit_of']}."
    default = item.get("default")
    if default is not None and default != "":
        text += f" The default of the engines is {default}."
    forms: dict[str, Form] = {"number": "number", "flag": "flag", "text": "text", "list": "list"}
    if item["type"] == "list":
        text += " Several values are written as 1; 2; 3."
    if item["type"] == "flag":
        text += " 1 for on, 0 for off."
    return _Column(name, name, forms[item["type"]], unit_text(item), "params", text,
                   needed=needed, texts_too=True)


# ``u`` and ``name`` of the catalogue are ``in_service`` and ``name`` of the record.
_RECORD_PARAMS: Final = frozenset({"u", "name"})


@cache
def _device_columns(kind: str) -> tuple[_Column, ...]:
    """The columns the sheet of a kind always has."""
    params = [
        _parameter_column(name, item)
        for name, item in kinds()[kind]["params"].items()
        if name not in _RECORD_PARAMS
    ]
    role = _UNIT_ROLES.get(kinds()[kind]["group"])
    example = f"gen:7-1/{role}" if role else f"{kind.lower()}:7-1"
    return (
        _Column("key", "Key", "text", help=_KEY_HELP.format(example=example), required=True,
                needed=True),
        _Column("name", "Name", "text", help="The element's name, when it has one."),
        *(column for column in params if column.into == "refs"),
        *(column for column in params if column.into == "params"),
        _Column("in_service", "In service", "yesno", aliases=("u",),
                help="Whether the element is in service."),
    )


def _constant_column(number: int) -> _Column:
    return _Column(str(number), f"Constant {number}", "free", into="values",
                   help=f"Constant {number} of the record, by its position. TENSA has no name "
                   "for the constants of this kind.")


def column_text(sheet: str, field: str) -> ColumnText:
    """The column of ``sheet`` that holds ``field`` of the document, or a parameter of a kind.

    A field inside a block of the record is ``block.field``, as ``cost.values``. Raises
    ``KeyError`` for a column the sheet does not have.
    """
    columns: Sequence[_Column]
    if sheet == SYSTEM:
        columns = _SYSTEM_COLUMNS
    elif sheet in _record_columns():
        columns = _record_columns()[sheet]
    else:
        columns = _device_columns(sheet)
    for column in columns:
        named = f"{column.into}.{column.field}" if column.into in _BLOCKS else column.field
        if named == field:
            return ColumnText(sheet, column.header, column.label, column.unit, column.help)
    raise KeyError(f"the sheet {sheet} has no column for {field}")


# --- text, numbers and cells -----------------------------------------------------------------

_CELL_LIMIT: Final = 32767
_ROW_LIMIT = 1_048_576
_COLUMN_LIMIT = 16_384
_NOTHING: Final = "[]"
_NONE: Final = "none"
_NO_DETAILS: Final = "(no details)"
_NUMBER = re.compile(r"[+-]?(?:(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?|inf(?:inity)?|nan)", re.I | re.A)
_WHOLE = re.compile(r"0|[1-9]\d{0,14}", re.A)
_KEPT = re.compile(r"\(kept in Notes: (\d+)\)")
# What XML has no place for, a carriage return (which XML turns into a line feed) and the
# escapes a spreadsheet program reads as a character.
_UNSAFE = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\ud800-\udfff\ufffe\uffff]|_(?=x[0-9A-Fa-f]{4}_)")


class _Wrong(ValueError):
    """What is wrong with one cell, and what would be right."""

    def __init__(self, wrong: str, right: str) -> None:
        super().__init__(wrong)
        self.wrong = wrong
        self.right = right


class _NotNatural(Exception):
    """A value its column has no way to show; it goes to the sheet ``Notes``."""


@dataclass(frozen=True)
class _ErrorCell:
    """A cell whose formula ended in an error, such as ``#REF!``."""

    code: str


@dataclass(frozen=True)
class _Formula:
    """A formula. ``cells`` is the range of one that fills several."""

    text: str
    cells: str | None = None


class _Null:
    """A field of an event that was given as null, which an empty cell would not say."""


class _NoDetails:
    """An event that holds nothing."""


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _fits_cell(value: float | int) -> bool:
    """Whether a spreadsheet program keeps a number: it holds every number as a double, and
    takes the ones too small for its full precision for zero."""
    if not math.isfinite(value):
        return True
    try:
        return float(value) == value and (value == 0 or abs(value) >= 2.2250738585072014e-308)
    except OverflowError:
        return False


def _number_of(text: str) -> float | int | None:
    """The number a text is, or None."""
    text = text.strip()
    if not _NUMBER.fullmatch(text):
        return None
    return int(text) if len(text) < 400 and re.fullmatch(r"[+-]?\d+", text) else float(text)


def _number_text(value: float | int) -> str:
    """The shortest text that is read as the same number."""
    return repr(value)


def _item_text(value: float | int) -> str:
    """A number in a list, a whole one without its decimal zero."""
    whole = isinstance(value, float) and value.is_integer() and 0 < abs(value) < 1e15 or value == 0
    return str(int(value)) if whole and math.copysign(1, value) == math.copysign(1, int(value)) else repr(value)


def _units(text: str) -> int:
    """The length of a text as a spreadsheet counts it, in UTF-16 units."""
    return len(text) + sum(1 for letter in text if ord(letter) > 0xFFFF)


def _json(value: Any) -> str:
    """A value as JSON a cell can hold: what XML has no place for is escaped the JSON way, which
    is sound because such characters stand only inside JSON's own quotes."""
    return _UNSAFE.sub(
        lambda found: f"\\u{ord(found.group()):04x}", json.dumps(value, ensure_ascii=False)
    )


def _is_plain(text: str) -> bool:
    """Whether a text can stand in a cell as it is and be read as the same text."""
    return (
        bool(text)
        and text == text.strip()
        and not _UNSAFE.search(text)
        and not (len(text) > 1 and text[0] == text[-1] == '"')
        and not _KEPT.fullmatch(text)
    )


def _write_text(text: str) -> str:
    return text if _is_plain(text) else _json(text)


def _read_text(text: str) -> tuple[str, bool]:
    """The text a cell means, and whether it was between quotes."""
    text = text.strip()
    if len(text) > 1 and text[0] == text[-1] == '"':
        try:
            held = json.loads(text)
        except ValueError:
            return text, False
        if isinstance(held, str):
            return held, True
    return text, False


def _write_item(text: str, *, numbers_too: bool = False, stops: str = ";") -> str:
    """One text of a list. ``numbers_too`` quotes a text that would be read as a number."""
    plain = (
        _is_plain(text)
        and not text.startswith('"')
        and text != _NOTHING
        and not any(stop in text for stop in stops)
        and not (numbers_too and _number_of(text) is not None)
    )
    return text if plain else _json(text)


_DECODER = json.JSONDecoder()


def _read_items(text: str) -> list[tuple[str | None, str]]:
    """The items of ``a; b; c``: the text between quotes when an item starts with one, and
    the rest of the item."""
    items: list[tuple[str | None, str]] = []
    at = 0
    while at < len(text):
        while at < len(text) and text[at].isspace():
            at += 1
        held: str | None = None
        if at < len(text) and text[at] == '"':
            try:
                held, at = _DECODER.raw_decode(text, at)
            except ValueError:
                held = None
        end = text.find(";", at)
        end = len(text) if end < 0 else end
        rest = text[at:end].strip()
        at = end + 1
        if held is None and not rest:
            if at >= len(text):
                break
            raise _Wrong("there is nothing between two semicolons", "Write the list as 1; 2; 3")
        items.append((held, rest))
    if not items:
        raise _Wrong(f"{_shown(text)} is not a list", "Write the list as 1; 2; 3")
    return items


def _texts_of(text: str) -> list[tuple[str, bool]]:
    """The items of a list as texts, each with whether it was quoted."""
    return [
        (held, True)
        if held is not None and not rest
        else (rest if held is None else _json(held) + rest, False)
        for held, rest in _read_items(text)
    ]


def _shown(value: object) -> str:
    """A cell's value in a message."""
    text = value if isinstance(value, str) else repr(value)
    return f'"{text}"' if len(text) <= 60 else f'"{text[:57]}..."'


def _want_number(value: object, *, whole: bool = False) -> float | int:
    """The number of a cell. A number that was typed as text is that number."""
    right = "Write a whole number" if whole else "Write a number with a point for the decimals, such as 1.05"
    number: float | int | None = None
    if isinstance(value, str):
        number = _number_of(value)
    elif _is_number(value):
        number = value  # type: ignore[assignment]
    if number is None:
        raise _Wrong(f"{_shown(value)} is not a number", right)
    if whole:
        if isinstance(number, float) and not number.is_integer():
            raise _Wrong(f"{_shown(value)} is not a whole number", right)
        return int(number)
    try:
        as_float = float(number)
    except OverflowError:
        raise _Wrong(f"{_shown(value)} is too large", right) from None
    return as_float if as_float == number or as_float != as_float else number


def _plain_text(value: object) -> str:
    """The text of a cell of a text column, where a spreadsheet may hold a number."""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


@dataclass(frozen=True)
class _Buses:
    """The buses by number and by key, for the columns that name a bus."""

    key_of: Mapping[int, str]
    number_of: Mapping[str, int]
    #: False when the numbers of the buses could not be read, so that none can be looked up.
    known: bool = True


def _read_free(value: object) -> Any:
    """A cell of a column that can hold anything: a number, yes or no, a text or JSON."""
    if not isinstance(value, str):
        return value
    text, quoted = _read_text(value)
    if quoted:
        return text
    number = _number_of(text)
    if number is not None:
        return number
    if text[:1] in {"[", "{"} or text == "null":
        try:
            return json.loads(text)
        except ValueError:
            return text
    return text


def _same(left: Any, right: Any) -> bool:
    """Equality that tells a text from a number and ``True`` from 1."""
    return type(left) is type(right) and bool(left == right)


def _encode(column: _Column, value: Any, buses: _Buses) -> Any:
    """What the cell of ``value`` holds. Raises ``_NotNatural`` for one the column cannot show."""
    form = column.form
    if isinstance(value, _Null):
        if form != "free":
            raise _NotNatural
        return "null"
    if _is_number(value) and not _fits_cell(value):
        raise _NotNatural
    if isinstance(value, _NoDetails):
        return _NO_DETAILS
    match form:
        case "yesno" if isinstance(value, bool):
            return "yes" if value else "no"
        case "choice" if isinstance(value, str):
            return value
        case "int" | "number" | "flag" if _is_number(value):
            return value
        case "number" | "flag" if isinstance(value, str) and column.texts_too:
            return _json(value)
        case "text" if isinstance(value, str):
            return int(value) if _WHOLE.fullmatch(value) else _write_text(value)
        case "start" if isinstance(value, str):
            return _json(value) if value.casefold() == _NONE else _write_text(value)
        case "numbers" | "texts" | "list" if isinstance(value, list):
            if not value:
                return _NOTHING
            if all(_is_number(item) for item in value):
                return value[0] if len(value) == 1 and _fits_cell(value[0]) else "; ".join(map(_item_text, value))
            if all(isinstance(item, str) for item in value):
                return "; ".join(_write_item(item, numbers_too=form == "list") for item in value)
        case "pairs" if isinstance(value, dict):
            if not value:
                return _NOTHING
            return "; ".join(
                f"{_write_item(name, stops=';=')} = {_item_text(item)}"
                for name, item in value.items()
            )
        case "cost" if isinstance(value, list):
            return "; ".join(", ".join(map(_item_text, point)) for point in value)
        case "ref" | "bus":
            several = value if isinstance(value, list) else [value]
            if not all(isinstance(item, str) for item in several):
                raise _NotNatural
            if isinstance(value, str) or len(value) > 1:
                shown = [
                    str(buses.number_of[item])
                    if form == "bus" and item in buses.number_of
                    else _write_item(item, numbers_too=form == "bus")
                    for item in several
                ]
                alone = shown[0]
                if len(shown) == 1:
                    return int(alone) if _WHOLE.fullmatch(alone) else alone
                return "; ".join(shown)
        case "free":
            if _is_number(value) or isinstance(value, bool):
                return value
            if isinstance(value, str):
                held = _write_text(value)
                if held == _NO_DETAILS:
                    return _json(value)
                return held if _same(_read_free(held), value) else _json(value)
            return _json(value)
        case _:
            pass
    raise _NotNatural


def _decode(column: _Column, value: Any, buses: _Buses) -> Any:
    """The value a cell means in its column. Raises ``_Wrong`` with what would be right."""
    form = column.form
    if isinstance(value, _ErrorCell):
        raise _Wrong(f"the cell holds the error {value.code}", "Write the value itself")
    if isinstance(value, _Formula):
        raise _Wrong(
            "the cell holds a formula and the file has no result for it",
            "Open the file in a spreadsheet program and save it, or write the value itself",
        )
    if isinstance(value, datetime | date | time | timedelta):
        if form == "start" and isinstance(value, datetime | date):
            return value.isoformat()
        raise _Wrong(
            "the spreadsheet program made a date or a time of this cell",
            "Format the cell as text and write it again",
        )
    match form:
        case "yesno":
            word = str(value).strip().casefold()
            if word in {"yes", "true", "1", "1.0", "y"}:
                return True
            if word in {"no", "false", "0", "0.0", "n"}:
                return False
            raise _Wrong(f"{_shown(value)} is neither yes nor no", "Write yes or no")
        case "choice":
            word = str(value).strip().casefold()
            word = word if word in column.options else _CHOICE_WORDS.get(word, word)
            if word not in column.options:
                raise _Wrong(
                    f"{_shown(value)} is not one of the values of this column",
                    f"Write {', '.join(column.options[:-1])} or {column.options[-1]}",
                )
            return word
        case "int":
            return _want_number(value, whole=True)
        case "number" | "flag":
            if isinstance(value, str):
                text, quoted = _read_text(value)
                if quoted and column.texts_too:
                    return text
                if form == "flag" and text.casefold() in {"yes", "no"}:
                    return int(text.casefold() == "yes")
            if form == "flag":
                number = _want_number(int(value) if isinstance(value, bool) else value)
                return int(number) if math.isfinite(number) and number == int(number) else number
            return _want_number(value)
        case "text":
            return _read_text(_plain_text(value))[0]
        case "start":
            text, quoted = _read_text(_plain_text(value))
            return None if text.casefold() == _NONE and not quoted else text
        case "numbers":
            if not isinstance(value, str):
                return [_want_number(value)]
            if value.strip() == _NOTHING:
                return []
            return [_want_number(text) for text, _ in _texts_of(value)]
        case "texts" | "list":
            if form == "list" and _is_number(value):
                return [float(value)]
            text = _plain_text(value).strip()
            if text == _NOTHING:
                return []
            items = _texts_of(text)
            if form == "list" and all(not q and _number_of(t) is not None for t, q in items):
                return [_want_number(item) for item, _ in items]
            return [item for item, _ in items]
        case "pairs":
            text = _plain_text(value).strip()
            if text == _NOTHING:
                return {}
            pairs: dict[str, float] = {}
            for held, rest in _read_items(text):
                name, sign, number_text = rest.partition("=")
                name = held if held is not None else name.strip()
                if not sign or (held is not None and rest[:1] != "=") or name in pairs:
                    raise _Wrong(
                        f"{_shown(text)} is not a list of names and values",
                        "Write each name once with its value, as H = 6.4; D = 0",
                    )
                pairs[name] = _want_number(number_text)
            return pairs
        case "cost":
            if not isinstance(value, str):
                return [[_want_number(value)]]
            return [[_want_number(part) for part in rest.split(",")] for _, rest in _read_items(value)]
        case "ref" | "bus":
            named: list[str] = []
            for text, quoted in _texts_of(_plain_text(value)):
                bus = _number_of(text) if form == "bus" and not quoted else None
                if bus is not None and bus in buses.key_of:
                    named.append(buses.key_of[int(bus)])
                elif bus is None or not buses.known or text in buses.number_of:
                    named.append(text)
                else:
                    raise _Wrong(
                        f"there is no bus {text}",
                        "Write the number of a bus of the sheet Buses",
                    )
            return named[0] if len(named) == 1 else named
        case "free":
            if isinstance(value, str) and value.strip() == _NO_DETAILS:
                return _NoDetails()
            return _read_free(value)


def _squeezed(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _folded(text: str) -> str:
    return _squeezed(text).casefold()


def _split_header(text: str) -> tuple[str, str | None]:
    """A header's label and its unit, the last thing in parentheses."""
    found = re.fullmatch(r"(.*\S)\s*\(([^()]*)\)\s*", text, re.S)
    return (found[1], found[2].strip()) if found else (text.strip(), None)


_UNIT_SAME: Final = {
    "perunit": "pu", "degrees": "deg", "degree": "deg", "°": "deg", "sec": "s", "second": "s",
    "seconds": "s", "hour": "h", "hours": "h", "usd": "$", "mw/minute": "mw/min",
}


def _same_unit(left: str, right: str) -> bool:
    def plain(unit: str) -> str:
        unit = _folded(unit).replace(".", "").replace(",", "")
        return _UNIT_SAME.get(unit, unit)

    return plain(left) == plain(right)


def _find_column(label: str, columns: Sequence[_Column]) -> list[_Column]:
    """The columns a label can mean: the exact ones, else without regard to case and spaces."""
    ways: tuple[Callable[[str], str], ...] = (str, _squeezed, _folded)
    for way in ways:
        found = [c for c in columns if way(label) in {way(name) for name in (c.label, *c.aliases)}]
        if found:
            return found
    return []


# --- sheets by name --------------------------------------------------------------------------

_PART = re.compile(r"(.+), part (\d+)")


@lru_cache(maxsize=1)
def _sheet_names() -> Mapping[str, str]:
    """Every sheet TENSA knows, by its name without case and spaces."""
    names = (*_NETWORK, *_OTHER_SHEETS, *kinds())
    return {_folded(name): name for name in names}


def _known_sheet(title: str) -> tuple[str, int] | None:
    """The sheet of TENSA a title names, and which part of it."""
    found = _PART.fullmatch(title.strip())
    if found and _folded(found[1]) in _sheet_names():
        return _sheet_names()[_folded(found[1])], int(found[2])
    name = _sheet_names().get(_folded(title))
    return None if name is None else (name, 1)


def _part_title(name: str, part: int) -> str:
    return name if part == 1 else f"{name}, part {part}"


def _place(name: str, index: int) -> tuple[str, int]:
    """The sheet and the row of the element at ``index`` of a table."""
    room = _ROW_LIMIT - 1
    return _part_title(name, index // room + 1), index % room + 2


# --- what is wrong with a system -------------------------------------------------------------


@dataclass
class _Row:
    """One row of a table: where it is, the values it holds and the record they make."""

    sheet: str
    row: int
    values: dict[str, Any]
    record: Any = None


@dataclass
class _Found:
    """The rows of a whole system by the name of their sheet, for the checks both ways."""

    rows: dict[str, list[_Row]] = field(default_factory=dict)
    profiles: list[tuple[str, str, SeriesProfile]] = field(default_factory=list)
    events: list[_Row] = field(default_factory=list)
    numbers_known: bool = True


def _header_of(sheet: str, name: str) -> str:
    into, _, short = name.rpartition(".")
    for column in _record_columns()[sheet]:
        if column.place == (into, short):
            return column.header
    raise KeyError(f"{sheet} has no column for {name}")


def _unknown_kind(kind: str) -> str:
    meant = near(kind, kinds())
    return f"Did you mean {meant}?" if meant else "Give the sheet the name of a kind of TENSA's catalogue"


def _check_keys(found: _Found) -> Iterator[Problem]:
    """Keys that are used twice, and bus numbers that are.

    A dynamic model may stand in ``dynamics`` and, with its parameters, among the devices, so
    those two may share a key.
    """
    held: dict[str, list[tuple[str, _Row]]] = {}
    for sheet, rows in found.rows.items():
        if sheet == COSTS:
            continue
        group = "dynamics" if sheet == DYNAMICS else "network" if sheet in _MODELS else "devices"
        for row in rows:
            key = row.values.get("key")
            if not isinstance(key, str):
                continue
            others = held.setdefault(key, [])
            for other_group, other in others:
                if {group, other_group} != {"dynamics", "devices"}:
                    yield Problem(row.sheet, row.row, "Key",
                                  f"the key {_shown(key)} is already that of row {other.row} of the sheet {other.sheet}",
                                  "Give each element a key of its own")
                    break
            others.append((group, row))
    numbers: dict[int, _Row] = {}
    for row in found.rows.get(BUSES, []):
        number = row.values.get("number")
        if number is None:
            continue
        if number in numbers:
            yield Problem(row.sheet, row.row, _header_of(BUSES, "number"),
                          f"the bus number {number} is already that of row {numbers[number].row}",
                          "Give each bus a number of its own")
        else:
            numbers[number] = row


def _check_records(found: _Found) -> Iterator[Problem]:
    """Buses that are not there, limits the wrong way round, shares that do not add up."""
    numbers = {row.values.get("number") for row in found.rows.get(BUSES, [])}
    if found.numbers_known:
        for sheet in (LINES, TRANSFORMERS, GENERATORS, LOADS, SHUNTS):
            for row in found.rows.get(sheet, []):
                for name in ("from_bus", "to_bus", "bus"):
                    number = row.values.get(name)
                    if number is not None and number not in numbers:
                        yield Problem(row.sheet, row.row, _header_of(sheet, name),
                                      f"there is no bus {number}",
                                      "Write the number of a bus of the sheet Buses")
    for row in found.rows.get(BUSES, []):
        low, high = row.values.get("v_min_pu"), row.values.get("v_max_pu")
        if low is not None and high is not None and low > high:
            yield Problem(row.sheet, row.row, _header_of(BUSES, "v_min_pu"),
                          f"the lower limit {low} is above the upper limit {high}",
                          "Write a lower limit that is not above the upper one")
    for row in found.rows.get(LOADS, []):
        shares = row.values.get("zip") or {}
        for name, values in shares.items():
            if len(values) != 3 or not abs(sum(values) - 1.0) <= 1e-6:
                yield Problem(row.sheet, row.row, _header_of(LOADS, f"zip.{name}"),
                              f"{_shown('; '.join(map(str, values)))} is not three shares that add up to 1",
                              "Write the constant impedance, current and power shares, such as 0.3; 0.3; 0.4")
    units = {row.values.get("key") for row in found.rows.get(GENERATORS, [])}
    for row in found.rows.get(DYNAMICS, []):
        held = row.values
        if held.get("unit") is not None and held["unit"] not in units:
            yield Problem(row.sheet, row.row, _header_of(DYNAMICS, "unit"),
                          f"there is no generator {_shown(held['unit'])}",
                          "Write the key of a generator of the sheet Generators")
        values, names = held.get("values"), held.get("names")
        psse = held.get("vocabulary", "psse") == "psse"
        if psse and values is not None and names is not None and len(values) != len(names):
            yield Problem(row.sheet, row.row, _header_of(DYNAMICS, "names"),
                          f"there are {len(names)} names for {len(values)} values",
                          "Write one name for each value, or none at all")
        if not psse and held.get("params") is None:
            yield Problem(row.sheet, row.row, _header_of(DYNAMICS, "params"),
                          f"a model with the names of {held['vocabulary']} has no parameters",
                          "Write them as H = 6.4; D = 0")


def _check_costs(found: _Found) -> Iterator[Problem]:
    """What dispatch and unit commitment would trip over in the operations data."""
    keys = {row.values.get("key") for row in found.rows.get(GENERATORS, [])}
    seen: set[str] = set()
    for row in found.rows.get(COSTS, []):
        key = row.values.get("key")
        if key is not None and (key not in keys or key in seen):
            yield Problem(row.sheet, row.row, "Key",
                          f"the generator {_shown(key)} has a row already" if key in seen
                          else f"there is no generator {_shown(key)}",
                          "Write one row for each generator of the sheet Generators")
        if key is not None:
            seen.add(key)
        low, high = row.values.get("p_min_mw"), row.values.get("p_max_mw")
        if low is not None and high is not None and low > high:
            yield Problem(row.sheet, row.row, _header_of(COSTS, "p_min_mw"),
                          f"the lower limit {low} is above the upper limit {high}",
                          "Write a lower limit that is not above the upper one")
        cost = row.values.get("cost")
        if cost is None:
            continue
        kind, points = cost.get("kind"), cost.get("values") or []
        column = _header_of(COSTS, "cost.values")
        if kind is None:
            yield Problem(row.sheet, row.row, _header_of(COSTS, "cost.kind"),
                          "there is a cost but not what curve it is",
                          "Write polynomial or piecewise")
        elif kind == "polynomial" and (not points or any(len(point) != 1 for point in points)):
            yield Problem(row.sheet, row.row, column,
                          "a polynomial cost needs its coefficients",
                          "Write them highest degree first with a point for the decimals, as 0.11; 5; 150")
        elif kind == "piecewise" and (
            len(points) < 2
            or any(len(point) != 2 for point in points)
            or any(not a[0] < b[0] for a, b in zip(points, points[1:], strict=False))
        ):
            yield Problem(row.sheet, row.row, column,
                          "a piecewise cost needs two or more points with rising MW",
                          "Write them as MW, $/h: 0, 0; 100, 2500; 200, 5600")


def _check_series(found: _Found) -> Iterator[Problem]:
    keys = {row.values.get("key") for row in found.rows.get(LOADS, [])}
    seen: set[str] = set()
    for sheet, header, profile in found.profiles:
        name = profile.applies_to
        if name != "*" and name not in keys:
            yield Problem(sheet, 1, header, f"there is no load {_shown(name)}",
                          "Write the key of a load of the sheet Loads, or All loads")
        if name in seen:
            yield Problem(sheet, 1, header, "there is a profile for it already",
                          "Keep one column for each load")
        seen.add(name)
        for index, factor in enumerate(profile.factors):
            if not factor >= 0:
                yield Problem(*_place(PROFILES, index), header,
                              f"the factor {factor} is not zero or more",
                              "Write what the load is multiplied by, such as 0.85")


def _check_devices(found: _Found) -> Iterator[Problem]:
    """Kinds the catalogue does not have, and connections to an element that is not there or is
    of another kind than the one that goes there."""
    keys = {
        row.values.get("key") for name, rows in found.rows.items() if name != COSTS for row in rows
    }
    buses = {
        row.values.get("key")
        for name in (BUSES, "Bus")
        for row in found.rows.get(name, [])
    }
    is_a: dict[Any, tuple[frozenset[str], str]] = {}
    for sheet, rows in found.rows.items():
        of_the_network = NETWORK_KINDS.get(_LISTS.get(sheet, ""))
        for row in rows:
            if of_the_network is not None:
                is_a[row.values.get("key")] = (of_the_network[0], f"a {of_the_network[1]}")
            elif sheet in kinds():
                is_a[row.values.get("key")] = (frozenset({sheet}), f"of the kind {sheet}")
    for sheet, rows in found.rows.items():
        if sheet in _MODELS:
            continue
        if sheet not in kinds():
            for row in rows:
                yield Problem(row.sheet, row.row, "Key",
                              f"{_shown(row.values.get('key'))} is of the kind {_shown(row.record.kind)}, which TENSA does not have",
                              _unknown_kind(row.record.kind))
            continue
        columns = {column.field: column for column in _device_columns(sheet) if column.into == "refs"}
        for row in rows:
            for name, held in (row.values.get("refs") or {}).items():
                column = columns.get(name)
                to_bus = column is not None and column.form == "bus"
                for key in held if isinstance(held, list) else [held]:
                    if key in (buses if to_bus else keys) or (to_bus and not found.numbers_known):
                        allowed, expected = expected_kinds(sheet, name, row.values.get("params") or {})
                        if allowed and key in is_a and not allowed & is_a[key][0]:
                            yield Problem(
                                row.sheet, row.row, column.header if column else f"Connected to: {name}",
                                f"{_shown(key)} is {is_a[key][1]}", f"Write the key of {expected}",
                            )
                        continue
                    yield Problem(
                        row.sheet, row.row, column.header if column else f"Connected to: {name}",
                        f"there is no {'bus' if to_bus else 'element'} {_shown(key)}",
                        "Write the number of a bus of the sheet Buses" if to_bus
                        else "Write the key of an element of this file, as its first column has it",
                    )
    for row in found.events:
        bus = row.values.get("bus")
        if isinstance(bus, str) and bus not in buses and found.numbers_known:
            yield Problem(row.sheet, row.row, "Bus", f"there is no bus {_shown(bus)}",
                          "Write the number of a bus of the sheet Buses")


def _check(found: _Found) -> list[Problem]:
    """Every problem of a system as a whole."""
    checks = (_check_keys, _check_records, _check_costs, _check_series, _check_devices)
    return [problem for check in checks for problem in check(found)]


def _cost_values(cost: CostCurveRecord) -> list[list[float]]:
    """The one list of a cost curve: single numbers for a polynomial, pairs for points."""
    if cost.kind == "polynomial":
        return [[value] for value in cost.coefficients or []]
    return [list(point) for point in cost.points or []]


def _values_of(sheet: str, record: Any) -> dict[str, Any]:
    """A record as the rows of its sheet hold it."""
    values = {name: getattr(record, name) for name in type(record).model_fields}
    if sheet == LOADS and record.zip is not None:
        values["zip"] = {"p": record.zip.p, "q": record.zip.q}
    if sheet == COSTS and record.cost is not None:
        cost = record.cost
        values["cost"] = {
            "kind": cost.kind, "values": _cost_values(cost),
            "startup_usd": cost.startup_usd, "shutdown_usd": cost.shutdown_usd,
        }
    values.pop("op", None)
    return values


def _found_in(document: CaseDocument) -> _Found:
    """The rows a document will have."""
    found = _Found()

    def lay(sheet: str, held: Iterable[tuple[dict[str, Any], Any]]) -> None:
        found.rows[sheet] = [
            _Row(*_place(sheet, index), values, record)
            for index, (values, record) in enumerate(held)
        ]

    for sheet, name in _LISTS.items():
        lay(sheet, [(_values_of(sheet, record), record) for record in getattr(document, name)])
    lay(COSTS, [
        ({"key": g.key} | (_values_of(COSTS, g.op) if g.op else {}), g.op)
        for g in document.generators
    ])
    by_kind: dict[str, list[DeviceRecord]] = {}
    for device in document.devices:
        by_kind.setdefault(device.kind, []).append(device)
    for kind, devices in by_kind.items():
        lay(kind if kind in kinds() else f"kind {kind}", [
            (
                {
                    "key": d.key, "name": d.name, "in_service": d.in_service,
                    "refs": d.refs, "params": d.params, "values": d.values,
                },
                d,
            )
            for d in devices
        ])
    if document.series is not None:
        found.profiles = [
            (PROFILES, _profile_header(document, profile), profile)
            for profile in document.series.load
        ]
    found.events = [
        _Row(*_place(EVENTS, index), dict(event)) for index, event in enumerate(document.events)
    ]
    return found


def _profile_header(document: CaseDocument, profile: SeriesProfile) -> str:
    """The header of a load profile: the load, and how far apart its factors are."""
    label = _write_text(profile.applies_to)
    if profile.applies_to == "*" and all(_folded(x.key) != "allloads" for x in document.loads):
        label = "All loads"
    step = profile.resolution_s
    shown = str(int(step)) if step.is_integer() and step < 1e15 else repr(step)
    return f"{label} (every {shown} s)"


# --- what a person added to the file ---------------------------------------------------------


def _own_value(value: Any) -> Any:
    """A cell of a sheet TENSA does not know, as JSON can hold it."""
    if isinstance(value, _ErrorCell):
        return {"error": value.code}
    if isinstance(value, _Formula):
        return {"formula": value.text} | ({"range": value.cells} if value.cells else {})
    if isinstance(value, datetime | date):
        return {"date": value.isoformat()}
    if isinstance(value, time):
        return {"time": value.isoformat()}
    if isinstance(value, timedelta):
        return {"duration_s": value.total_seconds()}
    return value


def _own_cell(value: Any) -> Any:
    """The inverse of ``_own_value``. Raises ``_NotNatural`` for what no cell brings back."""
    if isinstance(value, bool) or (
        _is_number(value) and math.isfinite(value) and _fits_cell(value)
    ):
        return value
    if isinstance(value, str) and value and not _UNSAFE.search(value) and _units(value) <= _CELL_LIMIT:
        return value
    if isinstance(value, dict) and set(value) == {"formula", "range"}:
        held, cells = value["formula"], value["range"]
        if (
            isinstance(_own_cell({"formula": held}), _Formula)
            and isinstance(cells, str)
            and re.fullmatch(r"[A-Z]{1,3}[1-9]\d{0,6}(:[A-Z]{1,3}[1-9]\d{0,6})?", cells)
        ):
            return _Formula(held, cells)
    if isinstance(value, dict) and len(value) == 1:
        [(name, held)] = value.items()
        made: Any = None
        try:
            if name == "error" and isinstance(held, str) and re.fullmatch(r"#[A-Z0-9/!?_]+", held):
                made = _ErrorCell(held)
            elif name == "formula" and isinstance(held, str) and re.match(r"=.", held):
                made = None if _UNSAFE.search(held) or _units(held) > 8192 else _Formula(held)
            elif name == "date" and isinstance(held, str):
                made = datetime.fromisoformat(held)
                made = made if made.year > 1900 and not made.microsecond and not made.tzinfo else None
            elif name == "time" and isinstance(held, str):
                made = time.fromisoformat(held)
                made = made if not made.microsecond and not made.tzinfo else None
            elif name == "duration_s" and _is_number(held) and float(held).is_integer():
                made = timedelta(seconds=held) if 0 <= held < 1e9 else None
        except ValueError:
            made = None
        if made is not None and _own_value(made) == value:
            return made
    raise _NotNatural


def _merged(left: Any, right: Any) -> Any:
    """Two nested mappings as one."""
    if not isinstance(left, dict) or not isinstance(right, dict):
        return right
    return left | {
        name: _merged(left[name], item) if name in left else item for name, item in right.items()
    }


@dataclass
class _Own:
    """What a person added to the file: sheets, columns of TENSA's sheets, and properties."""

    sheets: dict[str, dict[str, Any]] = field(default_factory=dict)
    columns: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)
    properties: dict[str, Any] = field(default_factory=dict)

    def held(self) -> dict[str, Any]:
        parts = {"sheets": self.sheets, "columns": self.columns, "properties": self.properties}
        return {name: part for name, part in parts.items() if part}

    def names(self) -> dict[str, Any]:
        """What there is, without its contents."""
        return {
            "sheets": list(self.sheets),
            "columns": {sheet: list(columns) for sheet, columns in self.columns.items()},
            "properties": list(self.properties),
        }


_ADDRESS = re.compile(r"([A-Z]{1,3})([1-9]\d{0,6})")


def _own_cells(held: Any) -> bool:
    """Whether every value of a mapping can be written to a cell and read back the same."""
    if not isinstance(held, dict):
        return False
    try:
        for name, value in held.items():
            _own_cell(value)
            if not isinstance(name, str):
                return False
    except _NotNatural:
        return False
    return True


def _is_own_sheet(title: Any, cells: Any) -> bool:
    """Whether a kept sheet can be written as one and be read back as one TENSA does not know."""
    from openpyxl.utils import column_index_from_string

    if not isinstance(title, str) or not _own_cells(cells):
        return False
    if not re.fullmatch(r"[^\[\]:*?/\\]{1,31}", title) or title.strip("' \t\n") != title:
        return False
    if _UNSAFE.search(title) or _units(title) > 31 or _known_sheet(title) is not None:
        return False
    for address, value in cells.items():
        parts = _ADDRESS.fullmatch(address)
        if not parts or int(parts[2]) > 1_048_576 or len(parts[1]) == 3 and parts[1] > "XFD":
            return False
        if column_index_from_string(parts[1]) > 16_384:
            return False
        if parts[2] == "1" and isinstance(value, str) and _folded(value) == "key":
            return False
    return True


def _split_own(held: Any, rows_of: Callable[[str], tuple[set[str], Callable[[str], bool]] | None]) -> tuple[_Own, list[Any]]:
    """What of ``ext["workbook"]`` has a place in the file, and what is left for JSON.

    ``rows_of`` gives the keys of the rows of a sheet and whether a header is unknown to it.
    What is left is a list of one, or empty when nothing is.
    """
    own = _Own()
    if not isinstance(held, dict) or not held:
        return own, [held]
    left: dict[str, Any] = {}
    for part, items in held.items():
        if part not in {"sheets", "columns", "properties"} or not isinstance(items, dict) or not items:
            left[part] = items
            continue
        for name, item in items.items():
            if part == "sheets":
                taken = {_folded(title) for title in own.sheets} | {t.casefold() for t in own.sheets}
                if _is_own_sheet(name, item) and _folded(name) not in taken:
                    own.sheets[name] = item
                else:
                    left.setdefault(part, {})[name] = item
            elif part == "properties":
                plain = isinstance(name, str) and _is_plain(name) and _units(name) <= _CELL_LIMIT
                known = _find_column(_split_header(name)[0], _SYSTEM_COLUMNS) if plain else True
                if known or not _own_cells({name: item}):
                    left.setdefault(part, {})[name] = item
                else:
                    own.properties[name] = item
            else:
                table = rows_of(name)
                if table is None or not isinstance(item, dict) or not item:
                    left.setdefault(part, {})[name] = item
                    continue
                keys, unknown = table
                for header, cells in item.items():
                    if (
                        isinstance(header, str) and _is_plain(header) and unknown(header)
                        and _units(header) <= 255 and _own_cells(cells) and set(cells) <= keys
                    ):
                        own.columns.setdefault(name, {})[header] = cells
                    else:
                        left.setdefault(part, {}).setdefault(name, {})[header] = cells
    return own, [left] if left else []


# --- the headers of a sheet of devices -------------------------------------------------------

_DYNAMIC_HEADER = re.compile(r"(connected\s*to|parameter)\s*:\s*(.+)", re.I | re.S)
_CONSTANT = re.compile(r"constant\s*([1-9]\d{0,4})", re.I | re.A)


def _extra_column(into: Literal["refs", "params"], name: str, kind: str) -> _Column:
    """The column of a connection or parameter the catalogue does not have for the kind."""
    taken = {column.field.casefold() for column in _device_columns(kind)} | {"u"}
    plain = re.fullmatch(r"\w+", name) and name.casefold() not in taken and not _UNSAFE.search(name)
    shown = name if plain else _json(name)
    prefix = "Connected to" if into == "refs" else "Parameter"
    what = "connection" if into == "refs" else "parameter"
    return _Column(name, f"{prefix}: {shown}", "ref" if into == "refs" else "free", into=into,
                   help=f"A {what} that TENSA's catalogue does not have for {kind}. It is kept as it was given.")


# The kinds of the catalogue whose names the further parameters of a network element are.
_MORE_KINDS: Final = {
    BUSES: ("Bus",), LINES: ("Line",), TRANSFORMERS: ("Line",), GENERATORS: ("PV", "Slack"),
    LOADS: ("PQ",), SHUNTS: ("Shunt",),
}


def _more_column(sheet: str, name: str) -> _Column:
    """The column of a parameter of a network element that its record has no field for."""
    for kind in _MORE_KINDS[sheet]:
        item = kinds()[kind]["params"].get(name)
        if item is not None and item["type"] != "reference":
            column = _parameter_column(name, item)
            return replace(column, label=f"Parameter: {name}", form="free", into="more", needed=False)
    shown = name if re.fullmatch(r"\w+", name) and not _UNSAFE.search(name) else _json(name)
    return _Column(name, f"Parameter: {shown}", "free", into="more",
                   help="A parameter that TENSA has no column for. It is kept as it was given.")


def _record_header(sheet: str, header: str) -> list[_Column]:
    """The columns of a network sheet a header can mean."""
    found = _DYNAMIC_HEADER.fullmatch(header.strip())
    if sheet not in _MORE_KINDS or not found or found[1][0] in "cC":
        return _find_column(_split_header(header)[0], _record_columns()[sheet])
    name, quoted = _read_text(found[2])
    return [_more_column(sheet, name if quoted else _split_header(name)[0])]


def _device_header(kind: str, header: str) -> list[_Column]:
    """The columns of the sheet of ``kind`` a header can mean."""
    constant = _CONSTANT.fullmatch(header.strip())
    if constant:
        return [_constant_column(int(constant[1]))]
    found = _DYNAMIC_HEADER.fullmatch(header.strip())
    columns = _device_columns(kind)
    if not found:
        return _find_column(_split_header(header)[0], columns)
    into: Literal["refs", "params"] = "refs" if found[1][0] in "cC" else "params"
    name, quoted = _read_text(found[2])
    if not quoted:
        name = _split_header(name)[0]
        held = _find_column(name, [replace(c, label=c.field) for c in columns if c.into == into])
        if held:
            return [column for column in columns if column.place in {c.place for c in held}]
    return [_extra_column(into, name, kind)]


def _event_header(header: str) -> list[_Column]:
    """The column of the events a header means. A name TENSA does not know is a detail of the
    event under that name."""
    name, quoted = _read_text(header)
    if not quoted:
        found = _find_column(_split_header(name)[0], _event_columns())
        if found:
            return found
    return [_Column(name, header.strip(), "free", help="A detail of the event, kept under this name.")]


def _event_column(name: str) -> _Column:
    """The column a field of an event is written to."""
    for column in _event_columns():
        if column.field == name:
            return column
    plain = _is_plain(name) and not _find_column(_split_header(name)[0], _event_columns())
    return _Column(name, name if plain else _json(name), "free",
                   help="A detail of the event, kept under this name.")


# --- writing ---------------------------------------------------------------------------------

_DARK, _LIGHT, _NEED, _GREY = "1F3864", "D9E2F3", "FFE699", "F2F2F2"
_TABS: Final = {"info": "7F7F7F", "network": "2F5597", "kind": "548235", "time": "C55A11"}


class _Paint:
    """The looks of the cells. A style is made once and its number copied to each cell."""

    def __init__(self, book: Any) -> None:
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

        side = Side(style="thin", color="BFBFBF")
        thin = Border(left=side, right=side, top=side, bottom=side)
        wrapped = Alignment(wrap_text=True, vertical="center", horizontal="left")
        top = Alignment(wrap_text=True, vertical="top")
        # A text beside a column of numbers, which stand at its left edge, needs a gap.
        apart = Alignment(horizontal="left", indent=1)
        scratch = book.create_sheet("styles")

        def style(row: int, **looks: Any) -> Any:
            cell = scratch.cell(row=row, column=1)
            for name, look in looks.items():
                setattr(cell, name, look)
            return cell._style

        def fill(colour: str) -> Any:
            return PatternFill("solid", start_color=colour, end_color=colour)

        self.styles = {
            "dark": style(1, font=Font(bold=True, color="FFFFFF"), fill=fill(_DARK),
                          alignment=wrapped, border=thin),
            "light": style(2, font=Font(bold=True, color=_DARK), fill=fill(_LIGHT),
                           alignment=wrapped, border=thin),
            "text": style(3, number_format="@", alignment=apart),
            "word": style(14, alignment=apart),
            "need": style(4, fill=fill(_NEED), border=thin),
            "need text": style(5, fill=fill(_NEED), border=thin, number_format="@"),
            "grey": style(6, font=Font(color="595959"), alignment=top),
            "wrap": style(7, alignment=top),
            "title": style(8, font=Font(bold=True, size=16, color=_DARK)),
            "bold": style(9, font=Font(bold=True), alignment=Alignment(vertical="top")),
            "link": style(10, font=Font(color="0563C1", underline="single"),
                          alignment=Alignment(vertical="top")),
            "wrap text": style(11, alignment=top, number_format="@"),
            "own header": style(12, font=Font(bold=True, color="595959"), fill=fill(_GREY),
                                alignment=wrapped, border=thin),
            "left": style(13, alignment=Alignment(horizontal="left", vertical="top")),
        }
        book.remove(scratch)

    def put(self, cell: Any, look: str) -> None:
        cell._style = copy(self.styles[look])


def _set_cell(cell: Any, value: Any) -> None:
    """Write a value so that it is read back as it is.

    openpyxl writes a number with 16 digits, turns a text that begins with ``=`` into a formula
    and cuts a text off at the longest a cell may hold, so the type is set here. ``repr`` of a
    number is the shortest text that reads as the same number.
    """
    if value is None:
        return
    if isinstance(value, _ErrorCell):
        cell._value, cell.data_type = value.code, "e"
    elif isinstance(value, _Formula):
        from openpyxl.worksheet.formula import ArrayFormula

        shown = ArrayFormula(value.cells, value.text) if value.cells else value.text
        cell._value, cell.data_type = shown, "f"
    elif isinstance(value, str):
        if _units(value) > _CELL_LIMIT:
            raise _NotNatural
        cell._value, cell.data_type = value, "s"
        if value[:1] in {"=", "+", "-", "@"}:
            cell.quotePrefix = True
    elif _is_number(value):
        if math.isfinite(value):
            cell._value, cell.data_type = _number_text(value), "n"
        else:
            cell._value, cell.data_type = _number_text(value), "s"
    else:
        cell.value = value


def _shown_length(value: Any) -> int:
    """About how wide a value is drawn."""
    if value is None:
        return 0
    if isinstance(value, float):
        return len(f"{value:.6g}")
    if isinstance(value, _Formula):
        return 10
    return max((len(line) for line in str(value).split("\n")), default=0)


class _Writer:
    """One workbook in the making."""

    def __init__(self, document: CaseDocument, readiness: Sequence[AnalysisReadiness]) -> None:
        from openpyxl import Workbook

        self.document = document
        self.readiness = readiness
        self.book = Workbook()
        self.book.remove(self.book.active)
        self.paint = _Paint(self.book)
        self.kept: list[tuple[str, Any]] = []
        self.buses = _Buses(
            {bus.number: bus.key for bus in document.buses},
            {bus.key: bus.number for bus in document.buses},
        )
        self.found = _found_in(document)
        self.needs: dict[tuple[str, tuple[str, str]], list[str]] = {}
        #: The rows of each such column that wait for a value; ``None`` for all of them.
        self.needed_on: dict[tuple[str, tuple[str, str]], set[str] | None] = {}
        self.wanted: set[str] = set()
        self._read_needs()
        self.own = _Own()
        self.own_left: list[Any] = []
        if "workbook" in document.ext:
            self.own, self.own_left = _split_own(document.ext["workbook"], self._rows_of)
        self.wanted |= set(self.own.columns)

    # What the analyses ask for, and what a person added

    def _read_needs(self) -> None:
        """The columns the analyses that are not ready wait for."""
        for item in self.readiness:
            waits = item.sheet and not item.ready and not item.note
            known = _known_sheet(item.sheet or "") if waits else None
            if known is None:
                continue
            sheet = known[0]
            self.wanted.add(sheet)
            if item.column is None or sheet in {README, ANALYSES, NOTES, PROFILES}:
                continue
            columns: Sequence[_Column]
            if sheet == SYSTEM:
                columns = _SYSTEM_COLUMNS
            elif sheet == EVENTS:
                columns = _event_columns()
            elif sheet in kinds():
                columns = _device_columns(sheet)
            else:
                columns = _record_columns()[sheet]
            label = _split_header(item.column)[0]
            found = _find_column(label, columns) or [c for c in columns if c.field == item.column.strip()]
            for column in found[:1]:
                place = (sheet, column.place)
                labels = self.needs.setdefault(place, [])
                if item.label not in labels:
                    labels.append(item.label)
                before = self.needed_on.setdefault(place, set())
                if item.keys is None or before is None:
                    self.needed_on[place] = None
                else:
                    before |= item.keys

    def _own_names(self) -> dict[str, Any]:
        """What a person added, without the columns that are TENSA's."""
        names = self.own.names()
        columns = {
            sheet: left
            for sheet, headers in names["columns"].items()
            if (left := [header for header in headers if header not in _OURS])
        }
        return names | {"columns": columns}

    def _rows_of(self, sheet: str) -> tuple[set[str], Callable[[str], bool]] | None:
        """The keys of a sheet's rows and what it does not know, for the columns of a person."""
        rows = self.found.rows.get(sheet, [])
        if sheet in _record_columns():
            columns = _record_columns()[sheet]
            return {row.values["key"] for row in rows}, (
                lambda header: not _find_column(_split_header(header)[0], columns)
            )
        if sheet in kinds():
            return {row.values["key"] for row in rows}, (
                lambda header: not _device_header(sheet, header)
            )
        return None

    # Tables

    def _cell_value(self, sheet: str, key: str, column: _Column, value: Any) -> Any:
        """What goes into the cell, or the number under which ``Notes`` keeps the value."""
        try:
            held = _encode(column, value, self.buses)
            if isinstance(held, str) and _units(held) > _CELL_LIMIT:
                raise _NotNatural
        except _NotNatural:
            if sheet == NOTES:
                raise
            where = f"{sheet}, {key}, {column.label}"
            self.kept.append((where if len(where) < 200 else f"{where[:200]}...", None if isinstance(value, _Null) else value))
            return f"(kept in Notes: {len(self.kept)})"
        return held

    def _comment(self, cell: Any, text: str) -> None:
        from openpyxl.comments import Comment

        lines = sum(len(part) // 44 + 1 for part in text.split("\n"))
        cell.comment = Comment(text, "TENSA", width=320, height=24 + 18 * lines)

    def _table(self, name: str, columns: Sequence[_Column], rows: Sequence[tuple[str, dict[str, Any]]],
               tab: str) -> None:
        """Write one table, over several sheets when it has more rows than a sheet can hold."""
        own = self.own.columns.get(name, {})
        if len(columns) + len(own) > _COLUMN_LIMIT:
            raise WorkbookError([Problem(
                name, None, None, f"it would need {len(columns) + len(own)} columns",
                f"A sheet can hold {_COLUMN_LIMIT}",
            )])
        room = _ROW_LIMIT - 1
        for part in range(max(1, math.ceil(len(rows) / room))):
            sheet = self.book.create_sheet(_part_title(name, part + 1))
            sheet.sheet_properties.tabColor = _TABS[tab]
            self._fill_table(sheet, name, columns, rows[part * room:(part + 1) * room], own)

    def _fill_table(self, sheet: Any, name: str, columns: Sequence[_Column],
                    rows: Sequence[tuple[str, dict[str, Any]]], own: Mapping[str, Mapping[str, Any]]) -> None:
        from openpyxl.utils import get_column_letter

        for index, column in enumerate(columns, 1):
            needed_by = self.needs.get((name, column.place), [])
            needed_on = self.needed_on.get((name, column.place))
            texts = [column.help]
            if column.required:
                texts.append("Every row needs it.")
            elif column.needed:
                texts.append("The element cannot be used without it.")
            if column.options:
                texts.append(f"One of: {', '.join(column.options)}.")
            if needed_by:
                texts.append(f"Needed for: {', '.join(needed_by)}.")
            cell = sheet.cell(row=1, column=index)
            _set_cell(cell, column.header)
            self.paint.put(cell, "dark" if column.required or column.needed else "light")
            self._comment(cell, "\n".join(text for text in texts if text))
            textual = column.form in {"text", "texts", "ref", "bus", "pairs", "cost", "numbers", "list"}
            letter = get_column_letter(index)
            dimension = sheet.column_dimensions[letter]
            if textual:
                dimension.number_format = "@"
            widest = 0
            for line, (key, values) in enumerate(rows, 2):
                block = values.get(column.into) if column.into else values
                value = None if block is None else block.get(column.field)
                if value is None:
                    if needed_by and (needed_on is None or key in needed_on):
                        self.paint.put(sheet.cell(row=line, column=index), "need text" if textual else "need")
                    continue
                held = self._cell_value(name, key, column, value)
                cell = sheet.cell(row=line, column=index)
                if textual:
                    self.paint.put(cell, "text")
                elif isinstance(held, str):
                    self.paint.put(cell, "word")
                _set_cell(cell, held)
                widest = max(widest, _shown_length(held))
            if needed_by and not rows:
                self.paint.put(sheet.cell(row=2, column=index), "need text" if textual else "need")
            dimension.width = self._width(column.header, widest)
            self._choices(sheet, column, letter)
        for index, (header, cells) in enumerate(own.items(), len(columns) + 1):
            cell = sheet.cell(row=1, column=index)
            _set_cell(cell, header)
            self.paint.put(cell, "own header")
            self._comment(
                cell, _OURS.get(header, "A column of your own. TENSA keeps it and makes no use of it.")
            )
            for line, (key, _) in enumerate(rows, 2):
                if key in cells:
                    _set_cell(sheet.cell(row=line, column=index), _own_cell(cells[key]))
            widest = max((_shown_length(value) for value in cells.values()), default=0)
            sheet.column_dimensions[get_column_letter(index)].width = self._width(header, widest)
        self._finish(sheet, len(columns) + len(own), len(rows) + 1)

    @staticmethod
    def _width(header: str, widest: int) -> float:
        """Wide enough for the values, for the longest word of the header and for the header in
        two lines, with room for the button of the filter."""
        word = max((len(part) for part in header.split()), default=0)
        return min(max(10, widest + 4, word + 5, len(header) / 2 + 6), 48)

    def _choices(self, sheet: Any, column: _Column, letter: str) -> None:
        """A list to pick from, where a column takes only certain words."""
        from openpyxl.worksheet.datavalidation import DataValidation

        options = ("yes", "no") if column.form == "yesno" else column.options
        if options:
            rule = DataValidation(type="list", formula1=f'"{",".join(options)}"', allow_blank=True,
                                  showErrorMessage=True, errorTitle=column.label,
                                  error=f"Write one of: {', '.join(options)}")
            rule.add(f"{letter}2:{letter}{_ROW_LIMIT}")
            sheet.add_data_validation(rule)

    @staticmethod
    def _finish(sheet: Any, columns: int, rows: int) -> None:
        """Freeze the header and the first column, and put a filter on the table."""
        from openpyxl.utils import get_column_letter

        sheet.freeze_panes = "B2"
        sheet.row_dimensions[1].height = 36
        if columns:
            sheet.auto_filter.ref = f"A1:{get_column_letter(columns)}{max(rows, 1)}"

    # The sheets, in the order a reader meets them

    def write(self) -> Any:
        """The whole workbook. ``Read me`` is written last and put first: it lists the others."""
        document = self.document
        self._system()
        for sheet in _NETWORK:
            self._records(sheet, "network")
        if COSTS in self.wanted or any(g.op is not None for g in document.generators):
            self._costs()
        order = list(dict.fromkeys(device.kind for device in document.devices))
        order += sorted(name for name in self.wanted if name in kinds() and name not in order)
        for kind in order:
            self._devices(kind)
        if document.dynamics or DYNAMICS in self.wanted:
            self._records(DYNAMICS, "kind")
        if PROFILES in self.wanted or (document.series is not None and document.series.load):
            self._profiles()
        if document.events or EVENTS in self.wanted:
            self._events()
        self._analyses()
        self._notes()
        self._own_sheets()
        self._read_me()
        return self.book

    def _records(self, sheet: str, tab: str) -> None:
        rows = [(row.values["key"], row.values) for row in self.found.rows[sheet]]
        more = dict.fromkeys(name for _, values in rows for name in values.get("more") or {})
        columns = _record_columns()[sheet]
        extra = [_more_column(sheet, name) for name in more]
        self._table(sheet, [*columns[:-1], *extra, columns[-1]], rows, tab)

    def _costs(self) -> None:
        """One row for each generator, so that the ones with no data yet can be filled in."""
        rows = []
        for row in self.found.rows[COSTS]:
            values = dict(row.values)
            if row.record is not None and all(v is None for k, v in values.items() if k != "key"):
                values["cost"] = {"kind": _NONE}
            rows.append((values["key"], values))
        self._table(COSTS, _record_columns()[COSTS], rows, "time")

    def _devices(self, kind: str) -> None:
        rows = self.found.rows.get(kind, [])
        columns = _device_columns(kind)
        held = {column.place for column in columns}
        extra: dict[tuple[str, str], _Column] = {}
        longest = 0
        laid = []
        for row in rows:
            values = dict(row.values)
            for into in ("refs", "params"):
                for name in values[into]:
                    if (into, name) not in held:
                        extra.setdefault((into, name), _extra_column(into, name, kind))
            constants = values["values"]
            if constants is not None:
                longest = max(longest, len(constants), 1)
                values["values"] = (
                    {str(i): value for i, value in enumerate(constants, 1)} if constants else {"1": []}
                )
            laid.append((values["key"], values))
        refs = [column for column in extra.values() if column.into == "refs"]
        params = [column for column in extra.values() if column.into == "params"]
        last_ref = max((i for i, c in enumerate(columns) if c.into == "refs"), default=1) + 1
        self._table(
            kind,
            [
                *columns[:last_ref], *refs, *columns[last_ref:-1], *params,
                *(_constant_column(number) for number in range(1, longest + 1)), columns[-1],
            ],
            laid, "kind",
        )

    def _system(self) -> None:
        document = self.document
        series = document.series
        source = document.source
        start: Any = None if series is None else series.start
        values: dict[str, Any] = {
            "form": document.tensa_case, "name": document.name, "base_mva": document.base_mva,
            "freq_hz": document.freq_hz, "start": start,
            "source": None if source is None else {
                "format": source.format, "files": source.files, "sha256": source.sha256,
            },
        }
        sheet = self.book.create_sheet(SYSTEM)
        sheet.sheet_properties.tabColor = _TABS["info"]
        for index, header in enumerate(("Property", "Value", "Meaning"), 1):
            cell = sheet.cell(row=1, column=index)
            _set_cell(cell, header)
            self.paint.put(cell, "dark" if index < 3 else "own header")
        for line, column in enumerate(_SYSTEM_COLUMNS, 2):
            block = values.get(column.into) if column.into else values
            value = None if block is None else block.get(column.field)
            label, cell, meaning = (sheet.cell(row=line, column=i) for i in (1, 2, 3))
            _set_cell(label, column.header)
            self.paint.put(label, "bold")
            needed_by = self.needs.get((SYSTEM, column.place), [])
            textual = column.form in {"text", "texts", "start"}
            self.paint.put(cell, "wrap text" if textual else "left")
            if value is not None:
                _set_cell(cell, self._cell_value(SYSTEM, column.label, column, value))
            elif column.field == "start" and series is not None and not series.load:
                _set_cell(cell, _NONE)
            elif needed_by:
                self.paint.put(cell, "need text" if textual else "need")
            text = column.help + (f" Needed for: {', '.join(needed_by)}." if needed_by else "")
            _set_cell(meaning, text)
            self.paint.put(meaning, "grey")
        for line, (name, value) in enumerate(self.own.properties.items(), len(_SYSTEM_COLUMNS) + 2):
            _set_cell(sheet.cell(row=line, column=1), name)
            _set_cell(sheet.cell(row=line, column=2), _own_cell(value))
            meaning = sheet.cell(row=line, column=3)
            _set_cell(meaning, "A property of your own. TENSA keeps it and makes no use of it.")
            self.paint.put(meaning, "grey")
        for letter, width in (("A", 26), ("B", 72), ("C", 84)):
            sheet.column_dimensions[letter].width = width
        sheet.freeze_panes = "A2"

    def _profiles(self) -> None:
        """One column for each profile, one row for each step."""
        from openpyxl.utils import get_column_letter

        profiles = [(header, profile.factors) for _, header, profile in self.found.profiles]
        asked = not profiles
        if asked:
            profiles = [("All loads (every 3600 s)", [])]
        across, down = _COLUMN_LIMIT - 1, _ROW_LIMIT - 1
        part = 0
        for first in range(0, len(profiles), across):
            shown = profiles[first:first + across]
            steps = max((len(factors) for _, factors in shown), default=0) or 24
            for start in range(0, steps, down):
                part += 1
                sheet = self.book.create_sheet(_part_title(PROFILES, part))
                sheet.sheet_properties.tabColor = _TABS["time"]
                rows = min(down, steps - start)
                cell = sheet.cell(row=1, column=1)
                _set_cell(cell, "Step")
                self.paint.put(cell, "own header")
                self._comment(cell, "Counts the steps. TENSA goes by the order of the rows and does not read it.")
                for line in range(rows):
                    _set_cell(sheet.cell(row=line + 2, column=1), start + line + 1)
                for index, (header, factors) in enumerate(shown, 2):
                    cell = sheet.cell(row=1, column=index)
                    _set_cell(cell, header)
                    self.paint.put(cell, "dark")
                    self._comment(cell, (
                        "What the active and the reactive power of the load are multiplied by in "
                        "each step. 1 is the load as the sheet Loads has it. The header names the "
                        "load by its key, or All loads, and says how long a step is. After its "
                        "last row a profile stays at its last value."
                    ))
                    for line, factor in enumerate(factors[start:start + down], 2):
                        _set_cell(sheet.cell(row=line, column=index), factor)
                    if asked:
                        for line in range(2, rows + 2):
                            self.paint.put(sheet.cell(row=line, column=index), "need")
                    sheet.column_dimensions[get_column_letter(index)].width = self._width(header, 8)
                self._finish(sheet, len(shown) + 1, rows + 1)

    def _events(self) -> None:
        columns = {column.field: column for column in _event_columns()}
        used = dict.fromkeys(name for row in self.found.events for name in row.values)
        shown = [c for n, c in columns.items() if n in used or n in {"kind", "target", "t"}]
        shown += [
            c for n, c in columns.items()
            if c not in shown and (EVENTS, c.place) in self.needs
        ]
        shown += [_event_column(name) for name in used if name not in columns]
        rows = []
        for row in self.found.events:
            values: dict[str, Any] = {
                name: _Null() if value is None else value for name, value in row.values.items()
            }
            rows.append((f"row {row.row}", values or {"kind": _NoDetails()}))
        self._table(EVENTS, shown, rows, "time")

    def _analyses(self) -> None:
        sheet = self.book.create_sheet(ANALYSES)
        sheet.sheet_properties.tabColor = _TABS["info"]
        headers = ("Analysis", "Ready", "What is missing or assumed", "Sheet", "Column")
        for index, header in enumerate(headers, 1):
            cell = sheet.cell(row=1, column=index)
            _set_cell(cell, header)
            self.paint.put(cell, "own header")
        self._comment(sheet.cell(row=1, column=1), "TENSA writes this sheet for you and does not read it back.")
        for line, item in enumerate(self.readiness, 2):
            ready = None if item.note else "yes" if item.ready else "no"
            values = (item.label, ready, item.missing, item.sheet, item.column)
            for index, value in enumerate(values, 1):
                cell = sheet.cell(row=line, column=index)
                if value:
                    _set_cell(cell, _UNSAFE.sub(" ", value)[:_CELL_LIMIT // 2])
                self.paint.put(cell, "wrap")
            if item.sheet and item.sheet in self.book.sheetnames:
                self._link(sheet.cell(row=line, column=4), item.sheet)
            if not item.ready and not item.note:
                self.paint.put(sheet.cell(row=line, column=2), "need")
        if not self.readiness:
            _set_cell(sheet.cell(row=2, column=1), "No analysis was checked when this file was written.")
        for letter, width in zip("ABCDE", (34, 10, 64, 22, 30), strict=True):
            sheet.column_dimensions[letter].width = width
        self._finish(sheet, len(headers), len(self.readiness) + 1)

    def _notes(self) -> None:
        """The notes for people, then what only TENSA reads, as JSON."""
        rows: list[tuple[str, str, str]] = [("Note", "", note) for note in self.document.notes]

        def keep(what: str, name: str, value: Any) -> None:
            rows.append((what, name, _json(value)))

        for number, (where, value) in enumerate(self.kept, 1):
            keep("Cell", f"{number}: {where}", value)
        long_names = {}
        for name, value in self.document.ext.items():
            if _units(_write_text(name)) > _CELL_LIMIT:
                long_names[name] = value
            elif name != "workbook":
                keep("Engine data", name, value)
        if long_names:
            keep("More engine data", "", long_names)
        for left in self.own_left:
            keep("Engine data", "workbook", left)
        own = self._own_names()
        if any(own.values()):
            keep("Your own additions", "", own)
        order = [device.key for device in self.document.devices]
        if order != [r.values["key"] for k in dict.fromkeys(d.kind for d in self.document.devices)
                     for r in self.found.rows[k]]:
            keep("Order of the elements", "", order)
        if not rows:
            return
        columns = (
            _Column("what", "What", "text", help=(
                "Note is a remark for you, and you can add your own. The other rows are data that "
                "no sheet has a column for. TENSA reads them back, so leave them as they are."
            )),
            _Column("name", "Name", "text", help="What the data belongs to."),
            _Column("part", "Part", "text", help="A text too long for one cell goes over several rows."),
            _Column("text", "Text", "text", help="The note, or the data as JSON."),
        )
        laid: list[tuple[str, dict[str, Any]]] = []
        for what, name, text in rows:
            parts = _chunks(text)
            for index, part in enumerate(parts, 1):
                values = {"what": what, "name": name or None, "text": part}
                if len(parts) > 1:
                    values["part"] = f"{index} of {len(parts)}"
                laid.append(("", values))
        self._table(NOTES, columns, laid, "info")
        for sheet in self.book.worksheets:
            known = _known_sheet(sheet.title)
            if known and known[0] == NOTES:
                for letter, width in zip("ABCD", (22, 30, 10, 110), strict=True):
                    sheet.column_dimensions[letter].width = width
                for line in range(2, sheet.max_row + 1):
                    if sheet.cell(row=line, column=1).value == "Note":
                        self.paint.put(sheet.cell(row=line, column=4), "wrap text")

    def _own_sheets(self) -> None:
        for title, cells in self.own.sheets.items():
            sheet = self.book.create_sheet(title)
            for address, value in cells.items():
                _set_cell(sheet[address], _own_cell(value))

    def _link(self, cell: Any, title: str) -> None:
        from openpyxl.worksheet.hyperlink import Hyperlink

        name = title.replace("'", "''")
        cell.hyperlink = Hyperlink(ref=cell.coordinate, location=f"'{name}'!A1")
        self.paint.put(cell, "link")

    def _read_me(self) -> None:
        titles = list(self.book.sheetnames)
        sheet = self.book.create_sheet(README, 0)
        sheet.sheet_properties.tabColor = _TABS["info"]
        sheet.sheet_view.showGridLines = False
        sheet.column_dimensions["A"].width = 26
        sheet.column_dimensions["B"].width = 100
        line = 1

        def write(left: str | None, right: str | None = None, look: str = "bold") -> int:
            nonlocal line
            for index, (text, style) in enumerate(((left, look), (right, "wrap")), 1):
                if text:
                    cell = sheet.cell(row=line, column=index)
                    _set_cell(cell, text)
                    self.paint.put(cell, style)
            line += 1
            return line - 1

        write("TENSA system file", look="title")
        write(None, "This file holds a whole power system: the network, the machines and their controls, "
              "costs, load profiles and events. TENSA opens it and builds what each engine needs from it.")
        write(None, "It is not an ANDES workbook. ANDES cannot read it. To get a file for ANDES or another "
              "engine, open this one in TENSA and export it.")
        line += 1
        write("How to edit it")
        for left, right in (
            ("One row, one element", "Add an element by adding a row, and take one out by deleting its row. "
             "The order of the columns does not matter, and empty rows are skipped."),
            ("Empty cells", "An empty cell means the value was not given. It is never taken for zero."),
            ("Units", "The unit is in the header, in parentheses. Convert the values, not the header: "
             "TENSA refuses a column with another unit."),
            ("What a column means", "Rest the pointer on a header to read it."),
            ("Key", "The first column names the element for the rest of the file. No two are the same."),
            ("Buses", "Every element names its bus by the bus number. Anything else is named by its Key."),
            ("Yes and no", "In service and the like take yes or no. An empty In service means yes."),
            ("Lists", "Several values in one cell are written as 1; 2; 3."),
            ("Decimals", "In a list, write a point for the decimals: 0.5; 1.25."),
            ("Quotes", 'Text in double quotes is taken exactly as it stands between them: "BUS 1  " keeps '
             "its spaces."),
            ("Your own data", "You can add sheets and columns of your own. TENSA keeps their cells and "
             "says so in Notes. Their charts and formatting are not kept."),
            ("Mistakes", "TENSA checks the file when it opens it and lists every mistake with its sheet, row "
             "and column."),
        ):
            write(left, right)
        line += 1
        write("Colours")
        for look, text in (
            ("dark", "A column that has to be filled in."),
            ("light", "A column that can stay empty."),
            ("need", "An empty cell that an analysis needs. The header says which analysis."),
            ("own header", "A column TENSA does not read, or one of your own."),
        ):
            row = write("Header" if look != "need" else "Cell", text)
            self.paint.put(sheet.cell(row=row, column=1), look)
        line += 1
        write("Sheets")
        for title in titles:
            known = _known_sheet(title)
            if known is None:
                about = "A sheet of your own."
            elif known[0] in kinds():
                group = str(kinds()[known[0]]["group"])
                about = f"{_GROUPS.get(group, group)}, model {known[0]}."
            else:
                about = _ABOUT[known[0]]
                if known[1] > 1:
                    about = f"More rows of the sheet {known[0]}."
            row = write(title, about)
            self._link(sheet.cell(row=row, column=1), title)


def _chunks(text: str) -> list[str]:
    """A long text in pieces that each fit a cell, however many of their characters are escaped."""
    for size in (15_000, 5_000):
        parts = [text[at:at + size] for at in range(0, len(text), size)] or [""]
        if all(_units(_write_text(part)) <= _CELL_LIMIT for part in parts):
            break
    return parts


def write_workbook(
    document: CaseDocument, path: Path, *, readiness: Sequence[AnalysisReadiness] = ()
) -> None:
    """Write a document as a TENSA workbook.

    Raises :class:`WorkbookError` for a document ``read_workbook`` would refuse. The file is
    written beside ``path`` and then put in its place, so a write that fails leaves what was
    there.
    """
    problems = _check(_found_in(document)) + _not_json(document)
    if not problems:
        problems = _refused(document)
    if problems:
        raise WorkbookError(problems)
    try:
        book = _Writer(document, readiness).write()
    except _NotNatural as exc:
        raise WorkbookError([Problem(
            NOTES, None, None, "a name in the document is longer than a cell can hold",
            f"Keep the names of keys, parameters and event details under {_CELL_LIMIT} characters",
        )]) from exc
    held = BytesIO()
    book.save(held)
    beside = path.with_name(f"{path.name}.{uuid4().hex}.tmp")
    try:
        beside.write_bytes(held.getvalue())
        beside.replace(path)
    finally:
        beside.unlink(missing_ok=True)


def _not_json(document: CaseDocument) -> list[Problem]:
    """What of the free parts of a document no file can hold."""
    parts: list[tuple[str, int | None, str, Any]] = [
        (NOTES, None, name, value) for name, value in document.ext.items()
    ]
    for index, event in enumerate(document.events):
        parts += [(*_place(EVENTS, index), name, value) for name, value in event.items()]

    def plain(value: Any) -> bool:
        if isinstance(value, dict):
            return all(isinstance(name, str) and plain(item) for name, item in value.items())
        if isinstance(value, list):
            return all(plain(item) for item in value)
        return value is None or isinstance(value, str | int | float)

    return [
        Problem(sheet, row, name, "it holds a value that is not text, a number, a list or a mapping",
                "Give it as one of those")
        for sheet, row, name, value in parts
        if not plain(value)
    ]


def _refused(document: CaseDocument) -> list[Problem]:
    """What the document's own check still has against it, which this module did not find."""
    try:
        validate_case_document(document.model_dump(by_alias=True))
    except CaseDocumentError as exc:
        return [Problem(SYSTEM, None, None, str(exc), "Correct the value named here")]
    return []


# --- reading ---------------------------------------------------------------------------------


@dataclass
class _Sheet:
    """The filled cells of one sheet, by row and column number."""

    title: str
    cells: dict[int, dict[int, Any]]
    comments: list[tuple[int, int, str]]
    #: The formulas whose results ``cells`` holds.
    formulas: dict[tuple[int, int], _Formula] = field(default_factory=dict)

    def header(self) -> dict[int, Any]:
        return self.cells.get(1, {})

    def rows(self) -> list[tuple[int, dict[int, Any]]]:
        return [(row, cells) for row, cells in sorted(self.cells.items()) if row > 1]


def _filled(page: Any) -> Iterator[tuple[tuple[int, int], Any]]:
    """The cells a sheet has. openpyxl's own way over the rows makes every cell up to the last
    one, which is a sheet full of them when someone has formatted a cell far away."""
    yield from page._cells.items()


class _Reader:
    """One workbook being read. Every problem is collected; nothing raises on the way."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.problems: list[Problem] = []
        self.notes: list[str] = []
        self.kept: dict[int, Any] = {}
        self.ext: dict[str, Any] = {}
        self.own = _Own()
        self.own_before: dict[str, Any] = _Own().names()
        self.order: list[str] = []
        self.formulas: dict[tuple[str, str], int] = {}
        self.lost: list[str] = []
        self.found = _Found()
        self.buses = _Buses({}, {})
        self.sheets, self.charts = self._open()

    def wrong(self, sheet: str, row: int | None, column: str | None, wrong: str, right: str) -> None:
        self.problems.append(Problem(sheet, row, column, wrong, right))

    # The file

    def _load(self, *, results: bool) -> Any:
        from openpyxl import load_workbook

        with self.path.open("rb") as file:
            try:
                return load_workbook(file, data_only=results, keep_links=False)
            except Exception as exc:  # openpyxl raises whatever its parsers do on a broken file
                raise WorkbookError([Problem(
                    self.path.name, None, None, f"the file is not a readable workbook ({exc})",
                    "Open a TENSA system file, an .xlsx",
                )]) from exc

    def _open(self) -> tuple[list[_Sheet], list[str]]:
        """Every sheet's filled cells. A formula of a sheet of TENSA stands for its result."""
        from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula

        book = self._load(results=False)
        results: Any = None
        sheets = []
        for page in book.worksheets:
            sheet = _Sheet(page.title, {}, [])
            sheets.append(sheet)
            for (row, column), cell in _filled(page):
                if cell.comment is not None and row > 1:
                    sheet.comments.append((row, column, str(cell.comment.text)))
                value = cell.value
                if value is None or (isinstance(value, str) and not value.strip()):
                    continue
                if cell.data_type == "e":
                    value = _ErrorCell(str(value))
                elif cell.data_type == "f":
                    if isinstance(value, DataTableFormula):
                        self.lost.append(f"The data table in cell {cell.coordinate} of the sheet {page.title} was not kept.")
                        continue
                    array = isinstance(value, ArrayFormula)
                    value = _Formula(value.text, value.ref) if array else _Formula(value)
                    if _known_sheet(page.title):
                        if results is None:
                            results = {p.title: dict(_filled(p)) for p in self._load(results=True).worksheets}
                        held = results[page.title].get((row, column))
                        if held is not None and held.value is not None:
                            sheet.formulas[row, column] = value
                            value = _ErrorCell(str(held.value)) if held.data_type == "e" else held.value
                sheet.cells.setdefault(row, {})[column] = value
        return sheets, [sheet.title for sheet in book.chartsheets]

    def _sheets_of(self, name: str) -> list[_Sheet]:
        """The sheets that hold one table, in the order of their parts."""
        found = [(known[1], s) for s in self.sheets if (known := _known_sheet(s.title)) and known[0] == name]
        return [sheet for _, sheet in sorted(found, key=lambda item: item[0])]

    # Tables

    def _value(self, sheet: _Sheet, at: tuple[int, int], column: _Column, raw: Any,
               header: str) -> tuple[bool, Any]:
        """The value of one cell, or False when it is wrong (and has been said to be)."""
        row = at[0]
        if at in sheet.formulas:
            place = (sheet.title, header)
            self.formulas[place] = self.formulas.get(place, 0) + 1
        kept = _KEPT.fullmatch(raw.strip()) if isinstance(raw, str) else None
        if kept:
            if int(kept[1]) in self.kept:
                return True, self.kept[int(kept[1])]
            self.wrong(sheet.title, row, header, f"the sheet Notes has no value {kept[1]}", "Write the value itself")
            return False, None
        try:
            return True, _decode(column, raw, self.buses)
        except _Wrong as wrong:
            self.wrong(sheet.title, row, header, wrong.wrong, wrong.right)
            return False, None

    def _headers(self, name: str, sheet: _Sheet, match: Callable[[str], list[_Column]],
                 required: Iterable[_Column]) -> tuple[dict[int, tuple[str, _Column]], dict[int, str]]:
        """The columns of a sheet: the ones TENSA knows, and the headers of the others."""
        from openpyxl.utils import get_column_letter

        known: dict[int, tuple[str, _Column]] = {}
        others: dict[int, str] = {}
        taken: dict[tuple[str, str], str] = {}
        tried: set[tuple[str, str]] = set()
        used = {column for row in sheet.cells.values() for column in row}
        for index in sorted(used):
            raw = sheet.header().get(index)
            if raw is None:
                others[index] = f"Column {get_column_letter(index)}"
                continue
            header = _plain_text(_own_text(raw)).strip()
            columns = match(header)
            if not columns:
                again = sum(1 for other in others.values() if other == header)
                others[index] = f"{header} [{get_column_letter(index)}]" if again else header
                continue
            tried |= {column.place for column in columns}
            if len(columns) > 1:
                self.wrong(sheet.title, 1, header, "the header can mean more than one column",
                           f"Write {' or '.join(column.header for column in columns)}")
                continue
            column = columns[0]
            unit = None if column.form == "free" else _split_header(header)[1]
            if unit and not (column.unit and _same_unit(unit, column.unit)):
                right = f"Convert the values to {column.unit} and write {column.header}" \
                    if column.unit else f"This column has no unit. Write {column.header}"
                self.wrong(sheet.title, 1, header, f"the unit is {unit}, not {column.unit}" if column.unit
                           else f"the header has the unit {unit}", right)
                continue
            if column.place in taken:
                self.wrong(sheet.title, 1, header, f"it is the same column as {taken[column.place]}",
                           "Keep one of the two")
                continue
            taken[column.place] = header
            known[index] = (header, column)
        for column in required:
            if column.place not in taken and column.place not in tried and used:
                self.wrong(sheet.title, 1, column.header, "the column is missing",
                           f"Add a column with the header {column.header}")
        if name == BUSES and used and ("", "number") not in taken:
            self.found.numbers_known = False
        return known, others

    def _table(self, name: str, match: Callable[[str], list[_Column]],
               required: Sequence[_Column] = (), *, keep_columns: bool = True) -> list[_Row]:
        """The rows of a table with their values decoded, blocks as mappings of their own."""
        rows: list[_Row] = []
        for sheet in self._sheets_of(name):
            known, others = self._headers(name, sheet, match, required)
            found_places = {column.place for _, column in known.values()}
            for _, header in others.items():
                if keep_columns:
                    self.own.columns.setdefault(name, {}).setdefault(header, {})
            for number, cells in sheet.rows():
                row = _Row(sheet.title, number, {})
                bad = set()
                for index, (header, column) in known.items():
                    if index not in cells:
                        continue
                    good, value = self._value(sheet, (number, index), column, cells[index], header)
                    if not good:
                        bad.add(column.place)
                        continue
                    if column.into:
                        row.values.setdefault(column.into, {})[column.field] = value
                    else:
                        row.values[column.field] = value
                for column in required:
                    if column.place in found_places and column.place not in bad and row.values.get(column.field) is None:
                        self.wrong(sheet.title, number, column.header, "the cell is empty", f"{column.help}")
                        bad.add(column.place)
                for index, header in others.items():
                    if index in cells and keep_columns:
                        key = row.values.get("key")
                        if isinstance(key, str):
                            value = sheet.formulas.get((number, index), cells[index])
                            self.own.columns[name][header][key] = _own_value(value)
                    elif index in cells:
                        self.notes.append(
                            f"Sheet {sheet.title}, row {number}, column {header}: {_plain_text(_own_value(cells[index]))}"
                        )
                whole = all(column.place in found_places for column in required)
                row.record = True if whole and not bad else None
                rows.append(row)
        return rows

    def _build(self, row: _Row, model: type[BaseModel], values: Mapping[str, Any],
               columns: Sequence[_Column]) -> Any:
        """The record of a row, or None with what the document has against it said."""
        if row.record is None:
            return None
        try:
            return model.model_validate(values)
        except ValidationError as exc:
            for error in exc.errors():
                names = [str(part) for part in error["loc"]]
                shown = next((c.header for c in columns if c.field in names), ".".join(names))
                self.wrong(row.sheet, row.row, shown, error["msg"], "Correct the value")
            return None

    # The sheets

    def read(self) -> CaseDocument:
        self._notes()
        system = self._system()
        data: dict[str, Any] = {}
        for sheet, name in _LISTS.items():
            if sheet != DYNAMICS:
                data[name] = self._records(sheet)
        self.found.rows[DYNAMICS] = []
        data["dynamics"] = self._records(DYNAMICS)
        self._costs(data["generators"])
        data["devices"] = self._devices()
        data["series"] = self._profiles(system.pop("series"))
        data["events"] = self._events()
        self._others()
        self.problems += _check(self.found)
        if self.problems:
            raise WorkbookError(self.problems)
        self._remarks()
        ext = self.ext
        held = self.own.held()
        if held:
            before = ext.get("workbook", {})
            ext["workbook"] = _merged(before if isinstance(before, dict) else {"before": before}, held)
        document = CaseDocument(**system, **data, notes=self.notes, ext=ext)
        problems = _refused(document)
        if problems:
            raise WorkbookError(problems)
        return document

    def _notes(self) -> None:
        """The notes, and the data ``Notes`` keeps for other sheets."""
        columns = tuple(_Column(name.lower(), name, "text") for name in ("What", "Name", "Part", "Text"))
        rows = self._table(NOTES, lambda h: _find_column(_split_header(h)[0], columns), keep_columns=False)
        pieces: dict[tuple[str, str], dict[int, tuple[str, int]]] = {}
        first: dict[tuple[str, str], _Row] = {}
        notes: list[str] = []
        open_note = 0
        for row in rows:
            what = _folded(row.values.get("what") or "note")
            text = row.values.get("text")
            part = re.fullmatch(r"(\d+)\s*of\s*(\d+)", str(row.values.get("part") or "1 of 1").strip())
            if part is None:
                self.wrong(row.sheet, row.row, "Part", f"{_shown(row.values['part'])} is not a part", "Write it as 1 of 3")
                continue
            number, count = int(part[1]), int(part[2])
            if what not in {"cell", "enginedata", "moreenginedata", "yourownadditions", "orderoftheelements"}:
                if what != "note":
                    text = f"{row.values['what']}: {text or ''}"
                if text is None and not row.values.get("name"):
                    continue
                if row.values.get("name"):
                    text = f"{row.values['name']}: {text or ''}"
                if number > 1 and number == open_note + 1:
                    notes[-1] += text or ""
                else:
                    notes.append(text or "")
                open_note = number if number < count else 0
                continue
            place = (what, str(row.values.get("name") or "") if what != "cell"
                     else str(row.values.get("name") or "").partition(":")[0].strip())
            first.setdefault(place, row)
            pieces.setdefault(place, {})[number] = (text or "", count)
        for (what, name), parts in pieces.items():
            row = first[what, name]
            count = next(iter(parts.values()))[1]
            try:
                if set(parts) != set(range(1, count + 1)):
                    raise ValueError("a part of it is missing")
                value = json.loads("".join(parts[index][0] for index in sorted(parts)))
                if what == "cell":
                    self.kept[int(name)] = value
                elif what == "enginedata":
                    self.ext[name] = value
                elif what == "moreenginedata":
                    self.ext |= dict(value)
                elif what == "orderoftheelements":
                    self.order = [str(key) for key in value]
                else:
                    names = _Own().names() | value
                    if not all(isinstance(names[part], type(kind)) for part, kind in _Own().names().items()):
                        raise ValueError("it is not a list of names")
                    self.own_before = names
            except (ValueError, TypeError) as exc:
                self.wrong(row.sheet, row.row, "Text", f"the data TENSA keeps here cannot be read ({exc})",
                           "Put back what was there, or delete these rows to do without them")
        self.notes = notes + self.notes

    def _system(self) -> dict[str, Any]:
        """The properties, as fields of the document. ``series`` is whether one was given, and
        its start."""
        values: dict[str, Any] = {}
        rows: dict[str, int] = {}
        for sheet in self._sheets_of(SYSTEM):
            for number, cells in sheet.rows():
                if 1 not in cells:
                    if set(cells) & {2}:
                        self.wrong(sheet.title, number, "Property", "there is a value with no name", "Write what it is")
                    continue
                name = _read_text(_plain_text(_own_text(cells[1])))[0]
                label, unit = _split_header(name)
                found = _find_column(label, _SYSTEM_COLUMNS)
                extra = [cells[index] for index in sorted(cells) if index > 3]
                if extra:
                    self.notes.append(
                        f"Sheet {sheet.title}, row {number}: "
                        + "; ".join(_plain_text(_own_value(value)) for value in extra)
                    )
                if not found:
                    if 2 in cells:
                        self.own.properties[name] = _own_value(sheet.formulas.get((number, 2), cells[2]))
                    continue
                column = found[0]
                if unit and not (column.unit and _same_unit(unit, column.unit)):
                    self.wrong(sheet.title, number, "Property", f"the unit is {unit}, not {column.unit or 'any'}",
                               f"Convert the value and write {column.header}")
                    continue
                if column.field in rows:
                    self.wrong(sheet.title, number, "Property", f"{column.label} is in row {rows[column.field]} already",
                               "Keep one of the two")
                    continue
                rows[column.field] = number
                if 2 in cells:
                    good, value = self._value(sheet, (number, 2), column, cells[2], "Value")
                    values[column.field] = value if good else _BAD
        for column in _SYSTEM_COLUMNS:
            if column.required and values.get(column.field) is None:
                self.wrong(SYSTEM, rows.get(column.field), "Value", f"{column.label} is not given",
                           "Write 1, the version of this form" if column.field == "form" else "Write the name of the system")
        form = values.get("form")
        if isinstance(form, int) and not 1 <= form <= TENSA_CASE_VERSION:
            self.wrong(SYSTEM, rows.get("form"), "Value", f"the file has the form {form}, and this TENSA reads up to {TENSA_CASE_VERSION}",
                       "Open it with a newer TENSA" if form > TENSA_CASE_VERSION else "Write 1")
        source = {name: values[name] for name in ("format", "files", "sha256") if values.get(name) is not None}
        if source and "format" not in source:
            self.wrong(SYSTEM, rows.get("format"), "Value", "there are source files but no source format",
                       "Write the format of the files, such as psse-raw")
        source.setdefault("files", [])
        bad = _BAD in values.values()
        return {
            "tensa_case": form,
            "name": values.get("name"),
            "base_mva": values.get("base_mva"),
            "freq_hz": values.get("freq_hz"),
            "source": CaseSource(**source) if "format" in source and not bad else None,
            "series": (True, values["start"]) if "start" in values else (False, None),
        }

    def _records(self, sheet: str) -> list[Any]:
        columns = _record_columns()[sheet]
        required = [column for column in columns if column.required]
        rows = self._table(sheet, lambda h: _record_header(sheet, h), required)
        records = []
        for row in rows:
            values = dict(row.values)
            if sheet == LOADS and "zip" in values:
                missing = [c for c in columns if c.into == "zip" and c.field not in values["zip"]]
                for column in missing if row.record else []:
                    self.wrong(row.sheet, row.row, column.header, "only one of the two shares is given",
                               "Write both, or leave both empty")
                    row.record = None
                if row.record and any(len(shares) != 3 for shares in values["zip"].values()):
                    row.record = None  # _check says so with the row
            row.record = self._build(row, _MODELS[sheet], values, columns)
            records.append(row.record)
        self.found.rows[sheet] = rows
        if sheet == BUSES:
            held = [(row.values.get("number"), row.values.get("key")) for row in rows]
            pairs = [(number, key) for number, key in held if number is not None and key is not None]
            self.buses = _Buses(
                dict(pairs), {key: number for number, key in pairs}, self.found.numbers_known
            )
        return records

    def _costs(self, generators: list[Any]) -> None:
        """Give each generator the data of its row. A row with nothing but a key gives none."""
        columns = _record_columns()[COSTS]
        kind_of = next(column for column in columns if column.place == ("cost", "kind"))
        open_kind = replace(kind_of, options=(*kind_of.options, _NONE))
        columns = tuple(open_kind if column is kind_of else column for column in columns)
        rows = self._table(COSTS, lambda h: _find_column(_split_header(h)[0], columns), columns[:1])
        by_key = {generator.key: generator for generator in generators if generator is not None}
        for row in rows:
            values = {name: value for name, value in row.values.items() if name != "key"}
            cost = values.get("cost")
            if cost and cost.get("kind") == _NONE:
                if len(cost) > 1:
                    self.wrong(row.sheet, row.row, kind_of.header, "there is a cost, and the curve is none",
                               "Write polynomial or piecewise, or leave the cost out")
                    row.record = None
                cost = None
                values["cost"] = row.values["cost"] = None
            if not values or row.record is None:
                continue
            if cost:
                points = cost.get("values") or []
                polynomial = cost.get("kind") == "polynomial"
                values["cost"] = {
                    "kind": cost.get("kind"),
                    "coefficients": [point[0] for point in points] if polynomial else None,
                    "points": None if polynomial else points,
                    "startup_usd": cost.get("startup_usd"), "shutdown_usd": cost.get("shutdown_usd"),
                }
                if values["cost"]["kind"] is None:
                    continue  # _check says so with the row
            op = self._build(row, GeneratorOp, values, columns)
            generator = by_key.get(str(row.values.get("key")))
            if generator is not None:
                generator.op = op
        self.found.rows[COSTS] = rows

    def _devices(self) -> list[DeviceRecord]:
        devices: list[DeviceRecord] = []
        names = dict.fromkeys(
            known[0] for s in self.sheets if (known := _known_sheet(s.title)) and known[0] in kinds()
        )
        for kind in names:
            columns = _device_columns(kind)
            rows = self._table(kind, lambda h, kind=kind: _device_header(kind, h), columns[:1])  # type: ignore[misc]
            for row in rows:
                values = dict(row.values)
                constants = values.pop("values", None)
                if constants is not None:
                    held = {int(name): value for name, value in constants.items()}
                    if held == {1: []}:
                        values["values"] = []
                    else:
                        values["values"] = [held.get(index) for index in range(1, max(held) + 1)]
                        for index in range(1, max(held) + 1):
                            if index not in held and row.record:
                                self.wrong(row.sheet, row.row, f"Constant {index}", "the cell is empty and a later constant is not",
                                           "Write every constant up to the last one")
                                row.record = None
                if "params" in values:
                    values["params"] = {
                        name: int(value) if isinstance(value, bool) else value
                        for name, value in values["params"].items()
                    }
                row.record = self._build(row, DeviceRecord, {"kind": kind, **values}, columns)
                if row.record is not None:
                    devices.append(row.record)
            self.found.rows[kind] = rows
        if self.order:
            place = {key: index for index, key in enumerate(self.order)}
            devices.sort(key=lambda device: place.get(device.key, len(place)))
        return devices

    def _profiles(self, given: tuple[bool, str | None]) -> CaseSeries | None:
        loads = {row.values.get("key") for row in self.found.rows[LOADS]}
        factors: dict[str, list[float]] = {}
        about: dict[str, tuple[str, str, float]] = {}
        bad: set[str] = set()
        factor = _Column("factor", "Factor", "number")
        for sheet in self._sheets_of(PROFILES):
            rows = sheet.rows()
            here: set[str] = set()
            for index in sorted({column for row in sheet.cells.values() for column in row}):
                header = _plain_text(_own_text(sheet.header().get(index, ""))).strip()
                if _folded(header) == "step":
                    continue
                filled = [(number, cells[index]) for number, cells in rows if index in cells]
                if not filled:
                    continue
                label, unit = _split_header(header)
                every = re.fullmatch(r"every\s*(\S+?)\s*(s|sec|seconds?|min|minutes?|h|hours?)", unit or "", re.I)
                length = _number_of(every[1]) if every else None
                if not every or length is None or not length > 0:
                    self.wrong(sheet.title, 1, header or None, "the header does not say which load it is for and how long a step is",
                               "Write the key of the load and the step, as load:7-1 (every 3600 s) or All loads (every 3600 s)")
                    continue
                name, quoted = _read_text(label)
                if not quoted and name not in loads and _folded(name) == "allloads":
                    name = "*"
                if name in here:
                    self.wrong(sheet.title, 1, header, "there is a profile for it already", "Keep one column for each load")
                    continue
                here.add(name)
                seconds = float(length) * {"m": 60.0, "h": 3600.0}.get(every[2][0].casefold(), 1.0)
                about.setdefault(name, (sheet.title, header, seconds))
                values = dict(filled)
                for number in range(2, filled[-1][0] + 1):
                    if number not in values:
                        if number in sheet.cells:
                            self.wrong(sheet.title, number, header, "the factor of this step is missing",
                                       "Write what the load is multiplied by, such as 0.85")
                            bad.add(name)
                        continue
                    good, value = self._value(sheet, (number, index), factor, values[number], header)
                    if good and not value >= 0:
                        self.wrong(sheet.title, number, header, f"the factor {value} is not zero or more",
                                   "Write what the load is multiplied by, such as 0.85")
                        good = False
                    if good:
                        factors.setdefault(name, []).append(value)
                    else:
                        bad.add(name)
        profiles = []
        for name, (title, header, seconds) in about.items():
            if name in bad:
                continue
            profile = SeriesProfile(applies_to=name, resolution_s=seconds, factors=factors[name])
            profiles.append(profile)
            self.found.profiles.append((title, header, profile))
        if not profiles and not given[0]:
            return None
        return CaseSeries(start=given[1], load=profiles) if given[1] is not _BAD else None

    def _events(self) -> list[dict[str, Any]]:
        rows = self._table(EVENTS, _event_header, keep_columns=False)
        rows = [row for row in rows if row.values or not row.record]
        for row in rows:
            if any(isinstance(value, _NoDetails) for value in row.values.values()):
                row.values = {}
        self.found.events = rows
        return [row.values for row in rows]

    def _others(self) -> None:
        """The sheets that are not TENSA's. One with a column ``Key`` was meant to be."""
        from openpyxl.utils import get_column_letter

        for sheet in self.sheets:
            if _known_sheet(sheet.title) is not None:
                continue
            headers = [value for value in sheet.header().values() if isinstance(value, str)]
            if any(_folded(header) == "key" for header in headers):
                self.wrong(sheet.title, None, None, f"TENSA has no kind of element called {_shown(sheet.title)}",
                           f"If the sheet is your own, give its column Key another header. {_unknown_kind(sheet.title)}")
                continue
            self.own.sheets[sheet.title] = {
                f"{get_column_letter(column)}{row}": _own_value(value)
                for row, cells in sorted(sheet.cells.items())
                for column, value in sorted(cells.items())
            }

    def _remarks(self) -> None:
        """Say what was kept or read otherwise than it stood, once: what an earlier reading of
        the file said is among its notes already."""
        from openpyxl.utils import get_column_letter

        self.own.columns = {sheet: columns for sheet, columns in self.own.columns.items() if columns}
        said = self.own_before
        for title in self.own.sheets:
            if title not in said["sheets"]:
                self.notes.append(f"The sheet {title} is not one TENSA knows. Its cells are kept and written back; its charts and formatting are not.")
        for sheet, columns in self.own.columns.items():
            for header in columns:
                if header not in _OURS and header not in said["columns"].get(sheet, []):
                    self.notes.append(f"The column {header} of the sheet {sheet} is not one TENSA knows. It is kept and written back, and no analysis uses it.")
        for name in self.own.properties:
            if name not in said["properties"]:
                self.notes.append(f"The property {name} of the sheet System is not one TENSA knows. It is kept and written back, and no analysis uses it.")
        for title in self.charts:
            self.notes.append(f"The chart sheet {title} was not kept.")
        self.notes += self.lost
        for (title, header), count in self.formulas.items():
            self.notes.append(
                f"Sheet {title}, column {header}: {count} formula{'s' if count > 1 else ''} read as "
                f"the value the file held for {'them' if count > 1 else 'it'}."
            )
        for sheet_read in self.sheets:
            known = _known_sheet(sheet_read.title)
            if known and known[0] in {README, ANALYSES}:
                continue
            for row, index, text in sheet_read.comments:
                self.notes.append(f"Comment on the sheet {sheet_read.title}, cell {get_column_letter(index)}{row}: {text}")


class _Bad:
    """A property whose value could not be read."""


_BAD: Final[Any] = _Bad()


def _own_text(value: Any) -> Any:
    """What a header or a property's name says when a formula or an error stands there."""
    return value.code if isinstance(value, _ErrorCell) else value.text if isinstance(value, _Formula) else value


def read_workbook(path: Path) -> CaseDocument:
    """Read a TENSA workbook as the document it was written from.

    Raises :class:`WorkbookError` with every mistake in the file.
    """
    reader = _Reader(path)
    if not reader._sheets_of(SYSTEM):
        raise WorkbookError([Problem(
            SYSTEM, None, None, "the file has no sheet System, so it is not a TENSA system file",
            "Import a workbook of another program through its own format",
        )])
    return reader.read()


def is_tensa_workbook(path: Path) -> bool:
    """Whether a file is a TENSA workbook: an xlsx whose sheet ``System`` has a ``Form``."""
    from openpyxl import load_workbook

    try:
        with path.open("rb") as file:
            book = load_workbook(file, read_only=True, data_only=True, keep_links=False)
            try:
                for sheet in book.worksheets:
                    if _known_sheet(sheet.title) == (SYSTEM, 1):
                        return any(
                            row and isinstance(row[0], str) and _folded(row[0]) == "form"
                            for row in sheet.iter_rows(max_col=1, values_only=True)
                        )
            finally:
                book.close()
    except Exception:  # any file may be asked about, and openpyxl raises what its parsers do
        return False
    return False
