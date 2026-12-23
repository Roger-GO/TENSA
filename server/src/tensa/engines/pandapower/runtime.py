"""The pandapower engine's handler table over :class:`PandapowerState`.

pandapower is imported inside functions only. In particular, importing this
module in the server process does not import an engine or pandas' solver stack.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

import numpy as np

from tensa.core.errors import AndesAppError, ElementValidationError
from tensa.core.worker import _serialize_dataclass
from tensa.engines.base import EngineRuntime
from tensa.engines.case_doc import validate_case_document
from tensa.engines.distributed_slack import share_the_slack
from tensa.engines.keys import KeyBook, KeyEntry
from tensa.engines.matrix_answer import (
    SEVERAL_REFERENCES,
    check_kind,
    check_outage,
    check_size,
    matrix_answer,
    without_another_way,
)
from tensa.engines.pandapower.convert import failed_pflow, opf_result, pflow_result
from tensa.engines.pandapower.network import BuiltNetwork, build_network
from tensa.engines.pandapower.state import PandapowerState
from tensa.engines.routines import run_routine
from tensa.engines.voltage_limits import opf_voltage_limits

_SHORT_CIRCUIT_METHOD = "IEC 60909 initial symmetrical current, voltage factor c"

#: The public method names and the algorithm pandapower is asked to run.
_PFLOW_ALGORITHMS = {
    "newton": "nr",
    "iwamoto": "iwamoto_nr",
    "backward_forward_sweep": "bfsw",
    "gauss_seidel": "gs",
    "fast_decoupled_bx": "fdbx",
    "fast_decoupled_xb": "fdxb",
}


def _handle_load_exchange(state: PandapowerState, args: dict[str, Any]) -> Any:
    document = validate_case_document(args["document"])
    built = build_network(document)
    notes = [*document.notes, *built.notes]
    if document.events:
        notes.append("The case's timed events are not represented in a pandapower analysis network.")
    state.document = document
    state.built = built
    state.notes = notes
    state.last_run = None
    return {"notes": notes}


def _key_book(built: BuiltNetwork) -> KeyBook:
    book = KeyBook()
    for bus in built.document.buses:
        book.assign(KeyEntry(bus.key, "buses", "Bus", bus.number, "file"))
    for row in built.branches:
        book.assign(KeyEntry(row.key, "lines", "Line", row.key, "file"))
    for generator_row in built.generators:
        book.assign(
            KeyEntry(generator_row.key, "generators", "StaticGen", generator_row.key, "file")
        )
    for load in built.document.loads:
        book.assign(KeyEntry(load.key, "loads", "PQ", load.key, "file"))
    for shunt in built.document.shunts:
        book.assign(KeyEntry(shunt.key, "shunts", "Shunt", shunt.key, "file"))
    for dynamic in built.document.dynamics:
        book.assign(KeyEntry(dynamic.key, "dynamics", dynamic.model, dynamic.key, "file"))
    return book


def _handle_list_keys(state: PandapowerState, args: dict[str, Any]) -> Any:
    book = _key_book(state.require_built())
    return {
        "keys": [
            {
                "key": entry.key,
                "bucket": entry.bucket,
                "model": entry.model,
                "idx": entry.idx,
                "source": entry.source,
            }
            for entry in book.entries()
        ],
        "problems": list(book.problems),
    }


def _handle_run_pflow(state: PandapowerState, args: dict[str, Any]) -> Any:
    built = state.require_built()
    method = str(args.get("method") or "newton")
    if method not in _PFLOW_ALGORITHMS:
        raise ElementValidationError(
            f"unknown pandapower power-flow method {method!r}; choose one of "
            + ", ".join(_PFLOW_ALGORITHMS)
        )

    def solve(schedule: Mapping[str, float]) -> dict[str, Any]:
        for row in built.generators:
            if row.key in schedule and row.table != "ext_grid":
                built.net[row.table].at[row.index, "p_mw"] = schedule[row.key]
        return _solve_pflow(built, method, args)

    if not args.get("distributed_slack"):
        payload = solve({})
    else:
        before = {row.key: row.p_mw for row in built.generators}
        try:
            payload = share_the_slack(built.document, solve)
        finally:
            for row in built.generators:
                if row.table != "ext_grid":
                    built.net[row.table].at[row.index, "p_mw"] = before[row.key]
    state.last_run = payload
    return payload


def _solve_pflow(built: BuiltNetwork, method: str, args: Mapping[str, Any]) -> dict[str, Any]:
    """One power flow of the network as it stands, as the wire has it."""
    import pandapower as pp
    from pandapower.powerflow import LoadflowNotConverged

    if method == "backward_forward_sweep":
        _refuse_parallel_branches(built)
    limits = bool(args.get("enforce_q_limits", False))
    tolerance = float(args.get("tolerance") or 1.0e-8)
    max_iterations = args.get("max_iterations")
    try:
        pp.runpp(
            built.net,
            algorithm=_PFLOW_ALGORITHMS[method],
            init="auto",
            calculate_voltage_angles=True,
            # pandapower compares this with a mismatch in pu, whatever its name says.
            tolerance_mva=tolerance,
            max_iteration="auto" if max_iterations is None else int(max_iterations),
            enforce_q_lims=limits,
            trafo_model="pi",
            numba=False,
        )
    except (LoadflowNotConverged, np.linalg.LinAlgError):
        payload = cast(dict[str, Any], _serialize_dataclass(failed_pflow(built)))
        payload["notes"] = [
            f"The {method} power flow did not converge; no previous solution is returned."
        ]
        if method == "backward_forward_sweep":
            payload["notes"].append(
                "The backward and forward sweep is made for radial networks and those with "
                "few loops. Try another method on a meshed one."
            )
        return payload
    payload = cast(dict[str, Any], _serialize_dataclass(pflow_result(built, limits=limits)))
    if payload["mismatch"] > max(100.0 * tolerance, 1.0e-5):
        # A method that measures its own steps can stop away from the solution.
        payload["converged"] = False
        payload["notes"] = [
            f"The {method} power flow stopped with {payload['mismatch']:.3g} pu left over at a "
            "bus, so what it holds is not a solution."
        ]
    return payload


def _refuse_parallel_branches(built: BuiltNetwork) -> None:
    """pandapower's sweep knows a branch by its two buses, so of two between the same pair it
    keeps one and answers for another network."""
    ends = Counter(
        frozenset((row.from_bus, row.to_bus)) for row in built.branches if row.in_service
    )
    between = [sorted(pair) for pair, count in ends.items() if count > 1]
    if between:
        shown = ", ".join("-".join(map(str, pair)) for pair in between[:5])
        raise ElementValidationError(
            "the backward and forward sweep cannot tell parallel branches apart, and the case "
            f"has them between buses {shown}{' and others' if len(between) > 5 else ''}; choose "
            "another method"
        )


def _handle_run_dcpf(state: PandapowerState, args: dict[str, Any]) -> Any:
    import pandapower as pp

    built = state.require_built()
    pp.rundcpp(built.net, trafo_model="pi", numba=False)
    payload = _serialize_dataclass(pflow_result(built, dc=True))
    state.last_run = payload
    return payload


def _check_opf_data(built: BuiltNetwork) -> None:
    missing = [
        generator.key
        for generator in built.document.generators
        if generator.in_service
        and (
            generator.op is None
            or generator.op.cost is None
            or generator.op.p_min_mw is None
            or generator.op.p_max_mw is None
        )
    ]
    if missing:
        raise ElementValidationError(
            "an OPF needs active-power limits and a cost on every generator in service; "
            "missing on " + ", ".join(missing)
        )


def _handle_run_opf(state: PandapowerState, args: dict[str, Any]) -> Any:
    import pandapower as pp

    built = state.require_built()
    _check_opf_data(built)
    network_model = args.get("network_model", "dc")
    if network_model not in ("dc", "ac"):
        raise ElementValidationError(f"network_model must be 'dc' or 'ac', got {network_model!r}")
    notes: list[str] = []
    if network_model == "ac":
        limits, notes = opf_voltage_limits(
            built.document, args.get("v_min_pu"), args.get("v_max_pu")
        )
        numbers = list(limits)
        built.net.bus.loc[numbers, "min_vm_pu"] = [limits[bus][0] for bus in numbers]
        built.net.bus.loc[numbers, "max_vm_pu"] = [limits[bus][1] for bus in numbers]
    try:
        if network_model == "dc":
            pp.rundcopp(built.net, numba=False)
        else:
            pp.runopp(built.net, calculate_voltage_angles=True, numba=False)
    except Exception as exc:
        # OPF solvers report infeasibility through several engine-specific
        # exception classes. None of them may be turned into a stale result.
        payload = {
            "converged": False,
            "status": f"not converged: {exc}",
            "objective_usd_h": None,
            "network_model": network_model,
            "generators": [],
            "buses": [],
            "branches": [],
            "notes": notes,
        }
        state.last_run = payload
        return payload
    payload = opf_result(built, str(network_model))
    payload["notes"] = notes
    state.last_run = payload
    return payload


def _fault_impedance_ohm(built: BuiltNetwork, bus: int, args: dict[str, Any]) -> tuple[float, float]:
    voltage = built.buses[bus].vn_kv or 0.0
    z_base = voltage * voltage / built.base_mva
    return (
        float(args.get("r_fault_pu") or 0.0) * z_base,
        float(args.get("x_fault_pu") or 0.0) * z_base,
    )


def _handle_run_short_circuit(state: PandapowerState, args: dict[str, Any]) -> Any:
    from pandapower.shortcircuit.calc_sc import calc_sc

    state.require_built()
    assert state.document is not None
    raw_factor = args.get("rated_power_factor")
    built = build_network(
        state.document,
        short_circuit=True,
        rated_power_factor=None if raw_factor is None else float(raw_factor),
    )
    if not built.generators:
        raise ElementValidationError(
            "no generator has a subtransient reactance, so the fault current cannot be calculated"
        )
    requested = args.get("buses")
    numbers = [bus.number for bus in state.document.buses] if requested is None else [
        int(str(key).split(":", 1)[1]) for key in requested
    ]
    unknown = [number for number in numbers if number not in built.buses]
    if unknown:
        raise ElementValidationError(f"short-circuit bus keys not in the case: {unknown}")
    currents: dict[int, float] = {}
    if not (args.get("r_fault_pu") or args.get("x_fault_pu")):
        calc_sc(built.net, bus=numbers, fault="3ph", case="max")
        currents = {number: float(built.net.res_bus_sc.at[number, "ikss_ka"]) for number in numbers}
    else:
        # The impedance is per unit, so its ohms follow each bus's voltage, and
        # pandapower keeps the results of the last call only.
        for number in numbers:
            r_ohm, x_ohm = _fault_impedance_ohm(built, number, args)
            calc_sc(
                built.net,
                bus=number,
                fault="3ph",
                case="max",
                r_fault_ohm=r_ohm,
                x_fault_ohm=x_ohm,
            )
            currents[number] = float(built.net.res_bus_sc.at[number, "ikss_ka"])
    rows = []
    for number in numbers:
        ik_ka = currents[number]
        sk_mva = math.sqrt(3.0) * (built.buses[number].vn_kv or 0.0) * ik_ka
        rows.append({"key": f"bus:{number}", "ik_ka": ik_ka, "sk_mva": sk_mva})
    payload = {
        "fault_type": "three_phase",
        "method": _SHORT_CIRCUIT_METHOD,
        "prefault": "IEC 60909 equivalent voltage source; no pre-fault load flow",
        "buses": rows,
        "notes": built.notes,
    }
    state.last_run = payload
    return payload


def _ppc_axes(built: BuiltNetwork) -> tuple[list[str], list[str]]:
    """Bus and branch keys in the row order of pandapower's own arrays."""
    net = built.net
    lookups = net._pd2ppc_lookups  # noqa: SLF001 - the only record of the order
    buses: dict[int, str] = {int(lookups["bus"][n]): f"bus:{n}" for n in built.buses}
    branches: dict[int, str] = {}
    for row in built.branches:
        start = int(lookups["branch"][row.table][0])
        branches[start + row.index] = row.key
    if sorted(buses) != list(range(len(net._ppc["bus"]))) or sorted(branches) != list(  # noqa: SLF001
        range(len(net._ppc["branch"]))  # noqa: SLF001
    ):
        raise AndesAppError("pandapower's element order could not be matched to the case")
    return [buses[i] for i in sorted(buses)], [branches[i] for i in sorted(branches)]


