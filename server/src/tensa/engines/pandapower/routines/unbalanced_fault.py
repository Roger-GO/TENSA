"""Faults to earth and between phases, from pandapower's sequence networks.

pandapower solves the positive and the zero sequence of a network and takes the negative
sequence for the positive one, gives a machine no zero sequence, and has no fault of two
phases to earth. So its impedances at the fault are read here, with a machine's own
negative and zero sequence put in, and the three are joined by the rule of the fault.
"""

from __future__ import annotations

import cmath
import math
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from importlib import import_module
from typing import Any

from tensa.core.errors import ElementValidationError
from tensa.engines.pandapower.convert import load_power
from tensa.engines.pandapower.network import BuiltNetwork, build_network
from tensa.engines.routines import Answer
from tensa.engines.zero_sequence import (
    OPEN_PU,
    POWER_FLOW_FAULT,
    UNFED,
    fed_buses,
    iec_60909_notes,
    unearthed_parts,
)

# IEC 60909-0, table 1: the voltage factor of the largest and the smallest current. The
# smallest is lower below 1 kV, with the tolerance of 10 % that pandapower takes as well.
_C_MAX = 1.1
_C_MIN = 1.0
_C_MIN_LOW_VOLTAGE = 0.9

# pandapower multiplies the zero-sequence impedance of a transformer by this for the largest
# current, before the term in its reactance.
_KT_OF_NO_REACTANCE = 0.95 * _C_MAX

# What pandapower puts at every machine in the zero sequence, in MVA at 1 pu, to keep its
# matrix regular. It is taken away again where the machine's own admittance goes in.
_STAND_IN_MVA = 1.0 / complex(1.0e3, 1.0e3)

# A magnetising impedance this many percent of the leakage is an open circuit.
_OPEN_PERCENT = 1.0e10

_METHODS = {
    "iec_max": "the largest currents of IEC 60909 (voltage factor 1.1 behind corrected impedances)",
    "iec_min": "the smallest currents of IEC 60909 (voltage factor 1.0, warm conductors)",
    "power_flow": "the voltages of the power flow before the fault, with loads and shunts as "
    "impedances and no factor of IEC 60909",
}


def _fault_network(built: BuiltNetwork, options: dict[str, Any]) -> BuiltNetwork:
    """A network of its own with the machines behind their subtransient reactances."""
    if options["method"] == "power_flow":
        # At a power factor of 1 the correction of IEC 60909 is the voltage factor alone,
        # which _set_machines takes out.
        network = build_network(built.document, short_circuit=True, rated_power_factor=1.0)
        network.notes = [note for note in network.notes if "IEC" not in note]
    else:
        network = build_network(
            built.document, short_circuit=True, rated_power_factor=options["rated_power_factor"]
        )
    if not any(row.in_service for row in network.generators):
        raise ElementValidationError(
            "no generator in service has a subtransient reactance, so there is no fault current"
        )
    return network


def _prefault(built: BuiltNetwork, network: BuiltNetwork) -> bool:
    """Solve the power flow, and leave its voltages and loads in ``network``."""
    import copy

    import numpy as np
    import pandapower as pp
    from pandapower.powerflow import LoadflowNotConverged

    solved = copy.deepcopy(built.net)
    try:
        pp.runpp(
            solved,
            calculate_voltage_angles=True,
            tolerance_mva=1.0e-10,
            trafo_model="pi",
            numba=False,
        )
    except (LoadflowNotConverged, np.linalg.LinAlgError):
        return False
    net = network.net
    net.res_bus = solved.res_bus.loc[net.bus.index].copy()
    net._options = {"trafo_model": "pi"}
    # pandapower turns the loads into impedances at these voltages and leaves the shunts
    # out, so a shunt (the charging of a transformer too) goes in as the load it is.
    for index, power in load_power(built, solved).items():
        net.load.loc[index, ["p_mw", "q_mvar"]] = power
    for index in net.shunt.index[net.shunt["in_service"]]:
        pp.create_load(
            net,
            int(net.shunt.at[index, "bus"]),
            p_mw=float(solved.res_shunt.at[index, "p_mw"]),
            q_mvar=float(solved.res_shunt.at[index, "q_mvar"]),
        )
    return True


