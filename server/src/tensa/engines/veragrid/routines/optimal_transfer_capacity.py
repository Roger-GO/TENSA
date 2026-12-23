"""The most one area can send to another, with VeraGrid's inter-area redispatch.

VeraGrid also has a driver by the name of this study. It is not used, because in 7.0.4 it holds
the generation of a bus less its load to the units' limits, takes the lower limits of the
receiving area with the wrong sign, and moves all units of an area in one fixed proportion.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import CaseDocument
from tensa.engines.loading import loading_pct
from tensa.engines.reactive_split import split_evenly
from tensa.engines.routines import Answer
from tensa.engines.veragrid.grid import splitting_branches
from tensa.engines.veragrid.static import _positions, _rate

METHOD = (
    "VeraGrid's lossless DC optimal power flow raises the units of the sending area and lowers "
    "those of the receiving one, each within its own limits, until the active power on the "
    "branches that join the two areas is as high as the branch ratings allow. All other units "
    "stay as they are."
)

# What a MW between the areas is worth to VeraGrid's solver, where a MW past a rating after an
# outage costs 1, one before it and one not served a thousand: so small that no limit is
# exceeded for the sake of the exchange.
_EXCHANGE_WORTH = 1.0e-4
_NOT_SERVED_COST = 1.0e3
# VeraGrid reads a rating of zero as no capacity at all, so a branch without one gets this.
_NO_RATING_MVA = 1.0e6
# In MW, what is left to the rounding of the solver.
_TOLERANCE_MW = 1.0e-2


def find_areas(document: CaseDocument, options: dict[str, Any]) -> tuple[int, int]:
    sending, receiving = int(options["from_area"]), int(options["to_area"])
    known = {bus.area for bus in document.buses}
    for name, area in (("from_area", sending), ("to_area", receiving)):
        if area not in known:
            raise ElementValidationError(f"{name} {area} is not an area of the case")
    if sending == receiving:
        raise ElementValidationError("from_area and to_area must be two areas")
    return sending, receiving


def _ties(
    document: CaseDocument, grid: Any, keys: Any, sending: int, receiving: int
) -> list[tuple[int, float]]:
    """The place of each branch that joins the two areas, and 1 or -1 for which way it runs."""
    area = {id(keys.buses[bus.key]): bus.area for bus in document.buses}
    ties = []
    for i, branch in enumerate(grid.get_branches()):
        first, second = branch.bus_from, branch.bus_to
        ends = (area[id(first)], area[id(second)])
        if ends in ((sending, receiving), (receiving, sending)) and (
            branch.active and first.active and second.active
        ):
            ties.append((i, 1.0 if ends[0] == sending else -1.0))
    if not ties:
        raise ElementValidationError(
            f"no branch in service joins area {sending} to area {receiving}; the exchange is "
            "what such branches carry"
        )
    return ties


def _balance(grid: Any, keys: Any) -> tuple[Any, set[Any]]:
    """The flows of the DC power flow in MW, whose outputs the units get, and the dead buses.

    The outputs of a case add up to the load and the losses of an AC power flow at best, and a
    study without losses starts from outputs that add up to the load. The reference units meet
    the difference. What is on a dead part of the network is left out.
    """
    import VeraGridEngine as vg

    solved = vg.power_flow(grid, vg.PowerFlowOptions(solver_type=vg.SolverType.Linear))
    flows = np.real(np.asarray(solved.Sf))
    dead = {
        bus
        for bus, voltage in zip(grid.buses, np.asarray(solved.voltage), strict=True)
        if abs(voltage) == 0.0
    }
    given = dict.fromkeys(grid.buses, 0.0)
    for flow, branch in zip(flows, grid.get_branches(), strict=True):
        given[branch.bus_from] += float(flow)
        given[branch.bus_to] -= float(flow)
    for load in keys.loads.values():
        load.active = bool(load.active) and load.bus not in dead
        if load.active:
            given[load.bus] += float(load.P)
    at_bus: dict[Any, list[Any]] = {}
    for unit in keys.generators.values():
        if unit.active:
            at_bus.setdefault(unit.bus, []).append(unit)
    for bus, units in at_bus.items():
        shares = split_evenly(given[bus], [float(unit.P) for unit in units])
        for unit, output in zip(units, shares, strict=True):
            unit.P = output
    return flows, dead


def _outage_factors(grid: Any) -> Any:
    """VeraGrid's outage factors, without its habit of taking those past 1.2 for zero.

    A network with a negative reactance, as the star of a three-winding transformer may have,
    does have such factors.
    """
    import VeraGridEngine as vg

    options = vg.LinearAnalysisOptions(distribute_slack=False, correct_values=False)
    return np.real(np.asarray(vg.linear_power_flow(grid, scn_idx=0, options=options).LODF))


class Transfer:
    """The grid of the study: balanced, with the units of the two areas free to move."""

    def __init__(self, state: Any, sending: int, receiving: int) -> None:
        _exchange, self.document, _grid, _keys = state.require()
        self.grid, self.keys = state.fresh_grid(for_opf=True)
        self.branches = self.grid.get_branches()
        self.branch_keys = _positions(self.branches, self.keys.branches)
        self.rates = [_rate(branch) for branch in self.branches]
        self.area = {bus.key: bus.area for bus in self.document.buses}
        self.members = {
            area: [
                (i, self.grid.buses[i])
                for i, key in enumerate(_positions(self.grid.buses, self.keys.buses))
                if self.area[key] == area
            ]
            for area in (sending, receiving)
        }
        self.sending, self.receiving = sending, receiving
        self.ties = _ties(self.document, self.grid, self.keys, sending, receiving)
        self.notes: list[str] = list(state.notes)
        self.free = self._free_units()
        self.flows: Any = None
        self.start: dict[str, float] = {}
        self._groups: dict[int, Any] = {}
        self._prepare()

    def begin(self) -> None:
        """Start from the loads and outputs the grid has now, and hold the units to their limits."""
        self.flows, _dead = _balance(self.grid, self.keys)
        self.start = {
            key: float(unit.P) if unit.active else 0.0 for key, unit in self.keys.generators.items()
        }
        self._hold_limits()

    def _free_units(self) -> dict[str, int]:
        """The units in service of the two areas, which need limits, and the area of each."""
        numbers = {bus.number: bus.area for bus in self.document.buses}
        free: dict[str, int] = {}
        for record in self.document.generators:
            area = numbers[record.bus]
            if area not in (self.sending, self.receiving) or not self.keys.generators[record.key].active:
                continue
            if record.op is None or record.op.p_min_mw is None or record.op.p_max_mw is None:
                raise ElementValidationError(
                    f"generator {record.key} has no active power limits in the case, so there is "
                    "no telling how far it can be moved"
                )
            free[record.key] = area
        return free

    def _hold_limits(self) -> None:
        """Set the limits; a unit past the one it would move to is left where it is."""
        records = {record.key: record for record in self.document.generators}
        past: list[str] = []
        for key, area in self.free.items():
            op, unit, start = records[key].op, self.keys.generators[key], self.start[key]
            assert op is not None and op.p_min_mw is not None and op.p_max_mw is not None
            unit.Pmin, unit.Pmax = op.p_min_mw, op.p_max_mw
            if area == self.sending and start > op.p_max_mw:
                unit.Pmax = start
            elif area == self.receiving and start < op.p_min_mw:
                unit.Pmin = start
            else:
                continue
            if abs(start - (op.p_max_mw if area == self.sending else op.p_min_mw)) > _TOLERANCE_MW:
                past.append(f"{key} ({start:.4g} MW)")
        if past:
            self.notes.append(
                "Already past the limit it would move to, so left as it is: " + ", ".join(past) + "."
            )

    def _prepare(self) -> None:
        """Take out of the objective all but the exchange, and give no unrated branch a limit."""
        for unit in self.keys.generators.values():
            unit.Cost = unit.Cost2 = unit.Cost0 = 0.0
            # A unit that VeraGrid cannot dispatch could be curtailed instead.
            unit.enabled_dispatch = True
        for load in self.keys.loads.values():
            load.Cost = _NOT_SERVED_COST
        for branch, rate in zip(self.branches, self.rates, strict=True):
            branch.Cost = _NOT_SERVED_COST
            branch.monitor_loading = rate is not None
            if rate is None:
                branch.rate = _NO_RATING_MVA

    def exchange(self, flows: Any) -> float:
        """What the branches that join the areas carry from the one to the other."""
        return sum(float(flows[i]) * sense for i, sense in self.ties)

    def solve(self, groups: list[Any]) -> Any:
        """VeraGrid's optimal power flow, held to the ratings after the given outages too."""
        import VeraGridEngine as vg
        from VeraGridEngine.Devices.Aggregation.inter_aggregation_info import (
            InterAggregationInfo,
        )
        from VeraGridEngine.enumerations import OpfDispatchMode

        between = InterAggregationInfo(
            valid=True,
            lst_from=self.members[self.sending],
            lst_to=self.members[self.receiving],
            lst_br=[(i, self.branches[i], sense * _EXCHANGE_WORTH) for i, sense in self.ties],
            lst_br_hvdc=[],
            objects_from=[],
            objects_to=[],
        )
        # The sets say which units move. The lists would make a MW moved worth more than a MW
        # past a rating after an outage.
        between.lst_from, between.lst_to = [], []
        driver = vg.OptimalPowerFlowDriver(
            grid=self.grid,
            options=vg.OptimalPowerFlowOptions(
                solver=vg.SolverType.LINEAR_OPF,
                dispatch_mode=OpfDispatchMode.InterAreaRedispatch,
                inter_aggregation_info=between,
                consider_contingencies=bool(groups),
                contingency_groups_used=groups,
                lodf_tolerance=1.0e-6,
            ),
        )
        driver.run()
        return driver.results

    def group(self, taken: int) -> Any:
        """The outage of one branch, as VeraGrid's studies take it."""
        if taken in self._groups:
            return self._groups[taken]
        from VeraGridEngine.Devices.Events.contingency import Contingency
        from VeraGridEngine.Devices.Events.contingency_group import ContingencyGroup

        branch = self.branches[taken]
        group = self._groups[taken] = ContingencyGroup(name=str(branch.name))
        self.grid.add_contingency_group(group)
        self.grid.add_contingency(Contingency(device=branch, group=group))
        return group


