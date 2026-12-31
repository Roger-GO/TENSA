# TensaSiennaDyn.jl: the dynamics of TENSA's Sienna engine, with
# PowerSimulationsDynamics (PSID) 0.16 and Sundials' IDA.
# Included after TensaSienna.jl, and only when a session first needs dynamics,
# so a session that only solves power flows never loads PSID. It finds the
# first module beside itself: in Main, where the tests include both files, or
# in the package that is compiled of them (`compiled/`). Every public function
# answers a JSON string and does not throw: a failure is
# {"ok": false, "stage": ..., "error": ..., "notes": [...]}, with `stage` one of
#   "not_ready"    no solved power flow, no dynamic models, or a generator in
#                  service without a dynamic model (PSID 0.16 cannot hold one);
#   "arguments"    a malformed call: tf, step, load_model, matrix_file that is
#                  not a path, disturbances that are not a JSON list of objects;
#   "disturbances" an entry of the list is refused (named by position and kind);
#   "matrix"       matrix_file outside the scratch folder, or not writable;
#   "build"        PSID refused to build or initialise the simulation;
#   "eig"          the small-signal analysis failed;
#   "internal"     an exception this module did not expect (a bug).
# A run that starts always answers ok true with its rows, whatever its status.
# The values handed to on_step are a plain Vector{Float64}.
#
# The session's System is never changed. Each call works on a deepcopy of it
# (a deepcopy of a PowerSystems System shares nothing with the original), on
# which the load model is applied, and PSID's Simulation copies that copy once
# more. Nothing is cached between calls, so a new power flow or a reload is
# always seen.

module TensaSiennaDyn

import ..TensaSienna as TS
using PowerSimulationsDynamics
using Sundials
using SparseArrays
using LinearAlgebra
using Logging
using JSON3

const PSY = TS.PSY
const PSID = PowerSimulationsDynamics
const PNM = TS.PNM
const SciMLBase = PSID.SciMLBase
const ForwardDiff = PSID.ForwardDiff

# PSID works its Jacobians out with ForwardDiff, a few columns at a time. How many is a type to
# Julia, and ForwardDiff's own choice goes with the number of states: 7 to 12 columns, whichever
# leaves the fewest over. The equations of every device would be compiled again for each of them,
# which takes longer than any choice saves, so there is one. The derivatives are the same.
const COLUMNS = 8
ForwardDiff.pickchunksize(states::Int, ::Int) = min(states, COLUMNS)

export dyn_plan_json, eig_json, tds_init_json, tds_run_json

const LOAD_MODELS = ("impedance", "power", "as-case")
const DEFAULT_STEP = 1.0 / 30.0
# An eigenvalue smaller in magnitude than this times the largest row sum of
# the state matrix is answered as zero (see eig_json).
const ZERO_EIG_TOL = 1e-9

# PSID writes its log here, inside the simulation folder (PSID's
# configure_logging). Its console logger goes to stderr; it is given a level
# no record reaches, and the file is read back for the notes.
const _PSID_LOG = PSID.SIMULATION_LOG_FILENAME
const _QUIET = Logging.AboveMaxLevel

# JSON has no NaN or infinity, and JSON3 refuses to write them: a run that
# diverges, or a matrix PSID could not invert, answers them as null.
_finite(x::AbstractFloat) = isfinite(x) ? x : nothing
_finite(x::AbstractVector{<:AbstractFloat}) = all(isfinite, x) ? x : Any[_finite(v) for v in x]
_finite(x::AbstractVector) = Any[_finite(v) for v in x]
_finite(x::NamedTuple) = map(_finite, x)
_finite(x::AbstractDict) = Dict(k => _finite(v) for (k, v) in x)
_finite(x::Tuple) = map(_finite, x)
_finite(x) = x

_to_json(obj) = TS._to_json(_finite(obj))

# ---------------------------------------------------------------------------
# Answers, notes and paths
# ---------------------------------------------------------------------------

_paths(s::TS.Session) = (joinpath(s.scratch, "sim", "x"), joinpath(s.scratch, "x"))

_clean(s::TS.Session, text) = TS._scrub(TS._first_line(string(text)), _paths(s))

_message(err) = err isa AbstractString ? String(err) : sprint(showerror, err)

function _fail(s::TS.Session, stage::AbstractString, err, notes)
    msg = _clean(s, _message(err))
    isempty(msg) && (msg = "failed at $(stage)")
    return _to_json((ok = false, stage = stage, error = msg, notes = notes))
end

_note!(notes, level, text) =
    push!(notes, Dict{String, Any}("level" => level, "text" => String(text)))

function _take_notes!(notes, logger::TS._NoteLogger, s::TS.Session)
    for (l, t) in logger.records
        _note!(notes, TS._level_name(l), TS._scrub(join(split(t), " "), _paths(s)))
    end
    empty!(logger.records)
    return notes
end

# What an "exception = (...)" line of PSID's log says, shortly: the
# exception's type, and the function a MethodError names or the message an
# exception carries. PSID logs the exception object with its backtrace.
function _exception_summary(line::AbstractString)
    m = match(r"exception\s*=\s*\(?\s*([A-Za-z_][\w.]*)\((.*)$", line)
    m === nothing && return nothing
    kind = last(split(String(m.captures[1]), '.'))
    rest = String(m.captures[2])
    if kind == "MethodError"
        f = match(r"^([\w.!#]+)", rest)
        f === nothing && return kind
        return "no method of $(last(split(f.captures[1], '.'))) for these arguments (MethodError)"
    end
    msg = match(r"^\"((?:[^\"\\]|\\.)*)\"", rest)
    msg === nothing && return kind
    return "$(kind): $(first(msg.captures[1], 300))"
end

# The records PSID wrote to its log file at warning level and above, with
# their level: the first line of each, followed for an error by what its
# exception says. The file logger writes a record as "┌ Warning: text" and
# continuation lines starting with "│", or as "[ Warning: text".
function _psid_log_records(sim_dir::AbstractString)
    out = Tuple{String, String}[]
    path = joinpath(sim_dir, _PSID_LOG)
    isfile(path) || return out
    text = try
        read(path, String)
    catch
        return out
    end
    explained = true
    for line in split(text, '\n')
        m = match(r"^[\[┌]\s*(Warning|Error):\s*(.*)$", line)
        if m === nothing
            if !explained && startswith(line, "│") && occursin("exception", line)
                summary = _exception_summary(line)
                if summary !== nothing
                    out[end] = (out[end][1], out[end][2] * " ($(summary))")
                    explained = true
                end
            end
            continue
        end
        explained = lowercase(String(m.captures[1])) != "error"
        # The file logger puts a time stamp and the process before the text.
        body = replace(String(m.captures[2]), r"^\d{4}-\d\d-\d\dT[\d:.]+\s*\[[^\]]*\]:\s*" => "")
        push!(out, (lowercase(String(m.captures[1])), String(strip(body))))
    end
    return out
end

function _take_psid_notes!(notes, s::TS.Session, sim_dir)
    for (level, text) in _psid_log_records(sim_dir)
        isempty(text) && continue
        _note!(notes, level, _clean(s, text))
    end
    return notes
end

# The first error PSID logged, else nothing.
function _psid_error(s::TS.Session, sim_dir)
    for (level, text) in _psid_log_records(sim_dir)
        level == "error" && !isempty(text) && return _clean(s, text)
    end
    return nothing
end

# The folder every simulation of this session writes into, emptied of the log
# of the call before. The removal is best effort: on Windows a handle another
# process holds on the file (a virus scanner reading what PSID just wrote)
# makes `rm` fail with EBUSY even with `force`, and a run must not fail for
# it. The log is then emptied instead where that is allowed; either way PSID's
# build opens it again with mode "w".
function _sim_dir(s::TS.Session)
    d = joinpath(s.scratch, "sim")
    mkpath(d)
    log = joinpath(d, _PSID_LOG)
    try
        isfile(log) && rm(log; force = true)
    catch err
        err isa InterruptException && rethrow()
        try
            write(log, "")
        catch
        end
    end
    return d
end

# Is `path` inside the folder `root` (and not the folder itself)?
function _inside(path::AbstractString, root::AbstractString)
    p = normpath(abspath(path))
    r = normpath(abspath(root))
    if Sys.iswindows()
        p, r = lowercase(replace(p, '/' => '\\')), lowercase(replace(r, '/' => '\\'))
    end
    r = rstrip(r, ['\\', '/'])
    return startswith(p, r * (Sys.iswindows() ? "\\" : "/")) && length(p) > length(r) + 1
end

# Run `f` with every log record of the call collected by `logger`, so that
# nothing reaches the worker's streams.
_quietly(f, logger) = Logging.with_logger(f, logger)

# Every public function runs through this: any exception that escapes the
# function's own checks is answered as JSON with stage "internal".
function _guard(f, s)
    try
        return f()
    catch err
        err isa InterruptException && rethrow()
        msg = try
            # The first lines, joined: a MethodError names its types on the
            # second line.
            text = join(first(split(strip(_message(err)), '\n'), 3), " ")
            TS._scrub(join(split(text), " "), _paths(s))
        catch
            "unexpected error"
        end
        return _to_json((ok = false, stage = "internal", error = msg, notes = Any[]))
    end
end

# ---------------------------------------------------------------------------
# The case: generators, machines, columns
# ---------------------------------------------------------------------------

_bus_number(c) = PSY.get_number(PSY.get_bus(c))
_gen_id(g) = TS._generator_id(PSY.get_name(g), _bus_number(g))

# Every generator in service (a static injector that is not a load or a
# shunt), as (static, dynamic injector or nothing), sorted by bus then id.
function _generators(sys)
    out = Tuple{Any, Any}[]
    for g in PSY.get_components(PSY.StaticInjection, sys)
        TS._is_generator(g) || continue
        PSY.get_available(g) || continue
        push!(out, (g, PSY.get_dynamic_injector(g)))
    end
    sort!(out; by = x -> (_bus_number(x[1]), _gen_id(x[1]), PSY.get_name(x[1])))
    return out
end

# The machines: generators in service with a dynamic injector, same order.
_machines(sys) = [(g, d) for (g, d) in _generators(sys) if d !== nothing]

# The machines that have a rotor speed and angle (states ω and δ), which are
# the ones the column plan carries.
_has_rotor(d) = (:ω in PSY.get_states(d)) && (:δ in PSY.get_states(d))
_rotor_machines(sys) = [(g, d) for (g, d) in _machines(sys) if _has_rotor(d)]

function _components(d)
    comps = Dict{String, String}()
    tname(x) = string(nameof(typeof(x)))
    if d isa PSY.DynamicGenerator
        comps["machine"] = tname(PSY.get_machine(d))
        comps["shaft"] = tname(PSY.get_shaft(d))
        comps["avr"] = tname(PSY.get_avr(d))
        comps["prime_mover"] = tname(PSY.get_prime_mover(d))
        comps["pss"] = tname(PSY.get_pss(d))
    elseif d isa PSY.DynamicInverter
        comps["converter"] = tname(PSY.get_converter(d))
        comps["outer_control"] = tname(PSY.get_outer_control(d))
        comps["inner_control"] = tname(PSY.get_inner_control(d))
        comps["dc_source"] = tname(PSY.get_dc_source(d))
        comps["freq_estimator"] = tname(PSY.get_freq_estimator(d))
        comps["filter"] = tname(PSY.get_filter(d))
    else
        comps["model"] = tname(d)
    end
    return comps
end

function _machine_entry(g, d)
    return (
        name = PSY.get_name(g),
        bus = _bus_number(g),
        id = _gen_id(g),
        model = string(nameof(typeof(d))),
        states = [string(st) for st in PSY.get_states(d)],
        components = _components(d),
    )
end

_sorted_buses(sys) = sort(collect(PSY.get_components(PSY.ACBus, sys)); by = PSY.get_number)

# The column plan of a time-domain run: the voltage magnitude and angle of
# every bus by ascending number, then the rotor speed and the rotor angle of
# every machine that has them, in the order of the plan's machines.
function _column_plan(sys, ext_state = nothing)
    cols = Any[]
    buses = _sorted_buses(sys)
    for b in buses
        push!(cols, (quantity = "voltage", kind = "bus", bus = PSY.get_number(b), unit = "pu"))
    end
    for b in buses
        push!(cols, (quantity = "angle", kind = "bus", bus = PSY.get_number(b), unit = "rad"))
    end
    rotor = _rotor_machines(sys)
    for (quantity, unit) in (("rotor_speed", "pu"), ("rotor_angle", "rad"))
        for (g, _) in rotor
            push!(cols, (quantity = quantity, kind = "generator", bus = _bus_number(g), id = _gen_id(g), unit = unit))
        end
    end
    if ext_state !== nothing
        for branch in ext_state.branches
            for quantity in ("i_from", "i_to")
                push!(cols, (quantity = quantity, kind = "branch", from = branch.from,
                             to = branch.to, ckt = branch.ckt, unit = "pu"))
            end
        end
    end
    return cols
