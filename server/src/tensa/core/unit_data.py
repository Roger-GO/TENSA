"""What a generating unit costs and how it may move: the values ANDES has no parameter for.

An optimal power flow, a unit commitment and the planning studies need the cost of every
unit, and some use its ramp rates and minimum times. ANDES's ``PV`` and ``Slack`` hold none
of them. To a client they are parameters of the static generator like any other
(:data:`UNIT_PARAMS`): an add and an edit take them, they are in the topology, and an undo
takes them back, because they are fields of the unit in the case document, and only left out
where a value is written to the System (:func:`without_unit_params`).

They come from three places:

- a MATPOWER ``.m`` file, whose ``gencost`` and ramp columns ``tensa.engines.case_facts`` reads;
- a case file TENSA saved, which keeps them on a sheet of its own (``.xlsx``) or under a key of
  its own (``.json``), named :data:`SHEET` (``tensa.core.own_sheets``);
- the edits of the session.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from tensa.core.errors import ElementValidationError
from tensa.core.own_sheets import read_sheet, write_sheet
from tensa.engines.case_facts import GeneratorOpFact

if TYPE_CHECKING:
    from tensa.engines.case_doc import GeneratorRecord

UNIT_MODELS = ("PV", "Slack")
SHEET = "TENSA_units"

_COSTS = ("cost_c2", "cost_c1", "cost_c0")
_FIELDS = {
    "cost_startup": "startup_usd",
    "cost_shutdown": "shutdown_usd",
    "ramp_up": "ramp_up_mw_per_min",
    "ramp_down": "ramp_down_mw_per_min",
    "min_up": "min_up_h",
    "min_down": "min_down_h",
}
#: The parameters, in the order a form shows them.
UNIT_PARAMS = (*_COSTS, *_FIELDS)
# A price can be below zero. A cost that bends down has no single least cost, and the rest
# are amounts and times.
_ANY_SIGN = ("cost_c1", "cost_c0")

#: A unit, as its model and its idx as text.
UnitKey = tuple[str, str]
_NOTHING = GeneratorOpFact(
    bus=0, gen_id="", p_min_mw=None, p_max_mw=None, ramp_up_mw_per_min=None,
    ramp_down_mw_per_min=None, cost_kind=None, cost_coefficients=None, cost_points=None,
    startup_usd=None, shutdown_usd=None,
)


def without_unit_params(model: str, params: Mapping[str, Any]) -> dict[str, Any]:
    """``params`` as ANDES takes them."""
    if model not in UNIT_MODELS:
        return dict(params)
    return {name: value for name, value in params.items() if name not in UNIT_PARAMS}


def checked_unit_params(model: str, params: Mapping[str, Any]) -> dict[str, float | None]:
    """The unit's own values among ``params``, as numbers; an empty text takes one away."""
    if model not in UNIT_MODELS:
        return {}
    found: dict[str, float | None] = {}
    for name in UNIT_PARAMS:
        if name not in params:
            continue
        value = params[name]
        if value is None or value == "":  # a saved sheet leaves None
            found[name] = None
            continue
        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise ElementValidationError(f"{model} param {name!r} must be a number; got {value!r}") from exc
        if isinstance(value, bool) or not math.isfinite(number):
            raise ElementValidationError(f"{model} param {name!r} must be a finite number; got {value!r}")
        if number < 0.0 and name not in _ANY_SIGN:
            raise ElementValidationError(f"{model} param {name!r} cannot be below 0; got {value!r}")
        found[name] = number
    return found


def _quadratic(fact: GeneratorOpFact) -> dict[str, float | None]:
    """The coefficients of a cost that is a polynomial of degree 2 or less."""
    given = fact.cost_coefficients or ()
    if fact.cost_kind != "polynomial" or not 0 < len(given) <= len(_COSTS):
        return {}
    return dict(zip(_COSTS[-len(given):], given, strict=True))


def params_of(fact: GeneratorOpFact) -> dict[str, float]:
    """What a unit has, by parameter. A cost given in pieces has no coefficients to show."""
    held = {**_quadratic(fact), **{name: getattr(fact, field) for name, field in _FIELDS.items()}}
    return {name: float(value) for name, value in held.items() if value is not None}


