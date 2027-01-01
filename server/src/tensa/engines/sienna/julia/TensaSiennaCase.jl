# TensaSiennaCase.jl: a PowerSystems System from TENSA's own case document.
# Included after TensaSienna.jl, whose Session it answers, the first time a session loads a
# document or writes one as a file of PowerSystems.
#
# `build_case` takes a `CaseDocument` as JSON (engines/case_doc.py) and makes one System of
# all of it: the network, the limits, the costs, the ramps, the load profiles and the dynamic
# models. Nothing goes through a `.raw`, `.dyr` or `.m` file, so nothing is lost to what those
# have no place for. Which type of PowerSystems a kind of dynamic model is, and which of its
# fields takes which parameter, is in the catalogue (`sienna` of a kind in
# engines/language/catalogue.json); no model is named here.
#
# Bases. The document is in MW, degrees and per unit of the system base; PowerSystems holds a
# line per unit of the system base and every device with a `base_power` per unit of that.
#   - A generator is per unit of its `mbase_mva`.
#   - A transformer is per unit of its `rate_mva` and of the voltage of its first bus, since
#     PowerSystems leaves the rated voltages out of the per-unit arithmetic: with
#     s = (vn_from / vn of the bus)^2, r and x are multiplied by s, the charging is divided by
#     it, and the ratio is tap * (vn_from / vn of from) / (vn_to / vn of to).
#   - A dynamic model is per unit of the generator's `mbase_mva` and the voltage of its bus:
#     an impedance on the machine's own Sn and Vn is multiplied by mbase / Sn * (Vn / bus)^2, a
#     power by Sn / mbase, a droop by mbase / Sn and a current by Sn / mbase * bus / Vn.
#
# What has no place in a System goes in the `ext` of its component under "tensa", where
# engines/sienna/read.py finds it again: `left` holds the fields PowerSystems has nothing for,
# and `held` those that had to be given another value, each with the document's own value and
# the one the System has, so that a value changed since in Sienna is not undone by reading it.
# The answer says all of it in words, one note for each kind of change.

module TensaSiennaCase

import ..TensaSienna as TS
using Dates
using JSON3
using Logging

const PSY = TS.PSY

export build_case, export_case, base_rule

const CATALOGUE = normpath(joinpath(@__DIR__, "..", "..", "language", "catalogue.json"))

# The output of a unit that is given no limit, and its reactive power: PSS/E's own value for it.
const NO_LIMIT_MW = 9999.0
# The voltage limits of a bus that is given one of the two.
const NO_V_MIN, NO_V_MAX = 0.0, 2.0
# The day a profile without a start begins on, which is the one the operations studies use.
const NO_START = "2026-01-01T00:00:00"
# The pieces a cost of a higher degree than two is cut into.
const COST_PIECES = 20
# The parts of a synchronous unit, and what stands in for one that is not there: a constant
# field voltage, a constant mechanical power and no stabiliser, as PowerSystems' reader has it.
const MACHINE_PARTS = ("machine", "shaft", "avr", "prime_mover", "pss")
const INVERTER_PARTS = ("converter", "active_power_control", "reactive_power_control", "inner_control")

const Record = Dict{String, Any}

_num(::Nothing) = nothing
_num(value::Real) = Float64(value)
_or(value, other) = value === nothing ? other : value
_same(a, b) = a !== nothing && b !== nothing && isapprox(a, b; rtol = 1e-12, atol = 1e-12)

# ---------------------------------------------------------------------------
# What is said
# ---------------------------------------------------------------------------

# One text for each kind of change, with the elements it is about, in the order they came.
mutable struct _Said
    texts::Vector{String}
    keys::Dict{String, Vector{String}}
end
_Said() = _Said(String[], Dict{String, Vector{String}}())

function _say!(said::_Said, key, text::AbstractString)
    haskey(said.keys, text) || (push!(said.texts, String(text)); said.keys[text] = String[])
    key in said.keys[text] || push!(said.keys[text], String(key))
    return nothing
end

function _in_words(said::_Said)
    return map(said.texts) do text
        keys = said.keys[text]
        more = length(keys) > 8 ? " and $(length(keys) - 8) more" : ""
        return string(join(first(keys, 8), ", "), more, ": ", text)
    end
end

mutable struct _Build
    sys::PSY.System
    base::Float64
    catalogue::Record
    said::_Said              # of the network and what is on it
    models::_Said            # of the dynamic models
    left_out::Dict{String, String}
    names::Vector{Record}
    taken::Dict{Symbol, Set{String}}
    unsupported::Vector{Record}
    dynamics::Vector{Record}
    own::Record
    rules::Record
end

# What of one element the System does not hold as the document has it.
struct _Rest
    left::Record
    held::Record
end
_Rest() = _Rest(Record(), Record())

function _hold!(rest::_Rest, field, given, held)
    rest.held[field] = Any[given, held]
    return held
end

# The value of a field, or `other` with a note where it is not given.
function _given!(b::_Build, rest::_Rest, record, field, other, text)
    value = record[field]
    value === nothing || return Float64(value)
    text === nothing || _say!(b.said, record["key"], text)
    return _hold!(rest, field, nothing, other)
end

# The fields of a record PowerSystems has nothing for, kept, and said where `text` is given.
function _keep!(b::_Build, rest::_Rest, record, fields, text = nothing)
    for field in fields
        value = record[field]
        (value === nothing || (value isa AbstractDict && isempty(value))) && continue
        rest.left[field] = value
        text === nothing || _say!(b.said, record["key"], text)
    end
    return nothing
end

# What of each kind of record a component has a place for, or `rest` a word on. `_keep_others!`
# keeps every other field, so a field a record gains is in the file from the day it is there.
const _BUS_FIELDS = Set([
    "key", "number", "name", "vn_kv", "type", "v_pu", "angle_deg", "v_max_pu", "v_min_pu", "area",
    "zone", "in_service",
])
const _BRANCH_FIELDS = Set([
    "key", "from", "to", "ckt", "name", "r_pu", "x_pu", "b_pu", "rate_a_mva", "rate_b_mva",
    "rate_c_mva", "angle_min_deg", "angle_max_deg", "in_service",
])
const _TRANSFORMER_FIELDS = union(_BRANCH_FIELDS, ["rate_mva", "vn_from_kv", "vn_to_kv", "tap", "shift_deg"])
const _GENERATOR_FIELDS = Set([
    "key", "bus", "id", "name", "p_mw", "q_mvar", "v_set_pu", "regulated_bus", "q_min_mvar",
    "q_max_mvar", "mbase_mva", "op", "in_service",
])
const _LOAD_FIELDS = Set(["key", "bus", "id", "name", "p_mw", "q_mvar", "zip", "in_service"])
const _SHUNT_FIELDS = Set(["key", "bus", "id", "name", "g_mw", "b_mvar", "in_service"])

_keep_others!(b::_Build, rest::_Rest, record, placed) =
    _keep!(b, rest, record, [field for field in keys(record) if !(field in placed)])

function _ext(rest::_Rest; own...)
    tensa = Record(String(name) => value for (name, value) in own if value !== nothing)
    isempty(rest.left) || (tensa["left"] = rest.left)
    isempty(rest.held) || (tensa["held"] = rest.held)
    return Dict{String, Any}("tensa" => tensa)
end

# A name no other component of its kind has. PowerSystems tells components apart by it.
function _name!(b::_Build, group::Symbol, name::AbstractString)
    used = get!(b.taken, group, Set{String}())
    free, n = String(name), 2
    while free in used
        free, n = "$(name)~$(n)", n + 1
    end
    push!(used, free)
    return free
end

function _named!(b::_Build, key, bucket, model, idx)
    push!(b.names, Record("key" => key, "bucket" => bucket, "model" => model, "idx" => idx))
    return nothing
end

# ---------------------------------------------------------------------------
# Buses
# ---------------------------------------------------------------------------

const _BUS_TYPES = Dict(
    "pq" => PSY.ACBusTypes.PQ,
    "pv" => PSY.ACBusTypes.PV,
    "ref" => PSY.ACBusTypes.REF,
    "isolated" => PSY.ACBusTypes.ISOLATED,
)

_is_live(bus) = bus["in_service"] && bus["type"] != "isolated"