end

# A generator in service without a dynamic model is wrapped by PSID as a
# static injector, which PSID 0.16 can do for a Source (an infinite bus) only:
# for anything else its build fails with a MethodError of StaticWrapper.
_psid_can_hold_static(g) = hasmethod(PSID.StaticWrapper, Tuple{typeof(g), Int})

# The source a classical machine without inertia is, as TensaSiennaCase.jl keeps it on the
# unit: the unit stays a generator with its limits and cost for every other study.
function _held_source(g)
    held = get(PSY.get_ext(g), "tensa", nothing)
    return held isa AbstractDict ? get(held, "source", nothing) : nothing
end

# Put a source behind its impedance in the place of each such unit, as PowerSystems' reader
# does for the record. PSID's source is per unit of the system base.
function _sources_in_place!(sys)
    base = PSY.get_base_power(sys)
    for g in collect(PSY.get_components(PSY.ThermalStandard, sys))
        held = _held_source(g)
        held === nothing && continue
        ratio = base / PSY.get_base_power(g)
        x = Float64(held["x"]) * ratio
        source = PSY.Source(;
            name = PSY.get_name(g),
            available = PSY.get_available(g),
            bus = PSY.get_bus(g),
            active_power = PSY.get_active_power(g),
            reactive_power = PSY.get_reactive_power(g),
            R_th = Float64(held["r"]) * ratio,
            X_th = iszero(x) ? 1e-6 : x,
            base_power = base,
        )
        PSY.remove_component!(sys, g)
        PSY.add_component!(sys, source)
    end
    return nothing
end

function _unsimulated_static(sys)
    return [
        g for (g, d) in _generators(sys) if
        d === nothing && !_psid_can_hold_static(g) && _held_source(g) === nothing
    ]
end

# How the name of the load begins that stands for a unit whose dynamic models are left out.
const CONSTANT_POWER = "tensa-power-"

# The part of its first voltage down to which such a unit gives constant power. It is the same in
# every engine (tensa/engines/left_without.py), so whoever loads this module says it.
const KEEPS_DOWN_TO = Ref(NaN)

function keep_power_down_to(part)
    0.0 < part < 1.0 || error("the part $(part) is not between 0 and 1")
    KEEPS_DOWN_TO[] = Float64(part)
    return nothing
end

# Whether every dynamic model of a unit was left out of the System when it was built, which the
# user asked for. Such a unit gives in a run the power it starts from.
function _is_left_out(s::TS.Session, g)
    at = (string(_bus_number(g)), _gen_id(g))
    return any(row -> (string(row["bus"]), string(row["id"])) == at, s.unsupported)
end

# Put a source of power in the place of each of `units` in the copy, by their names. PSID has none.
# A load that draws the opposite stands for it in the System, and `UnitWithoutModel` in the run.
function _constant_powers_in_place!(sys, units)
    PSY.with_units_base(sys, PSY.UnitSystem.SYSTEM_BASE) do
        base = PSY.get_base_power(sys)
        for name in units
            g = PSY.get_component(PSY.StaticInjection, sys, name)
            p, q, bus = PSY.get_active_power(g), PSY.get_reactive_power(g), PSY.get_bus(g)
            unit = Dict{String, Any}("bus" => _bus_number(g), "id" => _gen_id(g))
            PSY.remove_component!(sys, g)
            PSY.add_component!(sys, PSY.StandardLoad(;
                name = CONSTANT_POWER * name, available = true, bus = bus, base_power = base,
                constant_active_power = -p, constant_reactive_power = -q,
                ext = Dict{String, Any}("tensa" => unit),
            ))
        end
    end
    return nothing
end

# PSID takes the speed the network turns at from a machine at the reference bus, and builds nothing
# where none is there. The unit of that bus can be one that runs without its models. The largest
# machine takes its place then: the angles are told from it, and nothing else depends on it.
function _reference_at_a_machine!(sys)
    is_reference(bus) = PSY.get_bustype(bus) in (PSY.ACBusTypes.REF, PSY.ACBusTypes.SLACK)
    units = [(g, d) for (g, d) in _generators(sys) if d !== nothing || _psid_can_hold_static(g)]
    any(u -> is_reference(PSY.get_bus(u[1])), units) && return nothing
    turning = [(g, d) for (g, d) in units if d !== nothing && any(in(PSY.get_states(d)), (:ω, :ω_oc))]
    isempty(turning) && return nothing
    _, at = findmax(u -> PSY.get_base_power(u[1]), turning)
    for bus in PSY.get_components(is_reference, PSY.ACBus, sys)
        PSY.set_bustype!(bus, PSY.ACBusTypes.PQ)
    end
    PSY.set_bustype!(PSY.get_bus(turning[at][1]), PSY.ACBusTypes.REF)
    return nothing
end

_stands_for_unit(l) = startswith(PSY.get_name(l), CONSTANT_POWER)

# The loads of the copy that stand for units without a model, and the bus and id of each unit.
_unit_loads(sys) = [l for l in PSY.get_components(PSY.StandardLoad, sys) if _stands_for_unit(l)]
_units_without_models(sys) = sort!([
    (bus = PSY.get_ext(l)["tensa"]["bus"], id = PSY.get_ext(l)["tensa"]["id"]) for l in _unit_loads(sys)
])

# A unit without a model in a simulation: the power it gives, on the system base, down to the
# square of the voltage `kept`, and below that the admittance that gives it there.
mutable struct UnitWithoutModel
    name::String
    bus_ix::Int
    p::Float64
    q::Float64
    kept::Float64
end

PSY.get_name(unit::UnitWithoutModel) = unit.name
PSID.get_bus_ix(unit::UnitWithoutModel) = unit.bus_ix

function PSID.device!(
    voltage_r::T, voltage_i::T, current_r::AbstractArray{T}, current_i::AbstractArray{T},
    ::AbstractArray{T}, ::AbstractArray{T}, unit::UnitWithoutModel, t,
) where {T <: PSID.ACCEPTED_REAL_TYPES}
    per = 1.0 / max(voltage_r^2 + voltage_i^2, unit.kept)
    current_r[1] += per * (voltage_r * unit.p + voltage_i * unit.q)
    current_i[1] += per * (voltage_i * unit.p - voltage_r * unit.q)
    return
end

# PSID puts the loads of a bus together in one. The loads that stand for units are kept out of it
# and follow the law above. The types are narrower than those of PSID's own method, which this
# one calls for the rest.
function PSID._construct_load_wrapper(
    lookup::Dict{Int, Int}, map_bus_load::Dict{PSY.Bus, Vector{PSY.ElectricLoad}},
    sys_base_power::Float64, sys::PSY.System,
)
    units = Any[]
    others = Dict{PSY.Bus, Vector{PSY.ElectricLoad}}()
    for (bus, loads) in map_bus_load
        rest = filter(l -> !_stands_for_unit(l), loads)
        isempty(rest) || (others[bus] = rest)
        for l in loads
            _stands_for_unit(l) || continue
            isnan(KEEPS_DOWN_TO[]) && error("nothing has said down to which voltage a unit gives its power")
            ratio = PSY.get_base_power(l) / sys_base_power
            push!(units, UnitWithoutModel(
                PSY.get_name(l), lookup[PSY.get_number(bus)], -l.constant_active_power * ratio,
                -l.constant_reactive_power * ratio, (KEEPS_DOWN_TO[] * PSY.get_magnitude(bus))^2,
            ))
        end
    end
    wrapped = invoke(
        PSID._construct_load_wrapper,
        Tuple{Dict{Int, Int}, Dict{PSY.Bus, Vector{PSY.ElectricLoad}}, Any, PSY.System},
        lookup, others, sys_base_power, sys,
    )
    return isempty(units) ? wrapped : Any[wrapped..., units...]
end

# The buses of the units that would give a constant power in a part of the network where no unit
# has a dynamic model: nothing sets the frequency there.
function _without_a_machine(s::TS.Session, left_out)
    isempty(left_out) && return Int[]
    part = _parts_of_buses(s.sys, [br for br in PSY.get_components(PSY.ACBranch, s.sys) if PSY.get_available(br)])
    driven = Set(part[_bus_number(g)] for (g, _) in _generators(s.sys) if !(g in left_out))
    return sort!(unique(_bus_number(g) for g in left_out if !(part[_bus_number(g)] in driven)))
end

# What must hold before anything is built: a solved power flow, at least one
# dynamic injector, and no generator in service that PSID cannot simulate.
# `covered` is the set of (bus, id) addresses an ext.sienna document's
# inverters name: those generators get a dynamic model when the ext is
# applied, so they are neither the one dynamic model the run needs nor a
# generator without one. With no ext, `covered` is empty and the check is
# exactly what it was.
function _readiness(s::TS.Session, covered = Set{Tuple{Int, String}}())
    s.pflow_solved || return "solve the power flow first"
    machines = [(g, d) for (g, d) in _machines(s.sys)]
    if isempty(machines) && isempty(covered)
        return "the case has no dynamic models"
    end
    static = [g for g in _unsimulated_static(s.sys) if !((_bus_number(g), _gen_id(g)) in covered)]
    left_out = filter(g -> _is_left_out(s, g), static)
    alone = _without_a_machine(s, left_out)
    isempty(alone) || return "no generator in the part of the network with bus $(join(alone, ", ")) " *
                             "has a dynamic model that Sienna has, so nothing sets its frequency"
    filter!(g -> !(g in left_out), static)
    if !isempty(static)
        names = join(["bus $(_bus_number(g)) id $(_gen_id(g))" for g in first(static, 10)], ", ")
        more = length(static) > 10 ? " and $(length(static) - 10) more" : ""
        return "PSID 0.16 cannot simulate a generator in service without a dynamic model: $(names)$(more)"
    end
    return _unmeasured_inputs(s.sys)
end

function _check_load_model(load_model)
    load_model isa AbstractString && String(load_model) in LOAD_MODELS && return nothing
    return "unknown load model $(repr(load_model)); one of $(join(LOAD_MODELS, ", "))"
end

# ---------------------------------------------------------------------------
# Load model
# ---------------------------------------------------------------------------

# Whether a load can be converted, and if not why. Loads out of service are
# neither converted nor listed.
function _load_action(load)
    PSY.get_dynamic_injector(load) === nothing || return "it has a dynamic model"
    (load isa PSY.StandardLoad || load isa PSY.PowerLoad) && return :convert
    return "a $(nameof(typeof(load))) is not converted"
end

_loads(sys) = sort(
    [l for l in PSY.get_components(PSY.ElectricLoad, sys) if
     TS._is_load(l) && PSY.get_available(l) && !_stands_for_unit(l)];
    by = l -> (_bus_number(l), PSY.get_name(l)),
)

# The shares of constant impedance, current and power the case gives a load, as (p, q), or
# nothing where it says none. A load of TENSA's says so in its ext, since a StandardLoad with
# nothing but a constant power is how one with no shares stands in the System, and a power of
# zero has no parts to read them off. For a load of another System the parts are all there is:
# with nothing but a constant power it says nothing of the voltage.
function _shares(l)
    l isa PSY.StandardLoad || return nothing
    tensa = get(PSY.get_ext(l), "tensa", nothing)
    held = tensa isa AbstractDict ? get(tensa, "held", nothing) : nothing
    if held isa AbstractDict && haskey(held, "zip")
        given = first(held["zip"])
        given === nothing && return nothing
        return (p = Float64.(collect(given["p"])), q = Float64.(collect(given["q"])))
    end
    p = [PSY.get_impedance_active_power(l), PSY.get_current_active_power(l), PSY.get_constant_active_power(l)]
    q = [PSY.get_impedance_reactive_power(l), PSY.get_current_reactive_power(l), PSY.get_constant_reactive_power(l)]
    tensa isa AbstractDict || any(!iszero, (p[1], p[2], q[1], q[2])) || return nothing
    share(parts) = iszero(sum(parts)) ? [0.0, 0.0, 1.0] : parts ./ sum(parts)
    return (p = share(p), q = share(q))
end

# What the load model does to the loads of `sys`: the count it makes one of its
# laws and the loads with a model of their own, with why. As the case has them, a load
# follows its shares and one without any is a constant impedance. Changes nothing.
function _load_plan(sys, load_model)
    left = Any[]
    converted = 0
    for l in _loads(sys)
        a = _load_action(l)
        if a === :convert
            converted += load_model != "as-case" || _shares(l) === nothing
        else
            tensa = get(PSY.get_ext(l), "tensa", nothing)
            key = tensa isa AbstractDict ? get(tensa, "key", nothing) : nothing
            push!(left, (name = PSY.get_name(l), bus = _bus_number(l), key = key, reason = a))
        end
    end
    return (converted = converted, left = left)
