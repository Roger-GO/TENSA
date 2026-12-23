"""Translate a neutral case document into a pandapower network.

Element indices in pandapower are the bus numbers and row positions of the case
document. The row tables kept here are the bridge back to TENSA keys, including
across pandapower's internal bus and branch reordering.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import (
    BusRecord,
    CaseDocument,
    CostCurveRecord,
    GeneratorRecord,
    LineRecord,
    TransformerRecord,
    system_base,
)
from tensa.engines.doc_raw import on_system_base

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
    # The charging of a branch built as a pandapower transformer, which has none
    # of its own: MVAr at 1 pu at the first and at the second bus.
    charging_mvar: tuple[float, float] = (0.0, 0.0)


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

    @property
    def base_mva(self) -> float:
        """The system base."""
        return system_base(self.document)

    def branch_at(self, table: str, index: int) -> BranchRow:
        """The branch row occupying one pandapower result-table row."""
        return next(row for row in self.branches if row.table == table and row.index == index)


def _value(value: float | None, default: float = 0.0) -> float:
    return default if value is None else float(value)


def _say_shared_loads(built: BuiltNetwork) -> None:
    """Say where pandapower's voltage dependent loads are not those of the case.

    It keeps one set of constant impedance and current parts for a bus, the plain mean of
    those of its loads, and applies it to all the power taken there, less that of the units
    that hold no voltage.
    """
    parts: dict[int, set[tuple[float, ...]]] = {}
    for load in built.document.loads:
        if load.in_service:
            split = (*load.zip.p[:2], *load.zip.q[:2]) if load.zip else (0.0, 0.0, 0.0, 0.0)
            parts.setdefault(load.bus, set()).add(split)
    static = {row.bus for row in built.generators if row.table == "sgen" and row.in_service}
    for bus, splits in parts.items():
        if len(splits) > 1 or (bus in static and any(map(any, splits))):
            built.notes.append(
                f"pandapower gives all the power taken at {built.buses[bus].key} the mean voltage "
                "dependence of its loads, so its solution there differs from the case."
            )


def _cost_segments(cost: CostCurveRecord) -> list[list[float]]:
    """Turn cost points into pandapower's interval/slope representation."""
    points = cost.points or []
    return [
        [
            float(points[i - 1][0]),
            float(points[i][0]),
            (float(points[i][1]) - float(points[i - 1][1]))
            / (float(points[i][0]) - float(points[i - 1][0])),
        ]
        for i in range(1, len(points))
    ]


def _add_cost(net: Any, row: GeneratorRow, generator: GeneratorRecord) -> None:
    """Attach the document's operations cost to one pandapower element."""
    import pandapower as pp

    op = generator.op
    if op is None or op.cost is None:
        return
    cost = op.cost
    if cost.kind == "polynomial":
        coefficients = list(cost.coefficients or [])
        if len(coefficients) > 3:
            raise ElementValidationError(
                f"generator {generator.key!r} has a polynomial cost of degree "
                f"{len(coefficients) - 1}; pandapower takes at most a quadratic"
            )
        padded = [0.0] * (3 - len(coefficients)) + coefficients
        pp.create_poly_cost(
            net,
            row.index,
            row.table,
            cp2_eur_per_mw2=float(padded[0]),
            cp1_eur_per_mw=float(padded[1]),
            cp0_eur=float(padded[2]),
        )
    else:
        pp.create_pwl_cost(net, row.index, row.table, _cost_segments(cost))


def _case_power_factor(generator: GeneratorRecord) -> float | None:
    """The turbine limit over the MVA rating, when it is a usable power factor."""
    if generator.op is None or generator.op.p_max_mw is None or generator.mbase_mva is None:
        return None
    if generator.mbase_mva <= 0.0:
        return None
    factor = generator.op.p_max_mw / generator.mbase_mva
    return factor if 0.0 < factor <= 1.0 else None


def _machine_parameters(
    generator: GeneratorRecord,
    bus: BusRecord,
    rated_power_factor: float | None,
    base_mva: float,
    *,
    short_circuit: bool,
) -> dict[str, float]:
    """Short-circuit parameters on pandapower's machine and ohmic bases.

    pandapower keeps one correction of IEC 60909 for a bus, the one of its last machine.
    For a short circuit each machine's own is put into its impedance instead, all but the
    voltage factor, and pandapower is told a power factor of 1, for which its correction is
    that factor alone.
    """
    reactance = generator.x_subtransient_pu
    if reactance is None:
        return {}
    factor = rated_power_factor if rated_power_factor is not None else _case_power_factor(generator)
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
    short_circuit: bool,
    rated_power_factor: float | None,
) -> None:
    """Create one static generator, or one IEC machine in a short-circuit net."""
    import pandapower as pp

    net = built.net
    bus = built.buses[generator.bus]
    bus_type = bus.type
    is_ref = bus_type == "ref"
    p_mw = _value(generator.p_mw)
    q_mvar = _value(generator.q_mvar)
    vm_pu = generator.v_set_pu or bus.v_pu or 1.0
    machine = _machine_parameters(
        generator, bus, rated_power_factor, built.base_mva, short_circuit=short_circuit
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
            va_degree=_value(bus.angle_deg),
            # Only an OPF reads it: without, the voltage stays at its set-point there and
            # the bus's limits are ignored.
            controllable=True,
            **common,
            **limits,
        )
        table = "ext_grid"
    elif bus_type == "pv":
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
    )
    built.generators.append(row)
    if not short_circuit:
        _add_cost(net, row, generator)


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
        )
    )