class Outages:
    """The flows after the loss of each branch, from VeraGrid's outage factors."""

    def __init__(self, transfer: Transfer) -> None:
        self.transfer = transfer
        split = splitting_branches(transfer.grid)
        self.taken = [
            i for i, branch in enumerate(transfer.branches) if branch.active and id(branch) not in split
        ]
        if split:
            transfer.notes.append(
                f"The loss of any of {len(split)} branches would split the network, and is not "
                "among the outages."
            )
        self.factors = _outage_factors(transfer.grid)
        self.ratings = np.array([rate or np.inf for rate in transfer.rates])

    def worst(self, flows: Any) -> tuple[Any, Any]:
        """By outage, how many MW the worst branch is past its rating, and which it is."""
        excess = np.full(len(self.taken), -np.inf)
        where = np.zeros(len(self.taken), dtype=int)
        for place, taken in enumerate(self.taken):
            after = np.abs(flows + self.factors[:, taken] * flows[taken]) - self.ratings
            after[taken] = -np.inf
            where[place] = int(np.argmax(after))
            excess[place] = after[where[place]]
        return excess, where


def highest_exchange(transfer: Transfer, outages: Outages | None) -> tuple[Any, str]:
    """The dispatch of the highest exchange, or None and what stands against one.

    The outages come in as they are found to matter: each round adds those that would put a
    branch past its rating, until none does.
    """
    groups: dict[int, Any] = {}
    while True:
        result = transfer.solve(list(groups.values()))
        if not bool(result.converged):
            return None, "VeraGrid's optimal power flow found no dispatch within the units' limits"
        shed = float(np.sum(np.abs(np.asarray(result.load_shedding, dtype=float))))
        over = np.abs(np.asarray(result.overloads, dtype=float))
        if shed > _TOLERANCE_MW:
            return None, f"no dispatch serves the load within the limits: {shed:.4g} MW are left over"
        if float(np.max(over, initial=0.0)) > _TOLERANCE_MW:
            key = transfer.branch_keys[int(np.argmax(over))]
            return None, (
                f"no dispatch keeps the ratings: {key} stays {float(np.max(over)):.4g} MW past its own"
            )
        if outages is None:
            return result, ""
        excess, where = outages.worst(np.real(np.asarray(result.Sf)))
        found = [
            taken
            for taken, value in zip(outages.taken, excess, strict=True)
            if value > _TOLERANCE_MW and taken not in groups
        ]
        for taken in found:
            groups[taken] = transfer.group(taken)
        if found:
            continue
        worst = int(np.argmax(excess)) if len(excess) else 0
        if len(excess) and excess[worst] > _TOLERANCE_MW:
            return None, (
                f"no dispatch keeps the ratings after every outage: without "
                f"{transfer.branch_keys[outages.taken[worst]]}, "
                f"{transfer.branch_keys[where[worst]]} is {excess[worst]:.4g} MW past its own"
            )
        return result, ""