def _handle_network_matrix(state: PandapowerState, args: dict[str, Any]) -> Any:
    import pandapower as pp
    from pandapower.pypower.idx_brch import BR_STATUS
    from pandapower.pypower.makeBdc import makeBdc
    from pandapower.pypower.makeYbus import makeYbus
    from scipy import sparse  # type: ignore[import-untyped]

    built = state.require_built()
    kind = check_kind(args.get("kind"), "pandapower")
    outage = check_outage(built.document, kind, args.get("outage"))
    check_size(built.document, kind)
    # A DC power flow lays out the arrays and needs no solution to exist.
    pp.rundcpp(built.net, trafo_model="pi", numba=False)
    ppc = built.net._ppc  # noqa: SLF001
    bus_keys, branch_keys = _ppc_axes(built)
    base_mva, bus, branch = ppc["baseMVA"], ppc["bus"], np.real(ppc["branch"]).astype(float)
    if kind in ("ybus", "yf", "yt"):
        at = ("ybus", "yf", "yt").index(kind)
        matrix: Any = makeYbus(base_mva, bus, branch)[at]
        if at:
            # Charging pandapower's own branch has no room for is a pair of shunts in the net.
            rows = {row.key: row for row in built.branches if row.in_service}
            own = [
                1j * rows[key].charging_mvar[at - 1] / base_mva if key in rows else 0.0
                for key in branch_keys
            ]
            end = branch[:, at - 1].astype(int)
            matrix = matrix + sparse.csr_matrix(
                (own, (np.arange(len(own)), end)), shape=matrix.shape
            )
    elif kind in ("incidence", "bbus", "bf"):
        bbus, bf, _at_bus, _at_branch, ends = makeBdc(bus, branch)
        in_service = sparse.diags(branch[:, BR_STATUS])
        matrix = {"incidence": in_service @ ends, "bbus": bbus, "bf": bf}[kind]
    else:
        matrix = _factors(kind, base_mva, bus, branch, branch_keys, outage)
    return matrix_answer(
        built.document, kind, matrix, bus_keys=bus_keys, branch_keys=branch_keys
    )