# The magnitude and the angle a bus is held at by the units on it, where it is held. Which
# units hold a voltage, and at what, is `volts`.
function _held_voltage(bus, units, volts)
    at = [u for u in units if u["bus"] == bus["number"] && u["in_service"]]
    (bus["type"] in ("pv", "ref") && _is_live(bus)) || return nothing, nothing
    held = [volts[u["key"]] for u in at if haskey(volts, u["key"])]
    angle = nothing
    if bus["type"] == "ref"
        given = [Float64(u["angle_set_deg"]) for u in at if u["angle_set_deg"] !== nothing]
        isempty(given) || (angle = given[1])
    end
    return isempty(held) ? nothing : held[1], angle
end

function _add_buses!(b::_Build, document, volts)
    areas = Dict{Int, PSY.Area}()
    zones = Dict{Int, PSY.LoadZone}()
    out = Dict{Int, PSY.ACBus}()
    counts = Dict{String, Int}()
    for bus in document["buses"]
        name = something(bus["name"], "")
        counts[name] = get(counts, name, 0) + 1
    end
    for bus in document["buses"]
        rest = _Rest()
        number = Int(bus["number"])
        own = something(bus["name"], "")
        # Buses of one name are told apart by their numbers, as PowerSystems' reader does.
        name = isempty(strip(own)) ? string(number) : counts[own] > 1 ? "$(own)_$(number)" : own
        name = _name!(b, :bus, name)
        type = bus["type"]
        if !_is_live(bus)
            _say!(b.said, bus["key"], "the bus is out of service, so it is an isolated bus in " *
                  "PowerSystems and everything on it is out of service with it")
            type == "isolated" || _hold!(rest, "type", type, "isolated")
            bus["in_service"] && _hold!(rest, "in_service", true, false)
            type = "isolated"
        end
        v_set, a_set = _held_voltage(bus, document["generators"], volts)
        start = get(get(b.rules, "starts", Record()), string(number), (1.0, 0.0))
        v = _given!(b, rest, bus, "v_pu", _or(v_set, Float64(start[1])), nothing)
        a = _given!(b, rest, bus, "angle_deg", _or(a_set, Float64(start[2])), nothing)
        if v_set !== nothing && !_same(v_set, v)
            v = _hold!(rest, "v_pu", v, v_set)
        end
        if a_set !== nothing && !_same(a_set, a)
            a = _hold!(rest, "angle_deg", a, a_set)
        end
        low, high = _num(bus["v_min_pu"]), _num(bus["v_max_pu"])
        limits = nothing
        if low !== nothing || high !== nothing
            limits = (
                min = _given!(b, rest, bus, "v_min_pu", NO_V_MIN, "only one voltage limit is given. " *
                              "PowerSystems takes both or none, so the other is $(NO_V_MIN) or $(NO_V_MAX) pu"),
                max = _given!(b, rest, bus, "v_max_pu", NO_V_MAX, "only one voltage limit is given. " *
                              "PowerSystems takes both or none, so the other is $(NO_V_MIN) or $(NO_V_MAX) pu"),
            )
        end
        area = bus["area"] === nothing ? nothing : get!(areas, Int(bus["area"])) do
            made = PSY.Area(; name = string(bus["area"]))
            PSY.add_component!(b.sys, made)
            return made
        end
        zone = bus["zone"] === nothing ? nothing : get!(zones, Int(bus["zone"])) do
            made = PSY.LoadZone(;
                name = string(bus["zone"]), peak_active_power = 0.0, peak_reactive_power = 0.0,
            )
            PSY.add_component!(b.sys, made)
            return made
        end
        _keep_others!(b, rest, bus, _BUS_FIELDS)
        made = PSY.ACBus(;
            number = number,
            name = name,
            available = type != "isolated",
            bustype = _BUS_TYPES[type],
            angle = deg2rad(a),
            magnitude = v,
            voltage_limits = limits,
            base_voltage = _num(bus["vn_kv"]),
            area = area,
            load_zone = zone,
            ext = _ext(rest; key = bus["key"], name = _name_rest(bus, name)),
        )
        PSY.add_component!(b.sys, made)
        out[number] = made
        _named!(b, bus["key"], "bus", "Bus", number)
    end
    return out
end

# The document's own name where the component could not have it, beside the one it was given.
_name_rest(record, name) = record["name"] == name ? nothing : Any[record["name"], name]

# ---------------------------------------------------------------------------
# Branches
# ---------------------------------------------------------------------------

# Whether an element is in service in the System: one on a bus that is not there cannot be.
function _available!(rest::_Rest, record, buses...)
    record["in_service"] || return false
    all(PSY.get_available(bus) for bus in buses) && return true
    return _hold!(rest, "in_service", true, false)
end

# A rating in MVA as PowerSystems takes it, per unit of `base`; one no flow comes near for none.
function _rating!(b::_Build, rest::_Rest, record, base)
    given = _num(record["rate_a_mva"])
    given === nothing || given == 0.0 || return given / base
    return _hold!(rest, "rate_a_mva", given, TS.UNRATED_PU * b.base) / base
end

_per_unit(value, base) = value === nothing ? nothing : Float64(value) / base

function _branch_name!(b::_Build, record, from, to)
    text = "$(PSY.get_name(from))-$(PSY.get_name(to))-i_$(record["ckt"])"
    return _name!(b, :branch, text)
end

function _arc!(b::_Build, arcs, from, to)
    return get!(arcs, (PSY.get_number(from), PSY.get_number(to))) do
        arc = PSY.Arc(; from = from, to = to)
        PSY.add_component!(b.sys, arc)
        return arc
    end
end

const _NO_RESISTANCE = "the series resistance is not given and is taken as 0"

# A branch in service without a reactance is refused, as the writer of PSS/E files refuses it:
# one of zero would be another network.
function _reactance!(b::_Build, rest::_Rest, record)
    record["x_pu"] === nothing && record["in_service"] && throw(ArgumentError(
        "$(record["key"]) has no series reactance, so the network cannot be built",
    ))
    return _given!(b, rest, record, "x_pu", 0.0, nothing)
end

# What a branch has to earth at its two ends behind its ratio, per unit of the system base.
_to_earth(b::_Build, record) = Tuple(complex(Float64(g), Float64(s)) for (g, s) in b.rules["earth"][record["key"]])

# The document's own words for that, where a reader of the System would find others.
function _earth_rest(record, ends...)
    more = any(name -> haskey(record["more"], name), ("g", "g1", "g2", "b1", "b2"))
    record["b_pu"] === nothing || more || return nothing
    return Record("b_pu" => record["b_pu"], "stood" => [[real(y), imag(y)] for y in ends])
end

function _add_lines!(b::_Build, document, buses, arcs)
    for line in document["lines"]
        rest = _Rest()
        from, to = buses[Int(line["from"])], buses[Int(line["to"])]
        name = _branch_name!(b, line, from, to)
        at_from, at_to = _to_earth(b, line)
        free = rad2deg(TS.FREE_ANGLE)
        low = _given!(b, rest, line, "angle_min_deg", -free, nothing)
        high = _given!(b, rest, line, "angle_max_deg", free, nothing)
        _keep_others!(b, rest, line, _BRANCH_FIELDS)
        made = PSY.Line(;
            name = name,
            available = _available!(rest, line, from, to),
            active_power_flow = 0.0,
            reactive_power_flow = 0.0,
            arc = _arc!(b, arcs, from, to),
            r = _given!(b, rest, line, "r_pu", 0.0, _NO_RESISTANCE),
            x = _reactance!(b, rest, line),
            b = (from = imag(at_from), to = imag(at_to)),
            g = (from = real(at_from), to = real(at_to)),
            rating = _rating!(b, rest, line, b.base),
            angle_limits = (min = deg2rad(low), max = deg2rad(high)),
            rating_b = _per_unit(line["rate_b_mva"], b.base),
            rating_c = _per_unit(line["rate_c_mva"], b.base),
            ext = _ext(rest; key = line["key"], ckt = line["ckt"], name = _name_rest(line, name),
                earth = _earth_rest(line, at_from, at_to)),
        )
        _add_own!(b, line["key"], made)
        PSY.add_component!(b.sys, made)
        _named!(b, line["key"], "line", "Line", name)
    end
    return nothing
end

