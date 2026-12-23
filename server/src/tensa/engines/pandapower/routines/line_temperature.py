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
    "weather": "pandapower's temperature-dependent Newton power flow, with the heat balance of "
    "each conductor in the given weather after Ngoko, Sugihara and Funaki",
    "rated_rise": "pandapower's temperature-dependent Newton power flow, with the temperature "
    "rise of each line in proportion to its losses after Frank, Sexauer and Mohagheghi",
}
#: pandapower holds the resistance where it is this far over the reference temperature, in K,
#: so past it the temperature and the resistance no longer belong together.
_HIGHEST_RISE = 250.0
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


def _describe(net: Any, built: BuiltNetwork, lines: Any, options: dict[str, Any]) -> None:
    """Write the conductors into the line table.

    The network has every line at a length of 1 km. pandapower's heat balance is over one metre
    of conductor and takes the resistance of that metre from the same number as the power flow,
    so a line gets its length here. In a bundle of n each conductor carries the nth part of the
    current through n times the resistance: that is the heat of the whole current in a
    conductor of the bundle's resistance over n, which a length n times as long gives.
    """
    air = float(options["air_celsius"])
    table = net.line
    table["tdpf"] = False
    for row, given, r_pu in lines:
        if not row.in_service:
            continue
        at = row.index
        values = {
            "alpha": given["alpha"],
            "reference_temperature_degree_celsius": given["r_ref_celsius"],
            "air_temperature_degree_celsius": air,
            "temperature_degree_celsius": air,
        }
        if options["model"] == "weather":
            length = float(given["length_km"]) * float(given.get("conductors") or 1.0)
            for name in ("r_ohm_per_km", "x_ohm_per_km", "c_nf_per_km", "g_us_per_km"):
                table.at[at, name] = float(table.at[at, name]) / length
            table.at[at, "length_km"] = length
            values |= {
                "conductor_outer_diameter_m": given["diameter_mm"] / 1000.0,
                "wind_speed_m_per_s": options["wind_m_s"],
                "wind_angle_degree": options["wind_angle_deg"],
                "solar_radiation_w_per_sq_m": options["sun_w_m2"],
                "solar_absorptivity": options["absorptivity"],
                "emissivity": options["emissivity"],
            }
            if options["after_s"] is not None:
                values["temperature_degree_celsius"] = given["start_celsius"]
                values["mc_joule_per_m_k"] = given["heat_capacity_j_m_k"]
        else:
            # The rise over the air at the rating, and the losses the line then has.
            rise = float(given["rated_rise_k"])
            assert row.rate_a_mva is not None  # noqa: S101 - _conductors asks for one
            hot = _resistance(r_pu, given, air + rise)
            losses = hot * (row.rate_a_mva / built.base_mva) ** 2 * built.base_mva
            values["r_theta_kelvin_per_mw"] = rise / losses
        for name, value in values.items():
            table.at[at, name] = float(value)
        table.at[at, "tdpf"] = True


def _resistance(r_pu: float, given: dict[str, Any], celsius: float) -> float:
    return r_pu * (1.0 + float(given["alpha"]) * (celsius - float(given["r_ref_celsius"])))


def _without_current(given: dict[str, Any], options: dict[str, Any]) -> float:
    """The temperature of a conductor that carries nothing: that of the air and the sun."""
    from pandapower.pf.create_jacobian_tdpf import calc_a0_a1_a2_tau

    air = float(options["air_celsius"])
    if options["model"] != "weather":
        return air
    after = options["after_s"]
    settled, _a1, _a2, tau = calc_a0_a1_a2_tau(
        t_air_pu=air, t_max_pu=air, t_ref_pu=float(given["r_ref_celsius"]), r_ref_ohm_per_m=0.0,
        conductor_outer_diameter_m=float(given["diameter_mm"]) / 1000.0,
        mc_joule_per_m_k=math.nan if after is None else float(given["heat_capacity_j_m_k"]),
        wind_speed_m_per_s=options["wind_m_s"], wind_angle_degree=options["wind_angle_deg"],
        s_w_per_square_meter=options["sun_w_m2"], alpha_pu=float(given["alpha"]),
        solar_absorptivity=options["absorptivity"], emissivity=options["emissivity"],
    )
    if after is None:
        return float(settled)
    return float(settled - (settled - float(given["start_celsius"])) * math.exp(-after / tau))


