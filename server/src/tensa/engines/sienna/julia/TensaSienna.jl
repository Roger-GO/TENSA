# TensaSienna.jl: the Julia side of TENSA's Sienna engine.
# Describes a System that TensaSiennaCase built from a case document in TENSA's terms, sets
# fields of a copy of it for a study and solves an AC power flow. Every public result is a
# JSON string, so the Python worker needs no Julia types.

module TensaSienna

using PowerSystems
using PowerFlows
using PowerNetworkMatrices
using JSON3
using Logging

const PSY = PowerSystems
const PF = PowerFlows
const PNM = PowerNetworkMatrices

export Session, report_json, topology_json, pflow_json, versions_json, set_fields_json

"""
    mutable struct Session

One case. `sys` is the PowerSystems.System of its document, `notes` what the build says of
it, `unsupported` its dynamic models that are not in the System and `models` those that are
(`bus`, `id` and `model` of each), and `sourceless` the buses that are to hold a voltage and
have no generator in service to hold it, which are PQ buses in the System.
"""
mutable struct Session
    sys::PSY.System
    notes::Vector{Dict{String, Any}}
    unsupported::Vector{Dict{String, Any}}
    models::Vector{Dict{String, Any}}
    sourceless::Vector{Int}
    scratch::String
    pflow_solved::Bool
    # The magnitude and angle of every bus before the first power flow, by bus
    # number, which every power flow starts from (`_start_from_the_case!`).
    start_voltages::Dict{Int, Tuple{Float64, Float64}}
    # The power every unit is set to in the case, by its name, in per unit on the system base.
    start_powers::Dict{String, Tuple{Float64, Float64}}
    # The reference buses beside the one each connected part keeps in the studies in which a
    # reference bus is only that (`_keep_one_reference!`), by bus number.
    other_references::Vector{Int}
end

const _Entries = Vector{Dict{String, Any}}

Session(
    sys, scratch; unsupported = _Entries(), models = _Entries(), sourceless = Int[], other_references = Int[],
) = Session(
    sys, _Entries(), unsupported, models, sourceless, scratch, false,
    Dict{Int, Tuple{Float64, Float64}}(), Dict{String, Tuple{Float64, Float64}}(), other_references,
)

# ---------------------------------------------------------------------------
# Log capture
# ---------------------------------------------------------------------------

# A logger that keeps every record at warning level and above as text and
# prints nothing; records below warning level are dropped. Installed around
# the build of a System and around the power flow solve, so the worker's streams
# stay clean.
struct _NoteLogger <: Logging.AbstractLogger
    records::Vector{Tuple{Logging.LogLevel, String}}
end

_NoteLogger() = _NoteLogger(Tuple{Logging.LogLevel, String}[])

Logging.shouldlog(::_NoteLogger, level, _module, group, id) = level >= Logging.Warn
Logging.min_enabled_level(::_NoteLogger) = Logging.Warn
Logging.catch_exceptions(::_NoteLogger) = true

function Logging.handle_message(
    logger::_NoteLogger,
    level,
    message,
    _module,
    group,
    id,
    file,
    line;
    kwargs...,
)
    level >= Logging.Warn || return nothing
    text = string(message)
    for (k, v) in kwargs
        k in (:maxlog, :_id, :_group, :_module, :_file, :_line) && continue
        text *= " $(k)=$(v)"
    end
    push!(logger.records, (level, text))
    return nothing
end

_level_name(level) = level >= Logging.Error ? "error" : "warning"

# Remove the folders of the given files from a text, so that what the module
# writes names a file by its name only.
function _scrub(text::AbstractString, paths)
    out = String(text)
    for p in paths
        p === nothing && continue
        for d in unique([dirname(abspath(p)), dirname(p)])
            isempty(d) && continue
            for v in unique([d, replace(d, '\\' => '/'), replace(d, '/' => '\\')])
                out = replace(out, v * "\\" => "", v * "/" => "", v => "")
            end
        end
    end
    return out
end

_first_line(text::AbstractString) = String(strip(first(split(strip(text), '\n'))))

# The models PowerSystems has and PowerSimulationsDynamics has no equations for. A simulation of
# a System that holds one fails as it is built, with a MethodError, so they are left out of it.
# `dyr_models.py` has the same list, and a test holds both to the methods of the installed
# package.
const UNSIMULATED = Set([
    "IEEET1", "ESDC1A", "ESDC2A", "ESAC6A", "ESAC8B", "EXAC1A", "EXAC2", "EXPIC1", "ESST4B",
    "GGOV1", "IEEEG1",
])

# ---------------------------------------------------------------------------
# Elements
# ---------------------------------------------------------------------------

_is_shunt(c) = c isa PSY.FixedAdmittance || c isa PSY.SwitchedAdmittance
_is_load(c) = c isa PSY.ElectricLoad && !_is_shunt(c)

# Make every switched shunt in service of `sys` (a copy) a fixed one of the same admittance.
# PowerNetworkMatrices' Ybus holds zero for a switched shunt, since PSS/E leaves it out of
# its own. PowerFlows adds it back from the System and PowerSimulationsDynamics does not: a
# network it builds would be without the shunt, and start away from the power flow.
function _fix_switched_shunts!(sys)
    for c in collect(PSY.get_components(PSY.get_available, PSY.SwitchedAdmittance, sys))
        name, bus, y = PSY.get_name(c), PSY.get_bus(c), PSY.get_Y(c)
        PSY.remove_component!(sys, c)
        PSY.has_component(PSY.FixedAdmittance, sys, name) && (name = "switched-" * name)
        PSY.add_component!(sys, PSY.FixedAdmittance(; name = name, available = true, bus = bus, Y = y))
    end
    return sys
end
_is_generator(c) = c isa PSY.StaticInjection && !(c isa PSY.ElectricLoad) && !_is_shunt(c)

# More than a unit can give, in per unit on the system base.
const ANY_POWER = 1.0e4

# The branch types the module describes and reports flows for.
_is_reported_branch(br) =
    br isa PSY.Line || br isa PSY.MonitoredLine || br isa PSY.TwoWindingTransformer

_is_line(br) = br isa PSY.Line || br isa PSY.MonitoredLine

# Active power of a generator, per unit in the units the caller set. A
# `SynchronousCondenser` (a PSS/E machine PowerSystems reads as one, such as
# the condensers of RTS-GMLC) has no active power field and no getter for it:
# it produces none.
_active_power(c) = c isa PSY.SynchronousCondenser ? 0.0 : PSY.get_active_power(c)

_arc_numbers(br) =
    (PSY.get_number(PSY.get_from(PSY.get_arc(br))), PSY.get_number(PSY.get_to(PSY.get_arc(br))))

# Circuit id of a branch: the suffix of its name after the last "-i_".
function _branch_ckt(name::AbstractString)
    m = match(r"^.+-i_(.+)$", name)
    return m === nothing ? "" : String(m.captures[1])
