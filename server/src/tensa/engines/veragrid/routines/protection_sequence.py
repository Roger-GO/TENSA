"""What the overcurrent relays do after a three-phase fault, one after the other."""

from __future__ import annotations

import math
from collections.abc import Iterator
from itertools import groupby
from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.routines import Answer
from tensa.engines.veragrid.grid import reason_of
from tensa.engines.veragrid.keymap import KeyMap
from tensa.engines.veragrid.sequence import LOADS_IN_A_FAULT, add_companion, no_fault_current
from tensa.engines.veragrid.static import fault_driver

_METHOD = (
    "VeraGrid solves the three-phase fault on top of the AC power flow, with each machine behind "
    "its subtransient impedance, and again after every breaker that opens or closes. Between two "
    "events the currents stand still and each relay goes on by its curve."
)
_NOTES = (
    LOADS_IN_A_FAULT,
    "The power flow before the fault is solved again for the network as each breaker leaves it.",
    "A breaker takes its branch out at both ends.",
    "A part of the network cut off from the reference goes on with a unit of its own as reference.",
    "The relays are not directional, and each measures the phase current of its branch end, load "
    "current included.",
)
_WORDS = {
    "trip": "relay trips",
    "target": "another element of the relay trips",
    "open": "breaker opens",
    "close": "breaker closes",
    "lockout": "relay locks out",
    "reset": "relay counts anew",
    "fault clears": "fault goes away",
}
_MOST_RECLOSES = 4


def _curves() -> dict[str, Any]:
    """VeraGrid's curves by the names it gives them, without the one drawn point by point."""
    from VeraGridEngine.enumerations import ProtectionTimeMode

    return {
        str(mode.value): mode for mode in ProtectionTimeMode
        if mode is not ProtectionTimeMode.Inverse
    }


class _Row:
    """One row of ``relays``, read with the refusal of what it cannot be."""

    def __init__(self, row: dict[str, Any]) -> None:
        name = row.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ElementValidationError("every relay needs a name")
        self.name, self._row = name.strip(), row

    def refuse(self, what: str) -> ElementValidationError:
        return ElementValidationError(f"relay {self.name}: {what}")

    def has(self, column: str) -> bool:
        return self._row.get(column) is not None

    def number(self, column: str, *, zero: bool = False) -> float:
        value = self._row.get(column)
        if value is None or not math.isfinite(value) or value < 0.0 or (value == 0.0 and not zero):
            raise self.refuse(f"{column} must be a number {'from' if zero else 'above'} 0")
        return float(value)

    def branch(self, column: str, keys: KeyMap) -> Any:
        key = self._row.get(column)
        if key not in keys.branches:
            raise self.refuse(f"{column} is {key!r}, which is not a branch of the case")
        branch = keys.branches[key]
        if not branch.active:
            raise self.refuse(f"{key} is out of service")
        return branch

    def one_of(self, column: str, choices: list[str]) -> str:
        value = self._row.get(column)
        if value not in choices:
            raise self.refuse(f"{column} must be one of {', '.join(choices)}, got {value!r}")
        return str(value)

    def needless(self, columns: tuple[str, ...], why: str) -> None:
        given = [column for column in columns if self.has(column)]
        if given:
            raise self.refuse(f"{', '.join(given)} {why}")


