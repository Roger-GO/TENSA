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
     "mbase_mva", "r_source_pu", "x_source_pu", "x_subtransient_pu", "op"];
    key = "gen:$(at)-$(id)", bus = at, id = id, given...,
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

built(; given...) = ((s, a) = build_case(JSON3.write(document(; given...))); (s.sys, JSON3.read(a)))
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

@testset "what no network can be made of is refused" begin
    @test_throws "MVA base" built(; base_mva = nothing)
    @test_throws "branch:1-2-9" built(; transformers = [], lines = [line(1, 2, "9"; r_pu = 0.01)])
end

@testset "a file PowerSystems reads again" begin
    mktempdir() do folder
        path = joinpath(folder, "case.json")
        profile = Dict{String, Any}("applies_to" => "*", "resolution_s" => 900.0, "factors" => [1.0, 0.5, 0.25])
        export_case(JSON3.write(document(;
            loads = [load(2, "1"; p_mw = 20.0, q_mvar = 5.0)],
            series = Dict{String, Any}("start" => "2030-06-01T00:00:00", "load" => [profile]),
        )), path)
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

@testset "the frequency a .raw file states" begin
    mktempdir() do folder
        path = joinpath(folder, "case.raw")
        stated(text) = (write(path, text); TensaSienna._raw_frequency(path))
        @test stated("0, 100.0, 33, 0, 0, 50.0 / a 60, 60 comment\nfirst\nsecond\n") == 50.0
        @test stated("@!IC, SBASE, REV, XFRRAT, NXFRAT, BASFRQ\n0, 100.0, 35, 0, 0, 50.0\n") == 50.0
        @test stated("0, 100.0 / no frequency\n") == 60.0
        @test stated("0, 100.0, 33, 0, 0, 0.0\n") == 60.0
    end
end
