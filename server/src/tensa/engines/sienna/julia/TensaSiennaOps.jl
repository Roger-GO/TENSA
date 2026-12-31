# TensaSiennaOps.jl: the operations of TENSA's Sienna engine, with
# PowerSimulations (PSI), HiGHS and Ipopt. Included after TensaSienna.jl, and
# only when a session first asks for an operation, so a session that only
# solves power flows never loads PowerSimulations. It finds the first module
# beside itself: in Main, where the tests include both files, or in the package
# that is compiled of them (`compiled/`). The public functions answer a JSON
# string.

module TensaSiennaOps

using PowerSystems
using PowerSimulations
using HiGHS
using Ipopt
using Dates
using JSON3
using Logging

const PSY = PowerSystems
const PSI = PowerSimulations

import ..TensaSienna as TS

export dispatch_json, uc_json, apply_series!, sim_json

# The message of a case with no cost data. The Python side
# (tensa.engines.sienna.dispatch.NO_COST_DATA_MESSAGE) holds the same string
# and the route maps it to 422; the two copies are pinned together by the
# route test, which sends this exact text through the worker.
const NO_COST_DATA = "the case has no generator cost data; economic dispatch needs gencost records"

const NETWORK_MODELS = ("copper_plate", "dc", "ptdf", "ac")

# The two dc networks of PowerModels. DCPPowerModel takes x / (r^2 + x^2) for a branch and has
# no ratio and no shift; DCMPPowerModel has MATPOWER's branch, 1 / (x * ratio) and the shift.
const ShiftedDC = PSI.PM.DCMPPowerModel
const DCNetwork = Union{PSI.DCPPowerModel, ShiftedDC}

# The network model type of a name.
function _network_model(name::AbstractString)
    name == "copper_plate" && return PSI.CopperPlatePowerModel
    name == "dc" && return PSI.DCPPowerModel
    name == "ptdf" && return PSI.PTDFPowerModel
    name == "ac" && return PSI.ACPPowerModel
    throw(ArgumentError("network_model must be copper_plate, dc, ptdf or ac, got $(name)"))
end

# The optimizers of a network model, in the order they are tried: HiGHS for the linear models,
# Ipopt for the AC model, which is nonlinear. Ipopt is run quiet; the tolerances are its
# defaults, which the hand checks' 1e-4 MW and 1e-6 pu sit well inside. The method HiGHS has for
# quadratic costs stops with an error on some problems that have a solution. The problem is
# convex, so Ipopt finds the same least cost.
function _optimizers_for(network)
    network == PSI.ACPPowerModel &&
        return [PSI.optimizer_with_attributes(Ipopt.Optimizer, "print_level" => 0)]
    return [
        HiGHS.Optimizer,
        PSI.optimizer_with_attributes(Ipopt.Optimizer, "print_level" => 0, "tol" => 1e-10),
    ]
end

# The constraint whose dual is the price of energy: the balance of each bus, or
# of the whole network where the model has one balance.
_balance_constraints(::Type{<:DCNetwork}) = [PSI.NodalBalanceActiveConstraint]
_balance_constraints(::Type{PSI.ACPPowerModel}) = [PSI.NodalBalanceActiveConstraint]
_balance_constraints(::Type) = [PSI.CopperPlateBalanceConstraint]

# The quadratic, linear and constant coefficients of a generator's cost curve
# as PowerSystems holds it, or nothing when the generator has no curve of that
# shape. A MATPOWER gencost model 2 row is read by PowerSystems as a CostCurve
# of QuadraticCurve(a, b, 0) with the file's own numbers ($/MW^2h, $/MWh):
# the constant term is not in the curve (see `_cost_coefficients`).
function _curve_coefficients(g)
    cost = PSY.get_operation_cost(g)
    cost isa PSY.ThermalGenerationCost || return nothing
    variable = PSY.get_variable(cost)
    variable isa PSY.CostCurve || return nothing
    curve = PSY.get_value_curve(variable)
    curve isa PSY.QuadraticCurve || return nothing
    a = PSY.get_quadratic_term(curve)
    b = PSY.get_proportional_term(curve)
    c = PSY.get_constant_term(curve)
    return (a, b, c)
end

# The cost of a generator as the case file gives it: the quadratic and linear
# coefficients and the constant term c0 of a*P^2 + b*P + c0 ($/MW^2h, $/MWh,
# $/h), or nothing when the generator has no cost data. PowerSystems splits a
# MATPOWER polynomial: every term but the last goes into the curve and the
# last, c0, into ThermalGenerationCost.fixed (make_thermal_gen in
# PowerSystems' power_models_data.jl), so c0 is the curve's constant term
# plus `fixed`.
function _cost_coefficients(g)
    curve = _curve_coefficients(g)
    curve === nothing && return nothing
    a, b, c = curve
    c0 = c + Float64(PSY.get_fixed(PSY.get_operation_cost(g)))
    (a == 0.0 && b == 0.0 && c0 == 0.0) && return nothing
    return (a, b, c0)
end

# The cost of every thermal generator of a system, by component name, as
# `_cost_coefficients` reads it. Taken before an operation changes the copy's
# cost data, so the recomputed costs use the file's own numbers.
function _costs_by_name(sys)
    out = Dict{String, Union{Nothing, NTuple{3, Float64}, Vector{NTuple{2, Float64}}}}()
    for g in PSY.get_components(PSY.ThermalStandard, sys)
        coefficients = _cost_coefficients(g)
        out[PSY.get_name(g)] = coefficients === nothing ? _own_points(g) : Float64.(coefficients)
    end
    return out
end

# Put each thermal generator's constant cost term on the copy as a cost per
# commitment step. PowerSimulations charges `get_fixed(cost)` and the curve's
# constant term once per step a unit is committed (`proportional_cost` for
# OnVariable in its thermal_generation.jl, with no step length), while it
# charges the energy terms times the step length in hours. A constant term is
# in $/h, so on a step of `step_h` hours it is c0 * step_h: the curve keeps
# its quadratic and linear terms and `fixed` becomes c0 * step_h, and the
# objective is then the true cost at any resolution. Called after
# `_costs_in_natural_units!`.
function _fixed_cost_per_step!(sys, step_h::Float64)
    for g in PSY.get_components(PSY.ThermalStandard, sys)
        coefficients = _cost_coefficients(g)
        coefficients === nothing && continue
        a, b, c0 = coefficients
        cost = PSY.get_operation_cost(g)
        old = PSY.get_variable(cost)
        PSY.set_variable!(
            cost,
            PSY.CostCurve(
                PSY.QuadraticCurve(a, b, 0.0),
                PSY.UnitSystem.NATURAL_UNITS,
                PSY.get_vom_cost(old),
            ),
        )
        PSY.set_fixed!(cost, c0 * step_h)
    end
    return nothing
end

# Give the units of `curves_json` their cost as straight pieces, which is all HiGHS takes
# beside on/off variables. Each row has the unit's name and its points (MW, \$/h) from its
# least to its largest output, the constant term in them: PowerSimulations weighs the points
# by variables that add up to the unit's on/off variable, so the constant counts while it
# is on and `fixed` is left at 0. A row that is `piecewise` is the unit's own cost, which
# takes the place of its coefficients in `costs`; the others are cut from a quadratic, and
# their cost is still counted on the curve itself.
function _costs_in_pieces!(sys, costs, curves_json::AbstractString)
    curves = JSON3.read(curves_json)
    curves === nothing && return nothing
    units = Dict(PSY.get_name(g) => g for g in PSY.get_components(PSY.ThermalStandard, sys))
    for row in curves
        g = get(units, String(row.name), nothing)
        g === nothing && continue
        points = [(Float64(p[1]), Float64(p[2])) for p in row.points]
        cost = PSY.get_operation_cost(g)
        PSY.set_variable!(
            cost,
            PSY.CostCurve(
                PSY.InputOutputCurve(PSY.PiecewiseLinearData(points)),
                PSY.UnitSystem.NATURAL_UNITS,
                PSY.get_vom_cost(PSY.get_variable(cost)),
            ),
        )
        PSY.set_fixed!(cost, 0.0)
        row.piecewise && (costs[PSY.get_name(g)] = points)
    end
    return nothing
end

# The points of a unit's own cost (MW, \$/h) where it is given in MW, with the constant beside
# the curve in them, or nothing for a cost of another shape. A MATPOWER file's curve is not in
# MW here (`_costs_in_natural_units!` says why) and comes with the request (`curves_json`).
function _own_points(g)
    cost = PSY.get_operation_cost(g)
    cost isa PSY.ThermalGenerationCost || return nothing
    variable = PSY.get_variable(cost)
    variable isa PSY.CostCurve && PSY.get_power_units(variable) == PSY.UnitSystem.NATURAL_UNITS || return nothing
    curve = PSY.get_value_curve(variable)
    curve isa PSY.PiecewisePointCurve || return nothing
    fixed = Float64(PSY.get_fixed(cost))
    return NTuple{2, Float64}[(p.x, p.y + fixed) for p in PSY.get_points(curve)]
end

# The energy cost of one output in \$/h and the constant term, of a unit's coefficients
# (a, b, c0) or of its own points. The constant of points is where their first piece
# meets 0 MW, and none where that is below 0, as PowerSystems splits them.
_constant_term(c::NTuple{3, Float64}) = c[3]
_energy_cost(c::NTuple{3, Float64}, p::Float64) = c[1] * p^2 + c[2] * p
function _constant_term(points::Vector{NTuple{2, Float64}})
    (p1, c1), (p2, c2) = points[1], points[2]
    return max(0.0, c1 - (c2 - c1) / (p2 - p1) * p1)
end
function _energy_cost(points::Vector{NTuple{2, Float64}}, p::Float64)
    lines = zip(points[1:(end - 1)], points[2:end])
    whole = maximum(c1 + (c2 - c1) / (p2 - p1) * (p - p1) for ((p1, c1), (p2, c2)) in lines)
    return whole - _constant_term(points)
end

# A fresh folder for one PowerSimulations build, inside the session's scratch
# folder (spec section 12: an engine writes only there), never the system's
# temporary directory. `_in_run_dir` removes it once the operation has read
# its results, whether it succeeded or not; `cleanup = true` is the fallback
# when Julia exits first.
_run_dir(s::TS.Session, prefix::AbstractString) =
    mktempdir(s.scratch; prefix = prefix * "-", cleanup = true)

# Call `f` with a fresh run folder and remove the folder afterwards. A folder
# that cannot be removed (a file still held open on Windows) is left to the
# `cleanup` of `_run_dir` and logged at debug level; it never fails the call.
function _in_run_dir(f, s::TS.Session, prefix::AbstractString)
    dir = _run_dir(s, prefix)
    try
        return f(dir)
    finally
        try
            rm(dir; recursive = true, force = true)
        catch e
            @debug "the run folder could not be removed" dir exception = e
        end
    end
end

