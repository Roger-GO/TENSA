# runtests_case.jl: tests of TensaSiennaCase's build_case and export_case on documents written
# here. Run as:
#   julia --project=<env> server/tests/julia/runtests_case.jl
# The expected values are worked out by hand from the bases the document and PowerSystems state.

using Test
using JSON3
using Logging

Logging.global_logger(Logging.ConsoleLogger(stderr, Logging.Error))

const MODULES = joinpath(@__DIR__, "..", "..", "src", "tensa", "engines", "sienna", "julia")
include(joinpath(MODULES, "TensaSienna.jl"))
include(joinpath(MODULES, "TensaSiennaCase.jl"))
include(joinpath(MODULES, "TensaSiennaDyn.jl"))
using .TensaSiennaCase

const PSY = TensaSienna.PSY

# A record with every field of its kind, null where it is not given, as Python writes it.
record(fields; given...) = Dict{String, Any}(
    (name => nothing for name in fields)..., "in_service" => true, "more" => Dict{String, Any}(),
    (String(name) => value for (name, value) in given)...,
)
const BRANCH = ["key", "from", "to", "ckt", "name", "r_pu", "x_pu", "b_pu", "rate_a_mva", "rate_b_mva",
    "rate_c_mva", "angle_min_deg", "angle_max_deg"]
bus(number, type; given...) = record(
    ["name", "vn_kv", "v_pu", "angle_deg", "v_max_pu", "v_min_pu", "area", "zone", "owner", "area_slack"];
    key = "bus:$(number)", number = number, type = type, given...,
)
line(from, to, ckt; given...) = record(
    BRANCH; key = "branch:$(from)-$(to)-$(ckt)", from = from, to = to, ckt = ckt, given...,
)
transformer(from, to, ckt; given...) = record(
    [BRANCH; "rate_mva"; "vn_from_kv"; "vn_to_kv"; "tap"; "shift_deg"];
    key = "branch:$(from)-$(to)-$(ckt)", from = from, to = to, ckt = ckt, given...,
)
unit(at, id; given...) = record(
    ["name", "p_mw", "q_mvar", "v_set_pu", "angle_set_deg", "regulated_bus", "q_min_mvar", "q_max_mvar",
     "mbase_mva", "r_source_pu", "x_source_pu", "x_subtransient_pu", "rated_power_factor", "op"];
    key = "gen:$(at)-$(id)", bus = at, id = id, given...,
)
shunt(at, id; given...) = record(
    ["name", "g_mw", "b_mvar"]; key = "shunt:$(at)-$(id)", bus = at, id = id, given...,
)
load(at, id; given...) = record(
    ["name", "p_mw", "q_mvar", "zip"]; key = "load:$(at)-$(id)", bus = at, id = id, given...,
)
ops(; given...) = Dict{String, Any}(
    (name => nothing for name in ("p_min_mw", "p_max_mw", "ramp_up_mw_per_min", "ramp_down_mw_per_min",
        "min_up_h", "min_down_h", "cost", "initial_p_mw", "initial_status"))...,
    (String(name) => value for (name, value) in given)...,
)
polynomial(coefficients...) = Dict{String, Any}(
    "kind" => "polynomial", "coefficients" => collect(coefficients), "points" => nothing,
    "startup_usd" => nothing, "shutdown_usd" => nothing,
)

function document(; given...)
    fields = Dict{String, Any}(
        "tensa_case" => 1, "name" => "hand made", "base_mva" => 50.0, "freq_hz" => 50.0, "source" => nothing,
        "buses" => [
            bus(1, "ref"; vn_kv = 132.0, v_pu = 1.02, name = "Harbour"),
            bus(2, "pq"; vn_kv = 11.0, v_pu = 1.0, name = "Mill", v_min_pu = 0.9),
        ],
        "lines" => [], "generators" => [], "loads" => [], "shunts" => [], "devices" => [],
        "transformers" => [
            transformer(1, 2, "T1"; r_pu = 0.004, x_pu = 0.12, b_pu = 0.05, rate_mva = 75.0,
                vn_from_kv = 138.0, vn_to_kv = 11.5, tap = 1.025, rate_a_mva = 60.0),
        ],
        "dynamics" => [], "series" => nothing, "events" => [], "notes" => [], "ext" => Dict{String, Any}(),
    )
    for (name, value) in given
        fields[String(name)] = value
    end
    return fields
end

