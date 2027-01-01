"""The dispatch of a whole load profile as one problem, with VeraGrid's DC optimal power flow.

VeraGrid's time series solves all the steps together, which is what start-up costs, minimum
times and ramp limits need. Two things of it are worked round here:

- it takes every unit to be running before the first step, and holds no ramp into that step.
  A step before the profile is added, in which each unit has its first output or is out of
  service, and each bus takes what its units give, so that nothing flows;
- its objective has the energy per unit of the system base, but the constant part of a cost
  and the cost of a start in dollars, so these two are handed over divided by the base.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import CaseDocument, GeneratorRecord
from tensa.engines.costs import output_before, running_before
from tensa.engines.veragrid.angles import hold_angles
from tensa.engines.veragrid.cost_pieces import at_least_cost, cost_pieces
from tensa.engines.veragrid.keymap import KeyMap
from tensa.engines.veragrid.static import _positions, _put_costs

# In MW, how far from its start a unit can be and still count as there.
_START_MW = 1.0e-3


def priced_units(document: CaseDocument, keys: KeyMap, what: str) -> dict[str, GeneratorRecord]:
    """The units in service, each with a cost and both of its limits, or a refusal by name."""
    units: dict[str, GeneratorRecord] = {}
    for record in document.generators:
        device = keys.generators[record.key]
        if not device.active or not device.bus.active:
            continue
        op = record.op
        if op is None or op.cost is None:
            raise ElementValidationError(
                f"generator {record.key} is in service but has no cost, which {what} needs"
            )
        if op.p_min_mw is None or op.p_max_mw is None:
            raise ElementValidationError(
                f"generator {record.key} is in service without both of its active power limits, "
                f"which {what} needs"
            )
        units[record.key] = record
    if not units:
        raise ElementValidationError(f"{what} needs a generator in service")
    return units


def cost_usd_h(record: GeneratorRecord, p_mw: float) -> float:
    """What a running unit costs at ``p_mw``, by the curve of the case."""
    assert record.op is not None and record.op.cost is not None
    # Highest power first, as the case document has them.
    powers = enumerate(reversed(record.op.cost.coefficients or []))
    return float(sum(c * p_mw**power for power, c in powers))


def note_missing(
    units: dict[str, GeneratorRecord], fields: dict[str, Callable[[GeneratorRecord], bool]]
) -> list[str]:
    """What the case lacks of ``fields``, for all of the units or for some."""
    nowhere, notes = [], []
    for name, has in fields.items():
        lacking = [key for key, record in units.items() if not has(record)]
        if len(lacking) == len(units):
            nowhere.append(name)
        elif lacking:
            named = ", ".join(lacking[:5]) + (", ..." if len(lacking) > 5 else "")
            notes.append(
                f"{len(lacking)} of {len(units)} units have no {name} in the case ({named}), so "
                "it is not a constraint for them."
            )
    if nowhere:
        notes.insert(
            0, f"The case has no {' and no '.join(nowhere)} for any unit, so none is a constraint."
        )
    return notes


def ramps(record: GeneratorRecord) -> tuple[float | None, float | None]:
    """The ramp limits of a unit in MW per hour, None where the case has none."""
    assert record.op is not None
    up, down = record.op.ramp_up_mw_per_min, record.op.ramp_down_mw_per_min
    return (60.0 * up if up else None), (60.0 * down if down else None)


@dataclass(frozen=True)
class Series:
    """The solved steps: a row for each, a column for each unit, load or branch of the grid."""

    dispatch: dict[str, list[float]]
    on: dict[str, list[bool]]
    unserved_mw: list[float]
    #: The same by the bus of the load: its key, the step and the MW of it.
    unserved: list[tuple[str | None, int, float]]
    overload_mw: list[float]
    s_from: Any
    s_to: Any
    prices: Any


def solve_series(
    grid: Any,
    keys: KeyMap,
    document: CaseDocument,
    units: dict[str, GeneratorRecord],
    profile: list[float],
    step_h: float,
    *,
    commitment: bool,
    pieces: int | None,
    copper_plate: bool = False,
    ramp_limits: bool = True,
    reserve_pct: float = 0.0,
    losses: bool = False,
    unserved_usd_mwh: float | None = None,
) -> Series | None:
    """Dispatch ``units`` over ``profile`` at least cost; None where there is no solution.

    A commitment takes each quadratic cost in ``pieces`` straight pieces. Without one, and with
    no number given, the dispatch is that of the quadratic costs themselves.
    """
    import pandas as pd  # type: ignore[import-untyped]
    import VeraGridEngine as vg
    from VeraGridEngine.enumerations import OpfDispatchMode, ZonalGrouping
    from VeraGridEngine.Simulations.OPF.opf_ts_driver import OptimalPowerFlowTimeSeriesDriver

    base = float(grid.Sbase)
    quadratic = _put_costs(document, keys)
    if unserved_usd_mwh is not None:
        for load in (*keys.loads.values(), *keys.drawn):
            load.Cost = unserved_usd_mwh
    before: dict[Any, float] = {}  # what each bus is given before the first step
    starts: dict[str, float] = {}
    for key, record in units.items():
        op, unit = record.op, keys.generators[key]
        assert op is not None and op.p_min_mw is not None and op.p_max_mw is not None
        assert op.cost is not None
        unit.Pmin, unit.Pmax = op.p_min_mw, op.p_max_mw
        unit.enabled_dispatch, unit.must_run = True, False
        unit.Cost0 = float(unit.Cost0) / base
        # The objective adds up dollars per hour, so a start is spread over the step.
        unit.startup_cost = (op.cost.startup_usd or 0.0) / step_h / base
        unit.shutdown_cost = (op.cost.shutdown_usd or 0.0) / step_h / base
        unit.min_time_up, unit.min_time_down = op.min_up_h or 0.0, op.min_down_h or 0.0
        unit.ramp_up, unit.ramp_down = (limit or 0.0 for limit in ramps(record))
        if commitment and not running_before(record):
            starts[key] = 0.0
            continue
        starts[key] = output_before(record)
        before[unit.bus] = before.get(unit.bus, 0.0) + starts[key]

    own_loads = [*keys.loads.values(), *keys.drawn]
    price = max([float(load.Cost) for load in own_loads] + [1.0])
    balance = []
    for bus, power in before.items():
        # VeraGrid may curtail a fixed output with the load it feeds. The price is so high
        # that it does only where the units cannot get from their start to any solution.
        balance.append((_load(grid, bus, 1.0e3 * price), power))
    if copper_plate and not any(before.values()):
        # VeraGrid's balance of the one node fails with nothing to solve for; this is left out.
        balance.append((_load(grid, grid.buses[0], 1.0), 1.0))
    whole = _one_area(grid) if reserve_pct > 0.0 else None

    steps = len(profile)
    start = datetime(2000, 1, 1)
    grid.format_profiles(
        pd.DatetimeIndex([start + timedelta(hours=step_h * i) for i in range(steps + 1)])
    )
    factors = np.array([0.0, *profile])
    demand: Any = np.zeros(steps + 1)
    for load in keys.loads.values():
        load.P_prof = float(load.P) * factors
        load.Q_prof = float(load.Q) * factors
        if load.active and load.bus.active:
            demand = demand + float(load.P) * factors
    for load in keys.drawn:
        # A shunt does not follow the load.
        load.P_prof = float(load.P) * np.array([0.0] + [1.0] * steps)
        load.Q_prof = np.zeros(steps + 1)
    for load, power in balance:
        load.P_prof = np.array([power] + [0.0] * steps)
    for key, record in units.items():
        unit = keys.generators[key]
        unit.P_prof = np.array([starts[key]] + [0.0] * steps)
        unit.enabled_dispatch_prof = np.array([False] + [True] * steps)
        if commitment and not running_before(record):
            unit.active_prof = np.array([False] + [True] * steps)
    if whole is not None:
        whole.spinning_reserve_requirement_prof = np.maximum(demand, 0.0) * reserve_pct / 100.0

    asked = vg.OptimalPowerFlowOptions(
        solver=vg.SolverType.LINEAR_OPF,
        dispatch_mode=OpfDispatchMode.UnitCommitment if commitment else OpfDispatchMode.Normal,
        zonal_grouping=ZonalGrouping.All if copper_plate else ZonalGrouping.NoGrouping,
        consider_ramps=ramp_limits,
        consider_time_up_down=commitment,
        quadratic_costs=quadratic,
        area_spinning_reserve=whole is not None,
        add_losses_approximation=losses,
        consider_branch_angle_limits=hold_angles(grid, keys, document, losses=losses),
    )

    def solve() -> Any:
        driver = OptimalPowerFlowTimeSeriesDriver(
            grid=grid, options=asked, time_indices=np.arange(steps + 1)
        )
        driver.run()
        return driver.results

    if pieces is None:
        result = at_least_cost(
            solve,
            lambda found: found.generator_power if bool(np.all(found.converged)) else None,
        )
    else:
        with cost_pieces(pieces):
            result = solve()
    if not bool(np.all(result.converged)):
        return None

    outputs = np.asarray(result.generator_power, dtype=float)
    places = {key: i for i, key in enumerate(_positions(grid.get_generators(), keys.generators))}
    if any(abs(outputs[0, places[key]] - first) > _START_MW for key, first in starts.items()):
        return None
    outputs = outputs[1:]
    producing = np.asarray(result.generator_producing, dtype=bool)[1:]
    dispatch, on = {}, {}
    for key in keys.generators:
        if key not in units:
            dispatch[key], on[key] = [0.0] * steps, [False] * steps
            continue
        op = units[key].op
        assert op is not None
        least = op.p_min_mw or 0.0
        line = outputs[:, places[key]]
        # What the solver leaves of a whole number is no unit that runs.
        runs = (
            producing[:, places[key]] & ~((least > 0.0) & (line < 0.5 * least))
            if commitment
            else np.ones(steps, dtype=bool)
        )
        on[key] = [bool(value) for value in runs]
        dispatch[key] = [float(value) + 0.0 for value in np.where(runs, line, 0.0)]
    mine = {id(load) for load in own_loads}
    held = [(i, load) for i, load in enumerate(grid.get_load_like_devices()) if id(load) in mine]
    by_load = np.abs(np.asarray(result.load_shedding, dtype=float))[1:, [i for i, _ in held]]
    shed = by_load.sum(axis=1)
    names = {id(bus): key for key, bus in keys.buses.items()}
    over = np.abs(np.asarray(result.overloads, dtype=float))[1:]
    return Series(
        dispatch=dispatch,
        on=on,
        unserved_mw=[float(value) for value in shed],
        unserved=[
            (names.get(id(load.bus)), step, float(by_load[step, at]))
            for step in range(steps)
            for at, (_, load) in enumerate(held)
            if by_load[step, at] > 0.0
        ],
        overload_mw=[float(value) for value in over.max(axis=1, initial=0.0)],
        s_from=np.real(np.asarray(result.Sf))[1:],
        s_to=np.real(np.asarray(result.St))[1:],
        prices=np.asarray(result.bus_shadow_prices, dtype=float)[1:],
    )


def _load(grid: Any, bus: Any, price: float) -> Any:
    """A load of the step before the profile, and what a MW of it that is not served costs."""
    import VeraGridEngine as vg

    load = vg.Load(name="before the first step")
    load.Cost = price
    grid.add_load(bus=bus, api_obj=load)
    return load


def _one_area(grid: Any) -> Any:
    """Put all buses in one area, which is what VeraGrid holds a spinning reserve by."""
    import VeraGridEngine as vg

    whole = vg.Area(name="the whole system")
    grid.add_area(whole)
    for bus in grid.buses:
        bus.area = whole
    return whole


__all__ = [
    "Series",
    "cost_usd_h",
    "note_missing",
    "priced_units",
    "ramps",
    "solve_series",
]
