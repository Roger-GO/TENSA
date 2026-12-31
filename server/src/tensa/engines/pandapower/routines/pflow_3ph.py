"""Three-phase power flow with pandapower's sequence-frame solver."""

from __future__ import annotations

import cmath
import copy
import math
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.pandapower.network import BuiltNetwork, GeneratorRow, follow_the_case
from tensa.engines.routines import Answer
from tensa.engines.zero_sequence import OPEN_PU, has_reactance, open_sequences

METHOD = (
    "pandapower couples a Newton positive-sequence power flow to zero- and "
    "negative-sequence current-injection solutions, using wye loads and the given sequence data."
)


# A zero-sequence magnetising impedance this many percent of the leakage is an open circuit.
_OPEN_PERCENT = 1.0e10

# pandapower divides the short-circuit power of an external grid by this voltage factor.
_GRID_VOLTAGE_FACTOR = 1.1


def _finite(value: Any) -> float | None:
    """Read a result cell without turning an unsupplied element into a number."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


# How near the power of the units has to come to what it is meant to be, in MW.
_SETTLED_MW = 1.0e-6
_MOST_ROUNDS = 50

# The rounds between the three sequences. The error shrinks by the load over the short-circuit
# power in each, so a network whose loads are more than half of it takes many.
_SETTLED_PU = 1.0e-9
_MOST_SEQUENCE_ROUNDS = 300
_NOT_SETTLED = (
    "pandapower found no solution. It takes the loads as currents from one round to the next, "
    "which settles only where they are small beside the short-circuit power of the machines"
)

# Where a net keeps the admittances of the machines on the buses other than the reference,
# negative and zero sequence, in MVA at 1 pu.
_MACHINES = "tensa_machines"

# Where it keeps what the transformers have to earth at each bus, drawn in MVA at 1 pu.
_TRANSFORMER_EARTH = "tensa_transformer_earth"

# Where it keeps the way to earth of the machines on the reference buses, in the same unit.
_REFERENCE_EARTH = "tensa_reference_earth"

# Where it keeps the units that hold no voltage: the row of each in ``sgen``, that of the phase
# load that stands for it while the net is solved, and its two admittances.
_FREE_UNITS = "tensa_free_units"

# Where it keeps how the phase loads follow the voltage, by their rows: the shares of constant
# impedance, current and power of P and of Q.
_VOLTAGE_SHARES = "tensa_voltage_shares"
_PHASE_POWERS = tuple(f"{part}_{phase}_{unit}" for part, unit in (("p", "mw"), ("q", "mvar")) for phase in "abc")


def _held_buses(net: Any) -> list[int]:
    """The buses whose voltage a unit holds, without the reference."""
    reference = set(net.ext_grid.bus[net.ext_grid.in_service.astype(bool)])
    return [
        int(bus) for bus in dict.fromkeys(net.gen.bus[net.gen.in_service.astype(bool)])
        if bus not in reference
    ]


def _apply_load_shares(net: Any, built: BuiltNetwork, rows: Any) -> None:
    """Replace each listed load by its three wye phase loads.

    The loads on a bus whose voltage a unit holds are all replaced: ``solve_three_phase`` takes
    their power off the unit's, and reads it from the phase loads. So are those that follow the
    voltage, each phase that of its own.
    """
    import pandapower as pp

    if not isinstance(rows, list):
        raise ElementValidationError("load_shares must be a list of load rows")
    held = set(_held_buses(net))
    varying = {
        load.key: (load.zip.p, load.zip.q)
        for load in built.document.loads
        if load.zip is not None and any((*load.zip.p[:2], *load.zip.q[:2]))
    }
    net[_VOLTAGE_SHARES] = shares_at = {}
    listed = {row.get("key") for row in rows if isinstance(row, dict)}
    rows = rows + [
        {"key": key, "a": 1.0 / 3.0, "b": 1.0 / 3.0, "c": 1.0 / 3.0}
        for key, index in built.loads.items()
        if key not in listed and (key in varying or int(net.load.at[index, "bus"]) in held)
    ]
    seen: set[str] = set()
    for place, row in enumerate(rows, start=1):
        key = row.get("key") if isinstance(row, dict) else None
        if not isinstance(key, str) or key not in built.loads:
            raise ElementValidationError(f"load_shares row {place} names unknown load {key!r}")
        if key in seen:
            raise ElementValidationError(f"load_shares lists load {key!r} more than once")
        seen.add(key)
        try:
            shares = tuple(float(row[phase]) for phase in ("a", "b", "c"))
        except (KeyError, TypeError, ValueError):
            raise ElementValidationError(
                f"load_shares for {key!r} must give a number for each of a, b and c"
            ) from None
        if abs(sum(shares) - 1.0) > 1.0e-6:
            raise ElementValidationError(
                f"load_shares for {key!r} sum to {sum(shares):.12g}, not 1 within 1e-6"
            )
        index = built.loads[key]
        p_mw = float(net.load.at[index, "p_mw"])
        q_mvar = float(net.load.at[index, "q_mvar"])
        net.load.at[index, "p_mw"] = 0.0
        net.load.at[index, "q_mvar"] = 0.0
        made = pp.create_asymmetric_load(
            net,
            bus=int(net.load.at[index, "bus"]),
            p_a_mw=p_mw * shares[0],
            p_b_mw=p_mw * shares[1],
            p_c_mw=p_mw * shares[2],
            q_a_mvar=q_mvar * shares[0],
            q_b_mvar=q_mvar * shares[1],
            q_c_mvar=q_mvar * shares[2],
            scaling=float(net.load.at[index, "scaling"]),
            in_service=bool(net.load.at[index, "in_service"]),
            type="wye",
            name=key,
        )
        if key in varying:
            shares_at[int(made)] = varying[key]


def _machine_data(net: Any, built: BuiltNetwork, options: dict[str, Any]) -> list[str]:
    """Give every machine its negative and zero-sequence impedance; what to say of the others.

    A unit without a reactance (a converter, or a machine the case has no data of) feeds the
    positive sequence alone.
    """
    import pandapower as pp

    generators = {generator.key: generator for generator in built.document.generators}
    held = set(_held_buses(net))
    # What the negative and the zero sequence see at each reference bus, in MVA at 1 pu.
    grids = {
        int(bus): [_shunts_at(net, int(bus)), 0.0j]
        for bus in net.ext_grid.bus[net.ext_grid.in_service.astype(bool)]
    }
    net[_FREE_UNITS] = free = []
    machines: dict[int, tuple[complex, complex]] = {}
    for row in built.generators:
        if not row.in_service:
            continue
        generator = generators[row.key]
        reactance = float(generator.x_subtransient_pu or 0.0)
        mbase = float(generator.mbase_mva or built.base_mva)
        stands_free = row.table == "sgen" and row.bus not in grids and row.bus not in held
        if stands_free:
            phases = pp.create_asymmetric_load(net, bus=row.bus, name=f"{row.key} by phase")
        if not has_reactance(generator):
            if stands_free:
                free.append((row.index, int(phases), 0.0j, 0.0j))
            continue
        resistance = float(generator.r_source_pu or 0.0)
        negative = complex(resistance, reactance * float(options["machine_x2_x1"]))
        zero = complex(resistance, reactance * float(options["machine_x0_x1"]))
        if negative.imag <= 0.0 or zero.imag <= 0.0:
            raise ElementValidationError(
                "machine_x2_x1 and machine_x0_x1 must be above 0: the machines' "
                "sequence networks need an impedance"
            )
        if row.bus in grids:
            grids[row.bus][0] += mbase / negative
            grids[row.bus][1] += mbase / zero
        else:
            other = machines.get(row.bus, (0.0j, 0.0j))
            machines[row.bus] = (other[0] + mbase / negative, other[1] + mbase / zero)
            _earth_path(net, row, zero, mbase)
            if stands_free:
                free.append((row.index, int(phases), mbase / negative, mbase / zero))
    for index, bus in net.ext_grid["bus"].items():
        if int(bus) in grids:
            _grid_impedance(net, index, *grids[int(bus)])
    net[_MACHINES] = machines
    net[_REFERENCE_EARTH] = {bus: zero for bus, (_negative, zero) in grids.items()}
    return open_sequences(built.document)


def _shunts_at(net: Any, bus: int) -> complex:
    """The admittance of the shunts of a bus, in MVA at 1 pu."""
    here = net.shunt[(net.shunt["bus"] == bus) & net.shunt["in_service"].astype(bool)]
    size = here["step"] * (net.bus.at[bus, "vn_kv"] / here["vn_kv"]) ** 2
    return complex(float((here["p_mw"] * size).sum()), -float((here["q_mvar"] * size).sum()))


def _grid_impedance(net: Any, index: Any, negative: complex, zero: complex) -> None:
    """Put all that stands at a reference bus into the external grid's impedances.

    pandapower gives an external grid one impedance for the positive and the negative sequence;
    the positive-sequence voltage is held at the bus, so only the negative sequence sees it. It
    writes them over whatever else the bus has: the other machines there, and in the negative
    sequence the shunts.
    """
    least = net.sn_mva / complex(0.0, OPEN_PU)
    behind = net.sn_mva / (negative or least)
    earth = net.sn_mva / (zero or least)
    table = net.ext_grid
    # The sign is that of the reactance, which pandapower works out from this one's size.
    table.at[index, "s_sc_max_mva"] = math.copysign(
        _GRID_VOLTAGE_FACTOR * net.sn_mva / abs(behind), behind.imag
    )
    table.at[index, "rx_max"] = behind.real / behind.imag
    table.at[index, "x0x_max"] = earth.imag / behind.imag
    table.at[index, "r0x0_max"] = earth.real / earth.imag


@contextmanager
def _sequence_networks() -> Iterator[None]:
    """Put right five things of the networks pandapower solves in the block, and when it ends.

    It lets the negative sequence through the external grid and has no element that is in that
    sequence alone, so the machines go straight into its network. And it starts the zero and the
    negative sequence at 1 pu, as it does the positive: two of the phases then start at no
    voltage, and the first currents of the loads are endless. They start at nothing here. It also
    turns the zero sequence by the phase shift of a transformer, which makes its shift from the
    voltages between phases and so leaves that sequence as it is. The shunts that stand for what
    a transformer has to earth it has in the zero sequence too, where the transformer has none,
    and one at the bus of an external grid it puts in the place of the grid's own earth.

    Its loop ends when the power of the positive sequence is right, which with nearly equal
    phases it is while the other two sequences still move: an unbalance of 0.005 % was 3 to 7 %
    of itself short. It goes on here until no voltage of the three moves.
    """
    from pandapower.pf import runpp_3ph as solver
    from pandapower.pypower.idx_brch import SHIFT
    from pandapower.pypower.idx_bus import BS, GS, VM

    build = solver._pd2ppc_recycle

    def built(net: Any, sequence: int, recycle: Any = None) -> Any:
        whole, network = build(net, sequence, recycle=recycle)
        if sequence != 1:
            network["bus"][:, VM] = 0.0
        if sequence == 0:
            network["branch"][:, SHIFT] = 0.0
            # A transformer has no way to earth here but its windings; its charging and its
            # losses to earth are shunts of the net, which are in every sequence.
            place = net["_pd2ppc_lookups"]["bus"]
            # A shunt at the bus of an external grid takes the place of the grid's own earth.
            for bus, machine in net[_REFERENCE_EARTH].items():
                whole_earth = (machine + _shunts_at(net, bus)) / 3.0
                network["bus"][place[bus], [GS, BS]] = whole_earth.real, whole_earth.imag
            for bus, earth in net[_TRANSFORMER_EARTH].items():
                network["bus"][place[bus], GS] -= earth.real / 3.0
                network["bus"][place[bus], BS] += earth.imag / 3.0
        if sequence == 2:
            place = net["_pd2ppc_lookups"]["bus"]
            for bus, (negative, _zero) in net[_MACHINES].items():
                # The network is one phase's, which has a third of the power.
                network["bus"][place[bus], GS] += negative.real / 3.0
                network["bus"][place[bus], BS] += negative.imag / 3.0
        return whole, network

    current = solver.I1_from_V012
    before: list[Any] = [None]

    def watched(volts: Any, admittance: Any) -> Any:
        """The currents the loop takes its mismatch from: huge while the voltages move."""
        last, before[0] = before[0], np.array(volts)
        found = current(volts, admittance)
        if last is None or np.max(np.abs(before[0] - last)) > _SETTLED_PU:
            return np.full_like(found, 1.0e9)
        return found

    solver._pd2ppc_recycle = built
    solver.I1_from_V012 = watched
    try:
        yield
    finally:
        solver._pd2ppc_recycle = build
        solver.I1_from_V012 = current


def _earth_path(net: Any, row: GeneratorRow, leakage: complex, mbase_mva: float) -> None:
    """Let the zero sequence, and no other, through to earth beside a machine.

    A delta-star transformer with nothing on its delta side is what earths a network and
    nothing else: open to the positive and the negative sequence, and its leakage to earth in
    the zero sequence, which is the machine's ``leakage`` in per unit.
    """
    import pandapower as pp

    voltage = float(net.bus.at[row.bus, "vn_kv"])
    delta = pp.create_bus(net, vn_kv=voltage, name=f"{row.key} earth")
    impedance = 100.0 * abs(leakage)
    pp.create_transformer_from_parameters(
        net,
        hv_bus=delta,
        lv_bus=row.bus,
        sn_mva=mbase_mva,
        vn_hv_kv=voltage,
        vn_lv_kv=voltage,
        vk_percent=impedance,
        vkr_percent=0.0,
        pfe_kw=0.0,
        i0_percent=0.0,
        vector_group="Dyn",
        vk0_percent=impedance,
        vkr0_percent=100.0 * leakage.real,
        mag0_percent=_OPEN_PERCENT,
        mag0_rx=0.0,
        si0_hv_partial=0.5,
        name=f"{row.key} earth",
    )


def _sequence_data(net: Any, built: BuiltNetwork, options: dict[str, Any]) -> list[str]:
    """Add the zero-sequence line, transformer and machine data the solver reads."""
    for column, ratio_name in (
        ("r0_ohm_per_km", "line_r0_r1"),
        ("x0_ohm_per_km", "line_x0_x1"),
        ("c0_nf_per_km", "line_b0_b1"),
    ):
        positive = column.replace("0_", "_", 1)
        net.line[column] = net.line[positive].astype(float) * float(options[ratio_name])
    if not net.trafo.empty:
        ratio = float(options["transformer_x0_x1"])
        net.trafo["vector_group"] = str(options["transformer_connection"])
        net.trafo["vk0_percent"] = net.trafo["vk_percent"].astype(float) * ratio
        net.trafo["vkr0_percent"] = net.trafo["vkr_percent"].astype(float) * ratio
        # The case has no zero-sequence magnetising data, so there is no magnetising path. Very
        # large and not infinite, since pandapower works out the star's delta with it.
        net.trafo["mag0_percent"] = _OPEN_PERCENT
        net.trafo["mag0_rx"] = 0.0
        net.trafo["si0_hv_partial"] = 0.5
    return _machine_data(net, built, options)


def _unbalance(va: complex, vb: complex, vc: complex) -> float | None:
    """V2/V1 in percent from the phase voltages' symmetrical components."""
    rotation = cmath.exp(2.0j * math.pi / 3.0)
    v1 = (va + rotation * vb + rotation * rotation * vc) / 3.0
    v2 = (va + rotation * rotation * vb + rotation * vc) / 3.0
    if abs(v1) <= 1.0e-12:
        return None
    return 100.0 * abs(v2) / abs(v1)


