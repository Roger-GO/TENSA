"""Write the case as a pandapower network for a person to open in pandapower.

``build_network`` makes the network TENSA solves, whose rows carry TENSA's keys. A file is for
someone else, so here the same network gets what a solution does not need and pandapower has a
place for: the names of the elements, the ratio of a transformer as the position of its tap
changer, the costs, the steps of a switched shunt, a battery as a storage, a DC line as one
element, the zones and the voltages the case states. Its power flow is that of the case.

pandapower keeps any column it does not know. The columns TENSA adds are ``tensa_key`` and
``tensa_id`` (what the element is called here), ``tensa_of`` (the branch or the bus a row
belongs to that stands for no element of its own), and, where pandapower has no column in one
table for what it has in another, that other table's name for it: ``q_mvar`` of ``gen`` and
``ext_grid``, ``vm_pu`` of ``sgen``, and the machine columns of ``ext_grid``.
``document_from_network`` reads them all.
"""

from __future__ import annotations

import cmath
import math
from collections.abc import Iterable, Mapping
from typing import Any, Final

from tensa.engines.angle_limits import branches_of
from tensa.engines.case_doc import (
    CaseDocument,
    CostCurveRecord,
    DeviceRecord,
    GeneratorRecord,
)
from tensa.engines.keys import named
from tensa.engines.left_out import absent_as_zero, left_out, left_out_of_statics
from tensa.engines.pandapower.network import BuiltNetwork, GeneratorRow, build_network
from tensa.engines.pandapower.read import HELD_COLUMNS, WORKED_OUT_COLUMNS
from tensa.engines.to_earth import switched_blocks
from tensa.engines.zero_sequence import case_power_factor, has_reactance

#: The parts of a case (``left_out``) the network has a column or a table for.
_HOLDS: Final = frozenset(
    {"frequency", "bus_names", "line_names", "transformer_names", "device_names", "zones", "earth"}
    | {"voltage_dependence", "machine_base", "source_impedance", "subtransient", "costs", "remote_buses", "unit_angle", "rated_power_factor"}
)
_FORM: Final = "A pandapower network"


def network_for_file(document: CaseDocument) -> tuple[Any, list[str]]:
    """The network of ``document`` as a file has it, and what the file does not hold."""
    built = build_network(document)
    kept = _Kept(document)
    holds = set(_HOLDS)
    notes = [*built.notes]
    _name_elements(built)
    _put_state(built)
    _put_transformers(built, notes)
    _put_machines(built, notes)
    _put_costs(built, notes)
    holds |= _put_steps(built, notes)
    kept.put_back(built, notes)
    _put_storages(built, kept, notes)
    if kept.elements:
        holds.add("ext.pandapower")
    branches = branches_of(document)
    notes += absent_as_zero(
        document,
        ("reactance of branches", [branch.key for branch in branches if branch.x_pu is None]),
        (
            "source resistance of generators",
            [u.key for u in document.generators if u.r_source_pu is None and u.x_subtransient_pu is not None],
        ),
    )
    if document.freq_hz is None:
        notes.append("The case gives no frequency; pandapower needs one, and the file says 60 Hz.")
    dead = {bus.number for bus in document.buses if not bus.in_service or bus.type == "isolated"}
    if off := [
        branch.key
        for branch in branches
        if branch.in_service and dead & {branch.from_bus, branch.to_bus}
    ]:
        notes.append(
            f"The branches {named(off)} end at a bus that is out of service, and are out of service in "
            "the file: pandapower would leave a line charged from its other end."
        )
    if built.pairs:
        notes.append(
            f"At {named([built.buses[bus].key for bus in built.pairs])} a unit and a shunt of the same "
            "power are added, which cancel at 1 pu: pandapower has no other way to hold loads that "
            "follow the voltage beside a unit that gives a fixed power."
        )
    if mixed := _mixed_loads(document):
        notes.append(
            f"The loads at {named(mixed)} follow the voltage each in its own way. pandapower takes the "
            "mean of a bus, so each load there has the mean by power, which gives the case's sum."
        )
    notes += left_out(document, _FORM, holds)
    notes += left_out_of_statics(document, _FORM)
    return built.net, notes