def _device(row: _Row, keys: KeyMap) -> Any:
    """The relay of VeraGrid for one row."""
    from VeraGridEngine.Devices.Protection.recloser import RecloserDevice
    from VeraGridEngine.Devices.Protection.relay_device import OvercurrentRelayDevice
    from VeraGridEngine.enumerations import ProtectionResetMode, ProtectionTimeMode

    times = 0.0
    if row.has("recloses"):
        times = row.number("recloses", zero=True)
        if times != int(times) or times > _MOST_RECLOSES:
            raise row.refuse(f"recloses must be a whole number up to {_MOST_RECLOSES}")
    device = RecloserDevice(name=row.name) if times else OvercurrentRelayDevice(name=row.name)
    device.device = row.branch("branch", keys)
    device.breaker = row.branch("opens", keys) if row.has("opens") else device.device
    device.terminal_to = row.one_of("end", ["from", "to"]) == "to"
    device.breaker_time = row.number("breaker_s", zero=True)
    device.ground_enabled, device.phase_enabled = False, True
    device.phase_pickup = 1000.0 * row.number("pickup_ka")
    curves = _curves()
    device.phase_mode = curves[row.one_of("curve", list(curves))]
    if device.phase_mode is ProtectionTimeMode.Definite:
        device.phase_delay = row.number("delay_s")
        row.needless(("time_dial", "reset_s"), "has no part in a definite time")
    else:
        device.phase_time_multiplier = row.number("time_dial")
        row.needless(("delay_s",), "is for the curve Definite time alone")
    if row.has("instantaneous_ka"):
        device.phase_instantaneous = 1000.0 * row.number("instantaneous_ka")
    if row.has("reset_s"):
        device.phase_reset_mode = ProtectionResetMode.Electromechanical
        device.phase_reset_time = row.number("reset_s")
    if not times:
        row.needless(("dead_time_s", "reclaim_s"), "is for a relay that closes again (recloses)")
        return device
    device.reclose_count = int(times)
    # Every shot by the one curve: VeraGrid calls the shots on the first curve the fast ones.
    device.fast_shots = int(times) + 1
    for number in range(1, _MOST_RECLOSES + 1):
        setattr(device, f"interval_{number}", row.number("dead_time_s"))
    device.reset_time = row.number("reclaim_s")
    return device


class _Scenes:
    """The network with some breakers open, with the fault or after it, each solved once."""

    def __init__(self, base: Any, faulted: Any) -> None:
        self._base = base
        self._bus = next(i for i, bus in enumerate(base.grid.buses) if bus is faulted)
        self._solved: dict[tuple[frozenset[int], bool], Any] = {}

    def _at(self, opened: list[Any], fault: bool) -> Any:
        from VeraGridEngine.Simulations.ProtectionCoordination.switching_study import (
            recalculate_after_opening,
        )

        if fault and not opened:
            return self._base
        state = (frozenset(id(breaker) for breaker in opened), fault)
        if state not in self._solved:
            self._solved[state] = recalculate_after_opening(
                self._base, opened, solve_fault=fault, fault_index=0
            )
        return self._solved[state]

    def _fed(self, driver: Any, fault: bool) -> bool:
        from VeraGridEngine.Simulations.ProtectionCoordination.switching_study import (
            fault_is_deenergized,
        )

        return fault and not fault_is_deenergized(driver, 0)

    def fault_ka(self, opened: list[Any], fault: bool) -> float:
        """The current of the fault."""
        driver = self._at(opened, fault)
        if not self._fed(driver, fault):
            return 0.0
        current = float(np.abs(driver.results.ICurrent[self._bus, 0]))
        if not current > 0.0:
            raise ValueError("a unit is left with the fault, and VeraGrid gives no current of it")
        return current

    def relay_ka(self, relay: Any, opened: list[Any], fault: bool) -> float:
        """The current a relay measures."""
        from VeraGridEngine.Simulations.ProtectionCoordination.protection_coordination import (
            evaluate_device_fault,
            evaluate_prefault_device,
        )

        if any(breaker is relay.device for breaker in opened):
            return 0.0
        driver = self._at(opened, fault)
        measured = (
            evaluate_device_fault(driver, relay, 0)
            if self._fed(driver, fault) else evaluate_prefault_device(driver, relay)
        )
        return float(measured.phase_current_a) / 1000.0