def bus_rows(net: Any, built: BuiltNetwork) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for number, bus in built.buses.items():
        values = [_finite(net.res_bus_3ph.at[number, f"vm_{phase}_pu"]) for phase in "abc"]
        angles = [_finite(net.res_bus_3ph.at[number, f"va_{phase}_degree"]) for phase in "abc"]
        unbalance = None
        phasors = [
            cmath.rect(value, math.radians(angle))
            for value, angle in zip(values, angles, strict=True)
            if value is not None and angle is not None
        ]
        if len(phasors) == 3:
            unbalance = _unbalance(phasors[0], phasors[1], phasors[2])
        rows.append(
            {
                "key": bus.key,
                "va_pu": values[0],
                "vb_pu": values[1],
                "vc_pu": values[2],
                "unbalance_pct": unbalance,
            }
        )
    return rows


def branch_rows(net: Any, built: BuiltNetwork) -> tuple[list[dict[str, Any]], float | None]:
    """Read from-end phase flows and accumulate from plus to active losses."""
    rows: list[dict[str, Any]] = []
    losses = 0.0
    loss_seen = False
    for branch in built.branches:
        result = getattr(net, f"res_{branch.table}_3ph")
        from_end = "from" if branch.table == "line" else "hv"
        to_end = "to" if branch.table == "line" else "lv"
        row: dict[str, Any] = {"key": branch.key}
        for phase in "abc":
            if branch.in_service:
                # What the branch has to earth as shunts at its buses is part of it.
                here, there = (
                    float(net.res_bus_3ph.at[bus, f"vm_{phase}_pu"]) ** 2 / 3.0
                    for bus in (branch.from_bus, branch.to_bus)
                )
                p = _finite(
                    result.at[branch.index, f"p_{phase}_{from_end}_mw"] + branch.loss_mw[0] * here
                )
                q = _finite(
                    result.at[branch.index, f"q_{phase}_{from_end}_mvar"]
                    - branch.charging_mvar[0] * here
                )
                p_to = _finite(
                    result.at[branch.index, f"p_{phase}_{to_end}_mw"] + branch.loss_mw[1] * there
                )
            else:
                p, q, p_to = 0.0, 0.0, 0.0
            row[f"p{phase}_mw"] = p
            row[f"q{phase}_mvar"] = q
            if p is not None and p_to is not None:
                losses += p + p_to
                loss_seen = True
        rows.append(row)
    return rows, losses if loss_seen else None