def _mixed_loads(document: CaseDocument) -> list[str]:
    """The buses whose loads in service differ in how they follow the voltage."""
    found: dict[int, set[tuple[float, ...]]] = {}
    for load in document.loads:
        if load.in_service:
            split = (*load.zip.p[:2], *load.zip.q[:2]) if load.zip else (0.0, 0.0, 0.0, 0.0)
            found.setdefault(load.bus, set()).add(split)
    keys = {bus.number: bus.key for bus in document.buses}
    return [keys[bus] for bus, splits in found.items() if len(splits) > 1]


def _put(net: Any, table: str, column: str, values: Mapping[int, Any]) -> None:
    """Set a column of a table for the rows of ``values``, adding it where it is not there."""
    import pandas as pd  # type: ignore[import-untyped]

    if not values:
        return
    frame = net[table]
    numbers = all(isinstance(v, int | float) and not isinstance(v, bool) for v in values.values())
    if column not in frame:
        frame[column] = pd.Series(
            math.nan if numbers else None, index=frame.index, dtype=float if numbers else object
        )
    elif not (numbers and frame[column].dtype.kind == "f"):
        frame[column] = frame[column].astype(object)
    for index, value in values.items():
        frame.at[index, column] = value


def _name_elements(built: BuiltNetwork) -> None:
    """The case's names in ``name`` and TENSA's keys and ids in columns of their own."""
    document, net = built.document, built.net
    of_element: dict[str, tuple[str, int]] = {bus.key: ("bus", bus.number) for bus in document.buses}
    of_element |= {row.key: (row.table, row.index) for row in built.branches}
    of_element |= {row.key: (row.table, row.index) for row in built.generators}
    of_element |= {key: ("load", index) for key, index in built.loads.items()}
    of_element |= {key: ("shunt", index) for key, index in built.shunts.items()}
    for table in ("bus", "line", "trafo", "load", "shunt", "gen", "sgen", "ext_grid"):
        net[table]["name"] = net[table]["name"].astype(object)
        for column in ("name", "tensa_key", "tensa_id"):
            net[table][column] = None
        net[table]["tensa_of"] = None
    records: Iterable[Any] = (
        *document.buses,
        *document.lines,
        *document.transformers,
        *document.generators,
        *document.loads,
        *document.shunts,
    )
    for record in records:
        table, index = of_element[record.key]
        net[table].at[index, "name"] = record.name
        net[table].at[index, "tensa_key"] = record.key
        net[table].at[index, "tensa_id"] = getattr(record, "ckt", getattr(record, "id", None))
    for row in built.branches:
        for index in row.shunts:
            net.shunt.at[index, "tensa_of"] = row.key
            net.shunt.at[index, "name"] = f"{row.key} to earth"
    for bus, (unit, shunt) in built.pairs.items():
        for table, index in (("sgen", unit), ("shunt", shunt)):
            net[table].at[index, "tensa_of"] = built.buses[bus].key
            net[table].at[index, "name"] = f"{built.buses[bus].key} voltage dependence"


def _put_state(built: BuiltNetwork) -> None:
    """The zones, and the voltages the case states as the results of the network."""
    import pandas as pd

    net, buses = built.net, built.document.buses
    _put(net, "bus", "zone", {bus.number: str(bus.zone) for bus in buses if bus.zone is not None})
    if any(bus.v_pu is not None or bus.angle_deg is not None for bus in buses):
        state = pd.DataFrame(
            {
                "vm_pu": [math.nan if bus.v_pu is None else bus.v_pu for bus in buses],
                "va_degree": [math.nan if bus.angle_deg is None else bus.angle_deg for bus in buses],
            },
            index=[bus.number for bus in buses],
        ).reindex(net.bus.index)
        net.res_bus = state.assign(p_mw=math.nan, q_mvar=math.nan)


