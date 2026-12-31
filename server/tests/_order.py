"""Everything an engine does with a case, each asked first of a session and again after the rest.

An answer depends on the case and on what the request asks, never on what ran before it. So what
an operation answers on a case that nothing has run on is what it answers after every other one.
"""

from __future__ import annotations

import copy
import json
import math
import threading
from collections.abc import Callable, Mapping
from typing import Any

from tensa.core import worker
from tensa.engines.case_doc import CaseDocument, validate_case_document
from tensa.engines.language.held import open_case
from tensa.engines.routines import ROUTINES, run_routine
from tests._alike import RUNTIMES, options_for

#: One request: the operation, what it is given, and what has to be asked right before it.
Request = tuple[str, dict[str, Any]]
#: What a run of a routine takes, which differs each time.
_CLOCK = ("elapsed", "seconds", "wall")


def with_switched_shunts(document: CaseDocument) -> CaseDocument:
    """``document`` with a switched shunt on two of its load buses, of which a power flow of ANDES
    switches the blocks: one is asked for a higher voltage than it has, the other for a lower one."""
    made = document.model_dump(mode="json", by_alias=True)
    places = [bus for bus in made["buses"] if bus["type"] == "pq" and bus["in_service"]][:2]
    for bus, (b, vref) in zip(places, ((0.0, 1.2), (0.15, 0.8)), strict=True):
        made["devices"].append(
            {
                "key": f"shunt:{bus['number']}-SW",
                "kind": "ShuntSw",
                "refs": {"bus": bus["key"]},
                "params": {
                    "Sn": made["base_mva"], "Vn": bus["vn_kv"], "g": 0.0, "b": b,
                    "gs": [0.0, 0.0], "bs": [0.05, 0.05], "ns": [2, 3],
                    "vref": vref, "dv": 0.02, "dt": 0.1,
                },
            }
        )  # fmt: skip
    return validate_case_document(made)


def requests_of(engine: str, document: CaseDocument) -> dict[str, list[Request]]:
    """What can be asked of ``engine``, by name, each with settings of its own."""
    fault = {
        "kind": "bus_fault", "bus": document.buses[1].key, "t_on": 0.1, "t_clear": 0.15, "r_pu": 0.0, "x_pu": 0.05,
    }  # fmt: skip
    asked = {**_common(), **_OF[engine](document, fault)}
    for item in ROUTINES:
        if engine in item.engines:
            options = options_for(document, item.routine)
            if engine == "pandapower" and item.routine in ("unbalanced_fault", "protection"):
                options["rated_power_factor"] = 0.85
            asked[f"study {item.routine}"] = [
                ("run_routine", {"routine": item.routine, "options": options})
            ]
    return asked


def _common() -> dict[str, list[Request]]:
    return {
        "pflow": [("run_pflow", {})],
        "pflow within the limits": [("run_pflow", {"enforce_q_limits": True})],
        "pflow of a loose tolerance": [("run_pflow", {"tolerance": 1e-3})],
    }


def _of_andes(document: CaseDocument, fault: dict[str, Any]) -> dict[str, list[Request]]:
    limits = {"pflow": {"enforce_q_limits": True}}
    run = {"tf": 0.5, "h": 0.01, "dae_vars": ["v Bus 1"] if document.buses[0].key == "bus:1" else []}
    machine = next(d for d in document.devices if d.kind in ("GENROU", "GENCLS"))
    bus = next(load.bus for load in document.loads if load.in_service)
    acting: Request = ("go_through", {"disturbances": [fault]})
    quiet: Request = ("go_through", {"disturbances": []})
    return {
        "flat pflow": [("run_pflow", {"flat_start": True, "method": "dishonest"})],
        "eig": [("run_eig", {})],
        "eig within the limits": [("run_eig", limits)],
        "eig sweep": [
            ("run_eig_sweep", {"model": machine.kind, "idx": open_case(document).handles[machine.key][1], "param": "D", "values": [0.0, 2.0]})
        ],
        "init": [quiet, ("init_tds", {})],
        "init of a fault": [acting, ("init_tds", {"test_init": False})],
        "tds": [acting, ("run_tds", run)],
        "tds within the limits": [acting, ("run_tds", {**run, **limits})],
        "tds of a variable step": [
            acting, ("run_tds", {"tf": 0.5, "integrator": "qndf", "tds_config_overrides": {"rtol": 1e-3}}),
        ],
        "undisturbed tds": [quiet, ("run_tds", run)],
        "cpf": [("run_cpf", {"max_iter": 10})],
        "cpf within the limits": [("run_cpf", {"max_iter": 10, "enforce_q_limits": True})],
        "qv": [("run_cpf_qv", {"bus_idx": str(bus), "q_range": 0.5})],
        "se": [("generate_measurements_from_pflow", {"noise_seed": 1}), ("run_se", {})],
        "se within the limits": [
            ("generate_measurements_from_pflow", {"noise_seed": 1, **limits}), ("run_se", {"algorithm": "LAV"}),
        ],
        "ybus": [("bus_admittance_matrix", {})],
        "connectivity": [("compute_connectivity", {})],
    }  # fmt: skip