def three_phase_network(built: BuiltNetwork, options: dict[str, Any]) -> tuple[Any, list[str]]:
    """A net of its own with the loads by phase and the sequence data, and what to say of it."""
    net = copy.deepcopy(built.net)
    follow_the_case(built, net, constant_power=True)
    notes = list(built.notes)
    _apply_load_shares(net, built, options["load_shares"])
    said = _sequence_data(net, built, options)
    earth: dict[int, complex] = {}
    net[_TRANSFORMER_EARTH] = earth
    for row in built.branches:
        if row.table != "line" and row.shunts and row.in_service:
            for bus, loss, charging in zip(
                (row.from_bus, row.to_bus), row.loss_mw, row.charging_mvar, strict=True
            ):
                earth[bus] = earth.get(bus, 0.0j) + complex(loss, -charging)
    notes.append(
        "Zero- and negative-sequence machine resistances equal the source resistance, and a shunt is "
        "from each phase to earth."
    )
    notes += said
    return net, notes


def _drawn(net: Any, bus: int) -> float:
    """What the phase loads of a solved bus draw in the positive sequence, in MW, less what its
    machines give up in the other two: a machine puts out its whole power."""
    turn = cmath.exp(2.0j * math.pi / 3.0)
    loads = net.asymmetric_load
    here = loads[(loads["bus"] == bus) & loads["in_service"].astype(bool)]
    zero, positive, negative, current = 0.0j, 0.0j, 0.0j, 0.0j
    for phase, factor in (("a", 1.0), ("b", turn), ("c", turn * turn)):
        at = cmath.rect(
            float(net.res_bus_3ph.at[bus, f"vm_{phase}_pu"]),
            math.radians(float(net.res_bus_3ph.at[bus, f"va_{phase}_degree"])),
        )
        if not cmath.isfinite(at) or not at:
            return 0.0
        power = complex(
            float((here[f"p_{phase}_mw"] * here["scaling"]).sum()),
            float((here[f"q_{phase}_mvar"] * here["scaling"]).sum()),
        )
        zero += at / 3.0
        positive += factor * at / 3.0
        negative += factor * factor * at / 3.0
        current += factor * (power / at).conjugate() / 3.0
    behind, earth = net[_MACHINES].get(bus, (0.0j, 0.0j))
    given_up = behind.real * abs(negative) ** 2 + earth.real * abs(zero) ** 2
    return float(3.0 * (positive * current.conjugate()).real - given_up)


