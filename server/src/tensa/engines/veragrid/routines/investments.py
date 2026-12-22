"""Which of a list of candidate lines are worth building, with VeraGrid's investment evaluation.

The search, the power flows and the scores are VeraGrid's. Two things the scores are made of are
not: the loading, which VeraGrid takes from one end and sets against 1e-9 MVA where a branch has
no rating, and the band of the voltages, which it holds at zero to zero for a case that has none.
"""

from __future__ import annotations

import math
from itertools import product
from typing import Any, NamedTuple

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.loading import loading_pct
from tensa.engines.routines import Answer
from tensa.engines.veragrid.static import _rate

# What a combination with no power flow solution counts for in VeraGrid's ranking, in its own
# units: far above any score, and finite, since the ranking takes differences.
_NO_SOLUTION = 1.0e6
_NOTHING = "none"


class _Trial(NamedTuple):
    """What one combination of candidates came to; the scores are None without a solution."""

    built: tuple[int, ...]
    capex: float
    loss_mw: float | None = None
    overload: float | None = None
    voltage: float | None = None

    @property
    def total(self) -> float | None:
        """VeraGrid's one number for a combination, the sum of its objectives."""
        if self.loss_mw is None or self.overload is None:
            return None
        return self.capex + self.loss_mw + self.overload + (self.voltage or 0.0)


def _checked(row: dict[str, Any], place: int, keys: Any, records: dict[str, Any]) -> dict[str, Any]:
    """One candidate with its numbers, or the reason why it is not a line that can be built."""
    name = str(row.get("name") or "").strip()
    if not name or "," in name or name == _NOTHING:
        raise ElementValidationError(
            f"candidate {place} needs a name, without a comma and other than {_NOTHING!r}"
        )
    for column in ("from_key", "to_key"):
        key = row.get(column)
        if key not in keys.buses:
            raise ElementValidationError(f"candidate {name}: unknown bus key {key!r}")
        if not keys.buses[key].active:
            raise ElementValidationError(f"candidate {name}: {key} is out of service")
    first, second = records[row["from_key"]], records[row["to_key"]]
    if first is second:
        raise ElementValidationError(f"candidate {name} has the same bus at both ends")
    if first.vn_kv != second.vn_kv:
        raise ElementValidationError(
            f"candidate {name} joins {first.vn_kv:g} kV to {second.vn_kv:g} kV, which a line cannot"
        )
    numbers = {"rate_mva": float(row.get("rate_mva") or 0.0)}
    for column in ("r_pu", "x_pu", "b_pu", "capex"):
        if row.get(column) is None:
            raise ElementValidationError(f"candidate {name} needs {column}")
        numbers[column] = float(row[column])
    if numbers["x_pu"] == 0.0:
        raise ElementValidationError(f"candidate {name}: x_pu must not be zero")
    for column in ("r_pu", "capex", "rate_mva"):
        if numbers[column] < 0.0:
            raise ElementValidationError(f"candidate {name}: {column} must not be negative")
    return {"name": name, "from_key": row["from_key"], "to_key": row["to_key"], **numbers}


def _candidates(options: dict[str, Any], keys: Any, document: Any) -> list[dict[str, Any]]:
    records = {bus.key: bus for bus in document.buses}
    checked = [
        _checked(row, place, keys, records)
        for place, row in enumerate(options["candidates"], start=1)
    ]
    names = [row["name"] for row in checked]
    for name in names:
        if names.count(name) > 1:
            raise ElementValidationError(f"candidate name {name} is used more than once")
    return checked