function _add_transformers!(b::_Build, document, buses, arcs)
    for item in document["transformers"]
        rest = _Rest()
        key = item["key"]
        from, to = buses[Int(item["from"])], buses[Int(item["to"])]
        name = _branch_name!(b, item, from, to)
        v_from, v_to = PSY.get_base_voltage(from), PSY.get_base_voltage(to)
        base = _given!(b, rest, item, "rate_mva", b.base, nothing)
        vn_from = _given!(b, rest, item, "vn_from_kv", v_from, nothing)
        vn_to = _given!(b, rest, item, "vn_to_kv", v_to, nothing)
        # Rated voltages with no bus voltage to set them against change nothing.
        step_from = vn_from === nothing || v_from === nothing ? 1.0 : vn_from / v_from
        step_to = vn_to === nothing || v_to === nothing ? 1.0 : vn_to / v_to
        tap = _given!(b, rest, item, "tap", 1.0, nothing)
        shift = _given!(b, rest, item, "shift_deg", 0.0, nothing)
        ratio = tap * step_from / step_to
        # What the branch has to earth at its first bus stands behind the ratio.
        at_from, at_to = _to_earth(b, item)
        primary = at_from * b.base / base / ratio^2
        available = _available!(rest, item, from, to)
        _keep!(b, rest, item, ("angle_min_deg", "angle_max_deg"),
               "a transformer of PowerSystems has no limits for the angle across it")
        _keep_others!(b, rest, item, _TRANSFORMER_FIELDS)
        own = (
            name = name,
            available = available,
            active_power_flow = 0.0,
            reactive_power_flow = 0.0,
            arc = _arc!(b, arcs, from, to),
            r = _given!(b, rest, item, "r_pu", 0.0, _NO_RESISTANCE) * step_from^2,
            x = _reactance!(b, rest, item) * step_from^2,
            primary_shunt = primary,
            rating = _rating!(b, rest, item, base),
            base_power = base,
            base_voltage_primary = vn_from,
            base_voltage_secondary = vn_to,
            rating_b = _per_unit(item["rate_b_mva"], base),
            rating_c = _per_unit(item["rate_c_mva"], base),
            ext = _ext(rest; key = key, ckt = item["ckt"], name = _name_rest(item, name),
                earth = _earth_rest(item, primary, at_to)),
        )
        made = if shift != 0.0
            PSY.PhaseShiftingTransformer(; own..., tap = ratio, α = deg2rad(shift))
        elseif ratio != 1.0
            PSY.TapTransformer(; own..., tap = ratio)
        else
            PSY.Transformer2W(; own...)
        end
        _add_own!(b, key, made)
        PSY.add_component!(b.sys, made)
        if !iszero(at_to)
            # There is no field for the second bus: an admittance there, per unit of the system
            # base, under the name by which TensaSienna.jl finds its branch.
            ends = "$(PSY.get_number(from))-$(PSY.get_number(to))"
            PSY.add_component!(b.sys, PSY.FixedAdmittance(;
                name = "charging-$(ends)-$(TS._branch_ckt(name))",
                available = available,
                bus = to,
                Y = at_to,
                ext = Dict{String, Any}("tensa" => Record("charging_of" => key)),
            ))
        end
        _named!(b, key, "transformer", "Line", name)
    end
    return nothing
end

# ---------------------------------------------------------------------------
# Loads and shunts
# ---------------------------------------------------------------------------

function _add_loads!(b::_Build, document, buses)
    out = Dict{String, PSY.StandardLoad}()
    for load in document["loads"]
        rest = _Rest()
        bus = buses[Int(load["bus"])]
        name = _name!(b, :load, "load$(load["bus"])$(load["id"])")
        p = _given!(b, rest, load, "p_mw", 0.0, "the power is not given and is taken as 0") / b.base
        q = _given!(b, rest, load, "q_mvar", 0.0, "the power is not given and is taken as 0") / b.base
        parts = load["zip"]
        constant = Record("p" => [0.0, 0.0, 1.0], "q" => [0.0, 0.0, 1.0])
        z, i, s = _or(parts, constant)["p"]
        zq, iq, sq = _or(parts, constant)["q"]
        # The fractions of a power of zero cannot be read off the parts of the load.
        if parts === nothing || p == 0.0 || q == 0.0
            _hold!(rest, "zip", parts, Record(
                "p" => p == 0.0 ? constant["p"] : [z, i, s], "q" => q == 0.0 ? constant["q"] : [zq, iq, sq],
            ))
        end
        _keep_others!(b, rest, load, _LOAD_FIELDS)
        made = PSY.StandardLoad(;
            name = name,
            available = _available!(rest, load, bus),
            bus = bus,
            base_power = b.base,
            constant_active_power = p * s,
            constant_reactive_power = q * sq,
            impedance_active_power = p * z,
            impedance_reactive_power = q * zq,
            current_active_power = p * i,
            current_reactive_power = q * iq,
            max_constant_active_power = p * s,
            max_constant_reactive_power = q * sq,
            max_impedance_active_power = p * z,
            max_impedance_reactive_power = q * zq,
            max_current_active_power = p * i,
            max_current_reactive_power = q * iq,
            ext = _ext(rest; key = load["key"], id = load["id"], name = _name_rest(load, name)),
        )
        _add_own!(b, load["key"], made)
        PSY.add_component!(b.sys, made)
        out[load["key"]] = made
        _named!(b, load["key"], "load", "PQ", name)
    end
    return out
end

function _add_shunts!(b::_Build, document, buses)
    for shunt in document["shunts"]
        rest = _Rest()
        bus = buses[Int(shunt["bus"])]
        name = _name!(b, :shunt, "$(shunt["bus"])-$(shunt["id"])")
        g = _given!(b, rest, shunt, "g_mw", 0.0, nothing)
        s = _given!(b, rest, shunt, "b_mvar", 0.0, nothing)
        _keep_others!(b, rest, shunt, _SHUNT_FIELDS)
        PSY.add_component!(b.sys, PSY.FixedAdmittance(;
            name = name,
            available = _available!(rest, shunt, bus),
            bus = bus,
            Y = complex(g, s) / b.base,
            ext = _ext(rest; key = shunt["key"], id = shunt["id"], name = _name_rest(shunt, name)),
        ))
        _named!(b, shunt["key"], "shunt", "Shunt", name)
    end
    for device in document["devices"]
        fixed = get(b.rules["switched"], device["key"], nothing)
        fixed === nothing && continue
        bus = buses[Int(fixed["bus"])]
        name = _name!(b, :shunt, "$(fixed["bus"])-$(device["key"])")
        PSY.add_component!(b.sys, PSY.FixedAdmittance(;
            name = name, available = device["in_service"] && PSY.get_available(bus), bus = bus,
            Y = complex(Float64(fixed["y"][1]), Float64(fixed["y"][2])),
            ext = Dict{String, Any}("tensa" => Record("stands_for" => device["key"])),
        ))
        _named!(b, device["key"], "shunt", "Shunt", name)
        _say!(b.said, device["key"], "a switched shunt is a fixed one here, at its fixed part (g and " *
              "b). Its blocks and its voltage control are left out, so the voltages can differ from those of " *
              "an engine that switches the blocks")
    end
    return nothing
end

# ---------------------------------------------------------------------------
# Generators
# ---------------------------------------------------------------------------

_polynomial(coefficients, p) = foldl((sum, c) -> sum * p + c, coefficients; init = 0.0)

