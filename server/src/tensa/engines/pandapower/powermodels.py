"""The studies of the pandapower engine that PowerModels solves.

pandapower hands its optimisations beyond its own optimal power flow to PowerModels
through PandaModels, a Julia package that cannot be installed beside the ``juliacall``
TENSA pins. PowerModels itself is in the Julia project TENSA ships, so the studies go
there directly: pandapower's own converter (``convert_to_pm_structure``) turns the net
into PowerModels' data, ``TensaPowerModels.jl`` solves it, and the answer is read back
here by TENSA's keys.

The converter is run on a 1 MVA base, the one base it scales every quantity rightly on,
and its data is put on the case's base afterwards. The limits, the ratings and the costs
are the case document's: pandapower fills in its own where a case has none, and an
optimisation must not run into a limit nobody gave.
"""

from __future__ import annotations

import copy
import json
import logging
import math
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError, PowerModelsError
from tensa.engines.angle_limits import angle_limits
from tensa.engines.case_doc import GeneratorRecord
from tensa.engines.costs import convex_polynomial, convex_segments, dispatch_cost
from tensa.engines.loading import loading_pct
from tensa.engines.pandapower.network import BranchRow, BuiltNetwork, follow_the_case
from tensa.engines.sienna import environment
from tensa.engines.sienna.bridge import JuliaHost

#: The angle in degrees across a branch PowerModels' data is given when the case has no limit
#: for it, which is what its own data check gives.
ASSUMED_ANGLE_DEG = 60.0
# The equations in rectangular or lifted voltages bound the tangent of the angle between
# the two buses, so they take one short of a right angle only.
_LARGEST_ANGLE = math.radians(89.0)


class PowerModelsBridge(JuliaHost):
    """The Julia of a pandapower worker, with ``TensaPowerModels.jl`` in it."""

    engine = "pandapower"
    module = "TensaPowerModels"
    refusal = PowerModelsError

    def _module_path(self) -> Path:
        return environment.powermodels_module_path()

    def solve(self, request: dict[str, Any]) -> dict[str, Any]:
        """The answer of ``solve_json`` for one study."""
        self.start()
        text = json.dumps(request, allow_nan=False, default=_number)
        return self._json(self._call("solve_json", text))


def _number(value: Any) -> Any:
    """A numpy number as JSON takes it."""
    if hasattr(value, "item"):
        return value.item()
    raise TypeError(f"{type(value).__name__} is not JSON")


@cache
def _bridge() -> PowerModelsBridge:
    # One Julia a process, which starts at the first study that needs it.
    return PowerModelsBridge()


def solve(request: dict[str, Any]) -> dict[str, Any]:
    """Solve one study in this worker's Julia."""
    return _bridge().solve(request)


def named(keys: list[str]) -> str:
    """The first few of ``keys``, and how many more there are."""
    more = f" and {len(keys) - 5} more" if len(keys) > 5 else ""
    return ", ".join(keys[:5]) + more


def failure(ending: str, what: str) -> str:
    """Why a solve gave no answer, as a sentence. ``what`` is what was looked for."""
    return {
        "infeasible": f"no {what} keeps every limit of the case",
        "unbounded": f"the limits of the case leave the aim without a best {what}",
        "time_limit": f"the time ran out before a {what} was found",
    }.get(ending, f"the solver stopped without a {what}")


@dataclass(frozen=True)
class CandidateLink:
    """A branch that could be built, on the case's base."""

    from_bus: int
    to_bus: int
    x_pu: float
    r_pu: float
    b_pu: float
    rate_mva: float
    cost: float


@dataclass(frozen=True)
class AngleWindow:
    """What the angle across a branch is held to, in radians, and which ends the case gives."""

    low: float
    high: float
    low_given: bool = False
    high_given: bool = False


