"""Transformer taps moved in whole steps until each holds a voltage, by one rule for
every engine.

The engines' own tap controllers differ in the bus they can hold, in where a tap starts
and in what they do when two of them work against each other. The rule is here, and an
engine solves the power flows between the steps.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import CaseDocument
from tensa.engines.routines import Answer

#: A voltage this close to the edge of its band is in it.
_EDGE_PU = 1.0e-9
#: A step of the tap that moves the voltage less than this does not move it.
_RESPONSE_PU = 1.0e-7


class TapNetwork(Protocol):
    """What the rule needs of an engine's network."""

    def scale_ratio(self, key: str, factor: float) -> None:
        """Give a transformer its ratio in the case times ``factor``."""

    def solve_voltages(self) -> bool:
        """Solve the power flow as the network stands; whether it has a solution."""

    def voltage(self, bus: str) -> float | None:
        """The last solution's voltage at a bus in pu, None where the bus has none."""


@dataclass
class TapControl:
    """One tap changer, the bus it holds and where it stands."""

    key: str
    bus: str
    ratio: float
    v_set: float
    band: float
    step: float
    lowest: int
    highest: int
    position: int = 0
    #: 1 where a higher position raises the voltage, -1 where it lowers it.
    sense: int = 0
    v_before: float = 0.0
    v: float = 0.0

    def factor(self, position: int) -> float:
        return 1.0 + position * self.step

    def missing(self) -> float:
        """How far the voltage is under its set point, or 0 where it is in the band."""
        gap = self.v_set - self.v
        return 0.0 if abs(gap) <= self.band / 2.0 + _EDGE_PU else gap


def _number(row: dict[str, Any], name: str, place: int) -> float:
    if row.get(name) is None:
        raise ElementValidationError(f"row {place}: {name} is missing")
    return float(row[name])


def _whole(row: dict[str, Any], name: str, place: int) -> int:
    value = _number(row, name, place)
    if value != int(value):
        raise ElementValidationError(f"row {place}: {name} must be a whole number, got {value}")
    return int(value)


def read_controls(rows: Sequence[dict[str, Any]], document: CaseDocument) -> list[TapControl]:
    """The rows of the request, each refused by name where it cannot be done."""
    transformers = {record.key: record for record in document.transformers}
    buses = {bus.key for bus in document.buses}
    controls: dict[str, TapControl] = {}
    for place, row in enumerate(rows, start=1):
        record = transformers.get(str(row.get("key")))
        if record is None:
            raise ElementValidationError(
                f"row {place}: {row.get('key')} is not a transformer of the case"
            )
        if not record.in_service:
            raise ElementValidationError(f"row {place}: transformer {record.key} is out of service")
        if record.key in controls:
            raise ElementValidationError(f"row {place}: transformer {record.key} has two controls")
        if row.get("bus") not in buses:
            raise ElementValidationError(f"row {place}: {row.get('bus')} is not a bus of the case")
        control = TapControl(
            key=record.key,
            bus=str(row["bus"]),
            # The readers take a ratio of zero for none, as the case formats do.
            ratio=float(record.tap or 1.0),
            v_set=_number(row, "v_set_pu", place),
            band=_number(row, "band_pu", place),
            step=_number(row, "step_pct", place) / 100.0,
            lowest=_whole(row, "lowest", place),
            highest=_whole(row, "highest", place),
        )
        if control.v_set <= 0.0 or control.step <= 0.0:
            raise ElementValidationError(f"row {place}: v_set_pu and step_pct must be above zero")
        if control.lowest > 0 or control.highest < 0:
            raise ElementValidationError(
                f"row {place}: the positions must include 0, the ratio of the case"
            )
        if control.factor(control.lowest) <= 0.0:
            raise ElementValidationError(
                f"row {place}: position {control.lowest} would take the ratio of {control.key} to "
                "zero or below"
            )
        if control.band < control.step * control.v_set:
            raise ElementValidationError(
                f"row {place}: a band of {control.band:g} pu is narrower than one step of the tap, "
                "which could step over it for ever"
            )
        controls[record.key] = control
    return list(controls.values())


