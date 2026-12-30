"""Continuation power flow with VeraGrid, answered on the upper nose curve."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from tensa.engines.routines import Answer
from tensa.engines.veragrid.keymap import KeyMap
from tensa.engines.veragrid.static import _positions, newton_options

_METHOD = (
    "VeraGrid's continuation Newton method with pseudo-arc-length steps raises the injections "
    "from the solved base case."
)

# A reactive output this close to its limit, in MVAr, is at it and not past it.
_Q_TOLERANCE_MVAR = 1.0e-6
# A voltage has to be this far back across its set-point, in pu, for a unit to leave its limit.
_V_TOLERANCE_PU = 1.0e-7
# How often the units of one bus may leave a limit, so that no two paths can take turns for ever.
_MOST_RELEASES = 3


def _logger_errors(logger: Any) -> list[str]:
    """Read the driver's errors without depending on its logger's column order."""
    try:
        records = logger.to_df().to_dict(orient="records")
    except (AttributeError, TypeError, ValueError):
        return []
    answer: list[str] = []
    for record in records:
        level = str(record.get("Severity", record.get("severity", ""))).lower()
        if "error" in level:
            answer.append(str(record.get("Comment", record.get("Message", record))).strip())
    return [text for text in answer if text]


def _base_injections(grid: Any, keys: KeyMap, result: Any) -> Any:
    """The solved generation minus load at every bus, in MW and MVAr.

    Branch flows include the slack's solved output, unlike the scheduled generator data.
    Their sum is already the net injection; only shunt consumption is put back.
    """
    injections = np.zeros(len(grid.buses), dtype=complex)
    place = {id(bus): i for i, bus in enumerate(grid.buses)}
    for i, branch in enumerate(grid.get_branches()):
        injections[place[id(branch.bus_from)]] += complex(result.Sf[i])
        injections[place[id(branch.bus_to)]] += complex(result.St[i])
    voltage = np.asarray(result.voltage)
    for shunt in keys.shunts.values():
        if shunt.active:
            i = place[id(shunt.bus)]
            injections[i] += abs(complex(voltage[i])) ** 2 * complex(
                float(shunt.G), -float(shunt.B)
            )
    return injections


def _target_injections(
    grid: Any,
    keys: KeyMap,
    base: Any,
    reference_buses: set[int],
    direction: str,
) -> Any:
    """Injections at loading factor one, with P and Q of every load raised together."""
    target = base.copy()
    base_mva = float(grid.Sbase)
    place = {id(bus): i for i, bus in enumerate(grid.buses)}
    for load in keys.loads.values():
        if load.active:
            target[place[id(load.bus)]] -= complex(float(load.P), float(load.Q)) / base_mva
    if direction != "load_and_generation":
        return target

    at_bus: dict[int, list[Any]] = {}
    for unit in keys.generators.values():
        if unit.active:
            at_bus.setdefault(id(unit.bus), []).append(unit)
    for bus_identity, units in at_bus.items():
        i = place[bus_identity]
        scheduled = [float(unit.P) for unit in units]
        if int(str(units[0].bus.code)) in reference_buses:
            # VeraGrid's slack supplies the residual; share it among the units on the bus.
            residual = (float(base[i].real) * base_mva - sum(scheduled)) / len(units)
            outputs = [p + residual for p in scheduled]
        else:
            outputs = scheduled
        target[i] += sum(p for p in outputs if p > 0.0) / base_mva
    return target


@dataclass(frozen=True)
class _Path:
    """The points of one continuation up to its nose, the solved base case first.

    `reactive` is the net reactive injection of each bus in MVAr, and `turned` says that the
    loading came down after the last point, so that point is the nose.
    """

    loading: Any
    voltage: Any
    reactive: Any
    turned: bool
    errors: list[str]


def _bus_limits(grid: Any, keys: KeyMap, reference_buses: set[int]) -> dict[int, tuple[float, float]]:
    """The reactive limits of the units that hold a bus voltage, by the bus's place, in MVAr."""
    place = {id(bus): i for i, bus in enumerate(grid.buses)}
    limits: dict[int, tuple[float, float]] = {}
    for unit in keys.generators.values():
        reference = int(str(unit.bus.code)) in reference_buses
        if not unit.active or not unit.is_controlled or reference:
            continue
        i = place[id(unit.bus)]
        low, high = limits.get(i, (0.0, 0.0))
        limits[i] = (low + float(unit.Qmin), high + float(unit.Qmax))
    return limits


def _setpoints(grid: Any, keys: KeyMap) -> dict[int, float]:
    """The voltage set-point of the units that hold a bus voltage, by the bus's place."""
    place = {id(bus): i for i, bus in enumerate(grid.buses)}
    return {
        place[id(unit.bus)]: float(unit.Vset)
        for unit in keys.generators.values()
        if unit.active and unit.is_controlled
    }


