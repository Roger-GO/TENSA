# runtests_edit.jl: tests of set_fields_json on a case built in code. Run as:
#   julia --project=<env> server/tests/julia/runtests_edit.jl
# Every field a study sets is set and read back.

using Test
using JSON3
using Logging

Logging.global_logger(Logging.ConsoleLogger(stderr, Logging.Warn))

include(joinpath(@__DIR__, "..", "..", "src", "tensa", "engines", "sienna", "julia", "TensaSienna.jl"))
using .TensaSienna

const PSY = TensaSienna.PSY

function edit_test_session()
    sys = PSY.System(100.0)
    bus1 = PSY.ACBus(;
        number = 1, name = "BUS1", available = true, bustype = PSY.ACBusTypes.REF,
        angle = 0.0, magnitude = 1.0, voltage_limits = (0.9, 1.1), base_voltage = 230.0,
    )
    bus7 = PSY.ACBus(;
        number = 7, name = "BUS7", available = true, bustype = PSY.ACBusTypes.PQ,
        angle = 0.0, magnitude = 1.0, voltage_limits = (0.9, 1.1), base_voltage = 230.0,
    )
    PSY.add_component!(sys, bus1)
    PSY.add_component!(sys, bus7)
    PSY.add_component!(
        sys,
        PSY.Line(;
            name = "1-7-i_1", available = true, active_power_flow = 0.0,
            reactive_power_flow = 0.0, arc = PSY.Arc(; from = bus1, to = bus7),
            r = 0.01, x = 0.1, b = (from = 0.0, to = 0.0), rating = 0.0,
            angle_limits = (min = -pi / 2, max = pi / 2),
        ),
    )
    PSY.add_component!(
        sys,
        PSY.ThermalStandard(;
            name = "generator-1-1", available = true, status = true, bus = bus1,
            active_power = 1.0, reactive_power = 0.0, rating = 1.0,
            active_power_limits = (min = 0.0, max = 2.0),
            reactive_power_limits = (min = -1.0, max = 1.0),
            ramp_limits = nothing, time_limits = nothing, base_power = 100.0,
            operation_cost = PSY.ThermalGenerationCost(nothing),
        ),
    )
    PSY.add_component!(
        sys,
        PSY.PowerLoad(;
            name = "load71", available = true, bus = bus7, base_power = 100.0,
            active_power = 0.5, reactive_power = 0.1,
            max_active_power = 0.5, max_reactive_power = 0.1,
        ),
    )
    PSY.add_component!(
        sys,
        PSY.FixedAdmittance(;
            name = "7-1", available = true, bus = bus7, Y = complex(0.0, 0.2),
        ),
    )
    return TensaSienna.Session(sys, mktempdir())
end

rows_of(rows...) = JSON3.write([
    Dict("key" => key, "name" => name, "field" => field, "value" => value) for (key, name, field, value) in rows
])
set(s, rows...) = JSON3.read(TensaSienna.set_fields_json(s, rows_of(rows...)))

@testset "set_fields_json" begin
    s = edit_test_session()
    sys = s.sys
    answer = set(
        s,
        ("load:7-1", "load71", "p_mw", 80.0),
        ("load:7-1", "load71", "q_mvar", 20.0),
        ("load:7-1", "load71", "in_service", false),
        ("gen:1-1", "generator-1-1", "p_mw", 120.0),
        ("gen:1-1", "generator-1-1", "in_service", false),
        ("branch:1-7-1", "1-7-i_1", "in_service", false),
    )
    @test isempty(answer[:refused])
    PSY.with_units_base(sys, PSY.UnitSystem.SYSTEM_BASE) do
        load = PSY.get_component(PSY.PowerLoad, sys, "load71")
        @test PSY.get_active_power(load) * 100.0 == 80.0
        @test PSY.get_max_active_power(load) * 100.0 == 80.0  # what the operations read
        @test PSY.get_reactive_power(load) * 100.0 == 20.0
        @test PSY.get_available(load) == false
        gen = PSY.get_component(PSY.ThermalStandard, sys, "generator-1-1")
        @test PSY.get_active_power(gen) * 100.0 == 120.0
        @test PSY.get_available(gen) == false
        @test PSY.get_available(PSY.get_component(PSY.Line, sys, "1-7-i_1")) == false
    end

    # A row that is refused does not stop the others.
    s2 = edit_test_session()
    answer2 = set(
        s2,
        ("load:9-1", "load91", "p_mw", 1.0),
        ("load:7-1", "load71", "name", 1.0),
        ("load:7-1", "load71", "p_mw", 60.0),
    )
    @test [String(row[:key]) for row in answer2[:refused]] == ["load:9-1", "load:7-1"]
    PSY.with_units_base(s2.sys, PSY.UnitSystem.SYSTEM_BASE) do
        load = PSY.get_component(PSY.PowerLoad, s2.sys, "load71")
        @test PSY.get_active_power(load) * 100.0 == 60.0
    end