# What case_builder.py answers of the rules every engine shares: here every unit with a set point
# holds it, the units of a reference bus with no stated output meet its balance, or all of them
# where each has one, no document has a second reference bus, and a branch has to earth its
# charging and what `earth` gives.
function rules(made; notes = String[], earth = Dict(), switched = Dict())
    halves = Dict{String, Any}()
    vn = Dict(b["number"] => b["vn_kv"] for b in made["buses"])
    # As the Python side has it: without a system base there is nothing to put on it.
    branches = made["base_mva"] === nothing ? [] : [made["lines"]; made["transformers"]]
    for br in branches
        charging = something(br["b_pu"], 0.0) / 2
        if haskey(br, "rate_mva")
            step = something(br["vn_from_kv"], vn[br["from"]]) / vn[br["from"]]
            charging *= something(br["rate_mva"], made["base_mva"]) / made["base_mva"] / step^2
        end
        halves[br["key"]] = [[0.0, charging], [0.0, charging]]
    end
    volts = Dict(u["key"] => u["v_set_pu"] for u in made["generators"] if u["v_set_pu"] !== nothing)
    balance = String[]
    for b in made["buses"]
        b["type"] == "ref" || continue
        units = [u for u in made["generators"] if u["bus"] == b["number"] && u["in_service"]]
        open = [u for u in units if u["p_mw"] === nothing]
        append!(balance, [u["key"] for u in (isempty(open) ? units : open)])
    end
    return JSON3.write(Dict("volts" => volts, "balance" => balance, "notes" => notes, "earth" => merge(halves, earth),
        "switched" => switched, "network_groups" => ["DCLink"], "other_references" => Int[]))
end
session_of(; notes = String[], earth = Dict(), switched = Dict(), given...) = (made = document(; given...);
    build_case(JSON3.write(made), rules(made; notes = notes, earth = earth, switched = switched)))
built(; given...) = ((s, a) = session_of(; given...); (s.sys, JSON3.read(a)))
only_of(T, sys) = only(collect(PSY.get_components(T, sys)))
said(answer, words...) = any(note -> all(word -> occursin(word, note), words), answer.notes)

@testset "a transformer rated off the voltages of its buses" begin
    sys, answer = built()
    @test PSY.get_base_power(sys) == 50.0
    @test PSY.get_frequency(sys) == 50.0
    made = only_of(PSY.TapTransformer, sys)
    s = (138.0 / 132.0)^2
    ratio = 1.025 * (138.0 / 132.0) / (11.5 / 11.0)
    @test PSY.get_base_power(made) == 75.0
    @test made.r ≈ 0.004 * s
    @test made.x ≈ 0.12 * s
    @test made.tap ≈ ratio
    @test made.rating ≈ 60.0 / 75.0
    # Half of the charging stands behind the ratio and half at the second bus.
    @test imag(made.primary_shunt) ≈ 0.05 / s / 2 / ratio^2
    half = only_of(PSY.FixedAdmittance, sys)
    @test PSY.get_number(PSY.get_bus(half)) == 2
    @test imag(half.Y) ≈ 0.05 / s / 2 * 75.0 / 50.0
    # One voltage limit was given, and PowerSystems takes two.
    @test PSY.get_bus(sys, 2).voltage_limits == (min = 0.9, max = 2.0)
    @test PSY.get_ext(PSY.get_bus(sys, 2))["tensa"]["held"]["v_max_pu"] == Any[nothing, 2.0]
    @test said(answer, "bus:2", "voltage limit")
    @test PSY.get_bus(sys, 1).voltage_limits === nothing
end

@testset "a transformer with a shift, and one of the system's own base" begin
    sys, _ = built(; transformers = [
        transformer(1, 2, "1"; r_pu = 0.0, x_pu = 0.1, shift_deg = 30.0),
        transformer(1, 2, "2"; r_pu = 0.0, x_pu = 0.1),
    ])
    shifter, plain = only_of(PSY.PhaseShiftingTransformer, sys), only_of(PSY.Transformer2W, sys)
    @test shifter.α ≈ pi / 6
    @test (shifter.x, PSY.get_base_power(shifter)) == (0.1, 50.0)
    @test isempty(PSY.get_components(PSY.FixedAdmittance, sys))
    @test PSY.get_ext(plain)["tensa"]["held"]["tap"] == Any[nothing, 1.0]
    @test PSY.get_ext(plain)["tensa"]["key"] == "branch:1-2-2"