end

_tap(br) = br isa PSY.TapTransformer || br isa PSY.PhaseShiftingTransformer ? PSY.get_tap(br) : 1.0
_shift(br) = br isa PSY.TwoWindingTransformer ? PSY.get_α(br) : 0.0

# Find the reported branch on the unordered bus pair with the circuit id.
function _find_branch(sys, from_bus::Int, to_bus::Int, ckt::AbstractString)
    lo, hi = minmax(from_bus, to_bus)
    for br in PSY.get_components(PSY.ACBranch, sys)
        _is_reported_branch(br) || continue
        f, t = _arc_numbers(br)
        minmax(f, t) == (lo, hi) || continue
        _branch_ckt(PSY.get_name(br)) == ckt && return br
    end
    return nothing
end

function _generator_id(name::AbstractString, bus_number::Int)
    prefix = "generator-$(bus_number)-"
    startswith(name, prefix) && return String(name[(length(prefix) + 1):end])
    return String(last(split(name, "-")))
end

function _load_id(name::AbstractString, bus_number::Int)
    prefix = "load$(bus_number)"
    startswith(name, prefix) && return String(name[(length(prefix) + 1):end])
    return String(name)
end

# Power a load draws at voltage v (per unit), in per unit on the system base,
# as PowerFlows 0.16 reads a StandardLoad: constant power, plus constant
# current times v, plus constant impedance times v squared. Must be called
# with the unit system at SYSTEM_BASE.
function _load_pq(load, v::Float64)
    PSY.get_available(load) || return 0.0, 0.0
    if load isa PSY.StandardLoad
        p =
            PSY.get_constant_active_power(load) +
            PSY.get_current_active_power(load) * v +
            PSY.get_impedance_active_power(load) * v^2
        q =
            PSY.get_constant_reactive_power(load) +
            PSY.get_current_reactive_power(load) * v +
            PSY.get_impedance_reactive_power(load) * v^2
        return p, q
    end
    return PSY.get_active_power(load), PSY.get_reactive_power(load)
end

function _note!(notes, text; level = "warning")
    push!(notes, Dict{String, Any}("level" => level, "text" => String(text)))
    return nothing
end

# True when the bus has a generator in service.
_has_source(sys, bus) = any(
    c -> _is_generator(c) && PSY.get_available(c) && PSY.get_bus(c) === bus,
    PSY.get_components(PSY.StaticInjection, sys),
)

"""
    _retype_sourceless_pv!(sys) -> Vector{Int}

Make every PV bus that has no generator in service a PQ bus, and answer their
numbers, lowest first. A case may give such a bus type PV with its
generators out of service (case_ACTIVSg200.m, buses 168, 169, 196 and 197);
MATPOWER and ANDES then hold the bus at no voltage, as a PQ bus, while
PowerFlows refuses the case ("No available sources at bus ..."). A reference
bus is left as it is: without a source the case has no slack, and the power
flow says so.
"""
function _retype_sourceless_pv!(sys)
    retyped = Int[]
    for bus in PSY.get_components(PSY.ACBus, sys)
        PSY.get_bustype(bus) == PSY.ACBusTypes.PV || continue
        _has_source(sys, bus) && continue
        PSY.set_bustype!(bus, PSY.ACBusTypes.PQ)
        push!(retyped, PSY.get_number(bus))
    end
    return sort!(retyped)
end

# The rating of a branch that has none, per unit: one no flow comes near. PowerSystems'
# own value for it, twice this, does not last: whenever it checks a System it puts a
# rating worked out of the line's impedance in its place.
const UNRATED_PU = PSY.INFINITE_BOUND / 2

# The angle in rad across a line the case has no such limit for.
const FREE_ANGLE = 2 * pi

# ---------------------------------------------------------------------------
# report_json
# ---------------------------------------------------------------------------

function _to_json(obj)
    return sprint() do io
        JSON3.write(io, obj)
    end
end

"""
    report_json(s::Session) -> String

What the build says of the case: its notes, and the dynamic models that are not in the System.
"""
report_json(s::Session)::String = _to_json((notes = s.notes, unsupported = s.unsupported))

# ---------------------------------------------------------------------------
# topology_json
# ---------------------------------------------------------------------------

# The branch a shunt of the adapter is a part of, or nothing.
function _charged_branch(sys, shunt)
    m = match(r"^(?:charging|earth-from|earth-to)-(\d+)-(\d+)-(.+)$", PSY.get_name(shunt))
    m === nothing && return nothing
    return _find_branch(sys, parse(Int, m.captures[1]), parse(Int, m.captures[2]), String(m.captures[3]))
end

# What the adapter put at the second bus of each transformer, by the name of the transformer.
function _added_charging(sys)
    added = Dict{String, ComplexF64}()
    for c in PSY.get_components(PSY.FixedAdmittance, sys)
        br = startswith(PSY.get_name(c), "charging-") ? _charged_branch(sys, c) : nothing
        br === nothing && continue
        added[PSY.get_name(br)] = get(added, PSY.get_name(br), 0.0im) + PSY.get_Y(c)
    end
    return added
end

_adapter_shunt(c) =
    c isa PSY.FixedAdmittance && any(p -> startswith(PSY.get_name(c), p), ("charging-", "earth-"))

"""
    _losses_as_shunts!(sys, lines)

Put the conductance to earth of `lines` of a copy on shunts at their two buses, for a package
that has the susceptance of a line alone. The shunts go with their line (`_charged_branch`).
"""
function _losses_as_shunts!(sys, lines)
    for br in collect(lines)
        g = br.g
        f, t = _arc_numbers(br)
        arc = PSY.get_arc(br)
        for (side, bus, own) in (("from", PSY.get_from(arc), g.from), ("to", PSY.get_to(arc), g.to))
            iszero(own) && continue
            PSY.add_component!(sys, PSY.FixedAdmittance(;
                name = "earth-$(side)-$(f)-$(t)-$(_branch_ckt(PSY.get_name(br)))",
                available = PSY.get_available(br), bus = bus, Y = complex(own, 0.0),
            ))
        end
        br.g = (from = 0.0, to = 0.0)
    end
    return sys
end