def limiting_branch(transfer: Transfer, outages: Outages | None, flows: Any) -> str | None:
    """The branch at its rating, before any outage or else after one, with a note of it."""
    at_rating = [
        key
        for key, flow, rate in zip(transfer.branch_keys, flows, transfer.rates, strict=True)
        if rate is not None and abs(flow) > rate - _TOLERANCE_MW
    ]
    if at_rating:
        if len(at_rating) > 1:
            transfer.notes.append("At their ratings: " + ", ".join(at_rating) + ".")
        return str(at_rating[0])
    if outages is not None and outages.taken:
        excess, where = outages.worst(flows)
        worst = int(np.argmax(excess))
        if excess[worst] > -_TOLERANCE_MW:
            key = str(transfer.branch_keys[where[worst]])
            taken = transfer.branch_keys[outages.taken[worst]]
            transfer.notes.append(f"{key} would be at its rating after the loss of {taken}.")
            return key
    transfer.notes.append("No branch is at its rating: the limits of the units end the exchange.")
    return None


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Move generation from the receiving area to the sending one as far as the limits let it."""
    _exchange, document, _grid, _keys = state.require()
    transfer = Transfer(state, *find_areas(document, options))
    transfer.begin()
    outages = Outages(transfer) if options["consider_contingencies"] else None
    before = transfer.exchange(transfer.flows)
    transfer.notes.append(f"Before anything moves, the exchange is {before:.6g} MW.")
    result, status = highest_exchange(transfer, outages)
    if result is None:
        return Answer(method=METHOD, converged=False, status=status, notes=transfer.notes)
    flows = np.real(np.asarray(result.Sf))
    dispatch = np.asarray(result.generator_power, dtype=float)
    return Answer(
        method=METHOD,
        summary={
            "exchange_mw": transfer.exchange(flows),
            "limiting_key": limiting_branch(transfer, outages, flows),
        },
        tables={
            "branches": [
                {
                    "key": key,
                    "p_mw": float(flow),
                    "loading_pct": loading_pct(rate, float(flow), None, -float(flow), None),
                }
                for key, flow, rate in zip(transfer.branch_keys, flows, transfer.rates, strict=True)
            ],
            "generators": [
                {
                    "key": key,
                    "p_mw": float(dispatch[i]),
                    "change_mw": float(dispatch[i]) - transfer.start[key],
                }
                for i, key in enumerate(
                    _positions(transfer.grid.get_generators(), transfer.keys.generators)
                )
            ],
        },
        notes=transfer.notes,
    )


__all__ = [
    "METHOD",
    "Outages",
    "Transfer",
    "find_areas",
    "highest_exchange",
    "limiting_branch",
    "run",
]