# The copy of the session's System an operation works on. The profiles of the case are taken
# off it: every operation gives its loads the profile it was asked for, by the same name. A
# connected part has one reference bus here, whose angle is all it gives.
function _copy_without_series(s::TS.Session)
    sys = TS._case_copy(s)
    PSY.clear_time_series!(sys)
    return TS._keep_one_reference!(s, sys)
end

# Take off the ramp limit of every unit whose rate is zero: a unit that could not move at all
# would be held at its output of the period before, and a rate of zero is a rate not known.
function _no_ramp_of_zero!(sys)
    for g in PSY.get_components(PSY.ThermalStandard, sys)
        limits = PSY.get_ramp_limits(g)
        limits === nothing || min(limits.up, limits.down) > 0.0 || PSY.set_ramp_limits!(g, nothing)
    end
    return nothing
end

# Label every thermal generator's cost curve as being in natural units, so
# that the objective is the true cost in $/h of power in MW. PowerSystems
# reads a MATPOWER gencost model 2 row as QuadraticCurve(a, b, c) with the
# file's own numbers ($/MW^2h, $/MWh, $/h) but labels the curve with a per
# unit system, and PowerSimulations then evaluates it on power in per unit:
# the quadratic term weighs base_mva times too lightly against the linear
# one, and the dispatch is not the MATPOWER optimum. Labelled NATURAL_UNITS,
# PowerSimulations converts the curve itself, whatever the generator's base;
# a trial on this environment with costs 0.1 P^2 + 10 P and 0.1 P^2 + 20 P
# meeting 150 MW gave 100 MW and 50 MW at 3250 $/h, with the second
# generator's base at 100 or 200 MVA, where SYSTEM_BASE and DEVICE_BASE both
# gave 150 MW and 0 MW.
function _costs_in_natural_units!(sys)
    for g in PSY.get_components(PSY.ThermalStandard, sys)
        coefficients = _curve_coefficients(g)
        coefficients === nothing && continue
        a, b, c = coefficients
        cost = PSY.get_operation_cost(g)
        old = PSY.get_variable(cost)
        PSY.set_variable!(
            cost,
            PSY.CostCurve(
                PSY.QuadraticCurve(a, b, c),
                PSY.UnitSystem.NATURAL_UNITS,
                PSY.get_vom_cost(old),
            ),
        )
    end
    return nothing
end

# The variable of a name, or nothing when the results do not hold it.
function _read_variable_or_nothing(res, name::AbstractString)
    String(name) in [String(n) for n in PSI.list_variable_names(res)] || return nothing
    return PSI.read_variable(res, name)
end

# What `_network_as_modelled!` put into a copy: `far` has the name of the second part of a
# split circuit by the name of the circuit, `stubs` the branches that stand for the shunts,
# each with the name of the branch the shunt is a part of and the end it is at (an empty name
# for a shunt of the case), `buses` the numbers of the buses added for both.
struct Added
    far::Dict{String, String}
    stubs::Dict{String, Tuple{String, Symbol}}
    buses::Set{Int}
end

_out_of_service(sys) =
    [br for br in PSY.get_components(PARALLEL_KINDS, sys) if !PSY.get_available(br)]

# The AC quantities of the solved model: bus voltages and angles, generator
# reactive power, branch flows at both ends and the losses. The variables are
# read from the optimization results, not from a power flow solved again. The
# variable keys are the ones a trial on this environment (PowerSimulations
# 0.34.2, ACPPowerModel) listed: VoltageAngle__ACBus and
# VoltageMagnitude__ACBus for the buses, ReactivePowerVariable__ThermalStandard
# for the generators, and FlowActivePowerFromToVariable__Line and its three
# counterparts (ToFrom, ReactivePowerFromTo, ReactivePowerToFrom) per branch
# type, the same four for __Transformer2W and __TapTransformer. A circuit that was split
# (`_split_parallel!`) is one row again, and what the shunts draw is the last value of the
# answer, in MW.
function _ac_quantities(res, sys, added::Added)
    names = Set(String(n) for n in PSI.list_variable_names(res))

    buses = Any[]
    if "VoltageMagnitude__ACBus" in names && "VoltageAngle__ACBus" in names
        magnitudes = PSI.read_variable(res, "VoltageMagnitude__ACBus")
        angles = PSI.read_variable(res, "VoltageAngle__ACBus")
        angle_of = Dict(String(row[:name]) => Float64(row[:value]) for row in eachrow(angles))
        for row in eachrow(magnitudes)
            name = String(row[:name])
            bus = PSY.get_component(PSY.ACBus, sys, name)
            (bus === nothing || PSY.get_number(bus) in added.buses) && continue
            push!(buses, (
                name = name,
                bus = PSY.get_number(bus),
                v_pu = Float64(row[:value]),
                angle_rad = get(angle_of, name, 0.0),
            ))
        end
    else
        throw(ErrorException("the AC results hold no bus voltage variables"))
    end
    sort!(buses; by = x -> x.bus)

    # Generator reactive power, matched to the dispatch rows by name.
    q_of = Dict{String, Float64}()
    if "ReactivePowerVariable__ThermalStandard" in names
        for row in eachrow(PSI.read_variable(res, "ReactivePowerVariable__ThermalStandard"))
            q_of[String(row[:name])] = Float64(row[:value])
        end
    end

    # Every branch type the results hold the four flows of: Line,
    # Transformer2W (a MATPOWER branch whose ratio is exactly 1.0, or 0 with a
    # shift of 0 marked a transformer), TapTransformer and any other the
    # template models. The type is read off the variable key's suffix.
    branch_types = Any[]
    for name in names
        m = match(r"^FlowActivePowerFromToVariable__(\w+)$", name)
        m === nothing && continue
        tag = String(m.captures[1])
        isdefined(PSY, Symbol(tag)) || continue
        T = getfield(PSY, Symbol(tag))
        T isa Type && T <: PSY.ACBranch || continue
        push!(branch_types, (T, tag))
    end
    sort!(branch_types; by = last)

    # What enters each end of each branch, by name: P and Q at `from`, P and Q at `to`.
    ends = Dict{String, NTuple{4, Float64}}()
    component = Dict{String, Any}()
    for (T, tag) in branch_types
        keys = (
            "FlowActivePowerFromToVariable__$(tag)",
            "FlowReactivePowerFromToVariable__$(tag)",
            "FlowActivePowerToFromVariable__$(tag)",
            "FlowReactivePowerToFromVariable__$(tag)",
        )
        all(k -> k in names, keys) || continue
        of = [
            Dict(String(row[:name]) => Float64(row[:value]) for row in eachrow(PSI.read_variable(res, k)))
            for k in keys
        ]
        for name in Base.keys(of[1])
            br = PSY.get_component(T, sys, name)
            br === nothing && continue
            component[name] = br
            ends[name] = ntuple(k -> get(of[k], name, 0.0), 4)
        end
    end

    branches = Any[]
    total_losses_mw = 0.0
    total_shunt_mw = 0.0
    second_parts = Set(values(added.far))
    # What the adapter put at a bus for a branch is the branch's own.
    own = Dict((name, side) => ends[stub][1:2] for (stub, (name, side)) in added.stubs if !isempty(name))
    for (name, (pf, qf, pt, qt)) in ends
        if haskey(added.stubs, name)
            isempty(added.stubs[name][1]) && (total_shunt_mw += pf + pt)
            continue
        end
        name in second_parts && continue
        f, t = TS._arc_numbers(component[name])
        if haskey(added.far, name)
            _, _, pt, qt = ends[added.far[name]]
            _, t = TS._arc_numbers(component[added.far[name]])
        end
        (pf, qf), (pt, qt) = (pf, qf) .+ get(own, (name, :from), (0.0, 0.0)), (pt, qt) .+ get(own, (name, :to), (0.0, 0.0))
        total_losses_mw += pf + pt
        push!(branches, (
            name = name,
            from = f,
            to = t,
            ckt = TS._branch_ckt(name),
            p_from_mw = pf,
            q_from_mvar = qf,
            p_to_mw = pt,
            q_to_mvar = qt,
            losses_mw = pf + pt,
            losses_mvar = qf + qt,
        ))
    end
    # A branch out of service is no part of the model and carries nothing.
    for br in _out_of_service(sys)
        f, t = TS._arc_numbers(br)
        name = PSY.get_name(br)
        push!(branches, (
            name = name, from = f, to = t, ckt = TS._branch_ckt(name), p_from_mw = 0.0,
            q_from_mvar = 0.0, p_to_mw = 0.0, q_to_mvar = 0.0, losses_mw = 0.0, losses_mvar = 0.0,
        ))
    end
    sort!(branches; by = x -> (x.from, x.to, x.ckt, x.name))
    return buses, branches, q_of, total_losses_mw, total_shunt_mw
end

# The branches PowerSimulations' network models take two of for one: it holds circuits
# between the same two buses as one branch, whose rating is that of a single circuit and
# whose flow has no circuit's name.
const PARALLEL_KINDS = Union{
    PSY.Line, PSY.MonitoredLine, PSY.Transformer2W, PSY.TapTransformer, PSY.PhaseShiftingTransformer,
}

# The angle in rad across a part of a split circuit, whose own limit the first circuit holds.
const OPEN_ANGLE = 2 * pi

function _add_bus!(sys, added::Added, name::AbstractString, base_voltage)
    number = 1 + maximum(PSY.get_number(b) for b in PSY.get_components(PSY.ACBus, sys))
    bus = PSY.ACBus(;
        number = number, name = "$(name)-$(number)", available = true,
        bustype = PSY.ACBusTypes.PQ, angle = 0.0, magnitude = 1.0,
        # An unloaded end follows its neighbour, so its own limits must never hold.
        voltage_limits = (min = 0.0, max = 5.0), base_voltage = base_voltage,
    )
    PSY.add_component!(sys, bus)
    push!(added.buses, number)
    return bus
end

function _add_arc!(sys, from, to)
    arc = PSY.Arc(; from = from, to = to)
    PSY.add_component!(sys, arc)
    return arc
end

# A second component like `br`, with the fields given in place of its own.
function _like(br::T; changed...) where {T}
    kept = Dict{Symbol, Any}(
        f => getfield(br, f) for f in fieldnames(T) if f ∉ (:internal, :services, :ext)
    )
    return T(; merge(kept, Dict{Symbol, Any}(changed))...)
end