def _shift_factors(base_mva: float, bus: Any, branch: Any) -> Any:
    """pandapower's PTDF of each part of the network that has a reference bus.

    Its function takes one connected network. What is in no such part has no flow in the
    power flow either, so its factors are zero.
    """
    from pandapower.pypower.idx_brch import BR_STATUS
    from pandapower.pypower.idx_bus import BUS_I, BUS_TYPE, REF
    from pandapower.pypower.makePTDF import makePTDF
    from scipy import sparse
    from scipy.sparse.csgraph import connected_components  # type: ignore[import-untyped]

    ptdf = np.zeros((len(branch), len(bus)))
    ends = branch[:, :2].astype(int)
    on = branch[:, BR_STATUS] != 0.0
    joined = sparse.coo_matrix((np.ones(on.sum()), ends[on].T), shape=(len(bus), len(bus)))
    _count, part = connected_components(joined, directed=False)
    references = np.flatnonzero(bus[:, BUS_TYPE] == REF)
    for label in np.unique(part[references]):
        if np.count_nonzero(part[references] == label) > 1:
            raise ElementValidationError(SEVERAL_REFERENCES)
        buses = np.flatnonzero(part == label)
        branches = np.flatnonzero(on & (part[ends[:, 0]] == label))
        if not branches.size:
            continue
        own_bus, own_branch = bus[buses].copy(), branch[branches].copy()
        own_bus[:, BUS_I] = np.arange(len(buses))
        own_branch[:, :2] = np.searchsorted(buses, ends[branches])
        ptdf[np.ix_(branches, buses)] = makePTDF(base_mva, own_bus, own_branch)
    return ptdf


