"""Read a pandapower network into the neutral case document.

``document_from_network`` is the way back of ``build_network`` and takes any network, not
only the ones TENSA wrote. How each table is held:

- A bus keeps its index as its number. Buses joined by a closed switch without impedance are
  one bus, as they are to pandapower. An end of a branch at an open switch, and an end of a
  line at a bus that is out of service, stands on a new bus of its own, because pandapower
  leaves the branch charged from its other end.
- A line has ohm, nF and uS for a kilometre and one circuit. Per unit on the system base and
  the voltage ``V`` of its first bus: ``r = r_km * km / parallel * S / V**2`` and
  ``b = 2 pi f c_km * km * parallel * V**2 / S``. Its limit is
  ``sqrt(3) * V * max_i_ka * df * parallel``, in MVA.
- The impedance of a transformer stands behind its ratio, on the second winding, and
  pandapower turns its T circuit with the magnetising branch in the middle into a pi circuit.
  That, the tap changer models, the tables over the tap and the star circuit of a three-winding
  transformer come from pandapower's own ``to_ppc``. The result is put on the transformer's own
  rating: ``rate_mva = sn_mva * parallel``, the rated voltages of the windings, and the ratio of
  the tap changer alone as ``tap``. The document refers an impedance to the rated voltage of
  the first winding, so ``r_pu`` is ``vkr_percent / 100`` where both windings are rated at the
  same step from their buses, and carries the square of the difference otherwise.
- What a branch loses to earth has no field in a branch record. It is a shunt at each end.
- An external grid, a ``gen``, an ``sgen`` and a storage are generators, a motor and the
  constant power of a ward are loads, and a DC line is a generator at each end.

A network TENSA wrote (``pandapower.write``) has a few columns more, which give each element its
key again, a branch what it has to earth, and the loads the voltage dependence they have beside
a unit. They count while the row still stands where its key says it does.

What the document has no field for is kept in ``ext["pandapower"]``: ``elements`` has, for each
table and index, the keys the element became and the columns that are held nowhere else,
``tables`` the elements that are not in the document at all, and ``network`` the settings of the
network that are not pandapower's defaults.
"""

from __future__ import annotations

import cmath
import hashlib
import json
import math
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from tensa.engines.case_doc import (
    BusRecord,
    CaseDocument,
    CaseDocumentError,
    CaseSource,
    CostCurveRecord,
    GeneratorOp,
    GeneratorRecord,
    LineRecord,
    LoadRecord,
    ShuntRecord,
    TransformerRecord,
    ZipFractions,
)
from tensa.engines.keys import bus_key

Row = dict[str, Any]

#: The rating pandapower's own converters write, in kA or MVA, for a branch that has none.
_NO_RATING: Final = 99999.0

#: The columns of each table that a field of the document holds as they are.
HELD_COLUMNS: Final[dict[str, frozenset[str]]] = {
    "bus": frozenset({"name", "vn_kv", "in_service", "min_vm_pu", "max_vm_pu"}),
    "line": frozenset({"from_bus", "to_bus", "in_service"}),
    "trafo": frozenset({"hv_bus", "lv_bus", "vn_hv_kv", "vn_lv_kv", "in_service"}),
    "trafo3w": frozenset({"hv_bus", "mv_bus", "lv_bus", "in_service"}),
    "impedance": frozenset({"from_bus", "to_bus", "in_service"}),
    "load": frozenset(
        {"bus", "in_service", "const_z_p_percent", "const_i_p_percent"}
        | {"const_z_q_percent", "const_i_q_percent"}
    ),
    "motor": frozenset({"bus", "in_service"}),
    "asymmetric_load": frozenset({"bus", "in_service"}),
    "sgen": frozenset({"bus", "in_service", "sn_mva", "min_p_mw", "max_p_mw", "xdss_pu"}),
    "asymmetric_sgen": frozenset({"bus", "in_service", "sn_mva"}),
    "gen": frozenset(
        {"bus", "vm_pu", "sn_mva", "min_q_mvar", "max_q_mvar", "min_p_mw", "max_p_mw"}
        | {"xdss_pu", "cos_phi", "in_service"}
    ),
    "ext_grid": frozenset(
        {"bus", "vm_pu", "va_degree", "min_q_mvar", "max_q_mvar", "min_p_mw", "max_p_mw"}
        | {"p_mw", "in_service", "s_sc_max_mva", "rx_max"}
    ),
    "storage": frozenset({"bus", "in_service", "sn_mva"}),
    "shunt": frozenset({"bus", "in_service"}),
    "ward": frozenset({"bus", "ps_mw", "qs_mvar", "pz_mw", "qz_mvar", "in_service"}),
    "xward": frozenset({"bus", "ps_mw", "qs_mvar", "pz_mw", "qz_mvar", "vm_pu", "in_service"}),
    "dcline": frozenset({"from_bus", "to_bus", "in_service"}),
    "switch": frozenset(),
    "poly_cost": frozenset(),
    "pwl_cost": frozenset(),
}

#: The columns TENSA adds to a network it writes: what an element is called in a case, and the
#: branch or the bus a row belongs to that stands for no element of its own.
_OF_TENSA: Final = frozenset({"tensa_key", "tensa_id", "tensa_of"})
#: Columns of one table TENSA writes in another as well, where pandapower has none.
_LENT: Final[dict[str, frozenset[str]]] = {
    "ext_grid": frozenset({"q_mvar", "sn_mva", "xdss_pu", "cos_phi"}),
    "gen": frozenset({"q_mvar"}),
    "sgen": frozenset({"vm_pu"}),
    "storage": frozenset({"vm_pu", "xdss_pu"}),
}

#: The columns a record is worked out from: kept, since the record has only the result.
WORKED_OUT_COLUMNS: Final[dict[str, frozenset[str]]] = {
    "line": frozenset(
        {"length_km", "r_ohm_per_km", "x_ohm_per_km", "c_nf_per_km", "g_us_per_km", "max_i_ka"}
        | {"df", "parallel", "max_loading_percent"}
    ),
    "trafo": frozenset(
        {"sn_mva", "vk_percent", "vkr_percent", "pfe_kw", "i0_percent", "shift_degree", "df"}
        | {
            "parallel",
            "max_loading_percent",
            "tap_side",
            "tap_neutral",
            "tap_pos",
            "tap_changer_type",
        }
        | {"tap_step_percent", "tap_step_degree", "tap_dependency_table", "id_characteristic_table"}
        | {"leakage_resistance_ratio_hv", "leakage_reactance_ratio_hv", "trafo_model"}
    ),
    "trafo3w": frozenset(
        {
            f"{name}_{side}_{unit}"
            for name, unit in (("sn", "mva"), ("vn", "kv"))
            for side in ("hv", "mv", "lv")
        }
        | {f"{name}_{side}_percent" for name in ("vk", "vkr") for side in ("hv", "mv", "lv")}
        | {"pfe_kw", "i0_percent", "shift_mv_degree", "shift_lv_degree", "max_loading_percent"}
        | {
            "tap_side",
            "tap_neutral",
            "tap_pos",
            "tap_changer_type",
            "tap_step_percent",
            "loss_side",
        }
        | {
            "tap_step_degree",
            "tap_at_star_point",
            "tap_dependency_table",
            "id_characteristic_table",
        }
    ),
    "impedance": frozenset(
        {f"{name}{ends}_pu" for name in ("r", "x") for ends in ("ft", "tf")}
        | {f"{name}{end}_pu" for name in ("g", "b") for end in ("f", "t")}
        | {"sn_mva"}
    ),
    "load": frozenset({"p_mw", "q_mvar", "scaling"}),
    "motor": frozenset(
        {"pn_mech_mw", "loading_percent", "efficiency_percent", "cos_phi", "scaling"}
    ),
    "asymmetric_load": frozenset(
        {f"{name}_{phase}_{unit}" for name, unit in (("p", "mw"), ("q", "mvar")) for phase in "abc"}
        | {"scaling"}
    ),
    "sgen": frozenset({"p_mw", "q_mvar", "scaling", "min_q_mvar", "max_q_mvar", "rdss_ohm"}),
    "asymmetric_sgen": frozenset(
        {f"{name}_{phase}_{unit}" for name, unit in (("p", "mw"), ("q", "mvar")) for phase in "abc"}
        | {"scaling"}
    ),
    "gen": frozenset({"p_mw", "scaling", "slack", "rdss_ohm"}),
    "storage": frozenset(
        {"p_mw", "q_mvar", "scaling", "min_p_mw", "max_p_mw", "min_q_mvar", "max_q_mvar"}
    ),
    "shunt": frozenset(
        {"p_mw", "q_mvar", "vn_kv", "step", "step_dependency_table", "id_characteristic_table"}
    ),
    "xward": frozenset({"r_ohm", "x_ohm"}),
    "dcline": frozenset(
        {"p_mw", "loss_mw", "loss_percent", "max_p_mw"}
        | {f"{name}_{end}_pu" for name in ("vm",) for end in ("from", "to")}
        | {f"{bound}_q_{end}_mvar" for bound in ("min", "max") for end in ("from", "to")}
    ),
    "switch": frozenset({"bus", "element", "et", "closed", "z_ohm"}),
    "poly_cost": frozenset({"element", "et", "cp0_eur", "cp1_eur_per_mw", "cp2_eur_per_mw2"}),
    "pwl_cost": frozenset({"element", "et", "points", "power_type"}),
}