def solve_three_phase(net: Any, options: dict[str, Any]) -> str | None:
    """Solve the net where it stands; why there is no solution, or None with one.

    On a bus whose voltage a unit holds, pandapower's positive sequence leaves out the phase
    loads and counts a balanced load three times. So all loads there are phase loads, and what
    they draw is taken off the power of the unit until the two agree. A phase load that follows
    the voltage gets what it draws at that of its phase in the same rounds, and a unit that holds
    no voltage the powers its phases have with a current of the positive sequence alone.
    """
    free = [unit for unit, *_rest in net[_FREE_UNITS]]
    output = net.sgen.loc[free, ["p_mw", "q_mvar"]].astype(float).copy()
    at_one_pu = net.asymmetric_load[list(_PHASE_POWERS)].astype(float).copy()
    given = net.gen["p_mw"].astype(float).copy()
    first = {
        bus: next(iter(net.gen.index[(net.gen["bus"] == bus) & net.gen["in_service"].astype(bool)]))
        for bus in _held_buses(net)
    }
    loads = net.asymmetric_load
    on = loads["scaling"] * loads["in_service"].astype(bool)
    total = (loads["p_a_mw"] + loads["p_b_mw"] + loads["p_c_mw"]) * on
    drawn = {bus: float(total[loads["bus"] == bus].sum()) for bus in first}
    try:
        for unit, phases, *_rest in net[_FREE_UNITS]:
            whole = float(net.sgen.at[unit, "scaling"])
            for column, power in zip(("p_mw", "q_mvar"), output.loc[unit], strict=True):
                part, size = column.split("_")
                for phase in "abc":
                    net.asymmetric_load.at[phases, f"{part}_{phase}_{size}"] = -power * whole / 3.0
        net.sgen.loc[free, ["p_mw", "q_mvar"]] = 0.0
        for _ in range(_MOST_ROUNDS):
            for bus, unit in first.items():
                net.gen.at[unit, "p_mw"] = float(given[unit]) - drawn[bus]
            failure = _solve_once(net, options)
            if failure is not None:
                return failure
            moved = max(_follow_the_voltage(net, at_one_pu), _feed_one_sequence(net, output))
            now = {bus: _drawn(net, bus) for bus in first}
            if moved < _SETTLED_MW and all(abs(now[bus] - drawn[bus]) < _SETTLED_MW for bus in first):
                return None
            drawn = now
    finally:
        net.gen["p_mw"] = given
        net.asymmetric_load[list(_PHASE_POWERS)] = at_one_pu
        net.sgen.loc[free, ["p_mw", "q_mvar"]] = output
    return "the power of the units and of the loads beside them did not settle"