def _zero_sequence_of_branches(network: BuiltNetwork, options: dict[str, Any]) -> None:
    """The zero-sequence data of lines and transformers, from the ratios of the request."""
    net = network.net
    for column, ratio in (("r", "line_r0_r1"), ("x", "line_x0_x1")):
        name = f"{column}0_ohm_per_km"
        net.line[name] = net.line[f"{column}_ohm_per_km"].astype(float) * options[ratio]
    net.line["c0_nf_per_km"] = net.line["c_nf_per_km"].astype(float) * options["line_b0_b1"]
    # A line's resistance at the end of the fault, which only the smallest current asks for.
    warm = options["conductor_end_temperature_c"]
    net.line["endtemp_degree"] = 20.0 if warm is None else warm
    if net.trafo.empty:
        return
    ratio = options["transformer_x0_x1"]
    net.trafo["vector_group"] = options["transformer_connection"]
    vk = net.trafo["vk_percent"].astype(float).abs()
    vkr = net.trafo["vkr_percent"].astype(float)
    net.trafo["vk0_percent"], net.trafo["vkr0_percent"] = vk * ratio, vkr * ratio
    # The case has no zero-sequence magnetising impedance, so there is no path through one.
    net.trafo["mag0_percent"], net.trafo["mag0_rx"] = _OPEN_PERCENT, 0.0
    net.trafo["si0_hv_partial"] = 0.5
    lines = {line.key for line in network.document.lines}
    for row in network.branches:
        if row.table == "trafo" and row.key in lines:
            # A line between two nominal voltages is held as a transformer and stays a line.
            r_pu = float(vkr.at[row.index]) * options["line_r0_r1"]
            x_pu = math.sqrt(max(vk.at[row.index] ** 2 - vkr.at[row.index] ** 2, 0.0))
            net.trafo.at[row.index, "vector_group"] = "YNyn"
            net.trafo.at[row.index, "vkr0_percent"] = r_pu
            net.trafo.at[row.index, "vk0_percent"] = math.hypot(r_pu, x_pu * options["line_x0_x1"])


def _set_machines(network: BuiltNetwork, x_ratio: float, *, corrected: bool) -> None:
    """Give every machine the reactance ``x_ratio`` times its subtransient one.

    IEC 60909 puts one correction on a machine's three sequences, the one worked out from
    its subtransient reactance, which the network has in the impedances already.
    """
    gen = network.net.gen
    factor = 1.0 if corrected else 1.0 / _C_MAX
    if "own_x" not in gen.columns:
        gen["own_x"], gen["own_r"] = gen["xdss_pu"], gen["rdss_ohm"]
    gen["xdss_pu"] = gen["own_x"] * x_ratio * factor
    gen["rdss_ohm"] = gen["own_r"] * factor


def _earth(network: BuiltNetwork, bus: int, name: str, admittance_mva: complex, kt: float) -> None:
    """A path to earth for the zero sequence alone, of this admittance at 1 pu.

    A delta-star transformer with nothing on its delta side is that path: nothing flows in
    it in the positive and the negative sequence. Its positive-sequence impedance has no
    reactance, so the correction pandapower makes is ``kt`` alone.
    """
    import pandapower as pp

    net = network.net
    voltage = float(net.bus.at[bus, "vn_kv"])
    impedance = net.sn_mva / admittance_mva / kt
    size = 100.0 * abs(impedance)
    delta = pp.create_bus(net, vn_kv=voltage, name=name)
    pp.create_transformer_from_parameters(
        net,
        hv_bus=delta,
        lv_bus=bus,
        sn_mva=net.sn_mva,
        vn_hv_kv=voltage,
        vn_lv_kv=voltage,
        vk_percent=size,
        vkr_percent=size,
        pfe_kw=0.0,
        i0_percent=0.0,
        vector_group="Dyn",
        vk0_percent=size,
        vkr0_percent=100.0 * impedance.real,
        mag0_percent=_OPEN_PERCENT,
        mag0_rx=0.0,
        si0_hv_partial=0.5,
        name=name,
    )
    if "res_bus" in net and len(net.res_bus):
        # The voltage before the fault of the new bus, which carries nothing.
        net.res_bus.loc[delta] = net.res_bus.loc[bus]