def _add_charging(built: BuiltNetwork, row: BranchRow, at_from: float, at_to: float) -> None:
    """Put a branch's charging at its two buses, and on its row for the flows."""
    import pandapower as pp

    row.charging_mvar = (at_from, at_to)
    for number, mvar in ((row.from_bus, at_from), (row.to_bus, at_to)):
        pp.create_shunt(
            built.net,
            number,
            p_mw=0.0,
            q_mvar=-mvar,
            vn_kv=built.buses[number].vn_kv,
            in_service=row.in_service,
            name=f"{row.key} charging",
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
) -> BuiltNetwork:
    """Build a pandapower net from ``document``.

    A null or zero bus base voltage is refused because ohmic line parameters,
    machine resistances and short-circuit currents all depend on it. In the
    short-circuit form, generators without a subtransient reactance are omitted
    and named rather than being assigned an invented impedance.
    """
    import pandapower as pp

    base_mva = system_base(document)
    frequency = document.freq_hz or 60.0
    net = pp.create_empty_network(sn_mva=base_mva, f_hz=frequency)
    buses = {bus.number: bus for bus in document.buses}
    built = BuiltNetwork(net=net, document=document, buses=buses)
    if short_circuit:
        if rated_power_factor is not None and not 0.0 < rated_power_factor <= 1.0:
            raise ElementValidationError("rated_power_factor must be greater than 0 and at most 1")
        missing = [
            generator.key
            for generator in document.generators
            if generator.x_subtransient_pu is not None
            and rated_power_factor is None
            and _case_power_factor(generator) is None
        ]
        if missing:
            shown = ", ".join(missing[:5])
            remainder = len(missing) - 5
            if remainder > 0:
                shown += f" and {remainder} more"
            raise ElementValidationError(
                "the rated power factor is unknown for machines "
                f"{shown}; rated_power_factor sets it for every machine"
            )
        if rated_power_factor is not None:
            built.notes.append(
                "The IEC impedance correction uses the request's rated_power_factor for every machine."
            )
        else:
            built.notes.append(
                "The IEC impedance correction uses each machine's p_max_mw / mbase_mva as its rated power factor."
            )
    if document.base_mva is None:
        built.notes.append("The case has no system MVA base; 100 MVA is used.")
    # The reference buses first: the backward and forward sweep takes the first bus of the
    # network for the one it starts from.
    for bus in sorted(document.buses, key=lambda bus: bus.type != "ref"):
        if bus.vn_kv is None or bus.vn_kv <= 0.0:
            raise ElementValidationError(
                f"bus {bus.key!r} has base voltage {bus.vn_kv!r}; "
                "pandapower needs a positive vn_kv in kV"
            )
        pp.create_bus(
            net,
            vn_kv=bus.vn_kv,
            index=bus.number,
            name=bus.name or bus.key,
            in_service=bus.in_service and bus.type != "isolated",
            min_vm_pu=bus.v_min_pu if bus.v_min_pu is not None else math.nan,
            max_vm_pu=bus.v_max_pu if bus.v_max_pu is not None else math.nan,
        )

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
        b_pu = _value(line.b_pu)
        rating = line.rate_a_mva if line.rate_a_mva else None
        if from_vn == to_vn:
            z_base = from_vn * from_vn / base_mva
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
                    c_nf_per_km=b_pu / (2.0 * math.pi * frequency * z_base) * 1.0e9,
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
            )
            table = "trafo"
            built.notes.append(
                f"Line {line.key} joins different base voltages and is modelled "
                "as a pi impedance branch, not as a line."
            )
        row = BranchRow(line.key, line.from_bus, line.to_bus, table, index, rating, runs(line))
        if table == "trafo" and b_pu:
            half = b_pu * base_mva / 2.0
            _add_charging(built, row, half, half)
        built.branches.append(row)

    for transformer in document.transformers:
        rate_mva = transformer.rate_mva or base_mva
        scale, ratio = on_system_base(transformer, buses, base_mva)
        from_vn = buses[transformer.from_bus].vn_kv or transformer.vn_from_kv or 1.0
        to_vn = buses[transformer.to_bus].vn_kv or transformer.vn_to_kv or 1.0
        rated_from = transformer.vn_from_kv or from_vn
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
            vn_from_kv=rated_from,
            vn_to_kv=to_vn * rated_from / from_vn,
            tap=ratio,
            shift_deg=_value(transformer.shift_deg),
            in_service=runs(transformer),
        )
        rating = transformer.rate_a_mva if transformer.rate_a_mva else None
        if rating is not None:
            net.trafo.at[index, "max_loading_percent"] = 100.0
        row = BranchRow(
            transformer.key,
            transformer.from_bus,
            transformer.to_bus,
            "trafo",
            index,
            rating,
            runs(transformer),
        )
        if transformer.b_pu:
            half = transformer.b_pu / scale * base_mva / 2.0
            # The charging stands behind the ideal ratio, on the first winding.
            _add_charging(built, row, half / ratio**2, half)
        built.branches.append(row)

    ref_seen: set[int] = set()
    for generator in document.generators:
        if short_circuit and generator.x_subtransient_pu is None:
            built.notes.append(
                f"Generator {generator.key} has no subtransient reactance and "
                "contributes no fault current."
            )
            continue
        first_ref = generator.bus not in ref_seen
        if built.buses[generator.bus].type == "ref":
            ref_seen.add(generator.bus)
        _add_generator(
            built,
            generator,
            first_ref=first_ref,
            short_circuit=short_circuit,
            rated_power_factor=rated_power_factor,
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
    _say_shared_loads(built)

    return built