end

@testset "a unit on its own base, with its limits, ramps, times and cost" begin
    op = ops(; p_min_mw = 8.0, p_max_mw = 36.0, ramp_up_mw_per_min = 0.4, min_up_h = 6.0,
        cost = polynomial(0.02, 15.0, 10.0))
    sys, answer = built(; generators = [
        unit(1, "G1"; p_mw = 20.0, q_mvar = 4.0, v_set_pu = 1.03, mbase_mva = 40.0, q_min_mvar = -12.0,
            q_max_mvar = 16.0, op = op),
    ])
    made = only_of(PSY.ThermalStandard, sys)
    @test PSY.get_name(made) == "generator-1-G1"
    @test (made.active_power, made.reactive_power, made.base_power) == (0.5, 0.1, 40.0)
    @test made.active_power_limits == (min = 0.2, max = 0.9)
    @test made.reactive_power_limits == (min = -0.3, max = 0.4)
    @test made.ramp_limits == (up = 0.01, down = 0.01)
    @test made.time_limits == (up = 6.0, down = 0.0)
    @test said(answer, "gen:1-G1", "ramp rate")
    @test said(answer, "gen:1-G1", "minimum times")
    # The bus is held at the setpoint of the unit, not at the voltage the document last had.
    @test PSY.get_magnitude(PSY.get_bus(sys, 1)) == 1.03
    curve = PSY.get_variable(PSY.get_operation_cost(made))
    @test curve.power_units == PSY.UnitSystem.NATURAL_UNITS
    quadratic = PSY.get_function_data(PSY.get_value_curve(curve))
    fixed = PSY.get_fixed(PSY.get_operation_cost(made))
    @test PSY.get_quadratic_term(quadratic) ≈ 0.02
    @test PSY.get_proportional_term(quadratic) ≈ 15.0
    @test PSY.get_constant_term(quadratic) + fixed ≈ 10.0
end

@testset "what a branch has to earth beside equal charging" begin
    cable = line(1, 2, "9"; r_pu = 0.0, x_pu = 0.1, b_pu = 0.02)
    cable["more"] = Dict{String, Any}("g1" => 0.03, "b2" => 0.4)
    winding = transformer(1, 2, "1"; r_pu = 0.0, x_pu = 0.1, tap = 1.05)
    winding["more"] = Dict{String, Any}("g" => 0.02, "b1" => -0.1)
    earth = Dict("branch:1-2-9" => [[0.03, 0.01], [0.0, 0.41]], "branch:1-2-1" => [[0.01, -0.1], [0.01, 0.0]])
    s, _ = session_of(; lines = [cable], transformers = [winding], earth = earth)
    made = only_of(PSY.Line, s.sys)
    @test made.b == (from = 0.01, to = 0.41)
    @test made.g == (from = 0.03, to = 0.0)
    @test PSY.get_ext(made)["tensa"]["earth"] ==
          Dict("b_pu" => 0.02, "stood" => [[0.03, 0.01], [0.0, 0.41]])
    coil = only_of(PSY.TapTransformer, s.sys)
    @test coil.primary_shunt ≈ complex(0.01, -0.1) / 1.05^2
    half = only_of(PSY.FixedAdmittance, s.sys)
    @test (half.Y, PSY.get_number(PSY.get_bus(half))) == (complex(0.01, 0.0), 2)

    # The conductance of the line on shunts is the same network, and goes with the line.
    copy = deepcopy(s.sys)
    whole = TensaSienna.PNM.Ybus(copy).data
    TensaSienna._losses_as_shunts!(copy, PSY.get_components(PSY.Line, copy))
    @test only_of(PSY.Line, copy).g == (from = 0.0, to = 0.0)
    @test TensaSienna.PNM.Ybus(copy).data ≈ whole
    put = only(PSY.get_components(c -> startswith(PSY.get_name(c), "earth-"), PSY.FixedAdmittance, copy))
    @test TensaSienna._charged_branch(copy, put) === only_of(PSY.Line, copy)

    # A branch that a study takes out and puts back takes what it has to earth along.
    for on in (false, true)
        rows = [Dict("key" => "branch:1-2-1", "name" => PSY.get_name(coil),
            "field" => "in_service", "value" => on)]
        @test isempty(JSON3.read(TensaSienna.set_fields_json(s, JSON3.write(rows))).refused)
        @test (PSY.get_available(coil), PSY.get_available(half)) == (on, on)
    end
