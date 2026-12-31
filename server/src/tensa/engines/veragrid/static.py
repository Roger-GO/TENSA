"""VeraGrid's steady-state studies, answered in TENSA keys and ANDES units."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

import numpy as np

from tensa.core.errors import AndesAppError, ElementValidationError
from tensa.engines.case_doc import CaseDocument
from tensa.engines.costs import dispatch_cost
from tensa.engines.distributed_slack import islands, share_the_slack
from tensa.engines.loading import loading_pct
from tensa.engines.matrix_answer import (
    SEVERAL_REFERENCES,
    check_kind,
    check_size,
    matrix_answer,
    without_another_way,
)
from tensa.engines.reactive_split import split_evenly
from tensa.engines.veragrid import cost_pieces as pieces
from tensa.engines.veragrid.build import quadratic_curve
from tensa.engines.veragrid.grid import draw_at_one_per_unit, drop_empty_references
from tensa.engines.veragrid.keymap import KeyMap
from tensa.engines.veragrid.sequence import (
    LOADS_IN_A_FAULT,
    add_companions,
    no_fault_current,
    set_machines,
)
from tensa.engines.voltage_limits import opf_voltage_limits
from tensa.engines.zero_sequence import POWER_FLOW_FAULT, UNFED, fed_buses

# Below this, in MW, a slack variable of the linear OPF is the solver's rounding.
_OPF_SLACK_MW = 1e-3

#: The solution methods VeraGrid's power flow has, by the name of its ``SolverType``.
#: The others of that enumeration raise in a power flow (``NR_PC``, ``Decoupled_LU``,
#: ``GN``, ``CONTINUATION_NR``, ``BFS`` and its relations).
_SOLVERS = {
    "newton": "NR",
    "iwamoto": "IWAMOTO",
    "levenberg_marquardt": "LM",
    "powell_dog_leg": "PowellDogLeg",
    "fast_decoupled": "FASTDECOUPLED",
    "gauss_seidel": "GAUSS",
    "holomorphic_embedding": "HELM",
    "linear_ac": "LACPF",
}


def newton_options(**settings: Any) -> Any:
    """Newton's power flow and no other method, for ``vg.power_flow``.

    By default VeraGrid goes on to other methods when one fails, the last of them the linear
    one, whose voltages it then answers as those of a converged power flow.
    """
    import VeraGridEngine as vg

    return vg.PowerFlowOptions(
        solver_type=vg.SolverType.NR, retry_with_other_methods=False, **settings
    )


def _positions(devices: list[Any], mapping: dict[str, Any]) -> list[str]:
    """Keys in a VeraGrid result array's order, matched by object identity."""
    by_identity = {id(device): key for key, device in mapping.items()}
    try:
        return [by_identity[id(device)] for device in devices]
    except KeyError as exc:
        raise AndesAppError("a VeraGrid result names a device outside the loaded grid") from exc


def _key_map(keys: KeyMap) -> dict[str, dict[str, str]]:
    return {
        "bus": {key: key for key in keys.buses},
        "line": {key: key for key in keys.branches},
        "generator": {key: key for key in keys.generators},
        "load": {key: key for key in keys.loads},
        "shunt": {key: key for key in keys.shunts},
    }


def _rate(branch: Any) -> float | None:
    rate = float(getattr(branch, "rate", 0.0) or 0.0)
    return rate if rate > 0 else None


def _branch_flows(grid: Any, keys: KeyMap, sf: Any, st: Any) -> dict[str, Any]:
    branches = grid.get_branches()
    branch_keys = _positions(branches, keys.branches)
    flows: dict[str, Any] = {}
    for index, (key, branch) in enumerate(zip(branch_keys, branches, strict=True)):
        from_power = complex(sf[index])
        to_power = complex(st[index])
        rate = _rate(branch)
        flows[key] = {
            "p": from_power.real,
            "q": from_power.imag,
            "from_idx": str(_number(branch.bus_from)),
            "to_idx": str(_number(branch.bus_to)),
            "p_to": to_power.real,
            "q_to": to_power.imag,
            "loss": (from_power + to_power).real,
            "rate_a": rate,
            "loading_pct": loading_pct(
                rate, from_power.real, from_power.imag, to_power.real, to_power.imag
            ),
        }
    return flows


def _number(bus: Any) -> int:
    """The bus number VeraGrid keeps as the code of a bus."""
    return int(str(bus.code))