# The cost of a unit in \$/h over MW. PowerSystems has a quadratic with its constant beside it,
# and a curve of points; one of a higher degree is cut into straight pieces between the limits.
function _cost!(b::_Build, rest::_Rest, unit, op)
    cost = op["cost"]
    if cost === nothing
        _hold!(rest, "op.cost", nothing, _free(0.0, 0.0))
        return PSY.ThermalGenerationCost(;
            variable = _natural(PSY.QuadraticCurve(0.0, 0.0, 0.0)), fixed = 0.0, start_up = 0.0, shut_down = 0.0,
        )
    end
    started = _given_cost!(rest, cost, "startup_usd")
    stopped = _given_cost!(rest, cost, "shutdown_usd")
    fixed = 0.0
    if cost["kind"] == "piecewise"
        curve = PSY.PiecewisePointCurve([(Float64(p), Float64(c)) for (p, c) in cost["points"]])
    else
        given = Float64.(cost["coefficients"])
        used = given[something(findfirst(!iszero, given), length(given)):end]
        if length(used) <= 3
            a, slope, fixed = vcat(zeros(3 - length(used)), used)
            length(given) == 3 || _hold!(rest, "op.cost.coefficients", given, [a, slope, fixed])
            curve = PSY.QuadraticCurve(a, slope, 0.0)
        else
            low, high = _num(op["p_min_mw"]), _num(op["p_max_mw"])
            if low === nothing || high === nothing || low >= high
                _say!(b.said, unit["key"], "the cost is of a higher degree than two, which PowerSystems " *
                      "does not have, and without two active power limits it cannot be cut into " *
                      "straight pieces: the unit is without a cost")
                curve = PSY.QuadraticCurve(0.0, 0.0, 0.0)
                _hold!(rest, "op.cost", cost, _free(cost["startup_usd"], cost["shutdown_usd"]))
            else
                _say!(b.said, unit["key"], "the cost is of a higher degree than two, which PowerSystems " *
                      "does not have: it is $(COST_PIECES) straight pieces between the active power limits")
                points = [(p, _polynomial(given, p)) for p in range(low, high; length = COST_PIECES + 1)]
                curve = PSY.PiecewisePointCurve(points)
                _hold!(rest, "op.cost", cost, Record(
                    "kind" => "piecewise", "points" => [collect(p) for p in points],
                    "startup_usd" => cost["startup_usd"], "shutdown_usd" => cost["shutdown_usd"],
                ))
            end
        end
    end
    return PSY.ThermalGenerationCost(;
        variable = _natural(curve), fixed = fixed, start_up = started, shut_down = stopped,
    )
end

# The cost PowerSystems has for a unit without one.
_free(started, stopped) = Record(
    "kind" => "polynomial", "coefficients" => [0.0, 0.0, 0.0],
    "startup_usd" => started, "shutdown_usd" => stopped,
)

_natural(curve) = PSY.CostCurve(; value_curve = curve, power_units = PSY.UnitSystem.NATURAL_UNITS)

function _given_cost!(rest::_Rest, cost, field)
    cost[field] === nothing || return Float64(cost[field])
    return _hold!(rest, "op.cost.$(field)", nothing, 0.0)
end

# Two values of which PowerSystems takes both or none, as (first, second), or nothing.
# `stand_in` gives each from the other where one is missing.
function _both!(b::_Build, rest::_Rest, key, record, prefix, fields, stand_in, text)
    given = [_num(record[field]) for field in fields]
    all(isnothing, given) && return nothing
    return map(1:2) do n
        given[n] === nothing || return given[n]
        _say!(b.said, key, text)
        return _hold!(rest, prefix * fields[n], nothing, stand_in[n](given[3 - n]))
    end
end

const _NO_OPS = Record(
    name => nothing for name in (
        "p_min_mw", "p_max_mw", "ramp_up_mw_per_min", "ramp_down_mw_per_min", "min_up_h",
        "min_down_h", "cost", "initial_p_mw", "initial_status",
    )
)

function _add_generators!(b::_Build, document, buses, volts, balance, unsimulated)
    out = Dict{String, PSY.ThermalStandard}()
    for unit in document["generators"]
        rest = _Rest()
        key = unit["key"]
        bus = buses[Int(unit["bus"])]
        name = _name!(b, :generator, "generator-$(unit["bus"])-$(unit["id"])")
        available = _available!(rest, unit, bus)
        base = _given!(b, rest, unit, "mbase_mva", b.base, nothing)
        meets_balance = key in balance
        p = _given!(b, rest, unit, "p_mw", 0.0,
            meets_balance ? nothing : "the active power is not given and is taken as 0")
        q = _given!(b, rest, unit, "q_mvar", 0.0, nothing)
        op = _or(unit["op"], _NO_OPS)
        # Told apart from a unit whose operations data are all null.
        unit["op"] !== nothing && all(isnothing, values(op)) && (rest.left["op"] = Record())

        limit = "the unit has no active power limit on at least one side, which PowerSystems has to " *
                "have: it is $(NO_LIMIT_MW) MW there, as a PSS/E file has it"
        low = op["p_min_mw"] === nothing ? _hold!(rest, "op.p_min_mw", nothing, -NO_LIMIT_MW) : Float64(op["p_min_mw"])
        high = op["p_max_mw"] === nothing ? _hold!(rest, "op.p_max_mw", nothing, NO_LIMIT_MW) : Float64(op["p_max_mw"])
        (op["p_min_mw"] === nothing || op["p_max_mw"] === nothing) && _say!(b.said, key, limit)
        reactive = _both!(b, rest, key, unit, "", ("q_min_mvar", "q_max_mvar"),
            (_ -> -NO_LIMIT_MW, _ -> NO_LIMIT_MW),
            "one reactive power limit is given. PowerSystems takes both or none, so the other is " *
            "$(NO_LIMIT_MW) MVAr")
        ramps = _both!(b, rest, key, op, "op.", ("ramp_up_mw_per_min", "ramp_down_mw_per_min"), (identity, identity),
            "one ramp rate is given. PowerSystems takes both or none, so it is used both ways")
        times = _both!(b, rest, key, op, "op.", ("min_up_h", "min_down_h"), (_ -> 0.0, _ -> 0.0),
            "one of the minimum times on and off is given. PowerSystems takes both or none, so the " *
            "other is 0")

        status = unit["in_service"]
        if op["initial_status"] === nothing
            _hold!(rest, "op.initial_status", nothing, status ? "on" : "off")
        else
            status = op["initial_status"] == "on"
        end
        before = _num(op["initial_p_mw"])
        if before !== nothing
            rest.left["op.initial_p_mw"] = before
            _same(before, p) || _say!(b.said, key, "the output before the first period differs from the " *
                "scheduled one. PowerSystems has one field for both, which holds the scheduled one")
        end
        held_at = PSY.get_bustype(bus) in (PSY.ACBusTypes.PV, PSY.ACBusTypes.REF)
        v_set = _num(unit["v_set_pu"])
        gives_q = held_at && !haskey(volts, key)
        # In a session TENSA shares the power of the bus itself.
        gives_q && available && unsimulated == "keep" && _say!(b.said, key,
            "the unit gives its stated reactive power on a bus whose voltage another unit holds. " *
            "PowerSystems has no field for that, so its own power flow shares what the bus gives " *
            "among all the units on it")
        if v_set === nothing
            held_at && !gives_q && _hold!(rest, "v_set_pu", nothing, PSY.get_magnitude(bus))
        elseif !held_at
            rest.left["v_set_pu"] = v_set
        elseif !_same(v_set, PSY.get_magnitude(bus))
            _hold!(rest, "v_set_pu", v_set, PSY.get_magnitude(bus))
        end
        angle = _num(unit["angle_set_deg"])
        if available && angle !== nothing && PSY.get_bustype(bus) == PSY.ACBusTypes.REF &&
           !isapprox(angle, rad2deg(PSY.get_angle(bus)); atol = 1e-9)
            _say!(b.said, key, "the angle it is to hold differs from that of another unit of the " *
                  "reference bus, which is held at the first one given")
        end
        _keep_others!(b, rest, unit, _GENERATOR_FIELDS)
        other = unit["regulated_bus"]
        if other !== nothing
            rest.left["regulated_bus"] = other
            Int(other) == Int(unit["bus"]) || _say!(b.said, key,
                "the unit holds the voltage of another bus. PowerSystems has no such control, so it " *
                "holds the setpoint at its own bus")
        end
        rating = hypot(max(abs(low), abs(high)), reactive === nothing ? 0.0 : maximum(abs, reactive))
        rating > 0.0 || (rating = max(hypot(p, q), base))
        made = PSY.ThermalStandard(;
            name = name,
            available = available,
            status = status,
            bus = bus,
            active_power = p / base,
            reactive_power = q / base,
            rating = rating / base,
            active_power_limits = (min = low / base, max = high / base),
            reactive_power_limits = reactive === nothing ? nothing :
                                    (min = reactive[1] / base, max = reactive[2] / base),
            ramp_limits = ramps === nothing ? nothing : (up = ramps[1] / base, down = ramps[2] / base),
            operation_cost = _cost!(b, rest, unit, op),
            base_power = base,
            time_limits = times === nothing ? nothing : (up = times[1], down = times[2]),
            prime_mover_type = PSY.PrimeMovers.OT,
            fuel = PSY.ThermalFuels.OTHER,
            ext = _ext(rest; key = key, id = unit["id"], name = _name_rest(unit, name), rating = rating / base,
                gives_q = gives_q ? true : nothing,
                meets_balance = meets_balance ? true : nothing),
        )
        _add_own!(b, key, made)
        PSY.add_component!(b.sys, made)
        out[key] = made
        model = PSY.get_bustype(bus) == PSY.ACBusTypes.REF ? "Slack" : "PV"
        _named!(b, key, "generator", model, name)
    end
    return out