"""
    topology_json(s::Session) -> String

Describe the System in TENSA's terms, read with the unit system at
SYSTEM_BASE and converted with the system base (`PSY.get_base_power`):
`PSY.ACBus` (number, name, base voltage, type, magnitude, angle in rad), every
`Line`, `MonitoredLine` and two-winding transformer (arc, r, x, charging, tap,
shift in rad, rating), every static injector that is not a load or a shunt as
a generator (powers, reactive limits, base power, dynamic injector), the
loads (`PSY.ElectricLoad` that are not shunts), the file's
`FixedAdmittance`/`SwitchedAdmittance` shunts (the adapter's `charging-...`
admittances are left out; the branch they belong to reports the file's total
charging as `b_pu` instead), and the dynamic models the System holds.
"""
function topology_json(s::Session)::String
    sys = s.sys
    base_mva = PSY.get_base_power(sys)
    added = _added_charging(sys)
    buses = Any[]
    branches = Any[]
    generators = Any[]
    loads = Any[]
    shunts = Any[]
    gen_names = Dict{Tuple{Int, String}, String}()

    PSY.with_units_base(sys, PSY.UnitSystem.SYSTEM_BASE) do
        for b in PSY.get_components(PSY.ACBus, sys)
            push!(buses, (
                number = PSY.get_number(b),
                name = PSY.get_name(b),
                vn_kv = PSY.get_base_voltage(b),
                type = string(PSY.get_bustype(b)),
                v_pu = PSY.get_magnitude(b),
                angle_rad = PSY.get_angle(b),
                available = PSY.get_available(b),
            ))
        end
        for br in PSY.get_components(PSY.ACBranch, sys)
            _is_reported_branch(br) || continue
            f, t = _arc_numbers(br)
            name = PSY.get_name(br)
            if _is_line(br)
                bb = PSY.get_b(br)
                b_total = bb.from + bb.to
            else
                # For a branch whose charging the adapter put back, the two
                # halves of the file's pi: the `from` half, which the primary
                # shunt holds divided by the squared ratio, and the `to` half
                # the adapter added. For any other transformer, its magnetising
                # susceptance (0 in the test cases).
                b_total = if haskey(added, name)
                    imag(PSY.get_primary_shunt(br)) * _tap(br)^2 + imag(added[name])
                else
                    imag(PSY.get_primary_shunt(br))
                end
            end
            rating = PSY.get_rating(br)
            push!(branches, (
                name = name,
                from = f,
                to = t,
                ckt = _branch_ckt(name),
                kind = _is_line(br) ? "line" : "transformer",
                sienna_type = string(nameof(typeof(br))),
                r_pu = PSY.get_r(br),
                x_pu = PSY.get_x(br),
                b_pu = b_total,
                tap = _tap(br),
                shift_rad = _shift(br),
                rate_mva = rating === nothing ? nothing : rating * base_mva,
                available = PSY.get_available(br),
            ))
        end
        for c in PSY.get_components(PSY.StaticInjection, sys)
            bus = PSY.get_bus(c)
            n = PSY.get_number(bus)
            name = PSY.get_name(c)
            if _is_generator(c)
                q = hasproperty(c, :reactive_power_limits) ?
                    PSY.get_reactive_power_limits(c) : nothing
                id = _generator_id(name, n)
                gen_names[(n, id)] = name
                push!(generators, (
                    name = name,
                    bus = n,
                    id = id,
                    kind = PSY.get_bustype(bus) == PSY.ACBusTypes.REF ? "Slack" : "PV",
                    sienna_type = string(nameof(typeof(c))),
                    p_mw = _active_power(c) * base_mva,
                    q_mvar = PSY.get_reactive_power(c) * base_mva,
                    v_set_pu = PSY.get_magnitude(bus),
                    q_min_mvar = q === nothing ? nothing : q.min * base_mva,
                    q_max_mvar = q === nothing ? nothing : q.max * base_mva,
                    mbase_mva = hasproperty(c, :base_power) ?
                                PSY.get_base_power(c) : nothing,
                    available = PSY.get_available(c),
                    has_dynamics = PSY.get_dynamic_injector(c) !== nothing,
                ))
            elseif _is_load(c)
                p, q = _load_pq(c, 1.0)
                push!(loads, (
                    name = name,
                    bus = n,
                    id = _load_id(name, n),
                    sienna_type = string(nameof(typeof(c))),
                    p_mw = p * base_mva,
                    q_mvar = q * base_mva,
                    available = PSY.get_available(c),
                ))
            elseif _is_shunt(c) && !_adapter_shunt(c)
                m = match(r"^-?\d+-(\d+)$", name)
                y = PSY.get_Y(c)
                push!(shunts, (
                    name = name,
                    bus = n,
                    order = m === nothing ? 0 : parse(Int, m.captures[1]),
                    kind = c isa PSY.SwitchedAdmittance ? "switched" : "fixed",
                    sienna_type = string(nameof(typeof(c))),
                    g_mw = real(y) * base_mva,
                    b_mvar = imag(y) * base_mva,
                    available = PSY.get_available(c),
                ))
            end
        end
    end

    dynamics = Any[]
    for rec in s.models
        gname = get(gen_names, (rec["bus"], rec["id"]), nothing)
        gname === nothing && continue
        push!(dynamics, (bus = rec["bus"], id = rec["id"], model = rec["model"], generator = gname))
    end

    sort!(buses; by = x -> x.number)
    sort!(branches; by = x -> (minmax(x.from, x.to)..., x.ckt, x.name))
    sort!(generators; by = x -> (x.bus, x.id, x.name))
    sort!(loads; by = x -> (x.bus, x.id, x.name))
    sort!(shunts; by = x -> (x.order, x.bus, x.name))
    sort!(dynamics; by = x -> (x.bus, x.id, x.model))

    return _to_json((
        base_mva = base_mva,
        freq_hz = PSY.get_frequency(sys),
        buses = buses,
        branches = branches,
        generators = generators,
        loads = loads,
        shunts = shunts,
        dynamics = dynamics,
    ))
end

# ---------------------------------------------------------------------------
# pflow_json
# ---------------------------------------------------------------------------

"""
    _branch_flows(br, v_from, v_to, added) -> (s_from, s_to)

Power leaving each end of a branch into it, in per unit on the system base,
from the solved complex bus voltages at the arc's `from` and `to` buses. The
System keeps only one end of a branch's flow after
`solve_and_store_power_flow!`, so both ends are computed here with the
branch's own two-port admittances, `PNM.ybus_branch_entries`, which is what
PowerNetworkMatrices builds the power flow's admittance matrix from (series
impedance, charging or shunt on each end, tap and phase shift). `added` is
the admittance the adapter put on the `to` bus for this branch; it belongs to
the branch, so its power is counted in the `to` end. Must be called
with the unit system at SYSTEM_BASE.
"""
function _branch_flows(br, v_from::ComplexF64, v_to::ComplexF64, added::ComplexF64)
    PSY.get_available(br) || return 0.0im, 0.0im
    y11, y12, y21, y22 = PNM.ybus_branch_entries(br)
    s_from = v_from * conj(y11 * v_from + y12 * v_to)
    s_to = v_to * conj(y21 * v_from + y22 * v_to) + abs2(v_to) * conj(added)
    return ComplexF64(s_from), ComplexF64(s_to)
end

# The units of a bus whose powers the power flow sets: the generators in
# service that PowerFlows counts as sources (`_is_available_source`: no load,
# no shunt, no FACTS device).
_bus_units(sys, bus) = [
    c for c in PSY.get_components(PSY.StaticInjection, sys) if
    _is_generator(c) && PSY.get_available(c) && PSY.get_bus(c) === bus &&
    !(c isa PSY.FACTSControlDevice)
]