end

@testset "a switched shunt, and a device on the network PowerSystems has no model for" begin
    device(key, kind, refs) = Dict{String, Any}("key" => key, "kind" => kind, "name" => nothing,
        "in_service" => true, "values" => nothing, "refs" => refs, "params" => Dict{String, Any}())
    devices = [
        device("shunt:2-7", "ShuntSw", Dict{String, Any}("bus" => "bus:2")),
        device("link:1", "R", Dict{String, Any}()),
        device("gen:1-1/exciter", "EXDC2", Dict{String, Any}("syn" => "gen:1-1/machine")),
    ]
    switched = Dict("shunt:2-7" => Dict("bus" => 2, "y" => [0.0, 0.2]))
    sys, answer = built(; devices = devices, switched = switched)
    fixed = only(PSY.get_components(c -> PSY.get_name(c) == "2-shunt:2-7", PSY.FixedAdmittance, sys))
    @test fixed.Y == complex(0.0, 0.2)
    @test said(answer, "shunt:2-7", "fixed part")
    @test !haskey(answer.left_out, Symbol("shunt:2-7"))
    # What acts on the network is said with every study, a dynamic model with those that use it.
    @test said(answer, "link:1", "left out")
    @test any(note -> occursin("gen:1-1/exciter", note), answer.dynamics_notes)
    @test !any(note -> occursin("link:1", note) || occursin("shunt:2-7", note), answer.dynamics_notes)
    @test !said(answer, "exciter")
end

@testset "a load of three parts and one without a reactive power" begin
    parts = Dict{String, Any}("p" => [0.25, 0.25, 0.5], "q" => [0.5, 0.0, 0.5])
    sys, answer = built(; loads = [
        load(2, "1"; p_mw = 20.0, q_mvar = 5.0, zip = parts), load(2, "2"; p_mw = 10.0),
    ])
    whole = PSY.get_component(PSY.StandardLoad, sys, "load21")
    @test (whole.impedance_active_power, whole.current_active_power, whole.constant_active_power) == (0.1, 0.1, 0.2)
    @test (whole.impedance_reactive_power, whole.constant_reactive_power) == (0.05, 0.05)
    @test said(answer, "load:2-2", "taken as 0")
end

@testset "a machine on a base of its own" begin
    devices = [Dict{String, Any}(
        "key" => "gen:1-1/machine", "kind" => "GENCLS", "name" => nothing, "in_service" => true,
        "refs" => Dict{String, Any}("bus" => "bus:1", "gen" => "gen:1-1"), "values" => nothing,
        "params" => Dict{String, Any}("M" => 8.0, "D" => 1.0, "xd1" => 0.3, "ra" => 0.0, "Sn" => 80.0, "Vn" => 132.0),
    )]
    sys, _ = built(; generators = [unit(1, "1"; p_mw = 10.0, mbase_mva = 40.0)], devices = devices)
    machine = PSY.get_dynamic_injector(only_of(PSY.ThermalStandard, sys))
    @test PSY.get_base_power(machine) == 40.0
    # 0.3 on 80 MVA is 0.15 on 40; an inertia of 4 s on 80 MVA is one of 8 s on 40.
    @test PSY.get_Xd_p(PSY.get_machine(machine)) ≈ 0.15
    @test PSY.get_H(PSY.get_shaft(machine)) ≈ 8.0
    @test PSY.get_D(PSY.get_shaft(machine)) ≈ 2.0
    # What a reader needs for a value that is changed in the System.
    bases = PSY.get_ext(machine)["tensa"]["devices"][1]["bases"]
    @test bases["mbase_mva"] == 40.0
    @test bases["factors"]["xd1"] ≈ 0.5
    @test bases["factors"]["M"] ≈ 2.0
end