def unit_fact(record: GeneratorRecord) -> GeneratorOpFact | None:
    """What a unit of the case document costs and how it may move, ``None`` where it says nothing
    of it."""
    op = record.op
    if op is None:
        return None
    cost = op.cost
    fact = replace(
        _NOTHING,
        bus=record.bus,
        gen_id=record.id,
        p_min_mw=op.p_min_mw,
        p_max_mw=op.p_max_mw,
        ramp_up_mw_per_min=op.ramp_up_mw_per_min,
        ramp_down_mw_per_min=op.ramp_down_mw_per_min,
        min_up_h=op.min_up_h,
        min_down_h=op.min_down_h,
        cost_kind=None if cost is None else cost.kind,
        cost_coefficients=None if cost is None or cost.coefficients is None else tuple(cost.coefficients),
        cost_points=None if cost is None or cost.points is None else tuple((p[0], p[1]) for p in cost.points),
        startup_usd=None if cost is None else cost.startup_usd,
        shutdown_usd=None if cost is None else cost.shutdown_usd,
    )
    return None if not params_of(fact) and fact.cost_kind is None else fact


def with_unit_params(
    fact: GeneratorOpFact | None, given: Mapping[str, float | None]
) -> GeneratorOpFact | None:
    """``fact`` with the values of an add or an edit; ``None`` when nothing is left.

    One coefficient of the cost is enough to have one, and one that is given to a cost in
    pieces takes the place of the pieces.
    """
    if not given:
        return fact
    changes: dict[str, Any] = {field: given[name] for name, field in _FIELDS.items() if name in given}
    unit = replace(fact or _NOTHING, **changes)
    if any(name in given for name in _COSTS):
        costs = {**_quadratic(unit), **{name: given[name] for name in _COSTS if name in given}}
        known = any(value is not None for value in costs.values())
        terms = tuple(float(costs.get(name) or 0.0) for name in _COSTS)
        unit = replace(
            unit,
            cost_kind="polynomial" if known else None,
            cost_coefficients=(terms if terms[0] else terms[1:]) if known else None,
            cost_points=None,
        )
    empty = not params_of(unit) and unit.cost_kind is None
    return None if empty else unit


# ----- the sheet of a saved case -----


def _rows(units: Mapping[UnitKey, GeneratorOpFact]) -> list[dict[str, Any]]:
    """One row a unit. A cost the three coefficients cannot say is kept as text."""
    rows = []
    for (model, idx), fact in units.items():
        held = params_of(fact)
        curve = None
        if fact.cost_kind is not None and not _quadratic(fact):
            curve = json.dumps(
                {"kind": fact.cost_kind, "coefficients": fact.cost_coefficients, "points": fact.cost_points}
            )
        rows.append({"model": model, "idx": idx, **{name: held.get(name) for name in UNIT_PARAMS}, "curve": curve})
    return rows


def write_units(path: Path, units: Mapping[UnitKey, GeneratorOpFact]) -> None:
    """Put the units in a case file that ANDES wrote, ``.xlsx`` or ``.json``."""
    write_sheet(path, SHEET, _rows(units))


def read_units(path: Path) -> dict[UnitKey, GeneratorOpFact]:
    """The units a case file TENSA saved has; nothing for a file that has none."""
    units: dict[UnitKey, GeneratorOpFact] = {}
    for row in read_sheet(path, SHEET):
        model, idx = str(row.get("model")), row.get("idx")
        if model not in UNIT_MODELS or idx is None:
            continue
        fact = with_unit_params(None, checked_unit_params(model, row))
        if row.get("curve"):
            curve = json.loads(str(row["curve"]))
            fact = replace(
                fact or _NOTHING,
                cost_kind=curve["kind"],
                cost_coefficients=tuple(curve["coefficients"]) if curve.get("coefficients") else None,
                cost_points=tuple((p[0], p[1]) for p in curve["points"]) if curve.get("points") else None,
            )
        if fact is not None:
            units[model, str(idx)] = fact
    return units


__all__ = [
    "SHEET",
    "UNIT_MODELS",
    "UNIT_PARAMS",
    "UnitKey",
    "checked_unit_params",
    "params_of",
    "read_units",
    "unit_fact",
    "with_unit_params",
    "without_unit_params",
    "write_units",
]
