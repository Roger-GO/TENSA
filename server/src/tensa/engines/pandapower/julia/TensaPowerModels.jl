# TensaPowerModels.jl: the optimisation studies of the pandapower engine that
# need PowerModels. pandapower sets these studies up in Python and hands them to
# Julia; this module is what answers. It takes and gives JSON strings, so nothing
# of Julia's types crosses the bridge.
#
# The data is PowerModels' own network data, per unit, which
# `tensa.engines.pandapower.powermodels` writes from the pandapower network. The
# problems are PowerModels' own (`build_opf`, `build_ots`, `build_tnep`,
# `build_mn_opf_strg`); what is added here is the aim of a study where
# PowerModels has none for it, and the two DC models below.

module TensaPowerModels

import HiGHS
import Ipopt
import JSON3
import JuMP
import Logging
import PowerModels

const PM = PowerModels

export solve_json

# ---------------------------------------------------------------------------
# The DC models
# ---------------------------------------------------------------------------

# The DC equations with the tap and the phase shift of every branch, as MATPOWER and
# pandapower have them: `p = (va_fr - va_to - shift) / (x * tap)`. PowerModels'
# `DCMPPowerModel` is this for a branch that stands. For one that can switch it falls
# back on the equations of `DCPPowerModel`, which has neither, and for a candidate it
# takes the reactance to be positive, so the two forms are given for it below. The
# methods are added to PowerModels' own type, since its lossless models are a union of
# concrete types that a type of ours would not be in.
const DCModel = PM.DCMPPowerModel

"""
The DC equations with the loss of every branch, `r * p^2`, as PowerModels'
`DCPLLPowerModel` has it, and with the tap and the shift, which that one leaves out.
"""
mutable struct DCLossModel <: PM.AbstractDCPLLModel
    PM.@pm_fields
end

# The slope of a branch's power over the angle across it, and its shift.
_slope(g, b, tm) = -(g^2 + b^2) / (b * tm)
_shift(tr, ti) = atan(ti, tr)

function PM.constraint_ohms_yt_from(
    pm::DCLossModel, n::Int, f_bus, t_bus, f_idx, t_idx, g, b, g_fr, b_fr, tr, ti, tm,
)
    va = PM.var(pm, n, :va)
    p = PM.var(pm, n, :p, f_idx)
    JuMP.@constraint(
        pm.model,
        p == _slope(g, b, tm) * (va[f_bus] - va[t_bus] - _shift(tr, ti))
    )
end

# `p` follows the angles where `z` is 1 and is free of them where it is 0, for any
# angle between `vad_min` and `vad_max`.
function _ohms_when!(pm, p, z, va_fr, va_to, slope, shift, vad_min, vad_max)
    above = -vad_min + abs(shift)
    below = -vad_max - abs(shift)
    across = JuMP.@expression(pm.model, va_fr - va_to - shift)
    lower = slope > 0 ? below : above
    upper = slope > 0 ? above : below
    JuMP.@constraint(pm.model, p <= slope * (across + upper * (1 - z)))
    JuMP.@constraint(pm.model, p >= slope * (across + lower * (1 - z)))
    return nothing
end

function PM.constraint_ohms_yt_from_on_off(
    pm::DCModel, n::Int, i, f_bus, t_bus, f_idx, t_idx, g, b, g_fr, b_fr, tr, ti, tm,
    vad_min, vad_max,
)
    va = PM.var(pm, n, :va)
    _ohms_when!(
        pm, PM.var(pm, n, :p, f_idx), PM.var(pm, n, :z_branch, i), va[f_bus], va[t_bus],
        _slope(g, b, tm), _shift(tr, ti), vad_min, vad_max,
    )
end

function PM.constraint_ne_ohms_yt_from(
    pm::DCModel, n::Int, i, f_bus, t_bus, f_idx, t_idx, g, b, g_fr, b_fr, tr, ti, tm,
    vad_min, vad_max,
)
    va = PM.var(pm, n, :va)
    _ohms_when!(
        pm, PM.var(pm, n, :p_ne, f_idx), PM.var(pm, n, :branch_ne, i), va[f_bus], va[t_bus],
        _slope(g, b, tm), _shift(tr, ti), vad_min, vad_max,
    )
end

const _MODELS = Dict{String, DataType}(
    "ac_polar" => PM.ACPPowerModel,
    "ac_rectangular" => PM.ACRPowerModel,
    "dc" => DCModel,
    "dc_losses" => DCLossModel,
    "lpac" => PM.LPACCPowerModel,
    "soc" => PM.SOCWRPowerModel,
    "qc" => PM.QCRMPowerModel,
)