def _reactive_demand(grid: Any, keys: KeyMap) -> tuple[Any, Any]:
    """The load of each bus less the units there that hold no voltage, and its growth, in MVAr."""
    place = {id(bus): i for i, bus in enumerate(grid.buses)}
    growth = np.zeros(len(grid.buses))
    for load in keys.loads.values():
        if load.active:
            growth[place[id(load.bus)]] += float(load.Q)
    demand = growth.copy()
    for unit in keys.generators.values():
        if unit.active and not unit.is_controlled:
            demand[place[id(unit.bus)]] -= float(unit.Q)
    return demand, growth


def _trace(grid: Any, keys: KeyMap, base: Any, reference_buses: set[int], direction: str) -> _Path:
    """Follow one set of voltage-holding units past the nose, with no reactive limit."""
    from VeraGridEngine.enumerations import CpfParametrization
    from VeraGridEngine.Simulations.ContinuationPowerFlow.continuation_power_flow_driver import (
        ContinuationPowerFlowDriver,
    )
    from VeraGridEngine.Simulations.ContinuationPowerFlow.continuation_power_flow_input import (
        ContinuationPowerFlowInput,
    )
    from VeraGridEngine.Simulations.ContinuationPowerFlow.continuation_power_flow_options import (
        ContinuationPowerFlowOptions,
    )

    start = _base_injections(grid, keys, base) / float(grid.Sbase)
    driver = ContinuationPowerFlowDriver(
        grid=grid,
        options=ContinuationPowerFlowOptions(
            approximation_order=CpfParametrization.PseudoArcLength, step_max=0.1, error_tol=1.0e-4
        ),
        inputs=ContinuationPowerFlowInput(
            Sbase=start,
            Vbase=np.asarray(base.voltage),
            Starget=_target_injections(grid, keys, start, reference_buses, direction),
        ),
        pf_options=newton_options(control_q=False),
        scn_idx=0,
    )
    results = driver.run_at(t_idx=None)
    loading = np.asarray(results.lambdas, dtype=float)
    solved = np.asarray(results.converged, dtype=bool) & np.isfinite(loading)
    count = len(loading) if solved.all() else int(np.argmin(solved))
    top = int(np.argmax(loading[:count])) + 1 if count else 0
    return _Path(
        loading=np.r_[0.0, loading[:top]],
        voltage=np.abs(np.vstack([np.asarray(base.voltage)[None, :], results.voltages[:top]])),
        reactive=np.vstack([start[None, :], np.asarray(results.Sbus)[:top]]).imag * float(grid.Sbase),
        turned=top < count,
        errors=_logger_errors(driver.logger),
    )


def _first_past_limit(
    path: _Path, demand: Any, growth: Any, limits: dict[int, tuple[float, float]], start: int
) -> tuple[int, float, dict[int, str]] | None:
    """The first point where a unit is past a reactive limit, where it got there, and which limits.

    A unit's output is what its bus injects plus what the load there draws at that loading.
    """
    if not limits:
        return None
    for point in range(start, len(path.loading)):
        crossed: dict[int, str] = {}
        where = float(path.loading[point])
        for bus, (low, high) in limits.items():
            output = path.reactive[:, bus] + demand[bus] + growth[bus] * path.loading
            for side, past in (("Qmax", output - high), ("Qmin", low - output)):
                if past[point] <= _Q_TOLERANCE_MVAR:
                    continue
                crossed[bus] = side
                if point > 0 and past[point - 1] <= 0.0:
                    share = -past[point - 1] / (past[point] - past[point - 1])
                    step = float(path.loading[point] - path.loading[point - 1])
                    where = min(where, float(path.loading[point - 1]) + share * step)
        if crossed:
            return point, where, crossed
    return None


def _first_let_go(
    path: _Path, holding: dict[int, tuple[str, float]], start: int
) -> tuple[int, float, list[int]] | None:
    """The first point where units at a limit would take their voltage up again, and where.

    A unit at its highest output leaves it once the voltage is above its set-point, and one at
    its lowest once the voltage is below.
    """
    for point in range(max(start, 1), len(path.loading)):
        where = float(path.loading[point])
        free: list[int] = []
        for bus, (side, setpoint) in holding.items():
            back = (path.voltage[:, bus] - setpoint) * (1.0 if side == "Qmax" else -1.0)
            if back[point] <= _V_TOLERANCE_PU:
                continue
            free.append(bus)
            if back[point - 1] <= 0.0:
                share = -back[point - 1] / (back[point] - back[point - 1])
                step = float(path.loading[point] - path.loading[point - 1])
                where = min(where, float(path.loading[point - 1]) + share * step)
        if free:
            return point, where, free
    return None


def _let_go(grid: Any, keys: KeyMap, buses: list[int], units: set[str]) -> None:
    """The units that held the voltage of ``buses`` hold it again."""
    place = {id(bus): i for i, bus in enumerate(grid.buses)}
    for key, unit in keys.generators.items():
        if key in units and unit.active and place[id(unit.bus)] in buses:
            unit.is_controlled = True