# Whether a unit gives the reactive power it is set to although another unit holds the voltage
# of its bus. PowerSystems has no field for it, so TensaSiennaCase.jl marks the unit.
_gives_its_q(c) = _marked(c, "gives_q")

function _marked(c, mark)
    kept = get(PSY.get_ext(c), "tensa", nothing)
    return kept isa AbstractDict && get(kept, mark, false) === true
end

"""
    _meeting(units)

Those of the units that run on a reference bus that share the difference between what it gives
and what they are set to: the ones the case has for it (`engines/language/holding.py`). Where a
study took those out, the units that hold the voltage, or all.
"""
function _meeting(units)
    for rule in (c -> _marked(c, "meets_balance"), !_gives_its_q)
        found = filter(rule, units)
        isempty(found) || return found
    end
    return units
end

"""
    _share_among(share!, sys, bus, p_total, q_total)

Call `share!(units, p, q)` with the units of a held bus that take what the bus gives, and what is
left for them once the units that give their stated power have given it. Those are out of service
meanwhile, so that a rule of PowerFlows does not see them. Where only such units run, they share.
"""
function _share_among(share!, sys, bus, p_total::Float64, q_total::Float64)
    units = _bus_units(sys, bus)
    set = filter(_gives_its_q, units)
    length(set) == length(units) && return share!(units, p_total, q_total)
    foreach(c -> PSY.set_available!(c, false), set)
    try
        p = p_total - sum(_active_power, set; init = 0.0)
        q = q_total - sum(PSY.get_reactive_power, set; init = 0.0)
        return share!(setdiff(units, set), p, q)
    finally
        foreach(c -> PSY.set_available!(c, true), set)
    end
end

# Run `f` with the stated reactive power of such units as both their limits, which are part of
# the limits of their bus. Must be called with the unit system at SYSTEM_BASE.
function _with_set_limits(f, sys)
    set = [
        c for c in PSY.get_components(PSY.StaticInjection, sys) if
        _is_generator(c) && _gives_its_q(c) && hasproperty(c, :reactive_power_limits)
    ]
    # As the fields hold them, so that they come back to the last digit.
    limits = [getfield(c, :reactive_power_limits) for c in set]
    for c in set
        q = PSY.get_reactive_power(c)
        PSY.set_reactive_power_limits!(c, (min = q, max = q))
    end
    try
        return f()
    finally
        foreach((c, was) -> setfield!(c, :reactive_power_limits, was), set, limits)
    end
end

# A unit's reactive limits as (min, max), or nothing when it has none or one
# is not finite.
function _q_range(c)
    hasproperty(c, :reactive_power_limits) || return nothing
    q = PSY.get_reactive_power_limits(c)
    q === nothing && return nothing
    (isfinite(q.min) && isfinite(q.max)) || return nothing
    return (q.min, q.max)
end

"""
    _share_q_within!(units, q_total)

Share a bus's reactive power among its units as MATPOWER does (`pfsoln`):
each unit takes its minimum plus a share of what the bus gives above their
minimums, in proportion to its reactive range, so every unit is inside its
limits whenever the bus is inside theirs, and each is past its limits by its
share of the excess otherwise. Equal shares where a unit has no finite limits
or the ranges add up to 0. Must be called with the unit system at SYSTEM_BASE.
"""
function _share_q_within!(units, q_total::Float64)
    ranges = [_q_range(c) for c in units]
    if any(r -> r === nothing, ranges) || sum(r[2] - r[1] for r in ranges) <= 0.0
        for c in units
            PSY.set_reactive_power!(c, q_total / length(units))
        end
        return nothing
    end
    q_min = sum(r[1] for r in ranges)
    span = sum(r[2] - r[1] for r in ranges)
    for (c, r) in zip(units, ranges)
        PSY.set_reactive_power!(c, r[1] + (q_total - q_min) * (r[2] - r[1]) / span)
    end
    return nothing
end

"""
    _share_evenly!(set!, units, stated, total)

Share what a bus gives among the units that hold its voltage by the rule every engine follows
(`engines/reactive_split.py`): each keeps what the case sets it to (`stated`) and takes an equal
part of what is left. Must be called with the unit system at SYSTEM_BASE.
"""
function _share_evenly!(set!, units, stated::Vector{Float64}, total::Float64)
    rest = (total - sum(stated)) / length(units)
    foreach((c, own) -> set!(c, own + rest), units, stated)
    return nothing
end

# How far an entry of an admittance matrix of PowerNetworkMatrices is from its own sum, as a
# part of what is added up in its row. The numbers of the matrix are of single precision.
const ROUNDING = 1e-5

# The power in per unit that goes into the network at each bus beside what the rounded admittance
# matrix of `data` says, at the voltages of `data`. Zero where the network has a branch this
# module does not describe, whose part is not known.
function _lost_to_rounding(sys, data)
    lookup = PF.get_bus_lookup(data)
    volts = data.bus_magnitude[:, 1] .* cis.(data.bus_angles[:, 1])
    current = zeros(ComplexF64, length(volts))
    added = zeros(length(volts))
    for br in PSY.get_components(PSY.get_available, PSY.ACBranch, sys)
        _is_reported_branch(br) || continue
        i, j = (get(lookup, n, 0) for n in _arc_numbers(br))
        (i == 0 || j == 0) && continue
        y11, y12, y21, y22 = PNM.ybus_branch_entries(br)
        current[i] += y11 * volts[i] + y12 * volts[j]
        current[j] += y21 * volts[i] + y22 * volts[j]
        added[i] += abs(y11) + abs(y12)
        added[j] += abs(y21) + abs(y22)
    end
    for c in PSY.get_components(PSY.get_available, PSY.FixedAdmittance, sys)
        i = get(lookup, PSY.get_number(PSY.get_bus(c)), 0)
        i == 0 && continue
        current[i] += PSY.get_Y(c) * volts[i]
        added[i] += abs(PSY.get_Y(c))
    end
    lost = current .- data.power_network_matrix.data * volts
    all(abs.(lost) .<= ROUNDING .* added .* maximum(abs, volts)) || return zero(current)
    return volts .* conj.(lost)
end