#: Tables whose power times ``scaling`` is what a record holds.
_SCALED: Final = frozenset({"load", "gen", "sgen", "storage"})

#: Factors that say nothing while they are 1.
_FACTORS: Final = frozenset({"scaling", "parallel", "df", "step"})

#: Tables of devices that carry power, which a solution without them does not match.
_POWER_DEVICES: Final = frozenset(
    {"svc", "ssc", "tcsc", "vsc", "vsc_stacked", "vsc_bipolar"}
    | {"bus_dc", "line_dc", "load_dc", "source_dc"}
)

#: Entries of a network that say which program wrote it and how its last run went.
_NOT_SETTINGS: Final = frozenset({"sn_mva", "f_hz", "version", "converged", "OPF_converged"})


@dataclass
class _Pi:
    """A branch per unit on the system base: a ratio on the first bus, then a pi circuit."""

    r: float
    x: float
    at_from: complex = 0j
    at_to: complex = 0j
    ratio: float = 1.0
    shift_deg: float = 0.0

    @property
    def whole(self) -> bool:
        """Whether every value is a number."""
        values = (self.r, self.x, self.ratio, self.shift_deg)
        return all(map(math.isfinite, values)) and all(
            map(cmath.isfinite, (self.at_from, self.at_to))
        )


@dataclass
class _Ends:
    """The buses of a branch in the document, and whether it still runs."""

    buses: list[int]
    in_service: bool


@dataclass
class _Rating:
    """The nameplate of a transformer record: MVA and the kV of its two windings."""

    mva: float
    from_kv: float
    to_kv: float


def _given(value: Any) -> bool:
    """Whether a cell of a table has a value: not None, NaN or NA."""
    if value is None or type(value).__name__ in ("NAType", "NaTType"):
        return False
    number = hasattr(value, "__float__") and getattr(value, "ndim", 0) == 0
    return not (number and value != value)


def _number(row: Mapping[str, Any], column: str) -> float | None:
    """The number in a cell, or None where the network gives none."""
    value: Any = row.get(column)
    return float(value) if _given(value) else None


def _or(value: float | None, otherwise: float) -> float:
    return otherwise if value is None else value


def _flag(row: Mapping[str, Any], column: str) -> bool:
    """A cell that is true. One that is not given is not."""
    value = row.get(column)
    return _given(value) and bool(value)


def _plain(value: Any) -> Any:
    """``value`` as JSON holds it; an object of pandapower as pandapower writes it."""
    if not _given(value):
        return None
    if hasattr(value, "item") and getattr(value, "ndim", 0) == 0:
        value = value.item()
    if isinstance(value, bool | int | str):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, Mapping):
        return {str(name): _plain(item) for name, item in value.items()}
    if isinstance(value, list | tuple | set | frozenset):
        return [_plain(item) for item in value]
    from pandapower.io_utils import PPJSONEncoder

    try:
        return json.loads(json.dumps(value, cls=PPJSONEncoder))
    except (TypeError, ValueError):
        return repr(value)


def _some(names: Iterable[str]) -> str:
    listed = list(dict.fromkeys(names))
    more = f" and {len(listed) - 5} more" if len(listed) > 5 else ""
    return ", ".join(listed[:5]) + more


def _rows(net: Any, table: str) -> dict[int, Row]:
    """The rows of a table by index, in the table's order; none for a table that is not there."""
    frame = net.get(table)
    if frame is None or not len(frame):
        return {}
    held: dict[int, Row] = {int(index): row for index, row in frame.to_dict("index").items()}
    return held


def _transformer_branches(
    net: Any, voltages: Mapping[int, float]
) -> tuple[dict[int, _Pi], dict[tuple[int, str], _Pi], list[str]]:
    """Every transformer as pandapower's own converter has it, and what to say about them.

    The transformers go into a network of their own, each on buses of its own with the base
    voltages of the real ones, so that neither a switch nor an outage has a part in the result.
    """
    import pandas as pd  # type: ignore[import-untyped]
    from pandapower.converter.pypower.to_ppc import to_ppc
    from pandapower.create import create_buses, create_empty_network, create_ext_grid

    options = net.get("user_pf_options") or {}
    notes: list[str] = []
    frames = {name: net[name].copy(deep=True) for name in ("trafo", "trafo3w") if name in net}
    frames = {name: frame for name, frame in frames.items() if len(frame)}
    if not frames:
        return {}, {}, notes
    scratch = create_empty_network(sn_mva=float(net.sn_mva), f_hz=float(net.f_hz))
    if "characteristic" in net:
        scratch["characteristic"] = net["characteristic"]
    tables = net.get("trafo_characteristic_table")
    own_tables: list[Any] = []
    positions: dict[Any, set[float]] = {}
    unlisted: list[str] = []
    unmodelled: list[str] = []
    for name, frame in frames.items():
        sides = ("hv_bus", "lv_bus") if name == "trafo" else ("hv_bus", "mv_bus", "lv_bus")
        for side in sides:
            frame[side] = create_buses(
                scratch, len(frame), vn_kv=[voltages[int(bus)] for bus in frame[side]]
            )
        frame["in_service"] = True
        for share in ("leakage_resistance_ratio_hv", "leakage_reactance_ratio_hv"):
            # Half on each winding is what pandapower takes for a table without the column.
            if share in frame:
                frame[share] = frame[share].fillna(0.5)
        if name == "trafo3w" and "loss_side" not in frame:
            frame["loss_side"] = str(options.get("trafo3w_losses", "hv")).lower()
        if "tap_changer_type" not in frame:
            continue
        for place, (index, row) in enumerate(_rows({name: frame}, name).items()):
            at, neutral = _number(row, "tap_pos"), _number(row, "tap_neutral")
            if _flag(row, "tap_dependency_table"):
                number = row.get("id_characteristic_table")
                listed = None
                if tables is not None and _given(number):
                    of_it = tables[tables["id_characteristic"] == number]
                    listed = of_it[of_it["step"] == at]
                if listed is None or listed.empty:
                    # pandapower takes 1 for every value of the row that is not there.
                    unlisted.append(f"{name} {index}")
                    frame.iloc[place, frame.columns.get_loc("tap_dependency_table")] = False
                    frame.iloc[place, frame.columns.get_loc("tap_changer_type")] = None
                    continue
                positions.setdefault((name, number), set()).add(_or(at, 0.0))
                # pandapower looks a table up by its number alone and gives two transformers at
                # different positions the values of one, so each gets a table of its own.
                own = len(own_tables)
                own_tables.append(listed.assign(id_characteristic=own))
                frame.iloc[place, frame.columns.get_loc("id_characteristic_table")] = own
            elif (
                row.get("tap_changer_type") not in ("Ratio", "Symmetrical", "Ideal")
                and at is not None
                and neutral is not None
                and at != neutral
            ):
                unmodelled.append(f"{name} {index}")
    for name, frame in frames.items():
        scratch[name] = frame
    if own_tables:
        scratch["trafo_characteristic_table"] = pd.concat(own_tables, ignore_index=True)
    create_ext_grid(scratch, 0)
    try:
        matrix = to_ppc(
            scratch,
            calculate_voltage_angles=True,
            trafo_model=options.get("trafo_model", "t"),
            check_connectivity=False,
            init="flat",
            mode="pf",
        )
    except (UserWarning, ArithmeticError) as exc:
        # pandapower raises a warning where it cannot go on, and stops at a missing impedance.
        raise CaseDocumentError(
            f"pandapower cannot read the transformers of its network: {exc}"
        ) from exc

    def column(entry: str) -> Any:
        return matrix[entry] if entry in matrix else [0.0] * len(matrix["branch"])

    branches = [
        _Pi(
            r=float(row[2]),
            x=float(row[3]),
            at_from=complex(g, row[4]) / 2.0,
            at_to=complex(g + g_more, row[4] + b_more) / 2.0,
            ratio=float(row[8]),
            shift_deg=float(row[9]),
        )
        for row, g, g_more, b_more in zip(
            matrix["branch"].real,
            column("branch_g"),
            column("branch_g_asym"),
            column("branch_b_asym"),
            strict=True,
        )
    ]
    two = list(_rows(net, "trafo"))
    three = [(index, side) for side in ("hv", "mv", "lv") for index in _rows(net, "trafo3w")]
    if len(branches) != len(two) + len(three):
        raise CaseDocumentError("pandapower's converter did not answer with every transformer")
    if unlisted:
        notes.append(
            f"The table over the tap position has no row for the position of {_some(unlisted)}: "
            "taken at the neutral position, with the impedance of the transformer itself."
        )
    if unmodelled:
        notes.append(
            f"{_some(unmodelled)} has a tap position and no type of tap changer. pandapower "
            "applies none then, and neither does this case."
        )
    shared = [str(number) for (_name, number), at in positions.items() if len(at) > 1]
    if shared:
        notes.append(
            f"Transformers at different tap positions share the tables {_some(shared)}. Each has "
            "the values of its own position here; pandapower gives them all those of one."
        )
    return (
        dict(zip(two, branches, strict=False)),
        dict(zip(three, branches[len(two) :], strict=True)),
        notes,
    )


@dataclass
class _Earth:
    """What a branch TENSA wrote has to earth at its two buses, in MVA at 1 pu, and what takes
    it to the branch: the square of its ratio, and the factor to its own base."""

    record: LineRecord | TransformerRecord
    square: float
    scale: float
    at_from: complex
    at_to: complex


