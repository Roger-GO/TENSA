"""Power flow with the resistance of overhead lines at the temperature their current gives."""

from __future__ import annotations

import copy
import math
from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.pandapower.convert import _branch_flow
from tensa.engines.pandapower.network import BranchRow, BuiltNetwork
from tensa.engines.routines import Answer

_METHOD = {
    "weather": "pandapower's Newton power flow, repeated with each conductor at the temperature "
    "that pandapower's heat balance (after Ngoko, Sugihara and Funaki) gives for its current",
    "rated_rise": "pandapower's Newton power flow, repeated with each conductor at a temperature "
    "whose rise is in proportion to its losses (after Frank, Sexauer and Mohagheghi)",
}
#: pandapower's own limit of its model of a conductor: this many K over the reference temperature.
_HIGHEST_RISE = 250.0
#: pandapower fits its heat balance at this temperature of the conductor, in degC.
_FITTED_AT = 80.0
_SETTLED_K = 1.0e-6
_MOST_ROUNDS = 100
_WEATHER = ("wind_m_s", "wind_angle_deg", "sun_w_m2")


def _needed(options: dict[str, Any]) -> list[tuple[str, float]]:
    """The columns a line has to give, each with what it must be greater than."""
    needed = [("r_ref_celsius", -273.0), ("alpha", 0.0)]
    if options["model"] == "weather":
        needed += [("length_km", 0.0), ("diameter_mm", 0.0)]
        if options["after_s"] is not None:
            needed += [("heat_capacity_j_m_k", 0.0), ("start_celsius", -273.0)]
    else:
        needed.append(("rated_rise_k", 0.0))
    return needed


def _conductors(
    built: BuiltNetwork, options: dict[str, Any]
) -> list[tuple[BranchRow, dict[str, Any], float]]:
    """The lines asked for, each with its row of the request and its resistance in pu."""
    branches = {row.key: row for row in built.branches}
    records = {line.key: line for line in built.document.lines}
    voltages = {bus.number: bus.vn_kv for bus in built.document.buses}
    found: list[tuple[BranchRow, dict[str, Any], float]] = []
    seen: set[str] = set()
    for place, given in enumerate(options["lines"], start=1):
        key = given.get("key")
        where = f"row {place} of lines"
        if key not in branches:
            raise ElementValidationError(f"{where} names {key!r}, which is not a line of the case")
        if key not in records:
            raise ElementValidationError(f"{where} names {key}, a transformer and no overhead line")
        if key in seen:
            raise ElementValidationError(f"{where} names {key} a second time")
        seen.add(key)
        record, row = records[key], branches[key]
        if row.table != "line":
            raise ElementValidationError(
                f"{key} joins buses of different base voltages, so it has no one current to heat it"
            )
        if not voltages[record.from_bus]:
            raise ElementValidationError(
                f"the case gives no base voltage at the buses of {key}, so its current in "
                "amperes is not known"
            )
        if not record.r_pu or record.r_pu < 0.0:
            raise ElementValidationError(f"{key} has no resistance in the case to correct")
        for name, least in _needed(options):
            value = given.get(name)
            if value is None or not math.isfinite(value) or value <= least:
                raise ElementValidationError(
                    f"{name} in {where} must be a number greater than {least:g}"
                )
        count = given.get("conductors")
        if count is not None and (count < 1.0 or count != int(count)):
            raise ElementValidationError(f"conductors in {where} must be a whole number from 1")
        if options["model"] == "rated_rise" and row.rate_a_mva is None:
            raise ElementValidationError(
                f"{key} has no rating in the case, which rated_rise_k in {where} belongs to"
            )
        found.append((row, given, float(record.r_pu)))
    return found


def _checked(options: dict[str, Any]) -> None:
    if options["model"] == "weather":
        missing = [name for name in _WEATHER if options[name] is None]
        if missing:
            raise ElementValidationError(f"the weather model needs {', '.join(missing)}")
        return
    given = [name for name in (*_WEATHER, "after_s") if options[name] is not None]
    if given:
        raise ElementValidationError(
            f"{', '.join(given)} has no part in the rated_rise model, whose rise in temperature "
            "goes with the losses alone"
        )


