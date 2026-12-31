"""The VeraGrid engine runtime: a handler table over VeraGridState."""

from __future__ import annotations

import logging
import traceback
from pathlib import Path
from typing import Any

from tensa.core.errors import AndesAppError
from tensa.engines.base import EngineRuntime
from tensa.engines.file_numbers import numbered_for_files, numbering_notes
from tensa.engines.joined import Joined
from tensa.engines.matrix_answer import FACTORS
from tensa.engines.one_reference import taken_out_at, with_one_reference
from tensa.engines.routines import routine, run_routine
from tensa.engines.veragrid.grid import build_grid, reason_of
from tensa.engines.veragrid.state import VeraGridState
from tensa.engines.veragrid.static import (
    network_matrix,
    run_dcpf,
    run_opf,
    run_pflow,
    run_short_circuit,
)

log = logging.getLogger("tensa.veragrid")


def _handle_load_exchange(state: VeraGridState, args: dict[str, Any]) -> Any:
    return state.load_exchange(args)


def _handle_list_keys(state: VeraGridState, args: dict[str, Any]) -> Any:
    del args
    if state.keys is None:
        return {"keys": [], "problems": []}
    buses = [bus for key in state.keys.buses for bus in state.members(key)]
    rows: list[dict[str, str]] = []
    for bucket, mapping in (
        ("bus", buses),
        ("branch", state.keys.branches),
        ("generator", state.keys.generators),
        ("load", state.keys.loads),
        ("shunt", state.keys.shunts),
    ):
        rows.extend(
            {"key": key, "bucket": bucket, "model": bucket, "idx": key, "source": "file"}
            for key in mapping
        )
    return {"keys": rows, "problems": []}


def _handle_run_pflow(state: VeraGridState, args: dict[str, Any]) -> Any:
    _exchange, document, grid, keys = state.require()
    return run_pflow(
        grid,
        keys,
        document,
        tolerance=args.get("tolerance"),
        max_iterations=args.get("max_iterations"),
        enforce_q_limits=bool(args.get("enforce_q_limits", False)),
        method=args.get("method"),
        distributed_slack=bool(args.get("distributed_slack", False)),
    )


def _handle_run_dcpf(state: VeraGridState, args: dict[str, Any]) -> Any:
    del args
    _exchange, document, grid, keys = state.require()
    return run_dcpf(grid, keys, document)


def _handle_run_opf(state: VeraGridState, args: dict[str, Any]) -> Any:
    _exchange, document, _grid, _keys = state.require()
    network_model = str(args.get("network_model", "dc"))
    grid, keys = state.fresh_grid(for_opf=True, for_dc=network_model == "dc")
    answer = run_opf(
        grid,
        keys,
        document,
        network_model=network_model,
        v_min_pu=args.get("v_min_pu"),
        v_max_pu=args.get("v_max_pu"),
        **{
            name: args[name]
            for name in ("quadratic_costs", "cost_pieces", "losses", "tolerance", "max_iterations")
            if args.get(name) is not None
        },
    )
    return answer | {"notes": [*state.notes, *answer["notes"]]}


def _handle_run_short_circuit(state: VeraGridState, args: dict[str, Any]) -> Any:
    _exchange, document, _grid, _keys = state.require()
    # A grid of its own: the study writes source impedances and faults on it.
    grid, keys = state.fresh_grid()
    answer = run_short_circuit(
        grid,
        keys,
        document,
        buses=args.get("buses"),
        r_fault_pu=float(args.get("r_fault_pu", 0.0)),
        x_fault_pu=float(args.get("x_fault_pu", 0.0)),
    )
    return answer | {"notes": [*state.notes, *answer["notes"]]}