# Every circuit but the first between two buses is made two halves with a bus between them:
# the same admittance between the same two buses, and a branch of its own to
# PowerSimulations, with its own flow and its own rating. Each half has the root of the ratio of
# a transformer: with the whole of it on one, the halves would not add up to 1 / (x ratio) in a
# DC network, where the bus between them is at 1 pu like any other. DCPPowerModel reads no ratio,
# and two equal halves add up there.
function _split_parallel!(sys, added::Added, network)
    pairs = Dict{Tuple{Int, Int}, Vector{Any}}()
    for br in PSY.get_components(PARALLEL_KINDS, sys)
        PSY.get_available(br) && push!(get!(pairs, minmax(TS._arc_numbers(br)...), Any[]), br)
    end
    for group in values(pairs)
        length(group) > 1 || continue
        # A line first, since only a line has limits of its angle.
        sort!(group; by = br -> (!TS._is_line(br), PSY.get_name(br)))
        first_one = group[1]
        for br in group[2:end]
            if TS._is_line(br) && TS._is_line(first_one)
                own = br.angle_limits
                same_way = TS._arc_numbers(br) == TS._arc_numbers(first_one)
                same_way || (own = (min = -own.max, max = -own.min))
                held = first_one.angle_limits
                first_one.angle_limits = (min = max(held.min, own.min), max = min(held.max, own.max))
            end
            name = PSY.get_name(br)
            arc = PSY.get_arc(br)
            middle = _add_bus!(sys, added, "between-$(name)", PSY.get_base_voltage(PSY.get_to(arc)))
            ratio = network == PSI.DCPPowerModel ? 1.0 : sqrt(TS._tap(br))
            # What the far half has of the impedance, and what the near one has, which is told on
            # the other side of the far ratio. With a ratio of 1 each is a half.
            of_far, of_near = ratio / (1 + ratio), ratio^2 / (1 + ratio)
            changed = Dict{Symbol, Any}(
                :name => "$(name)-far", :arc => _add_arc!(sys, middle, PSY.get_to(arc)),
                :r => br.r * of_far, :x => br.x * of_far,
            )
            if TS._is_line(br)
                merge!(changed, Dict{Symbol, Any}(
                    :b => (from = 0.0, to = br.b.to), :g => (from = 0.0, to = br.g.to),
                    :angle_limits => (min = -OPEN_ANGLE, max = OPEN_ANGLE),
                ))
            else
                changed[:primary_shunt] = 0.0im
                hasproperty(br, :tap) && (changed[:tap] = ratio)
                hasproperty(br, :α) && (changed[:α] = 0.0)
            end
            far = _like(br; changed...)
            br.arc = _add_arc!(sys, PSY.get_from(arc), middle)
            br.r, br.x = br.r * of_near, br.x * of_near
            hasproperty(br, :tap) && (br.tap = ratio)
            if TS._is_line(br)
                br.b = (from = br.b.from, to = 0.0)
                br.g = (from = br.g.from, to = 0.0)
                br.angle_limits = (min = -OPEN_ANGLE, max = OPEN_ANGLE)
            end
            PSY.add_component!(sys, far)
            added.far[name] = PSY.get_name(far)
        end
    end
    return nothing
end

# PowerSimulations' AC model hands PowerModels an empty shunt table and has no device model
# for a shunt, and what a transformer draws at its first side it does hand over. Each shunt
# is therefore put on a transformer that leads to an unloaded bus, which draws the shunt's
# power at the shunt's bus and carries nothing. `part_of` has the branch each shunt of the
# adapter is a part of, by the name of the shunt.
function _shunts_as_branches!(sys, added::Added, part_of)
    base_mva = PSY.get_base_power(sys)
    for T in (PSY.FixedAdmittance, PSY.SwitchedAdmittance), c in collect(PSY.get_components(T, sys))
        PSY.get_available(c) || continue
        y = ComplexF64(PSY.get_Y(c))
        iszero(y) && continue
        bus = PSY.get_bus(c)
        stub = _add_bus!(sys, added, "shunt-$(PSY.get_name(c))", PSY.get_base_voltage(bus))
        name = PSY.get_name(stub)
        PSY.add_component!(sys, PSY.Transformer2W(;
            name = name, available = true, active_power_flow = 0.0, reactive_power_flow = 0.0,
            arc = _add_arc!(sys, bus, stub), r = 0.0, x = 0.1, primary_shunt = y,
            rating = TS.UNRATED_PU, base_power = base_mva,
        ))
        side = startswith(PSY.get_name(c), "earth-from-") ? :from : :to
        added.stubs[name] = (get(part_of, PSY.get_name(c), ""), side)
    end
    return nothing
end

# Make the copy `sys` a network PowerSimulations models as it is: circuits in parallel apart
# from one another and, for the AC equations, the bus shunts on branches.
function _network_as_modelled!(sys, network)
    added = Added(Dict{String, String}(), Dict{String, Tuple{String, Symbol}}(), Set{Int}())
    network == PSI.CopperPlatePowerModel && return added
    if network != PSI.ACPPowerModel
        # Every network model of PowerSimulations reads the voltage limits of a bus, and stops
        # at one without. A network without voltages makes no use of them.
        for bus in PSY.get_components(b -> PSY.get_voltage_limits(b) === nothing, PSY.ACBus, sys)
            PSY.set_voltage_limits!(bus, (min = 0.0, max = 2.0))
        end
    else
        # PowerSimulations hands over a line without its conductance.
        TS._losses_as_shunts!(sys, PSY.get_components(TS._is_line, PSY.ACBranch, sys))
    end
    # Read before a split takes a circuit off one of its buses.
    part_of = Dict{String, String}()
    for c in PSY.get_components(TS._adapter_shunt, PSY.FixedAdmittance, sys)
        br = TS._charged_branch(sys, c)
        br === nothing || (part_of[PSY.get_name(c)] = PSY.get_name(br))
    end
    _split_parallel!(sys, added, network)
    network == PSI.ACPPowerModel || return added
    # PowerModels has what a transformer draws behind the ratio, where PowerSystems has it before.
    for br in PSY.get_components(PSY.TwoWindingTransformer, sys)
        br.primary_shunt *= TS._tap(br)^2
    end
    _shunts_as_branches!(sys, added, part_of)
    return added
end

# In a linear network, which has every voltage at 1 pu, a shunt is a load of its conductance.
# What a branch loses to earth is no part of it, as the losses in its series part are none.
# The names of the loads added.
function _shunts_as_loads!(sys)
    base_mva = PSY.get_base_power(sys)
    names = Set{String}()
    for T in (PSY.FixedAdmittance, PSY.SwitchedAdmittance), c in collect(PSY.get_components(T, sys))
        g = PSY.get_available(c) && !TS._adapter_shunt(c) ? Float64(real(PSY.get_Y(c))) : 0.0
        g == 0.0 && continue
        name = "shunt-$(PSY.get_name(c))"
        PSY.add_component!(sys, PSY.PowerLoad(;
            name = name, available = true, bus = PSY.get_bus(c), active_power = g,
            reactive_power = 0.0, base_power = base_mva, max_active_power = g,
            max_reactive_power = 0.0,
        ))
        push!(names, name)
    end
    return names
end

# What the loads of a copy draw at a load factor of 1 and what the ones that stand for its shunts
# (`shunts`, by name) draw at every hour, in MW.
function _drawn_mw(sys, shunts)
    base_mva = PSY.get_base_power(sys)
    of_loads, of_shunts = 0.0, 0.0
    PSY.with_units_base(sys, PSY.UnitSystem.SYSTEM_BASE) do
        for T in (PSY.PowerLoad, PSY.StandardLoad), l in PSY.get_components(PSY.get_available, T, sys)
            p_mw = PSY.get_max_active_power(l) * base_mva
            PSY.get_name(l) in shunts ? (of_shunts += p_mw) : (of_loads += p_mw)
        end
    end
    return of_loads, of_shunts
end

# What a study over several periods says of the shunts, which its load profile leaves alone.
function _said_of_shunts(drawn_mw)
    drawn_mw == 0.0 && return Dict{String, Any}[]
    text = "the shunts draw $(round(drawn_mw; digits = 4)) MW at 1 pu in every period, which the units give beside the loads"
    return [Dict{String, Any}("level" => "info", "text" => text)]
end

# Make every load of parts of a copy one of a power, which is all the AC model of
# PowerSimulations has for a load. Each draws what its parts add up to at 1 pu, and the answer
# is the names of the ones whose power would go with the voltage.
function _loads_as_power!(sys)
    base_mva = PSY.get_base_power(sys)
    fell = String[]
    PSY.with_units_base(sys, PSY.UnitSystem.SYSTEM_BASE) do
        for l in collect(PSY.get_components(PSY.StandardLoad, sys))
            moving = (
                PSY.get_impedance_active_power(l), PSY.get_impedance_reactive_power(l),
                PSY.get_current_active_power(l), PSY.get_current_reactive_power(l),
            )
            p = PSY.get_constant_active_power(l) + moving[1] + moving[3]
            q = PSY.get_constant_reactive_power(l) + moving[2] + moving[4]
            PSY.get_available(l) && any(!iszero, moving) && push!(fell, PSY.get_name(l))
            made = PSY.PowerLoad(;
                name = PSY.get_name(l), available = PSY.get_available(l), bus = PSY.get_bus(l),
                active_power = p, reactive_power = q, base_power = base_mva,
                max_active_power = p, max_reactive_power = q,
            )
            PSY.remove_component!(sys, l)
            PSY.add_component!(sys, made)
        end
    end
    return sort!(fell)
end

# Whether the dc model's admittance of a branch, x / (r^2 + x^2) with no ratio, is another
# than that of a DC power flow, 1 / (x * ratio), for any branch in service.
_own_susceptance(sys) = any(
    PSY.get_available(br) && (br.r != 0.0 || TS._tap(br) != 1.0) for
    br in PSY.get_components(PARALLEL_KINDS, sys)
)

# The network model for the phase shifters in service: the dc one that has their angle in
# place of the one that has not, and none for the shift factors, which are refused.
function _with_shifters(sys, network)
    shifters = sort!([
        PSY.get_name(br) for br in PSY.get_components(PSY.PhaseShiftingTransformer, sys) if
        PSY.get_available(br) && PSY.get_α(br) != 0.0
    ])
    isempty(shifters) && return network
    network == PSI.DCPPowerModel && return ShiftedDC
    network == PSI.PTDFPowerModel || return network
    throw(ErrorException(
        "the ptdf network model has no angle of a phase shifter, which the case has in service: " *
        join(shifters, ", ") * "; the dc model has",
    ))
end

# PowerSimulations 0.34 looks at the range of a model's numbers before it solves it,
# only to warn of one over 1e9, and its warning cannot be written: it is handed the
# constraint with its index where it takes the constraint, throws a MethodError, and the
# solve fails. A branch without a rating (5e5 pu, squared in an AC network) is such a
# range, and so is a large case with small coefficients, so the look is left out.
const CHECK_NUMERICAL_BOUNDS = false

# PowerSystems' check of each component reads the nominal voltage of the buses, and a case can be
# without it: it stops there. It also puts a rating worked out of the impedance in the place of
# one it takes to be too high. What a study needs of a case is checked in Python.
const CHECK_COMPONENTS = false