def _follow_the_voltage(net: Any, at_one_pu: Any) -> float:
    """Give each phase load that follows the voltage its power at that of its phase in the
    solution; the largest change, in MW or MVAr."""
    largest = 0.0
    for index, (active, reactive) in net[_VOLTAGE_SHARES].items():
        bus = net.asymmetric_load.at[index, "bus"]
        for phase in "abc":
            volts = float(net.res_bus_3ph.at[bus, f"vm_{phase}_pu"])
            if not math.isfinite(volts):
                continue
            for column, (z, i, p) in ((f"p_{phase}_mw", active), (f"q_{phase}_mvar", reactive)):
                power = float(at_one_pu.at[index, column]) * (z * volts**2 + i * volts + p)
                largest = max(largest, abs(power - float(net.asymmetric_load.at[index, column])))
                net.asymmetric_load.at[index, column] = power
    return largest


def _feed_one_sequence(net: Any, output: Any) -> float:
    """Give the phases of each unit that holds no voltage their powers at the solved voltages;
    the largest change, in MW or MVAr.

    The unit feeds a current of the positive sequence, and its admittances take what the other
    two drive through them. The three together give its whole power.
    """
    turn = cmath.exp(2.0j * math.pi / 3.0)
    largest = 0.0
    for unit, row, negative_path, zero_path in net[_FREE_UNITS]:
        bus = net.asymmetric_load.at[row, "bus"]
        volts = [
            cmath.rect(
                float(net.res_bus_3ph.at[bus, f"vm_{phase}_pu"]),
                math.radians(float(net.res_bus_3ph.at[bus, f"va_{phase}_degree"])),
            )
            for phase in "abc"
        ]
        zero = sum(volts) / 3.0
        positive = (volts[0] + turn * volts[1] + turn * turn * volts[2]) / 3.0
        negative = (volts[0] + turn * turn * volts[1] + turn * volts[2]) / 3.0
        if not cmath.isfinite(positive) or not positive:
            continue
        power = complex(*output.loc[unit]) * float(net.sgen.at[unit, "scaling"])
        power += negative_path.conjugate() * abs(negative) ** 2
        power += zero_path.conjugate() * abs(zero) ** 2
        current = (power / (3.0 * positive)).conjugate()
        for phase, volt, factor in zip("abc", volts, (1.0, turn * turn, turn), strict=True):
            fed = volt * (factor * current).conjugate()
            for column, value in ((f"p_{phase}_mw", -fed.real), (f"q_{phase}_mvar", -fed.imag)):
                largest = max(largest, abs(value - float(net.asymmetric_load.at[row, column])))
                net.asymmetric_load.at[row, column] = value
    return largest


