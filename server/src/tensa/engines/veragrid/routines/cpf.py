"""Continuation power flow with VeraGrid, answered on the upper nose curve."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.routines import NOSE_NOTE, Answer
from tensa.engines.veragrid.keymap import KeyMap
from tensa.engines.veragrid.static import _load_power, _positions, newton_options

_METHOD = (
    "VeraGrid's continuation Newton method with pseudo-arc-length steps raises the injections "
    "from the solved base case, for each part of the network that hangs together."
)

# A reactive output this close to its limit, in MVAr, is at it and not past it.
_Q_TOLERANCE_MVAR = 1.0e-6
# A voltage has to be this far back across its set-point, in pu, for a unit to leave its limit.
_V_TOLERANCE_PU = 1.0e-7
# How often the units of one bus may leave a limit, so that no two paths can take turns for ever.
_MOST_RELEASES = 3
# Steps of the continuation, along the curve in radians, pu and loading, finer than this gain
# nothing, and neither does an attempt that brings the loading no further than this share.
_SMALLEST_STEP = 1.0e-5
_NO_ADVANCE = 1.0e-7


def _hold_loads(grid: Any, keys: KeyMap, voltage: Any) -> None:
    """Have every load be the power it draws at the solved base case, whatever the voltage.

    That power is what the loading factor multiplies. VeraGrid's continuation would count the
    parts of a load that follow the voltage twice, and has them in none of its derivatives.
    """
    size = {id(bus): abs(complex(voltage[i])) for i, bus in enumerate(grid.buses)}
    for load in keys.loads.values():
        drawn = _load_power(load, size[id(load.bus)])
        load.P, load.Q = drawn.real, drawn.imag
        load.Ir = load.Ii = load.G = load.B = 0.0


def _rise(grid: Any, keys: KeyMap, direction: str) -> Any:
    """What a loading factor of one adds to the injection of each bus, per unit of the system:
    the loads once more and, when asked, the generation. A reference bus meets what is left."""
    rise = np.zeros(len(grid.buses), dtype=complex)
    place = {id(bus): i for i, bus in enumerate(grid.buses)}
    for load in keys.loads.values():
        if load.active:
            rise[place[id(load.bus)]] -= complex(float(load.P), float(load.Q))
    if direction == "load_and_generation":
        for unit in keys.generators.values():
            if unit.active:
                rise[place[id(unit.bus)]] += max(float(unit.P), 0.0)
    return rise / float(grid.Sbase)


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


@dataclass(frozen=True)
class _Part:
    """One part of the network that hangs together, for the units that hold a voltage now."""

    circuit: Any
    at: Any
    """The places of its buses among those of the grid."""
    places: Any
    """VeraGrid's lists of the buses by what is known of them."""

    def rises(self, rise: Any) -> bool:
        """Whether anything changes with the loading at a bus other than a reference."""
        return bool(np.any(rise[self.at][self.places.no_slack] != 0.0))


def _parts(grid: Any) -> list[_Part]:
    """The parts of the network with a supply."""
    from VeraGridEngine.Compilers.circuit_to_data import compile_numerical_circuit_at

    circuit = compile_numerical_circuit_at(grid, scn_idx=0, t_idx=None)
    found = []
    for island in circuit.split_into_islands(ignore_single_node_islands=False):
        places = island.get_simulation_indices()
        if len(places.vd):
            found.append(_Part(island, np.asarray(island.bus_data.original_idx, dtype=int), places))
    return found


