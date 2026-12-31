# The studies of the pandapower engine that PowerModels solves, compiled (see
# TensaCompiledCase.jl). It needs none of the other packages, so a worker of that engine loads
# nothing of Sienna. It must not be loaded beside TensaCompiledOps: it adds methods to a type of
# PowerModels' that PowerSimulations uses.

module TensaCompiledPowerModels

using PrecompileTools: @compile_workload
# A worker has PythonCall loaded before anything else, and its methods make Julia throw away
# code that was compiled without them.
import PythonCall

include(joinpath(@__DIR__, "..", "..", "replay.jl"))
const ENGINES = normpath(joinpath(@__DIR__, "..", "..", "..", "..", ".."))
include(joinpath(ENGINES, "pandapower", "julia", "TensaPowerModels.jl"))

@compile_workload Replay.run(@__MODULE__, Module[])

end # module