@dataclass
class Problem:
    """PowerModels' data of a case, and where each element of the case is in it."""

    built: BuiltNetwork
    data: dict[str, Any]
    buses: dict[str, int]
    generators: dict[str, int]
    branches: dict[str, int]
    # What the angles of an island are measured from, by PowerModels' bus.
    angle_offset: dict[int, float]
    notes: list[str] = field(default_factory=list)
    windows: dict[str, AngleWindow] = field(default_factory=dict)
    assumed_deg: float = ASSUMED_ANGLE_DEG

    @property
    def base(self) -> float:
        return self.built.base_mva

    def ratings(self) -> dict[str, float]:
        """The rating of every branch that has one, per unit, by PowerModels' index."""
        return {
            str(self.branches[row.key]): row.rate_a_mva / self.base
            for row in self.built.branches
            if row.key in self.branches and row.rate_a_mva
        }

    def generator_rows(self, solution: dict[str, Any]) -> list[dict[str, Any]]:
        """Key, scheduled output and solved output of every unit of the case, in MW and MVAr."""
        rows = []
        for row in self.built.generators:
            index = self.generators.get(row.key)
            found = {} if index is None else solution["gen"][str(index)]
            rows.append(
                {
                    "key": row.key,
                    "schedule_mw": row.p_mw if row.in_service else 0.0,
                    "p_mw": self._power(found.get("pg")) if found else 0.0,
                    "q_mvar": self._power(found.get("qg")) if found else 0.0,
                }
            )
        return rows

    def bus_rows(self, solution: dict[str, Any]) -> list[dict[str, Any]]:
        """Key, voltage and angle of every bus; null where the equations have none."""
        rows = []
        for bus in self.built.document.buses:
            index = self.buses.get(bus.key)
            found = {} if index is None else solution["bus"][str(index)]
            angle = found.get("va")
            rows.append(
                {
                    "key": bus.key,
                    "v_pu": found.get("vm"),
                    "angle_deg": None
                    if angle is None or index is None
                    else math.degrees(angle) + self.angle_offset[index],
                }
            )
        return rows

    def branch_rows(self, solution: dict[str, Any]) -> list[dict[str, Any]]:
        """Key, flow into the first end, loss and loading of every branch.

        A branch out of service, or in an island the study leaves out, carries nothing.
        """
        rows = []
        for row in self.built.branches:
            index = self.branches.get(row.key)
            if index is None:
                rows.append({"key": row.key, "p_mw": 0.0, "loss_mw": 0.0, "loading_pct": None})
                continue
            rows.append({"key": row.key, **self.flow(solution["branch"][str(index)], row.rate_a_mva)})
        return rows

    def flow(self, found: dict[str, Any], rate_mva: float | None) -> dict[str, Any]:
        """One branch of a solution, in MW and percent."""
        p, q, p_to, q_to = (self._power(found.get(name)) for name in ("pf", "qf", "pt", "qt"))
        if p_to is None and p is not None:
            p_to = -p
        return {
            "p_mw": p,
            "loss_mw": None if p is None or p_to is None else p + p_to,
            "loading_pct": loading_pct(rate_mva, p, q, p_to, q_to),
        }

    def _power(self, value: float | None) -> float | None:
        return None if value is None else value * self.base

    def cost_per_hour(self, outputs: dict[str, float]) -> float:
        """What the dispatch costs, on the curves of the case."""
        return dispatch_cost(
            self.built.document, {key: outputs[key] for key in self.generators}
        )