# ---------------------------------------------------------------------------
# Solving
# ---------------------------------------------------------------------------

_ipopt() = JuMP.optimizer_with_attributes(Ipopt.Optimizer, "print_level" => 0, "sb" => "yes")

# HiGHS stops at a gap of 0.01 percent by default, which is more than the
# difference between two plans of a large network.
_highs() = JuMP.optimizer_with_attributes(
    HiGHS.Optimizer, "output_flag" => false, "mip_rel_gap" => 1e-6,
)

# How a solve ended, in one word the Python side turns into a sentence.
function _ending(model)
    status = JuMP.termination_status(model)
    status in (JuMP.OPTIMAL, JuMP.LOCALLY_SOLVED) && return "solved"
    status in (JuMP.INFEASIBLE, JuMP.LOCALLY_INFEASIBLE, JuMP.INFEASIBLE_OR_UNBOUNDED) &&
        return "infeasible"
    status == JuMP.DUAL_INFEASIBLE && return "unbounded"
    status == JuMP.TIME_LIMIT && return "time_limit"
    return "failed"
end

_solve!(pm) = PM.optimize_model!(pm; solution_processors = [PM.sol_data_model!])

# A quadratic cost `(c2 p + c1) p + c0` a linear program sees through lines below
# it: `cost` is held over every tangent added so far.
struct _Curve
    p::JuMP.VariableRef
    cost::JuMP.VariableRef
    c2::Float64
    c1::Float64
    c0::Float64
    hours::Float64
end

_cost(q::_Curve, p) = (q.c2 * p + q.c1) * p + q.c0

_tangent!(model, q::_Curve, p) =
    JuMP.@constraint(model, q.cost >= _cost(q, p) + (2 * q.c2 * p + q.c1) * (q.p - p))

"""
    _least_cost!(pm) -> Vector{_Curve}

Make the cost of every generator, times the hours of its step, the aim of the
problem, in linear pieces. A curve given as points is its segments, which is
exact since it is convex (the Python side refuses another); a quadratic one is
answered for `_solve_curves!` to follow.
"""
function _least_cost!(pm)
    model = pm.model
    total = JuMP.AffExpr(0.0)
    curves = _Curve[]
    for (n, network) in PM.nws(pm), (i, gen) in network[:gen]
        hours = Float64(get(network, :time_elapsed, 1.0))
        p = PM.var(pm, n, :pg, i)
        values = Float64.(gen["cost"])
        if gen["model"] == 1
            cost = JuMP.@variable(model)
            for k in 1:2:(length(values) - 3)
                p1, c1, p2, c2 = values[k:(k + 3)]
                JuMP.@constraint(model, cost >= c1 + (c2 - c1) / (p2 - p1) * (p - p1))
            end
            JuMP.add_to_expression!(total, hours, cost)
        else
            c2, c1, c0 = vcat(zeros(3 - length(values)), values)
            if c2 == 0.0
                JuMP.add_to_expression!(total, hours * c1, p)
                JuMP.add_to_expression!(total, hours * c0)
            else
                curve = _Curve(p, JuMP.@variable(model), c2, c1, c0, hours)
                for at in (gen["pmin"], (gen["pmin"] + gen["pmax"]) / 2, gen["pmax"])
                    _tangent!(model, curve, Float64(at))
                end
                push!(curves, curve)
                JuMP.add_to_expression!(total, hours, curve.cost)
            end
        end
    end
    JuMP.@objective(model, Min, total)
    return curves
end

"""
    _solve_curves!(pm, curves, deadline) -> (ending, proven, solution, values)

Solve, add the tangent of every quadratic cost at the dispatch found, and solve
again until the lines give the cost of the dispatch to one part in a million.
Each solve is a bound from below and its dispatch one from above, so when they
meet the dispatch is the best one; the time running out leaves the last one.
`values` is what every variable was at the last dispatch, to start another search
from: a model that is changed after a solve no longer answers for its variables.
"""
function _solve_curves!(pm, curves, deadline::Float64)
    solution, values = nothing, nothing
    while true
        left = deadline - time()
        left <= 0.0 && return "time_limit", false, solution, values
        JuMP.set_time_limit_sec(pm.model, left)
        result = _solve!(pm)
        ending = _ending(pm.model)
        JuMP.has_values(pm.model) || return ending, false, solution, values
        solution = result["solution"]
        values = [(v, JuMP.value(v)) for v in JuMP.all_variables(pm.model)]
        ending == "solved" || return ending, false, solution, values
        points = [JuMP.value(q.p) for q in curves]
        under = [_cost(q, p) - JuMP.value(q.cost) for (q, p) in zip(curves, points)]
        gap = sum(q.hours * max(u, 0.0) for (q, u) in zip(curves, under); init = 0.0)
        close = 1e-6 * max(1.0, abs(JuMP.objective_value(pm.model)))
        gap <= close && return ending, true, solution, values
        for (q, p, u) in zip(curves, points, under)
            u > 0.0 && _tangent!(pm.model, q, p)
        end
    end
