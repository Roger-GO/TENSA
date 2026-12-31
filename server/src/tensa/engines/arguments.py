"""What a request says of a run, in the words of the engine that is to do it.

The routes take one body whichever engine runs. Most engines take its fields as they are and
refuse those they have nothing for. What is here is the rest: the name of a method two engines call
otherwise, and the engines whose operation knows a field by another name or would pass it over.
"""

from __future__ import annotations

from typing import Any, Final

from tensa.core.errors import PflowRequestError, TdsRequestError
from tensa.engines.ops import ENGINE_LABELS

#: Newton's method, as each engine calls it.
_NEWTON: Final = {"andes": "NR", "sienna": "newton", "pandapower": "newton", "veragrid": "newton"}
_CALLED_NEWTON: Final = frozenset({"NR", "newton", "ac"})

#: The settings of a power flow that only the solver of ANDES has.
_OF_THE_ANDES_SOLVER: Final = ("flat_start", "n_factorize", "linesearch")

#: What a time-domain run of VeraGrid has nothing for.
_NOT_IN_VERAGRID: Final = ("dae_vars", "controllers", "tds_config_overrides", "ext_sienna", "solver")


def arguments_for(engine: str, op: str, args: dict[str, Any]) -> dict[str, Any]:
    """``args`` of a request for ``op`` as ``engine`` takes them.

    Raises ``PflowRequestError`` or ``TdsRequestError``, by name, for one it would pass over.
    """
    if op == "run_pflow":
        return _power_flow(engine, args)
    if op == "run_tds" and engine == "veragrid":
        return _veragrid_run(args)
    if op == "run_tds" and engine != "sienna" and args.get("ext_sienna") is not None:
        raise TdsRequestError(f"ext_sienna is an option of Sienna; {ENGINE_LABELS[engine]} does not take it")
    return args


def _power_flow(engine: str, args: dict[str, Any]) -> dict[str, Any]:
    not_taken = (
        _OF_THE_ANDES_SOLVER if engine in ("pandapower", "veragrid") else ("distributed_slack",)
    )
    for name in not_taken:
        if args.get(name):
            raise PflowRequestError(
                f"the power flow of {ENGINE_LABELS[engine]} does not take {name}"
            )
    if args.get("method") in _CALLED_NEWTON:
        return args | {"method": _NEWTON[engine]}
    return args


def _veragrid_run(args: dict[str, Any]) -> dict[str, Any]:
    from tensa.engines.analyses import analysis

    for name in _NOT_IN_VERAGRID:
        if args.get(name):
            raise TdsRequestError(f"a time-domain run of VeraGrid does not take {name}")
    if args.get("integrator") not in (None, "trapezoidal"):
        raise TdsRequestError(
            f"VeraGrid does not take integrator {args['integrator']!r}; it runs the trapezoidal rule"
        )
    step = args.get("h")
    if step is None:
        step = next(
            option.default for option in analysis("tds").options if option.name == "step"
        )
    return {
        "t_end": args["tf"],
        "step": step,
        "load_model": args.get("load_model") or "impedance",
    }


__all__ = ["arguments_for"]