def _cost_data(generator: GeneratorRecord, base: float) -> dict[str, Any]:
    """A unit's cost curve as PowerModels has it, over the output per unit."""
    cost = None if generator.op is None else generator.op.cost
    if cost is None:
        raise ElementValidationError(f"{generator.key} has no cost curve, and this study needs one")
    if cost.kind == "polynomial":
        c2, c1, c0 = convex_polynomial(generator)
        return {"model": 2, "ncost": 3, "cost": [c2 * base * base, c1 * base, c0]}
    convex_segments(generator)
    flat = [value for p, c in cost.points or [] for value in (float(p) / base, float(c))]
    return {"model": 1, "ncost": len(flat) // 2, "cost": flat}


def _checked_generators(built: BuiltNetwork) -> dict[str, GeneratorRecord]:
    """The units in service on a bus in service, each with the limits a dispatch needs."""
    records = {}
    unlimited, crossed = [], []
    for generator in built.document.generators:
        bus = built.buses[generator.bus]
        if not generator.in_service or not bus.in_service or bus.type == "isolated":
            continue
        records[generator.key] = generator
        op = generator.op
        if op is None or op.p_min_mw is None or op.p_max_mw is None:
            unlimited.append(generator.key)
        elif (
            generator.q_min_mvar is not None
            and generator.q_max_mvar is not None
            and generator.q_min_mvar > generator.q_max_mvar
        ):
            crossed.append(generator.key)
    if unlimited:
        raise ElementValidationError(
            f"these generators have no active-power limits, which a dispatch needs: {named(unlimited)}"
        )
    if crossed:
        raise ElementValidationError(
            f"the lower reactive limit of these generators is above the upper one: {named(crossed)}"
        )
    if not records:
        raise ElementValidationError("the case has no generator in service to dispatch")
    return records


def _hold_lone_buses(built: BuiltNetwork, net: Any, in_service: set[int]) -> None:
    """Tie every bus without a branch to a bus of its own that has nothing on it.

    The converter leaves a bus without a branch out, whatever is on it. It may have a
    generator and a load of its own, or be the bus a candidate line is for. The buses and
    lines added here are no elements of the case, so none of them is read back.
    """
    import pandapower as pp

    joined = {
        end
        for row in built.branches
        if row.in_service and row.from_bus in in_service and row.to_bus in in_service
        for end in (row.from_bus, row.to_bus)
    }
    lone = sorted(in_service - joined)
    if not lone:
        return
    voltages = net.bus.loc[lone, "vn_kv"].to_numpy()
    ends = pp.create_buses(net, len(lone), vn_kv=voltages, min_vm_pu=0.9, max_vm_pu=1.1)
    pp.create_lines_from_parameters(
        net, lone, ends, length_km=1.0, r_ohm_per_km=1.0, x_ohm_per_km=1.0, c_nf_per_km=0.0,
        max_i_ka=1.0,
    )


def _converted(built: BuiltNetwork) -> tuple[Any, dict[str, Any], Any]:
    """The net's PowerModels data on a 1 MVA base, by pandapower's converter."""
    from pandapower.auxiliary import _add_opf_options, _add_ppc_options
    from pandapower.converter.pandamodels.to_pm import convert_to_pm_structure

    net = copy.deepcopy(built.net)
    follow_the_case(built, net, constant_power=True)
    net.sn_mva = 1.0
    # What build_network puts of a branch at its buses goes into the branch here, so that its
    # flows and its limit have it.
    document_shunts = set(built.shunts.values())
    net.shunt = net.shunt[net.shunt.index.isin(document_shunts)]
    # The converter counts a load that is out of service against its bus's total.
    in_service = net.bus.index[net.bus.in_service.astype(bool)]
    _hold_lone_buses(built, net, {int(index) for index in in_service})
    net.load = net.load[net.load.in_service.astype(bool) & net.load.bus.isin(in_service)]
    for table in ("poly_cost", "pwl_cost"):
        net[table] = net[table].iloc[0:0]
    net._options = {}
    _add_ppc_options(
        net,
        calculate_voltage_angles=True,
        trafo_model="pi",
        check_connectivity=False,
        mode="opf",
        switch_rx_ratio=2,
        enforce_p_lims=False,
        enforce_q_lims=True,
        recycle={"_is_elements": False, "ppc": False, "Ybus": False},
        voltage_depend_loads=False,
        delta=0.0,
        init_vm_pu="flat",
        init_va_degree="flat",
    )
    _add_opf_options(
        net,
        trafo_loading="power",
        ac=True,
        init_pq="flat",
        numba=False,
        correct_pm_network_data=False,
        silence=True,
        opf_flow_lim="S",
    )
    # It says that no costs are given, which is so: they come from the case document.
    objective = logging.getLogger("pandapower.opf.make_objective")
    level = objective.level
    objective.setLevel(logging.ERROR)
    try:
        net, data, _, solved_case = convert_to_pm_structure(net, opf_flow_lim="S")
    finally:
        objective.setLevel(level)
    return net, data, solved_case["internal"]["branch_is"]


def _branch_index(built: BuiltNetwork, net: Any, in_service: Any) -> dict[str, int]:
    """Which of the converted branches each branch of the case is. ``in_service`` says
    which rows of pandapower's own branch table the converter took."""
    kept = np.asarray(in_service, dtype=bool)
    number = np.cumsum(kept)
    place = {
        table: {int(index): at for at, index in enumerate(net[table].index)}
        for table in ("line", "trafo")
    }
    found = {}
    for row in built.branches:
        if row.table not in net._pd2ppc_lookups["branch"]:
            continue
        at = net._pd2ppc_lookups["branch"][row.table][0] + place[row.table][row.index]
        if kept[at]:
            found[row.key] = int(number[at])
    return found


def _islands(buses: list[int], links: list[tuple[int, int]]) -> dict[int, int]:
    """The island of each bus, as the smallest bus in it."""
    head = {bus: bus for bus in buses}

    def root(bus: int) -> int:
        while head[bus] != bus:
            head[bus] = head[head[bus]]
            bus = head[bus]
        return bus

    for one, other in links:
        a, b = root(one), root(other)
        head[max(a, b)] = min(a, b)
    return {bus: root(bus) for bus in buses}


def island_count(problem: Problem, open_branches: set[int]) -> int:
    """How many islands the study's network is in with ``open_branches`` open."""
    links = [
        (branch["f_bus"], branch["t_bus"])
        for index, branch in problem.data["branch"].items()
        if int(index) not in open_branches
    ]
    return len(set(_islands([int(i) for i in problem.data["bus"]], links).values()))


def build_problem(
    built: BuiltNetwork,
    *,
    dc: bool,
    costs: bool,
    v_min_pu: float | None = None,
    v_max_pu: float | None = None,
    short_angles: bool = False,
    candidates: list[CandidateLink] | None = None,
    assumed_deg: float = ASSUMED_ANGLE_DEG,
) -> Problem:
    """PowerModels' data of the case on its own base, with the case's own limits.

    ``dc`` leaves the voltages out: every one is 1 pu. ``costs`` asks for a cost curve on
    every unit. ``short_angles`` is for equations that take no angle of 90 degrees or more
    between two buses. ``candidates`` are branches that could be built, which count for
    whether a bus can be supplied. ``assumed_deg`` is the largest angle across a branch the
    case has no such limit for, and across a candidate. An island without a generator is left out, and named.
    """
    records = _checked_generators(built)
    net, converted, taken = _converted(built)
    base = built.base_mva
    lookup = net._pd2ppc_lookups
    notes = list(built.notes)

    buses = {bus.number: int(lookup["bus"][bus.number]) + 1 for bus in built.document.buses}
    buses = {number: index for number, index in buses.items() if str(index) in converted["bus"]
             and built.buses[number].in_service and built.buses[number].type != "isolated"}
    generators = {}
    for unit in built.generators:
        if unit.key in records:
            table = "sgen_controllable" if unit.table == "sgen" else unit.table
            generators[unit.key] = int(lookup[table][unit.index]) + 1
    branches = _branch_index(built, net, taken)

    links = [(buses[row.from_bus], buses[row.to_bus]) for row in built.branches if row.key in branches]
    offered = [
        (buses[link.from_bus], buses[link.to_bus])
        for link in candidates or []
        if link.from_bus in buses and link.to_bus in buses
    ]
    island = _islands(list(buses.values()), links + offered)
    supplied = {island[buses[records[key].bus]] for key in generators}
    left_out = [f"bus:{number}" for number, index in buses.items() if island[index] not in supplied]
    if left_out:
        notes.append(
            f"These buses are connected to no generator and are left out: {named(left_out)}."
        )
    buses = {number: index for number, index in buses.items() if island[index] in supplied}
    inside = set(buses.values())

    data: dict[str, Any] = {
        "name": built.document.name,
        "baseMVA": base,
        "per_unit": True,
        "source_type": "matpower",
        "source_version": "2",
        "bus": {},
        "gen": {},
        "branch": {},
        "load": {},
        "shunt": {},
        "storage": {},
        "switch": {},
        "dcline": {},
    }
    problem = Problem(built, data, {}, {}, {}, {}, notes, assumed_deg=assumed_deg)

    _put_buses(problem, buses, converted, dc, v_min_pu, v_max_pu)
    for key, index in generators.items():
        _put_generator(problem, key, index, converted["gen"][str(index)], records[key], costs)
    _put_references(problem, island)
    limits = angle_limits(built.document)
    for row in built.branches:
        branch_at = branches.get(row.key)
        if branch_at is not None and buses.get(row.from_bus) in inside:
            _put_branch(
                problem, row.key, branch_at, converted["branch"][str(branch_at)], row.rate_a_mva,
                row, limits[row.key], dc=dc, short_angles=short_angles,
            )
    for kind, bus_field, values in (("load", "load_bus", ("pd", "qd")), ("shunt", "shunt_bus", ("gs", "bs"))):
        for index, item in converted[kind].items():
            if int(item[bus_field]) in inside:
                data[kind][index] = {
                    "index": int(index),
                    bus_field: int(item[bus_field]),
                    "status": 1,
                    **{name: float(item[name]) / base for name in values},
                }
    if any(
        load.in_service and load.zip is not None and any((*load.zip.p[:2], *load.zip.q[:2]))
        for load in built.document.loads
    ):
        notes.append("Loads that depend on the voltage are taken at their power at 1 pu.")
    if candidates is not None:
        data["ne_branch"] = {}
        for at, link in enumerate(candidates, start=1):
            window = min(math.radians(assumed_deg), link.rate_mva / base * abs(link.x_pu))
            data["ne_branch"][str(at)] = {
                "index": at,
                "f_bus": buses[link.from_bus],
                "t_bus": buses[link.to_bus],
                "br_r": link.r_pu,
                "br_x": link.x_pu,
                "g_fr": 0.0,
                "g_to": 0.0,
                "b_fr": link.b_pu / 2.0,
                "b_to": link.b_pu / 2.0,
                "tap": 1.0,
                "shift": 0.0,
                "transformer": False,
                "angmin": -window,
                "angmax": window,
                "rate_a": link.rate_mva / base,
                "br_status": 1,
                "construction_cost": link.cost,
            }
    return problem


def _put_buses(
    problem: Problem,
    buses: dict[int, int],
    converted: dict[str, Any],
    dc: bool,
    v_min_pu: float | None,
    v_max_pu: float | None,
) -> None:
    unlimited = []
    for number, index in buses.items():
        record = problem.built.buses[number]
        if dc:
            low, high = 1.0, 1.0
        else:
            own_low, own_high = getattr(record, "v_min_pu", None), getattr(record, "v_max_pu", None)
            given_low = v_min_pu if own_low is None else own_low
            given_high = v_max_pu if own_high is None else own_high
            if given_low is None or given_high is None:
                unlimited.append(record.key)
                continue
            low, high = float(given_low), float(given_high)
            if not 0.0 < low <= high:
                raise ElementValidationError(
                    f"the voltage limits of {record.key} are {low:g} and {high:g} pu; the lower "
                    "one must be above 0 and not above the upper one"
                )
        problem.buses[record.key] = index
        problem.data["bus"][str(index)] = {
            "index": index,
            "bus_i": index,
            "bus_type": 1,
            "base_kv": float(converted["bus"][str(index)]["base_kv"]),
            "zone": 1,
            "area": 1,
            "vm": 1.0,
            "va": 0.0,
            "vmin": low,
            "vmax": high,
        }
    if unlimited:
        raise ElementValidationError(
            "the case gives these buses no voltage limits, and without them the equations have no "
            f"best voltage; give v_min_pu and v_max_pu: {named(unlimited)}"
        )


def _put_generator(
    problem: Problem,
    key: str,
    index: int,
    converted: dict[str, Any],
    record: GeneratorRecord,
    costs: bool,
) -> None:
    base = problem.base
    op = record.op
    assert op is not None and op.p_min_mw is not None and op.p_max_mw is not None

    def limit(value: float | None) -> float | None:
        return None if value is None else value / base

    problem.generators[key] = index
    problem.data["gen"][str(index)] = {
        "index": index,
        "gen_bus": int(converted["gen_bus"]),
        "gen_status": 1,
        "pg": (record.p_mw or 0.0) / base,
        "qg": (record.q_mvar or 0.0) / base,
        "vg": record.v_set_pu or 1.0,
        "pmin": op.p_min_mw / base,
        "pmax": op.p_max_mw / base,
        "qmin": limit(record.q_min_mvar),
        "qmax": limit(record.q_max_mvar),
        "startup": 0.0,
        "shutdown": 0.0,
        **(_cost_data(record, base) if costs else {"model": 2, "ncost": 3, "cost": [0.0, 0.0, 0.0]}),
    }


def _put_references(problem: Problem, island: dict[int, int]) -> None:
    """One angle reference an island: the case's own, or the bus with the largest units."""
    capacity: dict[int, float] = {}
    for unit in problem.data["gen"].values():
        capacity[unit["gen_bus"]] = capacity.get(unit["gen_bus"], 0.0) + unit["pmax"]
    of_case = {
        problem.buses[bus.key]
        for bus in problem.built.document.buses
        if bus.type == "ref" and bus.key in problem.buses
    }
    chosen: dict[int, int] = {}
    for index in sorted(capacity, key=lambda at: (at not in of_case, -capacity[at], at)):
        chosen.setdefault(island[index], index)
    angle = {
        problem.buses[bus.key]: bus.angle_deg or 0.0
        for bus in problem.built.document.buses
        if bus.key in problem.buses and problem.buses[bus.key] in of_case
    }
    for index in problem.buses.values():
        reference = chosen[island[index]]
        problem.angle_offset[index] = angle.get(reference, 0.0)
        if index == reference:
            problem.data["bus"][str(index)]["bus_type"] = 3


def _angle_window(
    key: str,
    shift: float,
    limits_deg: tuple[float | None, float | None],
    assumed_deg: float,
    short_angles: bool,
) -> AngleWindow:
    """The case's limits of the angle across a branch, and the assumed one where it has none."""
    assumed = math.radians(assumed_deg)
    if short_angles:
        assumed = min(assumed, _LARGEST_ANGLE - abs(shift))
    low, high = (None if limit is None else math.radians(limit) for limit in limits_deg)
    if low is not None and high is not None and low > high:
        raise ElementValidationError(
            f"the least angle across {key} is {limits_deg[0]:g} degrees in the case and the largest "
            f"{limits_deg[1]:g}; the least has to be the smaller"
        )
    if short_angles:
        # A limit these equations cannot take is no limit in them: the one taken holds.
        low = None if low is None or low < -_LARGEST_ANGLE else low
        high = None if high is None or high > _LARGEST_ANGLE else high
    return AngleWindow(
        low if low is not None else min(shift - assumed, math.inf if high is None else high),
        high if high is not None else max(shift + assumed, -math.inf if low is None else low),
        low is not None,
        high is not None,
    )


def _put_branch(
    problem: Problem,
    key: str,
    index: int,
    converted: dict[str, Any],
    rate_mva: float | None,
    row: BranchRow,
    limits_deg: tuple[float | None, float | None],
    *,
    dc: bool,
    short_angles: bool,
) -> None:
    base = problem.base
    r, x = float(converted["br_r"]) * base, float(converted["br_x"]) * base
    if x == 0.0 and (dc or r == 0.0):
        raise ElementValidationError(
            f"{key} has no reactance, and "
            + ("the DC equations have" if dc else "without any impedance there is")
            + " no flow for such a branch"
        )
    tap, shift = float(converted["tap"]), float(converted["shift"])
    if short_angles and abs(shift) >= _LARGEST_ANGLE:
        raise ElementValidationError(
            f"{key} shifts the angle by {math.degrees(shift):g} degrees, and these equations "
            "take less than 90 between two buses; choose ac_polar or a DC formulation"
        )
    window = _angle_window(key, shift, limits_deg, problem.assumed_deg, short_angles)
    problem.windows[key] = window
    problem.branches[key] = index
    branch = {
        "index": index,
        "f_bus": int(converted["f_bus"]),
        "t_bus": int(converted["t_bus"]),
        "br_status": 1,
        "br_r": r,
        "br_x": x,
        "g_fr": float(converted["g_fr"]) / base + row.loss_mw[0] / base * tap * tap,
        "g_to": float(converted["g_to"]) / base + row.loss_mw[1] / base,
        "b_fr": float(converted["b_fr"]) / base + row.charging_mvar[0] / base * tap * tap,
        "b_to": float(converted["b_to"]) / base + row.charging_mvar[1] / base,
        "tap": tap,
        "shift": shift,
        "transformer": bool(converted["transformer"]),
        "angmin": window.low,
        "angmax": window.high,
    }
    if rate_mva:
        branch["rate_a"] = rate_mva / base
    problem.data["branch"][str(index)] = branch


def note_angles(problem: Problem, *solutions: dict[str, Any]) -> None:
    """Say which branches are held by the limit of the angle across them, if any is.

    A limit of the case is told apart from the one taken where the case has none.
    """
    of_the_case: list[str] = []
    assumed: list[str] = []
    for key, window in problem.windows.items():
        branch = problem.data["branch"][str(problem.branches[key])]
        for solution in solutions:
            if solution["branch"].get(str(branch["index"]), {}).get("br_status", 1.0) < 0.5:
                continue  # an open branch ties its two ends no longer
            ends = [solution["bus"][str(branch[end])].get("va") for end in ("f_bus", "t_bus")]
            if ends[0] is None or ends[1] is None:
                continue
            across = ends[0] - ends[1]
            low, high = across < window.low + 1e-6, across > window.high - 1e-6
            if low or high:
                given = (low and window.low_given) or (high and window.high_given)
                (of_the_case if given else assumed).append(key)
                break
    if of_the_case:
        problem.notes.append(
            f"The case's limit of the angle across a branch holds these: {named(of_the_case)}."
        )
    if assumed:
        problem.notes.append(
            "The case has no limit for the angle across these branches, and "
            f"{problem.assumed_deg:g} degrees or less was taken, which holds them: {named(assumed)}."
        )