class _Conductor:
    """One line asked for: its current in the solved network and the temperature that gives."""

    def __init__(
        self, built: BuiltNetwork, row: BranchRow, given: dict[str, Any], r_pu: float,
        options: dict[str, Any],
    ) -> None:
        record = next(line for line in built.document.lines if line.key == row.key)
        voltage = next(bus.vn_kv for bus in built.document.buses if bus.number == row.from_bus)
        assert voltage  # noqa: S101 - _conductors asks for one
        self.row, self.r_pu = row, r_pu
        self._x_pu = record.x_pu or 0.0
        self._air = float(options["air_celsius"])
        self._alpha, self._reference = float(given["alpha"]), float(given["r_ref_celsius"])
        self._ampere = 1000.0 * built.base_mva / (math.sqrt(3.0) * voltage)
        self._after = options["after_s"]
        self._start = given.get("start_celsius")
        self._rise, self._rated = 0.0, 0.0
        self._curve: tuple[float, float, float, float] | None = None
        if options["model"] == "weather":
            # Each conductor of a bundle of n carries the nth part of the current through n times
            # the resistance.
            self._count = float(given.get("conductors") or 1.0)
            ohm = r_pu * voltage**2 / built.base_mva
            self._curve = self._heat_balance(
                given, options, self._count * ohm / (1000.0 * float(given["length_km"]))
            )
        else:
            assert row.rate_a_mva is not None  # noqa: S101 - _conductors asks for one
            self._rise, self._rated = float(given["rated_rise_k"]), row.rate_a_mva / built.base_mva

    def _heat_balance(
        self, given: dict[str, Any], options: dict[str, Any], ohm_per_m: float
    ) -> tuple[float, float, float, float]:
        """The temperature as a quadratic in the square of the current, and its time constant."""
        from pandapower.pf.create_jacobian_tdpf import calc_a0_a1_a2_tau

        found = calc_a0_a1_a2_tau(
            t_air_pu=self._air, t_max_pu=_FITTED_AT, t_ref_pu=self._reference,
            r_ref_ohm_per_m=ohm_per_m,
            conductor_outer_diameter_m=float(given["diameter_mm"]) / 1000.0,
            mc_joule_per_m_k=float(given.get("heat_capacity_j_m_k") or math.nan),
            wind_speed_m_per_s=options["wind_m_s"], wind_angle_degree=options["wind_angle_deg"],
            s_w_per_square_meter=options["sun_w_m2"], alpha_pu=self._alpha,
            solar_absorptivity=options["absorptivity"], emissivity=options["emissivity"],
        )
        a0, a1, a2, tau = (float(value) for value in found)
        return a0, a1, a2, tau

    def current_pu(self, net: Any, celsius: float) -> float:
        """The series current of the line, zero for one that is out or has no supply."""
        if not self.row.in_service:
            return 0.0
        ends = [
            net.res_bus.at[bus, "vm_pu"]
            * np.exp(1j * np.radians(net.res_bus.at[bus, "va_degree"]))
            for bus in (self.row.from_bus, self.row.to_bus)
        ]
        value = float(abs(ends[0] - ends[1])) / abs(complex(self.resistance(celsius), self._x_pu))
        return value if math.isfinite(value) else 0.0

    def celsius(self, current_pu: float) -> float:
        """The temperature this current gives; infinite where the heat grows without end."""
        if self._curve is None:
            # rise = rated rise * (I / rated I)^2 * R(T) / R(rated temperature), solved for T.
            hot = 1.0 + self._alpha * (self._air + self._rise - self._reference)
            per = self._rise * (current_pu / self._rated) ** 2 / hot
            if per * self._alpha >= 1.0:
                return math.inf
            return (self._air + per * (1.0 - self._alpha * self._reference)) / (
                1.0 - per * self._alpha
            )
        a0, a1, a2, tau = self._curve
        square = (current_pu * self._ampere / self._count) ** 2
        settled = a0 + a1 * square + a2 * square**2
        if self._after is None:
            return settled
        assert self._start is not None  # noqa: S101 - _conductors asks for one
        return settled - (settled - float(self._start)) * math.exp(-float(self._after) / tau)

    def resistance(self, celsius: float) -> float:
        """The resistance in pu at a temperature."""
        return self.r_pu * (1.0 + self._alpha * (celsius - self._reference))

    def too_hot(self, celsius: float) -> bool:
        """Whether the temperature is past what the model of a conductor holds for."""
        return celsius - self._reference > _HIGHEST_RISE