def _drop(net: Any, row: BranchRow) -> float:
    """The voltage along a line in pu, zero where rounding is all there is of it."""
    ends = [
        net.res_bus.at[bus, "vm_pu"] * np.exp(1j * np.radians(net.res_bus.at[bus, "va_degree"]))
        for bus in (row.from_bus, row.to_bus)
    ]
    drop = float(abs(ends[0] - ends[1]))
    return drop if math.isfinite(drop) and drop > 1.0e-12 else 0.0


def _solve(net: Any, **more: Any) -> None:
    import pandapower as pp

    pp.runpp(
        net, algorithm="nr", calculate_voltage_angles=True, trafo_model="pi", numba=False,
        # pandapower compares this with a mismatch in pu, and with temperatures over 100.
        tolerance_mva=1.0e-9, **more,
    )


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Solve the voltages and the conductor temperatures together."""
    from pandapower.powerflow import LoadflowNotConverged

    _checked(options)
    built = state.require_built()
    lines = _conductors(built, options)
    if not any(row.table == "ext_grid" and row.in_service for row in built.generators):
        raise ElementValidationError(
            "the power flow needs a unit in service at a reference bus, and the case has none"
        )
    weather = options["model"] == "weather"
    method = _METHOD[options["model"]]
    notes = [
        *built.notes,
        "A line that is not listed keeps the resistance of the case.",
        "What heats a conductor is its series current; the charging current is left out.",
    ]
    if weather:
        notes.append(
            "pandapower takes the temperature as a quadratic in the square of the current, fitted "
            "for conductors up to about 80 degC; it runs high well past that."
        )
    net = copy.deepcopy(built.net)
    try:
        # A flat start also solves lines without reactance, which a DC start divides by.
        _solve(net, init="flat")
    except (LoadflowNotConverged, np.linalg.LinAlgError):
        return Answer(
            method=method, converged=False, notes=notes,
            status="the power flow at the resistances of the case did not converge",
        )
    before = math.fsum(_branch_flow(net, row, dc=False).loss for row in built.branches)
    _describe(net, built, lines, options)
    heated = net.line["tdpf"].to_numpy(dtype=bool)
    if heated.any():
        # pandapower looks at the temperatures only once it has made a step, and makes none from
        # voltages that already solve the network. These are a little off for that reason.
        held = set(net.ext_grid.bus[net.ext_grid.in_service.astype(bool)])
        angle = net.res_bus["va_degree"].fillna(0.0) + [
            0.0 if bus in held else 0.05 for bus in net.res_bus.index
        ]
        magnitude = net.res_bus["vm_pu"].fillna(1.0)
        try:
            _solve(
                net, init_vm_pu=magnitude, init_va_degree=angle, tdpf=True,
                tdpf_update_r_theta=weather, tdpf_delay_s=options["after_s"],
            )
        except (LoadflowNotConverged, np.linalg.LinAlgError):
            return Answer(
                method=method, converged=False, notes=notes,
                status="the power flow and the conductor temperatures found no common solution",
            )
    table: list[dict[str, Any]] = []
    for row, given, r_pu in lines:
        flow = _branch_flow(net, row, dc=False)
        read = (
            float(net.res_line.at[row.index, "temperature_degree_celsius"])
            if row.in_service else math.nan
        )
        # A line that is out or has no supply is not in the solution, and pandapower gives one
        # with no current the temperature of the air whatever the sun does.
        carries = row.in_service and _drop(net, row) > 0.0
        celsius = read if carries else _without_current(given, options)
        if celsius - float(given["r_ref_celsius"]) > _HIGHEST_RISE:
            return Answer(
                method=method, converged=False, notes=notes,
                status=f"{row.key} would reach {celsius:.0f} degC, where pandapower's model of a "
                "conductor no longer holds",
            )
        table.append({
            "key": row.key, "celsius": celsius, "r_pu": _resistance(r_pu, given, celsius),
            "r_before_pu": r_pu, "loss_mw": flow.loss,
        })
    hottest = max(table, key=lambda item: item["celsius"])
    return Answer(
        method=method,
        summary={
            "loss_mw": math.fsum(_branch_flow(net, row, dc=False).loss for row in built.branches),
            "loss_before_mw": before,
            "hottest_celsius": hottest["celsius"],
            "hottest_key": hottest["key"],
        },
        tables={"lines": table},
        notes=notes,
    )
