# The dynamics of the Sienna engine, compiled (see TensaCompiledCase.jl). It is a package of its
# own because it brings PowerSimulationsDynamics, which a session without a dynamic study does
# not load.

module TensaCompiledDyn

using PrecompileTools: @compile_workload
import TensaCompiledCase
import TensaCompiledCase: TensaSienna

include(joinpath(@__DIR__, "..", "..", "replay.jl"))

include(joinpath(TensaCompiledCase.MODULES, "TensaSiennaDyn.jl"))

@compile_workload Replay.run(@__MODULE__, [TensaCompiledCase])

end # module