def _solve(net: Any, *, again: bool) -> bool:
    """Solve the network where it stands, from the last solution or a flat start."""
    import pandapower as pp
    from pandapower.powerflow import LoadflowNotConverged

    # A flat start also solves lines without reactance, which a DC start divides by.
    start: dict[str, Any] = {"init": "flat"}
    if again:
        start = {
            "init_vm_pu": net.res_bus["vm_pu"].fillna(1.0),
            "init_va_degree": net.res_bus["va_degree"].fillna(0.0),
        }
    try:
        pp.runpp(
            net, algorithm="nr", calculate_voltage_angles=True, trafo_model="pi", numba=False,
            # pandapower compares this with a mismatch in pu.
            tolerance_mva=1.0e-9, **start,
        )
    except (LoadflowNotConverged, np.linalg.LinAlgError):
        return False
    return True


def _settle(net: Any, conductors: list[_Conductor], air: float) -> tuple[list[float], str]:
    """Go from the current to the temperature and back until neither moves.

    pandapower's own solution of the two together (``runpp`` with ``tdpf``) is not used: its
    Newton step converges slowly or not at all for a warm line, can end thousands of degrees
    under the air, and leaves out the sun on a line with no current. Where it does converge it
    agrees with this one.
    """
    table = net.line
    cold = table["r_ohm_per_km"].astype(float).copy()
    held = [air] * len(conductors)
    for turn in range(_MOST_ROUNDS):
        for conductor, celsius in zip(conductors, held, strict=True):
            at = conductor.row.index
            table.at[at, "r_ohm_per_km"] = (
                cold[at] * conductor.resistance(celsius) / conductor.r_pu
            )
        if not _solve(net, again=turn > 0):
            return held, "the power flow has no solution with the conductors as warm as they get"
        warm = [
            conductor.celsius(conductor.current_pu(net, celsius))
            for conductor, celsius in zip(conductors, held, strict=True)
        ]
        for conductor, celsius in zip(conductors, warm, strict=True):
            if math.isinf(celsius):
                return held, f"{conductor.row.key} heats without end at its current"
        moved = max(abs(new - old) for new, old in zip(warm, held, strict=True))
        held = warm
        if moved < _SETTLED_K:
            for conductor, celsius in zip(conductors, held, strict=True):
                if conductor.too_hot(celsius):
                    return held, (
                        f"{conductor.row.key} would reach {celsius:.0f} degC, where pandapower's "
                        "model of a conductor no longer holds"
                    )
            return held, ""
    return held, "the currents and the conductor temperatures did not settle"


def _losses(net: Any, built: BuiltNetwork) -> float:
    return math.fsum(_branch_flow(net, row, dc=False).loss for row in built.branches)


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Solve the voltages and the conductor temperatures together."""
    _checked(options)
    built = state.require_built()
    conductors = [
        _Conductor(built, row, given, r_pu, options)
        for row, given, r_pu in _conductors(built, options)
    ]
    if not any(row.table == "ext_grid" and row.in_service for row in built.generators):
        raise ElementValidationError(
            "the power flow needs a unit in service at a reference bus, and the case has none"
        )
    method = _METHOD[options["model"]]
    notes = [
        *built.notes,
        "A line that is not listed keeps the resistance of the case.",
        "What heats a conductor is its series current; the charging current is left out.",
    ]
    if options["model"] == "weather":
        notes.append(
            "pandapower takes the temperature as a quadratic in the square of the current, fitted "
            "for conductors up to about 80 degC; it runs high well past that."
        )
    net = copy.deepcopy(built.net)
    if not _solve(net, again=False):
        return Answer(
            method=method, converged=False, notes=notes,
            status="the power flow at the resistances of the case did not converge",
        )
    before = _losses(net, built)
    held, failure = _settle(net, conductors, float(options["air_celsius"]))
    if failure:
        return Answer(method=method, converged=False, status=failure, notes=notes)
    table = [
        {
            "key": conductor.row.key, "celsius": celsius,
            "r_pu": conductor.resistance(celsius), "r_before_pu": conductor.r_pu,
            "loss_mw": _branch_flow(net, conductor.row, dc=False).loss,
        }
        for conductor, celsius in zip(conductors, held, strict=True)
    ]
    hottest = max(range(len(held)), key=held.__getitem__)
    return Answer(
        method=method,
        summary={
            "loss_mw": _losses(net, built),
            "loss_before_mw": before,
            "hottest_celsius": held[hottest],
            "hottest_key": conductors[hottest].row.key,
        },
        tables={"lines": table},
        notes=notes,
    )