end

# What a file of PowerSystems said of each element beyond the document, by key (read.py).
function _own_fields(document)
    own = get(document["ext"], "sienna", nothing)
    elements = own isa AbstractDict ? get(own, "elements", nothing) : nothing
    return elements isa AbstractDict ? elements : Record()
end

# Put back what the file had of an element, where the type it is now has the field.
function _add_own!(b::_Build, key, made)
    own = get(b.own, key, nothing)
    own isa AbstractDict || return nothing
    type = string(nameof(typeof(made)))
    was = get(own, "type", type)
    was == type || _say!(b.said, key, "a $(was) in the file it was read from is a $(type) in the System")
    for (name, value) in own
        name in ("type", "services", "dynamics", "operation_cost", "ext") && continue
        field = Symbol(name)
        held = hasfield(typeof(made), field) ? _as_held(getfield(made, field), value) : nothing
        if held === nothing
            was == type && _say!(b.said, key, "$(name) of the file it was read from is not in the System")
        else
            setfield!(made, field, convert(fieldtype(typeof(made), field), held))
        end
    end
    return nothing
end

# A value of a file in the form the field has now, or nothing where it is of another form.
function _as_held(now, value)
    if now isa Enum
        found = [item for item in instances(typeof(now)) if string(item) == value]
        return isempty(found) ? nothing : found[1]
    end
    if now isa NamedTuple
        value isa AbstractDict && Set(Symbol.(keys(value))) == Set(keys(now)) || return nothing
        return NamedTuple{keys(now)}(Tuple(Float64(value[string(k)]) for k in keys(now)))
    end
    now isa Bool && return value isa Bool ? value : nothing
    now isa Integer && return value isa Integer && !(value isa Bool) ? value : nothing
    now isa AbstractFloat && return value isa Real && !(value isa Bool) ? Float64(value) : nothing
    now isa AbstractString && return value isa AbstractString ? value : nothing
    return nothing
end

# ---------------------------------------------------------------------------
# Dynamic models
# ---------------------------------------------------------------------------

# Groups of kinds that measure, count or schedule. A System without them behaves the same.
const _BYSTANDERS = Set([
    "Calculation", "Collection", "DataSeries", "FreqMeasurement", "Information", "OutputSelect",
    "PhasorMeasurement", "PLL", "TimedEvent",
])

# Leave a device out, and list it as one Sienna cannot simulate where the case needs it.
function _drop!(b::_Build, device, reason, bus = nothing, id = nothing)
    b.left_out[device["key"]] = reason
    get(b.catalogue[device["kind"]], "group", nothing) in _BYSTANDERS && return nothing
    push!(b.unsupported, Record(
        "key" => device["key"], "bus" => something(bus, 0), "model" => device["kind"],
        "id" => something(id, ""), "handling" => "dropped", "reason" => reason,
    ))
    return nothing
end

# Why a dynamic model cannot be in the System, for the user.
struct _LeftOut <: Exception
    reason::String
end

_group(b::_Build, kind) = get(get(b.catalogue, kind, Record()), "group", nothing)

# The kind a device is written as, whose map is used, and what is different about it.
function _written_as(b::_Build, kind)
    entry = get(get(b.catalogue, kind, Record()), "sienna", nothing)
    entry === nothing && return kind, nothing, nothing
    haskey(entry, "as") || return kind, entry, nothing
    return entry["as"], b.catalogue[entry["as"]]["sienna"], entry["differs"]
end

# The key of the unit a device is on, along what it is connected to.
function _unit_of(b::_Build, device, devices, units, numbers, seen = Set{String}())
    device["key"] in seen && return nothing
    push!(seen, device["key"])
    params = b.catalogue[device["kind"]]["params"]
    # The required references first: a remote unit or bus is also one.
    names = sort([n for n in keys(device["refs"]) if haskey(params, n)];
                 by = n -> (get(params[n], "required", false) !== true, n))
    for name in names
        other = device["refs"][name]
        other isa AbstractString || continue
        haskey(units, other) && return String(other)
        if haskey(devices, other)
            found = _unit_of(b, devices[other], devices, units, numbers, seen)
            found === nothing || return found
        end
    end
    # One that is on a bus and names no unit is on the unit of its id there.
    bus = get(numbers, get(device["refs"], "bus", nothing), nothing)
    here = [k for (k, u) in units if u["bus"] == bus]
    id = get(device["params"], "id", nothing)
    for key in sort(here)
        (startswith(device["key"], key * "/") || units[key]["id"] == string(id)) && return key
    end
    return length(here) == 1 && id === nothing ? here[1] : nothing
end

# The rating in MVA and the voltage in kV a param can be per unit of, by whose they are.
# `mbase` and `bus_vn` are the unit's, which PowerSystems holds everything on.
struct _Bases
    machine::Tuple{Float64, Float64}
    turbine::Tuple{Float64, Float64}
    device::Tuple{Float64, Float64}
    system::Tuple{Float64, Float64}
    mbase::Float64
    bus_vn::Float64
end

# What a quantity on a base (s, v) is multiplied by to be on that of the unit, with
# s = S / mbase and v = V / bus voltage.
const _QUANTITIES = Dict(
    "power" => (s, v) -> s,
    "impedance" => (s, v) -> v^2 / s,
    "admittance" => (s, v) -> s / v^2,
    "current" => (s, v) -> s / v,
    "voltage" => (s, v) -> v,
)

"""
    base_rule(per_unit_of) -> (whose, quantity, inverse) or nothing

The rule for a base of the catalogue ("machine power", "1 / turbine power"), or nothing where the
builder has none. A kind of PowerSystems with a param on such a base cannot be built.
"""
function base_rule(per_unit_of::AbstractString)
    inverse = startswith(per_unit_of, "1 / ")
    words = split(chopprefix(per_unit_of, "1 / "), " "; limit = 2)
    length(words) == 2 || return nothing
    whose, quantity = words
    whose in ("machine", "turbine", "device", "system") && haskey(_QUANTITIES, quantity) || return nothing
    return Symbol(whose), String(quantity), inverse
end

# What multiplies a param to put it on the unit's `mbase_mva` and the voltage of its bus.
function _factor(per_unit_of, bases::_Bases)
    per_unit_of === nothing && return 1.0
    rule = base_rule(per_unit_of)
    rule === nothing && throw(_LeftOut("its parameters are per unit of the $(per_unit_of), which the " *
                                       "builder cannot put on the base of the unit"))
    whose, quantity, inverse = rule
    own_s, own_v = getfield(bases, whose)
    factor = _QUANTITIES[quantity](own_s / bases.mbase, own_v / bases.bus_vn)
    return inverse ? 1.0 / factor : factor
end

struct _Device
    record::Record
    kind::String
    map::Record
    params::Record           # the catalogue's, of the kind it is written as
    rest::_Rest
    used::Set{String}
    base::_Bases
    off::Set{String}
end