@testset "every base of the catalogue" begin
    kinds = JSON3.read(read(TensaSiennaCase.CATALOGUE, String), Dict{String, Any})["kinds"]
    bases(entries) = Set(p["per_unit_of"] for e in entries for p in values(e["params"]) if get(p, "per_unit_of", nothing) !== nothing)
    mapped = [e for e in values(kinds) if get(e, "sienna", nothing) !== nothing]
    # A new base in the catalogue has to get a rule, or a model on it would be left out of a System.
    @test isempty(filter(b -> base_rule(b) === nothing, bases(mapped)))
    @test Set(filter(b -> base_rule(b) === nothing, bases(values(kinds)))) ==
          Set(["device DC impedance", "device DC admittance"])
    # Machine 80 MVA and 10 kV, turbine 60 MVA, device 20 MVA and 12 kV, system 50 MVA, on a unit
    # of 40 MVA at a bus of 11 kV.
    own = TensaSiennaCase._Bases((80.0, 10.0), (60.0, 10.0), (20.0, 12.0), (50.0, 11.0), 40.0, 11.0)
    factor(text) = TensaSiennaCase._factor(text, own)
    @test factor(nothing) == 1.0
    @test factor("machine power") ≈ 2.0
    @test factor("1 / machine power") ≈ 0.5
    @test factor("turbine power") ≈ 1.5
    @test factor("1 / turbine power") ≈ 1 / 1.5
    @test factor("system power") ≈ 1.25
    @test factor("machine impedance") ≈ (10 / 11)^2 / 2
    @test factor("system impedance") ≈ 1 / 1.25
    @test factor("device impedance") ≈ (12 / 11)^2 / 0.5
    @test factor("device admittance") ≈ 0.5 / (12 / 11)^2
    @test factor("machine current") ≈ 2.0 / (10 / 11)
    @test factor("1 / machine current") ≈ (10 / 11) / 2.0
    @test factor("device current") ≈ 0.5 / (12 / 11)
end

@testset "a governor on the rating of its turbine" begin
    device(key, kind, refs, params) = Dict{String, Any}(
        "key" => key, "kind" => kind, "name" => nothing, "in_service" => true, "values" => nothing,
        "refs" => Dict{String, Any}(refs), "params" => Dict{String, Any}(params),
    )
    machine = device("gen:1-1/machine", "GENCLS", ["bus" => "bus:1", "gen" => "gen:1-1"],
        ["M" => 8.0, "D" => 1.0, "xd1" => 0.3, "ra" => 0.0, "Sn" => 80.0, "Vn" => 132.0])
    steam(more...) = device("gen:1-1/governor", "TGOV1", ["syn" => "gen:1-1/machine"],
        ["R" => 0.05, "VMAX" => 1.2, "VMIN" => 0.0, "T1" => 0.1, "T2" => 0.2, "T3" => 10.0, "Dt" => 0.1, more...])
    units = [unit(1, "1"; p_mw = 10.0, mbase_mva = 40.0)]
    for (more, on) in ((["Tn" => 60.0], 60.0), (["Tn" => 0.0], 80.0), ([], 80.0))
        sys, answer = built(; generators = units, devices = [machine, steam(more...)])
        @test isempty(answer.left_out)
        governor = PSY.get_prime_mover(PSY.get_dynamic_injector(only_of(PSY.ThermalStandard, sys)))
        @test governor.R ≈ 0.05 * 40.0 / on
        @test governor.valve_position_limits.max ≈ 1.2 * on / 40.0
        @test governor.D_T ≈ 0.1 * on / 40.0
    end
end

@testset "elements out of service and buses of one name" begin
    buses = [
        bus(1, "ref"; vn_kv = 132.0, name = "Same"), bus(2, "pq"; vn_kv = 132.0, name = "Same"),
        bus(3, "pq"; vn_kv = 132.0, in_service = false),
    ]
    sys, answer = built(; buses = buses, transformers = [], lines = [
        line(1, 2, "1"; r_pu = 0.01, x_pu = 0.1, b_pu = 0.02), line(2, 1, "A"; r_pu = 0.01, x_pu = 0.1),
        line(2, 3, "1"; r_pu = 0.01, x_pu = 0.1), line(1, 2, "3"; in_service = false),
    ])
    @test Set(PSY.get_name.(PSY.get_components(PSY.ACBus, sys))) == Set(["Same_1", "Same_2", "3"])
    @test PSY.get_bustype(PSY.get_bus(sys, 3)) == PSY.ACBusTypes.ISOLATED
    on = Dict(PSY.get_ext(l)["tensa"]["key"] => PSY.get_available(l) for l in PSY.get_components(PSY.Line, sys))
    @test on == Dict("branch:1-2-1" => true, "branch:2-1-A" => true, "branch:2-3-1" => false, "branch:1-2-3" => false)
    @test said(answer, "bus:3", "out of service")
    @test length(unique(entry.idx for entry in answer.names if entry.bucket == "line")) == 4
