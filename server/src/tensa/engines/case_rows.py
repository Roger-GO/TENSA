"""The rows of a study's table that the case can give, for a person or a client to begin from.

A study that asks for a table (relays, tap changers, conductors) asks for much that the case
already holds: which elements there are, what a branch is rated for, what a line's impedance
is. :func:`case_rows` answers those rows for the elements picked, or for all of them. What the
case does not hold is the usual value of the column (``Cell.typical``) or is left out, and the
notes say what was worked out from what. Nothing here runs a study, and a study never takes
one of these rows by itself.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from tensa.core.errors import ElementValidationError
from tensa.engines.analyses import check_key, elements_of
from tensa.engines.case_doc import (
    BusRecord,
    CaseDocument,
    GeneratorRecord,
    LineRecord,
    LoadRecord,
    ShuntRecord,
    TransformerRecord,
)
from tensa.engines.keys import named
from tensa.engines.language.holding import holding
from tensa.engines.language.running import as_it_runs
from tensa.engines.routines import BRANCH, ElementKind, Option, routine

Row = dict[str, Any]
_Record = BusRecord | LineRecord | TransformerRecord | GeneratorRecord | LoadRecord | ShuntRecord

#: The reactance of an overhead line, which hardly depends on its size.
_X_OHM_KM = 0.4
#: How far over its rating a branch is let go before its relay picks up.
_PICKUP = 1.25


@dataclass
class CaseRows:
    """Rows ready for the option, and what was worked out or could not be."""

    rows: list[Row] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


class _Case:
    """The document, with its buses by number."""

    def __init__(self, document: CaseDocument) -> None:
        self.document = document
        self.bus = {bus.number: bus for bus in document.buses}
        volts = holding(document).volts
        self.held = {unit.bus for unit in document.generators if unit.key in volts}
        self._near: dict[int, list[tuple[str, int]]] = {}
        branches: tuple[LineRecord | TransformerRecord, ...] = (*document.lines, *document.transformers)
        for branch in branches:
            if branch.in_service:
                self._near.setdefault(branch.from_bus, []).append((branch.key, branch.to_bus))
                self._near.setdefault(branch.to_bus, []).append((branch.key, branch.from_bus))

    def kv(self, number: int) -> float | None:
        bus = self.bus.get(number)
        return bus.vn_kv if bus is not None and bus.vn_kv else None

    def fed_without(self, number: int, branch: str) -> bool:
        """Whether a unit that holds a voltage reaches the bus with the branch open."""
        seen, ahead = {number}, [number]
        while ahead:
            at = ahead.pop()
            if at in self.held:
                return True
            for key, other in self._near.get(at, ()):
                if key != branch and other not in seen:
                    seen.add(other)
                    ahead.append(other)
        return False

    def of_kind(self, kind: ElementKind) -> Sequence[_Record]:
        lists: dict[str, Sequence[_Record]] = {
            "bus": self.document.buses,
            "line": self.document.lines,
            "transformer": self.document.transformers,
            "generator": self.document.generators,
            "load": self.document.loads,
            "shunt": self.document.shunts,
        }
        return lists[kind]


def _figures(value: float, digits: int = 3) -> float:
    return float(f"{value:.{digits}g}")


def _load_shares(case: _Case, record: Any) -> Row:
    # Taken as parts of their sum (``phase_shares``), so this is a third each to the last digit.
    return {"key": record.key, "a": 0.3333, "b": 0.3333, "c": 0.3333}


def _named_only(case: _Case, record: Any) -> Row:
    """An element whose other columns are usual values."""
    return {"key": record.key}


def _pickup(case: _Case, record: Any) -> float | None:
    kv = case.kv(record.from_bus)
    if not record.rate_a_mva or kv is None:
        return None
    return _figures(_PICKUP * record.rate_a_mva / (math.sqrt(3.0) * kv))


def _relay(case: _Case, record: Any) -> Row:
    return {"key": record.key, "pickup_ka": _pickup(case, record)}


def _named_relay(case: _Case, record: Any) -> Row:
    return {"name": f"{record.key} from", "branch": record.key, "pickup_ka": _pickup(case, record)}


def _tap_changer(case: _Case, record: Any) -> Row:
    """The side with no unit that holds its voltage; of two such sides the one that is fed through
    the transformer, else the one of lower voltage.

    Taps hardly move the side the power comes from. The network of the higher voltage is the
    stiffer one: taps that are to hold it run to their last position and take the voltage of the
    side with the loads along.
    """
    sides = (record.to_bus, record.from_bus)
    free = [number for number in sides if number not in case.held] or sides[:1]
    if len(free) == 2:
        free = [number for number in free if not case.fed_without(number, record.key)] or free
    return {"key": record.key, "bus": case.bus[min(free, key=lambda n: case.kv(n) or 0.0)].key}


def _holds_both_sides(case: _Case, record: Any) -> bool:
    return {record.from_bus, record.to_bus} <= case.held


def _length_km(case: _Case, record: Any) -> float | None:
    kv, base = case.kv(record.from_bus), case.document.base_mva
    if not record.x_pu or record.x_pu < 0.0 or kv is None or not base:
        return None
    return _figures(record.x_pu * kv * kv / base / _X_OHM_KM)


def _conductor_of(case: _Case, record: Any) -> Row:
    return {"key": record.key, "length_km": _length_km(case, record)}


def _no_resistance(case: _Case, record: Any) -> bool:
    return not record.r_pu or record.r_pu < 0.0


def _length(case: _Case, record: Any) -> Row:
    return {"key": record.key, "km": _length_km(case, record)}


def _second_circuit(case: _Case, record: Any) -> Row:
    return {
        "name": f"beside {record.key}",
        "from_key": case.bus[record.from_bus].key,
        "to_key": case.bus[record.to_bus].key,
        # What the case does not give is zero in every engine, and is to be seen as that.
        "r_pu": record.r_pu or 0.0,
        "x_pu": record.x_pu,
        "b_pu": record.b_pu or 0.0,
        "rate_mva": record.rate_a_mva or None,
    }


def _battery(case: _Case, record: Any) -> Row:
    """A battery of a tenth of the load the case has, for four hours, so that it neither
    vanishes in the system nor outweighs it. A case without a load leaves the usual size."""
    row: Row = {"name": f"battery at {record.key}", "bus": record.key}
    load = sum(one.p_mw or 0.0 for one in case.document.loads if one.in_service)
    if load > 0:
        power = _figures(load / 10.0, 1)
        row |= {"p_max_mw": power, "energy_mwh": _figures(4.0 * power)}
    return row


def _conductors(case: _Case) -> list[Row]:
    levels = sorted(
        {
            kv
            for line in case.document.lines
            if line.in_service and (kv := case.kv(line.from_bus)) is not None
        }
    )
    return [
        row
        for kv in levels
        for row in (
            {"name": f"light {kv:g} kV", "vn_kv": kv},
            {"name": f"heavy {kv:g} kV", "vn_kv": kv, "r_ohm_km": 0.04, "x_ohm_km": 0.35,
             "b_us_km": 4.5, "rate_ka": 1.4, "cost_usd_km": 320000.0},
        )
    ]


@dataclass(frozen=True)
class _Source:
    """The kinds of element rows are made for, one each, and how one is made."""

    elements: tuple[ElementKind, ...]
    row: Callable[[_Case, Any], Row]
    #: The column that a case can lack the data for, and what then has to be done.
    lacks: tuple[str, str] | None = None
    note: str = ""
    #: An element the study can do nothing with, and why; it gets a row only when it is asked for.
    useless: tuple[Callable[[_Case, Any], bool], str] | None = None


_NO_RATING = "has no rating in the case, so its pick-up current has to be given"
_NO_LENGTH = "has no reactance or no base voltage to work a length out from, so it has to be given"
_LENGTH_NOTE = (
    f"The lengths are worked out from the reactances at {_X_OHM_KM:g} ohm/km. Correct the ones you know."
)

_BY_ELEMENT: dict[tuple[str, str], _Source] = {
    ("pflow_3ph", "load_shares"): _Source(("load",), _load_shares),
    ("pflow_3ph_series", "load_shares"): _Source(("load",), _load_shares),
    ("harmonics", "sources"): _Source(("load",), _named_only),
    ("protection", "relays"): _Source(BRANCH, _relay, ("pickup_ka", _NO_RATING)),
    ("protection_sequence", "relays"): _Source(BRANCH, _named_relay, ("pickup_ka", _NO_RATING)),
    ("tap_control", "controls"): _Source(
        ("transformer",), _tap_changer, useless=(
            _holds_both_sides, "left out, since units hold the voltage on both sides"
        )
    ),
    ("line_temperature", "lines"): _Source(
        ("line",), _conductor_of, ("length_km", _NO_LENGTH), _LENGTH_NOTE,
        useless=(_no_resistance, "left out, with no resistance for the heat to change"),
    ),
    ("conductor_choice", "lengths"): _Source(("line",), _length, ("km", _NO_LENGTH), _LENGTH_NOTE),
    ("investments", "candidates"): _Source(
        ("line",), _second_circuit, ("rate_mva", "has no rating in the case, so its double needs one")
    ),
    ("expansion", "candidates"): _Source(
        ("line",), _second_circuit, ("rate_mva", "has no rating in the case, so its double needs one")
    ),
    ("sddp", "storage"): _Source(("bus",), _battery),
    ("storage_dispatch", "storage"): _Source(("bus",), _battery),
}
_BY_CASE: dict[tuple[str, str], Callable[[_Case], list[Row]]] = {
    ("conductor_choice", "conductors"): _conductors,
}


def row_kinds(name: str, option: str) -> tuple[ElementKind, ...]:
    """The kinds of element :func:`case_rows` makes a row for; none where it takes no keys."""
    source = _BY_ELEMENT.get((name, option))
    return () if source is None else source.elements


def _with_typical(option: Option, row: Row) -> Row:
    """Every column of the option: the case's value, else the usual one, else null."""
    return {
        column.name: row.get(column.name, column.typical)
        for column in option.columns
    }