# `rated` is the device of the unit whose rating the "machine" bases are: its machine or converter.
function _device(b::_Build, record, unit, rated, bus)
    kind, map, differs = _written_as(b, record["kind"])
    map === nothing && throw(_LeftOut("PowerSystems has no model $(record["kind"])"))
    differs === nothing || _say!(b.models, record["key"], "$(record["kind"]) is a $(kind) in PowerSystems. $(differs)")
    params = b.catalogue[kind]["params"]
    given = record["params"]
    layout = get(b.catalogue[kind], "psse", nothing)
    values = record["values"]
    if values !== nothing && layout !== nothing
        # A record that was read before its constants had names.
        _say!(b.models, record["key"], "its constants are given by position and were read by the names the record has them under")
        length(values) == length(layout) || throw(_LeftOut("it has $(length(values)) constants and $(kind) has $(length(layout))"))
        given = merge(given, Record(name => value for (name, value) in zip(layout, values) if name isa AbstractString))
    end
    record = merge(record, Record("params" => given))
    # A rating of 0 is one that is not given.
    function at(from, name, other)
        value = from === nothing ? nothing : get(from["params"], name, nothing)
        return value isa Real && value > 0 ? Float64(value) : other
    end
    mbase, held_vn = _or(_num(unit["mbase_mva"]), b.base), PSY.get_base_voltage(bus)
    bus_vn = held_vn === nothing || held_vn <= 0.0 ? 1.0 : Float64(held_vn)
    # Without a voltage of the bus to set them against, rated voltages change nothing.
    volts(from, other) = bus_vn == held_vn ? at(from, "Vn", other) : 1.0
    sn, vn = at(rated, "Sn", mbase), volts(rated, bus_vn)
    bases = _Bases((sn, vn), (at(record, "Tn", sn), vn), (at(record, "Sn", sn), volts(record, vn)),
        (b.base, bus_vn), mbase, bus_vn)
    off = Set{String}()
    if haskey(map, "off")
        names, values = map["off"]["params"], map["off"]["values"]
        all(_same(_num(get(given, n, params[n]["default"])), Float64(v)) for (n, v) in zip(names, values)) &&
            union!(off, names)
    end
    return _Device(record, kind, map, params, _Rest(), Set{String}(), bases, off)
end

# A param as a number on the base of the unit, and what a reader of the System finds for it.
function _param!(b::_Build, d::_Device, unit, spec)
    name = spec isa AbstractString ? spec : get(spec, "param", nothing)
    own_unit = spec isa AbstractString ? nothing : get(spec, "unit", nothing)
    times = spec isa AbstractString ? 1.0 : Float64(get(spec, "times", 1.0))
    if name === nothing
        value = _num(unit[own_unit])
        value === nothing || return value
        _say!(b.models, unit["key"], "the source impedance is not given; the resistance of its $(d.kind) is taken as 0")
        return 0.0
    end
    push!(d.used, name)
    entry = d.params[name]
    given = get(d.record["params"], name, nothing)
    value = given
    if value === nothing && own_unit !== nothing && unit[own_unit] !== nothing
        # Already on the base of the unit.
        value = Float64(unit[own_unit])
        _hold!(d.rest, name, nothing, value)
        return value * times
    end
    if value === nothing
        value = entry["default"]
        value isa AbstractString && (value = tryparse(Float64, value))
        value === nothing && throw(_LeftOut("$(name) of $(d.kind) is not given and has no usual value"))
        own_unit === nothing && _say!(b.models, d.record["key"],
            "$(name) of $(d.kind) is not given and is taken at its usual value, $(value)")
    end
    value isa Real || throw(_LeftOut("$(name) of $(d.kind) is $(repr(value)), which is not a number"))
    number = Float64(value) * _factor(get(entry, "per_unit_of", nothing), d.base)
    name in d.off && (number = 0.0)
    least = spec isa AbstractString ? nothing : get(spec, "least", nothing)
    least !== nothing && number < least && (number = Float64(least))
    (given isa Real && _same(Float64(given), number)) || _hold!(d.rest, name, given, number)
    return number * times
end

# The number of a remote bus or of an end of a branch, or a circuit id; 0 for none.
function _place(d::_Device, spec, document_buses, branches)
    if haskey(spec, "bus")
        push!(d.used, spec["bus"])
        return get(document_buses, get(d.record["refs"], spec["bus"], nothing), 0)
    end
    push!(d.used, spec["branch"])
    ends = get(branches, get(d.record["refs"], spec["branch"], nothing), nothing)
    spec["end"] == "circuit" && return ends === nothing ? "0" : ends[3]
    return ends === nothing ? 0 : ends[spec["end"] == "from" ? 1 : 2]
end

# A value as the field of a PowerSystems type takes it: a pair of limits, a tuple, a list of
# points, a whole number or a text.
function _as_field(type, field::Symbol, value)
    want = hasfield(type, field) ? fieldtype(type, field) : Any
    if value isa Vector
        want <: NamedTuple && return want(Tuple(value))
        want <: AbstractVector && return [Tuple(value)]
        return Tuple(value)
    end
    want <: AbstractString && return string(value)
    if want <: Integer
        isinteger(value) || throw(_LeftOut("$(field) of $(nameof(type)) is $(value), which has to be a whole number"))
        return Int(value)
    end
    return value isa Integer ? Float64(value) : value
end

# The parts of a unit from its models: part name => (type, fields). Two models can make one part.
function _parts!(b::_Build, d::_Device, unit, document_buses, branches, parts)
    for (part, held) in d.map
        part in ("off", "same") && continue
        type = getfield(PSY, Symbol(held["type"]))
        fields = get!(parts, part, (type, Dict{Symbol, Any}()))[2]
        for (field, spec) in held["fields"]
            value = if spec isa AbstractVector
                Any[_param!(b, d, unit, item) for item in spec]
            elseif spec isa AbstractDict && haskey(spec, "value")
                Float64(spec["value"])
            elseif spec isa AbstractDict && (haskey(spec, "bus") || haskey(spec, "branch"))
                _place(d, spec, document_buses, branches)
            else
                _param!(b, d, unit, spec)
            end
            fields[Symbol(field)] = _as_field(type, Symbol(field), value)
        end
    end
    return parts
end

# The kinds that make a part, or a field of it, for a text that says what is missing.
function _makers(b::_Build, part, field = nothing)
    found = String[]
    for (kind, entry) in b.catalogue
        held = get(get(entry, "sienna", Record()), part, nothing)
        held isa AbstractDict && (field === nothing || haskey(held["fields"], String(field))) && push!(found, kind)
    end
    return join(sort(found), " or ")
end

function _make(b::_Build, parts, part)
    type, fields = parts[part]
    try
        return type(; fields...)
    catch err
        err isa UndefKeywordError || rethrow()
        throw(_LeftOut("PowerSystems needs also a $(_makers(b, part, err.var)) on the unit for its $(nameof(type))"))
    end
end

function _injector(b::_Build, name, parts, ext)
    if haskey(parts, "dynamic_injection")
        length(parts) == 1 || throw(_LeftOut("a unit has one dynamic model of this kind and no other in PowerSystems"))
        type, fields = parts["dynamic_injection"]
        return type(; name = name, ext = ext, fields...)
    end
    if any(part -> haskey(parts, part), INVERTER_PARTS)
        any(part -> haskey(parts, part), MACHINE_PARTS) && throw(_LeftOut("the unit has a machine and a converter"))
        for part in INVERTER_PARTS
            haskey(parts, part) || throw(_LeftOut("an inverter of PowerSystems has also a $(_makers(b, part))"))
        end
        made = Dict(part => _make(b, parts, part) for part in INVERTER_PARTS)
        # The rest of an inverter as PowerSystems' own reader has it for these controls.
        return PSY.DynamicInverter(;
            name = name,
            ω_ref = 1.0,
            converter = made["converter"],
            outer_control = PSY.OuterControl(made["active_power_control"], made["reactive_power_control"]),
            inner_control = made["inner_control"],
            dc_source = PSY.FixedDCSource(; voltage = 750.0),
            freq_estimator = PSY.FixedFrequency(),
            filter = PSY.RLFilter(; rf = 0.0, lf = 0.0),
            ext = ext,
        )
    end
    haskey(parts, "machine") || throw(_LeftOut("the unit has no machine for it to act on"))
    return PSY.DynamicGenerator(;
        name = name,
        ω_ref = 1.0,
        machine = _make(b, parts, "machine"),
        shaft = _make(b, parts, "shaft"),
        avr = haskey(parts, "avr") ? _make(b, parts, "avr") : PSY.AVRFixed(; Vf = 1.0),
        prime_mover = haskey(parts, "prime_mover") ? _make(b, parts, "prime_mover") :
                      PSY.TGFixed(; efficiency = 1.0),
        pss = haskey(parts, "pss") ? _make(b, parts, "pss") : PSY.PSSFixed(; V_pss = 0.0),
        ext = ext,
    )
end

