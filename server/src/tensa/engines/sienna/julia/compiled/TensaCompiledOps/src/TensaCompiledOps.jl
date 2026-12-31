# The operations of the Sienna engine, compiled (see TensaCompiledCase.jl). It is a package of
# its own because it brings PowerSimulations, which a session without an optimisation does not
# load.

module TensaCompiledOps

using PrecompileTools: @compile_workload
import TensaCompiledCase
import TensaCompiledCase: TensaSienna

include(joinpath(@__DIR__, "..", "..", "replay.jl"))

include(joinpath(TensaCompiledCase.MODULES, "TensaSiennaOps.jl"))

@compile_workload Replay.run(@__MODULE__, [TensaCompiledCase])

end # module