def _earth_machines(network: BuiltNetwork, options: dict[str, Any], *, corrected: bool) -> None:
    """The zero sequence of the machines, and one weak path where nothing is earthed."""
    kt = _KT_OF_NO_REACTANCE if options["method"] == "iec_max" else 1.0
    gen = network.net.gen
    factor = _C_MAX if corrected else 1.0
    admittances: dict[int, complex] = {}
    for row in network.generators:
        if not row.in_service or not bool(network.net.bus.at[row.bus, "in_service"]):
            continue
        unit = gen.loc[row.index]
        resistance = float(unit["own_r"]) * float(unit["sn_mva"]) / float(unit["vn_kv"]) ** 2
        impedance = factor * complex(resistance, float(unit["own_x"]) * options["machine_x0_x1"])
        if impedance == 0.0:
            raise ElementValidationError(
                "machine_x0_x1 must be above 0: a machine without a resistance would have no "
                "zero-sequence impedance at all"
            )
        admittances[row.bus] = admittances.get(row.bus, 0j) + float(unit["sn_mva"]) / impedance
    for bus, admittance in admittances.items():
        _earth(network, bus, f"bus {bus} machines", admittance - _STAND_IN_MVA, kt)
    for part in unearthed_parts(network.document, str(options["transformer_connection"])):
        weak = float(network.net.sn_mva) / complex(0.0, OPEN_PU)
        _earth(network, part[0], f"bus {part[0]} open", weak, kt)


@contextmanager
def _phase_shifts() -> Iterator[None]:
    """Keep the phase shifts of the transformers in the networks of a fault.

    pandapower builds them for IEC 60909, without the shifts. A study on the power flow has the
    network of the power flow. The zero sequence is turned by no transformer.
    """
    from pandapower.pypower.idx_brch import SHIFT

    # The package has a function of the module's name, which an import by name would find.
    faults: Any = import_module("pandapower.shortcircuit.calc_sc")
    set_up, zero = faults._add_ppc_options, faults._pd2ppc_zero

    def with_angles(net: Any, **given: Any) -> None:
        set_up(net, **{**given, "calculate_voltage_angles": True})

    def unturned(*given: Any) -> Any:
        whole, network = zero(*given)
        network["branch"][:, SHIFT] = 0.0
        return whole, network

    faults._add_ppc_options, faults._pd2ppc_zero = with_angles, unturned
    try:
        yield
    finally:
        faults._add_ppc_options, faults._pd2ppc_zero = set_up, zero


def _impedances(
    network: BuiltNetwork, numbers: list[int], options: dict[str, Any]
) -> dict[int, tuple[complex, complex, complex]]:
    """The impedances of the three sequences at each bus, in pu; none without a source."""
    from pandapower.shortcircuit.calc_sc import calc_sc

    method = options["method"]
    net = network.net
    corrected = method != "power_flow"
    _set_machines(network, 1.0, corrected=corrected)
    _earth_machines(network, options, corrected=corrected)
    settings: dict[str, Any] = {
        "bus": numbers,
        # The factors of the largest current are no part of the other two.
        "case": "max" if method == "iec_max" else "min",
        "use_pre_fault_voltage": method == "power_flow",
        # A sparse solution for each bus, since a full inverse of a large network has no room.
        "inverse_y": False,
    }

    def read(resistance: str, reactance: str) -> dict[int, complex]:
        table = net.res_bus_sc
        return {
            number: complex(r, x) * net.sn_mva / float(net.bus.at[number, "vn_kv"]) ** 2
            for number, r, x in zip(table.index, table[resistance], table[reactance], strict=True)
        }

    calc_sc(net, fault="1ph", **settings)
    first, zero = read("rk_ohm", "xk_ohm"), read("rk0_ohm", "xk0_ohm")
    second = first
    if options["machine_x2_x1"] != 1.0:
        _set_machines(network, options["machine_x2_x1"], corrected=corrected)
        calc_sc(net, fault="1ph", **settings)
        second = read("rk_ohm", "xk_ohm")
    return {
        number: (first[number], second[number], zero[number])
        for number in numbers
        if cmath.isfinite(first[number]) and cmath.isfinite(second[number])
    }