def _handle_network_matrix(state: VeraGridState, args: dict[str, Any]) -> Any:
    exchange, document, grid, keys = state.require()
    kind = args.get("kind")
    notes: list[str] = []
    if kind in FACTORS:
        document, kept = with_one_reference(document)
        if kept:
            grid, keys, _said = build_grid(exchange, for_factors=True)
            notes = taken_out_at(kept) if kind != "lodf" else []
    answer = network_matrix(grid, keys, document, kind)
    return answer | {"notes": [*answer.get("notes", []), *notes]} if notes else answer


def _handle_run_eig(state: VeraGridState, args: dict[str, Any]) -> Any:
    return state.run_eig(load_model=str(args.get("load_model") or "impedance"))


def _handle_run_tds(state: VeraGridState, args: dict[str, Any], abort_event: Any) -> Any:
    t_end = args.get("t_end", args.get("tf"))
    step = args.get("step", args.get("h"))
    if t_end is None or step is None:
        raise AndesAppError("VeraGrid run_tds needs t_end (or tf) and step (or h)")
    disturbances = args.get("disturbances")
    return state.run_tds(
        t_end=float(t_end),
        step=float(step),
        disturbances=list(disturbances or []),
        load_model=str(args.get("load_model") or "impedance"),
        abort_event=abort_event,
    )


#: What a file of a case with dynamic models holds of them.
_AS_EQUATIONS = (
    "The dynamic models are in the file as equations, which VeraGrid runs. Their names and "
    "parameters are not, so a program that opens the file, TENSA included, cannot list or change them"
)


def _handle_export_case(state: VeraGridState, args: dict[str, Any]) -> Any:
    """Write the case as a ``.veragrid`` file, from a grid that holds more than a study's."""
    import VeraGridEngine as vg

    state.require()
    given = state.given
    assert given is not None
    grid, _file_keys, notes = build_grid(
        {"document": given.model_dump(mode="json", by_alias=True)}, for_file=True
    )
    requested = Path(args["path"])
    path = requested if requested.suffix == ".veragrid" else requested.with_suffix(".veragrid")
    vg.save_file(grid, str(path))
    numbered = numbering_notes(given, numbered_for_files(given))
    if given.dynamics:
        notes.append(_AS_EQUATIONS)
    return {"path": str(path), "notes": [*notes, *numbered]}


_HANDLERS: dict[str, Any] = {
    "load_exchange": _handle_load_exchange,
    "list_keys": _handle_list_keys,
    "run_pflow": _handle_run_pflow,
    "run_dcpf": _handle_run_dcpf,
    "run_opf": _handle_run_opf,
    "run_short_circuit": _handle_run_short_circuit,
    "network_matrix": _handle_network_matrix,
    "run_eig": _handle_run_eig,
    "export_case": _handle_export_case,
    "run_routine": lambda state, args: run_routine("veragrid", state, args),
}


#: The ops that answer in the buses of the case by themselves.
_OF_THE_CASE = frozenset({"load_exchange", "list_keys", "export_case"})
#: The studies whose answer is a network in which the joined buses are one.
_ONE_NODE = frozenset({"equivalent"})