def _trace(part: _Part, voltage: Any, rise: Any) -> _Path:
    """Follow one part with one set of voltage-holding units past its nose, with no reactive
    limit. Each part has a curve of its own, which is why VeraGrid's driver is not used: it
    writes the loading factors of the last part over those of the others.

    The method measures how far it has come by the angles between -180 and 180 degrees, so it
    stops where a bus passes 180 from the reference. Turning all angles of the part alike
    changes no equation, so it goes on from there with the middle one at zero.
    """
    from VeraGridEngine.enumerations import CpfParametrization, CpfStopAt
    from VeraGridEngine.Simulations.ContinuationPowerFlow.continuation_power_flow import (
        continuation_nr,
    )

    circuit, places = part.circuit, part.places
    matrices = circuit.get_admittance_matrices()
    branches = circuit.passive_branch_data
    v = np.asarray(voltage)[part.at]
    more = rise[part.at]
    nothing = np.zeros(len(v), dtype=complex)
    loading = [0.0]
    volts = [v]
    powers = [v * np.conj(matrices.Ybus @ v)]
    angles = np.angle(v)
    turned = False
    step = 0.01
    while step >= _SMALLEST_STEP:
        middle = (np.max(angles) + np.min(angles)) / 2.0
        found = continuation_nr(
            Ybus=matrices.Ybus, Cf=branches.Cf, Ct=branches.Ct, Yf=matrices.Yf, Yt=matrices.Yt,
            branch_rates=branches.rates, Sbase=float(circuit.Sbase),
            Sbus_base=powers[-1], I0=nothing, Y0=nothing, Sbus_target=powers[-1] + more,
            V=volts[-1] * np.exp(-1j * middle), distributed_slack=False,
            bus_installed_power=circuit.bus_data.installed_power,
            vd=places.vd, pv=places.pv, pq=places.pq, pqv=places.pqv, p=places.p,
            step=step, approximation_order=CpfParametrization.PseudoArcLength, adapt_step=True,
            step_min=0.01 * step, step_max=10.0 * step, error_tol=1.0e-4, tol=1.0e-6,
            max_it=20, stop_at=CpfStopAt.Nose, original_bus_types=circuit.bus_data.bus_types,
        )  # fmt: skip
        since = loading[-1]
        for factor, v, power in zip(found.lmbda, found.V, found.Sbus, strict=True):
            if since + float(factor) < loading[-1]:
                turned = True
                break
            v = v * np.exp(1j * middle)
            angles = angles + np.angle(v / volts[-1])
            loading.append(since + float(factor))
            volts.append(v)
            powers.append(power)
        if turned or loading[-1] - since <= _NO_ADVANCE * max(since, 1.0):
            # The nose is between two points, or nothing was gained: on from here in finer steps.
            step /= 10.0
    size = np.zeros((len(loading), len(voltage)))
    reactive = np.zeros((len(loading), len(voltage)))
    size[:, part.at] = np.abs(np.array(volts))
    reactive[:, part.at] = np.array(powers).imag * float(circuit.Sbase)
    return _Path(np.array(loading), size, reactive, turned)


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


@dataclass
class _Curve:
    """The voltages of one part from the base case to where its loading ends."""

    at: Any
    loading: list[float] = field(default_factory=list)
    voltage: list[Any] = field(default_factory=list)
    held: list[str] = field(default_factory=list)
    let_go: list[str] = field(default_factory=list)
    end: float = 0.0
    nose_found: bool = False
    status: str = "nose reached"

    def add(self, path: _Path, begin: int, end: int) -> None:
        self.loading.extend(float(value) for value in path.loading[begin:end])
        self.voltage.extend(path.voltage[begin:end][:, self.at])


class _Study:
    """The grid of the study, whose units hold a voltage or give a reactive limit in turn."""

    def __init__(self, state: Any, options: dict[str, Any]) -> None:
        _exchange, document, _grid, _keys = state.require()
        self.grid, self.keys = state.fresh_grid()
        self.reference = {bus.number for bus in document.buses if bus.type == "ref"}
        self.holders = {key for key, unit in self.keys.generators.items() if unit.is_controlled}
        self.enforce = bool(options["enforce_q_limits"])
        self.direction = str(options["direction"])
        self.bus_keys = _positions(self.grid.buses, self.keys.buses)

    def solve(self) -> Any:
        import VeraGridEngine as vg

        return vg.power_flow(self.grid, newton_options(tolerance=1.0e-10))

    def follow(self, at: Any, base: Any, rise: Any) -> _Curve:
        """Trace the part with the buses ``at`` to its nose, from the solved base case.

        A generator that reaches a reactive limit changes the equations. Each set of units at
        their limits is traced as a path of its own from the same base, so the loading factor
        means the same on every path, and the curve goes over from one to the next where a unit
        reaches its limit, or leaves it because the voltage is back across its set-point.
        """
        grid, keys = self.grid, self.keys
        curve = _Curve(at)
        inside = set(at.tolist())
        holding: dict[int, tuple[str, float]] = {}
        while True:
            if not bool(base.converged):
                curve.status = "stopped where the last generator reached its reactive limit"
                return curve
            part = next(part for part in _parts(grid) if inside & set(part.at.tolist()))
            path = _trace(part, base.voltage, rise)
            if curve.loading and float(path.loading[-1]) <= curve.end:
                # With this unit at its limit there is no solution at a higher loading.
                curve.nose_found = path.turned
                curve.status = "nose reached where a generator came to its reactive limit"
                return curve
            begin = int(np.searchsorted(path.loading, curve.end, side="right")) if curve.loading else 0
            crossing = None
            release = None
            if self.enforce:
                demand, growth = _reactive_demand(grid, keys)
                limits = {
                    bus: both
                    for bus, both in _bus_limits(grid, keys, self.reference).items()
                    if bus in inside
                }
                crossing = _first_past_limit(path, demand, growth, limits, begin)
                free = {
                    bus: side for bus, side in holding.items()
                    if curve.let_go.count(self.bus_keys[bus]) < _MOST_RELEASES
                }
                release = _first_let_go(path, free, begin)
            if release is not None and (crossing is None or release[1] < crossing[1]):
                curve.add(path, begin, release[0])
                curve.end = release[1]
                curve.let_go.extend(self.bus_keys[bus] for bus in release[2])
                _let_go(grid, keys, release[2], self.holders)
                for bus in release[2]:
                    del holding[bus]
            elif crossing is not None:
                curve.add(path, begin, crossing[0])
                curve.end = crossing[1]
                curve.held.extend(self.bus_keys[bus] for bus in crossing[2])
                setpoints = _setpoints(grid, keys)
                holding.update({bus: (side, setpoints[bus]) for bus, side in crossing[2].items()})
                _hold_at_limit(grid, keys, crossing[2])
            else:
                curve.add(path, begin, len(path.loading))
                curve.end = curve.loading[-1]
                curve.nose_found = path.turned
                if not path.turned:
                    curve.status = (
                        "stopped before the nose: VeraGrid's corrector found no further point"
                    )
                return curve
            base = self.solve()