def _put_transformers(built: BuiltNetwork, notes: list[str]) -> None:
    """The rated voltages of a transformer as they are, and its ratio as a tap changer.

    ``build_network`` puts the whole ratio into the rated voltage of the first winding. Here it
    is one step of the tap changer on that side, of the size of the ratio. The impedance goes to
    the second winding's rated voltage, which pandapower refers it to.
    """
    net = built.net
    rows = {row.key: row for row in built.branches}
    unrated: list[str] = []
    for transformer in built.document.transformers:
        row = rows[transformer.key]
        ends = [built.buses[number].vn_kv or 1.0 for number in (row.from_bus, row.to_bus)]
        rated = [transformer.vn_from_kv or ends[0], transformer.vn_to_kv or ends[1]]
        steps = [voltage / base for voltage, base in zip(rated, ends, strict=True)]
        change = (steps[0] / steps[1]) ** 2
        tap = 1.0 if transformer.tap is None else transformer.tap
        at = net.trafo.loc[row.index]
        values: dict[str, Any] = {
            "vn_hv_kv": rated[0],
            "vn_lv_kv": rated[1],
            "vk_percent": float(at["vk_percent"]) * change,
            "vkr_percent": float(at["vkr_percent"]) * change,
        }
        if tap != 1.0:
            values |= {
                "tap_side": "hv",
                "tap_neutral": 0.0,
                "tap_pos": 1.0,
                "tap_step_percent": (tap - 1.0) * 100.0,
                "tap_step_degree": 0.0,
                "tap_changer_type": "Ratio",
            }
        for column, value in values.items():
            _put(net, "trafo", column, {row.index: value})
        if not transformer.rate_mva:
            unrated.append(transformer.key)
    if unrated:
        notes.append(
            f"{len(unrated)} transformers have no MVA base in the case ({named(unrated)}). pandapower "
            f"needs one (sn_mva), so theirs is the base of the system, {built.base_mva:g} MVA. It is "
            "no rating."
        )


def _put_machines(built: BuiltNetwork, notes: list[str]) -> None:
    """The scheduled reactive power, set-points and machine data the solution does not need."""
    rows = {row.key: row for row in built.generators}
    on_system: list[str] = []
    factors: list[str] = []
    for unit in built.document.generators:
        row = rows[unit.key]
        values: dict[str, float | None] = {}
        if row.table in ("gen", "ext_grid"):
            values["q_mvar"] = unit.q_mvar
            values["p_mw"] = unit.p_mw
        if row.table == "sgen":
            values["vm_pu"] = unit.v_set_pu
        base = unit.mbase_mva
        if base is None and (unit.x_subtransient_pu is not None or unit.r_source_pu is not None):
            base = built.base_mva
            on_system.append(unit.key)
        values["sn_mva"] = base
        values["xdss_pu"] = unit.x_subtransient_pu
        if unit.r_source_pu is not None and base:
            values["rdss_ohm"] = unit.r_source_pu * (built.buses[unit.bus].vn_kv or 1.0) ** 2 / base
        given = {name: value for name, value in values.items() if value is not None}
        if unit.rated_power_factor is not None:
            given["cos_phi"] = unit.rated_power_factor
        if row.table == "ext_grid" and has_reactance(unit) and base:
            given |= _grid_strength(unit, base)
        for column, value in given.items():
            _put(built.net, row.table, column, {row.index: value})
        if unit.rated_power_factor is None and row.table != "ext_grid" and "cos_phi" in built.net[row.table]:
            factor = built.net[row.table].at[row.index, "cos_phi"]
            if factor is not None and factor == factor:
                factors.append(unit.key)
    if on_system:
        notes.append(
            f"The machine data of {named(on_system)} have no MVA base in the case; the base of the "
            f"system, {built.base_mva:g} MVA, is written for it (sn_mva)."
        )
    if factors:
        notes.append(
            f"The rated power factor (cos_phi) of {named(factors)} is the largest active power over the "
            "MVA base: the case has none, and pandapower's short circuit asks for it."
        )


def _grid_strength(unit: GeneratorRecord, base: float) -> dict[str, float]:
    """What pandapower's short circuit asks of an external grid: the short-circuit power of the
    unit there, whose impedance IEC 60909 corrects by its power factor."""
    x, r = float(unit.x_subtransient_pu or 0.0), float(unit.r_source_pu or 0.0)
    factor = case_power_factor(unit)
    corrected = 1.0 if factor is None else 1.0 / (1.0 + x * math.sqrt(max(1.0 - factor * factor, 0.0)))
    return {"s_sc_max_mva": base / (math.hypot(r, x) * corrected), "rx_max": r / x}