def _factors(
    kind: str, base_mva: float, bus: Any, branch: Any, branch_keys: list[str], outage: str | None
) -> Any:
    """The PTDF, the LODF, or the PTDF after an outage, by pandapower's functions."""
    from pandapower.pypower.idx_brch import BR_STATUS
    from pandapower.pypower.makeLODF import makeLODF, makeOTDF

    ptdf = _shift_factors(base_mva, bus, branch)
    if kind == "ptdf":
        return ptdf
    # The outage of a branch with no other way beside it divides by zero, or nearly.
    with np.errstate(divide="ignore", invalid="ignore"):
        lodf = makeLODF(branch, ptdf)
    alone = without_another_way(ptdf, branch[:, 0].astype(int), branch[:, 1].astype(int))
    if outage is None:
        lodf[:, alone] = np.nan
        # pandapower answers for a branch out of service as if it carried a flow to take over.
        lodf[:, branch[:, BR_STATUS] == 0.0] = 0.0
        np.fill_diagonal(lodf, -1.0)
        return lodf
    lost = branch_keys.index(outage)
    if alone[lost]:
        raise ElementValidationError(f"the outage of {outage} splits the network: it has no OTDF")
    return makeOTDF(ptdf, lodf, [lost])


def _handle_export_case(state: PandapowerState, args: dict[str, Any]) -> Any:
    import pandapower as pp

    built = state.require_built()
    path = Path(args["path"])
    pp.to_json(built.net, str(path))
    return {"path": str(path), "notes": []}