def _current_pu(
    fault: str, voltage: float, z1: complex, z2: complex, z0: complex, z_fault: complex
) -> float:
    """The larger current of a faulted phase, per unit.

    The fault impedance is from each faulted phase to earth, or between the two phases.
    """
    earthed = cmath.isfinite(z0) and abs(z0) < OPEN_PU / 10.0
    if fault == "line_to_ground":
        return abs(3.0 * voltage / (z1 + z2 + z0 + 3.0 * z_fault)) if earthed else 0.0
    if fault == "line_to_line":
        return abs(math.sqrt(3.0) * voltage / (z1 + z2 + z_fault))
    if not earthed:
        # Two phases to an earth nothing returns through: a fault between them.
        return abs(math.sqrt(3.0) * voltage / (z1 + z2 + 2.0 * z_fault))
    to_second, to_zero = z2 + z_fault, z0 + z_fault
    i1 = voltage / (z1 + z_fault + to_second * to_zero / (to_second + to_zero))
    i2 = -i1 * to_zero / (to_second + to_zero)
    i0 = -i1 * to_second / (to_second + to_zero)
    a = cmath.exp(2.0j * math.pi / 3.0)
    return max(abs(i0 + a * a * i1 + a * i2), abs(i0 + a * i1 + a * a * i2))


def _voltage(network: BuiltNetwork, number: int, method: str) -> float:
    """The voltage behind the fault, per unit of the bus's nominal one."""
    if method == "iec_max":
        return _C_MAX
    if method == "iec_min":
        low = float(network.net.bus.at[number, "vn_kv"]) < 1.0
        return _C_MIN_LOW_VOLTAGE if low else _C_MIN
    return float(network.net.res_bus.at[number, "vm_pu"])


def run(state: Any, options: dict[str, Any]) -> Answer:
    """The current of the asked fault at each bus, one bus at a time."""
    built = state.require_built()
    by_key = {bus.key: number for number, bus in built.buses.items()}
    keys = list(dict.fromkeys(options["buses"] or by_key))
    for key in keys:
        if key not in by_key:
            raise ElementValidationError(f"unknown bus key {key!r} in buses")
    method = str(options["method"])
    if method == "iec_min" and options["conductor_end_temperature_c"] is None:
        raise ElementValidationError(
            "the smallest current is worked out with warm conductors, and the case does not say "
            "how warm; conductor_end_temperature_c sets it"
        )
    if method != "iec_min":
        options = {**options, "conductor_end_temperature_c": None}
    sentence = (
        f"pandapower's sequence networks with {_METHODS[method]}, joined at the fault by "
        "symmetrical components."
    )
    network = _fault_network(built, options)
    notes = list(dict.fromkeys([*built.notes, *network.notes]))
    notes += [POWER_FLOW_FAULT] if method == "power_flow" else iec_60909_notes(network.document)
    if method == "power_flow":
        if not _prefault(built, network):
            return Answer(
                sentence,
                converged=False,
                status="the power flow before the fault did not converge",
                notes=notes,
            )
    elif built.loads:
        notes.append("IEC 60909 leaves the loads, the shunts and the charging of the lines out "
                     "of the positive and the negative sequence.")
    _zero_sequence_of_branches(network, options)
    notes.append("A machine has its source resistance in all three sequences.")
    with _phase_shifts() if method == "power_flow" else nullcontext():
        fed = fed_buses(network.document)
        impedances = _impedances(network, [by_key[key] for key in keys if by_key[key] in fed], options)
    z_fault = complex(options["r_fault_pu"], options["x_fault_pu"])
    rows: list[dict[str, Any]] = []
    for key in keys:
        number = by_key[key]
        current = None
        if number in impedances:
            base_ka = float(network.net.sn_mva) / (
                math.sqrt(3.0) * float(network.net.bus.at[number, "vn_kv"])
            )
            current = base_ka * _current_pu(
                str(options["fault_type"]),
                _voltage(network, number, method),
                *impedances[number],
                z_fault,
            )
        rows.append({"key": key, "ik_ka": current})
    if any(row["ik_ka"] is None for row in rows):
        notes.append(UNFED)
    return Answer(sentence, tables={"buses": rows}, notes=notes)


__all__ = ["run"]