end

# Apply the load model to `sys` (a copy), at the voltages the power flow
# stored. "impedance": every load becomes a FixedAdmittance at its solved
# voltage and its own power is set to zero. An admittance means the same to
# PowerFlows and to PSID, while a StandardLoad's impedance part does not
# (PowerFlows 0.16 reads it as power at 1.0 pu, PSID 0.16 as power at the
# solved voltage). "power": every load draws its solved power as constant
# power. "as-case": a load with shares keeps them, its current and impedance
# parts put at the solved voltage for the same reason, and one with none
# becomes the FixedAdmittance.
function _apply_load_model!(sys, load_model)
    plan = _load_plan(sys, load_model)
    PSY.with_units_base(sys, PSY.UnitSystem.SYSTEM_BASE) do
        for l in _loads(sys)
            _load_action(l) === :convert || continue
            bus = PSY.get_bus(l)
            v0 = PSY.get_magnitude(bus)
            p, q = TS._load_pq(l, v0)
            shared = load_model == "as-case" && _shares(l) !== nothing
            if shared
                PSY.set_current_active_power!(l, PSY.get_current_active_power(l) * v0)
                PSY.set_current_reactive_power!(l, PSY.get_current_reactive_power(l) * v0)
                PSY.set_impedance_active_power!(l, PSY.get_impedance_active_power(l) * v0^2)
                PSY.set_impedance_reactive_power!(l, PSY.get_impedance_reactive_power(l) * v0^2)
            elseif load_model != "power"
                # S = V^2 conj(Y): G = P / V^2, B = -Q / V^2.
                PSY.add_component!(
                    sys,
                    PSY.FixedAdmittance(;
                        name = _converted_name(l),
                        available = true,
                        bus = bus,
                        Y = complex(p / v0^2, -q / v0^2),
                    ),
                )
                _set_load_power!(l, 0.0, 0.0)
            else
                _set_load_power!(l, p, q)
            end
        end
    end
    return plan
end

# The FixedAdmittance a load that is a constant impedance becomes.
_converted_name(l) = "tensa-zload-" * PSY.get_name(l)

# Make a load draw (p, q) per unit on the system base as constant power.
function _set_load_power!(l, p, q)
    if l isa PSY.StandardLoad
        PSY.set_constant_active_power!(l, p)
        PSY.set_constant_reactive_power!(l, q)
        PSY.set_current_active_power!(l, 0.0)
        PSY.set_current_reactive_power!(l, 0.0)
        PSY.set_impedance_active_power!(l, 0.0)
        PSY.set_impedance_reactive_power!(l, 0.0)
    else
        PSY.set_active_power!(l, p)
        PSY.set_reactive_power!(l, q)
    end
    return nothing
end

# The lag, in seconds, a second-order block with no lag of its own is given in a run. It is given
# twice: with one, x1 below would jump with the input at a switching, and IDA does not get
# past that.
const LEAST_LAG = 1.0e-4

# The one an eigenvalue analysis gives, once: the square of it in the state matrix would make
# every slow mode one the solver cannot tell from zero. It delays the stabiliser of a machine that
# swings at 1.3 Hz by 5e-3 degrees a block, which with a high gain is 3e-4 in its mode.
const LEAST_LAG_OF_MODES = 1.0e-5

# The second-order blocks of PSID's models, each by the coefficients of s and s^2 in its
# denominator and what makes them those of a lag of `a` and one of `b`.
_second_order_blocks(c::PSY.IEEEST) = (
    (PSY.get_A3(c), PSY.get_A4(c), "A3, A4", (a, b) -> (PSY.set_A3!(c, a + b); PSY.set_A4!(c, a * b))),
    (PSY.get_A1(c), PSY.get_A2(c), "A1, A2", (a, b) -> (PSY.set_A1!(c, a + b); PSY.set_A2!(c, a * b))),
)
_second_order_blocks(c::Union{PSY.DEGOV, PSY.DEGOV1}) = (
    (PSY.get_T1(c), PSY.get_T1(c) * PSY.get_T2(c), "T1, T1 T2", (a, b) -> (PSY.set_T1!(c, a + b); PSY.set_T2!(c, a * b / (a + b)))),
    (PSY.get_T5(c) + PSY.get_T6(c), PSY.get_T5(c) * PSY.get_T6(c), "T5, T6", (a, b) -> (PSY.set_T5!(c, b); PSY.set_T6!(c, a))),
)
_second_order_blocks(_) = ()

# A record switches a second-order block off with zeros. PSID writes the block as
# 0 = u - a1 x1 - x2, dx2/dt = x1, which with a1 = 0 and no s^2 term leaves nothing to find
# x1 from: the eigenvalue analysis meets a singular matrix and a run has an equation the
# solver cannot take. Such a block gets one of the lags above, far under what a run or a mode
# of a machine sees. Answers what was changed, a sentence for each device.
function _give_blocks_a_lag!(sys, twice::Bool)
    said = String[]
    lag = twice ? LEAST_LAG : LEAST_LAG_OF_MODES
    for (g, d) in _generators(sys)
        d isa PSY.DynamicGenerator || continue
        for c in (PSY.get_pss(d), PSY.get_prime_mover(d))
            switched_off = [b for b in _second_order_blocks(c) if b[1] == 0.0 && b[2] == 0.0]
            isempty(switched_off) && continue
            foreach(b -> b[4](lag, twice ? lag : 0.0), switched_off)
            zeros = join((b[3] for b in switched_off), ", ", " and ")
            push!(
                said,
                "$(nameof(typeof(c))) at bus $(_bus_number(g)), id $(_gen_id(g)): $(zeros) are zero, " *
                "which Sienna's equations have no solution for. Each block they switch off has $(twice ? "two lags" : "a lag") of " *
                "$(round(1000 * lag; sigdigits = 1)) ms in its place, which adds modes near $(-round(Int, 1 / lag)) 1/s.",
            )
        end
    end
    return said
end

# What a record of an IEEEST has its stabiliser measure, by input code. PSID runs it on the rotor
# speed (1) alone. It has no bus frequency (code 2 gives it the speed of the whole system, which
# hardly moves), starts its last filter wrongly from a signal that is not zero in steady state (3
# and 5), stops on an undefined name for the accelerating power (4) and has nothing for 6.
const NOT_MEASURED = Dict(
    0 => "no signal",
    2 => "the frequency of the bus",
    3 => "the electrical power",
    4 => "the accelerating power",
    5 => "the bus voltage",
    6 => "the derivative of the bus voltage",
)

# Why PSID cannot run a stabiliser of `sys`: it would take another signal than the record
# names, or not start. `nothing` when it can run them all.
function _unmeasured_inputs(sys)
    refused = String[]
    for (g, d) in _generators(sys)
        d isa PSY.DynamicGenerator || continue
        pss = PSY.get_pss(d)
        pss isa PSY.IEEEST || continue
        code = PSY.get_input_code(pss)
        code == 1 && continue
        what = get(NOT_MEASURED, code, "a signal Sienna does not know")
        push!(refused, "IEEEST at bus $(_bus_number(g)), id $(_gen_id(g)) takes $(what) (input code $(code))")
    end
    isempty(refused) && return nothing
    more = length(refused) > 10 ? " and $(length(refused) - 10) more" : ""
    return "Sienna's stabiliser runs on the speed of its rotor (input code 1) and on no other signal: " *
           join(first(refused, 10), "; ") * "$(more). Run the analysis on another engine, or give the stabiliser that input"
end

# An ESST1A adds the stabiliser where its record says (VOS, 1 or 2), and PSID has no voltage
# reference for one that says neither. It gets the first, where ANDES adds it too.
function _place_stabilisers!(sys)
    for (_, d) in _generators(sys)
        d isa PSY.DynamicGenerator || continue
        avr = PSY.get_avr(d)
        avr isa PSY.ESST1A && !(PSY.get_PSS_flags(avr) in (1, 2)) && PSY.set_PSS_flags!(avr, 1)
    end
    return nothing
end

# Take the buses out of service off the copy, with what is on them, which is out of service as
# well: PSID starts from the voltage of every bus and its network has none for these.
function _without_isolated_buses!(sys)
    gone = [
        b for b in PSY.get_components(PSY.ACBus, sys) if
        PSY.get_bustype(b) == PSY.ACBusTypes.ISOLATED || !PSY.get_available(b)
    ]
    isempty(gone) && return nothing
    numbers = Set(PSY.get_number(b) for b in gone)
    for br in collect(PSY.get_components(PSY.ACBranch, sys))
        any(in(numbers), TS._arc_numbers(br)) && PSY.remove_component!(sys, br)
    end
    for arc in collect(PSY.get_components(PSY.Arc, sys))
        (PSY.get_number(PSY.get_from(arc)) in numbers || PSY.get_number(PSY.get_to(arc)) in numbers) &&
            PSY.remove_component!(sys, arc)
    end
    for c in collect(PSY.get_components(PSY.StaticInjection, sys))
        _bus_number(c) in numbers || continue
        d = PSY.get_dynamic_injector(c)
        d === nothing || PSY.remove_component!(sys, d)
        PSY.remove_component!(sys, c)
    end
    foreach(b -> PSY.remove_component!(sys, b), gone)
    return nothing
end

# A simulation starts from the power flow of the session, whose voltages and powers stand in the
# copy (`_prepared_copy`). PSID solves it again with PowerFlows and stores it by rules of
# PowerFlows, which stop on a case that has a solution: units of one bus that are past their
# limits or have none, and a phase shifter in parallel with another branch. They also move power
# between the units of a bus. The limits of a unit have no other part in a simulation. This method
# is for a System only, so it stands before PSID's own, which takes anything.
PSID.solve_and_save_powerflow!(::Any, ::PSY.System, ::Any) = true

# PSID works out the current into a bus from the column of its admittance matrix where it is the row
# (`network_model`), which is the network with every phase shift the other way round. So the
# shifts of the copy are turned round, and the network of the simulation is the one of the case.
function _turn_phase_shifts!(sys)
    for br in PSY.get_components(PSY.PhaseShiftingTransformer, sys)
        PSY.set_α!(br, -PSY.get_α(br))
    end
    return nothing
end

# The copy of the session's System a call works on, with the load model
# applied, what became of the loads, and what else was changed in the models.
function _prepared_copy(s::TS.Session, load_model; for_modes = false, covered = Set{Tuple{Int, String}}())
    sys = deepcopy(s.sys)
    constant = [
        PSY.get_name(g) for g in _unsimulated_static(sys) if
        _is_left_out(s, g) && !((_bus_number(g), _gen_id(g)) in covered)
    ]
    _without_isolated_buses!(sys)
    TS._fix_switched_shunts!(sys)
    _turn_phase_shifts!(sys)
    _sources_in_place!(sys)
    # PSID counts a unit that is not committed as out of service. Whether it is in service is
    # what the case says; the commitment before the first hour is for the operations studies.
    for g in PSY.get_available_components(PSY.ThermalStandard, sys)
        PSY.set_status!(g, true)
    end
    _place_stabilisers!(sys)
    changed = _give_blocks_a_lag!(sys, !for_modes)
    loads = _apply_load_model!(sys, load_model)
    _constant_powers_in_place!(sys, constant)
    _reference_at_a_machine!(sys)
    return sys, loads, changed
end

# ---------------------------------------------------------------------------
# ext.sienna: Sienna-native dynamic components
# ---------------------------------------------------------------------------