def case_angles(grid: Any, document: CaseDocument, voltage: Any) -> list[float]:
    """The bus angles in radians, with each island's reference where the case has it.

    VeraGrid puts the reference of an island at zero, whatever angle the case gives it.
    """
    angles = np.angle(np.asarray(voltage))
    place = {id(bus): i for i, bus in enumerate(grid.buses)}
    island = list(range(len(grid.buses)))

    def root(i: int) -> int:
        while island[i] != i:
            island[i] = island[island[i]]
            i = island[i]
        return i

    for branch in grid.get_branches():
        if branch.active and branch.bus_from.active and branch.bus_to.active:
            island[root(place[id(branch.bus_from)])] = root(place[id(branch.bus_to)])
    given = {
        str(bus.number): math.radians(bus.angle_deg or 0.0)
        for bus in document.buses
        if bus.type == "ref"
    }
    for record in document.generators:
        # The angle a unit holds goes before the one its bus happens to have.
        if record.in_service and record.angle_set_deg is not None and str(record.bus) in given:
            given[str(record.bus)] = math.radians(record.angle_set_deg)
    shift: dict[int, float] = {}
    for i, bus in enumerate(grid.buses):
        if str(bus.code) in given:
            shift.setdefault(root(i), given[str(bus.code)] - float(angles[i]))
    return [float(angle) + shift.get(root(i), 0.0) for i, angle in enumerate(angles)]


def _load_power(load: Any, size: float) -> complex:
    """What a load takes at a voltage of ``size`` pu, in MW and MVAr: its constant power,
    current and admittance parts, and nothing at a bus without a voltage."""
    if not load.active or size <= 0.0:
        return 0j
    return (
        complex(float(load.P), float(load.Q))
        + size * complex(float(load.Ir), -float(load.Ii))
        + size**2 * complex(float(load.G), -float(load.B))
    )


def _shunt_powers(grid: Any, magnitude: dict[int, float], *, dc: bool) -> dict[int, complex]:
    """What the shunts of each bus take, by the identity of the bus, in MW and MVAr.

    With DC equations every voltage is 1 pu and none has a reactive power.
    """
    taken: dict[int, complex] = {}
    # Those a branch has at one of its ends are in the grid and not among the keys.
    for shunt in grid.get_shunts():
        if shunt.active:
            square = magnitude[id(shunt.bus)] ** 2
            taken[id(shunt.bus)] = taken.get(id(shunt.bus), 0j) + square * complex(
                float(shunt.G), 0.0 if dc else -float(shunt.B)
            )
    return taken


def _bus_generation(
    grid: Any,
    keys: KeyMap,
    flows: dict[str, Any],
    shunts: dict[int, complex],
    magnitude: dict[int, float],
) -> dict[int, complex]:
    """What is generated at each bus: what leaves it on the branches and is taken there.

    It is read off the branch flows, because VeraGrid's own bus injection counts a shunt
    in the AC power flow and not in the DC one.
    """
    total = {id(bus): shunts.get(id(bus), 0j) for bus in grid.buses}
    for key, branch in keys.branches.items():
        flow = flows[key]
        total[id(branch.bus_from)] += complex(flow["p"], flow["q"] or 0.0)
        total[id(branch.bus_to)] += complex(flow["p_to"], flow["q_to"] or 0.0)
    for load in keys.loads.values():
        total[id(load.bus)] += _load_power(load, magnitude[id(load.bus)])
    return total


def _over(
    shared: list[str], total: float, given: dict[str, float], wanted: dict[str, float]
) -> list[float]:
    """The output of each unit of a bus that gives ``total``: as ``given`` for those that are not
    ``shared``, and the rest over the others, ``wanted`` and an equal part of what is left."""
    fixed = {key: value for key, value in given.items() if key not in shared}
    split = split_evenly(total - sum(fixed.values()), [wanted[key] for key in shared])
    own = fixed | dict(zip(shared, split, strict=True))
    return [own[key] for key in given]