def _rows(events: list[Any], scenes: _Scenes, names: dict[int, str]) -> Iterator[dict[str, Any]]:
    """The events in time order, each with the current of its relay and of the fault."""
    opened: list[Any] = []
    fault, order = True, 0
    for _time, group in groupby(events, key=lambda event: round(float(event.time), 9)):
        together = list(group)
        before, was = list(opened), fault
        for event in together:
            action = str(event.action.value)
            if action == "open":
                opened.append(event.breaker)
            elif action == "close":
                opened = [breaker for breaker in opened if breaker is not event.breaker]
            elif action == "fault clears":
                fault = False
        # All that happens at one instant is there in the network that follows it.
        left = scenes.fault_ka(opened, fault)
        for event in together:
            action, order = str(event.action.value), order + 1
            current = None
            if event.relay is not None:
                current = (
                    scenes.relay_ka(event.relay, opened, fault) if action == "close"
                    else scenes.relay_ka(event.relay, before, was)
                )
            yield {
                "order": order,
                "t_s": float(event.time),
                "relay": None if event.relay is None else event.relay.name,
                "branch": None if event.breaker is None else names[id(event.breaker)],
                "event": _WORDS.get(action, action),
                "current_ka": current,
                "fault_ka": left,
            }


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Let VeraGrid find the events, and read the currents at each off the same networks."""
    from VeraGridEngine.Simulations.ProtectionCoordination.relay_trip_sequence import (
        simulate_relay_trips,
    )

    state.require()
    grid, keys = state.fresh_grid()
    faulted = options["fault_bus"]
    if faulted not in keys.buses:
        raise ElementValidationError(f"fault_bus {faulted!r} is not a bus of the case")
    if not keys.buses[faulted].active:
        raise ElementValidationError(f"fault_bus {faulted} is out of service")
    relays: dict[str, Any] = {}
    for given in options["relays"]:
        row = _Row(given)
        if row.name in relays:
            raise ElementValidationError(f"two relays have the name {row.name}")
        relays[row.name] = _device(row, keys)
    devices = list(relays.values())
    for device in devices:
        if hasattr(device, "reclose_count") and any(
            other is not device and other.breaker is device.breaker for other in devices
        ):
            raise ElementValidationError(
                f"relay {device.name} closes its breaker again, so no other relay can open it"
            )
        grid.add_element(device)

    # With its last breaker open the faulted bus can be left with a unit that still feeds it.
    add_companion(grid, keys.buses[faulted])
    _exchange, document, _grid, _keys = state.require()
    driver = fault_driver(
        grid, keys, document, [faulted],
        r_fault_pu=options["r_fault_pu"], x_fault_pu=options["x_fault_pu"],
    )
    notes = [*state.notes, *_NOTES, *no_fault_current(document)]
    if any(device.phase_instantaneous for device in devices):
        notes.append("VeraGrid lets an element that trips at once take 0.01 s.")
    status = ""
    if driver is None:
        status = "the power flow before the fault did not converge, so there is no fault current"
    elif not bool(driver.results.fault_solved[0]):
        status = f"VeraGrid has no solution of the fault: nothing feeds {faulted}"
    if status:
        return Answer(_METHOD, converged=False, status=status, notes=notes)
    assert driver is not None  # noqa: S101 - said above
    names = {id(branch): key for key, branch in keys.branches.items()}
    scenes = _Scenes(driver, keys.buses[faulted])
    try:
        sequence = simulate_relay_trips(driver, devices, 0, options["fault_clears_s"])
        events = list(_rows(sequence.events, scenes, names))
    except ValueError as exc:
        return Answer(
            _METHOD, converged=False, notes=notes,
            status=f"VeraGrid could not solve the network after a breaker opened: {reason_of(exc)}",
        )
    cleared_at: float | None = None
    for event in events:
        if event["fault_ka"] > 0.0:
            cleared_at = None
        elif cleared_at is None:
            cleared_at = event["t_s"]
    trips = sum(1 for event in events if event["event"] == _WORDS["trip"])
    return Answer(
        _METHOD,
        summary={"cleared": cleared_at is not None, "clearing_s": cleared_at, "trips": trips},
        tables={"events": events},
        notes=notes,
    )


__all__ = ["run"]