# The first error PowerSimulations wrote in the logs of a run that failed, with the exception it
# gives for it, or `status` where it wrote none. It keeps its errors to those files.
function _first_error(dir::AbstractString, status)::String
    for (folder, _, files) in walkdir(dir), file in sort(files)
        endswith(file, ".log") || continue
        lines = [strip(line, ['┌', '│', '└', '[', ' ']) for line in eachline(joinpath(folder, file))]
        at = findfirst(startswith("Error: "), lines)
        at === nothing && continue
        told = chopprefix(lines[at], "Error: ")
        cause = findnext(startswith("exception ="), lines, at)
        cause === nothing && return told
        why = _exception_alone(chopprefix(lines[cause], "exception ="))
        return TS._scrub("$(told): $(why)", (joinpath(dir, "x"),))
    end
    return string(status)
end

# Whether the solver of a model that was built found that nothing meets its limits.
"""
Let every generator of a built model go down to its own lower limit where that is below zero.

PowerSimulations bounds the output of a thermal unit at zero unless the unit must run, on top of
the constraint that has the unit's limits. A grid connection that can export and a battery that
can charge, which the case has as generators with a negative lower limit, were held at zero.
A unit that is off stays at zero: the constraint multiplies the limit by its commitment.
"""
function _let_go_below_zero!(model, sys)
    for (key, outputs) in PSI.get_variables(PSI.get_optimization_container(model))
        PSI.get_entry_type(key) <: PSI.ActivePowerVariable || continue
        T = PSI.get_component_type(key)
        T <: PSY.ThermalGen || continue
        for name in axes(outputs, 1)
            # The model is per unit of the system base, whatever units the system answers in.
            low = PSY.with_units_base(sys, PSY.UnitSystem.SYSTEM_BASE) do
                PSY.get_active_power_limits(PSY.get_component(T, sys, name)).min
            end
            low < 0.0 || continue
            foreach(t -> PSI.JuMP.set_lower_bound(outputs[name, t], low), axes(outputs, 2))
        end
    end
    return
end

_has_no_solution(model) = PSI.JuMP.termination_status(PSI.get_jump_model(model)) in
    (PSI.JuMP.INFEASIBLE, PSI.JuMP.LOCALLY_INFEASIBLE, PSI.JuMP.INFEASIBLE_OR_UNBOUNDED)

# The number of the bus a slack of the balance stands at, by which PowerSimulations names it.
# `nothing` for the balance of a whole network, which it names by the reference bus.
_bus_number(variable::AbstractString, element::AbstractString) =
    endswith(variable, "__ACBus") ? tryparse(Int, element) : nothing

# Why the solver of a model that was built gave no answer.
function _why_unsolved(model, status)::String
    _has_no_solution(model) ||
        return "the solver ended with $(PSI.JuMP.termination_status(PSI.get_jump_model(model))) ($(status))"
    return "nothing the units can give meets the load of every part of the network within the " *
           "limits of the units, the branches and the voltages"
end

# An exception as a log file has it, `(MethodError(f, (1,), 0x9e44), Union{Ptr{Nothing}, ...}[...])`,
# without the addresses that follow it, or its text where it is one.
function _exception_alone(written::AbstractString)::String
    alone = first(split(written, r", (Union\{Ptr|Ptr\{Nothing|Base\.StackTraces)"; limit = 2))
    alone = replace(strip(alone), r"^\(" => "", r", 0x[0-9a-f]+(?=\)$)" => "")
    text = match(r"^[\w.]+\(\"(.*)\"\)$", alone)
    return text === nothing ? alone : text[1]
end

# A unit without a reactive range can give any reactive power, which PowerSimulations' AC model
# has no word for: it reads the two ends of the range of every unit.
function _any_reactive_power!(sys)
    for g in PSY.get_components(TS._is_generator, PSY.StaticInjection, sys)
        applicable(PSY.get_reactive_power_limits, g) || continue
        PSY.get_reactive_power_limits(g) === nothing || continue
        PSY.set_reactive_power_limits!(g, (min = -TS.ANY_POWER, max = TS.ANY_POWER))
    end
    return nothing
end

"""
    dispatch_json(s::TS.Session; network_model, duals = false, voltage_limits_json = nothing) -> String

Solve the one-period economic dispatch of the loaded case. `network_model` is
"copper_plate", "dc", "ptdf" or "ac". The system is deep-copied first: the
one-step forecast every load needs, the relabelled cost curves and the ramp
limits taken off (one period has nothing to ramp from) go to the copy, never
to the session's system. The cost curves are labelled as natural units on the
copy so that the objective is the true cost in \$/h of power in MW (see
`_costs_in_natural_units!`). The linear models solve with HiGHS; the AC model
holds the full AC power flow equations and solves with Ipopt.

The answer carries `objective_check_per_h`, the cost of the dispatch as
MATPOWER counts it: a * P^2 + b * P + c0 of every dispatched generator, from
the dispatch in MW and the file's own coefficients, the constant term c0
included for every unit, since in a dispatch every available unit is on.
`fixed_per_h` is the sum of those c0. `objective_per_h` is the solver's
objective, in \$/h, which has no constant term: PowerSystems keeps c0 out of
the curve (in ThermalGenerationCost.fixed) and PowerSimulations' dispatch
formulation charges `fixed` only through a commitment variable, which a
dispatch has none of. So `objective_per_h + fixed_per_h` equals
`objective_check_per_h` to solver tolerance. `generators`
lists every dispatched generator with its bus, id and MW. With
`network_model = "ac"` the answer also carries `buses` (voltage in pu and
angle in radians per bus), `branches` (P and Q at both ends and the losses,
in MW and MVAr), each generator's `q_mvar`, and `total_losses_mw`; the load
balance is dispatch against load plus losses, since the AC model is not
lossless, and what the bus shunts draw (`total_shunt_mw`). Circuits in parallel and bus
shunts are put into the copy in the form PowerSimulations models
(`_network_as_modelled!`), and the answer names none of that. `slacks` lists every
slack variable whose value is past 1e-6 MW (spec section 13: slack variables
always read back and reported when non-zero). `duals` and `prices` are empty
unless `duals` is true: the duals of the balance, of every bus for dc and ac
and of the whole network for copper_plate and ptdf, as PowerSimulations has
them, and the price at each bus in \$/MWh, which ptdf does not give. `flows` has
the MW of every branch of the dc model, as that model works them out.
The build's folder under the session's scratch folder is removed before
the answer is returned.

Throws an `ArgumentError` for a network model it does not know, an
`ErrorException` with the no-cost-data message when no generator of the case
has cost data, and an `ErrorException` whose first line is the status when
the build or the solve does not succeed.

`voltage_limits_json` is a JSON list of `[bus number, lowest, highest]` in per
unit, one row for every bus: the limits an AC network is held to. They replace
those of the System, since PowerSystems' reader makes up limits for a bus whose
file gives none.
"""
function dispatch_json(
    s::TS.Session;
    network_model::AbstractString,
    duals::Bool = false,
    voltage_limits_json::Union{Nothing, AbstractString} = nothing,
)::String
    network = _network_model(network_model)
    return _in_run_dir(s, "ed") do dir
        _dispatch_json(s, dir, network, network_model, duals, voltage_limits_json)
    end
end

# Give every bus of `sys` the voltage limits of the list, and refuse a list
# that leaves one out.
function _set_voltage_limits!(sys, voltage_limits_json::AbstractString)
    limits = Dict(Int(row[1]) => (min = Float64(row[2]), max = Float64(row[3])) for row in JSON3.read(voltage_limits_json))
    for bus in PSY.get_components(PSY.ACBus, sys)
        number = PSY.get_number(bus)
        haskey(limits, number) || throw(ArgumentError("no voltage limits are given for bus $(number)"))
        PSY.set_voltage_limits!(bus, limits[number])
    end
    return nothing
end