def _asked_of_the_merged(joined: Joined, args: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """The request in the buses of the grid, and what to say of it."""
    options = args.get("options") or {}
    said: list[str] = []
    if rows := options.get("measurements"):
        rows, said = joined.measured(rows)
        args = args | {"options": options | {"measurements": rows}}
    asked: dict[str, Any] = joined.inward(args)
    return asked, said


def _for_every_bus(op: str, joined: Joined, args: dict[str, Any], answer: Any) -> Any:
    """The answer with the results of a bus given to each one a closed jumper joins to it."""
    if op == "network_matrix":
        return joined.widen(answer)
    if op == "run_routine" and args.get("routine") in _ONE_NODE:
        return answer | {"notes": [*answer["notes"], *joined.nodes()]}
    whole = joined.outward(answer, args)
    if op in ("run_pflow", "run_dcpf") and answer["converged"]:
        whole["notes"] = [*(whole.get("notes") or []), *joined.carried(whole)]
    return whole


#: What each op does, in the words of a message.
_NAMES = {
    "load_exchange": "taking the case",
    "list_keys": "listing the elements",
    "run_pflow": "the power flow",
    "run_dcpf": "the DC power flow",
    "run_opf": "the optimal power flow",
    "run_short_circuit": "the short circuit",
    "network_matrix": "the network matrix",
    "run_eig": "the eigenvalue analysis",
    "run_tds": "the time-domain run",
    "export_case": "writing the file",
}
#: What tells a programmer something and a person who runs a study nothing.
_INTERNAL = (AssertionError, LookupError, TypeError, AttributeError, NameError)


def _what_failed(op: str, args: dict[str, Any], exc: Exception) -> str:
    """One sentence on what failed and why, and one on what to try."""
    name = _NAMES.get(op, op)
    if op == "run_routine":
        name = f"the study {routine(str(args.get('routine'))).label!r}"
    reason = reason_of(exc)
    if not reason or isinstance(exc, _INTERNAL):
        last = traceback.extract_tb(exc.__traceback__)[-1]
        place = f"{last.name} of {Path(last.filename).name}"
        reason = f"its program stopped in {place} ({type(exc).__name__})"
    advice = (
        "Leave out the dynamic model added last, or run it with a smaller step or another engine."
        if op in ("run_eig", "run_tds")
        else "Look for data out of the ordinary in the elements changed last, or use another engine."
    )
    return f"VeraGrid did not finish {name}: {reason.rstrip('.')}. {advice}"


def _dispatch(
    state: Any,
    op: str,
    args: dict[str, Any],
    abort_event: Any,
    data: Any,
    seq: Any,
) -> Any:
    """Dispatch one op; only TDS needs the worker's abort event.

    What VeraGrid ends in without a word for the person who asked, an assertion or an index that
    is not there, is answered as one sentence and logged whole.
    """
    del data, seq
    try:
        joined = None if op in _OF_THE_CASE else state.joined
        asked = args
        said: list[str] = []
        if joined is not None:
            asked, said = _asked_of_the_merged(joined, args)
        if op == "run_tds":
            answer = _handle_run_tds(state, asked, abort_event)
        else:
            answer = _HANDLERS[op](state, asked)
        if joined is None:
            return answer
        whole = _for_every_bus(op, joined, args, answer)
        return whole | {"notes": [*(whole.get("notes") or []), *said]} if said else whole
    except AndesAppError:
        raise
    except Exception as exc:
        log.exception("VeraGrid stopped in %s", op)
        raise AndesAppError(_what_failed(op, args, exc)) from exc


def _warm_up() -> None:
    """Compile VeraGrid's first power-flow path on an in-memory two-bus grid."""
    try:
        import VeraGridEngine as vg

        grid = vg.MultiCircuit()
        first = vg.Bus(name="warmup slack", Vnom=110.0)
        second = vg.Bus(name="warmup load", Vnom=110.0)
        grid.add_bus(first)
        grid.add_bus(second)
        grid.add_line(vg.Line(bus_from=first, bus_to=second, r=0.01, x=0.1, b=0.02, rate=100.0))
        grid.add_generator(first, vg.Generator(name="warmup generator", P=50.0, vset=1.0))
        grid.add_load(second, vg.Load(name="warmup load", P=50.0, Q=10.0))
        vg.power_flow(grid)
    except Exception as exc:  # noqa: BLE001 - warm-up is best effort
        log.warning("VeraGrid warm-up failed (%s: %s); the first study will compile it", type(exc).__name__, exc)


def veragrid_runtime() -> EngineRuntime:
    """A VeraGridState per side session and the analysis handler table."""
    return EngineRuntime(
        name="veragrid",
        make_state=lambda workspace, session_id, owner_pid: VeraGridState(
            workspace=workspace, session_id=session_id, owner_pid=owner_pid
        ),
        dispatch=_dispatch,
        warm_up=_warm_up,
    )


__all__ = ["veragrid_runtime"]
