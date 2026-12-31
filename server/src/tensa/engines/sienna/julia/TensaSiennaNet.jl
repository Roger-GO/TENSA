# TensaSiennaNet.jl: the network matrices of TENSA's Sienna engine, with
# PowerNetworkMatrices (PNM), and the DC power flow, with PowerFlows (PF).
# Included after TensaSienna.jl, and only when a session first asks for a
# matrix or a DC power flow, so a session that only solves AC power flows
# never builds one. It reaches the first module as Main.TensaSienna, which is
# where both files live when the tests and the Python worker include them into
# Main. The public functions answer a JSON string.

module TensaSiennaNet

import Main.TensaSienna as TS
import Logging

const PSY = TS.PSY
const PNM = TS.PNM
const PF = TS.PF

export network_matrix_json, dc_pflow_json

const KINDS = ("ptdf", "lodf", "ybus", "incidence")

# The DC methods the engine takes, and the PowerFlows solver of each.
const DC_METHODS = ("dc", "ptdf-dc")

# An arc axis entry as (from, to) bus numbers.
_arc_entry(arc) = Dict{String, Any}("from" => arc[1], "to" => arc[2])

# Write a matrix as raw Float64, column-major, with no header. Every matrix is
# made a dense Float64 matrix first: PowerNetworkMatrices 0.20 keeps the Ybus as
# ComplexF32 (its parts are Float32, 4 bytes each), the PTDF as a transposed view
# of what it stores, and the incidence matrix sparse; the reader on the Python
# side reads 8-byte values in column-major order and nothing else.
function _write_matrix(file::AbstractString, matrix)
    open(file, "w") do io
        write(io, Matrix{Float64}(matrix))
    end
    return nothing
end

# Write the nonzero entries of a complex matrix as raw Float64, an n_entries
# by 4 matrix column-major with no header: the 0-based row, the 0-based
# column, the real part and the imaginary part of each entry, the entries in
# row-major order. An entry whose two parts are both zero is left out. The
# Ybus of a large case is mostly zeros, so it is never made dense: its file
# holds 32 bytes per nonzero, and the Python side refuses an answer with too
# many of them before it reads the file. Answers the entry count.
function _write_triplets(file::AbstractString, matrix)
    cells = sort!(findall(!iszero, matrix); by = c -> (c[1], c[2]))
    out = Matrix{Float64}(undef, length(cells), 4)
    for (k, c) in enumerate(cells)
        value = matrix[c]
        out[k, 1] = c[1] - 1
        out[k, 2] = c[2] - 1
        out[k, 3] = Float64(real(value))
        out[k, 4] = Float64(imag(value))
    end
    open(file, "w") do io
        write(io, out)
    end
    return length(cells)
end

# The branches with a resistance of their own.
const RESISTIVE = Union{PSY.Line, PSY.MonitoredLine, PSY.TwoWindingTransformer}

# PowerNetworkMatrices takes the susceptance of a branch out of the admittance matrix. A shift
# turns the entry between the two buses, and 1 / (x * ratio * cos(shift)) comes out of it; of
# circuits in parallel with unlike r / x it comes out as that of their complex sum. In the
# equations of a DC power flow neither the shift nor the resistance is part of it, so both are
# taken off a copy. A phase shifter becomes a transformer with its ratio alone there, since of a
# phase shifter and a branch in parallel with it PowerNetworkMatrices keeps one.
function _reactances_alone!(copy)
    for br in collect(PSY.get_components(PSY.PhaseShiftingTransformer, copy))
        PSY.remove_component!(copy, br)
        PSY.add_component!(copy, PSY.TapTransformer(;
            name = PSY.get_name(br), available = PSY.get_available(br), active_power_flow = 0.0,
            reactive_power_flow = 0.0, arc = PSY.get_arc(br), r = br.r, x = br.x,
            primary_shunt = br.primary_shunt, tap = br.tap, rating = br.rating,
            base_power = br.base_power, base_voltage_primary = br.base_voltage_primary,
            base_voltage_secondary = br.base_voltage_secondary,
        ))
    end
    for br in PSY.get_components(RESISTIVE, copy)
        br.r = 0.0
    end
    return copy