function _dispatch_json(
    s::TS.Session,
    dir::AbstractString,
    network,
    network_model::AbstractString,
    duals::Bool,
    voltage_limits_json::Union{Nothing, AbstractString},
)::String
    sys = _copy_without_series(s)
    voltage_limits_json === nothing || _set_voltage_limits!(sys, voltage_limits_json)
    network = _with_shifters(sys, network)
    added = _network_as_modelled!(sys, network)
    shunt_loads = network == PSI.ACPPowerModel ? Set{String}() : _shunts_as_loads!(sys)
    of_voltage = network == PSI.ACPPowerModel ? _loads_as_power!(sys) : String[]
    network == PSI.ACPPowerModel && _any_reactive_power!(sys)
    base_mva = PSY.get_base_power(sys)
    costs = _costs_by_name(sys)

    # Refuse a case without cost data: the check the probe's output supports
    # (a MATPOWER case without gencost gives generators with zero or missing
    # cost).
    has_cost = any(!isnothing, values(costs))
    has_cost || throw(ErrorException(NO_COST_DATA))

    # The one-step forecast every load needs, on the copy (the probe's
    # pattern; both calls mutate the system).
    resolution = Hour(1)
    t0 = DateTime("2026-01-01T00:00:00")
    for T in (PSY.PowerLoad, PSY.StandardLoad)
        for l in collect(PSY.get_components(T, sys))
            data = PSY.TimeSeries.TimeArray([t0, t0 + resolution], [1.0, 1.0])
            ts = PSY.SingleTimeSeries(;
                name = "max_active_power",
                data = data,
                scaling_factor_multiplier = PSY.get_max_active_power,
            )
            PSY.add_time_series!(sys, l, ts)
        end
    end
    PSY.transform_single_time_series!(sys, Hour(1), Hour(1))

    _costs_in_natural_units!(sys)
    # One period has no period before it to ramp from: without this the
    # model holds each generator within its ramp of the output the file
    # stores, and a MATPOWER file's ramp columns of 0 (no data) pin every
    # generator there, which makes the problem infeasible.
    for g in PSY.get_components(PSY.ThermalStandard, sys)
        PSY.set_ramp_limits!(g, nothing)
    end

    logger = TS._NoteLogger()
    res = Logging.with_logger(logger) do
        # The keyword is `network`: the template takes any keyword and keeps
        # the copper plate for one it does not know, so the model is checked.
        template = PSI.template_economic_dispatch(;
            network = PSI.NetworkModel(
                network;
                duals = duals ? _balance_constraints(network) : DataType[],
            ),
        )
        PSI.get_network_model(template) isa PSI.NetworkModel{network} || throw(
            ErrorException("economic dispatch was built without the $(network_model) network model"),
        )
        # The template models PowerLoad alone; a case read from PSS/E holds
        # StandardLoad, which would otherwise be left out of the balance.
        PSI.set_device_model!(template, PSY.StandardLoad, PSI.StaticPowerLoad)
        # Nor has it a phase shifter, which it would leave out of the network.
        PSI.set_device_model!(template, PSY.PhaseShiftingTransformer, PSI.StaticBranch)
        optimizers = _optimizers_for(network)
        for (n, optimizer) in enumerate(optimizers)
            model = PSI.DecisionModel(
                template,
                sys;
                optimizer = optimizer,
                horizon = Hour(1),
                name = "tensa_ed",
                store_variable_names = true,
                check_numerical_bounds = CHECK_NUMERICAL_BOUNDS,
                check_components = CHECK_COMPONENTS,
            )
            # Spec section 12: simulation files only under the session's scratch.
            out = n == 1 ? dir : mkpath(joinpath(dir, "again"))
            built = PSI.build!(model; output_dir = out)
            built == PSI.ModelBuildStatus.BUILT || throw(
                ErrorException("economic dispatch did not build: $(_first_error(out, built))"),
            )
            _let_go_below_zero!(model, sys)
            solved = PSI.solve!(model)
            if solved == PSI.RunStatus.SUCCESSFULLY_FINALIZED
                n == 1 || push!(logger.records, (
                    Logging.Info,
                    "HiGHS stopped on the quadratic costs of this case with an error, so Ipopt solved it",
                ))
                return PSI.OptimizationProblemResults(model)
            end
            _has_no_solution(model) || n == length(optimizers) || (empty!(logger.records); continue)
            throw(ErrorException("economic dispatch did not solve: $(_why_unsolved(model, solved))"))
        end
    end
    notes = [
        Dict{String, Any}("level" => TS._level_name(l), "text" => TS._scrub(t, (joinpath(s.scratch, "x"),))) for
        (l, t) in logger.records
    ]

    if !isempty(of_voltage)
        push!(notes, Dict{String, Any}(
            "level" => "warning",
            "text" => "PowerSimulations has no load whose power goes with the voltage, so these " *
                      "draw their power at 1 pu whatever the voltage is: " * join(of_voltage, ", "),
        ))
    end
    if network == PSI.DCPPowerModel && _own_susceptance(sys)
        push!(notes, Dict{String, Any}(
            "level" => "info",
            "text" => "The dc network of PowerSimulations takes x / (r^2 + x^2) for a branch and " *
                      "leaves its ratio out, where a DC power flow has 1 / (x * ratio), so a line " *
                      "at its limit and the cost can come out a little apart from it.",
        ))
    end

    objective_per_h = PSI.get_objective_value(res)

    # The dispatch, in MW: the variable values are in MW (the probe's 38.0323
    # for gen-2 against a 2.59 pu load on a 100 MVA base).
    generators = Any[]
    total_dispatch_mw = 0.0
    variable = PSI.read_variable(res, "ActivePowerVariable__ThermalStandard")
    for row in eachrow(variable)
        name = String(row[:name])
        g = PSY.get_component(PSY.ThermalStandard, sys, name)
        bus = PSY.get_number(PSY.get_bus(g))
        p_mw = Float64(row[:value])
        total_dispatch_mw += p_mw
        push!(generators, (
            name = name,
            bus = bus,
            id = TS._generator_id(name, bus),
            p_mw = p_mw,
        ))
    end
    sort!(generators; by = x -> (x.bus, x.id, x.name))

    # The AC quantities, only for the AC model: bus voltages and angles,
    # generator reactive power, branch flows and losses. The linear models'
    # answers are unchanged, field for field.
    is_ac = network == PSI.ACPPowerModel
    buses = Any[]
    branches = Any[]
    total_losses_mw = 0.0
    total_shunt_mw = 0.0
    if is_ac
        buses, branches, q_of, total_losses_mw, total_shunt_mw = _ac_quantities(res, sys, added)
        generators = [
            merge(row, (q_mvar = get(q_of, row.name, 0.0),)) for row in generators
        ]
    end

    # The cost recomputed from the dispatch in MW and the file's own
    # coefficients, as MATPOWER counts it: a * P_mw^2 + b * P_mw + c0 of every
    # dispatched unit (every available unit is on in a dispatch).
    objective_check_per_h = 0.0
    fixed_per_h = 0.0
    for row in generators
        coefficients = get(costs, row.name, nothing)
        coefficients === nothing && continue
        c0 = _constant_term(coefficients)
        objective_check_per_h += _energy_cost(coefficients, row.p_mw) + c0
        fixed_per_h += c0
    end

    duals_list = Any[]
    if duals
        for dual_name in PSI.list_dual_names(res)
            rows = Any[]
            for row in eachrow(PSI.read_dual(res, dual_name))
                push!(rows, (element = string(row[:name]), value = Float64(row[:value])))
            end
            push!(duals_list, (name = String(dual_name), rows = rows))
        end
    end

    # The price at each bus, in $/MWh: what the balance of the bus, which
    # PowerSimulations writes in per unit as what goes in less what goes out,
    # is worth. The ptdf model has no balance of each bus and so gives none.
    prices = Any[]
    if duals && network <: Union{DCNetwork, PSI.ACPPowerModel}
        for row in eachrow(PSI.read_dual(res, "NodalBalanceActiveConstraint__ACBus"))
            bus = PSY.get_component(PSY.ACBus, sys, String(row[:name]))
            PSY.get_number(bus) in added.buses && continue
            push!(prices, (bus = PSY.get_number(bus), price = -Float64(row[:value]) / base_mva))
        end
    elseif duals && network == PSI.CopperPlatePowerModel
        balance = PSI.read_dual(res, "CopperPlateBalanceConstraint__System")
        price = Float64(only(eachrow(balance))[:value]) / base_mva
        for bus in PSY.get_components(PSY.ACBus, sys)
            push!(prices, (bus = PSY.get_number(bus), price = price))
        end
    end
    sort!(prices; by = x -> x.bus)

    # The flows of the dc model as its own equations have them, in MW. A power flow solved again
    # with the same outputs gives others where the model is DCPPowerModel, which takes
    # x / (r^2 + x^2) for a branch and leaves its ratio out.
    second_parts = Set(values(added.far))
    flows = Any[]
    if network <: DCNetwork
        for name in PSI.list_variable_names(res)
            startswith(String(name), "FlowActivePowerVariable__") || continue
            for row in eachrow(PSI.read_variable(res, String(name)))
                String(row[:name]) in second_parts && continue
                push!(flows, (name = String(row[:name]), p_mw = Float64(row[:value])))
            end
        end
        append!(flows, [(name = PSY.get_name(br), p_mw = 0.0) for br in _out_of_service(sys)])
    end

    # Slack variables past 1e-6 MW. PowerSimulations names slack variables
    # with "Slack" in the variable key; the probe's run has none, so an empty
    # list is the common case.
    slacks = Any[]
    for variable_name in PSI.list_variable_names(res)
        occursin("Slack", String(variable_name)) || continue
        for row in eachrow(PSI.read_variable(res, variable_name))
            value = Float64(row[:value])
            abs(value) > 1e-6 || continue
            push!(slacks, (
                variable = String(variable_name),
                element = string(row[:name]),
                value = value,
            ))
        end
    end

    parameters = [String(name) for name in PSI.list_parameter_names(res)]
    expressions = [String(name) for name in PSI.list_expression_names(res)]

    total_load_mw, of_shunt_loads = _drawn_mw(sys, shunt_loads)
    total_shunt_mw += of_shunt_loads

    # Copper plate, DC and PTDF are lossless: what is dispatched is the load,
    # unless a slack variable made up the difference (reported in slacks). The
    # AC model is not lossless: what is dispatched is the load plus the
    # losses and what the shunts draw. A load the model left out would be dispatched as nothing, so a
    # balance that does not hold is an error, not an answer.
    slack_mw = sum((abs(row.value) for row in slacks); init = 0.0)
    if is_ac
        if abs(total_dispatch_mw - total_load_mw - total_losses_mw - total_shunt_mw) > 1e-6 * max(1.0, total_load_mw) && slack_mw == 0.0
            throw(ErrorException(
                "economic dispatch did not meet the load: $(total_dispatch_mw) MW dispatched " *
                "for $(total_load_mw) MW of load, $(total_losses_mw) MW of losses and " *
                "$(total_shunt_mw) MW drawn by the shunts",
            ))
        end
    elseif abs(total_dispatch_mw - total_load_mw - total_shunt_mw) > 1e-6 * max(1.0, total_load_mw) && slack_mw == 0.0
        throw(ErrorException(
            "economic dispatch did not meet the load: $(total_dispatch_mw) MW dispatched " *
            "for $(total_load_mw) MW of load and $(total_shunt_mw) MW drawn by the shunts",
        ))
    end

    answer = (
        status = "completed",
        network_model = String(network_model),
        objective_per_h = objective_per_h,
        objective_check_per_h = objective_check_per_h,
        fixed_per_h = fixed_per_h,
        base_mva = base_mva,
        total_load_mw = total_load_mw,
        total_dispatch_mw = total_dispatch_mw,
        total_shunt_mw = total_shunt_mw,
        generators = generators,
        duals = duals_list,
        prices = prices,
        flows = flows,
        slacks = slacks,
        parameters = parameters,
        expressions = expressions,
        notes = notes,
    )
    if is_ac
        answer = merge(answer, (
            buses = buses,
            branches = branches,
            total_losses_mw = total_losses_mw,
        ))
    end
    return TS._to_json(answer)
end

# The message of a request whose series block does not fit the case or the
# horizon.
const UC_BAD_SERIES = "the series block must give one positive finite factor per period"

# Set what every generator does before the first period, and answer the names of those that
# run. `before_json` has a row (`name`, `p_mw`) for each that does; the others are off, and a
# generator that is off pays its start-up when it comes on. Each has been in its state for so
# long that no minimum time holds it there.
function _initial_state!(sys, before_json::AbstractString)
    rows = JSON3.read(before_json)
    output = rows === nothing ? Dict{String, Float64}() :
        Dict(String(row.name) => Float64(row.p_mw) for row in rows)
    PSY.with_units_base(sys, PSY.UnitSystem.NATURAL_UNITS) do
        for g in PSY.get_components(PSY.ThermalStandard, sys)
            p_mw = get(output, PSY.get_name(g), nothing)
            PSY.set_status!(g, p_mw !== nothing)
            PSY.set_active_power!(g, something(p_mw, 0.0))
            PSY.set_time_at_status!(g, 10000.0)
        end
    end
    return Set(keys(output))
end

# Apply the per-generator overrides: a JSON object keyed by component name,
# values objects with optional fields startup_cost, min_up_h, min_down_h,
# must_run. Answer the names that matched no generator (the caller throws).
function _apply_uc_overrides!(sys, overrides_json::AbstractString)
    overrides = JSON3.read(overrides_json)
    missed = String[]
    for (name_key, fields) in overrides
        name = String(name_key)
        g = PSY.get_component(PSY.ThermalStandard, sys, name)
        if g === nothing
            push!(missed, name)
            continue
        end
        cost = PSY.get_operation_cost(g)
        for (field, value) in fields
            field = String(field)
            if field == "startup_cost"
                cost isa PSY.ThermalGenerationCost &&
                    PSY.set_start_up!(cost, Float64(value))
            elseif field == "min_up_h"
                limits = PSY.get_time_limits(g)
                down = limits === nothing ? 0.0 : Float64(limits.down)
                PSY.set_time_limits!(g, (up = Float64(value), down = down))
            elseif field == "min_down_h"
                limits = PSY.get_time_limits(g)
                up = limits === nothing ? 0.0 : Float64(limits.up)
                PSY.set_time_limits!(g, (up = up, down = Float64(value)))
            elseif field == "must_run"
                value == true && PSY.set_must_run!(g, true)
            end
        end
    end
    return missed