@dataclass
class _Reader:
    """One network on its way into a document."""

    net: Any
    name: str
    base: float
    freq: float
    kept: dict[int, int] = field(default_factory=dict)
    buses: dict[int, BusRecord] = field(default_factory=dict)
    lines: list[LineRecord] = field(default_factory=list)
    transformers: list[TransformerRecord] = field(default_factory=list)
    generators: list[GeneratorRecord] = field(default_factory=list)
    loads: list[LoadRecord] = field(default_factory=list)
    shunts: list[ShuntRecord] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    elements: dict[str, dict[str, Any]] = field(default_factory=dict)
    left_out: dict[str, dict[str, Any]] = field(default_factory=dict)
    names: dict[str, str] = field(default_factory=dict)
    # The voltage a unit holds at a bus, for the buses where one in service does.
    held: dict[int, float] = field(default_factory=dict)
    counts: Counter[tuple[Any, ...]] = field(default_factory=Counter)
    open_ends: dict[tuple[str, int], set[str]] = field(default_factory=dict)
    lossy: list[str] = field(default_factory=list)
    looped: list[str] = field(default_factory=list)
    at_dead_bus: list[str] = field(default_factory=list)
    opened: list[str] = field(default_factory=list)
    fixed: list[str] = field(default_factory=list)
    broken: list[str] = field(default_factory=list)
    tables: dict[str, dict[int, Row]] = field(default_factory=dict)
    # What TENSA wrote of its own: how often each key is claimed, and what its branches have to
    # earth by their keys.
    claims: Counter[str] = field(default_factory=Counter)
    earth: dict[str, _Earth] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for table in HELD_COLUMNS:
            for row in self._table(table).values():
                if _given(row.get("tensa_key")):
                    self.claims[str(row["tensa_key"])] += 1

    # -- helpers ---------------------------------------------------------------------------

    def _table(self, name: str) -> dict[int, Row]:
        """The rows of a table of the network by index, read once."""
        if name not in self.tables:
            self.tables[name] = _rows(self.net, name)
        return self.tables[name]

    def _id(self, *of: Any) -> str:
        """The next id of a kind of element at a bus, or between two."""
        self.counts[of] += 1
        return str(self.counts[of])

    def _own_name(self, row: Row | None, kind: str, *buses: int) -> tuple[str, str] | None:
        """The key and the id TENSA wrote for an element, while it is the only one with that key
        and still on the buses the key names."""
        key, ident = (str(row.get(c)) if row and _given(row.get(c)) else "" for c in ("tensa_key", "tensa_id"))
        orders = {buses, tuple(reversed(buses))}
        starts = tuple(f"{kind}:{'-'.join(map(str, order))}-" for order in orders)
        return (key, ident) if ident and self.claims[key] == 1 and key.startswith(starts) else None

    def _name(self, row: Row | None, kind: str, *buses: int) -> tuple[str, str]:
        """The key and the id of an element: those TENSA wrote, or the next ones free."""
        if (own := self._own_name(row, kind, *buses)) is not None:
            return own
        while True:
            ident = self._id(kind, *sorted(buses))
            key = f"{kind}:{'-'.join(map(str, buses))}-{ident}"
            if key not in self.claims:
                return key, ident

    def _bus(self, table: str, index: int, number: Any) -> int:
        """The bus of the document an element is on."""
        if not _given(number) or int(number) not in self.kept:
            raise CaseDocumentError(
                f"{table} {index} is on bus {number}, which the network has not"
            )
        return self.kept[int(number)]

    def _live(self, number: int) -> bool:
        return self.buses[number].in_service

    def _keep(self, table: str, index: int, row: Row, keys: list[str]) -> None:
        """Say what an element became, with the columns no field of the document holds."""
        held = HELD_COLUMNS[table] | {"name"} | _OF_TENSA
        if _given(row.get("tensa_key")):
            held |= _LENT.get(table, frozenset())
        if _given(row.get("name")) and str(row["name"]):
            self.names.update(dict.fromkeys(keys, str(row["name"])))
        if table in _SCALED and _or(_number(row, "scaling"), 1.0) == 1.0:
            held |= {"p_mw", "q_mvar"}
        rest = {
            column: _plain(value)
            for column, value in row.items()
            if column not in held and _given(value) and not (column in _FACTORS and value == 1)
        }
        self.elements.setdefault(table, {})[str(index)] = {
            "keys": keys,
            **({"columns": rest} if rest else {}),
        }

    def _leave_out(self, table: str, index: int, row: Row) -> None:
        self.left_out.setdefault(table, {})[str(index)] = {
            column: _plain(value) for column, value in row.items() if _given(value)
        }

    def _new_bus(
        self, name: str, vn_kv: float | None, in_service: bool, row: Row | None = None
    ) -> int:
        # Never the number of a bus that was joined to another, which the notes still name.
        number = max(*self.kept, *self.buses) + 1
        row = row or {}
        self.buses[number] = BusRecord(
            key=bus_key(number),
            number=number,
            name=name,
            vn_kv=vn_kv,
            type="pq" if in_service else "isolated",
            v_pu=_number(row, "vm_internal_pu"),
            angle_deg=_number(row, "va_internal_degree"),
            in_service=in_service,
        )
        return number

    @staticmethod
    def _title(table: str, index: int, row: Row) -> str:
        return (
            str(row["name"]) if _given(row.get("name")) and str(row["name"]) else f"{table} {index}"
        )

    # -- buses -----------------------------------------------------------------------------

    def read_buses(self) -> None:
        """The buses, those joined by a closed switch as one."""
        rows = self._table("bus")
        results = self._table("res_bus")
        live = {number for number, row in rows.items() if _flag(row, "in_service")}
        for number, row in rows.items():
            if not _or(_number(row, "vn_kv"), 0.0) > 0.0:
                raise CaseDocumentError(f"bus {number} of the network has no rated voltage")
        groups = self._joined(rows, live)
        crossed = []
        for number, row in rows.items():
            if self.kept[number] != number:
                continue
            low, high = _number(row, "min_vm_pu"), _number(row, "max_vm_pu")
            if low is not None and high is not None and low > high:
                crossed.append(number)
                low = high = None
            zone = row.get("zone")
            whole = (
                _given(zone)
                and not isinstance(zone, bool)
                and str(zone).removesuffix(".0").isdigit()
            )
            self.buses[number] = BusRecord(
                key=bus_key(number),
                number=number,
                name=str(row["name"]) if _given(row.get("name")) else None,
                vn_kv=_number(row, "vn_kv"),
                type="pq" if number in live else "isolated",
                v_pu=_number(results.get(number, {}), "vm_pu"),
                angle_deg=_number(results.get(number, {}), "va_degree"),
                v_max_pu=high,
                v_min_pu=low,
                zone=int(str(zone).removesuffix(".0")) if whole else None,
                in_service=number in live,
            )
        for number, row in rows.items():
            kept = self.kept[number]
            self._keep("bus", number, row, [bus_key(kept)])
            if kept != number or kept in crossed:
                self.elements["bus"][str(number)]["columns"] = {
                    column: _plain(value) for column, value in row.items() if _given(value)
                }
        if crossed:
            self.notes.append(
                f"The lower voltage limit is above the upper one at {_some(map(bus_key, crossed))}: neither is taken."
            )
        for kept, group in groups.items():
            others = [number for number in sorted(group) if number != kept]
            names = (f"{number} ({self._title('bus', number, rows[number])})" for number in others)
            self.notes.append(
                f"Closed switches join {_some(names)} to {bus_key(kept)}: one bus here."
            )
            if len({_number(rows[number], "vn_kv") for number in group}) > 1:
                self.notes.append(
                    f"The buses joined as {bus_key(kept)} have different rated voltages; "
                    f"{_number(rows[kept], 'vn_kv'):g} kV is taken."
                )

    def _joined(self, rows: dict[int, Row], live: set[int]) -> dict[int, set[int]]:
        """Fill ``kept``, and give the groups of joined buses by the bus that is kept.

        As in pandapower, the bus kept is one with a unit that holds a voltage, or else one
        with a load, a unit or a shunt.
        """
        root = {number: number for number in rows}

        def find(number: int) -> int:
            while root[number] != number:
                number = root[number]
            return number

        def on(tables: tuple[str, ...], columns: tuple[str, ...] = ("bus",)) -> set[int]:
            return {
                int(row[column])
                for table in tables
                for row in self._table(table).values()
                for column in columns
                if _flag(row, "in_service") and _given(row.get(column))
            }

        holding = on(("ext_grid", "gen")) | on(("dcline",), ("from_bus", "to_bus"))
        busy = holding | on(("load", "motor", "sgen", "shunt", "ward", "xward"))
        for index, row in self._table("switch").items():
            if row["et"] != "b":
                continue
            ends = [int(row["bus"]), int(row["element"])]
            for end in ends:
                if end not in rows:
                    raise CaseDocumentError(
                        f"switch {index} is on bus {end}, which the network has not"
                    )
            if not _flag(row, "closed") or _or(_number(row, "z_ohm"), 0.0) > 0.0:
                continue
            if not live.issuperset(ends):
                continue
            first, second = map(find, ends)
            if first == second:
                continue
            if second in busy and first not in holding:
                root[first] = second
            else:
                root[second] = first
        groups: dict[int, set[int]] = {}
        for number in rows:
            self.kept[number] = find(number)
            groups.setdefault(self.kept[number], set()).add(number)
        return {kept: group for kept, group in groups.items() if len(group) > 1}

    # -- branches --------------------------------------------------------------------------

    def read_switches(self) -> None:
        """Which ends of which branches are open, and the switches with an impedance."""
        sides = {
            "l": ("line", ("to_bus", "from_bus")),
            "t": ("trafo", ("hv_bus", "lv_bus")),
            "t3": ("trafo3w", ("hv_bus", "mv_bus", "lv_bus")),
        }
        ratio = float((self.net.get("user_pf_options") or {}).get("switch_rx_ratio", 2))
        apart, impedances = [], []
        for index, row in self._table("switch").items():
            closed, keys = _flag(row, "closed"), []
            if row["et"] == "b":
                ends = [self._bus("switch", index, row[column]) for column in ("bus", "element")]
                z = _or(_number(row, "z_ohm"), 0.0)
                if not closed:
                    apart.append(self._title("switch", index, row))
                elif z > 0.0 and all(map(self._live, ends)):
                    z *= self.base / _or(self.buses[ends[0]].vn_kv, 1.0) ** 2
                    share = math.hypot(1.0, ratio)
                    pi = _Pi(r=z * ratio / share, x=z / share)
                    keys = self._add_branch(_Ends(ends, True), pi, None)
                    impedances += keys
                elif ends[0] == ends[1]:
                    keys = [bus_key(ends[0])]
            elif row["et"] in sides:
                table, columns = sides[row["et"]]
                element = int(row["element"])
                of = self._table(table).get(element)
                if of is None:
                    raise CaseDocumentError(
                        f"switch {index} is on {table} {element}, which the network has not"
                    )
                side = next(
                    (column for column in columns if int(of[column]) == int(row["bus"])), None
                )
                if side is None:
                    raise CaseDocumentError(
                        f"switch {index} is on a bus that {table} {element} has not"
                    )
                if not closed:
                    self.open_ends.setdefault((table, element), set()).add(side)
            else:
                self.notes.append(
                    f"switch {index} is of a kind pandapower does not know ({row['et']})."
                )
            self._keep("switch", index, row, keys)
        if apart:
            self.notes.append(f"Open switches between buses keep them apart: {_some(apart)}.")
        if impedances:
            self.notes.append(
                f"Closed switches with an impedance are the lines {_some(impedances)}, with "
                f"{ratio:g} times as much resistance as reactance."
            )

    def _ends(self, table: str, index: int, row: Row, columns: tuple[str, ...]) -> _Ends:
        """Where the ends of a branch are: its buses, or new ones for the ends that are open.

        A branch that is out of service, or open at every end, stays on its buses.
        """
        buses = [self._bus(table, index, row[column]) for column in columns]
        in_service = _flag(row, "in_service")
        opened = {columns.index(side) for side in self.open_ends.get((table, index), ())}
        title = self._title(table, index, row)
        if not in_service:
            return _Ends(buses, False)
        if table == "line":
            dead = [place for place, bus in enumerate(buses) if not self._live(bus)]
            if len(dead) == 1 and dead[0] not in opened:
                self.at_dead_bus.append(title)
                opened.add(dead[0])
        neglected = (self.net.get("user_pf_options") or {}).get(
            "neglect_open_switch_branches", False
        )
        if opened and (neglected or len(opened) == len(columns)):
            self.notes.append(f"{title} is out of service here: its switches are open.")
            return _Ends(buses, False)
        for place in sorted(opened):
            buses[place] = self._new_bus(f"{title} open end", self.buses[buses[place]].vn_kv, True)
            self.opened.append(f"{title} ({bus_key(buses[place])})")
        return _Ends(buses, True)

    def _add_shunt(self, bus: int, mva: complex, in_service: bool) -> str:
        """A shunt that draws ``mva.real`` MW and supplies ``mva.imag`` MVAr at 1 pu."""
        key, ident = self._name(None, "shunt", bus)
        self.shunts.append(
            ShuntRecord(
                key=key, bus=bus, id=ident, g_mw=mva.real, b_mvar=mva.imag, in_service=in_service
            )
        )
        return key

    def _add_branch(
        self,
        ends: _Ends,
        pi: _Pi,
        limit_mva: float | None,
        rating: _Rating | None = None,
        row: Row | None = None,
    ) -> list[str]:
        """A branch as a line, or as a transformer when it has a ``rating``.

        Its keys, first the one of the branch, then those of the shunts that hold what it has
        to earth and its record has no field for. That is all it has between a bus and itself.
        Of a branch TENSA wrote that is noted for :meth:`_put_to_earth` instead.
        """
        start, end = ends.buses
        if start == end:
            series = 1.0 / complex(pi.r, pi.x) if pi.r or pi.x else 0j
            turn = 2.0 * math.cos(math.radians(pi.shift_deg)) / pi.ratio
            whole = series * (1.0 / pi.ratio**2 + 1.0 - turn) + pi.at_from / pi.ratio**2 + pi.at_to
            whole *= self.base
            shunt = [self._add_shunt(start, whole, ends.in_service)] if abs(whole) > 1e-12 else []
            self.looped.append(bus_key(start))
            return shunt
        key, ckt = self._name(row, "branch", start, end)
        if not pi.whole:
            self.broken.append(key)
        b_from, b_to = pi.at_from.imag, pi.at_to.imag
        # The charging both ends have alike is the branch's own, the rest a shunt.
        alike = min(b_from, b_to, key=abs) if b_from * b_to > 0.0 else 0.0
        if math.isclose(b_from, b_to, rel_tol=1e-9):
            alike = b_from
        common: dict[str, Any] = {
            "key": key,
            "from_bus": start,
            "to_bus": end,
            "ckt": ckt,
            "rate_a_mva": limit_mva,
            "in_service": ends.in_service,
        }
        record: LineRecord | TransformerRecord
        scale = 1.0
        if rating is None:
            self.lines.append(
                LineRecord(
                    r_pu=_finite(pi.r), x_pu=_finite(pi.x), b_pu=_finite(2.0 * alike), **common
                )
            )
        else:
            step_from = rating.from_kv / _or(self.buses[start].vn_kv, rating.from_kv)
            step_to = rating.to_kv / _or(self.buses[end].vn_kv, rating.to_kv)
            scale = self.base / rating.mva * step_from**2
            tap = pi.ratio * step_to / step_from
            self.transformers.append(
                TransformerRecord(
                    r_pu=_finite(pi.r / scale),
                    x_pu=_finite(pi.x / scale),
                    b_pu=_finite(2.0 * alike * scale),
                    rate_mva=rating.mva,
                    vn_from_kv=rating.from_kv,
                    vn_to_kv=rating.to_kv,
                    tap=1.0 if abs(tap - 1.0) < 1e-12 else _finite(tap),
                    shift_deg=_finite(pi.shift_deg),
                    **common,
                )
            )
        keys = [key]
        if self._own_name(row, "branch", start, end) is not None:
            record = self.lines[-1] if rating is None else self.transformers[-1]
            square = pi.ratio**2
            self.earth[key] = _Earth(
                record, square, scale, pi.at_from / square * self.base, pi.at_to * self.base
            )
            return keys
        # A branch to a dead bus carries nothing, so what it loses to earth goes with it.
        energised = ends.in_service and self._live(start) and self._live(end)
        for bus, earth, square in ((start, pi.at_from, pi.ratio**2), (end, pi.at_to, 1.0)):
            rest = complex(earth.real, earth.imag - alike) / square * self.base
            if cmath.isfinite(rest) and abs(rest) > 1e-12:
                keys.append(self._add_shunt(bus, rest, energised))
        if len(keys) > 1:
            self.lossy.append(key)
        return keys

    def read_lines(self) -> None:
        for index, row in self._table("line").items():
            first = self._bus("line", index, row["from_bus"])
            z_base = _or(self.buses[first].vn_kv, 1.0) ** 2 / self.base
            km = _or(_number(row, "length_km"), math.nan)
            parallel = _or(_number(row, "parallel"), 1.0)
            susceptance = 2.0 * math.pi * self.freq * _or(_number(row, "c_nf_per_km"), 0.0) * 1e-9
            earth = complex(_or(_number(row, "g_us_per_km"), 0.0) * 1e-6, susceptance)
            half = earth * km * parallel * z_base / 2.0
            pi = _Pi(
                r=_or(_number(row, "r_ohm_per_km"), math.nan) * km / parallel / z_base,
                x=_or(_number(row, "x_ohm_per_km"), math.nan) * km / parallel / z_base,
                at_from=half,
                at_to=half,
            )
            limit = _number(row, "max_i_ka")
            if limit is not None and limit >= _NO_RATING:
                limit = None
            if limit is not None:
                kv = _or(_number(self._table("bus")[int(row["from_bus"])], "vn_kv"), 0.0)
                limit *= math.sqrt(3.0) * kv * parallel * _allowed(row)
            ends = self._ends("line", index, row, ("from_bus", "to_bus"))
            self._keep("line", index, row, self._add_branch(ends, pi, limit, row=row))

    def read_transformers(self) -> None:
        voltages = {number: _or(self.buses[kept].vn_kv, 1.0) for number, kept in self.kept.items()}
        for table in ("trafo", "trafo3w"):
            for index, row in self._table(table).items():
                for column in ("hv_bus", "mv_bus", "lv_bus"):
                    if column in row:
                        self._bus(table, index, row[column])
        two, three, notes = _transformer_branches(self.net, voltages)
        self.notes += notes
        for index, row in self._table("trafo").items():
            size = float(row["sn_mva"]) * _or(_number(row, "parallel"), 1.0)
            rating = _Rating(size, float(row["vn_hv_kv"]), float(row["vn_lv_kv"]))
            limit = None if size >= _NO_RATING else size * _allowed(row)
            # In a network of build_network, which alone has this column, sn_mva is the base of
            # the impedance, and only max_loading_percent makes a rating of it.
            if _given(row.get("trafo_model")) and not _given(row.get("max_loading_percent")):
                limit = None
            ends = self._ends("trafo", index, row, ("hv_bus", "lv_bus"))
            keys = self._add_branch(ends, two[index], limit, rating, row)
            self._keep("trafo", index, row, keys)
        results = self._table("res_trafo3w")
        stars = []
        options = self.net.get("user_pf_options") or {}
        for index, row in self._table("trafo3w").items():
            title = self._title("trafo3w", index, row)
            ends = self._ends("trafo3w", index, row, ("hv_bus", "mv_bus", "lv_bus"))
            high = _or(self.buses[ends.buses[0]].vn_kv, 1.0)
            star = self._new_bus(f"{title} star point", high, ends.in_service, results.get(index))
            keys = [bus_key(star)]
            rated = float(row["vn_hv_kv"])
            for side, bus in zip(("hv", "mv", "lv"), ends.buses, strict=True):
                size = float(row[f"sn_{side}_mva"])
                rating = _Rating(size, rated, float(row[f"vn_{side}_kv"]))
                between = [bus, star] if side == "hv" else [star, bus]
                limit = None if size >= _NO_RATING else size * _allowed(row)
                part = _Ends(between, ends.in_service)
                keys += self._add_branch(part, three[index, side], limit, rating)
            losses = row.get("loss_side", options.get("trafo3w_losses", "hv"))
            if str(losses).lower() == "star":
                iron = _or(_number(row, "pfe_kw"), 0.0) / 1000.0
                drawn = float(row["sn_hv_mva"]) * _or(_number(row, "i0_percent"), 0.0) / 100.0
                loss = complex(iron, -math.sqrt(max(drawn**2 - iron**2, 0.0))) * (high / rated) ** 2
                if loss:
                    keys.append(self._add_shunt(star, loss, ends.in_service))
            stars.append(f"{title} ({bus_key(star)})")
            self._keep("trafo3w", index, row, keys)
        if stars:
            self.notes.append(
                "A three-winding transformer is three transformers that meet at a bus of their "
                f"own: {_some(stars)}."
            )

    def read_impedances(self) -> None:
        """The impedance elements, per unit on their own ``sn_mva``.

        One whose impedance is not the same from both ends, which a network reduced around a
        phase shifter has, is a phase shifter with a shunt at each end where the two are of
        one size. No branch with a ratio has two of different size.
        """
        unequal = []
        for index, row in self._table("impedance").items():
            size = float(row["sn_mva"])
            change = self.base / size
            there = complex(row["rft_pu"], row["xft_pu"]) * change
            back = complex(row["rtf_pu"], row["xtf_pu"]) * change
            at_from, at_to = (
                complex(_or(_number(row, f"g{end}_pu"), 0.0), _or(_number(row, f"b{end}_pu"), 0.0))
                / change
                for end in ("f", "t")
            )
            pi = _Pi(there.real, there.imag, at_from, at_to)
            if abs(there - back) > 1e-12 * abs(there):
                if not there or not back or not math.isclose(abs(there), abs(back), rel_tol=1e-9):
                    unequal.append(self._title("impedance", index, row))
                    self._leave_out("impedance", index, row)
                    continue
                turn = cmath.sqrt(back / there)
                series = 1.0 / there / turn
                pi = _Pi(
                    r=(1.0 / series).real,
                    x=(1.0 / series).imag,
                    at_from=1.0 / there + at_from - series,
                    at_to=1.0 / back + at_to - series,
                    shift_deg=math.degrees(cmath.phase(turn)),
                )
            ends = self._ends("impedance", index, row, ("from_bus", "to_bus"))
            kv = [_or(self.buses[bus].vn_kv, 1.0) for bus in ends.buses]
            as_line = kv[0] == kv[1] and not pi.shift_deg
            rating = None if as_line else _Rating(size, kv[0], kv[1])
            self._keep("impedance", index, row, self._add_branch(ends, pi, None, rating))
        if unequal:
            self.notes.append(
                f"NOT IN THE CASE: {_some(unequal)}. The impedance is of a different size from "
                "each end, which no branch of TENSA has, so a solution differs from pandapower's."
            )

    # -- what stands at a bus --------------------------------------------------------------

    def _add_load(
        self,
        bus: int,
        p_mw: float | None,
        q_mvar: float | None,
        in_service: bool,
        zip_: ZipFractions | None,
        row: Row | None = None,
    ) -> str:
        key, ident = self._name(row, "load", bus)
        self.loads.append(
            LoadRecord(
                key=key,
                bus=bus,
                id=ident,
                p_mw=p_mw,
                q_mvar=q_mvar,
                zip=zip_,
                in_service=in_service,
            )
        )
        return key

    def _pair(self, bus: int) -> tuple[int, int] | None:
        """The unit and the shunt TENSA put at a bus for its voltage dependence alone, by row,
        while they are of the same power and so cancel at 1 pu."""
        units, shunts = (
            [
                index
                for index, row in self._table(table).items()
                if row.get("tensa_of") == bus_key(bus) and int(row["bus"]) == bus
            ]
            for table in ("sgen", "shunt")
        )
        if len(units) != 1 or len(shunts) != 1:
            return None
        unit, shunt = self._table("sgen")[units[0]], self._table("shunt")[shunts[0]]
        same = all(_number(unit, name) == _number(shunt, name) for name in ("p_mw", "q_mvar"))
        return (units[0], shunts[0]) if same and _flag(unit, "in_service") else None

    def _dependence(self, bus: int) -> ZipFractions | None:
        """The voltage dependence of the loads TENSA wrote at a bus.

        pandapower applies the one a load has there to all the power of the bus, the units that
        hold no voltage and the pair of :meth:`_pair` included. It is worked back to the loads
        alone. None where a load of another make stands there or they do not agree.
        """
        there = [
            row
            for row in self._table("load").values()
            if _given(row.get("bus")) and int(row["bus"]) == bus and _flag(row, "in_service")
        ]
        columns = [f"const_{part}_{power}_percent" for power in "pq" for part in "zi"]
        splits = {tuple(_or(_number(row, name), 0.0) for name in columns) for row in there}
        ours = all(self._own_name(row, "load", bus) is not None for row in there)
        others = any(
            int(row["bus"]) == bus and _flag(row, "in_service")
            for table in ("motor", "ward", "xward", "asymmetric_load", "asymmetric_sgen")
            for row in self._table(table).values()
        )
        if not there or not ours or others or len(splits) != 1:
            return None
        pair = self._pair(bus)
        percent = next(iter(splits))
        shares: list[list[float]] = []
        for place, name in enumerate(("p_mw", "q_mvar")):

            def total(rows: Iterable[Row], name: str = name) -> float:
                return math.fsum(
                    _or(_number(row, name), 0.0) * _or(_number(row, "scaling"), 1.0)
                    for row in rows
                    if int(row["bus"]) == bus and _flag(row, "in_service")
                )

            drawn = total(there)
            whole = drawn - total(self._table("sgen").values()) + total(self._table("storage").values())
            impedance, current = (part / 100.0 * whole for part in percent[2 * place : 2 * place + 2])
            if pair is not None:
                impedance += _or(_number(self._table("shunt")[pair[1]], name), 0.0)
            if not drawn:
                if impedance or current:
                    return None
                shares.append([0.0, 0.0, 1.0])
                continue
            z, i = (0.0 if abs(part) < 1e-12 * abs(drawn) else part / drawn for part in (impedance, current))
            shares.append([z, i, 1.0 - z - i])
        return ZipFractions(p=shares[0], q=shares[1])

    def read_loads(self) -> None:
        """Loads, motors and the constant power of wards, each at the power it runs with."""
        splits: dict[int, set[tuple[float, ...]]] = {}

        def drawn(bus: int, *split: float) -> None:
            splits.setdefault(bus, set()).add(split or (0.0, 0.0, 0.0, 0.0))

        worked_back = {
            bus: found
            for bus in {int(row["bus"]) for row in self._table("load").values() if _given(row.get("tensa_key"))}
            if self.kept.get(bus) == bus and (found := self._dependence(bus)) is not None
        }
        for index, row in self._table("load").items():
            bus = self._bus("load", index, row["bus"])
            scaling = _or(_number(row, "scaling"), 1.0)
            parts = [
                _number(row, f"const_{part}_{power}_percent")
                for power in ("p", "q")
                for part in ("z", "i")
            ]
            zip_ = None
            if any(part is not None for part in parts):
                zp, ip, zq, iq = (_or(part, 0.0) / 100.0 for part in parts)
                zip_ = ZipFractions(p=[zp, ip, 1.0 - zp - ip], q=[zq, iq, 1.0 - zq - iq])
                if _flag(row, "in_service") and bus in worked_back:
                    zip_ = worked_back[bus]
                elif _flag(row, "in_service"):
                    drawn(bus, zp, ip, zq, iq)
                if zip_.constant_power():
                    # Every load of a network has the four columns, at zero until told otherwise.
                    zip_ = None
            elif _flag(row, "in_service"):
                drawn(bus)
            key = self._add_load(
                bus,
                _times(_number(row, "p_mw"), scaling),
                _times(_number(row, "q_mvar"), scaling),
                _flag(row, "in_service"),
                zip_,
                row,
            )
            self._keep("load", index, row, [key])
        motors = []
        for index, row in self._table("motor").items():
            bus = self._bus("motor", index, row["bus"])
            share = (
                _or(_number(row, "loading_percent"), 100.0)
                / 100.0
                * _or(_number(row, "scaling"), 1.0)
            )
            shaft, efficiency = _number(row, "pn_mech_mw"), _number(row, "efficiency_percent")
            factor = _number(row, "cos_phi")
            p = shaft / efficiency * 100.0 * share if shaft is not None and efficiency else None
            q = None
            if p is not None and factor:
                q = math.sqrt(max((p / factor) ** 2 - p**2, 0.0))
            key = self._add_load(bus, p, q, _flag(row, "in_service"), None)
            motors.append(key)
            if _flag(row, "in_service"):
                drawn(bus)
            self._keep("motor", index, row, [key])
        if motors:
            self.notes.append(
                f"Motors are loads with the power they draw at their loading: {_some(motors)}."
            )
        unbalanced = []
        for index, row in self._table("asymmetric_load").items():
            bus = self._bus("asymmetric_load", index, row["bus"])
            key = self._add_load(bus, *_three_phases(row), _flag(row, "in_service"), None)
            unbalanced.append(key)
            if _flag(row, "in_service"):
                drawn(bus)
            self._keep("asymmetric_load", index, row, [key])
        if unbalanced:
            self.notes.append(
                f"Loads given for each phase are the sum of the three: {_some(unbalanced)}."
            )
        steady = ZipFractions(p=[0.0, 0.0, 1.0], q=[0.0, 0.0, 1.0])
        for table in ("ward", "xward"):
            for index, row in self._table(table).items():
                bus = self._bus(table, index, row["bus"])
                on = _flag(row, "in_service")
                keys = []
                p, q = _number(row, "ps_mw"), _number(row, "qs_mvar")
                if p or q:
                    keys.append(self._add_load(bus, p, q, on, steady))
                    if on:
                        drawn(bus)
                loss = complex(_or(_number(row, "pz_mw"), 0.0), -_or(_number(row, "qz_mvar"), 0.0))
                if loss:
                    keys.append(self._add_shunt(bus, loss, on))
                if table == "xward":
                    keys += self._xward_source(index, row, bus, on)
                self._keep(table, index, row, keys)
                self.notes.append(
                    f"{self._title(table, index, row)} ({table}) is held as {', '.join(keys) or 'nothing: it is all zero'}."
                )
        for table in ("sgen", "storage", "asymmetric_sgen"):
            for index, row in self._table(table).items():
                bus = self._bus(table, index, row["bus"])
                if _flag(row, "in_service") and bus not in worked_back:
                    drawn(bus)
        mixed = [bus_key(bus) for bus, found in splits.items() if len(found) > 1]
        if mixed:
            self.notes.append(
                f"At {_some(mixed)} not everything depends on the voltage alike. Each load has its "
                "own dependence here; pandapower applies the mean of the loads to all of it, so "
                "its solution there is another."
            )

    def _xward_source(self, index: int, row: Row, bus: int, on: bool) -> list[str]:
        """The voltage source of an extended ward, behind its impedance on a bus of its own."""
        on = on and self._live(bus)
        kv = self.buses[bus].vn_kv
        inner = self._new_bus(
            f"{self._title('xward', index, row)} internal",
            kv,
            on,
            self._table("res_xward").get(index),
        )
        z_base = _or(kv, 1.0) ** 2 / self.base
        pi = _Pi(
            _or(_number(row, "r_ohm"), math.nan) / z_base,
            _or(_number(row, "x_ohm"), math.nan) / z_base,
        )
        keys = [bus_key(inner), *self._add_branch(_Ends([bus, inner], on), pi, None)]
        voltage = _number(row, "vm_pu")
        if on:
            self._hold(inner, voltage, "pv")
        return [*keys, self._add_generator(inner, on, p_mw=0.0, v_set_pu=voltage)]

    def read_shunts(self) -> None:
        table = self.net.get("shunt_characteristic_table")
        unlisted = []
        for index, row in self._table("shunt").items():
            bus = self._bus("shunt", index, row["bus"])
            pair = self._pair(bus) if _given(row.get("tensa_of")) else None
            if self._of_branch(bus, row) or (pair is not None and pair[1] == index):
                continue
            step = _or(_number(row, "step"), 1.0)
            p, q = _times(_number(row, "p_mw"), step), _times(_number(row, "q_mvar"), step)
            if _flag(row, "step_dependency_table"):
                number, listed = row.get("id_characteristic_table"), None
                if table is not None and _given(number):
                    listed = table[(table["id_characteristic"] == number) & (table["step"] == step)]
                if listed is None or listed.empty:
                    unlisted.append(self._title("shunt", index, row))
                    p = q = None
                else:
                    at = listed.iloc[0].to_dict()
                    p, q = _number(at, "p_mw"), _number(at, "q_mvar")
            kv = _or(self.buses[bus].vn_kv, 1.0)
            square = (kv / _or(_number(row, "vn_kv"), kv)) ** 2
            key, ident = self._name(row, "shunt", bus)
            record = ShuntRecord(
                key=key,
                bus=bus,
                id=ident,
                g_mw=_times(p, square),
                b_mvar=_times(q, -square),
                in_service=_flag(row, "in_service"),
            )
            self.shunts.append(record)
            self._keep("shunt", index, row, [record.key])
        if unlisted:
            self.notes.append(
                f"The table over the step has no row for the step of {_some(unlisted)}: its power is left open."
            )

    def _of_branch(self, bus: int, row: Row) -> bool:
        """Take a shunt TENSA wrote for what a branch has to earth back into the branch."""
        earth = self.earth.get(str(row.get("tensa_of")))
        if earth is None or bus not in (earth.record.from_bus, earth.record.to_bus):
            return False
        drawn = complex(_or(_number(row, "p_mw"), 0.0), -_or(_number(row, "q_mvar"), 0.0))
        if bus == earth.record.from_bus:
            earth.at_from += drawn
        else:
            earth.at_to += drawn
        return True

    def _put_to_earth(self) -> None:
        """Give each branch TENSA wrote what it has to earth: what both ends have alike as its
        charging and its conductance ``g``, the rest as that of one end."""
        for earth in self.earth.values():
            ends = [
                earth.at_from * earth.square * earth.scale / self.base,
                earth.at_to * earth.scale / self.base,
            ]
            more: dict[str, Any] = {}
            alike = {}
            for name, values in (("g", [end.real for end in ends]), ("b", [end.imag for end in ends])):
                # A value that comes back from another base ends in the last digits only.
                first, second = (0.0 if abs(value) < 1e-13 else value for value in values)
                common = min(first, second, key=abs) if first * second > 0.0 else 0.0
                if math.isclose(first, second, rel_tol=1e-9):
                    common = first = second
                alike[name] = 2.0 * common
                for end, value in (("1", first - common), ("2", second - common)):
                    if value:
                        more[f"{name}{end}"] = value
            if alike["g"]:
                more["g"] = alike["g"]
            earth.record.b_pu = alike["b"]
            earth.record.more.update(more)

    # -- generators ------------------------------------------------------------------------

    def _hold(self, bus: int, voltage: float | None, kind: str) -> None:
        """Note that a unit in service holds the voltage of a bus, or its angle too."""
        record = self.buses[bus]
        if not record.in_service:
            return
        if voltage is not None:
            self.held.setdefault(bus, voltage)
        if record.type != "ref":
            self.buses[bus] = record.model_copy(update={"type": kind})

    def _add_generator(
        self,
        bus: int,
        in_service: bool,
        op: Row | None = None,
        row: Row | None = None,
        **values: Any,
    ) -> str:
        key, ident = self._name(row, "gen", bus)
        limits = {name: value for name, value in (op or {}).items() if value is not None}
        self.generators.append(
            GeneratorRecord(
                key=key,
                bus=bus,
                id=ident,
                op=GeneratorOp(**limits) if limits else None,
                in_service=in_service,
                **values,
            )
        )
        return key

    def _machine(self, row: Row, bus: int) -> Row:
        """The rating of a machine and its source impedance, on that rating and its voltage."""
        size, ohm, factor = (_number(row, name) for name in ("sn_mva", "rdss_ohm", "cos_phi"))
        kv = _or(_number(row, "vn_kv"), _or(self.buses[bus].vn_kv, 1.0))
        return {
            "mbase_mva": size,
            "x_subtransient_pu": _number(row, "xdss_pu"),
            "r_source_pu": ohm * size / kv**2 if ohm is not None and size else None,
            "rated_power_factor": factor if factor is not None and 0.0 < factor <= 1.0 else None,
        }

    def _without_highest_loading(self) -> str:
        """The tables of branches in which no row says how far it may be loaded."""
        called = {"line": "lines", "trafo": "transformers", "trafo3w": "three-winding transformers"}
        free = [
            name
            for table, name in called.items()
            if (rows := self._table(table))
            and not any(_given(row.get("max_loading_percent")) for row in rows.values())
        ]
        return " and ".join(free)

    def _network_behind(self, row: Row) -> Row:
        """The impedance that gives the short-circuit power of an external grid at 1 pu, on the base
        of the unit, or nothing where the grid has none or the row says the machine behind it.
        IEC 60909 corrects no such impedance."""
        power, ratio = _number(row, "s_sc_max_mva"), _or(_number(row, "rx_max"), 0.0)
        if _given(row.get("xdss_pu")) or power is None or power <= 0.0 or ratio < 0.0:
            return {}
        reactance = (_number(row, "sn_mva") or self.base) / power / math.hypot(1.0, ratio)
        return {
            "x_subtransient_pu": reactance,
            "r_source_pu": ratio * reactance,
            "rated_power_factor": 1.0,
        }

    def read_generators(self) -> None:
        """The units that hold a voltage, the references first, then those that hold none.

        The order matters: the first unit of a reference bus is the one that meets the balance.
        """
        results = self._table("res_ext_grid")
        for index, row in self._table("ext_grid").items():
            bus, on = self._bus("ext_grid", index, row["bus"]), _flag(row, "in_service")
            voltage = _number(row, "vm_pu")
            if on and self._live(bus):
                if self.buses[bus].type != "ref":
                    angle = _or(_number(row, "va_degree"), 0.0)
                    self.buses[bus] = self.buses[bus].model_copy(update={"angle_deg": angle})
                self._hold(bus, voltage, "ref")
            solved = results.get(index, {}) if on else {}
            key = self._add_generator(
                bus,
                on,
                _limits(row),
                row,
                p_mw=_number(solved, "p_mw")
                if _given(solved.get("p_mw"))
                else _number(row, "p_mw"),
                q_mvar=_number(solved, "q_mvar")
                if _given(solved.get("q_mvar"))
                else _number(row, "q_mvar"),
                v_set_pu=voltage,
                angle_set_deg=_or(_number(row, "va_degree"), 0.0),
                q_min_mvar=_number(row, "min_q_mvar"),
                q_max_mvar=_number(row, "max_q_mvar"),
                **(self._machine(row, bus) | self._network_behind(row)),
            )
            self._keep("ext_grid", index, row, [key])
        results = self._table("res_gen")
        units = sorted(self._table("gen").items(), key=lambda item: not _flag(item[1], "slack"))
        for index, row in units:
            bus, on = self._bus("gen", index, row["bus"]), _flag(row, "in_service")
            voltage = _number(row, "vm_pu")
            if on and self._live(bus):
                slack = _flag(row, "slack")
                if slack and self.buses[bus].type != "ref":
                    # pandapower has a generator that is the reference at an angle of zero.
                    self.buses[bus] = self.buses[bus].model_copy(update={"angle_deg": 0.0})
                self._hold(bus, voltage, "ref" if slack else "pv")
            solved = results.get(index, {}) if on else {}
            key = self._add_generator(
                bus,
                on,
                _limits(row),
                row,
                p_mw=_times(_number(row, "p_mw"), _or(_number(row, "scaling"), 1.0)),
                q_mvar=_number(solved, "q_mvar")
                if _given(solved.get("q_mvar"))
                else _number(row, "q_mvar"),
                v_set_pu=voltage,
                q_min_mvar=_number(row, "min_q_mvar"),
                q_max_mvar=_number(row, "max_q_mvar"),
                **self._machine(row, bus),
            )
            self._keep("gen", index, row, [key])
        self._read_dc_lines()

    def _read_dc_lines(self) -> None:
        """A DC line as pandapower solves it: what is sent leaves one bus, the rest arrives."""
        links = []
        for index, row in self._table("dcline").items():
            on = _flag(row, "in_service")
            power = _or(_number(row, "p_mw"), 0.0)
            sent = abs(power)
            lost = sent * _or(_number(row, "loss_percent"), 0.0) / 100.0 + _or(
                _number(row, "loss_mw"), 0.0
            )
            forward = power > 0.0
            most = _number(row, "max_p_mw")
            keys = []
            for end, leaves in (("from", forward), ("to", not forward)):
                bus = self._bus("dcline", index, row[f"{end}_bus"])
                voltage = _number(row, f"vm_{end}_pu")
                if on:
                    self._hold(bus, voltage, "pv")
                span = (
                    {}
                    if most is None
                    else {"p_min_mw": -most if leaves else 0.0, "p_max_mw": 0.0 if leaves else most}
                )
                keys.append(
                    self._add_generator(
                        bus,
                        on,
                        span,
                        p_mw=-sent if leaves else sent - lost,
                        v_set_pu=voltage,
                        q_min_mvar=_number(row, f"min_q_{end}_mvar"),
                        q_max_mvar=_number(row, f"max_q_{end}_mvar"),
                    )
                )
            links.append(f"{self._title('dcline', index, row)} ({' and '.join(keys)})")
            self._keep("dcline", index, row, keys)
        if links:
            self.notes.append(
                "A DC line is a generator at each end, with the power it carries now. Nothing "
                f"ties the two together when one is changed: {_some(links)}."
            )

    def read_injections(self) -> None:
        """The units that give a fixed power: static generators and storages."""
        for index, row in self._table("sgen").items():
            bus = self._bus("sgen", index, row["bus"])
            pair = self._pair(bus) if _given(row.get("tensa_of")) else None
            if pair is not None and pair[0] == index:
                continue
            scaling = _or(_number(row, "scaling"), 1.0)
            key = self._inject(
                bus,
                row,
                _times(_number(row, "p_mw"), scaling),
                _times(_number(row, "q_mvar"), scaling),
                (_number(row, "min_q_mvar"), _number(row, "max_q_mvar")),
                _limits(row),
            )
            self._keep("sgen", index, row, [key])
        for index, row in self._table("asymmetric_sgen").items():
            bus = self._bus("asymmetric_sgen", index, row["bus"])
            key = self._inject(bus, row, *_three_phases(row), (None, None), {})
            self.notes.append(f"{key} is given for each phase and is the sum of the three here.")
            self._keep("asymmetric_sgen", index, row, [key])
        stores = []
        for index, row in self._table("storage").items():
            bus = self._bus("storage", index, row["bus"])
            # What a storage takes is positive in pandapower, what a generator gives here.
            turned = -_or(_number(row, "scaling"), 1.0)
            low, high = _number(row, "min_p_mw"), _number(row, "max_p_mw")
            key = self._inject(
                bus,
                row,
                _times(_number(row, "p_mw"), turned),
                _times(_number(row, "q_mvar"), turned),
                (
                    _times(_number(row, "max_q_mvar"), -1.0),
                    _times(_number(row, "min_q_mvar"), -1.0),
                ),
                {"p_min_mw": _times(high, -1.0), "p_max_mw": _times(low, -1.0)},
            )
            stores.append(key)
            self._keep("storage", index, row, [key])
        if stores:
            self.notes.append(
                f"Storages are generators, negative while they charge: {_some(stores)}. How much "
                "energy they hold is kept with the network and used by no analysis."
            )
        if self.fixed:
            self.notes.append(
                f"{_some(self.fixed)}: the unit gives a fixed reactive power at a bus whose voltage "
                "another one holds. TENSA has no mark for that, so it has the set-point of the "
                "bus and both its reactive limits at its output."
            )

    def _inject(
        self,
        bus: int,
        row: Row,
        p_mw: float | None,
        q_mvar: float | None,
        q_limits: tuple[float | None, float | None],
        op: Row,
    ) -> str:
        voltage = self.held.get(bus)
        own = self._own_name(row, "gen", bus) is not None
        if own:
            # Its set-point is written beside it, whatever another unit holds the bus at.
            voltage = _number(row, "vm_pu")
        fixed = not own and voltage is not None and not (_flag(row, "controllable") and None not in q_limits)
        if fixed:
            q_limits = (q_mvar, q_mvar)
        key = self._add_generator(
            bus,
            _flag(row, "in_service"),
            op,
            row,
            p_mw=p_mw,
            q_mvar=q_mvar,
            v_set_pu=voltage,
            q_min_mvar=q_limits[0],
            q_max_mvar=q_limits[1],
            **self._machine(row, bus),
        )
        if fixed:
            self.fixed.append(key)
        return key

    # -- costs and the rest ----------------------------------------------------------------

    def read_costs(self) -> None:
        """The cost of each unit. That of a storage is turned with the sign of its power."""
        places = {record.key: place for place, record in enumerate(self.generators)}
        priced: set[str] = set()
        no_place, reactive, twice = [], [], []
        for table in ("poly_cost", "pwl_cost"):
            for index, row in self._table(table).items():
                kind, element = str(row["et"]), int(row["element"])
                names = self.elements.get(kind, {}).get(str(element), {}).get("keys", [])
                sign = -1.0 if kind == "storage" else 1.0
                curve = None
                if kind in ("gen", "ext_grid", "sgen", "storage") and names:
                    if table == "poly_cost":
                        curve = _polynomial(row, sign)
                        if _number(row, "cq1_eur_per_mvar") or _number(row, "cq2_eur_per_mvar2"):
                            reactive.append(names[0])
                    elif row.get("power_type", "p") == "p":
                        curve = _piecewise(index, row["points"], sign)
                    else:
                        reactive.append(names[0])
                else:
                    no_place.append(f"{kind} {element}")
                if curve is not None and names[0] in priced:
                    twice.append(names[0])
                    curve = None
                if curve is not None:
                    priced.add(names[0])
                    unit = self.generators[places[names[0]]]
                    op = (unit.op or GeneratorOp()).model_copy(update={"cost": curve})
                    self.generators[places[names[0]]] = unit.model_copy(update={"op": op})
                self._keep(table, index, row, names[:1] if curve is not None else [])
        if priced:
            self.notes.append("Costs are in euro in pandapower. The numbers are taken as they are.")
            if free := self._without_highest_loading():
                self.notes.append(
                    f"The file gives no highest loading (max_loading_percent) for {free}, so an "
                    "optimal power flow of pandapower itself loads them without a limit. Here it "
                    "holds every branch to its rating."
                )
        if no_place:
            self.notes.append(
                f"Costs of these have no place in a case and are kept aside: {_some(no_place)}."
            )
        if reactive:
            self.notes.append(f"Costs of reactive power are kept aside: {_some(reactive)}.")
        if twice:
            self.notes.append(
                f"More than one cost is given for {_some(twice)}; the first is taken."
            )

    def read_rest(self) -> Row:
        """What has no place in the document, for ``ext``, with a note on each kind of it."""
        from pandapower.create import create_empty_network

        empty = create_empty_network()
        settings: Row = {}
        for name in self.net:
            value = self.net[name]
            if name.startswith(("_", "res_")) or name in HELD_COLUMNS or name in _NOT_SETTINGS:
                continue
            if hasattr(value, "to_dict") and hasattr(value, "columns"):
                for index, row in value.to_dict("index").items():
                    self.left_out.setdefault(name, {})[str(index)] = {
                        str(column): _plain(cell) for column, cell in row.items() if _given(cell)
                    }
            elif name not in empty or _plain(value) != _plain(empty[name]):
                settings[name] = _plain(value)
        devices = [name for name in self.left_out if name in _POWER_DEVICES]
        if devices:
            counted = (f"{name} ({len(self.left_out[name])})" for name in devices)
            self.notes.append(
                f"NOT IN THE CASE: {_some(counted)}. TENSA has no element for these, so a solution "
                "differs from pandapower's. Their values are kept with the network."
            )
        if "controller" in self.left_out:
            self.notes.append(
                "Controllers are not run: tap positions and set-points are as the network has them."
            )
        others = [
            name for name in self.left_out if name not in (*devices, "controller", "impedance")
        ]
        if others:
            self.notes.append(f"Kept with the network and not used: {_some(others)}.")
        used = {"trafo_model", "trafo3w_losses", "switch_rx_ratio", "neglect_open_switch_branches"}
        unused = sorted(set(settings.get("user_pf_options") or {}) - used)
        if unused:
            self.notes.append(
                f"The network sets options for pandapower's power flow that are no part of a case: {_some(unused)}."
            )
        columns = {
            table: sorted(
                {name for held in rows.values() for name in held.get("columns", {})}
                - HELD_COLUMNS[table]
                - WORKED_OUT_COLUMNS.get(table, frozenset())
            )
            for table, rows in self.elements.items()
        }
        listed = "; ".join(
            f"{table}: {', '.join(names)}" for table, names in columns.items() if names
        )
        if listed:
            self.notes.append(
                "A case has no field for these columns of the network. They are kept in "
                f"ext.pandapower.elements and no analysis reads them: {listed}."
            )
        kept: Row = {"elements": self.elements}
        if self.left_out:
            kept["tables"] = self.left_out
        if settings:
            kept["network"] = settings
        return kept

    def document(self) -> CaseDocument:
        """The document, every table read in the order each depends on the one before."""
        self.read_buses()
        self.read_switches()
        self.read_lines()
        self.read_transformers()
        self.read_impedances()
        self.read_generators()
        self.read_loads()
        self.read_shunts()
        self.read_injections()
        self.read_costs()
        self._put_to_earth()
        if self.opened:
            self.notes.append(
                "An open switch takes a branch off its bus. It stays charged from the other end, "
                f"with a bus of its own at the open one: {_some(self.opened)}."
            )
        if self.at_dead_bus:
            self.notes.append(
                "These lines end at a bus that is out of service. As in pandapower they stay "
                f"charged from the other end, open at this one: {_some(self.at_dead_bus)}."
            )
        if self.looped:
            self.notes.append(
                f"Branches with both ends joined at {_some(self.looped)} are held as what they draw there."
            )
        if self.lossy:
            self.notes.append(
                f"What {_some(self.lossy)} loses to earth is a shunt at each end, because a branch "
                "of TENSA has no field for it. The flow of the branch is without it."
            )
        if self.broken:
            self.notes.append(
                f"The network gives no usable impedance for {_some(self.broken)}: left open."
            )
        rest = self.read_rest()
        named: list[LineRecord | TransformerRecord | GeneratorRecord | LoadRecord | ShuntRecord]
        named = [*self.lines, *self.transformers, *self.generators, *self.loads, *self.shunts]
        for record in named:
            record.name = self.names.get(record.key)
        return CaseDocument(
            name=self.name,
            base_mva=self.base,
            freq_hz=self.freq,
            buses=list(self.buses.values()),
            lines=self.lines,
            transformers=self.transformers,
            generators=self.generators,
            loads=self.loads,
            shunts=self.shunts,
            notes=self.notes,
            ext={"pandapower": rest},
        )