_HANDLERS: dict[str, Any] = {
    "load_exchange": _handle_load_exchange,
    "list_keys": _handle_list_keys,
    "run_pflow": _handle_run_pflow,
    "run_dcpf": _handle_run_dcpf,
    "run_opf": _handle_run_opf,
    "run_short_circuit": _handle_run_short_circuit,
    "network_matrix": _handle_network_matrix,
    "export_case": _handle_export_case,
    "run_routine": lambda state, args: run_routine("pandapower", state, args),
}


def _dispatch(
    state: Any,
    op: str,
    args: dict[str, Any],
    abort_event: Any,
    data: Any,
    seq: Any,
) -> Any:
    """Answer one of the eight analysis ops; none needs streaming context."""
    return _HANDLERS[op](state, args)


def _warm_up() -> None:
    """Import pandapower and solve a two-bus net before the first real op."""
    import pandapower as pp

    net = pp.create_empty_network(sn_mva=100.0)
    pp.create_bus(net, vn_kv=110.0)
    pp.create_bus(net, vn_kv=110.0)
    pp.create_ext_grid(net, 0)
    pp.create_load(net, 1, p_mw=1.0, q_mvar=0.1)
    pp.create_line_from_parameters(
        net, 0, 1, length_km=1.0, r_ohm_per_km=0.01,
        x_ohm_per_km=0.1, c_nf_per_km=0.0, max_i_ka=1.0,
    )
    pp.runpp(net, calculate_voltage_angles=True, numba=False)


def pandapower_runtime() -> EngineRuntime:
    """A fresh document/net state per side session and the analysis op table."""
    return EngineRuntime(
        name="pandapower",
        make_state=lambda workspace, session_id, owner_pid: PandapowerState(
            workspace=workspace, session_id=session_id, owner_pid=owner_pid
        ),
        dispatch=_dispatch,
        warm_up=_warm_up,
    )