def _put_costs(built: BuiltNetwork, notes: list[str]) -> None:
    """The costs of the units, in service or not.

    pandapower has a polynomial up to the square and, for a piecewise curve, the slope of each
    range of power. The cost at the first point of a curve has no place, and moves no dispatch.
    """
    import pandapower as pp

    rows = {row.key: row for row in built.generators}
    curved: list[str] = []
    shifted: list[str] = []
    priced = False
    for unit in built.document.generators:
        cost = unit.op.cost if unit.op is not None else None
        if cost is None:
            continue
        row = rows[unit.key]
        if cost.kind == "polynomial":
            coefficients = list(cost.coefficients or [0.0])
            while len(coefficients) > 3 and coefficients[0] == 0.0:
                coefficients.pop(0)
            if len(coefficients) > 3:
                curved.append(unit.key)
                continue
            square, slope, fixed = [0.0] * (3 - len(coefficients)) + coefficients
            pp.create_poly_cost(
                built.net,
                row.index,
                row.table,
                cp2_eur_per_mw2=square,
                cp1_eur_per_mw=slope,
                cp0_eur=fixed,
            )
        else:
            ranges = _ranges(cost)
            if not ranges:
                curved.append(unit.key)
                continue
            pp.create_pwl_cost(built.net, row.index, row.table, ranges)
            first = (cost.points or [[0.0, 0.0]])[0]
            if not math.isclose(first[1], first[0] * ranges[0][2], abs_tol=1e-9):
                shifted.append(unit.key)
        priced = True
    if priced:
        notes.append(
            "pandapower names its cost columns in euro. The numbers are those of the case, which "
            "are in $/h."
        )
    if curved:
        notes.append(
            f"The cost of {named(curved)} is a curve pandapower cannot hold (a polynomial past the "
            "square, or a single point) and is not in the file."
        )
    if shifted:
        notes.append(
            f"Of the piecewise cost of {named(shifted)} pandapower holds the slopes and not the cost "
            "they start from. A dispatch is the same, its total cost is not."
        )


def _ranges(cost: CostCurveRecord) -> list[list[float]]:
    points = cost.points or []
    return [
        [low[0], high[0], (high[1] - low[1]) / (high[0] - low[0])]
        for low, high in zip(points, points[1:], strict=False)
        if high[0] > low[0]
    ]


def _put_steps(built: BuiltNetwork, notes: list[str]) -> set[str]:
    """The steps of a switched shunt as pandapower's table over the step.

    Its rows are the fixed part, then that with one more step at a time, block after block. The
    row it stands at is the one of the shunt in the case. Answers what is held by it, for
    ``left_out``.
    """
    import pandas as pd

    document = built.document
    records = {shunt.key: shunt for shunt in document.shunts}
    vn = {bus.number: bus.vn_kv for bus in document.buses}
    tables: list[Any] = []
    held: list[DeviceRecord] = []
    apart: list[str] = []
    kinds_held: set[str] = set()
    for device in document.devices:
        record = records.get(device.key)
        if record is None:
            continue
        kinds_held.add(f"devices.{device.kind}")
        rows = _steps(device, built.base_mva, vn.get(record.bus))
        at = next(
            (
                place
                for place, row in enumerate(rows)
                if cmath.isclose(
                    row, complex(record.g_mw or 0.0, record.b_mvar or 0.0), abs_tol=1e-9, rel_tol=1e-9
                )
            ),
            None,
        )
        if len(rows) < 2 or at is None:
            apart.append(device.key)
            continue
        number, index = len(tables), built.shunts[device.key]
        tables.append(
            pd.DataFrame(
                {
                    "id_characteristic": number,
                    "step": range(len(rows)),
                    "q_mvar": [-row.imag for row in rows],
                    "p_mw": [row.real for row in rows],
                }
            )
        )
        for column, value in (
            ("step", at),
            ("max_step", len(rows) - 1),
            ("id_characteristic_table", number),
        ):
            built.net.shunt.at[index, column] = value
        if "step_dependency_table" not in built.net.shunt:
            built.net.shunt["step_dependency_table"] = False
        built.net.shunt.at[index, "step_dependency_table"] = True
        held.append(device)
    if tables:
        built.net["shunt_characteristic_table"] = pd.concat(tables, ignore_index=True)
        notes.append(
            f"The switched shunts {named([device.key for device in held])} have their steps in "
            "pandapower's table over the step. The voltage they switch for is not in the file."
        )
    if apart:
        notes.append(
            f"The switched shunts {named(apart)} are fixed ones in the file: they have no steps in the "
            "case, or stand at none of them."
        )
    return kinds_held