end

# ---------------------------------------------------------------------------
# The studies
# ---------------------------------------------------------------------------

# The magnitude of every bus voltage, in the variables the model has.
function _magnitude(pm, i)
    v = PM.var(pm)
    haskey(v, :w) && return JuMP.@expression(pm.model, sqrt(v[:w][i]))
    haskey(v, :phi) && return JuMP.@expression(pm.model, 1.0 + v[:phi][i])
    haskey(v, :vr) && return JuMP.@expression(pm.model, sqrt(v[:vr][i]^2 + v[:vi][i]^2))
    return v[:vm][i]
end

function _set_aim!(pm, aim::String, request)
    model = pm.model
    p = PM.var(pm, :p)
    if aim == "losses"
        total = JuMP.AffExpr(0.0)
        for (l, i, j) in PM.ref(pm, :arcs_from)
            JuMP.add_to_expression!(total, 1.0, p[(l, i, j)])
            JuMP.add_to_expression!(total, 1.0, p[(l, j, i)])
        end
        JuMP.@objective(model, Min, total)
    elseif aim == "loading"
        reactive = haskey(PM.var(pm), :q)
        highest = JuMP.@variable(model, lower_bound = 0.0, start = 1.0)
        for (l, i, j) in PM.ref(pm, :arcs)
            rating = get(request["ratings"], string(l), nothing)
            rating === nothing && continue
            arc = (l, i, j)
            if reactive
                q = PM.var(pm, :q, arc)
                JuMP.@constraint(model, p[arc]^2 + q^2 <= rating^2 * highest^2)
            else
                JuMP.@constraint(model, p[arc] <= rating * highest)
                JuMP.@constraint(model, -p[arc] <= rating * highest)
            end
        end
        JuMP.@objective(model, Min, highest)
    elseif aim == "voltage_error"
        buses = [(i, request["targets"][string(i)]) for i in PM.ids(pm, :bus) if
                 haskey(request["targets"], string(i))]
        JuMP.@objective(model, Min, sum((_magnitude(pm, i) - v)^2 for (i, v) in buses))
    elseif aim == "redispatch"
        pg = PM.var(pm, :pg)
        JuMP.@objective(
            model, Min,
            sum((pg[i] - request["schedule"][string(i)])^2 for i in PM.ids(pm, :gen))
        )
    elseif aim != "cost"  # which is what PowerModels' own problem has
        throw(ArgumentError("there is no aim $(aim)"))
    end
    return nothing
end

# Free the reactive output of each unit from the limits the case does not give.
function _open_limits!(pm, request)
    haskey(PM.var(pm), :qg) || return nothing
    for (index, limit) in request["open"]
        index in PM.ids(pm, :gen) || continue
        output = PM.var(pm, :qg, index)
        limit == "qmin" ? JuMP.delete_lower_bound(output) : JuMP.delete_upper_bound(output)
    end
    return nothing
end

function _solve_aim(request)
    aim, formulation = request["aim"], request["formulation"]
    pm = PM.instantiate_model(request["data"], _MODELS[formulation], PM.build_opf)
    _open_limits!(pm, request)
    _set_aim!(pm, aim, request)
    # With the DC equations these two are linear programs.
    linear = formulation == "dc" && (aim == "loading" || (aim == "cost" && request["linear_cost"]))
    JuMP.set_optimizer(pm.model, linear ? _highs() : _ipopt())
    result = _solve!(pm)
    ending = _ending(pm.model)
    return Dict{String, Any}(
        "ending" => ending,
        "objective" => ending == "solved" ? JuMP.objective_value(pm.model) : nothing,
        "solution" => ending == "solved" ? result["solution"] : nothing,
    )
end

