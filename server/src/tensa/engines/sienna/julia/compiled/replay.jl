# The calls of a session, made while a package of this folder is precompiled, so that Julia
# keeps the code of what they ran. The file TENSA_SIENNA_WORKLOAD names has them
# (`workload.py` writes it); without it nothing is run and the package holds the modules alone.
# Every package of this folder includes it.

module Replay

using JSON3
using PythonCall: PythonCall, Py, pybuiltins, pyconvert, pyeval, pyjl, pylist

# A value of a recorded call as Python hands it over: a number, a text, a list of numbers, a
# session that an earlier call built, or the function a run calls after every step.
function _value(x, sessions)
    x isa AbstractVector && return pylist(x)
    x isa AbstractDict || return Py(x)
    haskey(x, "session") && return sessions[x["session"]]
    haskey(x, "hook") && return pyeval("lambda t, values: True", Main)
    return Py(Dict{String, Any}(x))
end

# Make one call by way of Python, as a worker does, so that what PythonCall compiles for the
# function is kept as well.
function _call(from::Module, others, call, at, sessions, leaves_out)
    name = Symbol(call["module"])
    home = from
    for one in (from, others...)
        isdefined(one, name) && (home = one)
    end
    f = pybuiltins.getattr(pyjl(getfield(home, name)), call["function"])
    kwargs = [Symbol(k) => _value(v, sessions) for (k, v) in call["kwargs"]]
    answer = f((_value(x, sessions) for x in call["args"])...; kwargs...)
    if call["function"] == "build_case"
        sessions[at] = answer[0]
        # A model that is left out is one that is not compiled.
        gone = JSON3.read(pyconvert(String, pybuiltins.str(answer[1])))[:left_out]
        leaves_out || isempty(gone) || error("left out of the System: " * JSON3.write(gone))
    else
        # The dynamic studies answer a failure rather than throw it.
        told = pyconvert(String, pybuiltins.str(answer))
        (startswith(told, "{\"ok\":false") || occursin("\"initialized\":false", told)) &&
            error(first(told, 300))
    end
    return nothing
end

"""
    run(from, others)

Make the calls of every part that belongs to the package `from`, finding the modules they name
in `from` and in the packages `others`. The file TENSA_SIENNA_WORKLOAD_REPORT names gets a line
of JSON for each, with the seconds it took and its failure; the next part goes on after one.
"""
function run(from::Module, others)
    path = get(ENV, "TENSA_SIENNA_WORKLOAD", "")
    isfile(path) || return nothing
    for part in JSON3.read(read(path, String), Vector{Dict{String, Any}})
        part["package"] == String(nameof(from)) || continue
        sessions = Dict{Int, Py}()
        failure = nothing
        spent = @elapsed try
            for (at, call) in enumerate(part["calls"])
                _call(from, others, call, at, sessions, part["leaves_out"])
            end
        catch err
            err isa InterruptException && rethrow()
            failure = first(split(sprint(showerror, err), '\n'))
        end
        told = (part = part["name"], seconds = round(spent; digits = 1), failure = failure)
        open(get(ENV, "TENSA_SIENNA_WORKLOAD_REPORT", tempname()), "a") do io
            println(io, JSON3.write(told))
        end
    end
    return nothing
end

end # module Replay
