# runtests_ops.jl: tests of TensaSiennaOps' dispatch_json, on MATPOWER cases
# the test writes into a temporary folder. Run as:
#   julia --project=<env> server/tests/julia/runtests_ops.jl
#
# The hand computations are beside each test. The cost unit is the one the
# hand-worked trial of the unit settled: PowerSystems reads a MATPOWER
# gencost model 2 row as QuadraticCurve(a, b, c) with the file's own numbers
# ($/MW^2h, $/MWh, $/h), and dispatch_json labels the curve as natural units
# before it builds the model, so the objective is the true cost in $/h of
# power in MW.

using Test
using JSON3
using Logging
using Dates

Logging.global_logger(Logging.ConsoleLogger(stderr, Logging.Warn))

include(joinpath(@__DIR__, "..", "..", "src", "tensa", "engines", "sienna", "julia", "TensaSienna.jl"))
include(joinpath(@__DIR__, "..", "..", "src", "tensa", "engines", "sienna", "julia", "TensaSiennaOps.jl"))
using .TensaSienna
using .TensaSiennaOps

const PSY = TensaSienna.PSY

# A two-generator one-load MATPOWER case: bus 1 the reference with generator
# A, bus 2 with generator B, bus 3 with a load of 150 MW, three lines of
# x = 0.1 pu on a 100 MVA base, each generator 0 to 200 MW with the ramp
# columns 0 (no data). `gencost_a` and `gencost_b` are the gencost
# rows (model 2, zero startup and shutdown, three coefficients). `mbase_b`
# is generator B's Mbase.
function two_gen_case(dir, gencost_a, gencost_b; mbase_b = 100.0)
    lines = [
        "function mpc = two_gen",
        "mpc.version = '2';",
        "mpc.baseMVA = 100.0;",
        "mpc.bus = [",
        "  1  3  0  0  0  0  1  1.0  0.0  230.0  1  1.1  0.9;",
        "  2  2  0  0  0  0  1  1.0  0.0  230.0  1  1.1  0.9;",
        "  3  1  150.0  30.0  0  0  1  1.0  0.0  230.0  1  1.1  0.9;",
        "];",
        "mpc.gen = [",
        "  1  0  0  9999  -9999  1.0  100.0  1  200.0  0  0  0  0  0  0  0  0  0  0  0  0;",
        "  2  0  0  9999  -9999  1.0  $(mbase_b)  1  200.0  0  0  0  0  0  0  0  0  0  0  0  0;",
        "];",
        "mpc.branch = [",
        "  1  2  0.0  0.1  0.0  0  0  0  0  0  1  -360  360;",
        "  1  3  0.0  0.1  0.0  0  0  0  0  0  1  -360  360;",
        "  2  3  0.0  0.1  0.0  0  0  0  0  0  1  -360  360;",
        "];",
        "mpc.gencost = [",
        "  $(gencost_a);",
        "  $(gencost_b);",
        "];",
    ]
    path = joinpath(dir, "two_gen.m")
    write(path, join(lines, "\n") * "\n")
    return path
end

# The two-bus AC hand case: bus 1 the reference with generator A (10 $/MWh),
# bus 2 with generator B (20 $/MWh) and a load of P = 100 MW, Q = 30 MVAr,
# one line 1-2 of r = 0.02 pu, x = 0.1 pu, b = 0, no rating, on a 100 MVA
# base. The MATPOWER rows have exactly the format's columns: 13 for a bus,
# 21 for a generator (PMAX column 9, MBASE column 7), 13 for a branch.
# `tap` is the branch's ratio column (0 for a line; exactly 1.0 makes
# PowerSystems read the branch as a Transformer2W, which with b = 0 is the
# same series impedance), `gs_2` the shunt conductance at bus 2 in MW at
# 1 pu (the bus row's Gs column), `name` the file's name.
function two_bus_ac_case(dir; tap = 0, gs_2 = 0, name = "two_bus")
    lines = [
        "function mpc = $(name)",
        "mpc.version = '2';",
        "mpc.baseMVA = 100.0;",
        "mpc.bus = [",
        "  1  3  0  0  0  0  1  1.0  0.0  230.0  1  1.1  0.9;",
        "  2  1  100.0  30.0  $(gs_2)  0  1  1.0  0.0  230.0  1  1.1  0.9;",
        "];",
        "mpc.gen = [",
        "  1  0  0  9999  -9999  1.0  100.0  1  200.0  0  0  0  0  0  0  0  0  0  0  0  0;",
        "  2  0  0  9999  -9999  1.0  100.0  1  200.0  0  0  0  0  0  0  0  0  0  0  0  0;",
        "];",
        "mpc.branch = [",
        "  1  2  0.02  0.1  0.0  0  0  0  $(tap)  0  1  -360  360;",
        "];",
        "mpc.gencost = [",
        "  2  0  0  3  0.0  10.0  0.0;",
        "  2  0  0  3  0.0  20.0  0.0;",
        "];",
    ]
    path = joinpath(dir, "$(name).m")
    write(path, join(lines, "\n") * "\n")
    return path
end

# The two-bus case with the line taken out: the load cannot be met.
function islanded_ac_case(dir)
    lines = [
        "function mpc = islanded",
        "mpc.version = '2';",
        "mpc.baseMVA = 100.0;",
        "mpc.bus = [",
        "  1  3  0  0  0  0  1  1.0  0.0  230.0  1  1.1  0.9;",
        "  2  1  100.0  30.0  0  0  1  1.0  0.0  230.0  1  1.1  0.9;",
        "];",
        "mpc.gen = [",
        "  1  0  0  9999  -9999  1.0  100.0  1  200.0  0  0  0  0  0  0  0  0  0  0  0  0;",
        "  2  0  0  9999  -9999  1.0  100.0  1  200.0  0  0  0  0  0  0  0  0  0  0  0  0;",
        "];",
        "mpc.branch = [",
        "  1  2  0.02  0.1  0.0  0  0  0  0  0  0  -360  360;",
        "];",
        "mpc.gencost = [",
        "  2  0  0  3  0.0  10.0  0.0;",
        "  2  0  0  3  0.0  20.0  0.0;",
        "];",
    ]
    path = joinpath(dir, "islanded.m")
    write(path, join(lines, "\n") * "\n")
    return path
end

# A three-bus case with a line limit that binds: generator A (bus 1,
# 10 $/MWh) and generator B (bus 2, 20 $/MWh), 100 MW each, meet a 150 MW load
# at bus 3 over a triangle of equal reactances, and the line 1-3 is rated
# 80 MVA.
function limited_case(dir)
    lines = [
        "function mpc = limited",
        "mpc.version = '2';",
        "mpc.baseMVA = 100.0;",
        "mpc.bus = [",
        "  1  3  0  0  0  0  1  1.0  0.0  230.0  1  1.1  0.9;",
        "  2  2  0  0  0  0  1  1.0  0.0  230.0  1  1.1  0.9;",
        "  3  1  150.0  30.0  0  0  1  1.0  0.0  230.0  1  1.1  0.9;",
        "];",
        "mpc.gen = [",
        "  1  0  0  9999  -9999  1.0  100.0  1  100.0  0  0  0  0  0  0  0  0  0  0  0  0;",
        "  2  0  0  9999  -9999  1.0  100.0  1  100.0  0  0  0  0  0  0  0  0  0  0  0  0;",
        "];",
        "mpc.branch = [",
        "  1  2  0.0  0.1  0.0  0  0  0  0  0  1  -360  360;",
        "  1  3  0.0  0.1  0.0  80.0  0  0  0  0  1  -360  360;",
        "  2  3  0.0  0.1  0.0  0  0  0  0  0  1  -360  360;",
        "];",
        "mpc.gencost = [",
        "  2  0  0  3  0.0  10.0  0.0;",
        "  2  0  0  3  0.0  20.0  0.0;",
        "];",
    ]
    path = joinpath(dir, "limited.m")
    write(path, join(lines, "\n") * "\n")
    return path
end

# The same two-generator case without gencost.
function no_cost_case(dir)
    lines = [
        "function mpc = no_cost",
        "mpc.version = '2';",
        "mpc.baseMVA = 100.0;",
        "mpc.bus = [",
        "  1  3  0  0  0  0  1  1.0  0.0  230.0  1  1.1  0.9;",
        "  2  2  0  0  0  0  1  1.0  0.0  230.0  1  1.1  0.9;",
        "  3  1  150.0  30.0  0  0  1  1.0  0.0  230.0  1  1.1  0.9;",
        "];",
        "mpc.gen = [",
        "  1  0  0  9999  -9999  1.0  100.0  1  100.0  0  0  0  0  0  0  0  0  0  0  0  0;",
        "  2  0  0  9999  -9999  1.0  100.0  1  100.0  0  0  0  0  0  0  0  0  0  0  0  0;",
        "];",
        "mpc.branch = [",
        "  1  2  0.0  0.1  0.0  0  0  0  0  0  1  -360  360;",
        "  1  3  0.0  0.1  0.0  0  0  0  0  0  1  -360  360;",
        "  2  3  0.0  0.1  0.0  0  0  0  0  0  1  -360  360;",
        "];",
    ]
    path = joinpath(dir, "no_cost.m")
    write(path, join(lines, "\n") * "\n")
    return path
end