def _picked(case: _Case, source: _Source, keys: Sequence[str] | None) -> list[_Record]:
    known = {record.key: record for kind in source.elements for record in case.of_kind(kind)}
    if keys is None:
        return [record for record in known.values() if record.in_service]
    held = elements_of(case.document)
    for key in keys:
        check_key("keys", key, source.elements, held)
    return [known[key] for key in dict.fromkeys(keys)]


def case_rows(
    document: CaseDocument, name: str, option_name: str, keys: Sequence[str] | None = None
) -> CaseRows:
    """The rows of an option of a study for the elements ``keys``, or for all in service.

    A study, an option or an element that is not there is refused by name, and so is an
    option the case has no rows for.
    """
    option = next((one for one in routine(name).options if one.name == option_name), None)
    if option is None:
        raise ElementValidationError(f"{name} has no option {option_name!r}")
    case = _Case(as_it_runs(document))
    whole = _BY_CASE.get((name, option_name))
    if whole is not None:
        if keys is not None:
            raise ElementValidationError(f"the rows of {option_name} are not of single elements; leave out keys")
        return CaseRows([_with_typical(option, row) for row in whole(case)])
    source = _BY_ELEMENT.get((name, option_name))
    if source is None:
        raise ElementValidationError(f"the case has no rows to give for {option_name} of {name}")
    picked = _picked(case, source, keys)
    notes = []
    if source.useless is not None and keys is None:
        useless, why = source.useless
        if out := [record.key for record in picked if useless(case, record)]:
            notes.append(f"{named(out)}: {why}.")
            picked = [record for record in picked if record.key not in out]
    rows = [_with_typical(option, source.row(case, record)) for record in picked]
    if source.note and rows:
        notes.append(source.note)
    if source.lacks is not None:
        column, what = source.lacks
        missing = [next(str(row[one.name]) for one in option.columns if one.kind == "key")
                 for row in rows if row[column] is None]
        if name in ("investments", "expansion"):
            missing = [str(row["name"]).removeprefix("beside ") for row in rows if row[column] is None]
        if missing:
            notes.append(f"{named(missing)} {what}.")
    return CaseRows(rows, notes)


__all__ = ["CaseRows", "case_rows", "row_kinds"]
