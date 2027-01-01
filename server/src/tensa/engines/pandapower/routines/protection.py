"""Overcurrent relay operating times for a three-phase bus fault."""

from __future__ import annotations

import math
import warnings
from dataclasses import dataclass
from typing import Any

from tensa.core.errors import ElementValidationError
from tensa.engines.pandapower.network import BranchRow, BuiltNetwork, build_network
from tensa.engines.pandapower.state import PandapowerState
from tensa.engines.routines import Answer
from tensa.engines.zero_sequence import iec_60909_notes

_METHOD = (
    "pandapower calculates the IEC 60909 initial symmetrical current of a three-phase fault, as "
    "its short-circuit study does, and what each branch end carries of it. Each relay trips on "
    "pandapower's IEC 60255 inverse-time curve of that current."
)
_CURVES = {
    "standard": "standard_inverse",
    "very": "very_inverse",
    "extremely": "extremely_inverse",
}


@dataclass(frozen=True)
class _Relay:
    """One checked relay row."""

    key: str
    end: str
    curve: str
    pickup_ka: float
    time_multiplier: float


def _fault_bus(built: BuiltNetwork, key: str) -> int:
    for number, bus in built.buses.items():
        if bus.key != key:
            continue
        if not bool(built.net.bus.at[number, "in_service"]):
            raise ElementValidationError(f"fault_bus {key!r} is out of service")
        return number
    raise ElementValidationError(f"fault_bus {key!r} is not a bus of the case")


def _check_relays(built: BuiltNetwork, rows: list[dict[str, Any]]) -> list[_Relay]:
    branches = {row.key: row for row in built.branches}
    checked: list[_Relay] = []
    seen: set[tuple[str, str]] = set()
    for place, row in enumerate(rows, start=1):
        key = str(row.get("key"))
        branch = branches.get(key)
        if branch is None:
            raise ElementValidationError(f"relay branch {key!r} is not a branch of the case")
        end = row.get("end")
        if end not in ("from", "to"):
            raise ElementValidationError(f"end in relay row {place} must be 'from' or 'to'")
        curve = row.get("curve")
        if curve not in _CURVES:
            raise ElementValidationError(
                f"curve in relay row {place} must be standard, very or extremely"
            )
        pickup = row.get("pickup_ka")
        if not isinstance(pickup, (int, float)) or isinstance(pickup, bool) or pickup <= 0:
            raise ElementValidationError(f"pickup_ka in relay row {place} must be positive")
        multiplier = row.get("time_multiplier")
        if (
            not isinstance(multiplier, (int, float))
            or isinstance(multiplier, bool)
            or multiplier <= 0
        ):
            raise ElementValidationError(f"time_multiplier in relay row {place} must be positive")
        mark = (key, str(end))
        if mark in seen:
            raise ElementValidationError(f"two relays are given for {key!r} at the {end} end")
        seen.add(mark)
        checked.append(_Relay(key, str(end), str(curve), float(pickup), float(multiplier)))
    return checked


def _branch_current(net: Any, branch: BranchRow, end: str) -> float:
    """The fault current at one end of a branch, in kA at that end's voltage.

    pandapower leaves out a current under 1e-10 pu, which is a branch that feeds nothing.
    """
    if not branch.in_service:
        return 0.0
    if branch.table == "line":
        value = net.res_line_sc.at[branch.index, f"ikss_{end}_ka"]
    else:
        side = "hv" if end == "from" else "lv"
        value = net.res_trafo_sc.at[branch.index, f"ikss_{side}_ka"]
    return float(value) if math.isfinite(value) else 0.0


def _trip_times(relays: list[_Relay], currents: list[float]) -> list[float | None]:
    """When each relay trips, or None, from the protection function of pandapower's relay.

    The relay's constructor reads its settings off switches of the net and runs a fault of its
    own to grade them. All the settings are given here, so it is passed over.
    """
    import pandas as pd  # type: ignore[import-untyped]
    from pandapower.protection.protection_devices.ocrelay import OCRelay

    class _Seen:
        """The one table of a net the protection function reads."""

        res_switch_sc = pd.DataFrame({"ikss_ka": currents})

    answer: list[float | None] = []
    for place, relay in enumerate(relays):
        device: Any = object.__new__(OCRelay)
        device.switch_index = place
        device.oc_relay_type = "IDMT"
        device.activation_parameter = "i_ka"
        device.tripped = False
        device.I_s = relay.pickup_ka
        device.tms = relay.time_multiplier
        device.t_grade = 0.0
        device.curve_type = _CURVES[relay.curve]
        device._select_k_alpha()  # noqa: SLF001 - sets the constants of the curve
        result = device.protection_function(_Seen, "sc")
        answer.append(float(result["trip_melt_time_s"]) if result["trip_melt"] else None)
    return answer


def run(state: PandapowerState, options: dict[str, Any]) -> Answer:
    """Solve the fault once and read every relay's current and trip time off it."""
    from pandapower.shortcircuit.calc_sc import calc_sc

    # The network of the short-circuit study: every machine behind its subtransient
    # impedance, the one on the reference bus among them.
    built = build_network(
        state.require_built().document,
        short_circuit=True,
        rated_power_factor=options.get("rated_power_factor"),
    )
    fault_bus = _fault_bus(built, str(options["fault_bus"]))
    relays = _check_relays(built, options["relays"])
    if not any(row.in_service for row in built.generators):
        raise ElementValidationError(
            "no generator in service has a subtransient reactance, so the fault current cannot "
            "be calculated"
        )
    notes = [
        *built.notes,
        *iec_60909_notes(built.document),
        "The voltage before the fault is the IEC maximum voltage factor; the load current is "
        "not part of what a relay sees.",
        "The relays are not directional, and no breaker opens before another relay trips.",
    ]
    failure = ""
    try:
        with warnings.catch_warnings():
            # It says that voltages and powers are left out beside a tapped transformer.
            # Only the currents are read here.
            warnings.simplefilter("ignore")
            calc_sc(
                built.net,
                bus=fault_bus,
                fault="3ph",
                case="max",
                branch_results=True,
                inverse_y=False,
            )
    except Exception as exc:  # noqa: BLE001 - every solver failure is the study's answer
        failure = str(exc) or type(exc).__name__
    # pandapower takes the buses no machine reaches out of the fault it solves.
    if fault_bus not in built.net._is_elements_final["bus_is_idx"]:  # noqa: SLF001
        failure = "no machine with a subtransient reactance feeds the faulted bus"
    if failure:
        return Answer(
            method=_METHOD,
            converged=False,
            status=f"the fault has no solution: {failure}",
            notes=notes,
        )
    branches = {row.key: row for row in built.branches}
    currents = [_branch_current(built.net, branches[relay.key], relay.end) for relay in relays]
    return Answer(
        method=_METHOD,
        tables={
            "relays": [
                {
                    "key": relay.key,
                    "end": relay.end,
                    "current_ka": current,
                    "trips": seconds is not None,
                    "trip_time_s": seconds,
                }
                for relay, current, seconds in zip(
                    relays, currents, _trip_times(relays, currents), strict=True
                )
            ]
        },
        notes=notes,
    )
