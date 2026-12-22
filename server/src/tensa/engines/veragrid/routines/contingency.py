"""Single-element contingency analysis with VeraGrid's AC or linear DC power flow."""

from __future__ import annotations

from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.loading import loading_pct
from tensa.engines.routines import Answer
from tensa.engines.veragrid.static import _positions, _rate


def _outage_keys(options: dict[str, Any], keys: Any) -> list[str]:
    """Check the requested elements, or take every branch that is in service."""
    requested = options.get("outages")
    if requested is None:
        return [key for key, branch in keys.branches.items() if branch.active]
    answer: list[str] = []
    for key in dict.fromkeys(requested):
        if key not in keys.branches and key not in keys.generators:
            raise ElementValidationError(f"unknown outage key {key!r}")
        answer.append(key)
    return answer


def _unsolved_row(key: str) -> dict[str, Any]:
    return {
        "key": key,
        "solved": False,
        "max_loading_pct": None,
        "max_loading_key": None,
        "v_min_pu": None,
        "v_min_key": None,
        "v_max_pu": None,
        "v_max_key": None,
        "violations": 0,
    }


def _bridges(grid: Any) -> set[int]:
    """The branches (by ``id``) whose loss alone splits the network."""
    import networkx as nx

    graph = nx.MultiGraph()
    for branch in grid.get_branches():
        first, second = branch.bus_from, branch.bus_to
        if branch.active and first.active and second.active and first is not second:
            graph.add_edge(id(first), id(second), key=id(branch))
    simple = nx.Graph(graph)
    return {
        next(iter(graph[first][second]))
        for first, second in nx.bridges(simple)
        if graph.number_of_edges(first, second) == 1
    }