def _steps(device: DeviceRecord, base_mva: float, vn_kv: float | None) -> list[complex]:
    """MW drawn and MVAr given at 1 pu at each step of a switched shunt, from the first."""
    at, blocks = switched_blocks(device, base_mva, vn_kv)
    rows = [at]
    for block in blocks:
        for _step in range(block.steps):
            at += complex(block.mw, block.mvar)
            rows.append(at)
    return rows


class _Kept:
    """What the reader kept of the pandapower network the case came from."""

    def __init__(self, document: CaseDocument) -> None:
        kept = document.ext.get("pandapower")
        kept = kept if isinstance(kept, Mapping) else {}
        self.elements: Mapping[str, Any] = kept.get("elements") or {}
        self.tables = list(kept.get("tables") or {})
        self.settings = list(kept.get("network") or {})

    def columns(self, table: str) -> dict[str, Mapping[str, Any]]:
        """The columns kept of each element of a table, by the key it became first."""
        found: dict[str, Mapping[str, Any]] = {}
        for index, held in (self.elements.get(table) or {}).items():
            keys = held.get("keys") or []
            if keys and (table != "bus" or keys[0] == f"bus:{index}"):
                found[str(keys[0])] = held.get("columns") or {}
        return found

    def put_back(self, built: BuiltNetwork, notes: list[str]) -> None:
        """Give each element that is still of the same table the columns TENSA does not read."""
        rows: dict[str, dict[str, int]] = {
            "bus": {bus.key: bus.number for bus in built.document.buses},
            "load": built.loads,
            "shunt": built.shunts,
        }
        for branch in built.branches:
            rows.setdefault(branch.table, {})[branch.key] = branch.index
        for unit in built.generators:
            rows.setdefault(unit.table, {})[unit.key] = unit.index
        taps = {item.key: item.tap for item in built.document.transformers}
        for table, places in rows.items():
            own = HELD_COLUMNS[table] | WORKED_OUT_COLUMNS.get(table, frozenset())
            for key, columns in self.columns(table).items():
                if key not in places:
                    continue
                index = places[key]
                same_tap = table == "trafo" and _tap_of(columns) == taps.get(key)
                for column, value in columns.items():
                    of_tap = column.startswith("tap")
                    if (of_tap and not same_tap) or (column in own and not of_tap):
                        continue
                    if isinstance(value, str | int | float):
                        _put(built.net, table, column, {index: value})
                length = columns.get("length_km")
                if table == "line" and isinstance(length, int | float) and length > 0.0:
                    for column in ("r_ohm", "x_ohm", "c_nf", "g_us"):
                        built.net.line.at[index, f"{column}_per_km"] /= length
                    built.net.line.at[index, "length_km"] = length
        missing = [*self.tables, *(f"the setting {name}" for name in self.settings)]
        if missing:
            notes.append(
                "These parts of the pandapower network the case came from are not in the file: "
                f"{', '.join(missing)}."
            )
        joined = [name for name in ("trafo3w", "dcline", "motor", "ward", "xward", "switch", "impedance") if self.elements.get(name)]
        if joined:
            notes.append(
                "These elements of the pandapower network the case came from are in the file as the "
                f"plain elements they are in the case: {', '.join(joined)}."
            )


def _tap_of(columns: Mapping[str, Any]) -> float | None:
    """The ratio of a tap changer that has nothing but a size of its step."""
    if columns.get("tap_dependency_table") or columns.get("tap_step_degree"):
        return None
    if columns.get("tap_changer_type") != "Ratio" or columns.get("tap_side") not in ("hv", "lv"):
        return None
    values = [columns.get(name) for name in ("tap_pos", "tap_neutral", "tap_step_percent")]
    if not all(isinstance(value, int | float) for value in values):
        return None
    at, neutral, step = (float(value) for value in values if value is not None)
    ratio = 1.0 + (at - neutral) * step / 100.0
    return ratio if columns["tap_side"] == "hv" else 1.0 / ratio