class _Problem:
    """The candidates as VeraGrid's drivers take a problem: a vector in, its objectives out."""

    # Which objectives VeraGrid would plot, the cost against the overloads.
    plot_x_idx, plot_y_idx = 4, 1

    def __init__(self, state: Any, rows: list[dict[str, Any]], options: dict[str, Any]) -> None:
        import VeraGridEngine as vg
        from VeraGridEngine.Devices.Aggregation.investment import Investment
        from VeraGridEngine.Devices.Aggregation.investments_group import InvestmentsGroup
        from VeraGridEngine.Devices.Branches.line import Line
        from VeraGridEngine.Simulations.InvestmentsEvaluation.Problems.power_flow_problem import (
            PowerFlowInvestmentProblem,
        )

        self.rows = rows
        self.grid, self.keys = state.fresh_grid()
        for row in rows:
            line = Line(
                bus_from=self.keys.buses[row["from_key"]],
                bus_to=self.keys.buses[row["to_key"]],
                name=row["name"],
                r=row["r_pu"],
                x=row["x_pu"],
                b=row["b_pu"],
                rate=row["rate_mva"],
            )
            line.active = False
            self.grid.add_line(line)
            group = InvestmentsGroup(name=row["name"])
            self.grid.add_investments_group(group)
            self.grid.add_investment(
                Investment(device=line, name=row["name"], CAPEX=row["capex"], group=group)
            )
        self.own = PowerFlowInvestmentProblem(self.grid, vg.PowerFlowOptions(), 0)
        self.x_min, self.x_max = self.own.x_min, self.own.x_max
        self.rates = [_rate(branch) for branch in self.grid.get_branches()]
        low, high = options["v_min_pu"], options["v_max_pu"]
        self.band = None if low is None and high is None else (low or 0.0, high or math.inf)
        # A bus out of service has no voltage to hold.
        self.weight = np.array([float(bus.active) for bus in self.grid.get_buses()])
        self.unfed: set[str] = set()
        self.trials: dict[tuple[int, ...], _Trial] = {}

    def n_vars(self) -> int:
        return len(self.rows)

    def get_vars_names(self) -> Any:
        return self.own.get_vars_names()

    def get_objectives_names(self) -> Any:
        return self.own.get_objectives_names()

    def get_investments_for_combination(self, x: Any) -> Any:
        return self.own.get_investments_for_combination(x)

    def objective_function(self, x: Any) -> Any:
        """Losses, overloads, voltages, angles, investment and running cost, as VeraGrid has it."""
        built = tuple(int(i) for i in np.flatnonzero(np.asarray(x)))
        if built not in self.trials:
            self.trials[built] = self._try(built, x)
        trial = self.trials[built]
        if trial.total is None:
            return np.array([_NO_SOLUTION, 0.0, 0.0, 0.0, trial.capex, 0.0])
        return np.array(
            [trial.loss_mw, trial.overload, trial.voltage or 0.0, 0.0, trial.capex, 0.0]
        )

    def _try(self, built: tuple[int, ...], x: Any) -> _Trial:
        from VeraGridEngine.Simulations.PowerFlow.power_flow_driver import PowerFlowDriver
        from VeraGridEngine.Utils.scores import get_overload_score, get_voltage_module_score

        trial = _Trial(built, math.fsum(self.rows[i]["capex"] for i in built))
        driver = PowerFlowDriver(
            grid=self.grid,
            options=self.own.pf_options,
            investments_modifiers=self.own.modifier_builder.build_from_investments_list(
                self.own.get_investments_for_combination(x)
            ),
        )
        try:
            driver.run()
        except (ValueError, RuntimeError, ArithmeticError, IndexError):
            return trial
        result = driver.results
        voltage = np.asarray(result.voltage)
        s_from, s_to = np.asarray(result.Sf), np.asarray(result.St)
        if not bool(result.converged) or not all(
            bool(np.all(np.isfinite(values))) for values in (voltage, s_from, s_to)
        ):
            return trial
        dead = {
            id(bus)
            for bus, size in zip(self.grid.get_buses(), np.abs(voltage), strict=True)
            if size == 0.0
        }
        self.unfed.update(
            key for key, load in self.keys.loads.items() if load.active and id(load.bus) in dead
        )
        loading = [
            (loading_pct(rate, a.real, a.imag, b.real, b.imag) or 0.0) / 100.0
            for rate, a, b in zip(self.rates, s_from, s_to, strict=True)
        ]
        score = None
        if self.band is not None:
            size = len(voltage)
            score = float(
                get_voltage_module_score(
                    voltage=voltage,
                    vm_cost=self.weight,
                    vm_max=np.full(size, self.band[1]),
                    vm_min=np.full(size, self.band[0]),
                )
            )
        return trial._replace(
            loss_mw=float(np.sum((s_from + s_to).real)),
            overload=float(
                get_overload_score(
                    loading=np.asarray(loading, dtype=complex),
                    branches_cost=self.own.branches_cost,
                )
            ),
            voltage=score,
        )