# The inverter parameter sets, the same ids as the Python table
# INVERTER_PARAMETER_SETS of tensa/engines/sienna/ext.py (a unit test holds
# the two to the same ids). The values are PSID 0.16.2's own test data, in
# test/data_tests of the installed package. "gfl-omib" is inv_gfoll of
# test24.jl (lines 13-24): converter_low_power (dynamic_test_data.jl line
# 287), outer_control_gfoll (354-362), current_mode_inner (388-392),
# dc_source_lv (292), reduced_pll (315-319) and filt_gfoll (297).
# "gfm-omib" is inv_case78 of dynamic_test_data.jl (660-671):
# converter_high_power (289), outer_control (324-332), inner_control
# (375-386), dc_source_lv (292), pll (309-313) and filt (296).
const INVERTER_SETS = Dict{String, Function}(
    # inv_gfoll of PSID 0.16.2's test/data_tests/test24.jl.
    "gfl-omib" => (base_power) -> PSY.DynamicInverter(;
        name = "",
        ω_ref = 1.0,
        converter = PSY.AverageConverter(; rated_voltage = 690.0, rated_current = 2.75),
        outer_control = PSY.OuterControl(
            PSY.ActivePowerPI(; Kp_p = 2.0, Ki_p = 30.0, ωz = 0.132 * 2.0 * pi * 50.0),
            PSY.ReactivePowerPI(; Kp_q = 2.0, Ki_q = 30.0, ωf = 0.132 * 2.0 * pi * 50.0),
        ),
        inner_control = PSY.CurrentModeControl(; kpc = 0.37, kic = 0.7, kffv = 1.0),
        dc_source = PSY.FixedDCSource(; voltage = 600.0),
        freq_estimator = PSY.ReducedOrderPLL(; ω_lp = 1.32 * 2.0 * pi * 50.0, kp_pll = 2.0, ki_pll = 20.0),
        filter = PSY.LCLFilter(; lf = 0.009, rf = 0.016, cf = 2.5, lg = 0.002, rg = 0.003),
        base_power = base_power,
    ),
    # inv_case78 of PSID 0.16.2's test/data_tests/dynamic_test_data.jl.
    "gfm-omib" => (base_power) -> PSY.DynamicInverter(;
        name = "",
        ω_ref = 1.0,
        converter = PSY.AverageConverter(; rated_voltage = 138.0, rated_current = 100.0),
        outer_control = PSY.OuterControl(
            PSY.VirtualInertia(; Ta = 2.0, kd = 400.0, kω = 20.0),
            PSY.ReactivePowerDroop(; kq = 0.2, ωf = 1000.0),
        ),
        inner_control = PSY.VoltageModeControl(;
            kpv = 0.59, kiv = 736.0, kffv = 0.0, rv = 0.0, lv = 0.2,
            kpc = 1.27, kic = 14.3, kffi = 0.0, ωad = 50.0, kad = 0.2,
        ),
        dc_source = PSY.FixedDCSource(; voltage = 600.0),
        freq_estimator = PSY.KauraPLL(; ω_lp = 500.0, kp_pll = 0.084, ki_pll = 4.69),
        filter = PSY.LCLFilter(; lf = 0.08, rf = 0.003, cf = 0.074, lg = 0.2, rg = 0.01),
        base_power = base_power,
    ),
)

# What the ext applied to one run: the dynamic branches with their addresses
# (for the column plan) and their series admittance (for the per-step
# currents).
struct _ExtState
    branches::Vector{NamedTuple{(:from, :to, :ckt, :y), Tuple{Int, Int, String, ComplexF64}}}
end

# PowerSystems' PSS/E reader replaces a generator that has no .dyr record by
# a PSY.Source, a voltage source behind the record's ZSORCE, named as the
# generator was (_add_dyn_injectors! in its parsers/psse_dynamic_data.jl), and
# such a generator is exactly the one an inverter is given to. PSID 0.16.2
# cannot simulate an inverter on a Source: its DynamicWrapper for a Source
# asserts that the dynamic device has the Source's X_th and R_th, which only a
# PeriodicVariableSource has, and the build fails with a MethodError of
# get_X_th (src/base/device_wrapper.jl). So in the run's copy the Source is
# replaced by a ThermalStandard of the same name on the same bus, with the
# Source's dispatch and power base, rated at the apparent power of that
# dispatch, which PSID's generic DynamicWrapper takes as the static device of
# an inverter. The session's System keeps its Source. Answers the new
# ThermalStandard.
function _generator_for_inverter!(sys, src::PSY.Source)
    base = PSY.get_base_power(src)
    p_mw, q_mvar = PSY.with_units_base(sys, PSY.UnitSystem.NATURAL_UNITS) do
        PSY.get_active_power(src), PSY.get_reactive_power(src)
    end
    p, q = p_mw / base, q_mvar / base
    rating = abs(complex(p, q))
    rating > 0 || (rating = 1.0)
    thermal = PSY.ThermalStandard(;
        name = PSY.get_name(src),
        available = true,
        status = true,
        bus = PSY.get_bus(src),
        active_power = p,
        reactive_power = q,
        rating = rating,
        active_power_limits = (min = min(p, 0.0), max = max(p, rating)),
        reactive_power_limits = (min = -rating, max = rating),
        ramp_limits = nothing,
        operation_cost = PSY.ThermalGenerationCost(nothing),
        base_power = base,
    )
    PSY.remove_component!(sys, src)
    PSY.add_component!(sys, thermal)
    return thermal
end

# Apply the validated ext.sienna document to `sys` (the run's own copy).
# `ext` is the parsed JSON object. Answers (ext_state, notes, error or
# nothing). Never throws for a target the System does not hold: the Python
# side has validated the document against the same topology, so a miss here
# means the two disagree, which is answered as an error naming the target.
function _apply_ext!(sys, ext)
    notes = Any[]
    state = _ExtState(NamedTuple{(:from, :to, :ckt, :y), Tuple{Int, Int, String, ComplexF64}}[])
    for raw in get(ext, "dynamic_branches", Any[])
        f, t, ckt = Int(raw["from"]), Int(raw["to"]), String(raw["ckt"])
        br = TS._find_branch(sys, f, t, ckt)
        br === nothing && return nothing, notes, "ext.sienna: there is no branch $(f)-$(t) circuit $(ckt)"
        r, x = PSY.get_r(br), PSY.get_x(br)
        y = 1.0 / complex(r, x)
        # PSID keeps the charging of such a line on its buses and has no conductance there.
        TS._is_line(br) && TS._losses_as_shunts!(sys, [br])
        # PowerSystems' add_component! of a DynamicBranch takes the static
        # branch it wraps out of the System and puts the dynamic one in its
        # place (PSID's own tests, data_tests/test11.jl and test25.jl). The
        # wrapped branch must stay available: it is the same object, and
        # switching it off takes the line out of the network.
        dyn = PSY.DynamicBranch(br)
        PSY.add_component!(sys, dyn)
        push!(state.branches, (from = f, to = t, ckt = ckt, y = y))
        _note!(notes, "info", "branch $(f)-$(t) circuit $(ckt) is a DynamicBranch")
    end
    for raw in get(ext, "inverters", Any[])
        bus, id = Int(raw["bus"]), String(raw["id"])
        set_id = String(raw["parameter_set"])
        found = nothing
        for (g, d) in _generators(sys)
            _bus_number(g) == bus && _gen_id(g) == id && (found = (g, d); break)
        end
        found === nothing && return nothing, notes, "ext.sienna: there is no generator at bus $(bus) with id $(id)"
        g, d = found
        d === nothing || return nothing, notes, "ext.sienna: the generator at bus $(bus) id $(id) already has a dynamic model"
        build = get(INVERTER_SETS, set_id, nothing)
        build === nothing && return nothing, notes, "ext.sienna: unknown inverter parameter set $(set_id)"
        g isa PSY.Source && (g = _generator_for_inverter!(sys, g))
        inverter = build(PSY.get_base_power(g))
        PSY.set_name!(inverter, PSY.get_name(g))
        # A dynamic injector is attached to the static one it stands on, whose
        # bus and setpoints it takes (PowerSystems' add_component! with the
        # static injector, as PSID's tests attach their inverters).
        PSY.add_component!(sys, inverter, g)
        _note!(notes, "info", "generator at bus $(bus) id $(id) runs as an inverter ($(set_id))")
    end
    return state, notes, nothing
end

# The (bus, id) addresses an ext document's inverters name, for _readiness.
function _ext_coverage(ext)
    covered = Set{Tuple{Int, String}}()
    ext === nothing && return covered
    for raw in get(ext, "inverters", Any[])
        push!(covered, (Int(raw["bus"]), String(raw["id"])))
    end
    return covered
end

# ---------------------------------------------------------------------------
# Building a simulation
# ---------------------------------------------------------------------------

# Build PSID's simulation of `sys` over `tspan` with the given perturbations.
# Answers (sim or nothing, error text or nothing, seconds). Never throws.
#
# PSID solves for the initial state from a first guess, which some of its models start from a
# wrong value (the washout of an IEEEST). In a case without a governor and without an
# infinite bus nothing holds the speed there: the Jacobian is singular, and the solve can
# drift to a speed PSID refuses. So each rotor has damping while the state is solved for,
# whose torque is zero at rated speed, where the state is. The simulation reads the damping
# of the case, which is put back before anything is run.
function _build(s, sys, sim_dir, tspan, perts)
    sim = nothing
    err = nothing
    damping = Dict(PSY.get_name(d) => PSY.get_D(PSY.get_shaft(d)) for (_, d) in _rotor_machines(sys))
    function damp!(machines, extra)
        for d in machines
            haskey(damping, PSY.get_name(d)) && PSY.set_D!(PSY.get_shaft(d), damping[PSY.get_name(d)] + extra)
        end
        return nothing
    end
    damp!((d for (_, d) in _rotor_machines(sys)), 1.0)
    t = @elapsed try
        sim = PSID.Simulation(
            PSID.ResidualModel,
            sys,
            sim_dir,
            tspan,
            perts;
            console_level = _QUIET,
            file_level = Logging.Warn,
            disable_timer_outputs = true,
        )
    catch e
        err = _clean(s, _message(e))
    end
    damp!((d for (_, d) in _rotor_machines(sys)), 0.0)
    # The simulation works on copies of the devices.
    if sim !== nothing && sim.inputs !== nothing
        damp!((w.device for w in PSID.get_dynamic_injectors(sim.inputs)), 0.0)
    end
    if err === nothing && (sim === nothing || sim.status != PSID.BUILT)
        reason = _psid_error(s, sim_dir)
        status = sim === nothing ? "none" : string(sim.status)
        err = reason === nothing ? "PSID could not build the simulation (status $(status))" :
              "PSID could not build the simulation: $(reason)"
    end
    return err === nothing ? sim : nothing, err, t
end

# The name PSID keys a machine by in its state index.
function _index_name(index, g, d)
    for name in (PSY.get_name(d), PSY.get_name(g))
        haskey(index, name) && return name
    end
    return nothing
end

# (bus number, id) of the generator a PSID device name belongs to.
function _device_address(sys, name)
    g = PSY.get_component(PSY.StaticInjection, sys, name)
    g === nothing && return (0, "")
    return (_bus_number(g), _gen_id(g))
end

# ---------------------------------------------------------------------------
# dyn_plan_json
# ---------------------------------------------------------------------------

"""
    dyn_plan_json(s; load_model = "as-case") -> String

What a dynamic run of this session is made of, without building anything:
whether it can run (and why not), the machines with PSID's state names in
PSID's order (`PSY.get_states`), the generators in service without a dynamic
model, what the load model converts, and the column plan of a run.
"""
function dyn_plan_json(s::TS.Session; load_model = "as-case")::String
    return _guard(s) do
        bad = _check_load_model(load_model)
        bad === nothing || return _fail(s, "arguments", bad, Any[])
        reason = _readiness(s)
        machines = Any[]
        static = Any[]
        for (g, d) in _generators(s.sys)
            if d === nothing
                push!(static, (name = PSY.get_name(g), bus = _bus_number(g), id = _gen_id(g)))
            else
                push!(machines, _machine_entry(g, d))
            end
        end
        return _to_json((
            ok = true,
            ready = reason === nothing,
            reason = reason,
            load_model = String(load_model),
            machines = machines,
            static_generators = static,
            loads = _load_plan(s.sys, String(load_model)),
            columns = _column_plan(s.sys),
        ))
    end
end

# ---------------------------------------------------------------------------
# eig_json
# ---------------------------------------------------------------------------

# The eigenvalues with every one smaller in magnitude than ZERO_EIG_TOL times
# the largest row sum of the state matrix `A` answered as exactly zero; also
# how many were changed and the tolerance.
function _settle_zero(eigenvalues, A)
    eigs = Vector{ComplexF64}(eigenvalues)
    tol = ZERO_EIG_TOL * max(1.0, opnorm(A, Inf))
    settled = count(e -> e != 0 && abs(e) < tol, eigs)
    return [abs(e) < tol ? zero(e) : e for e in eigs], settled, tol
end

# Name the rows (and columns) of the reduced state matrix. PSID reduces the
# Jacobian to the differential states of its DAE vector in their order
# (`_reduce_jacobian`) and records, for each device state, its row as the
# number of differential states up to and including it
# (`_make_reduced_jacobian_index`), which is `sm.index`.
function _reduced_state_names(sys, sm)
    n = size(sm.reduced_jacobian, 1)
    out = Vector{Any}(nothing, n)
    for (name, states) in sm.index
        bus, id = _device_address(sys, name)
        for (state, ix) in states
            (ix isa Integer && 1 <= ix <= n) || continue
            out[ix] = (device = String(name), bus = bus, id = id, state = string(state))
        end
    end
    for k in 1:n
        out[k] === nothing && (out[k] = (device = "", bus = 0, id = "", state = "x$(k)"))
    end
    return out
end