def _find_sense(network: TapNetwork, control: TapControl) -> None:
    """Which way the tap moves the voltage of its bus, from a power flow one step away.

    It depends on where the bus is: a higher ratio raises the voltage on the from side of a
    transformer and lowers it on the to side, near or far.
    """
    side = 1 if control.position < control.highest else -1
    network.scale_ratio(control.key, control.factor(control.position + side))
    solved = network.solve_voltages()
    beside = network.voltage(control.bus) if solved else None
    network.scale_ratio(control.key, control.factor(control.position))
    if beside is None:
        raise ElementValidationError(
            f"the power flow has no solution one step of {control.key} away from where it stands"
        )
    change = (beside - control.v) * side
    if abs(change) < _RESPONSE_PU:
        raise ElementValidationError(
            f"the tap of {control.key} does not move the voltage of {control.bus}: a unit holds "
            "it, or the bus is in another part of the network"
        )
    control.sense = 1 if change > 0.0 else -1


def _read(network: TapNetwork, controls: list[TapControl]) -> None:
    for control in controls:
        voltage = network.voltage(control.bus)
        if voltage is None:
            raise ElementValidationError(f"{control.bus} has no voltage to hold in the case")
        control.v = voltage


def _settle(network: TapNetwork, controls: list[TapControl]) -> str | None:
    """Move the taps until each voltage is in its band or its tap at the last position.

    The answer is None, or why there is no such place. Taps that work against each other
    can come back to positions they had; from there one moves at a time, the one furthest
    from its band.
    """
    seen: set[tuple[int, ...]] = set()
    one_at_a_time = False
    while True:
        wanting: list[tuple[float, TapControl, int]] = []
        for control in controls:
            gap = control.missing()
            if gap == 0.0 or control.lowest == control.highest:
                continue
            if not control.sense:
                _find_sense(network, control)
            position = control.position + (control.sense if gap > 0.0 else -control.sense)
            if control.lowest <= position <= control.highest:
                wanting.append((abs(gap), control, position))
        if not wanting:
            return None
        positions = tuple(control.position for control in controls)
        if positions in seen:
            if one_at_a_time:
                return "the taps work against each other and never settle"
            one_at_a_time = True
            seen.clear()
        seen.add(positions)
        if one_at_a_time:
            wanting = [max(wanting, key=lambda entry: entry[0])]
        for _gap, control, position in wanting:
            control.position = position
            network.scale_ratio(control.key, control.factor(position))
        if not network.solve_voltages():
            return "the power flow has no solution at the positions the taps came to: " + ", ".join(
                f"{control.key} at {control.position}" for control in controls
            )
        _read(network, controls)


def hold_voltages(network: TapNetwork, controls: list[TapControl], method: str) -> Answer:
    """The study's answer without its table of buses, which the engine adds from the
    network as it is left: solved at the last positions."""
    if not network.solve_voltages():
        return Answer(
            method=method,
            converged=False,
            status="the power flow of the case as it stands did not converge",
        )
    _read(network, controls)
    for control in controls:
        control.v_before = control.v
    failure = _settle(network, controls)
    # Finding which way a tap works leaves a solution one step away.
    if failure is None and not network.solve_voltages():
        failure = "the power flow did not converge again at the last positions"
    if failure is not None:
        return Answer(method=method, converged=False, status=failure)
    _read(network, controls)
    held = sum(control.missing() == 0.0 for control in controls)
    return Answer(
        method=method,
        status=(
            "solved"
            if held == len(controls)
            else f"{len(controls) - held} of {len(controls)} taps are at their last position"
        ),
        summary={"held": held, "at_limit": len(controls) - held},
        tables={
            "taps": [
                {
                    "key": control.key,
                    "ratio_before": control.ratio,
                    "position": control.position,
                    "ratio": control.ratio * control.factor(control.position),
                    "bus": control.bus,
                    "v_before_pu": control.v_before,
                    "v_pu": control.v,
                    "held": control.missing() == 0.0,
                }
                for control in controls
            ]
        },
    )


__all__ = ["TapControl", "TapNetwork", "hold_voltages", "read_controls"]