def _hold_at_limit(grid: Any, keys: KeyMap, crossed: dict[int, str]) -> None:
    """Units past a limit stop holding the voltage and give the limit."""
    place = {id(bus): i for i, bus in enumerate(grid.buses)}
    for unit in keys.generators.values():
        side = crossed.get(place[id(unit.bus)])
        if side is not None and unit.active and unit.is_controlled:
            unit.is_controlled = False
            unit.Q = float(getattr(unit, side))


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Trace the bus voltages to the nose, raising the loads and, when asked, the generation.

    A generator that reaches a reactive limit changes the network's equations. Each set of
    units at their limits is traced as a path of its own from the same base, so the loading
    factor means the same on every path, and the curve goes over from one to the next where a
    unit reaches its limit, or leaves it because the voltage is back across its set-point.
    VeraGrid's own limit control in this study starts the increase
    again from the point of the switch and keeps the old base, which changes that meaning.
    """
    import VeraGridEngine as vg

    _exchange, document, _held_grid, _held_keys = state.require()
    grid, keys = state.fresh_grid()
    controlled = {bus.number for bus in document.buses if bus.type in ("pv", "ref")}
    reference = {bus.number for bus in document.buses if bus.type == "ref"}
    for unit in keys.generators.values():
        unit.is_controlled = int(str(unit.bus.code)) in controlled
    holders = {key for key, unit in keys.generators.items() if unit.is_controlled}
    direction = str(options["direction"])
    enforce = bool(options["enforce_q_limits"])
    bus_keys = _positions(grid.buses, keys.buses)

    loading: list[float] = []
    voltage: list[Any] = []
    notes = list(state.notes)
    held: list[str] = []
    let_go: list[str] = []
    holding: dict[int, tuple[str, float]] = {}
    since = 0.0
    nose_found = False
    status = "nose reached"
    while True:
        base = vg.power_flow(grid, newton_options(tolerance=1.0e-10))
        if not bool(base.converged):
            if not loading:
                return Answer(
                    method=_METHOD,
                    converged=False,
                    status=(
                        f"the base power flow did not converge after {int(base.iterations)} "
                        f"iterations; its final mismatch is {float(base.error)}"
                    ),
                )
            status = "stopped where the last generator reached its reactive limit"
            break
        path = _trace(grid, keys, base, reference, direction)
        if len(path.loading) < 2 and not loading:
            detail = "; ".join(path.errors) or "VeraGrid returned no converged continuation point"
            return Answer(method=_METHOD, converged=False, status=detail)
        if loading and float(path.loading[-1]) <= since:
            # With this unit at its limit there is no solution at a higher loading.
            nose_found = path.turned
            status = "nose reached where a generator came to its reactive limit"
            break
        begin = int(np.searchsorted(path.loading, since, side="right")) if loading else 0
        crossing = None
        release = None
        if enforce:
            demand, growth = _reactive_demand(grid, keys)
            limits = _bus_limits(grid, keys, reference)
            crossing = _first_past_limit(path, demand, growth, limits, begin)
            free = {
                bus: at for bus, at in holding.items()
                if let_go.count(bus_keys[bus]) < _MOST_RELEASES
            }
            release = _first_let_go(path, free, begin)
        if release is not None and (crossing is None or release[1] < crossing[1]):
            loading.extend(float(value) for value in path.loading[begin : release[0]])
            voltage.extend(path.voltage[begin : release[0]])
            since = release[1]
            let_go.extend(bus_keys[bus] for bus in release[2])
            _let_go(grid, keys, release[2], holders)
            for bus in release[2]:
                del holding[bus]
            continue
        end = len(path.loading) if crossing is None else crossing[0]
        loading.extend(float(value) for value in path.loading[begin:end])
        voltage.extend(path.voltage[begin:end])
        if crossing is None:
            nose_found = path.turned
            if not nose_found:
                status = "stopped before the nose: VeraGrid's corrector found no further point"
            notes.extend(path.errors)
            break
        since = crossing[1]
        held.extend(bus_keys[bus] for bus in crossing[2])
        setpoints = _setpoints(grid, keys)
        holding.update({bus: (side, setpoints[bus]) for bus, side in crossing[2].items()})
        _hold_at_limit(grid, keys, crossing[2])

    if held:
        notes.append(
            f"Units reached a reactive limit at {len(set(held))} buses on the way, first at "
            f"{held[0]}."
        )
    if let_go:
        notes.append(
            f"Units left their reactive limit again at {len(set(let_go))} buses on the way, first "
            f"at {let_go[0]}, where the voltage came back to its set-point."
        )
    if enforce:
        notes.append("The reference bus has no reactive limit in this study.")
    max_loading = max(loading[-1], since)
    base_load_mw = sum(float(load.P) for load in keys.loads.values() if load.active)
    lines = {
        key: [float(row[column]) for row in voltage] for column, key in enumerate(bus_keys)
    }
    return Answer(
        method=_METHOD,
        status=status,
        summary={
            "max_loading": max_loading,
            "nose_found": nose_found,
            "load_margin_mw": max_loading * base_load_mw,
        },
        tables={
            "buses": [
                {"key": key, "v_pu": values[-1], "v_base_pu": values[0]}
                for key, values in lines.items()
            ]
        },
        curves={"voltage": {"x": loading, "lines": lines}},
        notes=notes,
    )