function load_session(path)
    return TensaSienna.load_case(path; scratch = mktempdir())
end

# The dispatch in MW by component name: PowerSystems names a MATPOWER
# generator gen-<row of mpc.gen>, so A is gen-1 and B gen-2 (the route turns
# the names into keys through the session's key book).
function dispatch_of(answer)
    return Dict(String(row[:name]) => Float64(row[:p_mw]) for row in answer[:generators])
end

@testset "TensaSiennaOps dispatch_json" begin
    dir = mktempdir()

    @testset "linear costs: the cheaper generator takes the whole load" begin
        # Costs 10 and 20 $/MWh, load 150 MW, copper plate. By hand: the
        # cheaper generator A takes all 150 MW, B takes 0, the cost is
        # 150 * 10 = 1500 $/h.
        path = two_gen_case(dir, "2  0  0  3  0.0  10.0  0.0", "2  0  0  3  0.0  20.0  0.0")
        s = load_session(path)
        answer = JSON3.read(TensaSiennaOps.dispatch_json(s; network_model = "copper_plate"))
        @test answer[:status] == "completed"
        dispatch = dispatch_of(answer)
        @test abs(dispatch["gen-1"] - 150.0) <= 1e-6
        @test abs(dispatch["gen-2"] - 0.0) <= 1e-6
        @test abs(answer[:objective_per_h] - 1500.0) <= 1e-6 * 1500.0
        @test abs(answer[:objective_check_per_h] - 1500.0) <= 1e-6 * 1500.0
        @test abs(answer[:objective_per_h] - answer[:objective_check_per_h]) <= 1e-6 * 1500.0
        @test Float64(answer[:total_load_mw]) == 150.0
        @test abs(Float64(answer[:total_dispatch_mw]) - 150.0) <= 1e-6
        @test isempty(answer[:slacks])
        @test isempty(answer[:duals])
    end

    @testset "quadratic costs: equal marginal cost split" begin
        # A: 0.1 P^2 + 10 P, B: 0.1 P^2 + 20 P, load 150 MW. By hand: equal
        # marginal cost 0.2 PA + 10 = 0.2 PB + 20 with PA + PB = 150 gives
        # PA = 100 MW and PB = 50 MW; the cost is
        # 0.1*100^2 + 10*100 + 0.1*50^2 + 20*50 = 1000 + 1000 + 250 + 1000
        # = 3250 $/h. A wrong cost unit (the quadratic term weighed 100 times
        # too lightly) gives a different split, so the dispatch itself is the
        # check.
        path = two_gen_case(dir, "2  0  0  3  0.1  10.0  0.0", "2  0  0  3  0.1  20.0  0.0")
        s = load_session(path)
        answer = JSON3.read(TensaSiennaOps.dispatch_json(s; network_model = "copper_plate"))
        dispatch = dispatch_of(answer)
        @test abs(dispatch["gen-1"] - 100.0) <= 1e-4
        @test abs(dispatch["gen-2"] - 50.0) <= 1e-4
        @test abs(answer[:objective_per_h] - 3250.0) <= 1e-6 * 3250.0
        @test abs(answer[:objective_check_per_h] - 3250.0) <= 1e-6 * 3250.0
    end

    @testset "quadratic costs with a generator base that differs from the system's" begin
        # The same case with generator B's Mbase 200 MVA: the same answer.
        # Labelled DEVICE_BASE, as PowerSystems reads it, this case gives
        # 30 MW and 120 MW; in natural units the base does not enter.
        path = two_gen_case(
            dir, "2  0  0  3  0.1  10.0  0.0", "2  0  0  3  0.1  20.0  0.0"; mbase_b = 200.0
        )
        s = load_session(path)
        answer = JSON3.read(TensaSiennaOps.dispatch_json(s; network_model = "copper_plate"))
        dispatch = dispatch_of(answer)
        @test abs(dispatch["gen-1"] - 100.0) <= 1e-4
        @test abs(dispatch["gen-2"] - 50.0) <= 1e-4
        @test abs(answer[:objective_per_h] - 3250.0) <= 1e-6 * 3250.0
        @test abs(answer[:objective_check_per_h] - 3250.0) <= 1e-6 * 3250.0
    end

    @testset "the gencost constant term is in the cost, as MATPOWER counts it" begin
        # Costs 10 P + 100 and 20 P + 50 ($/h), load 150 MW, copper plate.
        # PowerSystems keeps each c0 out of the curve, in
        # ThermalGenerationCost.fixed. By hand: A takes all 150 MW; MATPOWER's
        # objective, every unit on, is 10 * 150 + 100 + 0 + 50 = 1650 $/h. The
        # solver's objective has no constant term: 1500 $/h, and the answer's
        # fixed_per_h is the 150 $/h between them.
        path = two_gen_case(dir, "2  0  0  3  0.0  10.0  100.0", "2  0  0  3  0.0  20.0  50.0")
        s = load_session(path)
        scratch_before = Set(readdir(s.scratch))
        answer = JSON3.read(TensaSiennaOps.dispatch_json(s; network_model = "copper_plate"))
        dispatch = dispatch_of(answer)
        @test abs(dispatch["gen-1"] - 150.0) <= 1e-6
        @test abs(answer[:objective_check_per_h] - 1650.0) <= 1e-6 * 1650.0
        @test abs(answer[:fixed_per_h] - 150.0) <= 1e-9
        @test abs(answer[:objective_per_h] - 1500.0) <= 1e-6 * 1500.0
        @test abs(
            answer[:objective_per_h] + answer[:fixed_per_h] - answer[:objective_check_per_h]
        ) <= 1e-6 * 1650.0
        # The build's folder is gone once the answer is made.
        @test Set(readdir(s.scratch)) == scratch_before
    end

    @testset "dc and ptdf with a line limit that binds" begin
        # By hand: on a triangle of equal reactances, a megawatt from bus 1 to
        # bus 3 takes two thirds of its way over the direct line, and one from
        # bus 2 one third, so the flow on 1-3 is (2 PA + PB) / 3. With
        # PA + PB = 150 that is 50 + PA / 3. Without the limit A, the cheaper,
        # runs at its 100 MW (83.3 MW on 1-3); the 80 MW rating holds it to
        # PA = 90 MW, PB = 60 MW, at 10 * 90 + 20 * 60 = 2100 $/h, with the
        # line at its limit. The copper plate ignores the line: 100 and 50 MW.
        path = limited_case(dir)
        for model in ("dc", "ptdf")
            s = load_session(path)
            answer = JSON3.read(TensaSiennaOps.dispatch_json(s; network_model = model))
            @test answer[:status] == "completed"
            @test answer[:network_model] == model
            dispatch = dispatch_of(answer)
            pa = dispatch["gen-1"]
            pb = dispatch["gen-2"]
            @test abs(pa - 90.0) <= 1e-4
            @test abs(pb - 60.0) <= 1e-4
            @test abs((2 * pa + pb) / 3 - 80.0) <= 1e-4
            @test abs(answer[:objective_per_h] - 2100.0) <= 1e-6 * 2100.0
            @test abs(answer[:objective_check_per_h] - 2100.0) <= 1e-6 * 2100.0
            @test isempty(answer[:slacks])
        end
        s = load_session(path)
        answer = JSON3.read(TensaSiennaOps.dispatch_json(s; network_model = "copper_plate"))
        dispatch = dispatch_of(answer)
        @test abs(dispatch["gen-1"] - 100.0) <= 1e-4
        @test abs(dispatch["gen-2"] - 50.0) <= 1e-4
    end

    @testset "a StandardLoad is part of the balance" begin
        # A case read from PSS/E holds StandardLoad, which the economic
        # dispatch template does not model by itself: the two-generator case
        # with its PowerLoad replaced by a StandardLoad of the same 150 MW
        # must dispatch the same 150 MW on the cheaper generator.
        path = two_gen_case(dir, "2  0  0  3  0.0  10.0  0.0", "2  0  0  3  0.0  20.0  0.0")
        s = load_session(path)
        old = only(collect(PSY.get_components(PSY.PowerLoad, s.sys)))
        bus = PSY.get_bus(old)
        PSY.remove_component!(s.sys, old)
        PSY.add_component!(
            s.sys,
            PSY.StandardLoad(;
                name = "standard-3", available = true, bus = bus, base_power = 100.0,
                constant_active_power = 1.5, constant_reactive_power = 0.3,
                max_constant_active_power = 1.5, max_constant_reactive_power = 0.3,
            ),
        )
        answer = JSON3.read(TensaSiennaOps.dispatch_json(s; network_model = "copper_plate"))
        @test Float64(answer[:total_load_mw]) == 150.0
        @test abs(Float64(answer[:total_dispatch_mw]) - 150.0) <= 1e-6
        dispatch = dispatch_of(answer)
        @test abs(dispatch["gen-1"] - 150.0) <= 1e-6
        @test abs(answer[:objective_per_h] - 1500.0) <= 1e-6 * 1500.0
    end

    @testset "a case with no cost data is refused" begin
        path = no_cost_case(dir)
        s = load_session(path)
        err = try
            TensaSiennaOps.dispatch_json(s; network_model = "copper_plate")
            nothing
        catch e
            e
        end
        @test err isa ErrorException
        @test occursin(
            "the case has no generator cost data; economic dispatch needs gencost records",
            sprint(showerror, err),
        )
    end

    @testset "an unknown network model is refused" begin
        path = two_gen_case(dir, "2  0  0  3  0.0  10.0  0.0", "2  0  0  3  0.0  20.0  0.0")
        s = load_session(path)
        err = try
            TensaSiennaOps.dispatch_json(s; network_model = "sdp")
            nothing
        catch e
            e
        end
        @test err isa ArgumentError
        @test occursin("network_model must be copper_plate, dc, ptdf or ac, got sdp", sprint(showerror, err))
    end

    @testset "the session's system is unchanged" begin
        path = two_gen_case(dir, "2  0  0  3  0.0  10.0  0.0", "2  0  0  3  0.0  20.0  0.0")
        s = load_session(path)
        before = TensaSienna.topology_json(s)
        TensaSiennaOps.dispatch_json(s; network_model = "copper_plate")
        @test TensaSienna.topology_json(s) == before
        # No time series was added to the session's system.
        @test !PSY.has_time_series(first(collect(PSY.get_components(PSY.PowerLoad, s.sys))))
    end

    @testset "duals are read back when asked" begin
        path = limited_case(dir)
        s = load_session(path)
        answer = JSON3.read(TensaSiennaOps.dispatch_json(s; network_model = "dc", duals = true))
        @test answer[:status] == "completed"
        @test answer[:duals] isa AbstractVector
    end

    @testset "ac: the two-bus case" begin
        # Bus 1: generator A (10 $/MWh); bus 2: a load of 100 MW + 30 MVAr and
        # generator B (20 $/MWh); one line z = 0.02 + 0.1i pu on 100 MVA; both
        # voltages in [0.9, 1.1] pu and reactive power free. B's reactive power
        # costs nothing, so the optimum carries the active power alone over the
        # line, at the voltages that make its losses smallest. Worked outside
        # PowerSimulations, by a direct search over V1 and V2 with the angle
        # that delivers exactly 1.0 pu at bus 2 (the equations
        # S = V conj(I), I = (V1 - V2) / z): V1 = 1.1, V2 = 1.0855 pu at
        # -4.887 degrees, losses 1.7099 MW, A at 101.7099 MW for 1017.099 $/h,
        # B at 0 MW. The line's reactive losses are x / r times the active
        # ones: 8.5495 MVAr.
        path = two_bus_ac_case(dir)
        s = load_session(path)
        answer = JSON3.read(TensaSiennaOps.dispatch_json(s; network_model = "ac"))
        @test answer[:status] == "completed"
        @test answer[:network_model] == "ac"
        dispatch = dispatch_of(answer)
        @test abs(dispatch["gen-1"] - 101.7099) <= 1e-3
        @test abs(dispatch["gen-2"] - 0.0) <= 1e-4
        @test abs(answer[:objective_per_h] - 1017.099) <= 1e-2
        @test abs(answer[:objective_check_per_h] - answer[:objective_per_h]) <= 1e-6 * 1017.099
        bus1 = only([row for row in answer[:buses] if Int(row[:bus]) == 1])
        bus2 = only([row for row in answer[:buses] if Int(row[:bus]) == 2])
        @test abs(Float64(bus1[:v_pu]) - 1.1) <= 1e-4
        @test abs(Float64(bus2[:v_pu]) - 1.0855) <= 1e-4
        @test abs(Float64(bus2[:angle_rad]) - (-4.887 * pi / 180)) <= 1e-3 * pi / 180
        branch = only(answer[:branches])
        @test abs(Float64(branch[:losses_mw]) - 1.7099) <= 1e-3
        @test abs(Float64(branch[:p_from_mw]) + Float64(branch[:p_to_mw]) - Float64(branch[:losses_mw])) <= 1e-9
        @test abs(Float64(answer[:total_losses_mw]) - 1.7099) <= 1e-3
        @test abs(
            Float64(answer[:total_dispatch_mw]) - Float64(answer[:total_load_mw]) -
            Float64(answer[:total_losses_mw])
        ) <= 1e-3
        @test isempty(answer[:slacks])
        q_of = Dict(String(row[:name]) => Float64(row[:q_mvar]) for row in answer[:generators])
        @test abs(Float64(branch[:losses_mvar]) - 8.5495) <= 1e-2
        @test abs(q_of["gen-1"] + q_of["gen-2"] - (30.0 + Float64(branch[:losses_mvar]))) <= 1e-3
        # A case without shunts carries no shunt note.
        @test !any(occursin("shunt", String(n[:text])) for n in answer[:notes])
    end

    @testset "ac: the voltage limits that are handed over hold" begin
        # The two-bus case above with bus 1 in [0.95, 1.03] and bus 2 in
        # [0.9, 1.0]. The same search gives V2 = 1.0 at its limit and
        # V1 = 1.0248 pu, inside its own, at 5.601 degrees: the line carries
        # 1 pu of current, so its losses are r = 0.02 pu, 2.0 MW.
        s = load_session(two_bus_ac_case(dir))
        before = Dict(PSY.get_number(b) => PSY.get_voltage_limits(b) for b in PSY.get_components(PSY.ACBus, s.sys))
        limits = JSON3.write([[1, 0.95, 1.03], [2, 0.9, 1.0]])
        answer = JSON3.read(TensaSiennaOps.dispatch_json(s; network_model = "ac", voltage_limits_json = limits))
        v = Dict(Int(row[:bus]) => Float64(row[:v_pu]) for row in answer[:buses])
        @test abs(v[1] - 1.0248) <= 2e-4
        @test abs(v[2] - 1.0) <= 1e-5
        @test abs(Float64(answer[:total_losses_mw]) - 2.0) <= 1e-3
        @test abs(answer[:objective_per_h] - 1020.0) <= 1e-2
        # They are the study's: the session's system keeps its own.
        @test before == Dict(PSY.get_number(b) => PSY.get_voltage_limits(b) for b in PSY.get_components(PSY.ACBus, s.sys))
        # A bus that is left out is an error, never one with the reader's limits.
        err = try
            TensaSiennaOps.dispatch_json(s; network_model = "ac", voltage_limits_json = "[[1, 0.95, 1.03]]")
            nothing
        catch e
            e
        end
        @test err !== nothing && occursin("bus 2", sprint(showerror, err))
    end

    @testset "ac: a branch with no rating, as a line, a transformer and a tap transformer" begin
        # The reader makes up a rating out of the voltage limits: with limits of
        # 0 (none) it comes to 0, which it takes for 1e6 pu. The model's numbers
        # then range over 1e12, which PowerSimulations' own check of them cannot
        # say without an error. With the limits handed over the optimum is that
        # of the test above, whichever type the branch is read as; the ratio of
        # 0.98 moves the tap transformer's voltages, so only its limits are held.
        limits = JSON3.write([[1, 0.95, 1.03], [2, 0.9, 1.0]])
        for (tap, type) in ((0, PSY.Line), (1.0, PSY.Transformer2W), (0.98, PSY.TapTransformer))
            path = two_bus_ac_case(dir; tap = tap, name = "no_limits_$(nameof(type))")
            text = replace(read(path, String), "1.1  0.9;" => "0  0;")
            write(path, text)
            row = tap == 0.98 ? """ "transformers": [[1, 2, "1", 0.98, 0.0]], """ : ""
            for corrections in (nothing, """{$(row) "unrated": [[1, 2, "1"]]}""")
                s = TensaSienna.load_case(path; scratch = mktempdir(), corrections = corrections)
                @test length(collect(PSY.get_components(type, s.sys))) == 1
                answer = JSON3.read(TensaSiennaOps.dispatch_json(s; network_model = "ac", voltage_limits_json = limits))
                v = Dict(Int(row[:bus]) => Float64(row[:v_pu]) for row in answer[:buses])
                @test abs(v[2] - 1.0) <= 1e-5
                @test v[1] <= 1.03 + 1e-6
                tap == 0.98 || @test abs(v[1] - 1.0248) <= 2e-4
                @test abs(Float64(answer[:total_losses_mw]) - 2.0) <= 1e-3
            end
        end
    end

    @testset "a branch with no rating is held to none" begin
        # One line of x = 1 pu from the cheap generator to a load of 90 MW. With
        # voltage limits of 0.9 the reader makes up a rating of 0.9^2 / 1 pu, 81 MVA,
        # which would leave 9 MW to the dear generator. The file rates nothing, so
        # the cheap one carries it all: 900 $/h.
        path = two_bus_ac_case(dir; name = "unrated")
        text = read(path, String)
        text = replace(text, "0.02  0.1  0.0" => "0.0  1.0  0.0", "1.1  0.9;" => "0.9  0.8;", "100.0  30.0  0" => "90.0  0.0  0")
        write(path, text)
        made_up = JSON3.read(TensaSiennaOps.dispatch_json(load_session(path); network_model = "dc"))
        @test abs(dispatch_of(made_up)["gen-1"] - 81.0) <= 1e-3
        for model in ("dc", "ptdf")
            s = TensaSienna.load_case(path; scratch = mktempdir(), corrections = """{"unrated": [[1, 2, "1"]]}""")
            answer = JSON3.read(TensaSiennaOps.dispatch_json(s; network_model = model))
            @test abs(dispatch_of(answer)["gen-1"] - 90.0) <= 1e-4
            @test abs(answer[:objective_per_h] - 900.0) <= 1e-3
        end
        # One the file does rate keeps its rating.
        rated = replace(text, "0.0  1.0  0.0  0  0" => "0.0  1.0  0.0  60.0  0")
        write(path, rated)
        answer = JSON3.read(TensaSiennaOps.dispatch_json(load_session(path); network_model = "dc"))
        @test abs(dispatch_of(answer)["gen-1"] - 60.0) <= 1e-4
        # A branch the System does not hold is said.
        s = TensaSienna.load_case(path; scratch = mktempdir(), corrections = """{"unrated": [[1, 3, "1"]]}""")
        @test occursin("branch 1-3 circuit 1 has no rating in the file", TensaSienna.report_json(s))
    end

    @testset "the angle across a line is held to the limits of the file and to no other" begin
        # A line of x = 1 pu from the cheap generator to a load of 130 MW carries it at 1.3
        # rad, 74 degrees. The reader takes 60 degrees where the file has no limit, which is
        # 104.72 MW. With 30 degrees in the file the line carries pi/6 pu, whichever end the
        # limit is told from.
        path = two_bus_ac_case(dir; name = "angles")
        text = replace(read(path, String), "0.02  0.1  0.0" => "0.0  1.0  0.0", "100.0  30.0  0" => "130.0  0.0  0")
        write(path, text)
        made_up = JSON3.read(TensaSiennaOps.dispatch_json(load_session(path); network_model = "dc"))
        @test abs(dispatch_of(made_up)["gen-1"] - 104.72) <= 1e-2
        for (rows, expected) in (
            ("[]", 130.0),
            ("""[[1, 2, "1", null, 30.0]]""", 100 * pi / 6),
            ("""[[1, 2, "1", -30.0, null]]""", 130.0),
            ("""[[2, 1, "1", -30.0, null]]""", 100 * pi / 6),
        )
            s = TensaSienna.load_case(path; scratch = mktempdir(), corrections = """{"unrated": [[1, 2, "1"]], "angle_limits": $(rows)}""")
            answer = JSON3.read(TensaSiennaOps.dispatch_json(s; network_model = "dc"))
            @test abs(dispatch_of(answer)["gen-1"] - expected) <= 1e-3
        end
    end

    @testset "ac: a Transformer2W branch is in the flows and the losses" begin
        # The two-bus case with the branch's ratio exactly 1.0: PowerSystems
        # reads it as a Transformer2W, which with b = 0 is the same series
        # impedance, so the hand values of the two-bus case hold: A at
        # 101.7099 MW, losses 1.7099 MW on the one branch. Without the
        # Transformer2W flows the losses would read 0 and the balance check
        # would refuse a correct solve.
        path = two_bus_ac_case(dir; tap = 1.0, name = "two_bus_t2w")
        s = load_session(path)
        @test length(collect(PSY.get_components(PSY.Transformer2W, s.sys))) == 1
        @test isempty(collect(PSY.get_components(PSY.Line, s.sys)))
        answer = JSON3.read(TensaSiennaOps.dispatch_json(s; network_model = "ac"))
        @test answer[:status] == "completed"
        dispatch = dispatch_of(answer)
        @test abs(dispatch["gen-1"] - 101.7099) <= 1e-3
        branch = only(answer[:branches])
        @test (Int(branch[:from]), Int(branch[:to])) == (1, 2)
        @test abs(Float64(branch[:losses_mw]) - 1.7099) <= 1e-3
        @test abs(Float64(answer[:total_losses_mw]) - 1.7099) <= 1e-3
        @test abs(
            Float64(answer[:total_dispatch_mw]) - Float64(answer[:total_load_mw]) -
            Float64(answer[:total_losses_mw])
        ) <= 1e-3
    end

    @testset "a bus shunt draws its power, in the ac and in the linear networks" begin
        # A shunt of 10 MW at 1 pu at bus 2: 10 * v^2 MW in the ac network, 10 MW in a linear
        # one. Nothing the copy was given for it is in the answer.
        path = two_bus_ac_case(dir; gs_2 = 10.0, name = "two_bus_shunt")
        s = load_session(path)
        @test length(collect(PSY.get_components(PSY.FixedAdmittance, s.sys))) == 1
        answer = JSON3.read(TensaSiennaOps.dispatch_json(s; network_model = "ac"))
        v = Dict(Int(row[:bus]) => Float64(row[:v_pu]) for row in answer[:buses])
        @test sort(collect(keys(v))) == [1, 2]
        @test length(answer[:branches]) == 1
        @test abs(Float64(answer[:total_shunt_mw]) - 10.0 * v[2]^2) <= 1e-4
        # What comes to bus 2 is the load and the shunt less what B gives.
        come = -Float64(only(answer[:branches])[:p_to_mw])
        @test abs(come - (100.0 + 10.0 * v[2]^2 - dispatch_of(answer)["gen-2"])) <= 1e-3
        @test dispatch_of(answer)["gen-1"] > 108.0
        @test !any(occursin("shunt", String(n[:text])) for n in answer[:notes])
        for model in ("copper_plate", "dc", "ptdf")
            linear = JSON3.read(TensaSiennaOps.dispatch_json(s; network_model = model))
            @test abs(dispatch_of(linear)["gen-1"] - 110.0) <= 1e-4
            @test Float64(linear[:total_load_mw]) == 100.0
            @test abs(Float64(linear[:total_shunt_mw]) - 10.0) <= 1e-9
        end
    end

    # The two-bus case with a second circuit, no resistance and 60 MW on each.
    function two_circuits(name; x2 = 0.3, second = "0  0", load = "100.0  0.0")
        path = two_bus_ac_case(dir; name = name)
        row = "  1  2  0.02  0.1  0.0  0  0  0  0  0  1  -360  360;"
        text = read(path, String)
        @assert occursin(row, text)
        text = replace(text, row =>
            "  1  2  0.0  0.1  0.0  60  0  0  0  0  1  -360  360;\n" *
            "  1  2  0.0  $(x2)  0.0  60  0  0  $(second)  1  -360  360;",
            "100.0  30.0" => load)
        write(path, text)
        return path
    end

    @testset "circuits in parallel each keep their own rating and flow" begin
        # x of 0.1 and 0.3 pu share the flow three to one, so the first comes to its 60 MW
        # with 20 MW on the other: 80 MW from A and 20 MW from B, 1200 \$/h. Held as one
        # branch with the rating of one circuit they would take 60 MW.
        for model in ("dc", "ptdf")
            answer = JSON3.read(TensaSiennaOps.dispatch_json(
                load_session(two_circuits("two_circuits")); network_model = model, duals = true,
            ))
            @test abs(dispatch_of(answer)["gen-1"] - 80.0) <= 1e-4
            @test abs(answer[:objective_per_h] - 1200.0) <= 1e-3
            model == "ptdf" && continue
            flows = sort([Float64(row[:p_mw]) for row in answer[:flows]])
            @test length(flows) == 2 && all(abs.(flows .- [20.0, 60.0]) .<= 1e-4)
            @test sort([Int(row[:bus]) for row in answer[:prices]]) == [1, 2]
        end
        # The ac network has both circuits, with their own ends and losses.
        path = two_circuits("two_circuits_ac"; x2 = 0.1, load = "100.0  30.0")
        text = replace(read(path, String), "0.0  0.1  0.0  60" => "0.04  0.2  0.02  0")
        write(path, text)
        answer = JSON3.read(TensaSiennaOps.dispatch_json(load_session(path); network_model = "ac"))
        @test length(answer[:buses]) == 2 && length(answer[:branches]) == 2
        # Two of twice the impedance are the one line of the case above. Their charging goes to
        # the units, which are free to take it: the active power is the same.
        a, b = answer[:branches]
        for field in (:p_from_mw, :q_from_mvar, :p_to_mw, :q_to_mvar)
            @test abs(Float64(a[field]) - Float64(b[field])) <= 1e-3
        end
        @test abs(Float64(answer[:total_losses_mw]) - 1.7099) <= 1e-3
        @test abs(Float64(a[:losses_mw]) - Float64(answer[:total_losses_mw]) / 2) <= 1e-3
    end

    @testset "a phase shifter has its angle in the dc and the ac network" begin
        # Two circuits of 0.1 pu, the second with a shift of 0.1 rad: it takes 1 pu less than
        # the first. With 100 MW through both that is 100 and 0, past the rating of 60 MW, so
        # the most that passes is 60 and -40: 20 MW from A.
        path = two_circuits("shifted"; x2 = 0.1, second = "1  $(rad2deg(0.1))")
        s = load_session(path)
        @test length(collect(PSY.get_components(PSY.PhaseShiftingTransformer, s.sys))) == 1
        answer = JSON3.read(TensaSiennaOps.dispatch_json(s; network_model = "dc"))
        @test abs(dispatch_of(answer)["gen-1"] - 20.0) <= 1e-4
        flows = sort([Float64(row[:p_mw]) for row in answer[:flows]])
        @test all(abs.(flows .- [-40.0, 60.0]) .<= 1e-4)
        ac = JSON3.read(TensaSiennaOps.dispatch_json(s; network_model = "ac"))
        # P = v1 v2 / x sin(angle), with the voltages of the answer.
        v = Dict(Int(row[:bus]) => (Float64(row[:v_pu]), Float64(row[:angle_rad])) for row in ac[:buses])
        across = v[1][2] - v[2][2]
        p = Dict(String(row[:ckt]) => Float64(row[:p_from_mw]) for row in ac[:branches])
        @test abs(p["1"] - 1000.0 * v[1][1] * v[2][1] * sin(across)) <= 1e-3
        @test abs(p["2"] - 1000.0 * v[1][1] * v[2][1] * sin(across - 0.1)) <= 1e-3
        @test p["1"] <= 60.0 + 1e-3 && p["2"] < 0.0
        err = try
            TensaSiennaOps.dispatch_json(s; network_model = "ptdf")
            nothing
        catch e
            e
        end
        @test err !== nothing && occursin("no angle of a phase shifter", sprint(showerror, err))
    end

    @testset "the dc network says where its branch is another" begin
        said(path) = any(
            occursin("x / (r^2 + x^2)", String(n[:text])) for n in
            JSON3.read(TensaSiennaOps.dispatch_json(load_session(path); network_model = "dc"))[:notes]
        )
        @test said(two_bus_ac_case(dir; name = "with_r"))
        @test !said(two_circuits("no_r"))
    end

    @testset "ac: the session's system is unchanged" begin
        path = two_bus_ac_case(dir)
        s = load_session(path)
        before = TensaSienna.topology_json(s)
        TensaSiennaOps.dispatch_json(s; network_model = "ac")
        @test TensaSienna.topology_json(s) == before
        @test !PSY.has_time_series(first(collect(PSY.get_components(PSY.PowerLoad, s.sys))))
    end

    @testset "ac: a load the model cannot meet is an error" begin
        # The two-bus case with the line out of service: the load at bus 2
        # cannot be reached, so the balance cannot hold and the error names
        # the losses.
        path = islanded_ac_case(dir)
        s = load_session(path)
        err = try
            TensaSiennaOps.dispatch_json(s; network_model = "ac")
            nothing
        catch e
            e
        end
        @test err isa ErrorException
        message = sprint(showerror, err)
        @test startswith(message, "economic dispatch did not meet the load:") ||
              occursin("economic dispatch did not", message)
    end

    # ---- uc_json ---------------------------------------------------------------

    # The hand-worked unit commitment case: generator A (bus 1), 10 $/MWh,
    # PMIN 50 MW, PMAX 200 MW, start-up 500 $ (the gencost row's second
    # number), no fixed term; generator B (bus 2), 30 $/MWh, PMIN 0,
    # PMAX 200 MW, no start-up cost; a load of 100 MW at bus 3 whose profile
    # is 40, 120, 150, 40 MW over four hours (factors 0.4, 1.2, 1.5, 0.4).
    # Every generator starts off, so one on in period 1 pays a start-up.
    #
    # A cannot run in an hour of 40 MW: its minimum is 50 and nothing can
    # absorb the surplus (copper plate, no sink), so every pattern with A on
    # in period 1 or 4 is infeasible: {1}, {4}, {1,2}, {1,3}, {1,4}, {2,4},
    # {3,4}, {1,2,3}, {1,2,4}, {1,3,4}, {2,3,4}, {1,2,3,4}. Of the rest, B
    # serves hours 1 and 4 at 30 $/MWh: 30 * (40 + 40) = 2400 $.
    #   {}:      B alone: 30 * (40+120+150+40) = 10500 $
    #   {2}:     one start; A at 120, B at 40+150+40:
    #            500 + 10*120 + 30*230 = 500 + 1200 + 6900 = 8600 $
    #   {3}:     one start; A at 150, B at 40+120+40:
    #            500 + 10*150 + 30*200 = 500 + 1500 + 6000 = 8000 $
    #   {2,3}:   one start; A at 120 and 150, B at 40+40:
    #            500 + 10*(120+150) + 30*80 = 500 + 2700 + 2400 = 5600 $
    # The optimum is A on in hours 2 and 3 with one start-up: 5600 $, split
    # energy 10*270 + 30*80 = 5100 $, start-up 500 $, fixed 0 $. `c0_a` is
    # A's gencost constant term in $/h (0 in the hand case).
    function uc_case(dir; startup_a = 500.0, c0_a = 0.0, shutdown_a = 0)
        lines = [
            "function mpc = uc_case",
            "mpc.version = '2';",
            "mpc.baseMVA = 100.0;",
            "mpc.bus = [",
            "  1  3  0  0  0  0  1  1.0  0.0  230.0  1  1.1  0.9;",
            "  2  2  0  0  0  0  1  1.0  0.0  230.0  1  1.1  0.9;",
            "  3  1  100.0  30.0  0  0  1  1.0  0.0  230.0  1  1.1  0.9;",
            "];",
            "mpc.gen = [",
            "  1  0  0  9999  -9999  1.0  100.0  1  200.0  50.0  0  0  0  0  0  0  0  0  0  0  0;",
            "  2  0  0  9999  -9999  1.0  100.0  1  200.0  0  0  0  0  0  0  0  0  0  0  0  0;",
            "];",
            "mpc.branch = [",
            "  1  2  0.0  0.1  0.0  0  0  0  0  0  1  -360  360;",
            "  1  3  0.0  0.1  0.0  0  0  0  0  0  1  -360  360;",
            "  2  3  0.0  0.1  0.0  0  0  0  0  0  1  -360  360;",
            "];",
            "mpc.gencost = [",
            "  2  $(startup_a)  $(shutdown_a)  3  0.0  10.0  $(c0_a);",
            "  2  0  0  3  0.0  30.0  0.0;",
            "];",
        ]
        path = joinpath(dir, "uc_case.m")
        write(path, join(lines, "\n") * "\n")
        return path
    end

    # The case facts' generator_ops rows for the case, as the Python side
    # reads them (tensa.engines.case_facts): one per mpc.gen row, with its row
    # number, and no ramp (both ramp columns are 0). The start-up cost in
    # them is not what the commitment uses: PowerSystems carries the gencost
    # row's STARTUP column into ThermalGenerationCost.start_up itself.
    function uc_ops(startup_a)
        return JSON3.write([
            Dict("bus" => 1, "gen_id" => "1", "row" => 1, "startup_usd" => startup_a,
                 "ramp_up_mw_per_min" => nothing, "ramp_down_mw_per_min" => nothing),
            Dict("bus" => 2, "gen_id" => "1", "row" => 2, "startup_usd" => 0.0,
                 "ramp_up_mw_per_min" => nothing, "ramp_down_mw_per_min" => nothing),
        ])
    end

    # A commitment of the hand case over four periods of `resolution_min`.
    function uc_run(s; resolution_min = 60, ops_json = uc_ops(500.0), overrides_json = "{}")
        return JSON3.read(TensaSiennaOps.uc_json(
            s;
            network_model = "copper_plate",
            horizon_h = 4 * resolution_min ÷ 60,
            resolution_min = resolution_min,
            series_json = "[0.4, 1.2, 1.5, 0.4]",
            overrides_json = overrides_json,
            ops_json = ops_json,
        ))
    end

    function uc_of(answer)
        return Dict(String(row[:name]) => row for row in answer[:generators])
    end

    @testset "uc: the hand-worked optimum" begin
        path = uc_case(dir)
        s = load_session(path)
        answer = JSON3.read(TensaSiennaOps.uc_json(
            s;
            network_model = "copper_plate",
            horizon_h = 4,
            resolution_min = 60,
            series_json = "[0.4, 1.2, 1.5, 0.4]",
            overrides_json = "{}",
            ops_json = uc_ops(500.0),
        ))
        @test answer[:status] == "completed"
        @test answer[:horizon_h] == 4
        @test answer[:resolution_min] == 60
        @test length(answer[:periods]) == 4
        gens = uc_of(answer)
        @test [Bool(v) for v in gens["gen-1"][:on]] == [false, true, true, false]
        # B (no minimum, no start-up, no fixed cost) on at 0 MW costs nothing,
        # so its on/off pattern in hours 2 and 3 is not unique: only its MW is.
        @test all(abs.(Float64.(gens["gen-1"][:p_mw]) .- [0.0, 120.0, 150.0, 0.0]) .<= 1e-4)
        @test all(abs.(Float64.(gens["gen-2"][:p_mw]) .- [40.0, 0.0, 0.0, 40.0]) .<= 1e-4)
        @test abs(Float64(answer[:cost][:energy]) - 5100.0) <= 1e-6 * 5100.0
        @test abs(Float64(answer[:cost][:startup]) - 500.0) <= 1e-6 * 500.0
        @test abs(Float64(answer[:cost][:fixed]) - 0.0) <= 1e-6
        @test abs(Float64(answer[:cost][:total]) - 5600.0) <= 1e-6 * 5600.0
        @test abs(Float64(answer[:objective]) - 5600.0) <= 1e-6 * 5600.0
        @test abs(Float64(answer[:objective_check]) - 5600.0) <= 1e-6 * 5600.0
        @test isempty(answer[:slacks])
        @test Float64.(answer[:total_load_mw]) == [40.0, 120.0, 150.0, 40.0]
        # The per-generator split: A's energy 10 * 270 = 2700 $, one start
        # 500 $; B's energy 30 * 80 = 2400 $.
        @test abs(Float64(gens["gen-1"][:energy]) - 2700.0) <= 1e-6 * 2700.0
        @test abs(Float64(gens["gen-1"][:startup]) - 500.0) <= 1e-6 * 500.0
        @test abs(Float64(gens["gen-2"][:energy]) - 2400.0) <= 1e-6 * 2400.0
        @test abs(Float64(gens["gen-2"][:startup]) - 0.0) <= 1e-6
    end

    @testset "uc: the start-up cost is the gencost row's, without the case facts" begin
        # PowerSystems carries the STARTUP column (make_thermal_gen reads
        # d["startup"]), so with no operations rows at all the hand optimum,
        # its one start-up of 500 $ included, is the same 5600 $.
        s = load_session(uc_case(dir))
        answer = uc_run(s; ops_json = "null")
        @test abs(Float64(answer[:cost][:startup]) - 500.0) <= 1e-6 * 500.0
        @test abs(Float64(answer[:cost][:total]) - 5600.0) <= 1e-6 * 5600.0
        @test abs(Float64(answer[:objective]) - 5600.0) <= 1e-6 * 5600.0
    end

    @testset "uc: the gencost constant term is paid per committed hour" begin
        # The hand case with A's constant term c0 = 40 $/h, which
        # PowerSystems keeps in ThermalGenerationCost.fixed. The patterns of
        # the enumeration each gain 40 $ per hour A is on, which does not
        # change the optimum: A on in hours 2 and 3, 5600 + 2 * 40 = 5680 $,
        # fixed 80 $. The solver charges `fixed` per committed step, so its
        # objective is the same 5680 $.
        s = load_session(uc_case(dir; c0_a = 40.0))
        answer = uc_run(s)
        gens = uc_of(answer)
        @test [Bool(v) for v in gens["gen-1"][:on]] == [false, true, true, false]
        @test abs(Float64(answer[:cost][:fixed]) - 80.0) <= 1e-6
        @test abs(Float64(gens["gen-1"][:fixed]) - 80.0) <= 1e-6
        @test abs(Float64(answer[:cost][:total]) - 5680.0) <= 1e-6 * 5680.0
        @test abs(Float64(answer[:objective_check]) - 5680.0) <= 1e-6 * 5680.0
        @test abs(Float64(answer[:objective]) - 5680.0) <= 1e-6 * 5680.0
    end

    @testset "uc: the gencost row's shut-down cost is in the cost" begin
        # The hand case with 200 $ for a stop of A. A stops once in every pattern but the ones
        # it runs to the end of, which gain nothing by it: A at its least 50 MW in hour 4 has
        # more than the load of 40 MW. So the optimum stays, 5600 + 200 = 5800 $.
        s = load_session(uc_case(dir; shutdown_a = 200))
        answer = uc_run(s)
        gens = uc_of(answer)
        @test [Bool(v) for v in gens["gen-1"][:on]] == [false, true, true, false]
        @test abs(Float64(answer[:cost][:shutdown]) - 200.0) <= 1e-6
        @test abs(Float64(gens["gen-1"][:shutdown]) - 200.0) <= 1e-6
        @test abs(Float64(answer[:cost][:total]) - 5800.0) <= 1e-6 * 5800.0
        @test abs(Float64(answer[:objective]) - 5800.0) <= 1e-6 * 5800.0
    end

    @testset "uc: four 15-minute periods" begin
        # The hand case over one hour in four 15-minute periods, with the same
        # factors 0.4, 1.2, 1.5, 0.4 and A's constant term c0 = 40 $/h. A
        # step of a quarter hour costs a quarter of the $/h curve, and A's
        # constant term 40 * 0.25 = 10 $ per committed step; a start-up is
        # 500 $ whatever the step. The patterns that are feasible (A cannot
        # run at 40 MW, as in the hourly case):
        #   {}:      B alone: 0.25 * 30 * 350 = 2625 $
        #   {2}:     500 + 10 + 0.25 * (10*120 + 30*230) = 510 + 2025 = 2535 $
        #   {3}:     500 + 10 + 0.25 * (10*150 + 30*200) = 510 + 1875 = 2385 $
        #   {2,3}:   500 + 20 + 0.25 * (10*270 + 30*80) = 520 + 1275 = 1795 $
        # The optimum is A on in periods 2 and 3: 1795 $, split energy
        # 1275 $, start-up 500 $, fixed 20 $.
        s = load_session(uc_case(dir; c0_a = 40.0))
        answer = uc_run(s; resolution_min = 15)
        @test answer[:status] == "completed"
        @test answer[:resolution_min] == 15
        @test String.(answer[:periods]) == [
            "2026-01-01T00:00:00", "2026-01-01T00:15:00",
            "2026-01-01T00:30:00", "2026-01-01T00:45:00",
        ]
        gens = uc_of(answer)
        @test [Bool(v) for v in gens["gen-1"][:on]] == [false, true, true, false]
        @test all(abs.(Float64.(gens["gen-1"][:p_mw]) .- [0.0, 120.0, 150.0, 0.0]) .<= 1e-4)
        @test all(abs.(Float64.(gens["gen-2"][:p_mw]) .- [40.0, 0.0, 0.0, 40.0]) .<= 1e-4)
        @test abs(Float64(answer[:cost][:energy]) - 1275.0) <= 1e-6 * 1275.0
        @test abs(Float64(answer[:cost][:startup]) - 500.0) <= 1e-6 * 500.0
        @test abs(Float64(answer[:cost][:fixed]) - 20.0) <= 1e-6
        @test abs(Float64(answer[:cost][:total]) - 1795.0) <= 1e-6 * 1795.0
        @test abs(Float64(answer[:objective]) - 1795.0) <= 1e-6 * 1795.0
    end

    @testset "uc: a failed commitment leaves no build folder" begin
        # A must run in every hour, which hour 1's 40 MW cannot hold.
        s = load_session(uc_case(dir))
        scratch_before = Set(readdir(s.scratch))
        @test_throws ErrorException uc_run(s; overrides_json = "{\"gen-1\": {\"must_run\": true}}")
        @test Set(readdir(s.scratch)) == scratch_before
        uc_run(s)
        @test Set(readdir(s.scratch)) == scratch_before
    end

    # The ramp case: generator A (bus 1), 10 $/MWh, 0 to 300 MW, RAMP_AGC 0
    # and RAMP_10 30 MW, which the op block publishes as 3 MW/min (180 MW in
    # an hour); generator B (bus 2), 30 $/MWh, 0 to 300 MW, no ramp data; a
    # load at bus 3 of 100 MW whose profile is 100, 300, 300 MW over three
    # hours. With `wind_first` the file has a wind unit (out of service) on
    # bus 1 as row 1, so A is row 2 and B row 3: a row that is not
    # dispatched comes before A on its bus. `startup_a` is A's start-up cost.
    function ramp_case(dir; wind_first = false, startup_a = 0.0)
        wind = wind_first ?
            ["  1  0  0  9999  -9999  1.0  100.0  0  100.0  0  0  0  0  0  0  0  0  0  0  0  0;"] :
            String[]
        wind_cost = wind_first ? ["  2  0  0  3  0.0  0.0  0.0;"] : String[]
        fuel = wind_first ?
            ["mpc.genfuel = {", "  'wind';", "  'coal';", "  'coal';", "};",
             "mpc.gentype = {", "  'WT';", "  'ST';", "  'ST';", "};"] :
            String[]
        lines = vcat([
            "function mpc = ramp_case",
            "mpc.version = '2';",
            "mpc.baseMVA = 100.0;",
            "mpc.bus = [",
            "  1  3  0  0  0  0  1  1.0  0.0  230.0  1  1.1  0.9;",
            "  2  2  0  0  0  0  1  1.0  0.0  230.0  1  1.1  0.9;",
            "  3  1  100.0  30.0  0  0  1  1.0  0.0  230.0  1  1.1  0.9;",
            "];",
            "mpc.gen = [",
        ], wind, [
            "  1  0  0  9999  -9999  1.0  100.0  1  300.0  0  0  0  0  0  0  0  0  30  0  0  0;",
            "  2  0  0  9999  -9999  1.0  100.0  1  300.0  0  0  0  0  0  0  0  0  0  0  0  0;",
            "];",
            "mpc.branch = [",
            "  1  2  0.0  0.1  0.0  0  0  0  0  0  1  -360  360;",
            "  1  3  0.0  0.1  0.0  0  0  0  0  0  1  -360  360;",
            "  2  3  0.0  0.1  0.0  0  0  0  0  0  1  -360  360;",
            "];",
            "mpc.gencost = [",
        ], wind_cost, [
            "  2  $(startup_a)  0  3  0.0  10.0  0.0;",
            "  2  0  0  3  0.0  30.0  0.0;",
            "];",
        ], fuel)
        path = joinpath(dir, wind_first ? "ramp_case_wind.m" : "ramp_case.m")
        write(path, join(lines, "\n") * "\n")
        return path
    end

    # The operations rows of the ramp case as tensa.engines.case_facts reads
    # them: A's ramp 3 MW/min (RAMP_10 / 10), none for B or the wind unit.
    function ramp_ops(; wind_first = false)
        row(n, bus, ramp) = Dict(
            "bus" => bus, "row" => n, "startup_usd" => 0.0,
            "ramp_up_mw_per_min" => ramp, "ramp_down_mw_per_min" => ramp,
        )
        rows = wind_first ?
            [row(1, 1, nothing), row(2, 1, 3.0), row(3, 2, nothing)] :
            [row(1, 1, 3.0), row(2, 2, nothing)]
        return JSON3.write(rows)
    end

    function ramp_run(s, ops_json)
        return JSON3.read(TensaSiennaOps.uc_json(
            s;
            network_model = "copper_plate",
            horizon_h = 3,
            resolution_min = 60,
            series_json = "[1.0, 3.0, 3.0]",
            overrides_json = "{}",
            ops_json = ops_json,
        ))
    end

    @testset "uc: the ramp the op block publishes is the one enforced" begin
        # By hand: A starts from 0 MW (every unit starts off) and climbs at
        # most 180 MW an hour. Hour 1: A 100 MW. Hour 2: A at most 280 MW, B
        # makes up 20 MW. Hour 3: A 300 MW. The cost is
        # 10 * (100 + 280 + 300) + 30 * 20 = 6800 + 600 = 7400 $. Without the
        # limit A takes all 700 MWh at 7000 $; with RAMP_10 read as MW per
        # minute (30, 1800 MW an hour) it would not bind either.
        s = load_session(ramp_case(dir))
        answer = ramp_run(s, ramp_ops())
        gens = uc_of(answer)
        @test all(abs.(Float64.(gens["gen-1"][:p_mw]) .- [100.0, 280.0, 300.0]) .<= 1e-4)
        @test all(abs.(Float64.(gens["gen-2"][:p_mw]) .- [0.0, 20.0, 0.0]) .<= 1e-4)
        @test abs(Float64(answer[:cost][:total]) - 7400.0) <= 1e-6 * 7400.0
        @test abs(Float64(answer[:objective]) - 7400.0) <= 1e-6 * 7400.0
        # With no operations rows nothing is published and nothing enforced.
        free = ramp_run(load_session(ramp_case(dir)), "null")
        @test abs(Float64(free[:cost][:total]) - 7000.0) <= 1e-6 * 7000.0
    end

    @testset "uc: an operations row is matched to its generator by its row" begin
        # The ramp case with a wind unit (out of service) as row 1 on bus 1,
        # A as row 2 with a start-up of 500 $. A row-by-bus match would give
        # A the wind row's data: no ramp and, from the operations rows, no
        # start-up. Matched by row, A has its 3 MW/min and the gencost row's
        # 500 $: A on in all three hours as in the ramp case, one start,
        # 7400 + 500 = 7900 $ (A off in hour 1 would cost 3000 $ for B's
        # 100 MW and limit A to 180 MW in hour 2: 11900 $).
        path = ramp_case(dir; wind_first = true, startup_a = 500.0)
        s = load_session(path)
        # The label of row 1 takes nothing from it: it is a unit like the others.
        wind = PSY.get_component(PSY.ThermalStandard, s.sys, "gen-1")
        @test wind !== nothing && !PSY.get_available(wind)
        @test PSY.get_component(PSY.ThermalStandard, s.sys, "gen-2") !== nothing
        answer = ramp_run(s, ramp_ops(; wind_first = true))
        gens = uc_of(answer)
        @test all(abs.(Float64.(gens["gen-2"][:p_mw]) .- [100.0, 280.0, 300.0]) .<= 1e-4)
        @test all(abs.(Float64.(gens["gen-3"][:p_mw]) .- [0.0, 20.0, 0.0]) .<= 1e-4)
        @test abs(Float64(answer[:cost][:startup]) - 500.0) <= 1e-6 * 500.0
        @test abs(Float64(answer[:cost][:total]) - 7900.0) <= 1e-6 * 7900.0
    end

    @testset "uc: start-up from an override when the gencost row has none" begin
        # The same case with A's STARTUP column 0: the request's override
        # adds what the column would have given, and the answer is the same
        # 5600 $ optimum. A wrong implementation that drops the override
        # answers a different cost.
        path = uc_case(dir; startup_a = 0.0)
        s = load_session(path)
        answer = JSON3.read(TensaSiennaOps.uc_json(
            s;
            network_model = "copper_plate",
            horizon_h = 4,
            resolution_min = 60,
            series_json = "[0.4, 1.2, 1.5, 0.4]",
            overrides_json = "{\"gen-1\": {\"startup_cost\": 500.0}}",
            ops_json = uc_ops(0.0),
        ))
        gens = uc_of(answer)
        @test [Bool(v) for v in gens["gen-1"][:on]] == [false, true, true, false]
        @test abs(Float64(answer[:cost][:total]) - 5600.0) <= 1e-6 * 5600.0
        @test abs(Float64(answer[:cost][:startup]) - 500.0) <= 1e-6 * 500.0
    end

    @testset "uc: a must-run override that cannot be met is an error" begin
        # A must run in every period, but hour 1's load is 40 MW and A's
        # minimum is 50: infeasible.
        path = uc_case(dir)
        s = load_session(path)
        err = try
            TensaSiennaOps.uc_json(
                s;
                network_model = "copper_plate",
                horizon_h = 4,
                resolution_min = 60,
                series_json = "[0.4, 1.2, 1.5, 0.4]",
                overrides_json = "{\"gen-1\": {\"must_run\": true}}",
                ops_json = uc_ops(500.0),
            )
            nothing
        catch e
            e
        end
        @test err isa ErrorException
        @test occursin("unit commitment did not", sprint(showerror, err))
    end

    @testset "uc: a minimum up time keeps A off" begin
        # With a minimum up time of 3 hours, A started in hour 2 (its only
        # useful start) would have to run hours 2 to 4, all inside the
        # horizon, and in hour 4 it cannot run (40 MW < PMIN 50); started in
        # hour 1 it cannot run either. So A stays off and B serves the whole
        # 350 MWh at 30 $/MWh: 10500 $, against the 5600 $ optimum an
        # implementation that drops the override answers.
        path = uc_case(dir)
        s = load_session(path)
        answer = JSON3.read(TensaSiennaOps.uc_json(
            s;
            network_model = "copper_plate",
            horizon_h = 4,
            resolution_min = 60,
            series_json = "[0.4, 1.2, 1.5, 0.4]",
            overrides_json = "{\"gen-1\": {\"min_up_h\": 3.0}}",
            ops_json = uc_ops(500.0),
        ))
        gens = uc_of(answer)
        @test [Bool(v) for v in gens["gen-1"][:on]] == [false, false, false, false]
        @test all(abs.(Float64.(gens["gen-2"][:p_mw]) .- [40.0, 120.0, 150.0, 40.0]) .<= 1e-4)
        @test abs(Float64(answer[:cost][:total]) - 10500.0) <= 1e-6 * 10500.0
    end

    @testset "uc: a series of the wrong length is refused" begin
        path = uc_case(dir)
        s = load_session(path)
        err = try
            TensaSiennaOps.uc_json(
                s;
                network_model = "copper_plate",
                horizon_h = 4,
                resolution_min = 60,
                series_json = "[1.0, 1.0]",
                overrides_json = "{}",
                ops_json = uc_ops(500.0),
            )
            nothing
        catch e
            e
        end
        @test err isa ArgumentError
        @test occursin(
            "the series block must give one positive finite factor per period",
            sprint(showerror, err),
        )
    end

    @testset "uc: an override of a generator the case lacks is refused" begin
        path = uc_case(dir)
        s = load_session(path)
        err = try
            TensaSiennaOps.uc_json(
                s;
                network_model = "copper_plate",
                horizon_h = 4,
                resolution_min = 60,
                series_json = "[0.4, 1.2, 1.5, 0.4]",
                overrides_json = "{\"gen-9\": {\"must_run\": true}}",
                ops_json = uc_ops(500.0),
            )
            nothing
        catch e
            e
        end
        @test err isa ArgumentError
        @test occursin("no generator named gen-9", sprint(showerror, err))
    end

    @testset "uc: the session's system is unchanged" begin
        path = uc_case(dir)
        s = load_session(path)
        before = TensaSienna.topology_json(s)
        TensaSiennaOps.uc_json(
            s;
            network_model = "copper_plate",
            horizon_h = 4,
            resolution_min = 60,
            series_json = "[0.4, 1.2, 1.5, 0.4]",
            overrides_json = "{}",
            ops_json = uc_ops(500.0),
        )
        @test TensaSienna.topology_json(s) == before
        @test !PSY.has_time_series(first(collect(PSY.get_components(PSY.PowerLoad, s.sys))))
    end

    @testset "uc: a case with no cost data is refused" begin
        path = no_cost_case(dir)
        s = load_session(path)
        err = try
            TensaSiennaOps.uc_json(
                s;
                network_model = "copper_plate",
                horizon_h = 4,
                resolution_min = 60,
                series_json = "[1.0, 1.0, 1.0, 1.0]",
                overrides_json = "{}",
                ops_json = "null",
            )
            nothing
        catch e
            e
        end
        @test err isa ErrorException
        @test occursin(
            "the case has no generator cost data; economic dispatch needs gencost records",
            sprint(showerror, err),
        )
    end

    @testset "a four-period profile becomes the load's series and one four-period forecast" begin
        # A four-period profile on the two-generator case's load (PowerSystems
        # names a MATPOWER load after its bus: bus3): factors 1.0, 1.1, 0.9,
        # 1.2 an hour apart. The series holds the factors, scaled by the
        # load's max_active_power (150 MW), and the forecast made of it spans
        # the four hours in one window.
        path = two_gen_case(dir, "2  0  0  3  0.0  10.0  0.0", "2  0  0  3  0.0  20.0  0.0")
        s = load_session(path)
        sys = deepcopy(s.sys)
        payload = JSON3.write(Dict(
            "start" => "2026-01-01T00:00:00",
            "resolution_s" => 3600,
            "steps" => 4,
            "loads" => [Dict("name" => "bus3", "factors" => [1.0, 1.1, 0.9, 1.2])],
        ))
        TensaSiennaOps.apply_series!(sys, payload)
        load = PSY.get_component(PSY.PowerLoad, sys, "bus3")
        @test load !== nothing
        ts = PSY.get_time_series(PSY.SingleTimeSeries, load, "max_active_power")
        @test collect(values(PSY.get_data(ts))) == [1.0, 1.1, 0.9, 1.2]
        @test PSY.IS.get_scaling_factor_multiplier(ts) === PSY.get_max_active_power
        @test PSY.get_max_active_power(load) * PSY.get_base_power(sys) == 150.0
        forecast = PSY.get_time_series(PSY.DeterministicSingleTimeSeries, load, "max_active_power")
        @test PSY.get_horizon(forecast) == Hour(4)
        # One window over the whole profile: PowerSystems records its interval as 0.
        @test PSY.IS.get_interval(forecast) == Second(0)
        # The session's own system is untouched.
        @test !PSY.has_time_series(PSY.get_component(PSY.PowerLoad, s.sys, "bus3"))
    end

    # ---- sim_json ---------------------------------------------------------------

    # The hand-worked simulation case is the uc case above: generator A
    # (bus 1), 10 $/MWh, PMIN 50 MW, PMAX 200 MW, start-up 500 $; generator B
    # (bus 2), 30 $/MWh, PMIN 0, PMAX 200 MW, no start-up cost; a load of
    # 100 MW at bus 3 whose profile is 40, 120, 150, 40 MW over the first
    # four hours and 40 MW for the rest of the day (the 96-step profile holds
    # each hour's factor for its four quarter-hours). The day-ahead
    # enumeration of the first four hours is beside uc_case: A on in hours 2
    # and 3 with one start-up, A at 120 and 150 MW, B at 40 MW in hours 1 and
    # 4. Hours 5 to 24 are 40 MW each, which A's 50 MW minimum cannot serve,
    # so B serves them at 30 $/MWh. The day-ahead cost is energy
    # 10 * (120 + 150) + 30 * 40 * 22 = 2700 + 26400 = 29100 $ plus one
    # start-up of 500 $: 29600 $. The real-time stage, held to that
    # commitment, dispatches each 15-minute period of an hour at that hour's
    # day-ahead MW (A 0, 120, 150, 0; B 40, 0, 0, 40, then B at 40 MW), and
    # its cost is the energy alone: 29100 $.
    function sim_profile()
        return vcat(fill(0.4, 4), fill(1.2, 4), fill(1.5, 4), fill(0.4, 84))
    end

    function sim_of(answer, stage_name, field)
        stage = only([st for st in answer[:stages] if String(st[:name]) == stage_name])
        return Dict(String(row[:name]) => Float64.(row[field]) for row in stage[field == :on ? :commitment : :dispatch])
    end

    @testset "sim: the hand-worked two-stage day" begin
        # With A's constant term c0 = 40 $/h, paid in each of A's two
        # committed day-ahead hours: 29600 + 80 = 29680 $ (the commitment is
        # the same: 40 $ an hour does not undo a saving of 20 $/MWh).
        path = uc_case(dir; c0_a = 40.0)
        s = load_session(path)
        scratch_before = Set(readdir(s.scratch))
        answer = JSON3.read(TensaSiennaOps.sim_json(
            s;
            load_profile = sim_profile(),
            network_model = "copper_plate",
            ops_json = uc_ops(500.0),
        ))
        @test answer[:status] == "completed"
        @test answer[:interval_minutes] == 60
        @test length(answer[:stages]) == 2
        da = only([st for st in answer[:stages] if String(st[:name]) == "DA"])
        rt = only([st for st in answer[:stages] if String(st[:name]) == "RT"])
        @test da[:kind] == "uc"
        @test da[:resolution_minutes] == 60
        @test da[:steps] == 24
        @test rt[:kind] == "dispatch"
        @test rt[:resolution_minutes] == 15
        @test rt[:steps] == 96
        on = sim_of(answer, "DA", :on)
        p_da = sim_of(answer, "DA", :p_mw)
        p_rt = sim_of(answer, "RT", :p_mw)
        # The day-ahead commitment: A on in hours 2 and 3 only.
        @test on["gen-1"] == vcat([0.0, 1.0, 1.0], fill(0.0, 21))
        # The day-ahead dispatch: A 0, 120, 150, 0; B 40, 0, 0, 40, then B at
        # 40 MW for the rest of the day.
        @test all(abs.(p_da["gen-1"][1:4] .- [0.0, 120.0, 150.0, 0.0]) .<= 1e-4)
        @test all(abs.(p_da["gen-1"][5:24]) .<= 1e-6)
        @test all(abs.(p_da["gen-2"][1:4] .- [40.0, 0.0, 0.0, 40.0]) .<= 1e-4)
        @test all(abs.(p_da["gen-2"][5:24] .- 40.0) .<= 1e-4)
        # The feed-forward: every 15-minute period of hours 1 and 4 to 24 has
        # A at 0 MW (without it the real-time stage is free to run A whenever
        # it is locally cheaper), and each period of hours 2 and 3 is at the
        # hour's day-ahead MW.
        for t in vcat(1:4, 13:96)
            @test abs(p_rt["gen-1"][t]) <= 1e-6
        end
        @test all(abs.(p_rt["gen-1"][5:8] .- 120.0) .<= 1e-4)
        @test all(abs.(p_rt["gen-1"][9:12] .- 150.0) .<= 1e-4)
        @test all(abs.(p_rt["gen-2"][1:4] .- 40.0) .<= 1e-4)
        @test all(abs.(p_rt["gen-2"][13:96] .- 40.0) .<= 1e-4)
        # The costs, recomputed from each stage's dispatch: DA 29680 $ (energy
        # 29100, one start-up 500, fixed 2 * 40), RT the energy alone, 29100 $.
        @test abs(Float64(da[:objective]) - 29680.0) <= 1e-6 * 29680.0
        @test abs(Float64(rt[:objective]) - 29100.0) <= 1e-6 * 29100.0
        @test isempty(answer[:slacks])
        # The store went under the session's scratch and is removed.
        @test startswith(String(answer[:store_dir]), "sim-")
        @test Set(readdir(s.scratch)) == scratch_before
    end

    @testset "sim: a day that cannot be met leaves no store" begin
        # Five times the load (500 MW) against 400 MW of generation: the
        # day-ahead stage cannot solve, and the store's folder goes with it.
        path = uc_case(dir)
        s = load_session(path)
        scratch_before = Set(readdir(s.scratch))
        err = try
            TensaSiennaOps.sim_json(
                s; load_profile = fill(5.0, 96), network_model = "copper_plate",
                ops_json = uc_ops(500.0),
            )
            nothing
        catch e
            e
        end
        @test err isa ErrorException
        @test Set(readdir(s.scratch)) == scratch_before
    end

    @testset "sim: a bad profile is refused" begin
        path = uc_case(dir)
        s = load_session(path)
        err = try
            TensaSiennaOps.sim_json(s; load_profile = fill(1.0, 95))
            nothing
        catch e
            e
        end
        @test err isa ArgumentError
        @test occursin(
            "load_profile must hold 96 numbers, one per 15-minute step of the day",
            sprint(showerror, err),
        )
        err = try
            TensaSiennaOps.sim_json(s; load_profile = vcat(fill(1.0, 95), [-0.5]))
            nothing
        catch e
            e
        end
        @test err isa ArgumentError
        @test occursin("load_profile entries must be finite numbers >= 0", sprint(showerror, err))
    end

    @testset "sim: an unknown network model is refused" begin
        path = uc_case(dir)
        s = load_session(path)
        err = try
            TensaSiennaOps.sim_json(s; load_profile = sim_profile(), network_model = "sdp")
            nothing
        catch e
            e
        end
        @test err isa ArgumentError
        @test occursin("network_model must be copper_plate, dc, ptdf or ac, got sdp", sprint(showerror, err))
    end

    @testset "sim: a case with no cost data is refused" begin
        path = no_cost_case(dir)
        s = load_session(path)
        err = try
            TensaSiennaOps.sim_json(s; load_profile = sim_profile())
            nothing
        catch e
            e
        end
        @test err isa ErrorException
        @test occursin(
            "the case has no generator cost data; economic dispatch needs gencost records",
            sprint(showerror, err),
        )
    end

    @testset "sim: the session's system is unchanged" begin
        path = uc_case(dir)
        s = load_session(path)
        before = TensaSienna.topology_json(s)
        TensaSiennaOps.sim_json(
            s;
            load_profile = sim_profile(),
            network_model = "copper_plate",
            ops_json = uc_ops(500.0),
        )
        @test TensaSienna.topology_json(s) == before
        @test !PSY.has_time_series(first(collect(PSY.get_components(PSY.PowerLoad, s.sys))))
    end
end

println("TENSA SIENNA OPS TESTS OK")