def _of_the_steady_ones(document: CaseDocument, fault: dict[str, Any]) -> dict[str, list[Request]]:
    limits = {"v_min_pu": 0.9, "v_max_pu": 1.1}
    return {
        "pflow of a shared slack": [("run_pflow", {"distributed_slack": True})],
        "dc pflow": [("run_dcpf", {})],
        "dc opf": [("run_opf", {"network_model": "dc", **limits})],
        "ac opf": [("run_opf", {"network_model": "ac", **limits})],
        **{f"matrix {kind}": [("network_matrix", {"kind": kind})] for kind in ("ptdf", "lodf", "ybus", "incidence")},
    }


def _of_pandapower(document: CaseDocument, fault: dict[str, Any]) -> dict[str, list[Request]]:
    return {
        **_of_the_steady_ones(document, fault),
        "short circuit": [("run_short_circuit", {"rated_power_factor": 0.85})],
    }


def _of_veragrid(document: CaseDocument, fault: dict[str, Any]) -> dict[str, list[Request]]:
    return {
        **_of_the_steady_ones(document, fault),
        "short circuit": [("run_short_circuit", {})],
        "eig": [("run_eig", {})],
        "tds": [("run_tds", {"t_end": 0.5, "step": 0.01, "disturbances": [fault]})],
    }


def _of_sienna(document: CaseDocument, fault: dict[str, Any]) -> dict[str, list[Request]]:
    # The server solves the power flow a dynamic analysis starts from, with the settings asked for.
    start: Request = ("run_pflow", {})
    acting: Request = ("go_through", {"disturbances": [fault]})
    run = {"tf": 0.5, "h": 0.01}
    return {
        "dc pflow": [("run_pflow", {"method": "dc"})],
        "pflow of another method": [("run_pflow", {"method": "trust_region"})],
        "eig": [start, ("run_eig", {})],
        "init": [start, acting, ("init_tds", {})],
        "tds": [start, acting, ("run_tds", run)],
        "tds of another load model": [start, acting, ("run_tds", {**run, "load_model": "as-case"})],
        **{f"dispatch {model}": [("run_dispatch", {"network_model": model})] for model in ("copperplate", "dc", "ac")},
    }


_OF: Mapping[str, Callable[[CaseDocument, dict[str, Any]], dict[str, list[Request]]]] = {
    "andes": _of_andes,
    "sienna": _of_sienna,
    "pandapower": _of_pandapower,
    "veragrid": _of_veragrid,
}


def answer(engine: str, state: Any, requests: list[Request]) -> Any:
    """What the last of ``requests`` answers, as JSON has it, or the refusal in words."""
    try:
        for op, args in requests:
            told = _ask(engine, state, op, copy.deepcopy(args))
    except Exception as exc:  # noqa: BLE001 - a refusal is an answer too, and the same one after the rest
        return f"{type(exc).__name__}: {exc}"
    return json.loads(json.dumps(told, default=lambda one: one.tolist() if hasattr(one, "tolist") else str(one)))


def _ask(engine: str, state: Any, op: str, args: dict[str, Any]) -> Any:
    if op == "run_routine":
        return run_routine(engine, state, args)
    if engine == "andes":
        if op == "run_tds":
            return worker._handle_run_tds(state, args, threading.Event())  # noqa: SLF001
        return worker.HANDLERS[op](state, args)
    if engine == "sienna":
        from tensa.engines.sienna.runtime import sienna_runtime

        return sienna_runtime().dispatch(state, op, args, threading.Event(), None, None)
    return RUNTIMES[engine]().dispatch(state, op, args, threading.Event(), None, None)


def differences(first: Any, later: Any, at: str = "") -> list[tuple[str, Any, Any]]:
    """Where two answers differ, but for how long the run took. Two solves of one matrix may round
    apart, so numbers are the same within a part in a million of themselves or a billionth."""
    if isinstance(first, dict) and isinstance(later, dict):
        return [
            found
            for name in {**first, **later}
            if not any(word in name for word in _CLOCK)
            for found in differences(first.get(name), later.get(name), f"{at}/{name}")
        ]
    if isinstance(first, list) and isinstance(later, list) and len(first) == len(later):
        pairs = enumerate(zip(first, later, strict=True))
        return [found for place, (a, b) in pairs for found in differences(a, b, f"{at}/{place}")]
    if isinstance(first, float) and isinstance(later, float):
        same = math.isclose(first, later, rel_tol=1e-6, abs_tol=1e-9) or (math.isnan(first) and math.isnan(later))
        return [] if same else [(at, first, later)]
    return [] if first == later else [(at, first, later)]