"""
    eig_json(s; load_model = "as-case", matrix_file = nothing) -> String

Small-signal analysis at the solved operating point: PSID's
`Simulation(ResidualModel, copy, sim_dir, (0.0, 1.0))`, then
`small_signal_analysis`. The eigenvalues are in PSID's order; `states` names
the rows of the reduced state matrix. With `matrix_file` (a path inside the
session's scratch folder) that matrix is written there as raw Float64 in
column-major order.
"""
function eig_json(s::TS.Session; load_model = "as-case", matrix_file = nothing)::String
    return _guard(s) do
        notes = Any[]
        bad = _check_load_model(load_model)
        bad === nothing || return _fail(s, "arguments", bad, notes)
        if matrix_file !== nothing
            matrix_file isa AbstractString || return _fail(s, "arguments", "matrix_file must be a path", notes)
            _inside(matrix_file, s.scratch) ||
                return _fail(s, "matrix", "matrix_file must be inside the session's scratch folder", notes)
        end
        reason = _readiness(s)
        reason === nothing || return _fail(s, "not_ready", reason, notes)

        logger = TS._NoteLogger()
        _quietly(logger) do
            sys, loads, changed = _prepared_copy(s, String(load_model); for_modes = true)
            sim_dir = _sim_dir(s)
            sim, err, build_s = _build(s, sys, sim_dir, (0.0, 1.0), PSID.Perturbation[])
            _take_notes!(notes, logger, s)
            _take_psid_notes!(notes, s, sim_dir)
            err === nothing || return _fail(s, "build", err, notes)

            sm = nothing
            eig_s = @elapsed try
                sm = PSID.small_signal_analysis(sim)
            catch e
                _take_notes!(notes, logger, s)
                return _fail(s, "eig", e, notes)
            end
            _take_notes!(notes, logger, s)

            A = Matrix{Float64}(sm.reduced_jacobian)
            # A system whose angles have no fixed reference has a zero
            # eigenvalue, which the solver returns as rounding noise of
            # either sign. One under the tolerance is answered as exactly
            # zero, so `stable` (no eigenvalue with a positive real part, as
            # PSID decides it) does not turn on the sign of that noise.
            eigs, settled, tol = _settle_zero(sm.eigenvalues, A)
            settled > 0 &&_note!(notes, "info", "$(settled) eigenvalue(s) under $(tol) in magnitude answered as zero")
            matrix = nothing
            if matrix_file !== nothing
                try
                    open(String(matrix_file), "w") do io
                        write(io, A)
                    end
                catch e
                    why = e isa SystemError ? Libc.strerror(e.errnum) : _message(e)
                    return _fail(s, "matrix", "could not write the matrix file $(basename(String(matrix_file))): $(why)", notes)
                end
                matrix = (file =String(matrix_file), rows = size(A, 1), cols = size(A, 2))
            end
            return _to_json((
                ok = true,
                n_states = size(A, 1),
                stable = all(e -> real(e) <= 0.0, eigs),
                eigenvalues = [[real(e), imag(e)] for e in eigs],
                states = _reduced_state_names(sys, sm),
                matrix = matrix,
                load_model = String(load_model),
                loads = loads,
                changed = changed, without_models = _units_without_models(sys),
                notes = notes,
                timings = (build_s = build_s, eig_s = eig_s),
            ))
        end
    end
end

# ---------------------------------------------------------------------------
# tds_init_json
# ---------------------------------------------------------------------------

"""
    tds_init_json(s; load_model = "as-case") -> String

Build the simulation of a run and report its initialisation without stepping
(PSID's `read_initial_conditions`): every device state with its initial value
in the order of PSID's state vector, and every bus voltage. `n_states` is the
length of that vector (bus voltage parts included). `initialized` is false,
with PSID's reason in `notes` and `error`, when PSID found no steady state.
"""
function tds_init_json(s::TS.Session; load_model = "as-case")::String
    return _guard(s) do
        notes = Any[]
        bad = _check_load_model(load_model)
        bad === nothing || return _fail(s, "arguments", bad, notes)
        reason = _readiness(s)
        reason === nothing || return _fail(s, "not_ready", reason, notes)
        logger = TS._NoteLogger()
        _quietly(logger) do
            sys, loads, changed = _prepared_copy(s, String(load_model))
            sim_dir = _sim_dir(s)
            sim, err, build_s = _build(s, sys, sim_dir, (0.0, 1.0), PSID.Perturbation[])
            _take_notes!(notes, logger, s)
            _take_psid_notes!(notes, s, sim_dir)
            if err !== nothing
                return _to_json((
                    ok = true, initialized = false, error = err, n_states = 0,
                    states = Any[], buses = Any[], loads = loads, changed = changed, without_models = _units_without_models(sys), notes = notes,
                ))
            end
            x0 = PSID.read_initial_conditions(sim)
            index = PSID.make_global_state_map(PSID.get_simulation_inputs(sim))
            states = Any[]
            for (name, st) in index
                haskey(x0, name) || continue
                bus, id = _device_address(sys, name)
                for (state, ix) in st
                    push!(states, (ix = ix, device = String(name), bus = bus, id = id,
                                   state = string(state), value = x0[name][state]))
                end
            end
            sort!(states; by = x -> x.ix)
            buses = [(bus = n, v_pu = x0["Vm"][n], angle_rad = x0["θ"][n]) for n in sort(collect(keys(x0["Vm"])))]
            return _to_json((
                ok = true,
                initialized = true,
                error = nothing,
                n_states = length(PSID.get_initial_conditions(sim)),
                states = [(device = x.device, bus = x.bus, id = x.id, state = x.state, value = x.value) for x in states],
                buses = buses,
                loads = loads,
                changed = changed, without_models = _units_without_models(sys),
                notes = notes,
                timings = (build_s = build_s,),
            ))
        end
    end
end

# ---------------------------------------------------------------------------
# Disturbances
# ---------------------------------------------------------------------------

# Marks a refusal of the disturbances' JSON as a whole (stage "arguments")
# rather than of one entry (stage "disturbances").
const _MALFORMED = "\0malformed\0"

_is_number(x) = x isa Real && !(x isa Bool) && isfinite(x)
_is_int(x) = _is_number(x) && isinteger(x)
_text(x) = x isa AbstractString ? String(x) : (_is_int(x) ? string(Int(x)) : nothing)

# The kinds an entry may have, as the refusal of any other names them.
const _KINDS = ("branch_trip", "branch_close", "branch_change", "gen_trip", "bus_fault", "load_step", "setpoint")
# The references of PSID's `ControlReferenceChange`, by the names of the study
# document, and the angle of an infinite bus (`SourceBusVoltageChange`).
const _SIGNALS = Dict("p_ref" => :P_ref, "v_ref" => :V_ref, "q_ref" => :Q_ref, "omega_ref" => :ω_ref, "angle_ref" => :θ_ref)

# Number of connected parts of the network with the branches of `closed`.
_network_parts(sys, closed) = length(unique(values(_parts_of_buses(sys, closed))))

# The part of the network each bus is in with the branches of `closed`, by the bus number.
function _parts_of_buses(sys, closed)
    adj = Dict{Int, Vector{Int}}()
    for br in closed
        f, t = TS._arc_numbers(br)
        push!(get!(adj, f, Int[]), t)
        push!(get!(adj, t, Int[]), f)
    end
    part = Dict{Int, Int}()
    parts = 0
    for b in PSY.get_components(PSY.ACBus, sys)
        n = PSY.get_number(b)
        haskey(part, n) && continue
        parts += 1
        stack = [n]
        part[n] = parts
        while !isempty(stack)
            u = pop!(stack)
            for v in get(adj, u, Int[])
                haskey(part, v) || (part[v] = parts; push!(stack, v))
            end
        end
    end
    return part
end

_branch_text(c) = "branch $(c.from)-$(c.to) circuit $(c.ckt)"

# The branch an entry names: by its name in the System where the entry gives
# one (the circuit of a MATPOWER branch is a row number here, and not the
# circuit of its key), otherwise by its ends and circuit.
function _entry_branch(sys, e, f, t, ckt)
    name = get(e, "name", nothing)
    if name isa AbstractString
        for br in PSY.get_components(PSY.ACBranch, sys)
            TS._is_reported_branch(br) && PSY.get_name(br) == name && return br
        end
        # A branch that runs as a dynamic one keeps the name.
        for br in PSY.get_components(PSY.DynamicBranch, sys)
            PSY.get_name(br) == name && return br
        end
    end
    br = TS._find_branch(sys, f, t, ckt)
    br === nothing || return br
    for d in PSY.get_components(PSY.DynamicBranch, sys)
        minmax(TS._arc_numbers(d)...) == minmax(f, t) && TS._branch_ckt(PSY.get_name(d)) == ckt && return d
    end
    return nothing
end

# How a changed value is given: as the new value, or as what is done to the old.
const _METHODS = Dict("=" => (old, v) -> v, "+" => +, "-" => -, "*" => *, "/" => /)

# The generator an entry names among `pairs`: by its name in the System where
# the entry gives one, otherwise by its bus and id.
function _entry_generator(pairs, e, bus, id)
    name = get(e, "name", nothing)
    for (g, d) in pairs
        PSY.get_name(g) == name && return (g, d)
    end
    for (g, d) in pairs
        _bus_number(g) == bus && _gen_id(g) == id && return (g, d)
    end
    return nothing
end

# The bus and id of an entry's device, or the text of what is wrong with them.
function _entry_device(e, what)
    _is_int(e["bus"]) || return nothing, "bus must be a bus number"
    id = _text(e["id"])
    id === nothing && return nothing, "id must be a $(what) id"
    return (Int(e["bus"]), id), nothing
end