def _solve_once(net: Any, options: dict[str, Any]) -> str | None:
    from pandapower.pf.runpp_3ph import runpp_3ph
    from pandapower.powerflow import LoadflowNotConverged

    try:
        with _sequence_networks():
            runpp_3ph(
                net,
                calculate_voltage_angles=True,
                # The solver compares this with a mismatch in pu; its outer loop ends at 3e-8.
                tolerance_mva=1.0e-9,
                # With no magnetising branch in the case's transformers, T and pi are the same.
                trafo_model="t",
                numba=False,
                max_iteration=_MOST_SEQUENCE_ROUNDS,
            )
    except NotImplementedError:
        raise ElementValidationError(
            f"pandapower's three-phase power flow has no {options['transformer_connection']} "
            "transformers; use YNyn or Dyn, or another engine"
        ) from None
    except LoadflowNotConverged:
        return _NOT_SETTLED
    # The outer loop goes on while a mismatch is above the tolerance, which one that is not a
    # number never is: a run that diverged ends there and is called solved.
    from pandapower.topology import unsupplied_buses

    fed = net.bus.index[net.bus["in_service"].astype(bool)].difference(list(unsupplied_buses(net)))
    volts = net.res_bus_3ph.loc[fed, ["vm_a_pu", "vm_b_pu", "vm_c_pu"]].to_numpy(dtype=float)
    if not np.all(np.isfinite(volts)):
        return _NOT_SETTLED
    return None


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Solve the loaded case per phase on a deep copy of its pandapower net."""
    built = state.require_built()
    net, notes = three_phase_network(built, options)
    failure = solve_three_phase(net, options)
    if failure is not None:
        return Answer(METHOD, converged=False, status=failure, notes=notes)

    buses = bus_rows(net, built)
    branches, loss_mw = branch_rows(net, built)
    unbalances = [row["unbalance_pct"] for row in buses if row["unbalance_pct"] is not None]
    return Answer(
        method=METHOD,
        summary={
            "max_unbalance_pct": max(unbalances) if unbalances else None,
            "loss_mw": loss_mw,
        },
        tables={"buses": buses, "branches": branches},
        notes=notes,
    )