"""
    _solve_exactly!(solve, sys, data) -> Bool

Solve `data` with `solve` for the network as the System has it. PowerFlows solves with an
admittance matrix of single precision, which leaves some 1e-5 pu at a bus of a network of low
impedances. What the matrix leaves out at the voltages found is taken off what the buses give,
and the case is solved again from there.
"""
function _solve_exactly!(solve, sys, data)
    solve(data) || return false
    first_answer = map(copy, (
        data.bus_magnitude, data.bus_angles, data.bus_type, data.bus_active_power_injections,
        data.bus_reactive_power_injections,
    ))
    _, _, types, p_given, q_given = first_answer
    lost = _lost_to_rounding(sys, data)
    iszero(lost) && return true
    data.bus_active_power_injections[:, 1] .-= real.(lost)
    data.bus_reactive_power_injections[:, 1] .-= imag.(lost)
    if !solve(data)
        # The first answer is a solution to the rounded matrix, and stays.
        for (field, held) in zip(
            (data.bus_magnitude, data.bus_angles, data.bus_type, data.bus_active_power_injections,
                data.bus_reactive_power_injections), first_answer)
            field .= held
        end
        return true
    end
    lost = _lost_to_rounding(sys, data)
    for (i, bustype) in enumerate(types[:, 1])
        if bustype == PSY.ACBusTypes.REF
            data.bus_active_power_injections[i, 1] += real(lost[i])
        else
            data.bus_active_power_injections[i, 1] = p_given[i, 1]
        end
        if bustype == PSY.ACBusTypes.PQ
            data.bus_reactive_power_injections[i, 1] = q_given[i, 1]
        elseif data.bus_type[i, 1] == bustype
            data.bus_reactive_power_injections[i, 1] += imag(lost[i])
        end
    end
    return true
end

# What PowerFlows says of a solve that this module then does itself.
const _PUT_RIGHT = (
    "could not enforce reactive power limits after",  # `_solve_within_q_limits!`
    "Using angle 0.0 for subnetwork",  # `_turn_to_the_references!`
)

"""
    _turn_to_the_references!(sys, data)

Turn each part of the network to the angle the case has at its reference bus. PowerFlows holds
the angle of one reference bus only, and takes 0 for those of the other parts.
"""
function _turn_to_the_references!(sys, data)
    lookup = PF.get_bus_lookup(data)
    stated = Dict(
        PSY.get_number(b) => PSY.get_angle(b) for b in PSY.get_components(PSY.ACBus, sys) if
        PSY.get_bustype(b) == PSY.ACBusTypes.REF
    )
    for part in values(PNM.find_subnetworks(sys))
        for number in filter(n -> haskey(stated, n) && haskey(lookup, n), part)
            turn = stated[number] - data.bus_angles[lookup[number], 1]
            rows = [lookup[n] for n in part if haskey(lookup, n)]
            data.bus_angles[rows, 1] .+= turn
            break
        end
    end
    return nothing
end

"""
    _store_voltages!(sys, data)

Put the solved type, magnitude and angle of every bus on the System, as PowerFlows'
`write_power_flow_solution!` does. That function also stores the flow of every branch, and stops
where a phase shifter is in parallel with another branch: PowerNetworkMatrices keeps one of the
two for their buses, and the flow of one is then not the flow between the buses. `_branch_flows`
works the flows out from the voltages.
"""
function _store_voltages!(sys, data)
    _turn_to_the_references!(sys, data)
    lookup = PF.get_bus_lookup(data)
    for bus in PSY.get_components(PSY.ACBus, sys)
        ix = get(lookup, PSY.get_number(bus), nothing)
        ix === nothing && continue
        PSY.set_bustype!(bus, data.bus_type[ix, 1])
        PSY.set_magnitude!(bus, data.bus_magnitude[ix, 1])
        PSY.set_angle!(bus, data.bus_angles[ix, 1])
    end
    return nothing
end

"""
    _store_unit_powers!(s, data; within_limits)

Set the powers of the units of every PV and reference bus from the solved bus injections. Only
the total of a bus follows from the network, so how its units share it is a rule: the one of
every engine (`_share_evenly!`), or by their reactive ranges (`_share_q_within!`) in a run that
holds the units to those. PowerFlows has rules of its own, which fail on a bus that gives more
than the limits of its units add up to (its issue #231). Must be called with the unit system at
SYSTEM_BASE.
"""
function _store_unit_powers!(s::Session, data; within_limits::Bool)
    sys = s.sys
    nrd = PNM.get_network_reduction_data(PF.get_power_network_matrix(data))
    bus_lookup = PF.get_bus_lookup(data)
    by_number = Dict(PSY.get_number(b) => b for b in PSY.get_components(PSY.ACBus, sys))
    stated(units, which) = [s.start_powers[PSY.get_name(c)][which] for c in units]
    for (number, reduced) in PNM.get_bus_reduction_map(nrd)
        isempty(reduced) || continue
        ix = bus_lookup[number]
        bustype = data.bus_type[ix, 1]
        (bustype == PSY.ACBusTypes.REF || bustype == PSY.ACBusTypes.PV) || continue
        bus = by_number[number]
        isempty(_bus_units(sys, bus)) && continue
        p_total = Float64(data.bus_active_power_injections[ix, 1])
        q_total = Float64(data.bus_reactive_power_injections[ix, 1])
        _share_among(sys, bus, p_total, q_total) do units, p, q
            if bustype == PSY.ACBusTypes.REF
                meeting = _meeting(units)
                rest = p - sum(stated(setdiff(units, meeting), 1); init = 0.0)
                _share_evenly!(PSY.set_active_power!, meeting, stated(meeting, 1), rest)
            end
            within_limits ? _share_q_within!(units, q) :
            _share_evenly!(PSY.set_reactive_power!, units, stated(units, 2), q)
        end
    end
    return nothing
end

# The AC solvers of PowerFlows, by the name a request gives.
const _AC_SOLVERS = Dict{String, DataType}(
    "newton" => PF.NewtonRaphsonACPowerFlow,
    "trust_region" => PF.TrustRegionACPowerFlow,
    "levenberg_marquardt" => PF.LevenbergMarquardtACPowerFlow,
    "robust_homotopy" => PF.RobustHomotopyPowerFlow,
    "gradient_descent" => PF.GradientDescentACPowerFlow,
)

"""
    _start_from_the_case!(s)

Give every bus the magnitude and angle of the case, and every unit its power. A solve writes its answer
into the System, so without this the next one would start from it: a method
that cannot solve the case would seem to when another had just solved it, and
a generator that was held at a reactive limit would have lost its setpoint,
since the System holds one magnitude per bus. The units of a held bus share what it gives from
the powers they are set to, too. The case's own values are kept the first time a power flow is
asked for.
"""
function _start_from_the_case!(s::Session)
    isempty(s.start_voltages) || return _put_case_values!(s, s.sys)
    for b in PSY.get_components(PSY.ACBus, s.sys)
        s.start_voltages[PSY.get_number(b)] = (PSY.get_magnitude(b), PSY.get_angle(b))
    end
    PSY.with_units_base(s.sys, PSY.UnitSystem.SYSTEM_BASE) do
        for c in PSY.get_components(PSY.StaticInjection, s.sys)
            _is_generator(c) || continue
            s.start_powers[PSY.get_name(c)] = (_active_power(c), PSY.get_reactive_power(c))
        end
    end
    return nothing
end