# Check the disturbance list against `sys` (the copy the run is built from)
# and answer (list of checked entries, nothing) or (nothing, error text). An
# entry is a NamedTuple with the kind, its times and its target.
function _check_disturbances(text, tf::Float64, sys)
    text isa AbstractString || return nothing, _MALFORMED * "disturbances must be a JSON string holding a list"
    entries = try
        JSON3.read(text)
    catch e
        return nothing, _MALFORMED * "disturbances are not valid JSON: $(TS._first_line(_message(e)))"
    end
    entries isa AbstractVector || return nothing, _MALFORMED * "disturbances must be a JSON list"
    checked = Any[]
    for (i, raw) in enumerate(entries)
        raw isa AbstractDict || return nothing, _MALFORMED * "entry $(i) is not an object"
        e = Dict{String, Any}(String(k) => v for (k, v) in pairs(raw))
        kind = get(e, "kind", nothing)
        kind isa AbstractString || return nothing, "entry $(i) has no kind"
        label = "entry $(i) ($(kind))"
        need(names...) = [n for n in names if !haskey(e, n)]
        within(x) = 0.0 < x < tf
        t = 0.0
        if kind in _KINDS && kind != "bus_fault"
            miss = kind in ("branch_trip", "branch_close", "branch_change") ? need("from", "to", "ckt", "t") :
                   kind == "setpoint" ? need("bus", "id", "signal", "value", "t") : need("bus", "id", "t")
            isempty(miss) || return nothing, "$(label): missing $(join(miss, ", "))"
            _is_number(e["t"]) || return nothing, "$(label): t must be a number"
            t = Float64(e["t"])
            within(t) || return nothing, "$(label): t = $(t) is outside (0, $(tf))"
        end
        if kind in ("branch_trip", "branch_close", "branch_change")
            (_is_int(e["from"]) && _is_int(e["to"])) || return nothing, "$(label): from and to must be bus numbers"
            ckt = _text(e["ckt"])
            ckt === nothing && return nothing, "$(label): ckt must be a circuit id"
            f, to = Int(e["from"]), Int(e["to"])
            br = _entry_branch(sys, e, f, to, ckt)
            br === nothing && return nothing, "$(label): there is no branch $(f)-$(to) circuit $(ckt)"
            br isa PSY.DynamicBranch &&
                return nothing, "$(label): branch $(f)-$(to) circuit $(ckt) runs as a dynamic branch, which PSID cannot switch"
            r = x = nothing
            if kind == "branch_change"
                r, x = get(e, "r_pu", nothing), get(e, "x_pu", nothing)
                all(v -> v === nothing || _is_number(v), (r, x)) || return nothing, "$(label): r_pu and x_pu must be numbers"
                r === nothing && x === nothing && return nothing, "$(label): give r_pu or x_pu"
            end
            change = get(_METHODS, get(e, "method", "="), nothing)
            change === nothing && return nothing, "$(label): unknown method $(repr(e["method"]))"
            push!(checked, (kind = Symbol(kind), index = i, t = t, branch = br, change = change, from = f, to = to, ckt = ckt,
                            r = r === nothing ? nothing : Float64(r), x = x === nothing ? nothing : Float64(x)))
        elseif kind == "gen_trip"
            address, wrong = _entry_device(e, "generator")
            wrong === nothing || return nothing, "$(label): $(wrong)"
            bus, id = address
            found = _entry_generator(_machines(sys), e, bus, id)
            if found === nothing
                # One whose models are left out gives a power, which ends.
                at = filter(l -> PSY.get_ext(l)["tensa"] == Dict("bus" => bus, "id" => id), _unit_loads(sys))
                if !isempty(at)
                    name = PSY.get_name(first(at))
                    any(c -> c.kind == :unit_off && c.name == name, checked) &&
                        return nothing, "$(label): generator at bus $(bus) id $(id) is tripped twice"
                    push!(checked, (kind = :unit_off, index = i, t = t, name = name))
                    continue
                end
            end
            found === nothing && return nothing, "$(label): there is no generator with a dynamic model at bus $(bus) with id $(id)"
            any(c -> c.kind == :gen_trip && c.gen === found[1], checked) &&
                return nothing, "$(label): generator at bus $(bus) id $(id) is tripped twice"
            push!(checked, (kind = :gen_trip, index = i, t = t, gen = found[1], dyn = found[2], bus = bus, id = id))
        elseif kind == "load_step"
            address, wrong = _entry_device(e, "load")
            wrong === nothing || return nothing, "$(label): $(wrong)"
            bus, id = address
            p, q = get(e, "p_mw", nothing), get(e, "q_mvar", nothing)
            all(v -> v === nothing || _is_number(v), (p, q)) || return nothing, "$(label): p_mw and q_mvar must be numbers"
            p === nothing && q === nothing && return nothing, "$(label): give p_mw or q_mvar"
            change = get(_METHODS, get(e, "method", "="), nothing)
            change === nothing && return nothing, "$(label): unknown method $(repr(e["method"]))"
            name = get(e, "name", nothing)
            at_bus = [l for l in _loads(sys) if _bus_number(l) == bus]
            hits = [l for l in at_bus if PSY.get_name(l) == name]
            isempty(hits) && (hits = [l for l in at_bus if TS._load_id(PSY.get_name(l), bus) == id])
            isempty(hits) && return nothing, "$(label): there is no load in service at bus $(bus) with id $(id)"
            l = first(hits)
            PSY.get_dynamic_injector(l) === nothing ||
                return nothing, "$(label): the load at bus $(bus) id $(id) has a dynamic model, whose power PSID cannot set"
            l isa Union{PSY.PowerLoad, PSY.StandardLoad, PSY.ExponentialLoad} ||
                return nothing, "$(label): PSID has no change of a $(nameof(typeof(l))) (the load at bus $(bus) id $(id))"
            push!(checked, (kind = :load_step, index = i, t = t, load = l, change = change,
                            p = p === nothing ? nothing : Float64(p), q = q === nothing ? nothing : Float64(q)))
        elseif kind == "setpoint"
            address, wrong = _entry_device(e, "generator")
            wrong === nothing || return nothing, "$(label): $(wrong)"
            bus, id = address
            signal = get(_SIGNALS, e["signal"], nothing)
            signal === nothing && return nothing, "$(label): unknown signal $(repr(e["signal"])); the signals are $(join(sort(collect(keys(_SIGNALS))), ", "))"
            _is_number(e["value"]) || return nothing, "$(label): value must be a number"
            found = _entry_generator(_generators(sys), e, bus, id)
            (bus = bus, id = id) in _units_without_models(sys) &&
                return nothing, "$(label): the generator at bus $(bus) id $(id) runs without a dynamic model, so it has no setpoint"
            found === nothing && return nothing, "$(label): there is no generator in service at bus $(bus) with id $(id)"
            change = get(_METHODS, get(e, "method", "="), nothing)
            change === nothing && return nothing, "$(label): unknown method $(repr(e["method"]))"
            push!(checked, (kind = :setpoint, index = i, t = t, change = change, gen = found[1], dyn = found[2], bus = bus, id = id,
                            signal = signal, name = String(e["signal"]), value = Float64(e["value"])))
        elseif kind == "bus_fault"
            miss = need("bus", "t_on", "t_clear")
            isempty(miss) || return nothing, "$(label): missing $(join(miss, ", "))"
            _is_int(e["bus"]) || return nothing, "$(label): bus must be a bus number"
            r = get(e, "r_pu", 0.0)
            x = get(e, "x_pu", 0.0)
            (_is_number(e["t_on"]) && _is_number(e["t_clear"])) || return nothing, "$(label): t_on and t_clear must be numbers"
            (_is_number(r) && _is_number(x)) || return nothing, "$(label): r_pu and x_pu must be numbers"
            bus, t_on, t_clear = Int(e["bus"]), Float64(e["t_on"]), Float64(e["t_clear"])
            r, x = Float64(r), Float64(x)
            within(t_on) || return nothing, "$(label): t_on = $(t_on) is outside (0, $(tf))"
            t_clear > t_on || return nothing, "$(label): t_clear = $(t_clear) is not after t_on = $(t_on)"
            # One that clears after the run has ended is on to its end.
            t_clear >= tf && (t_clear = Inf)
            (r == 0.0 && x == 0.0) && return nothing, "$(label): the fault impedance is zero; give r_pu or x_pu"
            r < 0 && return nothing, "$(label): r_pu is negative"
            any(b -> PSY.get_number(b) == bus, PSY.get_components(PSY.ACBus, sys)) ||
                return nothing, "$(label): there is no bus $(bus)"
            push!(checked, (kind = :bus_fault, index = i, t_on = t_on, t_clear = t_clear, bus = bus, y = 1.0 / complex(r, x)))
        else
            return nothing, "$(label): unknown kind $(kind); the kinds are $(join(_KINDS, ", "))"
        end
    end
    _, err = _network_states(checked, sys)
    err === nothing || return nothing, err
    return checked, nothing
end

# What the network is at one time of a run: the branches in service, the
# impedances that were changed (per unit on the system base) and the
# admittance of the faults on it, by bus.
struct _NetworkState
    t::Float64
    closed::Set{PSY.ACBranch}
    impedances::Dict{PSY.ACBranch, ComplexF64}
    faults::Dict{Int, ComplexF64}
end

# The states the network goes through, one per time something in it switches,
# in time order: (states, nothing), or (nothing, error text) for a branch that
# is tripped while it is out, closed while it is in, or whose trip splits the
# network as it is at that time.
function _network_states(checked, sys)
    closed = Set{PSY.ACBranch}(br for br in PSY.get_components(PSY.ACBranch, sys) if PSY.get_available(br))
    impedances = Dict{PSY.ACBranch, ComplexF64}()
    faults = Dict{Int, ComplexF64}()
    branch_kinds = (:branch_trip, :branch_close, :branch_change)
    times = Float64[]
    for c in checked
        c.kind in branch_kinds && push!(times, c.t)
        c.kind == :bus_fault && append!(times, filter(isfinite, (c.t_on, c.t_clear)))
    end
    parts = _network_parts(sys, closed)
    states = _NetworkState[]
    for t in sort!(unique(times))
        last_trip = nothing
        for c in checked
            c.kind in branch_kinds && c.t == t || continue
            label = "entry $(c.index) ($(c.kind))"
            if c.kind == :branch_trip
                c.branch in closed || return nothing, "$(label): $(_branch_text(c)) is " *
                    (PSY.get_available(c.branch) ? "tripped twice: it is already out at t = $(t)" : "out of service")
                delete!(closed, c.branch)
                last_trip = c
            elseif c.kind == :branch_close
                c.branch in closed && return nothing, "$(label): $(_branch_text(c)) is already in service at t = $(t)"
                push!(closed, c.branch)
            else
                z0 = get(impedances, c.branch) do
                    PSY.with_units_base(sys, PSY.UnitSystem.SYSTEM_BASE) do
                        complex(PSY.get_r(c.branch), PSY.get_x(c.branch))
                    end
                end
                z = complex(c.r === nothing ? real(z0) : c.change(real(z0), c.r),
                            c.x === nothing ? imag(z0) : c.change(imag(z0), c.x))
                isfinite(z) || return nothing, "$(label): the impedance of $(_branch_text(c)) would not be a number"
                iszero(z) && return nothing, "$(label): the impedance of $(_branch_text(c)) would be zero"
                impedances[c.branch] = z
            end
        end
        now = _network_parts(sys, closed)
        if last_trip !== nothing && now > parts
            return nothing, "entry $(last_trip.index) (branch_trip): tripping $(_branch_text(last_trip)) would split the network in two, which PSID cannot simulate"
        end
        parts = now
        for c in checked
            c.kind == :bus_fault || continue
            # Faults on one bus at one time are in parallel. The sum is made
            # afresh, so that nothing is left over when the last one clears.
            (c.t_on == t || c.t_clear == t) || continue
            on = [x.y for x in checked if x.kind == :bus_fault && x.bus == c.bus && x.t_on <= t < x.t_clear]
            isempty(on) ? delete!(faults, c.bus) : (faults[c.bus] = sum(on))
        end
        push!(states, _NetworkState(t, copy(closed), copy(impedances), copy(faults)))
    end
    return states, nothing
end

# PSID's network matrix for `sys` with exactly the branches of `state` in
# service. It is PSID's own function that builds the matrix, on the System
# with the branches switched, rather than PSID's `BranchTrip`, which takes a
# branch out of the matrix it has: that has no way back in, and for a
# transformer with a tap ratio or a phase shift the terms it takes out are not
# the ones PowerNetworkMatrices put there. `sys` is left as it was.
function _network_matrix(sys, state::_NetworkState)
    # The half of a branch's charging the adapter holds as a shunt goes with it.
    charging = [(c, TS._charged_branch(sys, c)) for c in PSY.get_components(TS._adapter_shunt, PSY.FixedAdmittance, sys)]
    restore = Function[]
    function switch!(c, on)
        was = PSY.get_available(c)
        PSY.set_available!(c, on)
        push!(restore, () -> PSY.set_available!(c, was))
        return nothing
    end
    try
        for br in PSY.get_components(PSY.ACBranch, sys)
            br isa PSY.DynamicBranch && continue
            on = br in state.closed
            on == PSY.get_available(br) && continue
            switch!(br, on)
            for (c, of) in charging
                of === br && switch!(c, on)
            end
        end
        for (br, z) in state.impedances
            PSY.with_units_base(sys, PSY.UnitSystem.SYSTEM_BASE) do
                r, x = PSY.get_r(br), PSY.get_x(br)
                push!(restore, () -> PSY.with_units_base(sys, PSY.UnitSystem.SYSTEM_BASE) do
                    PSY.set_r!(br, r)
                    PSY.set_x!(br, x)
                end)
                PSY.set_r!(br, real(z))
                PSY.set_x!(br, imag(z))
            end
        end
        rect, lookup = PSID._get_ybus(sys)
        n = length(lookup)
        for (bus, y) in state.faults
            i = lookup[bus]
            g, b = real(y), imag(y)
            rect[i, i] += g
            rect[i, i + n] += b
            rect[i + n, i] -= b
            rect[i + n, i + n] += g
        end
        return rect, lookup
    finally
        foreach(f -> f(), reverse(restore))
    end
end

# A perturbation that installs a network matrix. PSID's `NetworkSwitch` does
# the same, entry by entry of the full matrix.
#
# What the voltages become there is solved from where they are. Those of a short are no place to
# look for the ones after it: beside a load of constant power the search ends at none, or at the
# low voltage such a load has as well. So once the last short is cleared it starts from the
# voltages the first one found, as it does in ANDES. `before` holds them, for all the states of a run.
struct NetworkState <: PSID.Perturbation
    time::Float64
    ybus_rectangular::SparseMatrixCSC{Float32, Int}
    faulted::Bool
    before::Base.RefValue{Vector{Float64}}
end

# The places of the voltages the equations of the network settle at once. The voltage of a bus
# with a line that is simulated follows from the past, and does not jump.
function _settled_voltages(inputs)
    mass = PSID.get_mass_matrix(inputs)
    return [i for i in 1:(2 * PSID.get_bus_count(inputs)) if iszero(mass[i, i])]
end

function PSID.get_affect(::PSID.SimulationInputs, ::PSY.System, pert::NetworkState)
    return (integrator) -> begin
        live = PSID.get_ybus(integrator.p)
        fill!(SparseArrays.nonzeros(live), 0.0f0)
        for (i, j, v) in zip(SparseArrays.findnz(pert.ybus_rectangular)...)
            live[i, j] = v
        end
        if pert.faulted
            isempty(pert.before[]) && (pert.before[] = copy(integrator.u))
        elseif !isempty(pert.before[])
            at = _settled_voltages(integrator.p)
            integrator.u[at] .= pert.before[][at]
            empty!(pert.before[])
        end
        return nothing
    end
end

# A perturbation whose action is worked out once PSID has built the run
# (`_resolve!`): what a load draws and what a reference is at the start is
# known only then. `apply` is given PSID's inputs.
mutable struct RunEvent <: PSID.Perturbation
    time::Float64
    entry::Any
    apply::Function