end

# The cost of one generator over the horizon, split into energy (the
# quadratic and linear terms at the dispatched MW, times the step length in
# hours: the curve is in $/h), start-up (one start per period the generator
# comes on, at the copy's start-up cost, and `before` says whether it ran before the
# first), shut-down (the same for a period it goes off) and fixed (the constant term c0, in $/h, per committed step times the step
# length). `coefficients` is the file's (a, b, c0), taken before the copy's
# cost data was changed.
function _commitment_cost_parts(g, coefficients, on::Vector{Float64}, p_mw::Vector{Float64}, step_h::Float64, before::Bool)
    coefficients === nothing &&
        return (energy = 0.0, startup = 0.0, shutdown = 0.0, fixed = 0.0)
    running = (p for (p, state) in zip(p_mw, on) if state == 1.0)
    energy = step_h * sum((_energy_cost(coefficients, p) for p in running); init = 0.0)
    fixed = _constant_term(coefficients) * step_h * count(==(1.0), on)
    was = [before ? 1.0 : 0.0; on[1:(end - 1)]]
    cost = PSY.get_operation_cost(g)
    startup = Float64(PSY.get_start_up(cost)) * count(on .> was)
    shutdown = Float64(PSY.get_shut_down(cost)) * count(on .< was)
    return (energy = energy, startup = startup, shutdown = shutdown, fixed = fixed)
end

"""
    uc_json(s::TS.Session; network_model, horizon_h, resolution_min, series_json, overrides_json) -> String

Solve the unit commitment of the loaded case: `template_unit_commitment` over
`horizon_h` hours at a resolution of `resolution_min` minutes, with HiGHS at
a MIP gap of 1e-9, on a deep copy of the system. `series_json` is a JSON
array of one positive factor per period; the Python side lists every load of
the case with those factors in the series payload. `overrides_json` is a
JSON object of per-generator additions (start-up cost, minimum up and down
times, must-run) keyed by component name. `curves_json` is the cost of the units whose own is
not one straight line, in pieces (`_costs_in_pieces!`). The ramp rates and
the start-up cost are those of the case, unless an override replaces the second. The generators that
run before the first period are those of `before_json` (`_initial_state!`); any other
that is committed in the first period pays a start-up.

The answer lists, per period, each generator's on/off and MW, the cost split
into energy (the quadratic and linear terms times the step length), start-up
shut-down and fixed (the gencost constant term c0, in \$/h, per committed step times
the step length), and every slack variable past 1e-6 MW. `objective` is the
solver's: the constant term is put on the copy as c0 times the step length
per committed step (`_fixed_cost_per_step!`), so it equals `objective_check`
to solver tolerance, except that PowerSimulations leaves the constant term of
a must-run unit out of its objective, which `objective_check` keeps, and that
a quadratic cost given in pieces is counted on the pieces there and on the
curve in `objective_check`. The
build's folder under the session's scratch folder is removed before the
answer is returned.
"""
function uc_json(
    s::TS.Session;
    network_model::AbstractString,
    horizon_h::Int,
    resolution_min::Int,
    series_json::AbstractString,
    overrides_json::AbstractString,
    curves_json::AbstractString = "null",
    before_json::AbstractString = "null",
)::String
    network = _network_model(network_model)
    return _in_run_dir(s, "uc") do dir
        _uc_json(
            s, dir, network, network_model, horizon_h, resolution_min,
            series_json, overrides_json, curves_json, before_json,
        )
    end
end

function _uc_json(
    s::TS.Session,
    dir::AbstractString,
    network,
    network_model::AbstractString,
    horizon_h::Int,
    resolution_min::Int,
    series_json::AbstractString,
    overrides_json::AbstractString,
    curves_json::AbstractString,
    before_json::AbstractString,
)::String
    sys = _copy_without_series(s)
    network = _with_shifters(sys, network)
    _network_as_modelled!(sys, network)
    shunt_loads = _shunts_as_loads!(sys)
    base_mva = PSY.get_base_power(sys)
    costs = _costs_by_name(sys)
    step_h = resolution_min / 60

    factors = JSON3.read(series_json, Vector{Float64})
    n = length(factors)
    if n * resolution_min != horizon_h * 60 || any(f -> !isfinite(f) || f <= 0.0, factors)
        bad = findfirst(f -> !isfinite(f) || f <= 0.0, factors)
        throw(ArgumentError(
            UC_BAD_SERIES * ": got $(n) factor(s) over $(horizon_h) hours at " *
            "$(resolution_min) minutes" *
            (bad === nothing ? "" : ", factor $(factors[bad]) at period $(bad)"),
        ))
    end

    has_cost = JSON3.read(curves_json) !== nothing || any(
        g -> _cost_coefficients(g) !== nothing,
        PSY.get_components(PSY.ThermalStandard, sys),
    )
    has_cost || throw(ErrorException(NO_COST_DATA))

    _costs_in_natural_units!(sys)
    _fixed_cost_per_step!(sys, step_h)
    _costs_in_pieces!(sys, costs, curves_json)

    _no_ramp_of_zero!(sys)

    running_before = _initial_state!(sys, before_json)

    missed = _apply_uc_overrides!(sys, overrides_json)
    isempty(missed) || throw(ArgumentError("no generator named " * join(missed, ", ")))

    # The load profile, through the operations data's own mechanism: every
    # load of the case listed with the request's factors, one forecast window
    # over the whole profile. What a shunt draws does not go with the load.
    resolution = Second(resolution_min * 60)
    loads = Any[]
    for T in (PSY.PowerLoad, PSY.StandardLoad)
        for l in PSY.get_components(T, sys)
            name = PSY.get_name(l)
            push!(loads, Dict("name" => name, "factors" => name in shunt_loads ? ones(n) : factors))
        end
    end
    payload = Dict(
        "start" => "2026-01-01T00:00:00",
        "resolution_s" => resolution_min * 60,
        "steps" => n,
        "loads" => loads,
    )
    apply_series!(sys, JSON3.write(payload))

    logger = TS._NoteLogger()
    # A load the units cannot meet, or cannot go down to, leaves the problem without a solution.
    # It is then solved with slack variables in the balance, at a price above any unit's, so that
    # the answer says how much is missing, where and when.
    function commit(short::Bool)
        # The keyword is `network`: the template takes any keyword and keeps
        # the copper plate for one it does not know, so the model is checked.
        template = PSI.template_unit_commitment(;
            network = PSI.NetworkModel(network; use_slacks = short),
        )
        # The template's ThermalBasicUnitCommitment has no minimum up and down
        # times; ThermalStandardUnitCommitment holds a generator's time_limits.
        PSI.set_device_model!(template, PSY.ThermalStandard, PSI.ThermalStandardUnitCommitment)
        PSI.get_network_model(template) isa PSI.NetworkModel{network} || throw(
            ErrorException("unit commitment was built without the $(network_model) network model"),
        )
        # The template models PowerLoad alone; a case read from PSS/E holds
        # StandardLoad, which would otherwise be left out of the balance.
        PSI.set_device_model!(template, PSY.StandardLoad, PSI.StaticPowerLoad)
        # Nor has it a phase shifter, which it would leave out of the network.
        PSI.set_device_model!(template, PSY.PhaseShiftingTransformer, PSI.StaticBranch)
        model = PSI.DecisionModel(
            template,
            sys;
            optimizer = PSI.optimizer_with_attributes(
                HiGHS.Optimizer,
                "mip_rel_gap" => 1e-9,
            ),
            horizon = Hour(horizon_h),
            resolution = Minute(resolution_min),
            name = "tensa_uc",
            # Else PowerSimulations solves a model of its own first, and ramps the units
            # from the outputs of that one rather than from those `_initial_state!` set.
            initialize_model = false,
            store_variable_names = true,
            check_numerical_bounds = CHECK_NUMERICAL_BOUNDS,
            check_components = CHECK_COMPONENTS,
        )
        # Spec section 12: simulation files only under the session's scratch.
        out = short ? mkpath(joinpath(dir, "again")) : dir
        built = PSI.build!(model; output_dir = out)
        built == PSI.ModelBuildStatus.BUILT || throw(
            ErrorException("unit commitment did not build: $(_first_error(out, built))"),
        )
        _let_go_below_zero!(model, sys)
        solved = PSI.solve!(model)
        solved == PSI.RunStatus.SUCCESSFULLY_FINALIZED && return PSI.OptimizationProblemResults(model)
        if !short && _has_no_solution(model)
            empty!(logger.records)
            return commit(true)
        end
        throw(ErrorException("unit commitment did not solve: $(_why_unsolved(model, solved))"))
    end
    res = Logging.with_logger(() -> commit(false), logger)
    notes = [
        Dict{String, Any}("level" => TS._level_name(l), "text" => TS._scrub(t, (joinpath(s.scratch, "x"),))) for
        (l, t) in logger.records
    ]

    objective = PSI.get_objective_value(res)

    t0 = DateTime("2026-01-01T00:00:00")
    periods = [string(t0 + resolution * k) for k in 0:(n - 1)]

    # The commitment and the dispatch, per period and generator. The on/off
    # variable is binary; a value not within 1e-3 of an integer means HiGHS
    # solved the relaxation, which is an error, not an answer.
    power = PSI.read_variable(res, "ActivePowerVariable__ThermalStandard")
    commitment = PSI.read_variable(res, "OnVariable__ThermalStandard")
    p_of = Dict{Tuple{String, String}, Float64}()
    for row in eachrow(power)
        p_of[(String(row[:name]), string(row[:DateTime]))] = Float64(row[:value])
    end
    on_of = Dict{Tuple{String, String}, Float64}()
    for row in eachrow(commitment)
        name = String(row[:name])
        stamp = string(row[:DateTime])
        value = Float64(row[:value])
        rounded = round(value)
        abs(value - rounded) <= 1e-3 || throw(ErrorException(
            "the commitment is not integral: $(name) in period $(stamp) is $(value)",
        ))
        on_of[(name, stamp)] = rounded
    end

    generators = Any[]
    cost_energy = 0.0
    cost_startup = 0.0
    cost_shutdown = 0.0
    cost_fixed = 0.0
    for g in PSY.get_components(PSY.ThermalStandard, sys)
        name = PSY.get_name(g)
        bus = PSY.get_number(PSY.get_bus(g))
        on = [get(on_of, (name, periods[t]), 0.0) for t in 1:n]
        p_mw = [get(p_of, (name, periods[t]), 0.0) for t in 1:n]
        parts = _commitment_cost_parts(g, get(costs, name, nothing), on, p_mw, step_h, name in running_before)
        cost_energy += parts.energy
        cost_startup += parts.startup
        cost_shutdown += parts.shutdown
        cost_fixed += parts.fixed
        push!(generators, (
            name = name,
            bus = bus,
            id = TS._generator_id(name, bus),
            on = [v == 1.0 for v in on],
            p_mw = p_mw,
            energy = parts.energy,
            startup = parts.startup,
            shutdown = parts.shutdown,
            fixed = parts.fixed,
        ))
    end
    sort!(generators; by = x -> (x.bus, x.id, x.name))

    # Slack variables past 1e-6 MW, with the period of each.
    slacks = Any[]
    for variable_name in PSI.list_variable_names(res)
        occursin("Slack", String(variable_name)) || continue
        for row in eachrow(PSI.read_variable(res, variable_name))
            value = Float64(row[:value])
            abs(value) > 1e-6 || continue
            push!(slacks, (
                variable = String(variable_name),
                element = string(row[:name]),
                bus = _bus_number(String(variable_name), string(row[:name])),
                time = string(row[:DateTime]),
                value = value,
            ))
        end
    end

    parameters = [String(name) for name in PSI.list_parameter_names(res)]
    expressions = [String(name) for name in PSI.list_expression_names(res)]

    base_load_mw, shunt_mw = _drawn_mw(sys, shunt_loads)
    append!(notes, _said_of_shunts(shunt_mw))
    total_load_mw = [base_load_mw * factors[t] for t in 1:n]

    # The dispatch must meet the load in every period, unless a slack
    # variable made up the difference (reported in slacks).
    slack_by_period = Dict{String, Float64}()
    for row in slacks
        slack_by_period[row.time] = get(slack_by_period, row.time, 0.0) + abs(row.value)
    end
    for t in 1:n
        dispatched = sum(row.p_mw[t] for row in generators)
        if abs(dispatched - total_load_mw[t] - shunt_mw) > 1e-6 * max(1.0, total_load_mw[t]) &&
           get(slack_by_period, periods[t], 0.0) == 0.0
            throw(ErrorException(
                "unit commitment did not meet the load in period $(t): " *
                "$(dispatched) MW dispatched for $(total_load_mw[t]) MW of load and " *
                "$(shunt_mw) MW drawn by the shunts",
            ))
        end
    end

    cost_total = cost_energy + cost_startup + cost_shutdown + cost_fixed
    return TS._to_json((
        status = "completed",
        network_model = String(network_model),
        horizon_h = horizon_h,
        resolution_min = resolution_min,
        periods = periods,
        base_mva = base_mva,
        objective = objective,
        objective_check = cost_total,
        cost = (
            energy = cost_energy,
            startup = cost_startup,
            shutdown = cost_shutdown,
            fixed = cost_fixed,
            total = cost_total,
        ),
        total_load_mw = total_load_mw,
        total_shunt_mw = shunt_mw,
        generators = generators,
        slacks = slacks,
        parameters = parameters,
        expressions = expressions,
        notes = notes,
    ))