def _generator_outputs(
    keys: KeyMap,
    document: CaseDocument,
    generation: dict[int, complex],
    magnitude: dict[int, float],
    *,
    dc: bool,
    own_q: dict[str, float] | None,
) -> tuple[dict[str, Any], dict[str, float]]:
    """Each unit's output: the bus's total over its units, by ``reactive_split``'s rule.

    A unit that holds no voltage gives what it is set to, and those that hold the voltage of its
    bus share the rest. Away from a reference bus every active power is the scheduled one. ``own_q``
    is VeraGrid's own reactive power of every unit, for a run that holds them to their limits.

    ``generation`` is by bus number. The bus of a unit is the one the case names: the unit itself
    may stand behind a breaker a study put there, on a bus that is not of the case.
    """
    reference = {bus.number for bus in document.buses if bus.type == "ref"}
    records = {record.key: record for record in document.generators}
    at_bus: dict[int, list[str]] = {}
    for key, unit in keys.generators.items():
        if unit.active:
            at_bus.setdefault(records[key].bus, []).append(key)
    outputs: dict[str, Any] = {}
    totals = {"p": 0.0, "q": 0.0, "slack_p": 0.0, "slack_q": 0.0}
    for bus, unit_keys in at_bus.items():
        is_reference = bus in reference
        holding = [key for key in unit_keys if keys.generators[key].is_controlled]
        shared = holding or unit_keys

        scheduled = {key: float(keys.generators[key].P) for key in unit_keys}
        active = (
            _over(shared, generation[bus].real, scheduled, scheduled)
            if is_reference
            else [*scheduled.values()]
        )
        if own_q is not None:
            reactive = [own_q[key] for key in unit_keys]
        else:
            reactive = _over(
                shared,
                generation[bus].imag,
                {key: float(keys.generators[key].Q) for key in unit_keys},
                {key: float(records[key].q_mvar or 0.0) for key in unit_keys},
            )
        for key, p, q in zip(unit_keys, active, reactive, strict=True):
            outputs[key] = {"p": p, "q": None if dc else q}
        totals["p"] += sum(active)
        totals["q"] += sum(reactive)
        if is_reference:
            meeting = [key in shared for key in unit_keys]
            totals["slack_p"] += sum(p for p, meets in zip(active, meeting, strict=True) if meets)
            totals["slack_q"] += sum(q for q, meets in zip(reactive, meeting, strict=True) if meets)
    answer: dict[str, Any] = {}
    for key, unit in keys.generators.items():
        output = outputs.get(key, {"p": 0.0, "q": None if dc else 0.0})
        answer[key] = {
            **output,
            "v": magnitude[id(unit.bus)],
            "bus": records[key].bus,
            "q_min": float(unit.Qmin),
            "q_max": float(unit.Qmax),
        }
    return answer, totals


def give_units_their_share(
    grid: Any, keys: KeyMap, document: CaseDocument, solved: Any
) -> None:
    """Set the power of each unit in a solved power flow to what the answer of one says it is.

    VeraGrid has a rule of its own for the reactive power of several units at a bus, and a
    dynamic run starts each machine from the power it finds here: without this the machines
    of such a bus started from another operating point than the power flow shows. The total of a
    bus stays as it was solved.
    """
    units = grid.get_generators()
    place = {id(unit): i for i, unit in enumerate(units)}
    bus_of = {record.key: record.bus for record in document.generators}
    total: dict[int, complex] = {}
    for key, unit in keys.generators.items():
        if unit.active:
            i = place[id(unit)]
            total[bus_of[key]] = total.get(bus_of[key], 0j) + complex(
                solved.gen_p[i], solved.gen_q[i]
            )
    ours = {id(unit) for unit in keys.generators.values() if unit.active}
    held = {id(unit.bus) for unit in units if unit.active and id(unit) not in ours}
    outputs, _ = _generator_outputs(
        keys, document, total, {id(unit.bus): 1.0 for unit in units}, dc=False, own_q=None
    )
    for key, unit in keys.generators.items():
        # A bus that also holds a unit the case does not name keeps VeraGrid's own split.
        if unit.active and id(unit.bus) not in held:
            solved.gen_p[place[id(unit)]] = outputs[key]["p"]
            solved.gen_q[place[id(unit)]] = outputs[key]["q"]


def _loads(keys: KeyMap, magnitude: dict[int, float], *, dc: bool) -> dict[str, Any]:
    answer: dict[str, Any] = {}
    for key, load in keys.loads.items():
        taken = _load_power(load, magnitude[id(load.bus)])
        answer[key] = {
            "p": taken.real,
            "q": None if dc else taken.imag,
            "bus": _number(load.bus),
        }
    return answer