end

# Turn the branches of a copy so that all of those between two buses run the way of the first by
# name, and answer the names of the ones that were turned. PowerNetworkMatrices has a susceptance
# for each direction, which it takes from the entry of the admittance matrix between the two
# buses: with branches both ways, each direction would count all of them.
function _one_direction!(copy)
    turned = Set{String}()
    first_arc = Dict{Tuple{Int, Int}, Any}()
    for br in sort!(collect(PSY.get_components(RESISTIVE, copy)); by = PSY.get_name)
        PSY.get_available(br) || continue
        arc = get!(first_arc, minmax(TS._arc_numbers(br)...), PSY.get_arc(br))
        arc_ends = (PSY.get_number(PSY.get_from(arc)), PSY.get_number(PSY.get_to(arc)))
        arc_ends == TS._arc_numbers(br) && continue
        br.arc = arc
        push!(turned, PSY.get_name(br))
    end
    return turned
end

# Whether the shift or the resistance of a branch would change a factor.
function _needs_reactances_alone(sys)
    pairs = [
        minmax(TS._arc_numbers(br)...) for br in PSY.get_components(RESISTIVE, sys) if
        PSY.get_available(br)
    ]
    return !allunique(pairs) ||
           any(br -> PSY.get_α(br) != 0.0, PSY.get_components(PSY.PhaseShiftingTransformer, sys))
end

# The System the shift and outage factors are worked out from: the session's own where that
# gives them, with one reference bus for each connected part.
function _for_factors(s::TS.Session)
    sys = isempty(s.other_references) ? s.sys : TS._keep_one_reference!(s, deepcopy(s.sys))
    _needs_reactances_alone(sys) || return sys
    copy = _reactances_alone!(deepcopy(sys))
    _one_direction!(copy)
    return copy
end

"""
    network_matrix_json(s::TS.Session; kind, file) -> String

Build one network matrix of the loaded case with PowerNetworkMatrices and
write it to `file` as raw Float64, column-major, with no header. `kind` is
"ptdf", "lodf", "ybus" or "incidence". A row of an arc is of all the branches
between its two buses (`_one_direction!`). The Ybus is of the branches and the
shunts, with no part of a load. It is complex and sparse, written as its nonzero
entries (`_write_triplets`) and never made dense; its answer carries their count
as `n_entries`. The answer is a JSON object with
the kind, the shape, the axes (arc entries `{"from", "to"}` or bus numbers),
the basename of the file written, the reference buses (not for ybus) and
`distributed_slack` false. Throws an `ArgumentError` for a kind it does not
know; a matrix PowerNetworkMatrices cannot build propagates as thrown.
"""
function network_matrix_json(s::TS.Session; kind::AbstractString, file::AbstractString)::String
    kind in KINDS || throw(ArgumentError("unknown network matrix kind: $(kind)"))
    base = basename(String(file))
    n_entries = nothing
    if kind == "ptdf"
        m = PNM.PTDF(_for_factors(s))
        data = PNM.get_ptdf_data(m)
        _write_matrix(String(file), data)
        rows = [_arc_entry(a) for a in PNM.get_arc_axis(m)]
        cols = Any[Int(b) for b in PNM.get_bus_axis(m)]
        ref_buses = Any[Int(b) for b in PNM.get_ref_bus(m)]
        complex = false
        files = Any[base]
    elseif kind == "lodf"
        m = PNM.LODF(_for_factors(s))
        data = PNM.get_lodf_data(m)
        _write_matrix(String(file), data)
        rows = [_arc_entry(a) for a in PNM.get_arc_axis(m)]
        cols = [_arc_entry(a) for a in PNM.get_arc_axis(m)]
        ref_buses = Any[Int(b) for b in PNM.get_ref_bus(m)]
        complex = false
        files = Any[base]
    elseif kind == "ybus"
        m = PNM.Ybus(
            TS._fix_switched_shunts!(deepcopy(s.sys)); include_constant_impedance_loads = false,
        )
        data = m.data
        n_entries = _write_triplets(String(file), data)
        rows = Any[Int(b) for b in PNM.get_bus_axis(m)]
        cols = Any[Int(b) for b in PNM.get_bus_axis(m)]
        ref_buses = nothing
        complex = true
        files = Any[base]
    else
        m = PNM.IncidenceMatrix(_for_factors(s))
        data = Float64.(Matrix(m.data))
        _write_matrix(String(file), data)
        rows = [_arc_entry(a) for a in PNM.get_arc_axis(m)]
        cols = Any[Int(b) for b in PNM.get_bus_axis(m)]
        ref_buses = Any[Int(b) for b in PNM.get_ref_bus(m)]
        complex = false
        files = Any[base]
    end
    n_rows, n_cols = size(data)
    answer = Dict{String, Any}(
        "kind" => String(kind),
        "n_rows" => n_rows,
        "n_cols" => n_cols,
        "complex" => complex,
        "file" => first(files),
        "files" => files,
        "rows" => rows,
        "cols" => cols,
        "distributed_slack" => false,
    )
    ref_buses === nothing || (answer["ref_buses"] = ref_buses)
    n_entries === nothing || (answer["n_entries"] = n_entries)
    return TS._to_json(answer)