def _finite(value: float) -> float | None:
    return value if math.isfinite(value) else None


def _times(value: float | None, factor: float) -> float | None:
    """``value`` times ``factor``, without a minus sign on a zero."""
    return None if value is None else value * factor + 0.0


def _allowed(row: Row) -> float:
    """The part of its rating a branch may be loaded to: ``df`` and ``max_loading_percent``."""
    return _or(_number(row, "df"), 1.0) * _or(_number(row, "max_loading_percent"), 100.0) / 100.0


def _limits(row: Row) -> Row:
    return {"p_min_mw": _number(row, "min_p_mw"), "p_max_mw": _number(row, "max_p_mw")}


def _three_phases(row: Row) -> tuple[float, float]:
    """The power of an element given phase by phase, all three together."""
    scaling = _or(_number(row, "scaling"), 1.0)
    p, q = (
        sum(_or(_number(row, f"{name}_{phase}_{unit}"), 0.0) for phase in "abc") * scaling
        for name, unit in (("p", "mw"), ("q", "mvar"))
    )
    return p, q


def _polynomial(row: Row, sign: float) -> CostCurveRecord:
    """The cost of active power, highest degree first."""
    square, slope, fixed = (
        _or(_number(row, column), 0.0)
        for column in ("cp2_eur_per_mw2", "cp1_eur_per_mw", "cp0_eur")
    )
    coefficients = [slope * sign + 0.0, fixed]
    return CostCurveRecord(
        kind="polynomial", coefficients=[square, *coefficients] if square else coefficients
    )