function _solve_switching(request)
    deadline = time() + request["time_limit_s"]
    pm = PM.instantiate_model(
        request["data"], DCModel, PM.build_ots; ref_extensions = [PM.ref_add_on_off_va_bounds!],
    )
    JuMP.set_optimizer(pm.model, _highs())
    curves = _least_cost!(pm)
    closed = PM.var(pm, :z_branch)
    for i in PM.ids(pm, :branch)
        JuMP.fix(closed[i], 1.0; force = true)
    end
    ending_closed, proven_closed, all_closed, start = _solve_curves!(pm, curves, deadline)
    # The dispatch with every branch closed is a plan too, so the search starts there.
    for i in request["switchable"]
        JuMP.unfix(closed[i])
    end
    start === nothing || foreach(((v, x),) -> JuMP.set_start_value(v, x), start)
    ending, proven, solution, _ = _solve_curves!(pm, curves, deadline)
    if solution === nothing && all_closed !== nothing
        solution = all_closed
    end
    return Dict{String, Any}(
        "ending" => ending,
        "proven" => proven,
        "solution" => solution,
        "ending_closed" => ending_closed,
        "proven_closed" => proven_closed,
        "closed" => all_closed,
    )
end

function _solve_expansion(request)
    pm = PM.instantiate_model(
        request["data"], DCModel, PM.build_tnep;
        ref_extensions = [PM.ref_add_on_off_va_bounds!, PM.ref_add_ne_branch!],
    )
    JuMP.set_optimizer(pm.model, _highs())
    JuMP.set_time_limit_sec(pm.model, request["time_limit_s"])
    result = _solve!(pm)
    return Dict{String, Any}(
        "ending" => _ending(pm.model),
        "proven" => _ending(pm.model) == "solved",
        "solution" => JuMP.has_values(pm.model) ? result["solution"] : nothing,
    )
end

# One network a step, with the loads the profile multiplies scaled.
function _steps(data, request)
    profile = Float64.(request["profile"])
    steps = PM.replicate(data, length(profile))
    for (n, factor) in enumerate(profile)
        network = steps["nw"][string(n)]
        network["time_elapsed"] = Float64(request["step_h"])
        for i in request["scaled_loads"]
            load = network["load"][string(i)]
            load["pd"] *= factor
            load["qd"] *= factor
        end
    end
    return steps
end

function _solve_day(data, request, deadline)
    pm = PM.instantiate_model(_steps(data, request), DCModel, PM.build_mn_opf_strg)
    JuMP.set_optimizer(pm.model, _highs())
    last_step = length(request["profile"])
    for i in PM.ids(pm, :storage; nw = last_step)
        # PowerModels leaves the end open, which would sell the energy the
        # storage started with as if it had cost nothing.
        JuMP.@constraint(
            pm.model,
            PM.var(pm, last_step, :se, i) >= PM.ref(pm, last_step, :storage, i, "energy")
        )
    end
    curves = _least_cost!(pm)
    return _solve_curves!(pm, curves, deadline)
end

function _solve_storage(request)
    deadline = time() + request["time_limit_s"]
    without = copy(request["data"])
    without["storage"] = Dict{String, Any}()
    ending_without, _, plain, _ = _solve_day(without, request, deadline)
    ending, proven, solution, _ = _solve_day(request["data"], request, deadline)
    return Dict{String, Any}(
        "ending" => ending,
        "proven" => proven,
        "solution" => solution,
        "ending_without" => ending_without,
        "without" => plain,
    )
end

const _STUDIES = Dict{String, Function}(
    "aim" => _solve_aim,
    "switching" => _solve_switching,
    "expansion" => _solve_expansion,
    "storage" => _solve_storage,
)

# JSON has no NaN and no infinity: what a model does not compute is null.
_plain(x::AbstractFloat) = isfinite(x) ? x : nothing
_plain(x::AbstractDict) = Dict{String, Any}(string(k) => _plain(v) for (k, v) in x)
_plain(x::AbstractVector) = Any[_plain(v) for v in x]
_plain(x) = x

"""
    solve_json(request::AbstractString) -> String

Solve one study. `request["study"]` names it (`_STUDIES`), `request["data"]` is
the network and the rest is the study's own. The answer has `ending` (`solved`,
`infeasible`, `unbounded`, `time_limit` or `failed`) and `solution`, PowerModels'
own solution per unit, or null where there is none.
"""
function solve_json(request::AbstractString)::String
    asked = JSON3.read(request, Dict{String, Any})
    # A list of JSON has no type, and PowerModels asks for one of numbers. A reactive limit
    # the case does not give is null: PowerModels wants a number to build with, and
    # `_open_limits!` takes the bound away again.
    asked["open"] = Tuple{Int, String}[]
    for gen in values(asked["data"]["gen"])
        for limit in ("qmin", "qmax")
            if gen[limit] === nothing
                push!(asked["open"], (gen["index"], limit))
                gen[limit] = 0.0
            end
        end
        gen["cost"] = Float64.(gen["cost"])
    end
    answer = Logging.with_logger(Logging.NullLogger()) do
        _STUDIES[asked["study"]](asked)
    end
    return JSON3.write(_plain(answer))
end

end # module
