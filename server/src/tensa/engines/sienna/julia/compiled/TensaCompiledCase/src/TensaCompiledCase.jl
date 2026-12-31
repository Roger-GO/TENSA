# The modules every worker of the Sienna engine loads, compiled: the session with its power
# flow, the builder of a System from a case document, and the network matrices. What is done
# while they are compiled is in `workload.py` of the engine, and `setup.py` asks for it.

module TensaCompiledCase

using PrecompileTools: @compile_workload
# A worker has PythonCall loaded before anything else, and its methods make Julia throw away
# code that was compiled without them.
import PythonCall

const MODULES = normpath(joinpath(@__DIR__, "..", "..", ".."))

include(joinpath(MODULES, "TensaSienna.jl"))
include(joinpath(MODULES, "TensaSiennaCase.jl"))
include(joinpath(MODULES, "TensaSiennaNet.jl"))
include(joinpath(@__DIR__, "..", "..", "replay.jl"))

@compile_workload Replay.run(@__MODULE__, Module[])

end # module