end

@testset "a load that depends on the voltage keeps its shares" begin
    s = edit_test_session()
    sys = s.sys
    bus7 = PSY.get_component(PSY.ACBus, sys, "BUS7")
    load = PSY.StandardLoad(;
        name = "load72", available = true, bus = bus7, base_power = 100.0,
        constant_active_power = 0.2, constant_reactive_power = 0.0,
        current_active_power = 0.1, current_reactive_power = 0.06,
        impedance_active_power = 0.1, impedance_reactive_power = 0.04,
        max_constant_active_power = 0.2, max_constant_reactive_power = 0.0,
        max_current_active_power = 0.1, max_current_reactive_power = 0.06,
        max_impedance_active_power = 0.1, max_impedance_reactive_power = 0.04,
    )
    PSY.add_component!(sys, load)
    active(l) = [PSY.get_constant_active_power(l), PSY.get_current_active_power(l), PSY.get_impedance_active_power(l)]
    reactive(l) = [PSY.get_constant_reactive_power(l), PSY.get_current_reactive_power(l), PSY.get_impedance_reactive_power(l)]
    PSY.with_units_base(sys, PSY.UnitSystem.SYSTEM_BASE) do
        for (p, q) in ((80.0, 30.0), (0.0, 0.0), (20.0, -5.0))
            @test isempty(set(s, ("load:7-2", "load72", "p_mw", p), ("load:7-2", "load72", "q_mvar", q))[:refused])
            @test active(load) ≈ p / 100 .* [0.5, 0.25, 0.25] atol = 1e-12
            @test reactive(load) ≈ q / 100 .* [0.0, 0.6, 0.4] atol = 1e-12
            @test PSY.get_max_constant_active_power(load) ≈ p / 200 atol = 1e-12
        end
    end
end

@testset "a PV bus whose generators are all out of service becomes PQ" begin
    s = edit_test_session()
    sys = s.sys
    bus2 = PSY.ACBus(;
        number = 2, name = "BUS2", available = true, bustype = PSY.ACBusTypes.PV,
        angle = 0.0, magnitude = 1.0, voltage_limits = (0.9, 1.1), base_voltage = 230.0,
    )
    PSY.add_component!(sys, bus2)
    PSY.add_component!(
        sys,
        PSY.ThermalStandard(;
            name = "generator-2-1", available = true, status = true, bus = bus2,
            active_power = 0.5, reactive_power = 0.0, rating = 1.0,
            active_power_limits = (min = 0.0, max = 2.0),
            reactive_power_limits = (min = -1.0, max = 1.0),
            ramp_limits = nothing, time_limits = nothing, base_power = 100.0,
            operation_cost = PSY.ThermalGenerationCost(nothing),
        ),
    )
    answer = set(s, ("gen:2-1", "generator-2-1", "in_service", false))
    @test length(answer[:refused]) == 0
    @test [Int(r[:bus]) for r in answer[:retyped]] == [2]
    @test PSY.get_bustype(bus2) == PSY.ACBusTypes.PQ
    # The reference bus keeps its type whatever its generator does.
    @test PSY.get_bustype(first(b for b in PSY.get_components(PSY.ACBus, sys) if PSY.get_number(b) == 1)) == PSY.ACBusTypes.REF
end

println("TENSA SIENNA EDIT TESTS OK")