def _pflow_answer(
    grid: Any,
    keys: KeyMap,
    document: CaseDocument,
    result: Any,
    flows: dict[str, Any],
    *,
    dc: bool,
    own_q: dict[str, float] | None = None,
) -> dict[str, Any]:
    """The fields of ``PflowResult`` a solved AC or DC power flow has in common."""
    voltage = np.asarray(result.voltage)
    magnitude = {
        id(bus): 1.0 if dc else abs(complex(voltage[i])) for i, bus in enumerate(grid.buses)
    }
    bus_keys = _positions(grid.buses, keys.buses)
    # A dead bus has a voltage of 1 pu in the answer of the DC equations, and nothing is drawn there.
    drawing = {
        id(bus): size if abs(complex(voltage[i])) > 0.0 else 0.0
        for i, (bus, size) in enumerate(zip(grid.buses, magnitude.values(), strict=True))
    }
    shunts = _shunt_powers(grid, drawing, dc=dc)
    drawn = _bus_generation(grid, keys, flows, shunts, magnitude)
    generation = {_number(bus): drawn[id(bus)] for bus in grid.buses if id(bus) in drawn}
    outputs, totals = _generator_outputs(
        keys, document, generation, magnitude, dc=dc, own_q=own_q
    )
    loads = _loads(keys, magnitude, dc=dc)
    shunt_total = sum(shunts.values(), 0j)
    summary: dict[str, Any] = {
        "generation_p": totals["p"],
        "generation_q": totals["q"],
        "load_p": sum(load["p"] for load in loads.values()),
        "load_q": sum(load["q"] or 0.0 for load in loads.values()),
        "shunt_p": shunt_total.real,
        "shunt_q": shunt_total.imag,
        "loss_p": sum(flow["loss"] for flow in flows.values()),
        "loss_q": sum((flow["q"] or 0.0) + (flow["q_to"] or 0.0) for flow in flows.values()),
        "slack_p": totals["slack_p"],
        "slack_q": totals["slack_q"],
    }
    if dc:
        for name in ("generation_q", "load_q", "shunt_q", "loss_q", "slack_q"):
            summary[name] = None
    return {
        "bus_voltages": {
            key: magnitude[id(bus)] for key, bus in zip(bus_keys, grid.buses, strict=True) if bus.active
        },
        "bus_angles": {
            key: angle
            for key, bus, angle in zip(
                bus_keys, grid.buses, case_angles(grid, document, voltage), strict=True
            )
            if bus.active
        },
        "line_flows": flows,
        "generator_outputs": outputs,
        "load_consumption": loads,
        "settings": None,
        "summary": summary,
        "keys": _key_map(keys),
    }


def _solve(grid: Any, options: Any) -> Any:
    """VeraGrid's power flow, with no power from a reference bus that has no unit."""
    import VeraGridEngine as vg

    dropped = drop_empty_references(grid)
    try:
        return vg.power_flow(grid, options)
    finally:
        for bus in dropped:
            bus.is_slack = True


def islands_without_reference(document: CaseDocument) -> list[str]:
    """A note for each part of the case whose balance a unit away from a reference meets."""
    records = {bus.number: bus for bus in document.buses}
    running = {unit.bus for unit in document.generators if unit.in_service}
    part = islands(document)
    with_reference = {
        part[number] for number, bus in records.items() if bus.type == "ref" and number in running
    }
    carried: dict[int, str] = {}
    for unit in document.generators:
        bus = records[unit.bus]
        if (
            unit.in_service
            and bus.in_service
            and bus.type == "pv"
            and part[unit.bus] not in with_reference
        ):
            carried.setdefault(part[unit.bus], bus.key)
    return [
        f"The island of {key} has no reference bus with a unit in service: VeraGrid lets a "
        "unit there that holds a voltage meet its balance."
        for key in carried.values()
    ]


def run_pflow(
    grid: Any,
    keys: KeyMap,
    document: CaseDocument,
    *,
    tolerance: float | None = None,
    max_iterations: int | None = None,
    enforce_q_limits: bool = False,
    method: str | None = None,
    distributed_slack: bool = False,
) -> dict[str, Any]:
    """Solve the AC power flow by the method asked for, and by no other."""
    if distributed_slack:
        units = [(key, unit) for key, unit in keys.generators.items() if unit.active]
        before = {key: float(unit.P) for key, unit in units}

        def solve(schedule: Mapping[str, float]) -> dict[str, Any]:
            for key, unit in units:
                unit.P = schedule[key]
            return run_pflow(
                grid,
                keys,
                document,
                tolerance=tolerance,
                max_iterations=max_iterations,
                enforce_q_limits=enforce_q_limits,
                method=method,
            )

        try:
            return share_the_slack(document, solve)
        finally:
            for key, unit in units:
                unit.P = before[key]

    import VeraGridEngine as vg

    name = method or "newton"
    if name not in _SOLVERS:
        raise ElementValidationError(
            f"unknown VeraGrid power-flow method {name!r}; choose one of " + ", ".join(_SOLVERS)
        )
    if name == "linear_ac" and enforce_q_limits:
        raise ElementValidationError(
            "the linear AC power flow is one step without a reactive power to hold to a limit; "
            "choose another method or leave enforce_q_limits off"
        )
    kwargs: dict[str, Any] = {
        "solver_type": getattr(vg.SolverType, _SOLVERS[name]),
        # Off, or a method that fails would be answered for by another.
        "retry_with_other_methods": False,
        "control_q": enforce_q_limits,
    }
    if tolerance is not None:
        kwargs["tolerance"] = tolerance
    if max_iterations is not None:
        kwargs["max_iter"] = max_iterations
    result = _solve(grid, vg.PowerFlowOptions(**kwargs))
    converged = bool(result.converged)
    if not converged:
        return {
            "converged": False,
            "iterations": int(result.iterations),
            "mismatch": float(result.error),
            "bus_voltages": {},
            "bus_angles": {},
            "line_flows": {},
            "generator_outputs": {},
            "load_consumption": {},
            "settings": None,
            "summary": None,
            "keys": {},
            "message": (
                f"the VeraGrid power flow did not converge after {int(result.iterations)} "
                f"iterations; its final mismatch is {float(result.error)}"
            ),
        }
    own_q = None
    if enforce_q_limits:
        names = _positions(grid.get_generators(), keys.generators)
        own_q = {key: float(result.gen_q[i]) for i, key in enumerate(names)}
    flows = _branch_flows(grid, keys, result.Sf, result.St)
    return {
        "converged": True,
        "iterations": int(result.iterations),
        "mismatch": float(result.error),
        **_pflow_answer(grid, keys, document, result, flows, dc=False, own_q=own_q),
        "notes": [
            *islands_without_reference(document),
            *(
                [
                    "The linear AC method solves the equations linearised around the flat "
                    "start, so its voltages and flows are an approximation."
                ]
                if name == "linear_ac"
                else []
            ),
        ],
    }