end

"""
    apply_series!(sys, payload_json) -> Nothing

Apply a series block's load profiles to a system (always the deep copy the op
made). `payload_json` is a JSON string with `start` (ISO 8601), `resolution_s`,
`steps`, and `loads`, a list of `name` plus `factors`. Every listed load gets
a SingleTimeSeries named "max_active_power" whose values are the factors, with
`scaling_factor_multiplier = PSY.get_max_active_power`, and
`transform_single_time_series!` shapes the horizon. Loads not listed keep no
time series (factor 1.0).
"""
function apply_series!(sys, payload_json::AbstractString)
    payload = JSON3.read(payload_json)
    t0 = DateTime(payload[:start])
    resolution = Second(round(Int, payload[:resolution_s]))
    steps = Int(payload[:steps])
    
    for entry in payload[:loads]
        name = String(entry[:name])
        factors = Float64.(entry[:factors])
        
        # Try both PowerLoad and StandardLoad
        load = PSY.get_component(PSY.PowerLoad, sys, name)
        if load === nothing
            load = PSY.get_component(PSY.StandardLoad, sys, name)
        end
        load === nothing && throw(ErrorException("series profile references $(name), which no load of the case has"))
        
        # The resolution is read off two stamps, so a profile of one step is given a
        # second one like it, which no model reads.
        steps == 1 && push!(factors, factors[1])
        stamps = t0 .+ resolution .* (0:(length(factors) - 1))
        data = PSY.TimeSeries.TimeArray(stamps, factors)
        ts = PSY.SingleTimeSeries(;
            name = "max_active_power",
            data = data,
            scaling_factor_multiplier = PSY.get_max_active_power,
        )
        PSY.add_time_series!(sys, load, ts)
    end
    
    # One forecast window over the whole profile: a model that spans the
    # profile's steps reads every period of it.
    horizon = resolution * steps
    PSY.transform_single_time_series!(sys, horizon, horizon)
    return nothing
end

# The message of a load profile whose length is not 96. The Python side
# (tensa.engines.sienna.sim.BAD_PROFILE_MESSAGE) holds the same string; the
# Python check fires first for requests over the wire.
const BAD_PROFILE = "load_profile must hold 96 numbers, one per 15-minute step of the day"

# The cost of one stage over the day, recomputed from its dispatch in MW and
# the file's own coefficients, as uc_json's objective_check is
# (`_commitment_cost_parts`): the quadratic and linear terms at the dispatched
# MW times the step length, the constant term c0 per committed step times the
# step length, and the start-ups and shut-downs, from what `before` says it did
# before the day. `on` is the commitment per stage step (nothing
# for the real-time stage, whose cost has no start-up or fixed part: the
# commitment is the day-ahead stage's), `p_mw` the dispatch per step,
# `step_h` the step length in hours, `coefficients` the file's (a, b, c0).
function _stage_cost(g, coefficients, on, p_mw::Vector{Float64}, step_h::Float64, before::Bool)
    coefficients === nothing && return 0.0
    if on === nothing
        # A unit that is off has no output, and one of its own points costs nothing there.
        return step_h * sum((_energy_cost(coefficients, p) for p in p_mw if p != 0.0); init = 0.0)
    end
    parts = _commitment_cost_parts(g, coefficients, on, p_mw, step_h, before)
    return parts.energy + parts.fixed + parts.startup + parts.shutdown
end

"""
    sim_json(s::TS.Session; load_profile, network_model = "copper_plate") -> String

Run the two-stage simulation of the loaded case: a day-ahead unit commitment
at hourly resolution over the day (the `uc_json` model:
`template_unit_commitment` with `ThermalStandardUnitCommitment`, the ramp
rates of the case and the constant cost term per committed step
set on the copy, every unit starting off), then a real-time economic
dispatch at 15 minutes (the `dispatch_json` model:
`template_economic_dispatch`) held to that commitment through a
`SemiContinuousFeedforward` on `OnVariable`, one simulation step over the
day. `load_profile` is 96 fractions of each load's `max_active_power`, one
per 15-minute step of the day (1.0 is the case's load); the day-ahead stage's
hourly value at hour h is the mean of the four quarter-hours, which is what
`transform_single_time_series!` makes of the 15-minute series at hourly
resolution. The system is deep-copied first: the time series, the relabelled
cost curves, the ramp rates and the initial state go to the copy, never to
the session's system.

The answer lists, per stage and per period, each generator's on/off
(day-ahead) and MW, the cost of each stage recomputed from its dispatch and
the file's own gencost coefficients (the day-ahead stage's with its start-up
costs and the gencost constant term c0 per committed hour), and every slack
variable past 1e-6 MW with its step. Times are implicit: step i of DA is hour i - 1 of the day from
2026-01-01T00:00:00, step j of RT is 15 minutes times j - 1; the Python side
reconstructs timestamps from `resolution_minutes` and that fixed start date.
The simulation's store goes in a fresh folder `sim-<stamp>` inside the
session's scratch folder (spec section 12) and is removed once the results
are read, or once the build or the solve has failed.

Throws an `ArgumentError` for a bad profile or network model, an
`ErrorException` with the no-cost-data message when no generator of the case
has cost data, and an `ErrorException` whose message starts with the stage
name for a build, solve or balance failure.
"""
function sim_json(
    s::TS.Session;
    load_profile::AbstractVector,
    network_model::AbstractString = "copper_plate",
    curves_json::AbstractString = "null",
    before_json::AbstractString = "null",
)::String
    # From Python the profile arrives as a PyList; the numbers are copied out.
    load_profile = Float64[Float64(v) for v in load_profile]
    length(load_profile) == 96 || throw(ArgumentError(BAD_PROFILE))
    bad = findfirst(v -> !isfinite(v) || v < 0.0, load_profile)
    bad === nothing || throw(
        ArgumentError("load_profile entries must be finite numbers >= 0, " *
                    "got $(load_profile[bad]) at step $(bad)"),
    )
    network = _network_model(network_model)
    return _in_run_dir(s, "sim") do out_dir
        _sim_json(s, out_dir, load_profile, network, network_model, curves_json, before_json)
    end
end