end
RunEvent(t, entry) = RunEvent(t, entry, inputs -> error("the event of entry $(entry.index) was not worked out"))
PSID.get_affect(::PSID.SimulationInputs, ::PSY.System, pert::RunEvent) =
    (integrator) -> (pert.apply(integrator.p); nothing)

# PSID perturbations for the checked entries, in time order; at one instant
# the network comes first. Answers (perturbations, nothing) or (nothing, error
# text).
function _perturbations(checked, sys)
    out = Tuple{Float64, Int, Int, PSID.Perturbation}[]
    states, err = _network_states(checked, sys)
    err === nothing || return nothing, err
    if !isempty(states)
        _, lookup = PSID._get_ybus(sys)
        before = Ref(Float64[])
        for state in states
            rect, now = _network_matrix(sys, state)
            now == lookup || return nothing, "the network at t = $(state.t) does not have the buses it starts with, so PSID cannot switch to it"
            push!(out, (state.t, 0, 0, NetworkState(state.t, rect, !isempty(state.faults), before)))
        end
    end
    for c in checked
        if c.kind == :gen_trip
            push!(out, (c.t, 1, c.index, PSID.GeneratorTrip(c.t, c.dyn)))
        elseif c.kind in (:load_step, :setpoint)
            push!(out, (c.t, 1, c.index, RunEvent(c.t, c)))
        elseif c.kind == :unit_off
            push!(out, (c.t, 1, c.index, RunEvent(c.t, c, inputs -> begin
                unit = only(x for x in PSID.get_static_loads(inputs) if x isa UnitWithoutModel && x.name == c.name)
                unit.p = unit.q = 0.0
                return nothing
            end)))
        end
    end
    sort!(out; by = x -> (x[1], x[2], x[3]))
    return PSID.Perturbation[x[4] for x in out], nothing
end

# --- load steps ------------------------------------------------------------

# The power, current and impedance parts of a load at the voltage the run
# starts from, in per unit on the system base, as PSID reads them: the
# current and impedance parts are powers at that voltage. A load that the load
# model made an admittance is its impedance part. An ExponentialLoad has one
# part, which is given as the first.
function _load_parts(sys, l)
    return PSY.with_units_base(sys, PSY.UnitSystem.SYSTEM_BASE) do
        l isa PSY.StandardLoad || return (p = [PSY.get_active_power(l), 0.0, _converted_power(sys, l)[1]],
                                          q = [PSY.get_reactive_power(l), 0.0, _converted_power(sys, l)[2]])
        zp, zq = _converted_power(sys, l)
        return (
            p = [PSY.get_constant_active_power(l), PSY.get_current_active_power(l), PSY.get_impedance_active_power(l) + zp],
            q = [PSY.get_constant_reactive_power(l), PSY.get_current_reactive_power(l), PSY.get_impedance_reactive_power(l) + zq],
        )
    end
end

function _converted_power(sys, l)
    c = PSY.get_component(PSY.FixedAdmittance, sys, _converted_name(l))
    c === nothing && return 0.0, 0.0
    v2 = PSY.get_magnitude(PSY.get_bus(l))^2
    return real(PSY.get_Y(c)) * v2, -imag(PSY.get_Y(c)) * v2
end

# The parts of a quantity that is to sum to `total`: the parts it starts with
# in proportion, so the load keeps its dependence on voltage. A quantity that
# starts at zero has no proportions, and is divided as `into` says.
function _scaled_parts(parts, total, into)
    old = sum(parts)
    abs(old) > 1e-9 * max(1.0, sum(abs, parts)) && return parts .* (total / old)
    return parts .+ (total - old) .* into
end

# How a quantity that starts at zero is divided over the parts, as (p, q): by the law of the load
# model, and as the case has it by its shares, at the voltage the run starts from.
function _parts_from_zero(l, load_model)
    shares = load_model == "as-case" ? _shares(l) : nothing
    if shares === nothing
        law = load_model == "power" ? [1.0, 0.0, 0.0] : [0.0, 0.0, 1.0]
        return (p = law, q = law)
    end
    v0 = PSY.get_magnitude(PSY.get_bus(l))
    at_v0((z, i, s)) = [s, i * v0, z * v0^2] ./ (s + i * v0 + z * v0^2)
    return (p = at_v0(shares.p), q = at_v0(shares.q))
end

# The change of a load's parts goes onto the ZIP load PSID holds at its bus,
# through PSID's own setters, as its `LoadChange` does. `LoadChange` itself
# works every change out from the load as it was read, so of two steps of one
# load the second would come on top of the first, and it takes an admittance
# not at all.
function _resolve_load_steps!(events, sys, load_model)
    base = PSY.get_base_power(sys)
    steps = sort([e for e in events if e isa RunEvent && e.entry.kind == :load_step]; by = e -> (e.time, e.entry.index))
    first_parts = Dict{Any, Any}()
    at = Dict{Any, Any}()
    for e in steps
        l = e.entry.load
        start = get!(() -> _load_parts(sys, l), first_parts, l)
        was = get(at, l, start)
        into = _parts_from_zero(l, load_model)
        wanted(old, value) = e.entry.change(sum(old) * base, value) / base
        p = e.entry.p === nothing ? was.p : _scaled_parts(start.p, wanted(was.p, e.entry.p), into.p)
        q = e.entry.q === nothing ? was.q : _scaled_parts(start.q, wanted(was.q, e.entry.q), into.q)
        all(isfinite, p) && all(isfinite, q) ||
            return "entry $(e.entry.index) (load_step): the new power of $(PSY.get_name(l)) would not be a number"
        at[l] = (p = p, q = q)
        dp, dq = p .- was.p, q .- was.q
        bus, name = PSY.get_name(PSY.get_bus(l)), PSY.get_name(l)
        exponential = l isa PSY.ExponentialLoad
        e.apply = inputs -> begin
            w = only(x for x in PSID.get_static_loads(inputs) if !(x isa UnitWithoutModel) && PSY.get_name(x) == bus)
            if exponential
                held = PSID.get_exp_params(w)[PSID.get_exp_names(w)[name]]
                held.P_exp += sum(dp)
                held.Q_exp += sum(dq)
                return nothing
            end
            PSID.set_P_power!(w, PSID.get_P_power(w) + dp[1])
            PSID.set_P_current!(w, PSID.get_P_current(w) + dp[2])
            PSID.set_P_impedance!(w, PSID.get_P_impedance(w) + dp[3])
            PSID.set_Q_power!(w, PSID.get_Q_power(w) + dq[1])
            PSID.set_Q_current!(w, PSID.get_Q_current(w) + dq[2])
            PSID.set_Q_impedance!(w, PSID.get_Q_impedance(w) + dq[3])
            return nothing
        end
    end
    return nothing
end

# --- setpoints -------------------------------------------------------------

# Whether any model of the run reads the reference `ref` of a device: whether
# the residual at the start changes with it. Three values are tried, so that a
# limit or a dead band does not hide it.
function _is_read(sim, inputs, ref, value)
    u = PSID.get_initial_conditions(sim)
    du = zeros(length(u))
    held = ref[]
    residual() = (out = zeros(length(u)); sim.problem.f(out, du, u, inputs, 0.0); out)
    try
        at_start = residual()
        for v in (value, held + 0.5, held - 0.5)
            ref[] = v
            residual() == at_start || return true
        end
    finally
        ref[] = held
        residual()
    end
    return false
end

# The power reference with which the governor of a machine holds the
# mechanical power `tm` (per unit on the machine's base) at rated speed, as
# PSID's own initialisation of the governor finds it, on copies. NaN when the
# governor cannot hold it.
function _governor_reference(static, wrapper, tm, p)
    w, g = deepcopy(wrapper), deepcopy(static)
    hasmethod(PSY.set_active_power!, Tuple{typeof(g), Float64}) && PSY.set_active_power!(g, p)
    inner = zeros(PSID.GEN_INNER_VARS_SIZE)
    inner[Int(PSID.τm_var)] = tm
    inner[Int(PSID.τe_var)] = tm
    PSID.set_P_ref(w, NaN)
    Logging.with_logger(Logging.NullLogger()) do
        try
            PSID.initialize_tg!(zeros(length(PSID.get_ix_range(w))), g, w, inner)
        catch
            PSID.set_P_ref(w, NaN)
        end
    end
    return PSID.get_P_ref(w)
end

# A setpoint changes the reference the device holds when the run starts, or
# the one an earlier setpoint gave it, by its method. Its value is in per unit:
# `p_ref` and `q_ref` of the system base, `v_ref` of the bus voltage,
# `omega_ref` of the rated speed; `angle_ref` is in degrees. A governor's
# `p_ref` is the mechanical power its reference calls for at rated speed: what
# PSID calls P_ref is that power for some governors and the power times the
# droop, or a gate opening, for others, so it moves by what the governor's own
# initialisation gives for the two powers. Answers an error text or nothing.
function _resolve_setpoints!(notes, events, sim)
    inputs = PSID.get_simulation_inputs(sim)
    lookup = PSID.get_lookup(inputs)
    n = length(lookup)
    u0 = PSID.get_initial_conditions(sim)
    sys = PSID.get_system(sim)
    now = Dict{Tuple{Int, String, Symbol}, Float64}()
    for e in events
        e isa RunEvent && e.entry.kind == :setpoint || continue
        c = e.entry
        label = "entry $(c.index) (setpoint)"
        where_ = "the generator at bus $(c.bus) id $(c.id)"
        static = PSY.get_component(typeof(c.gen), sys, PSY.get_name(c.gen))
        injectors = c.dyn === nothing ? PSID.get_static_injectors : PSID.get_dynamic_injectors
        if c.dyn === nothing
            c.signal in (:V_ref, :θ_ref) ||
                return "$(label): $(where_) is an infinite bus, which has a voltage (v_ref) and an angle (angle_ref) and no $(c.name)"
        else
            c.signal == :θ_ref && return "$(label): $(where_) has a dynamic model; only an infinite bus has an angle_ref"
            c.signal == :V_ref && c.dyn isa PSY.DynamicGenerator && PSY.get_avr(c.dyn) isa PSY.AVRFixed &&
                return "$(label): $(where_) has no exciter, so it has no voltage reference"
        end
        ix = PSID._find_device_index(inputs, c.dyn === nothing ? static : c.dyn)
        w = injectors(inputs)[ix]
        ref = getfield(w, c.signal)

        # What the reference is at the start in the unit of the value, and
        # PSID's own reference for a value in that unit.
        held = ref[]
        own = identity
        if c.signal == :θ_ref
            held, own = rad2deg(ref[]), deg2rad
        elseif c.signal in (:P_ref, :Q_ref)
            scale = PSY.get_base_power(c.dyn) / PSY.get_base_power(sys)
            held, own = ref[] * scale, x -> x / scale
            if c.signal == :P_ref && c.dyn isa PSY.DynamicGenerator
                p, q = PSY.with_units_base(sys, PSY.UnitSystem.SYSTEM_BASE) do
                    PSY.get_active_power(static), PSY.get_reactive_power(static)
                end
                i = lookup[c.bus]
                machine = PSY.get_machine(c.dyn)
                r = hasproperty(machine, :R) ? machine.R / scale : 0.0
                held = p + r * (p^2 + q^2) / (u0[i]^2 + u0[i + n]^2)
                output = PSY.get_active_power(static)
                per = PSY.get_base_power(sys) / PSY.get_base_power(static)
                start = held
                at(x) = _governor_reference(static, w, x / scale, output + (x - start) * per)
                own = x -> ref[] + at(x) - at(start)
            end
        end
        key = (c.bus, c.id, c.signal)
        was = get(now, key, held)
        wanted = c.change(was, c.value)
        isfinite(wanted) || return "$(label): the new $(c.name) of $(where_) would not be a number"
        now[key] = wanted
        value = own(wanted)
        isfinite(value) ||
            return "$(label): the $(nameof(typeof(PSY.get_prime_mover(c.dyn)))) of $(where_) cannot hold a p_ref of $(round(wanted; sigdigits = 6)) per unit within its limits"
        _is_read(sim, inputs, ref, value) ||
            return "$(label): no model of $(where_) reads $(c.name) ($(_reader_text(c.dyn, c.signal)))"
        unit = c.signal == :θ_ref ? "degrees" : c.signal in (:P_ref, :Q_ref) ? "per unit of the system base" : "per unit"
        _note!(notes, "info", "$(label): $(c.name) of $(where_) goes from $(round(was; sigdigits = 6)) to $(round(wanted; sigdigits = 6)) $(unit)")
        e.apply = p -> (getfield(injectors(p)[ix], c.signal)[] = value; nothing)
    end
    return nothing
end

function _reader_text(d, signal)
    d === nothing && return "it is an infinite bus"
    d isa PSY.DynamicGenerator || return "it is a $(nameof(typeof(d)))"
    signal == :V_ref && return "its exciter is a $(nameof(typeof(PSY.get_avr(d))))"
    return "its governor is a $(nameof(typeof(PSY.get_prime_mover(d))))"