# Start this power flow at other voltages: the magnitude of each bus by its number and its angle
# in degrees. A bus that is held keeps the voltage it is held at, and a reference its angle. What
# is kept of the case stays, so the next power flow starts from the case again.
function _start_from!(s::Session, start)
    voltages = copy(s.start_voltages)
    for b in PSY.get_components(PSY.ACBus, s.sys)
        haskey(start, string(PSY.get_number(b))) || continue
        magnitude, degrees = start[string(PSY.get_number(b))]
        type = PSY.get_bustype(b)
        kept_magnitude, kept_angle = voltages[PSY.get_number(b)]
        voltages[PSY.get_number(b)] = (
            type == PSY.ACBusTypes.PQ ? magnitude : kept_magnitude,
            type in (PSY.ACBusTypes.REF, PSY.ACBusTypes.SLACK) ? kept_angle : deg2rad(degrees),
        )
    end
    return _put_case_values!(s, s.sys; voltages = voltages)
end

# Give `sys`, the session's System or a copy of it, the voltages and powers that were kept.
function _put_case_values!(s::Session, sys; voltages = s.start_voltages)
    for b in PSY.get_components(PSY.ACBus, sys)
        magnitude, angle = voltages[PSY.get_number(b)]
        PSY.set_magnitude!(b, magnitude)
        PSY.set_angle!(b, angle)
    end
    PSY.with_units_base(sys, PSY.UnitSystem.SYSTEM_BASE) do
        for c in PSY.get_components(PSY.StaticInjection, sys)
            _is_generator(c) || continue
            p, q = s.start_powers[PSY.get_name(c)]
            c isa PSY.SynchronousCondenser || PSY.set_active_power!(c, p)
            PSY.set_reactive_power!(c, q)
        end
    end
    return nothing
end

"""
    _case_copy(s) -> System

A copy of the session's System with the voltages and powers of the case, for an operation that
starts from the case and not from a power flow: what it answers is the same whether one ran before
it or not.
"""
function _case_copy(s::Session)
    sys = deepcopy(s.sys)
    # Nothing is kept before the first power flow, and the System is the case as it was read.
    isempty(s.start_voltages) || _put_case_values!(s, sys)
    return sys
end

"""
    _keep_one_reference!(s, sys) -> System

Hold the voltage alone at the reference buses of `sys`, a copy of the session's System, that are
beside the one their part of the network keeps. For an optimal dispatch and for the factors of a
transfer or an outage: `one_reference.py` has the rule, and PowerNetworkMatrices, which
PowerSimulations builds its network from, refuses a part with two.
"""
function _keep_one_reference!(s::Session, sys)
    for bus in PSY.get_components(PSY.ACBus, sys)
        PSY.get_number(bus) in s.other_references || continue
        PSY.set_bustype!(bus, PSY.ACBusTypes.PV)
    end
    return sys
end

"""
    _solve_within_q_limits!(data; kwargs...) -> Bool

Solve with PowerFlows' own reactive limits (`check_reactive_power_limits`: a
PV bus whose units would pass their limits together becomes a PQ bus at the
limit, and the case is solved again) until a solve moves no bus. PowerFlows
stops after `MAX_REACTIVE_POWER_ITERATIONS` rounds and then answers a solution
that does not yet hold the buses its last round moved; every call here goes on
from the bus types of the one before, and a bus only ever goes from PV to PQ,
so it ends.
"""
function _solve_within_q_limits!(data; kwargs...)
    while true
        before = copy(data.bus_type)
        PF.solve_power_flow!(data; kwargs...) || return false
        data.bus_type == before && return true
    end
end

"""
    _store_held_units!(s, data, setpoints, notes)

Set the units of every bus the solve held at a reactive limit to that limit,
note each, and keep the bus a PV bus of the System with the solved magnitude:
its units give their limit at exactly that voltage, so whatever solves the
System next (a simulation's start does) finds the same operating point. Must
be called with the unit system at SYSTEM_BASE.
"""
function _store_held_units!(s::Session, data, setpoints::Dict{Int, Float64}, notes)
    bus_lookup = PF.get_bus_lookup(data)
    for b in collect(PSY.get_components(PSY.ACBus, s.sys))
        number = PSY.get_number(b)
        ix = get(bus_lookup, number, nothing)
        ix === nothing && continue
        q = Float64(data.bus_reactive_power_injections[ix, 1])
        q_min, q_max = data.bus_reactive_power_bounds[ix, 1]
        base = PSY.get_base_power(s.sys)
        mvar(x) = round(x * base; digits = 2)
        if haskey(setpoints, number)
            PSY.set_bustype!(b, PSY.ACBusTypes.PV)
            _share_among((units, _, rest) -> _share_q_within!(units, rest), s.sys, b, 0.0, q)
            side = q >= q_max ? "upper" : "lower"
            _note!(
                notes,
                "the generators of bus $(number) are held at their $(side) reactive limit ($(mvar(q)) MVAr), and its voltage is $(round(PSY.get_magnitude(b); digits = 4)) pu instead of the setpoint $(round(setpoints[number]; digits = 4)) pu",
            )
        elseif data.bus_type[ix, 1] == PSY.ACBusTypes.REF &&
               !(q_min - PF.BOUNDS_TOLERANCE <= q <= q_max + PF.BOUNDS_TOLERANCE)
            _note!(
                notes,
                "the reference bus $(number) gives $(mvar(q)) MVAr, past the reactive limits of its generators ($(mvar(q_min)) to $(mvar(q_max)) MVAr); a reference bus keeps its voltage and is not held",
            )
        end
    end
    return nothing
end