function _sim_json(
    s::TS.Session,
    out_dir::AbstractString,
    load_profile::Vector{Float64},
    network,
    network_model::AbstractString,
    curves_json::AbstractString,
    before_json::AbstractString,
)::String
    sys = _copy_without_series(s)
    network = _with_shifters(sys, network)
    _network_as_modelled!(sys, network)
    shunt_loads = _shunts_as_loads!(sys)
    base_mva = PSY.get_base_power(sys)
    costs = _costs_by_name(sys)

    has_cost = JSON3.read(curves_json) !== nothing || any(
        g -> _cost_coefficients(g) !== nothing,
        PSY.get_components(PSY.ThermalStandard, sys),
    )
    has_cost || throw(ErrorException(NO_COST_DATA))

    _costs_in_natural_units!(sys)
    # The day-ahead stage commits by the hour; the real-time stage has no
    # commitment variable and so no constant term.
    _fixed_cost_per_step!(sys, 1.0)
    _costs_in_pieces!(sys, costs, curves_json)

    _no_ramp_of_zero!(sys)

    running_before = _initial_state!(sys, before_json)

    # The load profile as two time series of every load, one per stage, as
    # PowerSimulations' own two-stage test sets them up: the day-ahead
    # stage's hourly series, each hour the mean of its four quarter-hours,
    # given for two days (the day repeated: a single forecast window is stored
    # with an interval of zero, which no model can name, so the series holds
    # two windows 24 hours apart; the one simulation step reads the first),
    # and the real-time stage's 15-minute
    # series (the 96 steps and three more, the last repeated, so the one-hour
    # window that starts at 23:45 is whole). Both are scaled by the load's
    # max_active_power (what a shunt draws does not go with the load, so its
    # factors are 1), and each is turned into forecasts at its own
    # resolution and interval; a model names the resolution it reads.
    t0 = DateTime("2026-01-01T00:00:00")
    day = [sum(load_profile[(4 * h - 3):(4 * h)]) / 4 for h in 1:24]
    hourly = vcat(day, day)
    quarter = vcat(load_profile, fill(load_profile[end], 3))
    for T in (PSY.PowerLoad, PSY.StandardLoad)
        for l in collect(PSY.get_components(T, sys))
            for (step, values) in ((Hour(1), hourly), (Minute(15), quarter))
                drawn = PSY.get_name(l) in shunt_loads ? ones(length(values)) : values
                data = PSY.TimeSeries.TimeArray(t0 .+ step .* (0:(length(values) - 1)), drawn)
                PSY.add_time_series!(sys, l, PSY.SingleTimeSeries(;
                    name = "max_active_power",
                    data = data,
                    scaling_factor_multiplier = PSY.get_max_active_power,
                ))
            end
        end
    end
    PSY.transform_single_time_series!(sys, Hour(24), Hour(24); resolution = Hour(1))
    PSY.transform_single_time_series!(
        sys, Hour(1), Minute(15); resolution = Minute(15), delete_existing = false,
    )

    logger = TS._NoteLogger()
    store_name = basename(out_dir)
    # As in `uc_json`, a day the units cannot meet is committed again with slack variables.
    function operate(short::Bool)
        # The keyword is `network`: the template takes any keyword and keeps
        # the copper plate for one it does not know, so the model is checked.
        template_uc = PSI.template_unit_commitment(;
            network = PSI.NetworkModel(network; use_slacks = short),
        )
        PSI.set_device_model!(template_uc, PSY.ThermalStandard, PSI.ThermalStandardUnitCommitment)
        PSI.get_network_model(template_uc) isa PSI.NetworkModel{network} || throw(
            ErrorException("unit commitment was built without the $(network_model) network model"),
        )
        # The template models PowerLoad alone; a case read from PSS/E holds
        # StandardLoad, which would otherwise be left out of the balance.
        PSI.set_device_model!(template_uc, PSY.StandardLoad, PSI.StaticPowerLoad)

        # The units that are on follow the mean load of their hour, and a quarter-hour can ask
        # for more than they give, or less than they can go down to. What is missing or too
        # much then stands in the slack variables of the balance, at a price above any unit's.
        template_rt = PSI.template_economic_dispatch(;
            network = PSI.NetworkModel(network; use_slacks = true),
        )
        PSI.get_network_model(template_rt) isa PSI.NetworkModel{network} || throw(
            ErrorException("economic dispatch was built without the $(network_model) network model"),
        )
        PSI.set_device_model!(template_rt, PSY.StandardLoad, PSI.StaticPowerLoad)
        # Nor has either template a phase shifter, which it would leave out of the network.
        for template in (template_uc, template_rt)
            PSI.set_device_model!(template, PSY.PhaseShiftingTransformer, PSI.StaticBranch)
        end

        models = PSI.SimulationModels(;
            decision_models = [
                PSI.DecisionModel(
                    template_uc,
                    sys;
                    name = "DA",
                    optimizer = PSI.optimizer_with_attributes(
                        HiGHS.Optimizer,
                        "mip_rel_gap" => 1e-9,
                    ),
                    horizon = Hour(24),
                    interval = Hour(24),
                    resolution = Hour(1),
                    initialize_model = false,  # as in `uc_json`
                    store_variable_names = true,
                    check_numerical_bounds = CHECK_NUMERICAL_BOUNDS,
                    check_components = CHECK_COMPONENTS,
                ),
                PSI.DecisionModel(
                    template_rt,
                    sys;
                    name = "RT",
                    optimizer = HiGHS.Optimizer,
                    horizon = Hour(1),
                    interval = Minute(15),
                    resolution = Minute(15),
                    store_variable_names = true,
                    check_numerical_bounds = CHECK_NUMERICAL_BOUNDS,
                    check_components = CHECK_COMPONENTS,
                ),
            ],
        )
        # The real-time stage is held to the day-ahead commitment: a
        # generator the day-ahead stage has off runs at 0 MW.
        feedforwards = Dict(
            "RT" => [PSI.SemiContinuousFeedforward(;
                component_type = PSY.ThermalStandard,
                source = PSI.OnVariable,
                affected_values = [PSI.ActivePowerVariable],
            )],
        )
        sequence = PSI.SimulationSequence(;
            models = models,
            feedforwards = feedforwards,
            ini_cond_chronology = PSI.InterProblemChronology(),
        )
        out = short ? mkpath(joinpath(out_dir, "again")) : out_dir
        sim = PSI.Simulation(;
            name = "tensa_sim",
            steps = 1,
            models = models,
            sequence = sequence,
            initial_time = t0,
            simulation_folder = out,
        )
        built = PSI.build!(sim)
        built == PSI.SimulationBuildStatus.BUILT || throw(
            ErrorException("the simulation did not build: $(_first_error(out, built))"),
        )
        foreach(model -> _let_go_below_zero!(model, sys), PSI.get_decision_models(models))
        executed = PSI.execute!(sim; enable_progress_bar = false)
        executed == PSI.RunStatus.SUCCESSFULLY_FINALIZED && return PSI.SimulationResults(sim)
        if !short && _has_no_solution(first(PSI.get_decision_models(models)))
            empty!(logger.records)
            return operate(true)
        end
        throw(ErrorException("the simulation did not solve: $(_first_error(out, executed))"))
    end
    results = Logging.with_logger(() -> operate(false), logger)
    notes = [
        Dict{String, Any}("level" => TS._level_name(l), "text" => TS._scrub(t, (joinpath(s.scratch, "x"),))) for
        (l, t) in logger.records
    ]

    base_load_mw, shunt_mw = _drawn_mw(sys, shunt_loads)
    append!(notes, _said_of_shunts(shunt_mw))

    # The realized series of one variable of one stage, keyed by component
    # name: a vector of one value per step of the day. `read_realized_variable`
    # answers one long table over every step of the stage.
    function realized(res, variable::AbstractString, steps::Int)
        table = sort(PSI.read_realized_variable(res, variable), :DateTime)
        out = Dict{String, Vector{Float64}}()
        for row in eachrow(table)
            name = String(row[:name])
            series = get!(out, name, Float64[])
            push!(series, Float64(row[:value]))
        end
        for (name, series) in out
            length(series) == steps || throw(ErrorException(
                "the $(variable) results of $(name) hold $(length(series)) " *
                "steps, not $(steps)",
            ))
        end
        return out
    end

    slacks = Any[]
    function read_slacks(res, stage::AbstractString)
        for variable_name in PSI.list_variable_names(res)
            occursin("Slack", String(variable_name)) || continue
            for row in eachrow(PSI.read_realized_variable(res, String(variable_name)))
                value = Float64(row[:value])
                abs(value) > 1e-6 || continue
                push!(slacks, (
                    stage = String(stage),
                    variable = String(variable_name),
                    element = string(row[:name]),
                    bus = _bus_number(String(variable_name), string(row[:name])),
                    time = string(row[:DateTime]),
                    value = value,
                ))
            end
        end
        return nothing
    end

    results_da = PSI.get_decision_problem_results(results, "DA")
    results_rt = PSI.get_decision_problem_results(results, "RT")

    on_da = realized(results_da, "OnVariable__ThermalStandard", 24)
    p_da = realized(results_da, "ActivePowerVariable__ThermalStandard", 24)
    p_rt = realized(results_rt, "ActivePowerVariable__ThermalStandard", 96)
    read_slacks(results_da, "DA")
    read_slacks(results_rt, "RT")

    # The commitment must be integral; a value not within 1e-3 of an
    # integer means HiGHS solved the relaxation, which is an error.
    for (name, series) in on_da
        for (t, value) in enumerate(series)
            rounded = round(value)
            abs(value - rounded) <= 1e-3 || throw(ErrorException(
                "the commitment is not integral: $(name) in hour $(t) is $(value)",
            ))
            series[t] = rounded
        end
    end

    # The dispatch must meet the load in every step of each stage, unless
    # a slack variable made up the difference (reported in slacks). The
    # day-ahead stage's hourly load is the mean of the four quarter-hours.
    slack_by_time = Dict{String, Float64}()
    for row in slacks
        slack_by_time[row.time] = get(slack_by_time, row.time, 0.0) + abs(row.value)
    end
    names = sort(collect(keys(p_da)))
    for t in 1:24
        load = base_load_mw * sum(load_profile[(4 * t - 3):(4 * t)]) / 4 + shunt_mw
        dispatched = sum(get(p_da, name, zeros(24))[t] for name in names)
        stamp = string(t0 + Hour(t - 1))
        if abs(dispatched - load) > 1e-6 * max(1.0, load) &&
           get(slack_by_time, stamp, 0.0) == 0.0
            throw(ErrorException(
                "DA did not meet the load at $(stamp): $(dispatched) MW " *
                "dispatched for $(load) MW of load and shunts",
            ))
        end
    end
    for t in 1:96
        load = base_load_mw * load_profile[t] + shunt_mw
        dispatched = sum(get(p_rt, name, zeros(96))[t] for name in keys(p_rt))
        stamp = string(t0 + Minute(15) * (t - 1))
        if abs(dispatched - load) > 1e-6 * max(1.0, load) &&
           get(slack_by_time, stamp, 0.0) == 0.0
            throw(ErrorException(
                "RT did not meet the load at $(stamp): $(dispatched) MW " *
                "dispatched for $(load) MW of load and shunts",
            ))
        end
    end

    commitment = Any[]
    dispatch_da = Any[]
    dispatch_rt = Any[]
    cost_da = 0.0
    cost_rt = 0.0
    for g in PSY.get_components(PSY.ThermalStandard, sys)
        name = PSY.get_name(g)
        bus = PSY.get_number(PSY.get_bus(g))
        id = TS._generator_id(name, bus)
        on = get(on_da, name, zeros(24))
        p_day = get(p_da, name, zeros(24))
        p_quarter = get(p_rt, name, zeros(96))
        coefficients = get(costs, name, nothing)
        cost_da += _stage_cost(g, coefficients, on, p_day, 1.0, name in running_before)
        cost_rt += _stage_cost(g, coefficients, nothing, p_quarter, 0.25, false)
        push!(commitment, (name = name, bus = bus, id = id, on = on))
        push!(dispatch_da, (name = name, bus = bus, id = id, p_mw = p_day))
        push!(dispatch_rt, (name = name, bus = bus, id = id, p_mw = p_quarter))
    end
    by_key = x -> (x.bus, x.id, x.name)
    sort!(commitment; by = by_key)
    sort!(dispatch_da; by = by_key)
    sort!(dispatch_rt; by = by_key)

    answer = (
        status = "completed",
        network_model = String(network_model),
        base_mva = base_mva,
        interval_minutes = 60,
        stages = [
            (
                name = "DA",
                kind = "uc",
                resolution_minutes = 60,
                steps = 24,
                horizon_hours = 24,
                commitment = commitment,
                dispatch = dispatch_da,
                objective = cost_da,
            ),
            (
                name = "RT",
                kind = "dispatch",
                resolution_minutes = 15,
                steps = 96,
                horizon_hours = 1,
                dispatch = dispatch_rt,
                objective = cost_rt,
            ),
        ],
        slacks = slacks,
        store_dir = store_name,
        notes = notes,
    )
    return TS._to_json(answer)
end

end # module