def run_dcpf(grid: Any, keys: KeyMap, document: CaseDocument) -> dict[str, Any]:
    """Solve VeraGrid's linear DC flow; reactive quantities are null, not zero.

    The linear solver of its power flow is used, because the result of its linear study
    (``linear_power_flow``) holds no bus angles.
    """
    import VeraGridEngine as vg

    _drawn, back = draw_at_one_per_unit(grid)
    try:
        result = _solve(grid, vg.PowerFlowOptions(solver_type=vg.SolverType.Linear))
    finally:
        back()
    branch_keys = _positions(grid.get_branches(), keys.branches)
    flows: dict[str, Any] = {}
    for i, (key, branch) in enumerate(zip(branch_keys, grid.get_branches(), strict=True)):
        p = float(np.real(result.Sf[i]))
        rate = _rate(branch)
        flows[key] = {
            "p": p,
            "q": None,
            "from_idx": str(_number(branch.bus_from)),
            "to_idx": str(_number(branch.bus_to)),
            "p_to": -p,
            "q_to": None,
            "loss": 0.0,
            "rate_a": rate,
            "loading_pct": loading_pct(rate, p, None, -p, None),
        }
    return {
        "converged": True,
        "iterations": 1,
        "mismatch": 0.0,
        **_pflow_answer(grid, keys, document, result, flows, dc=True),
    }


# The least a MWh of load not served is taken to cost, which is VeraGrid's own value.
_UNSERVED_USD_MWH = 1200.0
#: Where VeraGrid's interior-point method stops, in place of its own 1e-4: the first where it
#: gets there. At the second it can leave a third of a MVA over at a bus and cost 0.15 % more
#: than the least, but there are large networks where it does not get past it.
OPF_TOLERANCES = (1e-10, 1e-6)
OPF_ITERATIONS = 200


#: What a MWh over a rating costs, in MWh of load not served: a MW less on a branch can take
#: many MW of load at a bus far from it, and a rating is the last to give way.
OVERLOAD_TIMES = 100.0


def _put_costs(document: CaseDocument, keys: KeyMap) -> bool:
    """Give the generators the case's costs, and say whether any is quadratic.

    A curve VeraGrid cannot hold is refused, and so is a unit without one, which VeraGrid would
    dispatch at the 1 $/MWh it gives a new unit. The DC optimal power flow may leave load unserved
    and overload a branch, each at a price; both are put above what any unit costs, or a dear
    unit would stand still while a branch is past its rating.
    """
    quadratic = False
    dearest = 0.0
    for record in document.generators:
        cost = record.op.cost if record.op is not None else None
        unit = keys.generators[record.key]
        if not record.in_service:
            continue
        if cost is None:
            if unit.active and unit.bus.active:
                raise ElementValidationError(
                    f"generator {record.key} is in service but has no cost, which an optimal "
                    "power flow needs"
                )
            continue
        curve = quadratic_curve(record)
        if curve is None:
            raise AndesAppError(
                f"generator {record.key} has a cost that is not a polynomial of degree 2 or "
                "less, which is what VeraGrid's optimal power flow takes"
            )
        unit.Cost2, unit.Cost, unit.Cost0 = curve
        quadratic = quadratic or curve[0] != 0.0
        for limit in (record.op.p_min_mw, record.op.p_max_mw) if record.op is not None else ():
            dearest = max(dearest, abs(2.0 * curve[0] * (limit or 0.0) + curve[1]))
    unserved = max(_UNSERVED_USD_MWH, 10.0 * dearest)
    for load in (*keys.loads.values(), *keys.drawn):
        load.Cost = unserved
    for branch in keys.branches.values():
        branch.Cost = OVERLOAD_TIMES * unserved
    return quadratic


