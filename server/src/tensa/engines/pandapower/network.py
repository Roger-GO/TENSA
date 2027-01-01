"""Translate a neutral case document into a pandapower network.

Element indices in pandapower are the bus numbers and row positions of the case
document. The row tables kept here are the bridge back to TENSA keys, including
across pandapower's internal bus and branch reordering.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import (
    BusRecord,
    CaseDocument,
    GeneratorRecord,
    LineRecord,
    LoadRecord,
    TransformerRecord,
    system_base,
)
from tensa.engines.doc_raw import on_system_base
from tensa.engines.language.holding import holding
from tensa.engines.to_earth import alike, branch_to_earth, line_scale
from tensa.engines.zero_sequence import case_power_factor, has_reactance, without_power_factor

# An unrated branch must not acquire a thermal constraint in an OPF.
_UNRATED_CURRENT_KA = 1.0e9


@dataclass
class BranchRow:
    """One document branch and its pandapower result table."""

    key: str
    from_bus: int
    to_bus: int
    table: str
    index: int
    rate_a_mva: float | None
    in_service: bool
    # What the branch has to earth and pandapower's branch has no place for: the charging of one
    # built as a pandapower transformer, which has none of its own, and what a branch has at one
    # end more than at the other. MVAr supplied and MW drawn at 1 pu, at the first and at the
    # second bus, where a shunt stands for them.
    charging_mvar: tuple[float, float] = (0.0, 0.0)
    loss_mw: tuple[float, float] = (0.0, 0.0)
    # The rows of those shunts, at the first and at the second bus; none where there is nothing.
    shunts: tuple[int, ...] = ()


@dataclass
class GeneratorRow:
    """One document generator and its pandapower element."""

    key: str
    bus: int
    table: str
    index: int
    p_mw: float
    q_mvar: float
    is_ref: bool
    in_service: bool
    #: Whether it holds a voltage; any other gives the power it is set to.
    holds: bool = True
    #: Whether it meets the balance of a reference bus; any other gives its active power.
    balances: bool = False


@dataclass
class BuiltNetwork:
    """A pandapower net and the document rows behind each of its elements."""

    net: Any
    document: CaseDocument
    buses: dict[int, BusRecord]
    branches: list[BranchRow] = field(default_factory=list)
    generators: list[GeneratorRow] = field(default_factory=list)
    loads: dict[str, int] = field(default_factory=dict)
    shunts: dict[str, int] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    # The voltage each bus with a unit that controls it is held at.
    # The unit and the shunt that stand at a bus for its voltage dependence alone, by index.
    pairs: dict[int, tuple[int, int]] = field(default_factory=dict)

    @property
    def base_mva(self) -> float:
        """The system base."""
        return system_base(self.document)

    def branch_at(self, table: str, index: int) -> BranchRow:
        """The branch row occupying one pandapower result-table row."""
        return next(row for row in self.branches if row.table == table and row.index == index)


def _value(value: float | None, default: float = 0.0) -> float:
    return default if value is None else float(value)


def _some(keys: list[str]) -> str:
    return ", ".join(keys[:3]) + (f" and {len(keys) - 3} more" if len(keys) > 3 else "")


def _splits(load: LoadRecord) -> tuple[float, float, float, float]:
    """The constant impedance and constant current parts of the active and the reactive power."""
    if load.zip is None:
        return (0.0, 0.0, 0.0, 0.0)
    return (load.zip.p[0], load.zip.p[1], load.zip.q[0], load.zip.q[1])


def _dependence(whole: float, size: float, impedance: float, current: float) -> tuple[float, ...]:
    """The percentages of ``whole`` that follow the voltage squared and the voltage, and the
    power to move into the pair of :func:`_share_dependence` where none describe the bus."""
    moved = 0.0
    constant = whole - impedance - current
    if abs(whole) <= 1.0e-6 * size or constant / whole < -1.0e-12:
        moved = whole - math.copysign(size, constant)
        whole, impedance = whole - moved, impedance - moved
    of_current = 100.0 * current / whole
    of_impedance = min(100.0 * impedance / whole, 100.0 - of_current)
    while of_impedance + of_current > 100.0:  # by the last digit, which pandapower refuses
        of_impedance = math.nextafter(of_impedance, -math.inf)
    return of_impedance, of_current, moved


def _pair_at(built: BuiltNetwork, net: Any, bus: int, moved: tuple[float, float]) -> None:
    """The pair of a bus, made when it is first needed: a unit and a shunt of the same power."""
    import pandapower as pp

    name = f"{built.buses[bus].key} voltage dependence"
    if bus not in built.pairs:
        if not any(moved):
            return
        built.pairs[bus] = (_next(net, "sgen"), _next(net, "shunt"))
    unit, shunt = built.pairs[bus]
    if unit not in net.sgen.index:
        pp.create_sgen(net, bus, p_mw=0.0, q_mvar=0.0, name=name, index=unit)
        net.sgen.at[unit, "controllable"] = False
        pp.create_shunt(net, bus, q_mvar=0.0, vn_kv=built.buses[bus].vn_kv, name=name, index=shunt)
    net.sgen.loc[unit, ["p_mw", "q_mvar"]] = moved
    net.shunt.loc[shunt, ["p_mw", "q_mvar"]] = moved


def _next(net: Any, table: str) -> int:
    return int(net[table].index.max()) + 1 if len(net[table]) else 0


def _share_dependence(built: BuiltNetwork, net: Any) -> None:
    """Give the loads of each bus the voltage dependence that makes their sum the case's.

    pandapower keeps one constant impedance and one constant current part for a bus, the plain
    mean of those of its loads, and applies it to all the power taken there, less that of the
    units that hold no voltage. So every load of the bus gets the parts of the sum: the parts
    of each load weighted by its power, over the power the bus takes.

    pandapower refuses parts that are more than the whole, which they are where a unit gives
    more than the loads take whatever the voltage. A unit and a shunt of the same power are put
    at such a bus. The two cancel at 1 pu and leave a sum that has parts it accepts, which
    describe the bus exactly at every voltage.
    """
    following = {load.bus for load in built.document.loads if any(_splits(load))}
    if not following:
        return
    # Of the active and the reactive power of a bus: what it takes, how large the powers are,
    # and what of it follows the voltage squared and the voltage.
    taken = {bus: [0.0, 0.0] for bus in following}
    size = {bus: [0.0, 0.0] for bus in following}
    parts = {bus: [0.0, 0.0, 0.0, 0.0] for bus in following}
    at_bus: dict[int, list[int]] = {}
    # A study can add loads of its own, which are constant power.
    splits = {built.loads[load.key]: _splits(load) for load in built.document.loads}
    there = net.load[net.load["bus"].isin(following) & net.load["in_service"].astype(bool)]
    for index, row in there.to_dict("index").items():
        bus = int(row["bus"])
        powers = [float(row[name]) * float(row["scaling"]) for name in ("p_mw", "q_mvar")]
        at_bus.setdefault(bus, []).append(index)
        for place, power in enumerate(powers):
            taken[bus][place] += power
            size[bus][place] += abs(power)
        for place, part in enumerate(splits.get(index, ())):
            parts[bus][place] += part * powers[place // 2]
    for unit in built.generators:
        if unit.table == "sgen" and unit.bus in following and net.sgen.at[unit.index, "in_service"]:
            scaling = float(net.sgen.at[unit.index, "scaling"])
            for place, name in enumerate(("p_mw", "q_mvar")):
                taken[unit.bus][place] -= float(net.sgen.at[unit.index, name]) * scaling
    columns = [f"const_{part}_{power}_percent" for power in "pq" for part in "zi"]
    for bus, rows in at_bus.items():
        shares: list[float] = []
        moved = [0.0, 0.0]
        for place in (0, 1):
            impedance, current = parts[bus][2 * place : 2 * place + 2]
            if not (impedance or current):
                shares += [0.0, 0.0]
                continue
            *share, moved[place] = _dependence(
                taken[bus][place], size[bus][place], impedance, current
            )
            shares += share
        net.load.loc[rows, columns] = [shares] * len(rows)
        _pair_at(built, net, bus, (moved[0], moved[1]))


def follow_the_case(built: BuiltNetwork, net: Any, *, dc: bool = False, constant_power: bool = False) -> None:
    """Bring what the network holds in more than one place up to date, before it is solved.

    A study changes the power of loads and units, takes branches out, and asks for the DC
    equations. The shunts that belong to a branch go with it, and a DC power flow, which has no
    losses, leaves out what a branch loses to earth. The voltage dependence of a bus follows
    the powers there (see :func:`_share_dependence`); a DC power flow, and a study that takes
    every load at ``constant_power``, have none.
    """
    for row in built.branches:
        if row.shunts:
            net.shunt.loc[list(row.shunts), "in_service"] = bool(
                net[row.table].at[row.index, "in_service"]
            )
            net.shunt.loc[list(row.shunts), "p_mw"] = [0.0, 0.0] if dc else list(row.loss_mw)
    if not (dc or constant_power):
        _share_dependence(built, net)
        return
    for unit, shunt in built.pairs.values():
        if unit in net.sgen.index:
            net.sgen.loc[unit, ["p_mw", "q_mvar"]] = 0.0
            net.shunt.loc[shunt, ["p_mw", "q_mvar"]] = 0.0


def _machine_parameters(
    generator: GeneratorRecord,
    bus: BusRecord,
    rated_power_factor: float | None,
    base_mva: float,
    *,
    short_circuit: bool,
    corrected: bool,
) -> dict[str, float]:
    """Short-circuit parameters on pandapower's machine and ohmic bases.

    pandapower keeps one correction of IEC 60909 for a bus, the one of its last machine.
    For a short circuit each machine's own is put into its impedance instead, all but the
    voltage factor, and pandapower is told a power factor of 1, for which its correction is
    that factor alone. A factor the case gives a machine comes before the one of the request.
    Without ``corrected`` every machine keeps its impedance.
    """
    reactance = generator.x_subtransient_pu
    if reactance is None:
        return {}
    factor = generator.rated_power_factor if corrected else 1.0
    if factor is None:
        factor = rated_power_factor if rated_power_factor is not None else case_power_factor(generator)
    mbase = generator.mbase_mva or base_mva
    voltage = bus.vn_kv or 0.0
    resistance = _value(generator.r_source_pu)
    parameters = {
        "sn_mva": mbase,
        "xdss_pu": float(reactance),
        "rdss_ohm": resistance * voltage * voltage / mbase,
        "vn_kv": voltage,
    }
    if short_circuit and factor is not None:
        own = 1.0 / (1.0 + float(reactance) * math.sqrt(max(1.0 - factor * factor, 0.0)))
        parameters["xdss_pu"] *= own
        parameters["rdss_ohm"] *= own
        parameters["cos_phi"] = 1.0
    elif factor is not None:
        # A short-circuit build has already refused every machine without one.
        # Other analyses do not use the rated power factor.
        parameters["cos_phi"] = factor
    return parameters


def _add_generator(
    built: BuiltNetwork,
    generator: GeneratorRecord,
    *,
    first_ref: bool,
    volts: float | None,
    balances: bool,
    short_circuit: bool,
    rated_power_factor: float | None,
    corrected: bool,
) -> None:
    """Create one static generator, or one IEC machine in a short-circuit net.

    ``volts`` is the voltage the unit holds, ``None`` for one that gives its reactive power."""
    import pandapower as pp

    net = built.net
    bus = built.buses[generator.bus]
    bus_type = bus.type
    is_ref = bus_type == "ref"
    p_mw = _value(generator.p_mw)
    q_mvar = _value(generator.q_mvar)
    # The unit that meets the balance of a reference bus, and every other that holds a voltage.
    holds = generator.in_service and bus.in_service and volts is not None and (first_ref or not is_ref)
    vm_pu = volts if volts is not None else 1.0
    if holds and not short_circuit and generator.regulated_bus not in (None, generator.bus):
        built.notes.append(
            f"Generator {generator.key} controls the voltage of bus {generator.regulated_bus} in "
            f"the case. In pandapower a unit holds the voltage of its own bus, so {bus.key} is "
            f"held at {vm_pu:g} pu."
        )
    machine = _machine_parameters(
        generator, bus, rated_power_factor, built.base_mva,
        short_circuit=short_circuit, corrected=corrected,
    )
    common: dict[str, Any] = {
        "bus": generator.bus,
        "p_mw": p_mw,
        "in_service": generator.in_service,
        "name": generator.key,
    }
    limits: dict[str, Any] = {}
    if generator.q_min_mvar is not None:
        limits["min_q_mvar"] = generator.q_min_mvar
    if generator.q_max_mvar is not None:
        limits["max_q_mvar"] = generator.q_max_mvar
    if generator.op is not None:
        if generator.op.p_min_mw is not None:
            limits["min_p_mw"] = generator.op.p_min_mw
        if generator.op.p_max_mw is not None:
            limits["max_p_mw"] = generator.op.p_max_mw

    if short_circuit:
        # An ext_grid is an external network equivalent, not a synchronous machine, and an
        # sgen a current source with data no case holds. A machine feeds a fault through its
        # subtransient impedance whether or not it holds a voltage, so each one is a gen.
        index = pp.create_gen(net, vm_pu=vm_pu, slack=is_ref and first_ref, **common, **machine)
        table = "gen"
    elif is_ref and first_ref:
        index = pp.create_ext_grid(
            net,
            vm_pu=vm_pu,
            va_degree=_value(
                bus.angle_deg if generator.angle_set_deg is None else generator.angle_set_deg
            ),
            # Only an OPF reads it: without, the voltage stays at its set-point there and
            # the bus's limits are ignored.
            controllable=True,
            **common,
            **limits,
        )
        table = "ext_grid"
    elif bus_type == "pv" and volts is not None:
        index = pp.create_gen(net, vm_pu=vm_pu, **common, **limits, **machine)
        table = "gen"
    else:
        # Further machines on a reference bus hold their scheduled power. The
        # ext_grid's residual is shared back over all reference keys later.
        index = pp.create_sgen(net, q_mvar=q_mvar, **common, **limits, **machine)
        table = "sgen"
        if table == "sgen" and generator.op is not None:
            net.sgen.at[index, "controllable"] = True
    row = GeneratorRow(
        key=generator.key,
        bus=generator.bus,
        table=table,
        index=int(index),
        p_mw=p_mw,
        q_mvar=q_mvar,
        is_ref=is_ref,
        in_service=generator.in_service,
        holds=volts is not None,
        balances=balances,
    )
    built.generators.append(row)


def _transformer_parameters(
    built: BuiltNetwork,
    *,
    key: str,
    from_bus: int,
    to_bus: int,
    r_pu: float,
    x_pu: float,
    rate_mva: float,
    vn_from_kv: float,
    vn_to_kv: float,
    tap: float,
    shift_deg: float,
    in_service: bool,
    rating: float | None,
) -> int:
    """Build the exact pi branch used by the MATPOWER cross-check.

    The document's from winding is pandapower's hv winding even when its base
    voltage is lower. Its rated voltage carries the off-nominal ratio, which
    puts the tap on the from side and preserves the from/to flow convention.
    """
    import pandapower as pp

    impedance = math.hypot(r_pu, x_pu)
    return int(
        pp.create_transformer_from_parameters(
            built.net,
            hv_bus=from_bus,
            lv_bus=to_bus,
            sn_mva=rate_mva,
            vn_hv_kv=vn_from_kv * tap,
            vn_lv_kv=vn_to_kv,
            vk_percent=math.copysign(impedance * 100.0, x_pu),
            vkr_percent=r_pu * 100.0,
            pfe_kw=0.0,
            i0_percent=0.0,
            shift_degree=shift_deg,
            trafo_model="pi",
            in_service=in_service,
            name=key,
            # Of sn_mva, which is the base of the impedance and not the rating.
            max_loading_percent=math.nan if rating is None else 100.0 * rating / rate_mva,
        )
    )


def branch_places(built: BuiltNetwork, net: Any, arrays: Any) -> dict[str, int]:
    """The row of each branch in the arrays pandapower solves, which leave out what is off."""
    on = np.asarray(arrays["internal"]["branch_is"], dtype=bool)
    places = np.cumsum(on) - 1
    answer = {}
    for table in ("line", "trafo"):
        if not len(net[table]):
            continue
        start = net._pd2ppc_lookups["branch"][table][0]  # noqa: SLF001 - the only record of the order
        row_of = {int(index): start + i for i, index in enumerate(net[table].index)}
        for branch in built.branches:
            if branch.table == table and on[row_of[branch.index]]:
                answer[branch.key] = int(places[row_of[branch.index]])
    return answer


def _add_earth(built: BuiltNetwork, row: BranchRow, at_from: complex, at_to: complex) -> None:
    """Put what a branch has to earth at its two buses, and on its row for the flows."""
    import pandapower as pp

    if not (at_from or at_to):
        return
    row.charging_mvar = (at_from.imag, at_to.imag)
    row.loss_mw = (at_from.real, at_to.real)
    row.shunts = tuple(
        int(
            pp.create_shunt(
                built.net,
                number,
                p_mw=earth.real,
                q_mvar=-earth.imag,
                vn_kv=built.buses[number].vn_kv,
                in_service=row.in_service,
                name=f"{row.key} charging",
            )
        )
        for number, earth in ((row.from_bus, at_from), (row.to_bus, at_to))
    )


def leaves_with(built: BuiltNetwork, row: BranchRow | GeneratorRow) -> bool:
    """Whether the network changes when an element is taken out of service.

    It does not when the element is off already. Nor does it when it is one of several units
    of a reference bus: the ``ext_grid`` that stands for the first of them holds the voltage and
    meets the balance for whichever are left.
    """
    if not row.in_service:
        return False
    if not isinstance(row, GeneratorRow) or not row.is_ref:
        return True
    return not any(
        other.in_service and other.bus == row.bus and other is not row
        for other in built.generators
    )


def _share_correction(built: BuiltNetwork) -> None:
    """Make pandapower correct each machine of a bus by its own IEC 60909 factor.

    It keeps one factor K_G for each bus, the last machine's, and divides the admittance of
    them all by it, which is 12 % off for two equal machines of 0.1 and 0.4 pu. K_G is
    proportional to 1 / (1 + x sin(phi)) on one bus, so the other machines' ratings are
    scaled by the ratio of the factors, which gives the sum the standard asks for.
    """
    gens = built.net.gen
    if gens.empty:
        return
    running = gens[gens["in_service"].astype(bool)]
    # 1 + x sin(phi) of each machine, by its own rated power factor.
    divisor = 1.0 + running["xdss_pu"] * (1.0 - running["cos_phi"] ** 2) ** 0.5
    for _bus, machines in divisor.groupby(running["bus"]):
        if len(machines) < 2:
            continue
        for index, value in machines.items():
            scale = float(value) / float(machines.iloc[-1])
            gens.at[index, "sn_mva"] *= scale
            gens.at[index, "rdss_ohm"] /= scale


def build_network(
    document: CaseDocument,
    *,
    short_circuit: bool = False,
    rated_power_factor: float | None = None,
    corrected: bool = True,
) -> BuiltNetwork:
    """Build a pandapower net from ``document``.

    A bus without a base voltage gets 1 kV, which is what a file written for the other
    engines says too: per unit nothing depends on it. The short-circuit form refuses it,
    because its currents are in kA. In that form, generators without a subtransient
    reactance are omitted and named rather than being assigned an invented impedance.
    ``corrected`` puts the correction of IEC 60909 into the impedances of the machines.
    """
    import pandapower as pp

    base_mva = system_base(document)
    frequency = document.freq_hz or 60.0
    net = pp.create_empty_network(sn_mva=base_mva, f_hz=frequency)
    given = {bus.number: bus for bus in document.buses}
    unknown = [bus.key for bus in document.buses if not bus.vn_kv or bus.vn_kv < 0.0]
    if unknown and short_circuit:
        raise ElementValidationError(
            "a fault current in kA needs the base voltage of every bus, and the case gives "
            f"none at {_some(unknown)}"
        )
    without = set(unknown)
    buses = {
        number: bus.model_copy(update={"vn_kv": 1.0}) if bus.key in without else bus
        for number, bus in given.items()
    }
    built = BuiltNetwork(net=net, document=document, buses=buses)
    if unknown:
        built.notes.append(
            f"The case gives no base voltage at {_some(unknown)}; pandapower needs one and got "
            "1 kV. Nothing per unit or in MW depends on it."
        )
    if short_circuit:
        if rated_power_factor is not None and not 0.0 < rated_power_factor <= 1.0:
            raise ElementValidationError("rated_power_factor must be greater than 0 and at most 1")
        missing = without_power_factor(document) if corrected and rated_power_factor is None else []
        if missing:
            shown = ", ".join(missing[:5])
            remainder = len(missing) - 5
            if remainder > 0:
                shown += f" and {remainder} more"
            raise ElementValidationError(
                "the rated power factor is unknown for machines "
                f"{shown}; rated_power_factor sets it for every machine without one"
            )
        uncertain = [
            unit.key for unit in document.generators if has_reactance(unit) and unit.rated_power_factor is None
        ]
        if corrected and uncertain:
            taken = (
                "the request's rated_power_factor"
                if rated_power_factor is not None
                else "the largest active power over the rated power (p_max_mw / mbase_mva)"
            )
            built.notes.append(
                f"The IEC impedance correction takes {taken} as the rated power factor of {_some(uncertain)}."
            )
    # The reference buses first: the backward and forward sweep takes the first bus of the
    # network for the one it starts from.
    for bus in sorted(buses.values(), key=lambda bus: bus.type != "ref"):
        pp.create_bus(
            net,
            vn_kv=bus.vn_kv,
            index=bus.number,
            name=bus.name or bus.key,
            in_service=bus.in_service and bus.type != "isolated",
        )
    # Whole columns: with a limit on one bus pandapower gives every bus without one 0 or 2 pu.
    for column, limit in (("min_vm_pu", "v_min_pu"), ("max_vm_pu", "v_max_pu")):
        values = [getattr(buses[number], limit) for number in net.bus.index]
        net.bus[column] = [math.nan if value is None else value for value in values]

    def runs(branch: LineRecord | TransformerRecord) -> bool:
        # pandapower would keep a line to a dead bus on its other bus, open at the far end.
        ends = (buses[branch.from_bus], buses[branch.to_bus])
        return branch.in_service and all(
            bus.in_service and bus.type != "isolated" for bus in ends
        )

    for line in document.lines:
        from_vn = buses[line.from_bus].vn_kv or 0.0
        to_vn = buses[line.to_bus].vn_kv or 0.0
        r_pu = _value(line.r_pu)
        x_pu = _value(line.x_pu)
        at_from, at_to = branch_to_earth(line, line_scale(line, given[line.from_bus].vn_kv, base_mva), base_mva)
        rating = line.rate_a_mva if line.rate_a_mva else None
        if from_vn == to_vn:
            z_base = from_vn * from_vn / base_mva
            # What both ends have alike is the line's own in pandapower, half at each end.
            common = complex(alike(at_from.real, at_to.real), alike(at_from.imag, at_to.imag))
            at_from, at_to = at_from - common, at_to - common
            siemens = 2.0 * common / base_mva / z_base
            max_i_ka = (
                rating / (math.sqrt(3.0) * from_vn)
                if rating is not None
                else _UNRATED_CURRENT_KA
            )
            index = int(
                pp.create_line_from_parameters(
                    net,
                    from_bus=line.from_bus,
                    to_bus=line.to_bus,
                    length_km=1.0,
                    r_ohm_per_km=r_pu * z_base,
                    x_ohm_per_km=x_pu * z_base,
                    c_nf_per_km=siemens.imag / (2.0 * math.pi * frequency) * 1.0e9,
                    g_us_per_km=siemens.real * 1.0e6,
                    max_i_ka=max_i_ka,
                    in_service=runs(line),
                    name=line.key,
                    max_loading_percent=100.0 if rating is not None else math.nan,
                )
            )
            table = "line"
        else:
            index = _transformer_parameters(
                built,
                key=line.key,
                from_bus=line.from_bus,
                to_bus=line.to_bus,
                r_pu=r_pu,
                x_pu=x_pu,
                rate_mva=base_mva,
                vn_from_kv=from_vn,
                vn_to_kv=to_vn,
                tap=1.0,
                shift_deg=0.0,
                in_service=runs(line),
                rating=rating,
            )
            table = "trafo"
            built.notes.append(
                f"Line {line.key} joins different base voltages and is modelled "
                "as a pi impedance branch, not as a line."
            )
        row = BranchRow(line.key, line.from_bus, line.to_bus, table, index, rating, runs(line))
        _add_earth(built, row, at_from, at_to)
        built.branches.append(row)

    for transformer in document.transformers:
        rate_mva = transformer.rate_mva or base_mva
        scale, ratio = on_system_base(transformer, given, base_mva)
        # The rated voltage of the first winding, per unit of its bus.
        bus_vn = given[transformer.from_bus].vn_kv
        step = (transformer.vn_from_kv or bus_vn) / bus_vn if bus_vn else 1.0
        rating = transformer.rate_a_mva if transformer.rate_a_mva else None
        index = _transformer_parameters(
            built,
            key=transformer.key,
            from_bus=transformer.from_bus,
            to_bus=transformer.to_bus,
            r_pu=_value(transformer.r_pu),
            x_pu=_value(transformer.x_pu),
            rate_mva=rate_mva,
            # pandapower has the impedance on the rated voltage of the second winding and the
            # document on that of the first, so the second winding takes the same step off its
            # bus, and the first one the rest of the ratio.
            vn_from_kv=_value(buses[transformer.from_bus].vn_kv) * step,
            vn_to_kv=_value(buses[transformer.to_bus].vn_kv) * step,
            tap=ratio,
            shift_deg=_value(transformer.shift_deg),
            in_service=runs(transformer),
            rating=rating,
        )
        row = BranchRow(
            transformer.key,
            transformer.from_bus,
            transformer.to_bus,
            "trafo",
            index,
            rating,
            runs(transformer),
        )
        at_from, at_to = branch_to_earth(transformer, scale, base_mva)
        # What stands at the first winding is behind the ideal ratio.
        _add_earth(built, row, at_from / ratio**2, at_to)
        built.branches.append(row)

    held = holding(document)
    if not short_circuit:
        built.notes.extend(held.notes)
    ref_seen: set[int] = set()
    for generator in document.generators:
        if short_circuit and not has_reactance(generator):
            built.notes.append(
                f"Generator {generator.key} has no subtransient reactance and "
                "contributes no fault current."
            )
            continue
        # A unit that is off, or holds no voltage, cannot hold the reference bus for the others.
        first_ref = (
            generator.in_service
            and generator.bus not in ref_seen
            and (short_circuit or generator.key in held.volts)
        )
        if first_ref and built.buses[generator.bus].type == "ref":
            ref_seen.add(generator.bus)
        _add_generator(
            built,
            generator,
            first_ref=first_ref,
            volts=held.volts.get(generator.key),
            balances=generator.key in held.balance,
            short_circuit=short_circuit,
            rated_power_factor=rated_power_factor,
            corrected=corrected,
        )
    if short_circuit:
        _share_correction(built)

    for load in document.loads:
        fractions = load.zip
        kwargs: dict[str, float] = {}
        if fractions is not None:
            kwargs = {
                "const_z_p_percent": fractions.p[0] * 100.0,
                "const_i_p_percent": fractions.p[1] * 100.0,
                "const_z_q_percent": fractions.q[0] * 100.0,
                "const_i_q_percent": fractions.q[1] * 100.0,
            }
        built.loads[load.key] = int(
            pp.create_load(
                net,
                load.bus,
                p_mw=_value(load.p_mw),
                q_mvar=_value(load.q_mvar),
                in_service=load.in_service,
                name=load.key,
                **kwargs,
            )
        )
    for shunt in document.shunts:
        built.shunts[shunt.key] = int(
            pp.create_shunt(
                net,
                shunt.bus,
                p_mw=_value(shunt.g_mw),
                q_mvar=-_value(shunt.b_mvar),
                vn_kv=buses[shunt.bus].vn_kv,
                in_service=shunt.in_service,
                name=shunt.key,
            )
        )
    _share_dependence(built, net)
    return built