def _limit_notes(curves: list[_Curve]) -> list[str]:
    """What the units did that came to a reactive limit on the way."""
    notes = []
    held = [key for curve in curves for key in curve.held]
    let_go = [key for curve in curves for key in curve.let_go]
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
    return [*notes, "The reference bus has no reactive limit in this study."]


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Trace the bus voltages to the nose, raising the loads and, when asked, the generation.

    Parts of the network that do not hang together each have a nose. The loading factor is one
    for the whole case, so it ends at the lowest of them.
    """
    study = _Study(state, options)
    grid, keys = study.grid, study.keys
    base = study.solve()
    if not bool(base.converged):
        return Answer(
            method=_METHOD,
            converged=False,
            status=(
                f"the base power flow did not converge after {int(base.iterations)} "
                f"iterations; its final mismatch is {float(base.error)}"
            ),
        )
    notes = list(state.notes)
    if any(load.active and any((load.Ir, load.Ii, load.G, load.B)) for load in keys.loads.values()):
        notes.append(
            "A load that follows the voltage is raised from the power it draws in the base case, "
            "and does not follow the voltage on the way."
        )
    _hold_loads(grid, keys, base.voltage)
    rise = _rise(grid, keys, study.direction)
    parts = _parts(grid)
    rising = [part for part in parts if part.rises(rise)]
    if not rising:
        raise ElementValidationError(
            "no load in service is at a bus other than a reference bus, so there is nothing to "
            "raise that the network could not carry"
        )
    curves: list[_Curve] = []
    for part in rising:
        curves.append(study.follow(part.at, base if not curves else study.solve(), rise))
    last = min(curves, key=lambda curve: curve.end)
    if len(last.loading) < 2 and not last.held:
        return Answer(
            method=_METHOD, converged=False, notes=notes,
            status="VeraGrid's corrector found no point beyond the base case",
        )
    if len(parts) > 1:
        notes.append(
            f"The network is in {len(parts)} parts that do not hang together. The loads of all of "
            f"them rise by the same factor, and the loading ends at the nose of the part with "
            f"{study.bus_keys[last.at[0]]}."
        )
    if study.enforce:
        notes.extend(_limit_notes(curves))

    # The curves of the other parts at the loadings of the one that ends first.
    voltage = np.tile(np.abs(np.asarray(base.voltage)), (len(last.loading), 1))
    for curve in curves:
        own = np.asarray(curve.voltage)
        for column, place in enumerate(curve.at):
            voltage[:, place] = np.interp(last.loading, curve.loading, own[:, column])
    dead = np.abs(np.asarray(base.voltage)) == 0.0
    drawn = sum(float(load.P) for load in keys.loads.values() if load.active)
    lines: dict[str, list[float | None]] = {
        key: [None] * len(voltage) if dead[column] else voltage[:, column].tolist()
        for column, key in enumerate(study.bus_keys)
    }
    if last.nose_found:
        notes.append(NOSE_NOTE)
    return Answer(
        method=_METHOD,
        status=last.status,
        summary={
            "max_loading": last.end,
            "nose_found": last.nose_found,
            "load_margin_mw": last.end * drawn,
        },
        tables={
            "buses": [
                {"key": key, "v_pu": values[-1], "v_base_pu": values[0]}
                for key, values in lines.items()
            ]
        },
        curves={"voltage": {"x": last.loading, "lines": lines}},
        notes=notes,
    )