def beyond_the_limits(unserved_mw: float, overload_mw: float) -> str | None:
    """What a DC dispatch has to give up where the limits leave no solution; None where it has one."""
    if unserved_mw > _OPF_SLACK_MW:
        return f"{unserved_mw:.4g} MW of load cannot be served"
    if overload_mw > _OPF_SLACK_MW:
        return f"a branch would be over its rating by {overload_mw:.4g} MW"
    return None


def drop_idle_branches(grid: Any) -> None:
    """Take the branches that carry nothing off a grid that an AC optimal power flow gets.

    VeraGrid 7.0.4 hands its solver the whole network where all buses hang together, and the
    solver lets a branch that is out of service carry power.
    """
    for branch in list(grid.get_branches()):
        if not (branch.active and branch.bus_from.active and branch.bus_to.active):
            grid.delete_element(branch)


def run_opf(
    grid: Any,
    keys: KeyMap,
    document: CaseDocument,
    *,
    network_model: str,
    v_min_pu: float | None = None,
    v_max_pu: float | None = None,
    quadratic_costs: bool = True,
    cost_pieces: int | None = None,
    losses: bool = False,
    tolerance: float | None = None,
    max_iterations: int = OPF_ITERATIONS,
) -> dict[str, Any]:
    """Run the requested OPF. The cost is worked out from the case's own curves.

    A quadratic cost is one in the DC model too, unless ``cost_pieces`` asks for so many
    straight pieces. A case that cannot serve its loads within the ratings has no solution:
    VeraGrid would leave load out or pass a rating at a price.

    VeraGrid's linear OPF answers in MW and its AC one in per unit of the system base.
    """
    import VeraGridEngine as vg

    if network_model not in ("dc", "ac"):
        raise AndesAppError("network_model must be 'dc' or 'ac'")
    quadratic = _put_costs(document, keys)
    notes: list[str] = []
    dc = network_model == "dc"
    lacking: str | None = None
    if dc:
        options = vg.OptimalPowerFlowOptions(
            solver=vg.SolverType.LINEAR_OPF,
            quadratic_costs=quadratic and quadratic_costs, add_losses_approximation=losses
        )

        def solve() -> Any:
            return vg.linear_opf(grid, scn_idx=0, options=options)

        if cost_pieces is None:
            result = pieces.at_least_cost(
                solve,
                lambda found: found.generator_power[None, :] if bool(found.converged) else None,
            )
        else:
            with pieces.cost_pieces(cost_pieces):
                result = solve()
        active, reactive = np.asarray(result.generator_power), None
        s_from = np.real(result.Sf) + 0j
        s_to, prices = -s_from, result.bus_shadow_prices
        if quadratic:
            notes.append(
                pieces.pieces_note(cost_pieces)
                if quadratic_costs
                else "Only the linear part of each cost decided the dispatch and the prices, so "
                "it can cost more than the least there is. The cost given has the whole curves."
            )
        shed = float(np.sum(np.abs(np.asarray(result.load_shedding))))
        over = float(np.max(np.abs(np.asarray(result.overloads)), initial=0.0))
        lacking = beyond_the_limits(shed, over)
    else:
        limits, notes = opf_voltage_limits(document, v_min_pu, v_max_pu)
        for bus in document.buses:
            device = keys.buses[bus.key]
            device.Vmin, device.Vmax = limits[bus.number]
        drop_idle_branches(grid)
        tried = OPF_TOLERANCES if tolerance is None else (tolerance,)
        for limit in tried:
            try:
                result = vg.nonlinear_opf(
                    grid,
                    scn_idx=0,
                    opf_options=vg.OptimalPowerFlowOptions(
                        ips_tolerance=limit, ips_iterations=max_iterations
                    ),
                )
            except (ValueError, ArithmeticError, RuntimeError):
                # What it ends in where it has no solution, or none as near as this.
                if limit == tried[-1]:
                    raise
                continue
            if bool(result.converged):
                break
        if bool(result.converged) and limit != tried[0]:
            notes.append(
                f"VeraGrid's solver got no nearer than {limit:g} pu, so the powers can be a little "
                "out of balance and the cost a little more than the least there is."
            )
        base = float(grid.Sbase)
        active, reactive = np.asarray(result.Pg) * base, np.asarray(result.Qg) * base
        s_from, s_to = np.asarray(result.Sf) * base, np.asarray(result.St) * base
        prices = result.lam_p
    if lacking is not None or not bool(result.converged):
        return {
            "converged": False,
            "status": "not converged" if lacking is None else f"no solution within the limits: {lacking}",
            "objective_usd_h": None,
            "network_model": network_model,
            "generators": [],
            "buses": [],
            "branches": [],
            "notes": notes,
        }
    generator_keys = _positions(grid.get_generators(), keys.generators)
    voltage = np.asarray(result.voltage)
    branches = grid.get_branches()
    branch_keys = _positions(branches, keys.branches)
    angles = case_angles(grid, document, voltage)
    dispatch = {key: float(active[i]) for i, key in enumerate(generator_keys)}
    return {
        "converged": True,
        "status": "converged",
        "objective_usd_h": dispatch_cost(document, dispatch),
        "network_model": network_model,
        "generators": [
            {
                "key": key,
                "p_mw": dispatch[key],
                "q_mvar": None if reactive is None else float(reactive[i]),
            }
            for i, key in enumerate(generator_keys)
        ],
        "buses": [
            {
                "key": key,
                "v_pu": 1.0 if dc else abs(complex(voltage[i])),
                "angle_rad": angles[i],
                "price_usd_mwh": float(prices[i]),
            }
            for i, key in enumerate(_positions(grid.buses, keys.buses))
        ],
        "branches": [
            {
                "key": key,
                "p_from_mw": float(s_from[i].real),
                "loading_pct": loading_pct(
                    _rate(branches[i]),
                    float(s_from[i].real),
                    float(s_from[i].imag),
                    float(s_to[i].real),
                    float(s_to[i].imag),
                ),
            }
            for i, key in enumerate(branch_keys)
        ]
        + [
            {
                "key": key,
                "p_from_mw": 0.0,
                "loading_pct": loading_pct(_rate(branch), 0.0, 0.0, 0.0, 0.0),
            }
            for key, branch in keys.branches.items()
            if key not in branch_keys
        ],
        "notes": notes,
    }