class _Study:
    """The outages of one case, each solved from the intact network on one grid."""

    def __init__(self, state: Any, options: dict[str, Any]) -> None:
        _exchange, document, _grid, _keys = state.require()
        self.grid, self.keys = state.fresh_grid()
        self.dc = options["method"] == "dc"
        self.limit = float(options["loading_limit_pct"])
        self.options = options
        self.records = {record.key: record for record in document.buses}
        self.branches = self.grid.get_branches()
        self.branch_keys = _positions(self.branches, self.keys.branches)
        self.bus_keys = _positions(self.grid.buses, self.keys.buses)
        self.place = {id(branch): i for i, branch in enumerate(self.branches)}
        self.notes: list[str] = []
        self.violations: list[dict[str, Any]] = []
        self.factors: tuple[Any, Any] | None = None
        self.split: set[int] = set()

    def prepare(self, count: int) -> None:
        """For many DC outages, VeraGrid's outage factors answer all but those that split
        the network, which are solved one by one."""
        if not self.dc or count < 2:
            return
        import VeraGridEngine as vg

        base = vg.power_flow(self.grid, vg.PowerFlowOptions(solver_type=vg.SolverType.Linear))
        factors = np.asarray(vg.linear_power_flow(self.grid, scn_idx=0).LODF)
        self.factors = (np.real(np.asarray(base.Sf)), factors)
        self.split = _bridges(self.grid)

    def _from_factors(self, outage: str) -> Any | None:
        """The flows after an outage from the factors, or None where they do not apply."""
        branch = self.keys.branches.get(outage)
        if self.factors is None or branch is None or id(branch) in self.split:
            return None
        flows, factors = self.factors
        taken = self.place[id(branch)]
        if not branch.active:
            return flows
        after = flows + factors[:, taken] * flows[taken]
        after[taken] = 0.0
        return after if bool(np.all(np.isfinite(after))) else None

    def _solve(self, outage: str) -> tuple[Any, Any, Any] | None:
        """From and to powers and voltages with ``outage`` out; None without a solution."""
        import VeraGridEngine as vg

        solver = vg.SolverType.Linear if self.dc else vg.SolverType.NR
        try:
            result = vg.power_flow(self.grid, vg.PowerFlowOptions(solver_type=solver))
        except (ValueError, RuntimeError, ArithmeticError, IndexError) as exc:
            self.notes.append(f"{outage} did not solve: {exc}")
            return None
        voltage = np.asarray(result.voltage)
        s_from, s_to = np.asarray(result.Sf), np.asarray(result.St)
        if not bool(result.converged) or not all(
            bool(np.all(np.isfinite(values))) for values in (voltage, s_from, s_to)
        ):
            return None
        if self.dc:
            return np.real(s_from) + 0j, -np.real(s_from) + 0j, None
        return s_from, s_to, voltage

    def outage(self, key: str) -> dict[str, Any]:
        """The row of one outage; its violations go to the study's list."""
        device = self.keys.branches.get(key) or self.keys.generators[key]
        was_active = bool(device.active)
        device.active = False
        try:
            solved = self._solve_with(key, device, was_active)
            return self._row(key, solved) if solved is not None else _unsolved_row(key)
        finally:
            device.active = was_active

    def _solve_with(self, key: str, device: Any, was_active: bool) -> tuple[Any, Any, Any] | None:
        """The factors are those of the intact network, so they are read with it whole."""
        if self.factors is not None and key in self.keys.branches:
            device.active = was_active
            quick = self._from_factors(key)
            device.active = False
            if quick is not None:
                return quick + 0j, -quick + 0j, None
        return self._solve(key)

    def _violation(self, outage: str, key: str, quantity: str, value: float, limit: float) -> None:
        self.violations.append(
            {"outage": outage, "key": key, "quantity": quantity, "value": value, "limit": limit}
        )

    def _row(self, outage: str, solved: tuple[Any, Any, Any]) -> dict[str, Any]:
        s_from, s_to, voltage = solved
        row = _unsolved_row(outage)
        row["solved"] = True
        before = len(self.violations)
        for index, (key, branch) in enumerate(zip(self.branch_keys, self.branches, strict=True)):
            if not branch.active or key == outage:
                continue
            loading = loading_pct(
                _rate(branch),
                float(s_from[index].real),
                float(s_from[index].imag),
                float(s_to[index].real),
                float(s_to[index].imag),
            )
            if loading is None:
                continue
            if row["max_loading_pct"] is None or loading > row["max_loading_pct"]:
                row["max_loading_pct"], row["max_loading_key"] = loading, key
            if loading > self.limit:
                self._violation(outage, key, "loading", loading, self.limit)
        if voltage is not None:
            self._voltages(outage, row, voltage)
        row["violations"] = len(self.violations) - before
        return row

    def _voltages(self, outage: str, row: dict[str, Any], voltage: Any) -> None:
        for index, (key, bus) in enumerate(zip(self.bus_keys, self.grid.buses, strict=True)):
            magnitude = abs(complex(voltage[index]))
            # VeraGrid leaves a bus with no reference at zero: it has no voltage to check.
            if not bus.active or magnitude == 0.0:
                continue
            if row["v_min_pu"] is None or magnitude < row["v_min_pu"]:
                row["v_min_pu"], row["v_min_key"] = magnitude, key
            if row["v_max_pu"] is None or magnitude > row["v_max_pu"]:
                row["v_max_pu"], row["v_max_key"] = magnitude, key
            low = getattr(self.records[key], "v_min_pu", None)
            high = getattr(self.records[key], "v_max_pu", None)
            low = self.options["v_min_pu"] if low is None else low
            high = self.options["v_max_pu"] if high is None else high
            if low is not None and magnitude < float(low):
                self._violation(outage, key, "v_min", magnitude, float(low))
            if high is not None and magnitude > float(high):
                self._violation(outage, key, "v_max", magnitude, float(high))


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Take each requested element out of the intact case and list what goes past a limit."""
    _exchange, _document, _grid, keys = state.require()
    outages = _outage_keys(options, keys)
    study = _Study(state, options)
    study.prepare(len(outages))
    rows = [study.outage(outage) for outage in outages]
    not_solved = sum(not row["solved"] for row in rows)
    model = (
        "outage factors, and a DC power flow where an outage splits the network"
        if study.dc
        else "Newton power flow"
    )
    return Answer(
        method=(
            f"VeraGrid takes each element out of the intact case with its {model}; "
            "the reference bus of each island meets the imbalance."
        ),
        status="solved" if not_solved == 0 else f"{not_solved} outage(s) did not solve",
        summary={
            "studied": len(rows),
            "with_violations": sum(row["violations"] > 0 for row in rows),
            "not_solved": not_solved,
        },
        tables={"outages": rows, "violations": study.violations},
        notes=[*getattr(state, "notes", []), *study.notes],
    )