def _every_combination(driver: Any) -> None:
    """A search of VeraGrid's plugin kind that leaves nothing out."""
    count = driver.problem.n_vars()
    driver.initialize(max_iter=2**count)
    for x in product((0, 1), repeat=count):
        driver.objective_function(x=np.array(x, dtype=int))
    driver.results.set_best_combination(np.zeros(count, dtype=int))


def _search(problem: _Problem, every: bool) -> None:
    from VeraGridEngine.enumerations import EngineType, InvestmentEvaluationMethod
    from VeraGridEngine.Simulations.InvestmentsEvaluation import (
        investments_evaluation_driver,
        investments_evaluation_options,
    )

    method = (
        InvestmentEvaluationMethod.FromPlugin if every else InvestmentEvaluationMethod.CBA_PINT_TOOT
    )
    investments_evaluation_driver.InvestmentsEvaluationDriver(
        grid=problem.grid,
        options=investments_evaluation_options.InvestmentsEvaluationOptions(
            max_eval=2 ** problem.n_vars() if every else 3 * problem.n_vars(),
            pf_options=problem.own.pf_options,
            solver=method,
            plugin_fcn_ptr=_every_combination,
        ),
        problem=problem,
        engine=EngineType.VeraGrid,
        scn_idx=0,
    ).run()


def _notes(problem: _Problem, every: bool, names: dict[tuple[int, ...], str]) -> list[str]:
    notes = [
        "The total score is VeraGrid's plain sum of numbers of different kinds: the cost in M$, "
        "the losses in MW, 1 for each percent a branch is past its rating and 1 for each pu a "
        "voltage is outside its limits."
    ]
    if problem.band is None:
        notes.append("No voltage limits were given, so the voltages are not in the score.")
    if None in problem.rates:
        notes.append(
            f"{problem.rates.count(None)} branches have no rating and cannot count as overloaded."
        )
    if not every:
        notes.append(
            f"{len(problem.trials)} of the {2 ** problem.n_vars()} combinations were tried: each "
            "candidate alone, all but each, and the candidates added in the order of VeraGrid's "
            "ranking by benefit over cost. One that was not tried may score better."
        )
    unsolved = [names[built] for built, trial in problem.trials.items() if trial.total is None]
    if unsolved:
        notes.append("The power flow has no solution with: " + "; ".join(unsolved) + ".")
    if problem.unfed:
        notes.append(
            "Without supply in some of the combinations, which the score does not count: "
            + ", ".join(sorted(problem.unfed))
            + "."
        )
    return notes


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Score the combinations of the candidate lines and say which comes off best."""
    _exchange, document, _grid, keys = state.require()
    rows = _candidates(options, keys, document)
    count, most = len(rows), int(options["evaluations"])
    # One solve each for none, all, every one alone and every one left out, and for the steps
    # of the ranked order that are none of these.
    ranked = 3 * count - 1
    every = 2**count <= most
    if not every and ranked > most:
        raise ElementValidationError(
            f"{count} candidates need at least {min(ranked, 2**count)} evaluations, got {most}"
        )
    problem = _Problem(state, rows, options)
    _search(problem, every)
    names = {
        built: ", ".join(rows[i]["name"] for i in built) or _NOTHING for built in problem.trials
    }
    # The best first, the cheaper of two that are equal, and those without a solution last.
    trials = sorted(
        problem.trials.values(),
        key=lambda trial: (math.inf if trial.total is None else trial.total, trial.capex),
    )
    unsolved = sum(trial.total is None for trial in trials)
    solved = unsolved < len(trials)
    return Answer(
        method=(
            "VeraGrid's investment evaluation solves an AC power flow for "
            + ("every combination" if every else "a ranked choice of the combinations")
            + " of the candidate lines and adds up cost, losses, overloads and voltages outside "
            "their limits."
        ),
        converged=solved,
        status=(
            "solved" if unsolved == 0 else f"{unsolved} combination(s) have no power flow solution"
        ),
        summary={"best": names[trials[0].built]} if solved else {},
        tables={
            "combinations": [
                {
                    "names": names[trial.built],
                    "capex": trial.capex,
                    "overload_score": trial.overload,
                    "voltage_score": trial.voltage,
                    "loss_mw": trial.loss_mw,
                    "total_score": trial.total,
                }
                for trial in trials
            ]
        },
        notes=[*state.notes, *_notes(problem, every, names)],
    )


__all__ = ["run"]