def fault_driver(
    grid: Any,
    keys: KeyMap,
    document: CaseDocument,
    buses: list[str],
    *,
    r_fault_pu: float = 0.0,
    x_fault_pu: float = 0.0,
) -> Any | None:
    """VeraGrid's solved study of a three-phase fault at each of ``buses``, a column each.

    ``None`` where the power flow the faults start from has no solution.
    """
    import VeraGridEngine as vg
    from VeraGridEngine.Devices.Events.short_cirtcuit_event import ShortCircuitEvent
    from VeraGridEngine.enumerations import MethodShortCircuit, PhasesShortCircuit
    from VeraGridEngine.Simulations.ShortCircuitStudies.short_circuit_driver import (
        ShortCircuitDriver,
        ShortCircuitOptions,
    )

    set_machines(document, keys, None, float(grid.Sbase))
    add_companions(grid, [keys.buses[key] for key in buses if keys.buses[key].active])
    options = newton_options()
    solved = vg.power_flow(grid, options)
    if not solved.converged:
        return None
    # One event is one fault of its own: they come back as columns, in this order.
    for event in list(grid.short_circuit_event):
        grid.delete_short_circuit_event(event)
    for key in buses:
        grid.add_short_circuit_event(
            ShortCircuitEvent(
                device=keys.buses[key],
                fault_type=vg.FaultType.LLL,
                method=MethodShortCircuit.sequences,
                phases=PhasesShortCircuit.abc,
                r_fault=r_fault_pu,
                x_fault=x_fault_pu,
            )
        )
    driver = ShortCircuitDriver(
        grid=grid,
        options=ShortCircuitOptions(),
        pf_options=options,
        pf_results=solved,
        pf_results3ph=None,
    )
    driver.run()
    return driver


def solve_faults(
    grid: Any,
    keys: KeyMap,
    document: CaseDocument,
    buses: list[str],
    *,
    r_fault_pu: float = 0.0,
    x_fault_pu: float = 0.0,
) -> Any | None:
    """The results of ``fault_driver`` alone."""
    driver = fault_driver(
        grid, keys, document, buses, r_fault_pu=r_fault_pu, x_fault_pu=x_fault_pu
    )
    return None if driver is None else driver.results