def _put_storages(built: BuiltNetwork, kept: _Kept, notes: list[str]) -> None:
    """A battery that holds no voltage as a storage, with its energy and state of charge.

    What a storage takes is positive in pandapower, what a unit gives in the case.
    """
    import pandapower as pp

    net = built.net
    units = {unit.key: unit for unit in built.document.generators}
    stored = kept.columns("storage")
    batteries = {
        str(device.refs.get("gen")): device
        for device in built.document.devices
        if device.kind == "ESD1"
    }
    made: list[str] = []
    holding: list[str] = []
    for row in list(built.generators):
        if row.key not in stored and row.key not in batteries:
            continue
        if row.table != "sgen":
            holding.append(row.key)
            continue
        unit = units[row.key]
        energy, charge, lowest = _energy(batteries.get(row.key), stored.get(row.key, {}))
        source = net.sgen.loc[row.index]
        low, high = _limits(unit)
        index = int(
            pp.create_storage(
                net,
                row.bus,
                p_mw=-row.p_mw + 0.0,
                q_mvar=-row.q_mvar + 0.0,
                max_e_mwh=energy,
                soc_percent=charge,
                min_e_mwh=lowest,
                in_service=row.in_service,
                min_p_mw=math.nan if high is None else -high + 0.0,
                max_p_mw=math.nan if low is None else -low + 0.0,
                min_q_mvar=math.nan if unit.q_max_mvar is None else -unit.q_max_mvar + 0.0,
                max_q_mvar=math.nan if unit.q_min_mvar is None else -unit.q_min_mvar + 0.0,
                controllable=bool(source.get("controllable", False)),
            )
        )
        for column in ("name", "tensa_key", "tensa_id", "sn_mva", "vm_pu", "xdss_pu", "rdss_ohm"):
            value = source.get(column)
            if value is not None and value == value:
                _put(net, "storage", column, {index: value})
        _turn_costs(net, row, index)
        net.sgen = net.sgen.drop(index=row.index)
        row.table, row.index = "storage", index
        made.append(row.key)
    if made:
        notes.append(
            f"The batteries at {named(made)} are storages in the file, which count the power they take "
            "as positive."
        )
    if holding:
        notes.append(
            f"The batteries at {named(holding)} hold the voltage of their bus, which a storage of "
            "pandapower cannot. They are generators in the file, without their energy."
        )


def _limits(unit: GeneratorRecord) -> tuple[float | None, float | None]:
    return (None, None) if unit.op is None else (unit.op.p_min_mw, unit.op.p_max_mw)


def _energy(battery: DeviceRecord | None, columns: Mapping[str, Any]) -> tuple[float, float, float]:
    """The energy a storage holds when full in MWh, its charge in percent and its least energy."""

    def number(values: Mapping[str, Any], name: str) -> float:
        value = values.get(name)
        return float(value) if isinstance(value, int | float) else math.nan

    if battery is None:
        return tuple(number(columns, name) for name in ("max_e_mwh", "soc_percent", "min_e_mwh"))  # type: ignore[return-value]
    full = number(battery.params, "En")
    return (
        full,
        100.0 * number(battery.params, "SOCinit"),
        full * number(battery.params, "SOCmin"),
    )


def _turn_costs(net: Any, row: GeneratorRow, index: int) -> None:
    """Hand the cost of a unit to the storage it became, whose power has the other sign."""
    for table in ("poly_cost", "pwl_cost"):
        costs = net[table]
        for at in costs.index[(costs["et"] == "sgen") & (costs["element"] == row.index)]:
            costs.at[at, "et"], costs.at[at, "element"] = "storage", index
            if table == "poly_cost":
                costs.at[at, "cp1_eur_per_mw"] = -costs.at[at, "cp1_eur_per_mw"] + 0.0
            else:
                costs.at[at, "points"] = [
                    [-high + 0.0, -low + 0.0, -slope]
                    for low, high, slope in reversed(costs.at[at, "points"])
                ]


__all__ = ["network_for_file"]