end

# ---------------------------------------------------------------------------
# dc_pflow_json
# ---------------------------------------------------------------------------

# The PowerFlows solver of a DC method name.
function _dc_solver(method::AbstractString)
    method == "dc" && return PF.DCPowerFlow()
    method == "ptdf-dc" && return PF.PTDFDCPowerFlow()
    throw(ArgumentError("unknown DC power flow method: $(method); the methods are dc and ptdf-dc"))
end

# A load on `bus` of the copy `sys`, in per unit on the system base.
function _add_draw!(sys, name::AbstractString, bus, p_pu::Float64)
    base_mva = PSY.get_base_power(sys)
    PSY.add_component!(sys, PSY.PowerLoad(;
        name = name, available = true, bus = bus, active_power = p_pu, reactive_power = 0.0,
        base_power = base_mva, max_active_power = abs(p_pu), max_reactive_power = 0.0,
    ))
    return nothing
end

# PowerFlows' DC power flow has no phase shift and no conductance of a shunt. The flow of a
# branch is b * (angle_from - angle_to - shift): the part b * shift is put on the copy as
# what its two buses draw, and is taken off the flow of the branch again. A shunt draws its
# conductance at 1 pu. The answer is the part of each shifter in MW, by name, and what was
# added to the load of each bus for the shifters.
function _add_shifts_and_shunts!(sys)
    base_mva = PSY.get_base_power(sys)
    part_of = Dict{String, Float64}()
    drawn = Dict{Int, Float64}()
    PSY.with_units_base(sys, PSY.UnitSystem.SYSTEM_BASE) do
        for br in collect(PSY.get_components(PSY.TwoWindingTransformer, sys))
            PSY.get_available(br) && TS._shift(br) != 0.0 || continue
            part = PSY.get_series_susceptance(br) * TS._shift(br)
            name = PSY.get_name(br)
            arc = PSY.get_arc(br)
            for (bus, p) in ((PSY.get_from(arc), -part), (PSY.get_to(arc), part))
                n = PSY.get_number(bus)
                _add_draw!(sys, "shift-$(name)-at-$(n)", bus, p)
                drawn[n] = get(drawn, n, 0.0) + p * base_mva
            end
            part_of[name] = part * base_mva
        end
        for T in (PSY.FixedAdmittance, PSY.SwitchedAdmittance)
            for c in collect(PSY.get_components(T, sys))
                # What a branch loses to earth is no part of a DC power flow.
                g = PSY.get_available(c) && !TS._adapter_shunt(c) ? real(PSY.get_Y(c)) : 0.0
                g == 0.0 || _add_draw!(sys, "shunt-$(PSY.get_name(c))", PSY.get_bus(c), g)
            end
        end
    end
    return part_of, drawn
end