def run_short_circuit(
    grid: Any,
    keys: KeyMap,
    document: CaseDocument,
    *,
    buses: list[str] | None = None,
    r_fault_pu: float = 0.0,
    x_fault_pu: float = 0.0,
) -> dict[str, Any]:
    """Solve a three-phase fault at each requested bus from the solved power flow."""
    selected = buses if buses else list(keys.buses)
    unknown = [key for key in selected if key not in keys.buses]
    if unknown:
        raise AndesAppError(f"unknown short-circuit bus key {unknown[0]}")
    fed = fed_buses(document)
    numbers = {bus.key: bus.number for bus in document.buses}
    live = [key for key in selected if numbers[key] in fed]
    driver = fault_driver(
        grid, keys, document, live, r_fault_pu=r_fault_pu, x_fault_pu=x_fault_pu
    )
    if driver is None:
        return {
            "converged": False,
            "fault_type": "three_phase",
            "method": _FAULT_METHOD,
            "prefault": "power flow",
            "buses": [],
            "notes": no_fault_current(document),
            "message": "the power flow before the fault did not converge, so there is no "
            "fault current",
        }
    currents = np.abs(np.asarray(driver.results.ICurrent))
    position = {id(bus): i for i, bus in enumerate(grid.buses)}
    answers: list[dict[str, Any]] = []
    for key in selected:
        if key not in live:
            answers.append({"key": key, "ik_ka": None, "sk_mva": None})
            continue
        column, bus = live.index(key), keys.buses[key]
        current_ka = float(currents[position[id(bus)], column])
        if not math.isfinite(current_ka) or current_ka == 0.0:
            raise AndesAppError(f"VeraGrid could not solve the three-phase fault at {key}")
        answers.append(
            {
                "key": key,
                "ik_ka": current_ka,
                "sk_mva": math.sqrt(3.0) * float(bus.Vnom) * current_ka,
            }
        )
    return {
        "fault_type": "three_phase",
        "method": _FAULT_METHOD,
        "prefault": "power flow",
        "buses": answers,
        "notes": [
            POWER_FLOW_FAULT,
            LOADS_IN_A_FAULT,
            *no_fault_current(document),
            *([] if len(live) == len(selected) else [UNFED]),
        ],
    }


_FAULT_METHOD = "three-phase fault on the solved power flow"


def network_matrix(
    grid: Any, keys: KeyMap, document: CaseDocument, kind: object
) -> dict[str, Any]:
    """One of the matrices VeraGrid has, in the shape every engine answers."""
    from scipy import sparse  # type: ignore[import-untyped]
    from VeraGridEngine.Compilers.circuit_to_data import compile_numerical_circuit_at

    name = check_kind(kind, "veragrid")
    check_size(document, name)
    circuit = compile_numerical_circuit_at(circuit=grid, scn_idx=0, t_idx=None)
    branches = circuit.passive_branch_data
    # VeraGrid makes these matrices for the network in service, one island at a time. Of a
    # whole case it counts the branches out of service in, so their rows are taken out here.
    alive = np.asarray(circuit.bus_data.active, dtype=bool)
    runs = np.asarray(branches.active, dtype=bool) & alive[branches.F] & alive[branches.T]
    in_service = sparse.diags(runs.astype(float))
    first, second = in_service @ branches.Cf, in_service @ branches.Ct
    if name in ("ptdf", "lodf"):
        solved = linear_factors(grid)
        matrix: Any = np.real(np.asarray(solved.PTDF if name == "ptdf" else solved.LODF))
        if name == "lodf":
            alone = without_another_way(np.real(np.asarray(solved.PTDF)), branches.F, branches.T)
            matrix[:, alone & runs] = np.nan
            np.fill_diagonal(matrix, -1.0)
    elif name in ("ybus", "yf", "yt"):
        made = circuit.get_admittance_matrices()
        yf, yt = in_service @ made.Yf, in_service @ made.Yt
        shunts = sparse.diags(circuit.get_Yshunt_bus_pu())
        matrix = {"ybus": first.T @ yf + second.T @ yt + shunts, "yf": yf, "yt": yt}[name]
    elif name in ("bbus", "bf"):
        flows = in_service @ circuit.get_linear_admittance_matrices().Bf
        matrix = flows if name == "bf" else (first - second).T @ flows
    elif name == "incidence":
        matrix = first - second
    else:
        matrix = circuit.compute_adjacency_matrix()
    return matrix_answer(
        document,
        name,
        matrix,
        bus_keys=_positions(grid.buses, keys.buses),
        branch_keys=_positions(grid.get_branches(), keys.branches),
    )


def linear_factors(grid: Any) -> Any:
    """VeraGrid's shift and outage factors, without its habit of taking those past 1.2 for zero.

    A network with a negative reactance, as the star of a three-winding transformer may have,
    does have such factors. A part with two reference buses is refused: VeraGrid answers it
    with zeros.
    """
    import VeraGridEngine as vg
    from VeraGridEngine.Compilers.circuit_to_data import compile_numerical_circuit_at

    circuit = compile_numerical_circuit_at(circuit=grid, scn_idx=0, t_idx=None)
    if any(len(part.get_simulation_indices().vd) > 1 for part in circuit.split_into_islands()):
        raise ElementValidationError(SEVERAL_REFERENCES)

    options = vg.LinearAnalysisOptions(distribute_slack=False, correct_values=False)
    return vg.linear_power_flow(grid, scn_idx=0, options=options)


__all__ = [
    "linear_factors",
    "network_matrix",
    "newton_options",
    "run_dcpf",
    "run_opf",
    "run_pflow",
    "run_short_circuit",
    "fault_driver",
    "solve_faults",
]