# What of a device is not in the System: its own record, less what a reader finds there.
function _finish!(b::_Build, d::_Device, available)
    record = d.record
    for (name, value) in record["params"]
        name in d.used && continue
        # One of two that PowerSystems has one value for.
        twin = get(get(d.map, "same", Record()), name, nothing)
        if twin !== nothing
            other = get(record["params"], twin, nothing)
            _same(_num(value), _num(other)) && continue
            d.rest.left[name] = value
            _say!(b.models, record["key"], "PowerSystems has one value for $(twin) and $(name) of " *
                  "$(record["kind"]), which is that of $(twin)")
            continue
        end
        # The base of a machine is the unit's, and the frequency the system's.
        if name == "Sn"
            _same(_num(value), d.base.mbase) || _hold!(d.rest, name, value, d.base.mbase)
            continue
        end
        d.rest.left[name] = value
        entry = get(d.params, name, nothing)
        usual = entry === nothing ? nothing : entry["default"]
        (name in ("Vn", "Tn", "fn", "id") || usual == value || (value isa Real && _same(_num(usual isa Real ? usual : nothing), _num(value)))) ||
            _say!(b.models, record["key"], "PowerSystems has nothing for $(name) of $(record["kind"])")
    end
    for (ref, _) in record["refs"]
        ref in d.used || get(get(d.params, ref, Record()), "required", false) === true ||
            _say!(b.models, record["key"], "PowerSystems has nothing for $(ref) of $(record["kind"])")
    end
    for (name, twin) in get(d.map, "same", Record())
        haskey(record["params"], name) && continue
        value = haskey(d.rest.held, twin) ? d.rest.held[twin][2] : get(record["params"], twin, nothing)
        value === nothing || _hold!(d.rest, name, nothing, value)
    end
    haskey(d.params, "Sn") && !haskey(record["params"], "Sn") && _hold!(d.rest, "Sn", nothing, d.base.mbase)
    refs = Record(n => v for (n, v) in record["refs"] if !(n in d.used))
    held = _ext(d.rest; key = record["key"], kind = record["kind"], refs = refs, name = record["name"],
        in_service = record["in_service"] == available ? nothing : record["in_service"])
    # What each value was multiplied by, for a reader that finds another one in the System.
    factors = Record(name => _factor(d.params[name]["per_unit_of"], d.base) for name in d.used
                     if get(get(d.params, name, Record()), "per_unit_of", nothing) !== nothing)
    filter!(pair -> pair[2] != 1.0, factors)
    isempty(factors) || (held["tensa"]["bases"] = Record("mbase_mva" => d.base.mbase, "factors" => factors))
    return held["tensa"]
end

function _add_dynamics!(b::_Build, document, statics, unsimulated::Symbol)
    devices = Dict{String, Record}(d["key"] => d for d in document["devices"])
    units = Dict{String, Record}(u["key"] => u for u in document["generators"])
    numbers = Dict{Any, Int}(bus["key"] => Int(bus["number"]) for bus in document["buses"])
    branches = Dict{Any, Tuple{Int, Int, String}}(
        br["key"] => (Int(br["from"]), Int(br["to"]), String(br["ckt"]))
        for br in Iterators.flatten((document["lines"], document["transformers"]))
    )
    on_unit = Dict{String, Vector{Record}}()
    for device in document["devices"]
        kind = device["kind"]
        haskey(b.catalogue, kind) || throw(ArgumentError("$(device["key"]) is of a kind TENSA does not have, $(kind)"))
        haskey(b.rules["switched"], device["key"]) && continue
        unit = _unit_of(b, device, devices, units, numbers)
        if _written_as(b, kind)[2] === nothing
            at = unit === nothing ? get(numbers, get(device["refs"], "bus", nothing), nothing) : units[unit]["bus"]
            _drop!(b, device, "PowerSystems has no model $(kind)", at, unit === nothing ? nothing : units[unit]["id"])
            continue
        end
        if unit === nothing
            _drop!(b, device, "it is on no generator of the case")
            continue
        end
        push!(get!(on_unit, unit, Record[]), device)
    end
    for key in (u["key"] for u in document["generators"] if haskey(on_unit, u["key"]))
        _add_unit_dynamics!(b, units[key], statics[key], on_unit[key], numbers, branches, unsimulated)
    end
    for record in document["dynamics"]
        haskey(devices, record["key"]) && continue
        b.left_out[record["key"]] = "the document lists $(record["model"]) by its name, without its parameters"
    end
    return nothing
end

function _add_unit_dynamics!(b::_Build, unit, static, devices, numbers, branches, unsimulated)
    bus = PSY.get_bus(static)
    key = unit["key"]
    number, id = Int(unit["bus"]), TS._generator_id(PSY.get_name(static), Int(unit["bus"]))
    drop!(device, reason) = _drop!(b, device, reason, number, id)
    kept = Record[]
    for device in devices
        kind = _written_as(b, device["kind"])[1]
        if unit["in_service"] && !device["in_service"]
            drop!(device, "it is out of service on a unit in service, which PowerSystems cannot say")
        elseif kind in TS.UNSIMULATED && unsimulated == :leave_out
            drop!(device, "PowerSimulationsDynamics has no equations for $(kind)")
        else
            push!(kept, device)
        end
    end
    # A device whose exciter or converter is left out goes with it.
    again = true
    while again
        gone = [d for d in kept if any(v isa AbstractString && haskey(b.left_out, v) for v in values(d["refs"]))]
        for device in gone
            other = first(v for v in values(device["refs"]) if v isa AbstractString && haskey(b.left_out, v))
            drop!(device, "it acts on $(other), which is left out")
        end
        filter!(d -> !haskey(b.left_out, d["key"]), kept)
        again = !isempty(gone)
    end
    machine = nothing
    for device in kept
        _group(b, device["kind"]) == "SynGen" || continue
        machine === nothing ? (machine = device) : drop!(device, "the unit has another machine, and PowerSystems has one for a unit")
    end
    filter!(d -> !haskey(b.left_out, d["key"]), kept)
    isempty(kept) && return nothing
    converters = [d for d in kept if _group(b, d["kind"]) == "RenGen"]
    rated = machine !== nothing ? machine : isempty(converters) ? nothing : converters[1]

    parts = Dict{String, Tuple{Any, Dict{Symbol, Any}}}()
    made = _Device[]
    filled = Dict{String, String}()
    for device in kept
        try
            d = _device(b, device, unit, rated, bus)
            for part in keys(d.map)
                part in ("off", "same") && continue
                again = get(filled, part, nothing)
                again === nothing || again == "" || !_overlaps(b, again, d.kind, part) ||
                    throw(_LeftOut("the unit has another model there, and PowerSystems has one"))
            end
            own = Dict{String, Tuple{Any, Dict{Symbol, Any}}}()
            _parts!(b, d, unit, numbers, branches, own)
            for (part, (type, fields)) in own
                merge!(get!(parts, part, (type, Dict{Symbol, Any}()))[2], fields)
                filled[part] = d.kind
            end
            push!(made, d)
        catch err
            err isa _LeftOut || rethrow()
            drop!(device, err.reason)
            device === machine && (machine = nothing)
        end
    end
    isempty(made) && return nothing
    available = PSY.get_available(static)
    if _is_a_source(parts)
        _say!(b.models, key, "a classical machine without inertia is a voltage source behind its " *
              "impedance: it is one in the dynamic studies")
        rest = [_finish!(b, d, available) for d in made]
        tensa = PSY.get_ext(static)["tensa"]
        fields = parts["machine"][2]
        tensa["source"] = Record(
            "r" => fields[:R], "x" => fields[:Xd_p], "d" => parts["shaft"][2][:D], "devices" => rest,
        )
        _add_dynamic_names!(b, unit, static, made, number, id)
        return nothing
    end
    try
        ext = Dict{String, Any}("tensa" => Record("devices" => [_finish!(b, d, available) for d in made]))
        injector = _injector(b, PSY.get_name(static), parts, ext)
        PSY.add_component!(b.sys, injector, static)
    catch err
        err isa _LeftOut || rethrow()
        foreach(d -> drop!(d.record, err.reason), made)
        return nothing
    end
    _add_dynamic_names!(b, unit, static, made, number, id)
    return nothing
end

function _add_dynamic_names!(b::_Build, unit, static, made, number, id)
    for d in made
        push!(b.dynamics, Record("bus" => number, "model" => d.kind, "id" => id))
        _named!(b, d.record["key"], "dynamic", d.kind, "$(PSY.get_name(static))/$(d.kind)")
    end
    return nothing
end

# Whether two kinds give the same field of a part.
function _overlaps(b::_Build, one, other, part)
    a, c = b.catalogue[one]["sienna"][part]["fields"], b.catalogue[other]["sienna"][part]["fields"]
    return !isempty(intersect(keys(a), keys(c)))