end

# ---------------------------------------------------------------------------
# tds_run_json
# ---------------------------------------------------------------------------

# Sundials prints its errors and warnings from C, past Julia's streams; this
# removes the error handlers of the run's SUNDIALS context, so a failed step
# prints nothing (the failure still reaches the solver's return code).
function _silence_sundials!(integrator)
    try
        h = getfield(integrator, :ctx_handle)
        ccall((:SUNContext_ClearErrHandlers, Sundials.libsundials_core), Cint, (Ptr{Cvoid},), h.ctx)
    catch
    end
    return nothing
end

# A function of any kind under one type. Julia compiles the solver anew for each type of
# callback it is given, and every kind of disturbance and every kind of `on_step` (a Python one
# above all) has a type of its own; behind this one they share the code.
struct _AnyCall <: Function
    f::Any
end
(call::_AnyCall)(args...) = call.f(args...)

_any_call(f) = f === nothing ? nothing : _AnyCall(f)

# Whether the hook asked to stop: exactly `false`. A hook written in Python
# and called through PythonCall returns a `Py`, which is not a Julia Bool; a
# Python False is recognised by its type's name and its text, so this module
# needs no PythonCall. Anything else, a Python True or None included, goes on.
function _is_false(r)
    r === false && return true
    r isa Bool && return false
    nameof(typeof(r)) === :Py || return false
    return try
        string(r) == "False"
    catch
        false
    end
end

# The values of the column plan at the state vector `u`, with PSID's indices:
# bus i's voltage is (u[i], u[i + n]) for i = lookup[bus number] (PSID keeps
# the real parts of every bus first, then the imaginary parts), and a
# machine's ω and δ are at its global index.
function _plan_values!(vals, u, bus_ix, n_buses, machine_ix, ext_state = nothing, ext_bus_ix = nothing)
    k = 0
    for i in bus_ix
        k += 1
        vals[k] = hypot(u[i], u[i + n_buses])
    end
    for i in bus_ix
        k += 1
        vals[k] = atan(u[i + n_buses], u[i])
    end
    for (w, _) in machine_ix
        k += 1
        vals[k] = u[w]
    end
    for (_, d) in machine_ix
        k += 1
        vals[k] = u[d]
    end
    if ext_state !== nothing
        # The current magnitude at each end of a dynamic branch, from the bus
        # voltages and the branch's own series admittance (the pi model's
        # charging is shunt and stays with the buses): the same arithmetic
        # PSID's get_branch_current_series performs in post-processing.
        for branch in ext_state.branches
            i_f = ext_bus_ix[branch.from]
            i_t = ext_bus_ix[branch.to]
            v_f = complex(u[i_f], u[i_f + n_buses])
            v_t = complex(u[i_t], u[i_t + n_buses])
            k += 1
            vals[k] = abs(branch.y * (v_f - v_t))
            k += 1
            vals[k] = abs(branch.y * (v_t - v_f))
        end
    end
    return vals
end

"""
    tds_run_json(s; tf, step = nothing, disturbances = nothing,
                 load_model = "as-case", ext = nothing, on_step = nothing) -> String

A time-domain run from 0 to `tf` seconds with IDA on PSID's ResidualModel,
with `step` as the largest step (default 1/30 s). The rows are the solver's
accepted steps, recorded by a DiscreteCallback added to the simulation's
callbacks, which also calls `on_step(t, values)` once at t = 0 before the run
and after every accepted step; `false` from it (exactly) stops the run, and an
exception from it fails the run without leaving this function. Disturbances
(a JSON list) are checked before anything is built. After every disturbance
the algebraic variables are made consistent again (IDA's initial condition
solver, `BrownFullBasicInit`), without which IDA cannot get past a fault's
clearing.

`results_hook` (for tests) is called with PSID's `SimulationResults` of the
run, so the rows can be held to PSID's own post-processing.
"""
function tds_run_json(
    s::TS.Session;
    tf = nothing,
    step = nothing,
    disturbances = nothing,
    load_model = "as-case",
    ext = nothing,
    on_step = nothing,
    results_hook = nothing,
)::String
    return _tds_run(s, tf, step, disturbances, load_model, ext, _any_call(on_step), _any_call(results_hook))
end

function _tds_run(s, tf, step, disturbances, load_model, ext, on_step, results_hook)::String
    return _guard(s) do
        notes = Any[]
        bad = _check_load_model(load_model)
        bad === nothing || return _fail(s, "arguments", bad, notes)
        _is_number(tf) && tf > 0 || return _fail(s, "arguments", "tf must be a positive number of seconds", notes)
        step === nothing || (_is_number(step) && step > 0) ||
            return _fail(s, "arguments", "step must be a positive number of seconds", notes)
        ext === nothing || ext isa AbstractString ||
            return _fail(s, "arguments", "ext must be a JSON string", notes)
        ext_doc = nothing
        if ext !== nothing
            ext_doc = try
                JSON3.read(ext)
            catch e
                return _fail(s, "arguments", "ext is not valid JSON: $(TS._first_line(_message(e)))", notes)
            end
        end
        tf = Float64(tf)
        dtmax = step === nothing ? min(DEFAULT_STEP, tf) : Float64(step)
        reason = _readiness(s, _ext_coverage(ext_doc))
        reason === nothing || return _fail(s, "not_ready", reason, notes)

        logger = TS._NoteLogger()
        _quietly(logger) do
            sys, loads, changed = _prepared_copy(s, String(load_model); covered = _ext_coverage(ext_doc))
            ext_state = nothing
            if ext_doc !== nothing
                ext_state, ext_notes, ext_err = _apply_ext!(sys, ext_doc)
                append!(notes, ext_notes)
                ext_err === nothing || return _fail(s, "arguments", ext_err, notes)
            end
            checked = Any[]
            if disturbances !== nothing
                checked, derr = _check_disturbances(disturbances, tf, sys)
                if derr !== nothing
                    malformed = startswith(derr, _MALFORMED)
                    return _fail(s, malformed ? "arguments" : "disturbances", replace(derr, _MALFORMED => ""), notes)
                end
            end
            perts, nerr = _perturbations(checked, sys)
            nerr === nothing || return _fail(s, "disturbances", nerr, notes)
            sim_dir = _sim_dir(s)
            sim, err, build_s = _build(s, sys, sim_dir, (0.0, tf), perts)
            _take_notes!(notes, logger, s)
            if err !== nothing
                _take_psid_notes!(notes, s, sim_dir)
                return _fail(s, "build", err, notes)
            end

            serr = _resolve_load_steps!(perts, sys, String(load_model))
            serr === nothing && (serr = _resolve_setpoints!(notes, perts, sim))
            serr === nothing || return _fail(s, "disturbances", serr, notes)

            inputs = PSID.get_simulation_inputs(sim)
            index = PSID.make_global_state_map(inputs)
            lookup = PSID.get_lookup(inputs)
            n_buses = PSID.get_bus_count(inputs)
            bus_ix = [lookup[PSY.get_number(b)] for b in _sorted_buses(sys)]
            machine_ix = Tuple{Int, Int}[]
            for (g, d) in _rotor_machines(sys)
                name = _index_name(index, g, d)
                name === nothing && return _fail(s, "build", "machine $(PSY.get_name(g)) is not in PSID's state index", notes)
                push!(machine_ix, (index[name][:ω], index[name][:δ]))
            end
            # A trip of the machine PSID takes the network frequency from
            # leaves the run without a frequency reference.
            ref = get(PSID.get_global_vars_update_pointers(inputs), PSID.GLOBAL_VAR_SYS_FREQ_INDEX, 0)
            for c in checked
                c.kind == :gen_trip || continue
                name = _index_name(index, c.gen, c.dyn)
                if name !== nothing && get(index[name], :ω, -1) == ref
                    return _fail(s, "disturbances", "entry $(c.index) (gen_trip): the generator at bus $(c.bus) id $(c.id) is the frequency reference of the run and cannot be tripped", notes)
                end
            end

            # Every perturbation is followed by a consistent re-initialisation
            # of the algebraic variables.
            sim.callbacks = SciMLBase.DiscreteCallback[
                SciMLBase.DiscreteCallback(
                    _AnyCall(cb.condition),
                    _AnyCall(cb.affect!);
                    save_positions = cb.save_positions,
                    initializealg = Sundials.BrownFullBasicInit(),
                ) for cb in sim.callbacks
            ]

            ext_bus_ix = nothing
            if ext_state !== nothing && !isempty(ext_state.branches)
                ext_bus_ix = Dict{Int, Int}(PSY.get_number(b) => lookup[PSY.get_number(b)] for b in _sorted_buses(sys))
            end
            width = 2 * length(bus_ix) + 2 * length(machine_ix) +
                    (ext_state === nothing ? 0 : 2 * length(ext_state.branches))
            ts = Float64[]
            rows = Vector{Vector{Float64}}()
            stop = Ref(false)
            hook_error = Ref{Any}(nothing)
            function record(t, u)
                vals = _plan_values!(Vector{Float64}(undef, width), u, bus_ix, n_buses, machine_ix, ext_state, ext_bus_ix)
                push!(ts, Float64(t))
                push!(rows, vals)
                on_step === nothing && return false
                try
                    _is_false(on_step(Float64(t), copy(vals))) && (stop[] = true)
                catch e
                    hook_error[] = e
                    stop[] = true
                end
                return stop[]
            end
            function affect!(integrator)
                SciMLBase.u_modified!(integrator, false)
                record(integrator.t, integrator.u) && SciMLBase.terminate!(integrator)
                return nothing
            end
            push!(
                sim.callbacks,
                SciMLBase.DiscreteCallback(
                    _AnyCall((u, t, integrator) -> true),
                    _AnyCall(affect!);
                    save_positions = (false, false),
                    initialize = (c, u, t, integrator) -> _silence_sundials!(integrator),
                ),
            )

            run_s = 0.0
            status = "completed"
            error_text = nothing
            if record(0.0, PSID.get_initial_conditions(sim))
                status = hook_error[] === nothing ? "aborted" : "failed"
            else
                run_s = @elapsed PSID.execute!(
                    sim,
                    Sundials.IDA();
                    dtmax = dtmax,
                    enable_progress_bar = false,
                    console_level = _QUIET,
                    file_level = Logging.Warn,
                )
                if hook_error[] !== nothing
                    status = "failed"
                elseif stop[]
                    status = "aborted"
                elseif sim.status == PSID.SIMULATION_FINALIZED && !isempty(ts) && ts[end] == tf
                    status = "completed"
                else
                    status = "failed"
                    error_text = _psid_error(s, sim_dir)
                    error_text === nothing && (error_text = "the solver stopped at t = $(isempty(ts) ? 0.0 : ts[end]) (status $(sim.status))")
                end
            end
            hook_error[] === nothing || (error_text = "on_step failed: " * _clean(s, _message(hook_error[])))
            _take_notes!(notes, logger, s)
            _take_psid_notes!(notes, s, sim_dir)

            # Each machine's electrical power from PSID's results, in MW and
            # MVAr on the system base, on the results' own time vector (a
            # disturbance's instant appears twice).
            post = nothing
            res = sim.results
            if res === nothing
                _note!(notes, "warning", "no results were stored, so post is empty")
            else
                try
                    base = PSY.get_base_power(sys)
                    series = Any[]
                    t_post = Float64[]
                    for (g, d) in _machines(sys)
                        name = PSY.get_name(g)
                        tp, p = PSID.get_activepower_series(res, name; unique_timestamps = false)
                        _, q = PSID.get_reactivepower_series(res, name; unique_timestamps = false)
                        t_post = collect(Float64, tp)
                        for (quantity, unit, y) in (("p", "MW", p), ("q", "MVAr", q))
                            push!(series, (quantity = quantity, kind = "generator", bus = _bus_number(g),
                                           id = _gen_id(g), unit = unit, y = collect(Float64, y) .* base))
                        end
                    end
                    post = (t = t_post, series = series)
                catch e
                    _note!(notes, "warning", "the results could not be read after the run: $(_clean(s, _message(e)))")
                end
                if results_hook !== nothing
                    try
                        results_hook(res)
                    catch e
                        _note!(notes, "warning", "results_hook failed: $(_clean(s, _message(e)))")
                    end
                end
            end

            return _to_json((
                ok = true,
                status = status,
                error = error_text,
                t = ts,
                columns = _column_plan(sys, ext_state),
                rows = rows,
                post = post,
                steps = max(length(ts) - 1, 0),
                t_end = isempty(ts) ? 0.0 : ts[end],
                load_model = String(load_model),
                loads = loads,
                changed = changed, without_models = _units_without_models(sys),
                notes = notes,
                timings = (build_s = build_s, run_s = run_s),
            ))
        end
    end
end

end # module