end

@testset "a unit that gives its reactive power on a bus another one holds" begin
    ranges = (q_min_mvar = -20.0, q_max_mvar = 20.0)
    units = [
        unit(1, "1"; p_mw = 5.0, q_mvar = 0.0, v_set_pu = 1.02, op = ops(; p_min_mw = 0.0, p_max_mw = 40.0), ranges...),
        unit(1, "2"; p_mw = 6.0, q_mvar = -2.0, op = ops(; p_min_mw = 0.0, p_max_mw = 40.0), ranges...),
        unit(2, "1"; p_mw = 4.0, q_mvar = 1.5, mbase_mva = 40.0, op = ops(; p_min_mw = 0.0, p_max_mw = 40.0), ranges...),
        unit(2, "2"; p_mw = 3.0, q_mvar = 0.0, v_set_pu = 1.01, op = ops(; p_min_mw = 0.0, p_max_mw = 40.0), ranges...),
        # One that makes no power, which PowerFlows would give no reactive power.
        unit(2, "3"; p_mw = 0.0, q_mvar = 2.5, op = ops(; p_min_mw = 0.0, p_max_mw = 40.0), ranges...),
    ]
    buses = [bus(1, "ref"; vn_kv = 132.0), bus(2, "pv"; vn_kv = 11.0, v_pu = 0.97)]
    given = (buses = buses, generators = units, loads = [load(2, "1"; p_mw = 25.0, q_mvar = 9.0)])
    s, text = session_of(; notes = ["a note of the rule"], given...)
    answer = JSON3.read(text)
    @test "a note of the rule" in answer.notes
    @test !said(answer, "no field for that")
    limits(sys) = Dict(PSY.get_name(g) => g.reactive_power_limits for g in PSY.get_components(PSY.ThermalStandard, sys))
    before = limits(s.sys)
    powers(rows) = Dict("$(row.bus)-$(row.id)" => (row.p_mw, row.q_mvar) for row in rows)
    stated = Dict("1-2" => (6.0, -2.0), "2-1" => (4.0, 1.5), "2-3" => (0.0, 2.5))
    found = JSON3.read(TensaSienna.pflow_json(s; tolerance = 1e-10))
    @test found.converged
    @test [row.v_pu for row in found.buses] ≈ [1.02, 1.01]
    free = powers(found.generators)
    @test all(collect(free[name]) ≈ collect(value) for (name, value) in stated)
    # What the buses give is what the network takes: the losses are the only difference.
    @test 0.0 < sum(first, values(free)) - 25.0 < 1.0
    @test limits(s.sys) == before
    # Several that hold one bus: each keeps what it is set to and takes an equal part of the rest,
    # by the rule of engines/reactive_split.py, from the case and not from the last solution.
    both = deepcopy(units)
    both[2]["v_set_pu"], both[5]["v_set_pu"] = 1.02, 1.01
    several, _ = session_of(; given..., generators = both)
    for _ in 1:2
        shared = powers(JSON3.read(TensaSienna.pflow_json(several; tolerance = 1e-10)).generators)
        @test shared["1-1"][1] - 5.0 ≈ shared["1-2"][1] - 6.0 atol = 1e-7
        @test shared["1-1"][2] ≈ shared["1-2"][2] + 2.0 atol = 1e-7
        @test shared["2-2"][2] ≈ shared["2-3"][2] - 2.5 atol = 1e-7
        @test (shared["2-2"][1], shared["2-3"][1]) == (3.0, 0.0)
        @test [sum(shared["1-$(n)"][i] for n in 1:2) for i in 1:2] ≈
              [sum(free["1-$(n)"][i] for n in 1:2) for i in 1:2] atol = 1e-6
    end
    @test all(PSY.get_available, PSY.get_components(PSY.ThermalStandard, s.sys))

    # The unit that holds bus 2 is taken to a limit it cannot meet, and the others stay.
    tight = deepcopy(units)
    tight[4]["q_min_mvar"], tight[4]["q_max_mvar"] = -0.1, 0.1
    bound, _ = session_of(; given..., generators = tight)
    limited = JSON3.read(TensaSienna.pflow_json(bound; tolerance = 1e-10, enforce_q_limits = true))
    held = powers(limited.generators)
    @test abs(held["2-2"][2]) ≈ 0.1
    @test all(collect(held[name]) ≈ collect(value) for (name, value) in stated)

    # A simulation solves the power flow of its copy once more, and starts every unit there.
    PSID = TensaSiennaDyn.PowerSimulationsDynamics
    for (one, given_there) in ((s, free), (several, powers(JSON3.read(TensaSienna.pflow_json(several; tolerance = 1e-10)).generators)))
        one.pflow_solved = true
        copy, _, _ = TensaSiennaDyn._prepared_copy(one, "power")
        @test PSID.solve_and_save_powerflow!(PSID.PF.ACPowerFlow{PSID.PF.TrustRegionACPowerFlow}(), copy, true)
        PSY.with_units_base(copy, PSY.UnitSystem.NATURAL_UNITS) do
            for g in PSY.get_components(PSY.ThermalStandard, copy)
                p, q = given_there[replace(PSY.get_name(g), "generator-" => "")]
                @test PSY.get_active_power(g) ≈ p atol = 1e-4
                @test PSY.get_reactive_power(g) ≈ q atol = 1e-4
            end
        end
    end
    @test Set(PSY.get_bustype(b) for b in PSY.get_components(PSY.ACBus, s.sys)) ==
          Set([PSY.ACBusTypes.REF, PSY.ACBusTypes.PV])

    # A file says it, since PowerFlows shares the power by itself.
    made = document(; given...)
    mktempdir() do folder
        told = JSON3.read(export_case(JSON3.write(made), rules(made), joinpath(folder, "case.json")))
        @test said(told, "gen:1-2, gen:2-1, gen:2-3", "no field for that")
    end
