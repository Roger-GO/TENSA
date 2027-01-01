"""Engine name to runtime factory, and why an engine is not available.

The registry holds a module path string per engine, not the runtime itself, so the
server process never imports an engine: a worker imports the module lazily when it
starts. An engine with no entry is declared but not part of this build.
"""

from __future__ import annotations

import importlib
import importlib.util

from tensa.core.errors import (
    EngineUnavailableError,
    EngineUnsupportedError,
    JuliaUnavailableError,
)
from tensa.engines.base import EngineRuntime
from tensa.engines.ops import ENGINE_NAMES, ENGINE_OPS, engines_with_op

_RUNTIME_PATHS = {
    "andes": "tensa.core.worker:andes_runtime",
    "sienna": "tensa.engines.sienna.runtime:sienna_runtime",
    "pandapower": "tensa.engines.pandapower.runtime:pandapower_runtime",
    "veragrid": "tensa.engines.veragrid.runtime:veragrid_runtime",
}


def load_runtime(name: str) -> EngineRuntime:
    """Import the module the registry names for ``name`` and call its factory.

    An engine with no entry, or one whose environment says it cannot start,
    raises :class:`EngineUnavailableError` with the environment's reason.
    """
    path = _RUNTIME_PATHS.get(name)
    if path is None:
        reason = engine_unavailable_reason(name)
        if reason is None:
            raise EngineUnavailableError(name, "no runtime is registered for it")
        raise EngineUnavailableError(name, reason)
    reason = engine_unavailable_reason(name)
    if reason is not None:
        raise EngineUnavailableError(name, reason)
    module_name, _, factory_name = path.partition(":")
    module = importlib.import_module(module_name)
    factory = getattr(module, factory_name)
    runtime = factory()
    if not isinstance(runtime, EngineRuntime):
        raise TypeError(f"{path} returned {type(runtime).__name__}, not an EngineRuntime")
    return runtime


def engine_unavailable_reason(name: str) -> str | None:
    """Why the engine ``name`` cannot run here, or ``None`` when it can.

    An unknown name raises ``ValueError``.
    """
    if name not in ENGINE_NAMES:
        raise ValueError(f"unknown engine: {name!r}")
    if name == "sienna":
        from tensa.engines.sienna.environment import sienna_unavailable_reason

        return sienna_unavailable_reason()
    if name in ("pandapower", "veragrid"):
        package = "pandapower" if name == "pandapower" else "VeraGridEngine"
        if importlib.util.find_spec(package) is None:
            return (
                f"{package} is not installed; run: "
                f'pip install "tensa[{name}]"'
            )
    return None


def engine_for(op: str, named: str | None = None) -> str:
    """The engine that is to do ``op``: the one a request ``named``, or the first in the order of
    :data:`ENGINE_NAMES` that has the op and can run here.

    So what a request that names none runs on depends on what is installed. Raises
    :class:`EngineUnsupportedError` for an engine without the op and
    :class:`EngineUnavailableError` for one that cannot run.
    """
    able = engines_with_op(op)
    if named is not None:
        if named not in ENGINE_NAMES:
            raise ValueError(f"unknown engine: {named!r}")
        if op not in ENGINE_OPS[named]:
            raise EngineUnsupportedError(op, named, able)
        if (reason := engine_unavailable_reason(named)) is not None:
            raise EngineUnavailableError(named, reason)
        return named
    reasons = {name: engine_unavailable_reason(name) for name in able}
    for name, reason in reasons.items():
        if reason is None:
            return name
    first = able[0]
    raise EngineUnavailableError(first, str(reasons[first]))


def routine_unavailable(engine: str, routine: str) -> EngineUnavailableError | None:
    """What keeps ``engine`` from the analysis ``routine`` here, or ``None`` when nothing does.

    An engine that can start may still lack what one of its analyses needs: pandapower's
    optimisations beyond the optimal power flow run in Julia, which its Python package
    does not bring. The analyses table says which (``Analysis.requires``); the reason
    says how to install it, and the error is a :class:`JuliaUnavailableError`, as the
    engine itself is available. Nothing is started to find out.
    """
    from tensa.engines.analyses import analysis

    item = analysis(routine)
    if engine not in item.engines:
        raise ValueError(f"{item.label} is not an analysis of {engine}")
    reason = engine_unavailable_reason(engine)
    if reason is not None:
        return EngineUnavailableError(engine, reason)
    if item.requires.get(engine) == "julia":
        from tensa.engines.sienna.environment import sienna_unavailable_reason

        reason = sienna_unavailable_reason()
        if reason is not None:
            return JuliaUnavailableError(engine, reason, item.label)
    return None


def routine_unavailable_reason(engine: str, routine: str) -> str | None:
    """:func:`routine_unavailable` in words, for a list that has the engine beside them."""
    problem = routine_unavailable(engine, routine)
    if problem is None or isinstance(problem, JuliaUnavailableError):
        return None if problem is None else str(problem)
    return problem.reason