"""
    pflow_json(s::Session; tolerance = nothing, max_iterations = nothing,
               method = "newton", enforce_q_limits = false) -> String

Solve the AC power flow as PowerFlows' `solve_and_store_power_flow!` does
(`PowerFlowData`, `solve_power_flow!` with `tol` and `maxIterations` passed
only when given, `_store_voltages!`; the values in effect are
reported, PowerFlows' defaults being `DEFAULT_NR_TOL` and
`DEFAULT_NR_MAX_ITER`), with the units' powers set by `_store_unit_powers!`,
and read the solution back from the System with the
unit system at SYSTEM_BASE: bus magnitudes and angles (rad), generator
powers, the power each load draws at its solved voltage, and both ends of
every branch's flow (MW and MVAr leaving that end into the branch). What
PowerFlows logs at warning level and above is returned as `notes`, not
printed. When the solve does not converge the lists are empty.

`method` is a name of `_AC_SOLVERS`; every one solves the same equations to
the same tolerance (the largest mismatch, per unit), and `converged` is false
where the one asked for does not reach it. `enforce_q_limits` holds the
generators of a PV bus to their reactive limits (`_solve_within_q_limits!`).
"""
function pflow_json(
    s::Session;
    tolerance = nothing,
    max_iterations = nothing,
    method::AbstractString = "newton",
    enforce_q_limits::Bool = false,
    start::Union{Nothing, AbstractString} = nothing,
)::String
    sys = s.sys
    solver = get(_AC_SOLVERS, String(method), nothing)
    solver === nothing && throw(
        ArgumentError(
            "no AC power flow method $(method); there are $(join(sort!(collect(keys(_AC_SOLVERS))), ", "))",
        ),
    )
    _start_from_the_case!(s)
    start === nothing || _start_from!(s, JSON3.read(start, Dict{String, Tuple{Float64, Float64}}))
    base_mva = PSY.get_base_power(sys)
    tol = tolerance === nothing ? Float64(PF.DEFAULT_NR_TOL) : Float64(tolerance)
    maxiter = max_iterations === nothing ? Int(PF.DEFAULT_NR_MAX_ITER) : Int(max_iterations)
    kwargs = Dict{Symbol, Any}()
    tolerance === nothing || (kwargs[:tol] = tol)
    max_iterations === nothing || (kwargs[:maxIterations] = maxiter)

    logger = _NoteLogger()
    shared = Dict{String, Any}[]
    # What `solve_and_store_power_flow!` does, with the sharing of each bus's
    # power among its units left to `_store_unit_powers!`.
    pf = ACPowerFlow{solver}(;
        skip_redistribution = true,
        check_reactive_power_limits = enforce_q_limits,
    )
    converged = Logging.with_logger(logger) do
        solved = false
        PSY.with_units_base(sys, PSY.UnitSystem.SYSTEM_BASE) do
            data = _with_set_limits(() -> PF.PowerFlowData(pf, sys), sys)
            types = copy(data.bus_type)
            solved = try
                _solve_exactly!(sys, data) do data
                    enforce_q_limits ? _solve_within_q_limits!(data; kwargs...) :
                    PF.solve_power_flow!(data; kwargs...)
                end
            catch err
                # A method can also give up by throwing (a singular matrix, a
                # line search that finds no step): no solution either way.
                err isa InterruptException && rethrow()
                _note!(
                    shared,
                    "the $(method) method stopped without a solution: $(_first_line(sprint(showerror, err)))";
                    level = "error",
                )
                false
            end
            if solved
                # The buses the solve took off their setpoint; the System says
                # PQ while the solution is written, which writes their voltage.
                setpoints = Dict{Int, Float64}()
                for b in collect(PSY.get_components(PSY.ACBus, sys))
                    ix = get(PF.get_bus_lookup(data), PSY.get_number(b), nothing)
                    (ix === nothing || data.bus_type[ix, 1] == types[ix, 1]) && continue
                    setpoints[PSY.get_number(b)] = PSY.get_magnitude(b)
                    PSY.set_bustype!(b, data.bus_type[ix, 1])
                end
                _store_voltages!(sys, data)
                _store_unit_powers!(s, data; within_limits = enforce_q_limits)
                enforce_q_limits && _store_held_units!(s, data, setpoints, shared)
            end
        end
        solved
    end
    s.pflow_solved = converged
    notes = [
        Dict{String, Any}("level" => _level_name(l), "text" => _scrub(t, (joinpath(s.scratch, "x"),))) for
        (l, t) in logger.records if !any(startswith(t, text) for text in _PUT_RIGHT)
    ]
    append!(notes, shared)

    buses = Any[]
    branches = Any[]
    generators = Any[]
    loads = Any[]
    if converged
        added = _added_charging(sys)
        PSY.with_units_base(sys, PSY.UnitSystem.SYSTEM_BASE) do
            volts = Dict{Int, ComplexF64}()
            for b in PSY.get_components(PSY.ACBus, sys)
                n = PSY.get_number(b)
                volts[n] = PSY.get_magnitude(b) * cis(PSY.get_angle(b))
                push!(buses, (number = n, v_pu = PSY.get_magnitude(b), angle_rad = PSY.get_angle(b)))
            end
            for br in PSY.get_components(PSY.ACBranch, sys)
                _is_reported_branch(br) || continue
                f, t = _arc_numbers(br)
                name = PSY.get_name(br)
                s_from, s_to = _branch_flows(br, volts[f], volts[t], get(added, name, 0.0im))
                push!(branches, (
                    name = name,
                    from = f,
                    to = t,
                    ckt = _branch_ckt(name),
                    p_from_mw = real(s_from) * base_mva,
                    q_from_mvar = imag(s_from) * base_mva,
                    p_to_mw = real(s_to) * base_mva,
                    q_to_mvar = imag(s_to) * base_mva,
                ))
            end
            for c in PSY.get_components(PSY.StaticInjection, sys)
                bus = PSY.get_bus(c)
                n = PSY.get_number(bus)
                if _is_generator(c)
                    on = PSY.get_available(c)
                    push!(generators, (
                        name = PSY.get_name(c),
                        bus = n,
                        id = _generator_id(PSY.get_name(c), n),
                        p_mw = on ? _active_power(c) * base_mva : 0.0,
                        q_mvar = on ? PSY.get_reactive_power(c) * base_mva : 0.0,
                    ))
                elseif _is_load(c)
                    p, q = _load_pq(c, PSY.get_magnitude(bus))
                    push!(loads, (
                        name = PSY.get_name(c),
                        bus = n,
                        id = _load_id(PSY.get_name(c), n),
                        p_mw = p * base_mva,
                        q_mvar = q * base_mva,
                    ))
                end
            end
        end
        sort!(buses; by = x -> x.number)
        sort!(branches; by = x -> (minmax(x.from, x.to)..., x.ckt, x.name))
        sort!(generators; by = x -> (x.bus, x.id, x.name))
        sort!(loads; by = x -> (x.bus, x.id, x.name))
    end

    return _to_json((
        converged = converged,
        tolerance = tol,
        max_iterations = maxiter,
        notes = notes,
        buses = buses,
        branches = branches,
        generators = generators,
        loads = loads,
    ))
end

# ---------------------------------------------------------------------------
# set_fields_json
# ---------------------------------------------------------------------------

# The fields of the case document a study changes on its copy of a System, by
# the kind of key of their element, with what each does here.
const _FIELD_SETTERS = Dict(
    "load" => Dict("p_mw" => :load_p, "q_mvar" => :load_q, "in_service" => :available),
    "gen" => Dict("p_mw" => :gen_p, "in_service" => :available),
    "branch" => Dict("in_service" => :available),
)

# Find the component a row names, by its name in the System within
# the group the key's kind names. PowerSystems names are unique per type.
function _find_by_name(sys, kind::AbstractString, name::AbstractString)
    if kind == "load"
        for c in PSY.get_components(PSY.ElectricLoad, sys)
            _is_load(c) && PSY.get_name(c) == name && return c
        end
    elseif kind == "gen"
        for c in PSY.get_components(PSY.StaticInjection, sys)
            _is_generator(c) && PSY.get_name(c) == name && return c
        end
    elseif kind == "branch"
        for c in PSY.get_components(PSY.ACBranch, sys)
            _is_reported_branch(c) && PSY.get_name(c) == name && return c
        end
    end
    return nothing