end

@testset "what no network can be made of is refused" begin
    @test_throws "MVA base" built(; base_mva = nothing)
    @test_throws "branch:1-2-9" built(; transformers = [], lines = [line(1, 2, "9"; r_pu = 0.01)])
end

@testset "a field of a record PowerSystems has no place for is kept with the element" begin
    made = document(;
        lines = [line(1, 2, "2"; r_pu = 0.01, x_pu = 0.1)],
        generators = [unit(1, "1"; p_mw = 20.0, v_set_pu = 1.02, rated_power_factor = 0.85)],
        loads = [load(2, "1"; p_mw = 20.0)],
        shunts = [shunt(2, "1"; b_mvar = 4.0)],
    )
    # One the builder has never heard of, as a field is that a record gains one day.
    for kind in ("buses", "lines", "transformers", "generators", "loads", "shunts"), item in made[kind]
        item["of_tomorrow"] = kind
    end
    s, _ = build_case(JSON3.write(made), rules(made))
    left(component) = PSY.get_ext(component)["tensa"]["left"]
    @test left(PSY.get_bus(s.sys, 1))["of_tomorrow"] == "buses"
    for (type, kind) in (
        (PSY.Line, "lines"), (PSY.TapTransformer, "transformers"), (PSY.ThermalStandard, "generators"),
        (PSY.StandardLoad, "loads"), (PSY.FixedAdmittance, "shunts"),
    )
        component = first(c for c in PSY.get_components(type, s.sys) if haskey(PSY.get_ext(c)["tensa"], "left"))
        @test left(component)["of_tomorrow"] == kind
        # What has a place is not said a second time.
        @test !any(name -> haskey(left(component), name), ("key", "in_service", "p_mw", "x_pu", "b_mvar"))
    end
    @test left(only_of(PSY.ThermalStandard, s.sys))["rated_power_factor"] == 0.85
end

@testset "a file PowerSystems reads again" begin
    mktempdir() do folder
        path = joinpath(folder, "case.json")
        profile = Dict{String, Any}("applies_to" => "*", "resolution_s" => 900.0, "factors" => [1.0, 0.5, 0.25])
        made = document(;
            loads = [load(2, "1"; p_mw = 20.0, q_mvar = 5.0)],
            series = Dict{String, Any}("start" => "2030-06-01T00:00:00", "load" => [profile]),
        )
        export_case(JSON3.write(made), rules(made), path)
        sys = PSY.System(path; runchecks = false)
        @test only_of(PSY.TapTransformer, sys).base_power == 75.0
        series = PSY.get_time_series_values(
            PSY.SingleTimeSeries, only_of(PSY.StandardLoad, sys), "max_active_power";
            ignore_scaling_factors = true,
        )
        @test series == [1.0, 0.5, 0.25]
        @test PSY.get_ext(sys)["tensa"]["name"] == "hand made"
    end
end