# The angle each bus is turned by: that of the reference its island has, by bus number. The
# branches of `flow_results` are the ones in service.
function _angle_of_island(ref_angles, flow_results)
    beside = Dict{Int, Vector{Int}}()
    for row in eachrow(flow_results)
        f, t = Int(row[:bus_from]), Int(row[:bus_to])
        push!(get!(beside, f, Int[]), t)
        push!(get!(beside, t, Int[]), f)
    end
    angle_of = copy(ref_angles)
    ahead = collect(keys(ref_angles))
    while !isempty(ahead)
        n = pop!(ahead)
        for other in get(beside, n, Int[])
            haskey(angle_of, other) && continue
            angle_of[other] = angle_of[n]
            push!(ahead, other)
        end
    end
    return angle_of
end

"""
    dc_pflow_json(s::TS.Session; method) -> String

Solve the DC power flow of the loaded case with PowerFlows' `solve_power_flow`
(`DCPowerFlow()` for `method` "dc", `PTDFDCPowerFlow()` for "ptdf-dc") on a
deep copy of the session's System, which stays untouched, and answer the
shape `pflow_json` answers with these differences: every reactive power is
`null`, every bus voltage magnitude is 1.0, which is what a DC power flow
takes it to be (a setpoint has no part in it), a phase shifter has its angle and a
shunt draws its conductance (`_add_shifts_and_shunts!`), and
a field `method` names the method. `tolerance` and `max_iterations` are
`null`: a DC power flow has neither. What PowerFlows logs at warning level
and above comes back as `notes`, not printed. Throws an `ArgumentError` for a
method it does not know.
"""
function dc_pflow_json(s::TS.Session; method::AbstractString)::String
    solver = _dc_solver(method)
    sys = TS._case_copy(s)
    base_mva = PSY.get_base_power(sys)

    # PowerFlows solves the angles with the reference at 0 but works the branch
    # flows out of the reference bus's stored angle (a case read from a file
    # stores its solved one, 32.7 degrees at Kundur's bus 1), so the flows out
    # of that bus come out wrong. The copy's reference angle is set to 0 for
    # the solve, and the angles of its island are reported shifted back by it.
    ref_angles = Dict{Int, Float64}()
    for b in PSY.get_components(PSY.ACBus, sys)
        if PSY.get_bustype(b) == PSY.ACBusTypes.REF
            ref_angles[PSY.get_number(b)] = PSY.get_angle(b)
            PSY.set_angle!(b, 0.0)
        end
    end

    # The loads of the case, before those the copy is given for its shifters and shunts.
    case_loads = [c for c in PSY.get_components(PSY.StaticInjection, sys) if TS._is_load(c)]
    shift_part, shift_drawn = _add_shifts_and_shunts!(sys)
    _reactances_alone!(sys)
    turned = _one_direction!(sys)

    logger = TS._NoteLogger()
    solved = Logging.with_logger(logger) do
        PF.solve_power_flow(solver, sys, PF.FlowReporting.BRANCH_FLOWS)
    end
    notes = [
        Dict{String, Any}("level" => TS._level_name(l), "text" => TS._scrub(t, (joinpath(s.scratch, "x"),))) for
        (l, t) in logger.records
    ]

    period = solved["1"]
    flow_results = period["flow_results"]
    bus_results = period["bus_results"]

    shift_of = _angle_of_island(ref_angles, flow_results)

    # Bus angles and loads from the bus results, keyed by number. The bus
    # results give a reference bus's scheduled generation, not the balance it
    # takes up, which is worked out from the flows leaving it below.
    angle_of = Dict{Int, Float64}()
    p_load_of = Dict{Int, Float64}()
    for row in eachrow(bus_results)
        n = Int(row[:bus_number])
        angle_of[n] = Float64(row[:θ]) + get(shift_of, n, 0.0)
        p_load_of[n] = Float64(row[:P_load]) - get(shift_drawn, n, 0.0)
    end
    # Branch flows from the flow results, matched to the reported branches by name. They are in
    # MW already (write_results scales by the system base), the way the branch runs in the copy.
    flow_by_name = Dict(String(row[:flow_name]) => Float64(row[:P_from_to]) for row in eachrow(flow_results))
    branches = Any[]
    # The active power each bus sends into the network, in MW: what its generators make less what
    # its loads draw.
    net_out = Dict{Int, Float64}()
    for br in PSY.get_components(PSY.ACBranch, sys)
        TS._is_reported_branch(br) || continue
        f, t = TS._arc_numbers(br)
        name = PSY.get_name(br)
        flow = get(flow_by_name, name, 0.0)
        if name in turned
            f, t, flow = t, f, -flow
        end
        p_from = flow - get(shift_part, name, 0.0)
        net_out[f] = get(net_out, f, 0.0) + p_from
        net_out[t] = get(net_out, t, 0.0) - p_from
        push!(branches, (
            name = name,
            from = f,
            to = t,
            ckt = TS._branch_ckt(name),
            p_from_mw = p_from,
            q_from_mvar = nothing,
            p_to_mw = -p_from,
            q_to_mvar = nothing,
        ))
    end
    p_gen_of = Dict{Int, Float64}(
        n => get(net_out, n, 0.0) + get(p_load_of, n, 0.0) for n in keys(p_load_of)
    )

    buses = Any[]
    bus_type_of = Dict{Int, PSY.ACBusTypes}()
    for b in PSY.get_components(PSY.ACBus, sys)
        n = PSY.get_number(b)
        bt = PSY.get_bustype(b)
        bus_type_of[n] = bt
        push!(buses, (
            number = n,
            v_pu = 1.0,
            angle_rad = get(angle_of, n, 0.0),
        ))
    end

    # Generators: the scheduled active power of every in-service generator, on
    # the system base. A reference bus's generators also take the balance the
    # bus results report (P_gen there is the injection the solver used, in
    # MW): the difference from their schedule is shared equally among those that
    # hold the voltage of the bus, since the others give what is stated.
    generators = Any[]
    loads = Any[]
    PSY.with_units_base(sys, PSY.UnitSystem.SYSTEM_BASE) do
        scheduled = Dict{Int, Float64}()
        count_on, holding_on = Dict{Int, Int}(), Dict{Int, Int}()
        for c in PSY.get_components(PSY.StaticInjection, sys)
            TS._is_generator(c) && PSY.get_available(c) || continue
            n = PSY.get_number(PSY.get_bus(c))
            scheduled[n] = get(scheduled, n, 0.0) + TS._active_power(c) * base_mva
            count_on[n] = get(count_on, n, 0) + 1
            TS._gives_its_q(c) || (holding_on[n] = get(holding_on, n, 0) + 1)
        end
        for c in PSY.get_components(PSY.StaticInjection, sys)
            TS._is_generator(c) || continue
            n = PSY.get_number(PSY.get_bus(c))
            p_mw = 0.0
            if PSY.get_available(c)
                p_mw = TS._active_power(c) * base_mva
                # Where only units that hold nothing run, they share.
                if bus_type_of[n] == PSY.ACBusTypes.REF && !(TS._gives_its_q(c) && haskey(holding_on, n))
                    p_mw += (get(p_gen_of, n, 0.0) - scheduled[n]) / get(holding_on, n, count_on[n])
                end
            end
            push!(generators, (
                name = PSY.get_name(c),
                bus = n,
                id = TS._generator_id(PSY.get_name(c), n),
                p_mw = p_mw,
                q_mvar = nothing,
            ))
        end
        for c in case_loads
            bus = PSY.get_bus(c)
            n = PSY.get_number(bus)
            p, _ = TS._load_pq(c, 1.0)
            push!(loads, (
                name = PSY.get_name(c),
                bus = n,
                id = TS._load_id(PSY.get_name(c), n),
                p_mw = p * base_mva,
                q_mvar = nothing,
            ))
        end
    end

    sort!(buses; by = x -> x.number)
    sort!(branches; by = x -> (minmax(x.from, x.to)..., x.ckt, x.name))
    sort!(generators; by = x -> (x.bus, x.id, x.name))
    sort!(loads; by = x -> (x.bus, x.id, x.name))

    return TS._to_json((
        converged = true,
        method = String(method),
        tolerance = nothing,
        max_iterations = nothing,
        notes = notes,
        buses = buses,
        branches = branches,
        generators = generators,
        loads = loads,
    ))
end

end # module