end

_is_a_source(parts) = haskey(parts, "machine") && parts["machine"][1] === PSY.BaseMachine &&
                      haskey(parts, "shaft") && parts["shaft"][2][:H] == 0.0

# ---------------------------------------------------------------------------
# Load profiles
# ---------------------------------------------------------------------------

function _add_series!(b::_Build, document, loads)
    series = document["series"]
    series === nothing && return nothing
    own = Set(p["applies_to"] for p in series["load"])
    start = DateTime(first(split(_or(series["start"], NO_START), r"[zZ+]")))
    for profile in series["load"]
        keys_of = profile["applies_to"] == "*" ? [k for k in keys(loads) if !(k in own)] : [profile["applies_to"]]
        factors = Float64.(profile["factors"])
        step = Millisecond(round(Int, 1000 * Float64(profile["resolution_s"])))
        # The step is read off two stamps, so a profile of one is given a second like it.
        length(factors) == 1 && push!(factors, factors[1])
        stamps = start .+ step .* (0:(length(factors) - 1))
        for key in sort(collect(keys_of))
            PSY.add_time_series!(b.sys, loads[key], PSY.SingleTimeSeries(;
                name = "max_active_power",
                data = PSY.TimeSeries.TimeArray(stamps, factors),
                scaling_factor_multiplier = PSY.get_max_active_power,
            ))
        end
    end
    return nothing
end

# ---------------------------------------------------------------------------
# The System
# ---------------------------------------------------------------------------

# What a file of PowerSystems had that no record of the document is, which stays in the document.
function _say_components!(b::_Build, document)
    own = get(document["ext"], "sienna", nothing)
    others = own isa AbstractDict ? get(own, "components", nothing) : nothing
    others isa AbstractVector || return nothing
    for item in others
        _say!(b.said, string(get(item, "name", "")), "a $(get(item, "type", "component")) of the file the " *
              "case was read from is not in the System")
    end
    return nothing
end

# The document as it stands less what the components hold, for the reader.
function _keep_document!(b::_Build, document, left_out)
    kept = Record(
        name => document[name] for name in ("name", "source", "notes", "events", "ext", "dynamics")
        if !(document[name] === nothing || isempty(document[name]))
    )
    document["base_mva"] === nothing && (kept["base_mva"] = nothing)
    document["freq_hz"] === nothing && (kept["freq_hz"] = nothing)
    devices = [d for d in document["devices"] if haskey(left_out, d["key"]) || haskey(b.rules["switched"], d["key"])]
    isempty(devices) || (kept["devices"] = devices)
    # The order of the elements, which a file of PowerSystems does not keep.
    for name in ("buses", "lines", "transformers", "generators", "loads", "shunts", "devices")
        kept["order_of_$(name)"] = [item["key"] for item in document[name]]
    end
    series = document["series"]
    series === nothing || (kept["series"] = series)
    PSY.get_ext(b.sys)["tensa"] = kept
    return nothing
end

"""
    build_case(json, rules; scratch, unsimulated = "leave_out") -> (Session, String)

Make a `PowerSystems.System` of a case document and answer it as a session of TensaSienna.jl,
with a JSON text that says how it went: `names` (the key of every element with the bucket, the
model and the idx the worker knows it by), `notes` (what of the network was changed or assumed or
has no place, one sentence for each kind), `dynamics_notes` (the same for the dynamic models, with
those that are left out), `left_out` (the key of every element that is not in the System, and why)
and `unsupported` (the dynamic models Sienna cannot simulate).

`rules` is what the rules every engine shares say of the document, as JSON (`rules_json` of
case_builder.py): `volts`, the voltage of each unit that holds one, by key, `balance`, the keys of
those that meet the balance of a reference bus, and `notes`, what a
person is told of it, and `earth`, the conductance and the susceptance each branch has to earth at
its two ends, behind its ratio and per unit of the system base, `switched`, the fixed part of each
switched shunt, and `network_groups`, the groups of the devices that act on the network. A unit on a held bus that has no
voltage gives the reactive power it is set to.

`unsimulated` is `"leave_out"` for a session, where a model PowerSimulationsDynamics has no
equations for would stop every study, and `"keep"` for a file, which PowerSystems can hold it in.
"""
function build_case(
    json::AbstractString,
    rules::AbstractString;
    scratch::AbstractString = mktempdir(),
    unsimulated = "leave_out",
)
    document = JSON3.read(json, Record)
    held = JSON3.read(rules, Record)
    volts = Dict{String, Float64}(held["volts"])
    balance = Set{String}(held["balance"])
    catalogue = JSON3.read(read(CATALOGUE, String), Record)["kinds"]
    base = _num(document["base_mva"])
    base !== nothing && base > 0.0 || throw(ArgumentError(
        "the case has no system MVA base, so its per-unit values cannot be read",
    ))
    said = _Said()
    frequency = _num(document["freq_hz"])
    frequency === nothing && _say!(said, "the case", "the frequency is not given and is taken as 60 Hz")
    logger = TS._NoteLogger()
    session, build = Logging.with_logger(logger) do
        # Every study works on a copy, and a copy of series kept in a file leaves another file.
        sys = PSY.System(base; frequency = something(frequency, 60.0), runchecks = false,
            time_series_in_memory = true)
        PSY.set_name!(sys, String(document["name"]))
        b = _Build(sys, base, catalogue, said, _Said(), Dict{String, String}(), Record[],
            Dict{Symbol, Set{String}}(), Record[], Record[], _own_fields(document), held)
        buses = _add_buses!(b, document, volts)
        arcs = Dict{Tuple{Int, Int}, PSY.Arc}()
        _add_lines!(b, document, buses, arcs)
        _add_transformers!(b, document, buses, arcs)
        loads = _add_loads!(b, document, buses)
        _add_shunts!(b, document, buses)
        statics = _add_generators!(b, document, buses, volts, balance, unsimulated)
        _add_dynamics!(b, document, statics, Symbol(unsimulated))
        _add_series!(b, document, loads)
        _say_components!(b, document)
        _keep_document!(b, document, b.left_out)
        sourceless = TS._retype_sourceless_pv!(sys)
        for n in sourceless
            key = first(bus["key"] for bus in document["buses"] if bus["number"] == n)
            tensa = PSY.get_ext(PSY.get_bus(sys, n))["tensa"]
            get!(tensa, "held", Record())["type"] = Any["pv", "pq"]
            _say!(said, key, "no generator in service holds the voltage of the bus, so it is a PQ bus")
        end
        made = TS.Session(sys, String(scratch); unsupported = b.unsupported, models = b.dynamics, sourceless,
            other_references = Vector{Int}(held["other_references"]))
        return made, b
    end
    for (level, text) in logger.records
        _say!(said, "PowerSystems", TS._scrub(text, (joinpath(scratch, "x"),)))
    end
    # What is on no unit and no load (a meter, an area) is part of no study: the log names it.
    needed = Set(row["key"] for row in build.unsupported)
    of_network = Set(
        d["key"] for d in document["devices"] if _group(build, d["kind"]) in held["network_groups"]
    )
    gone, aside = _Said(), _Said()
    for (key, reason) in sort!(collect(build.left_out))
        _say!(key in of_network ? said : key in needed ? gone : aside, key, "left out, because $(reason)")
    end
    notes = String[held["notes"]; _in_words(said)]
    models = _in_words(build.models)
    foreach(text -> TS._note!(session.notes, text; level = "info"), [notes; models])
    foreach(text -> TS._note!(session.notes, text), [_in_words(gone); _in_words(aside)])
    return session, TS._to_json((
        names = build.names, notes = notes, dynamics_notes = [models; _in_words(gone)],
        left_out = build.left_out, unsupported = build.unsupported,
    ))
end

"""
    export_case(json, rules, path; scratch) -> String

Write a case document as a file of PowerSystems (`to_json`), with its time series beside it.
Everything PowerSystems has a type for goes in, whether a simulation has equations for it or not.
"""
function export_case(
    json::AbstractString,
    rules::AbstractString,
    path::AbstractString;
    scratch::AbstractString = mktempdir(),
)
    session, answer = build_case(json, rules; scratch = scratch, unsimulated = "keep")
    Logging.with_logger(TS._NoteLogger()) do
        PSY.to_json(session.sys, path; force = true)
    end
    return answer
end

end # module TensaSiennaCase