end

# The parts of a load that is constant power, current and impedance, each with
# the setter of its value and of its maximum, which the operations read.
const _LOAD_PARTS = Dict(
    :load_p => (
        (PSY.get_constant_active_power, PSY.set_constant_active_power!, PSY.set_max_constant_active_power!),
        (PSY.get_current_active_power, PSY.set_current_active_power!, PSY.set_max_current_active_power!),
        (PSY.get_impedance_active_power, PSY.set_impedance_active_power!, PSY.set_max_impedance_active_power!),
    ),
    :load_q => (
        (PSY.get_constant_reactive_power, PSY.set_constant_reactive_power!, PSY.set_max_constant_reactive_power!),
        (PSY.get_current_reactive_power, PSY.set_current_reactive_power!, PSY.set_max_current_reactive_power!),
        (PSY.get_impedance_reactive_power, PSY.set_impedance_reactive_power!, PSY.set_max_impedance_reactive_power!),
    ),
)

# Give a load a power, per unit on the system base, at a voltage of 1 pu. One
# that is split keeps its shares, also through a power of zero: they are kept
# on the component, where the first change finds them.
function _set_load!(load::PSY.StandardLoad, field::Symbol, power::Float64)
    parts = _LOAD_PARTS[field]
    kept = get!(PSY.get_ext(load), "tensa_shares", Dict{String, Any}())
    shares = get!(kept, String(field)) do
        now = [get(load) for (get, _, _) in parts]
        sum(now) == 0.0 ? [1.0, 0.0, 0.0] : now ./ sum(now)
    end
    for (share, (_, set!, set_max!)) in zip(shares, parts)
        set!(load, share * power)
        set_max!(load, share * power)
    end
    return
end

# The operations read a load off its maximum, which goes with it.
function _set_load!(load, field::Symbol, power::Float64)
    if field == :load_p
        PSY.set_active_power!(load, power)
        PSY.set_max_active_power!(load, power)
    else
        PSY.set_reactive_power!(load, power)
        PSY.set_max_reactive_power!(load, power)
    end
    return
end

# Set the field of one row, or answer why it cannot be set.
function _set_field!(sys, row, base_mva)
    key, name, field = String(row["key"]), String(row["name"]), String(row["field"])
    value = row["value"]
    kind = String(first(split(key, ":")))
    setters = get(_FIELD_SETTERS, kind, nothing)
    (setters === nothing || !haskey(setters, field)) && return "$(field) of it cannot be changed"
    component = _find_by_name(sys, kind, name)
    component === nothing && return "there is no $(name) in the System"
    setter = setters[field]
    if setter == :available
        value isa Bool || return "in_service must be true or false"
        PSY.set_available!(component, value)
        # What a branch has to earth goes and comes with it.
        if kind == "branch"
            for c in collect(PSY.get_components(_adapter_shunt, PSY.FixedAdmittance, sys))
                _charged_branch(sys, c) === component && PSY.set_available!(c, value)
            end
        end
        return nothing
    end
    PSY.with_units_base(sys, PSY.UnitSystem.SYSTEM_BASE) do
        power = Float64(value) / base_mva
        setter == :gen_p ? PSY.set_active_power!(component, power) :
            _set_load!(component, setter, power)
    end
    return nothing
end

"""
    set_fields_json(s, rows) -> String

Set fields of elements in the System of a study, which is a copy: the case the session holds is
not changed by it. Each row is `{"key", "name", "field", "value"}`, a field of the case document
(MW and MVAr) of the element that has `name` in the System.

Answers `{"refused": [{"key", "reason"}], "retyped": [{"bus", "type"}]}`. A row that is refused
does not stop the others.
"""
function set_fields_json(s::Session, text::AbstractString)::String
    if !isempty(s.start_voltages)
        # The rows change the case, not the solution the System holds.
        _start_from_the_case!(s)
        empty!(s.start_voltages)
        empty!(s.start_powers)
    end
    sys = s.sys
    base_mva = PSY.get_base_power(sys)
    refused = Dict{String, Any}[]
    for row in JSON3.read(text)
        reason = try
            _set_field!(sys, row, base_mva)
        catch err
            _first_line(sprint(showerror, err))
        end
        reason === nothing || push!(refused, Dict{String, Any}("key" => get(row, "key", ""), "reason" => reason))
    end
    # A PV bus whose generators are all out of service has no source to hold
    # its voltage, which the power flow refuses ("No available sources at
    # bus ..."): it becomes a PQ bus (`_retype_sourceless_pv!`). One that was
    # made PQ for that when the System was built is PV again once one of its
    # generators is in service. A reference bus is left as it is: without a
    # source the case has no slack, and the power flow says so.
    retyped = Dict{String, Any}[]
    by_number = Dict(PSY.get_number(b) => b for b in PSY.get_components(PSY.ACBus, sys))
    for number in s.sourceless
        bus = get(by_number, number, nothing)
        bus === nothing && continue
        PSY.get_bustype(bus) == PSY.ACBusTypes.PQ && _has_source(sys, bus) || continue
        PSY.set_bustype!(bus, PSY.ACBusTypes.PV)
        push!(retyped, Dict{String, Any}("bus" => number, "type" => "PV"))
    end
    for n in _retype_sourceless_pv!(sys)
        push!(retyped, Dict{String, Any}("bus" => n, "type" => "PQ"))
    end
    s.pflow_solved = false
    return _to_json((refused = refused, retyped = retyped))
end

# ---------------------------------------------------------------------------
# versions_json
# ---------------------------------------------------------------------------

# Version of a package of the active environment, read from the Project.toml
# of the package Julia would load, without loading it.
function _package_version(name::AbstractString)
    id = Base.identify_package(name)
    id === nothing && return nothing
    loaded = get(Base.loaded_modules, id, nothing)
    loaded === nothing || return string(pkgversion(loaded))
    src = Base.locate_package(id)
    src === nothing && return nothing
    for file in ("Project.toml", "JuliaProject.toml")
        proj = joinpath(dirname(dirname(src)), file)
        isfile(proj) || continue
        for line in eachline(proj)
            m = match(r"^\s*version\s*=\s*\"([^\"]+)\"", line)
            m === nothing || return String(m.captures[1])
        end
    end
    return nothing
end

"""
    versions_json() -> String

The Julia version and the versions of the Sienna packages in the environment,
read at run time: `pkgversion` of each loaded package, and for
PowerSimulationsDynamics, which this module does not load, the version in the
Project.toml of the copy the environment would load.
"""
function versions_json()::String
    return _to_json((
        julia = string(VERSION),
        PowerSystems = string(pkgversion(PowerSystems)),
        PowerFlows = string(pkgversion(PowerFlows)),
        PowerNetworkMatrices = string(pkgversion(PowerNetworkMatrices)),
        PowerSimulationsDynamics = _package_version("PowerSimulationsDynamics"),
    ))
end

end # module
