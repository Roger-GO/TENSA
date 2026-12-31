# cases.jl: opens case files for the tests of this folder the way a session does. TENSA reads the
# file (`case_document.py`, in one Python process that is asked for each case) and
# TensaSiennaCase builds the System of its document. The Python is the one of `TENSA_PYTHON`, or
# `python`, and has the tensa package. A test file includes this one after `TensaSienna.jl`.

using JSON3

include(joinpath(@__DIR__, "..", "..", "src", "tensa", "engines", "sienna", "julia", "TensaSiennaCase.jl"))

const _READER = Ref{Any}(nothing)
const _DOCUMENTS = Dict{Any, Any}()

function case_document(files::AbstractString...)
    # A file that a test wrote over is read again.
    return get!(_DOCUMENTS, [(String(file), read(file)) for file in files]) do
        if _READER[] === nothing
            python = get(ENV, "TENSA_PYTHON", "python")
            script = joinpath(@__DIR__, "case_document.py")
            _READER[] = open(pipeline(`$(python) -W ignore $(script)`; stderr = devnull), "r+")
        end
        println(_READER[], JSON3.write(collect(files)))
        flush(_READER[])
        answer = readline(_READER[])
        isempty(answer) && error("case_document.py ended; run it by hand with $(join(files, ' ')) to see why")
        told = JSON3.read(answer)
        haskey(told, :error) && error("$(basename(first(files))): $(told[:error])")
        (String(told[:document]), String(told[:rules]))
    end
end

# A session with the System of the case in the files: a case file and its dynamic data files.
function open_case(files...; scratch = mktempdir())
    document, rules = case_document((file for file in files if file !== nothing)...)
    return first(TensaSiennaCase.build_case(document, rules; scratch = scratch))
end