def _piecewise(index: int, points: Any, sign: float) -> CostCurveRecord:
    """Slopes over ranges of power as points of a curve that would meet zero at no power."""
    ranges = [[float(value) for value in item] for item in points]
    if sign < 0.0:
        ranges = [[-high + 0.0, -low + 0.0, -slope] for low, high, slope in reversed(ranges)]
    ranges = [item for item in ranges if item[1] > item[0]]
    if not ranges or any(
        before[1] != after[0] for before, after in zip(ranges, ranges[1:], strict=False)
    ):
        raise CaseDocumentError(f"the ranges of pwl_cost {index} do not follow one another")
    curve = [[ranges[0][0], ranges[0][0] * ranges[0][2]]]
    for low, high, slope in ranges:
        curve.append([high, curve[-1][1] + (high - low) * slope])
    return CostCurveRecord(kind="piecewise", points=curve)


def document_from_network(net: Any, name: str) -> CaseDocument:
    """The case document of a pandapower network, which is left as it is.

    Voltages, and the power of external grids, come from the results in the network where it
    holds any, as the state the case stores. Raises :class:`CaseDocumentError` for a network
    that refers to elements it has not or that pandapower itself could not solve.
    """
    base, freq = float(net.sn_mva), float(net.f_hz)
    if not base > 0.0:
        raise CaseDocumentError("the network has no power base (sn_mva)")
    if not len(net.bus):
        raise CaseDocumentError("the network has no bus")
    return _Reader(net=net, name=name, base=base, freq=freq).document()


def read_pandapower_file(path: Path) -> CaseDocument:
    """The case document of a network saved with pandapower's ``to_json``.

    The file is read by pandapower's ``from_json``, which also brings the form of an older
    version up to date. It trusts the file: a value in it can name a module and a class, which
    pandapower imports and, for its own kinds of object (controllers, characteristics), makes.
    Importing a module runs it, so open only files from someone you trust, as with any case
    file. An object whose class is not installed here is kept as the data it was saved with.
    """
    from pandapower.auxiliary import pandapowerNet
    from pandapower.file_io import from_json

    content = path.read_bytes()
    with path.open(encoding="utf-8") as file:
        try:
            net = from_json(file, ignore_unknown_objects=True)
        except Exception as exc:
            # Its reader stops with whatever error the part of the file it was at gives.
            raise CaseDocumentError(f"{path.name} is not a pandapower network: {exc}") from exc
    if not isinstance(net, pandapowerNet):
        raise CaseDocumentError(f"{path.name} is JSON, but not a pandapower network")
    document = document_from_network(net, path.stem)
    source = CaseSource(
        format="pandapower", files=[path.name], sha256=[hashlib.sha256(content).hexdigest()]
    )
    return document.model_copy(update={"source": source})


__all__ = ["HELD_COLUMNS", "WORKED_OUT_COLUMNS", "document_from_network", "read_pandapower_file"]
