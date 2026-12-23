"""Which conductor of a list each line should have, with VeraGrid's catalogue optimisation.

VeraGrid's own problem for its driver is replaced by :class:`_Trial`. In 7.0.4 it leaves out a
line that has one conductor to take, takes the loading of a branch without a rating for an
overload, scores a power flow that did not converge like any other, and calls the first member
of its answers the best whatever it costs.
"""

from __future__ import annotations

import contextlib
import io
import itertools
import math
from dataclasses import dataclass
from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import CaseDocument
from tensa.engines.routines import Answer
from tensa.engines.veragrid.keymap import KeyMap
from tensa.engines.veragrid.repeated import RepeatedPowerFlow
from tensa.engines.veragrid.static import _positions

_NUMBERS = ("vn_kv", "r_ohm_km", "x_ohm_km", "b_us_km", "rate_ka", "cost_usd_km")
_MAY_BE_ZERO = ("r_ohm_km", "b_us_km", "cost_usd_km")
# What VeraGrid's search is told of a choice whose power flow has no solution.
_NO_SOLUTION = 1.0e12


class _Enough(Exception):
    """The evaluations that were asked for are made."""


@dataclass
class _Line:
    """A line that gets a conductor, and those it can take, the cheapest first."""

    key: str
    device: Any
    pool: list[Any]


@dataclass(frozen=True)
class _Choice:
    """What one conductor for each line costs and does."""

    picked: tuple[int, ...]
    capex_usd: float
    loss_mw: float
    overload: float
    voltage: float


def _conductors(rows: list[dict[str, Any]]) -> list[Any]:
    """The conductors of the request as VeraGrid's line types."""
    from VeraGridEngine.Devices.Branches.sequence_line_type import SequenceLineType

    found: dict[str, Any] = {}
    for place, row in enumerate(rows, start=1):
        name = str(row.get("name") or "").strip()
        if not name:
            raise ElementValidationError(f"conductor {place} of the list has no name")
        if name in found:
            raise ElementValidationError(f"two conductors of the list are named {name!r}")
        value = {}
        for column in _NUMBERS:
            if row.get(column) is None:
                raise ElementValidationError(f"conductor {name!r} has no {column}")
            value[column] = float(row[column])
            if value[column] < 0.0 or (value[column] == 0.0 and column not in _MAY_BE_ZERO):
                least = "zero or more" if column in _MAY_BE_ZERO else "above zero"
                raise ElementValidationError(f"{column} of conductor {name!r} must be {least}")
        series = {"R": value["r_ohm_km"], "X": value["x_ohm_km"], "B": value["b_us_km"]}
        found[name] = SequenceLineType(
            name=name,
            Imax=value["rate_ka"],
            Vnom=value["vn_kv"],
            capex=value["cost_usd_km"],
            **series,
            # A balanced power flow does not use the zero sequence. VeraGrid inverts it all the
            # same, so it gets values that can be.
            **{f"{part}0": number for part, number in series.items()},
        )
    return list(found.values())


def _lengths(document: CaseDocument, rows: list[dict[str, Any]]) -> dict[str, float]:
    known = {record.key for record in document.lines}
    others = {record.key for record in document.transformers}
    found: dict[str, float] = {}
    for row in rows:
        key = str(row.get("key") or "")
        if key in others:
            raise ElementValidationError(f"{key} is a transformer, which has no conductor")
        if key not in known:
            raise ElementValidationError(f"{key!r} of the line lengths is not a line of the case")
        if key in found:
            raise ElementValidationError(f"line {key} has two lengths")
        if row.get("km") is None or float(row["km"]) <= 0.0:
            raise ElementValidationError(f"the length of line {key} must be above zero")
        found[key] = float(row["km"])
    return found


def _lines(
    document: CaseDocument, keys: KeyMap, lengths: dict[str, float], conductors: list[Any]
) -> tuple[list[_Line], list[str]]:
    """The lines that get a conductor, and notes on those that stay as they are."""
    lines: list[_Line] = []
    notes: list[str] = []
    off: list[str] = []
    without: list[str] = []
    for key, km in lengths.items():
        device = keys.branches[key]
        if not (device.active and device.bus_from.active and device.bus_to.active):
            off.append(key)
            continue
        voltage = float(device.get_max_bus_nominal_voltage())
        pool = [one for one in conductors if math.isclose(one.Vnom, voltage, rel_tol=1.0e-6)]
        if not pool:
            without.append(f"{key} ({voltage:g} kV)")
            continue
        device.length = km
        lines.append(_Line(key, device, sorted(pool, key=lambda one: float(one.capex))))
    if not lines:
        raise ElementValidationError(
            "no line can be given a conductor: "
            + "; ".join(
                part
                for part, some in (
                    (f"the list has none for the voltage of {', '.join(without)}", without),
                    (f"out of service: {', '.join(off)}", off),
                )
                if some
            )
        )
    left = len(document.lines) - len(lengths)
    if left:
        notes.append(f"{left} of {len(document.lines)} lines have no length and stay as they are.")
    if without:
        notes.append(
            f"No conductor of the list is for the voltage of {', '.join(without)}, so these stay "
            "as they are."
        )
    if off:
        notes.append(f"Out of service, so left as they are: {', '.join(off)}.")
    return lines, notes


class _Trial:
    """The choices as VeraGrid's catalogue driver asks for them, each solved once."""

    plot_x_idx = 3
    plot_y_idx = 1

    def __init__(
        self, grid: Any, keys: KeyMap, document: CaseDocument, lines: list[_Line], most: int
    ) -> None:
        from VeraGridEngine.basic_structures import Logger

        self.grid, self.keys, self.document, self.lines, self.most = grid, keys, document, lines, most
        self.logger = Logger()
        self.found: dict[tuple[int, ...], _Choice | None] = {}
        self.calls = 0
        # The lines VeraGrid chooses for; one conductor is no choice.
        self.open = [i for i, line in enumerate(lines) if len(line.pool) > 1]
        self.branches = [lines[i].device for i in self.open]
        self.pools = [lines[i].pool for i in self.open]
        self.x_min = np.zeros(len(self.open), dtype=int)
        self.x_max = np.array([len(pool) - 1 for pool in self.pools], dtype=int)
        limits = {bus.key: (bus.v_min_pu, bus.v_max_pu) for bus in document.buses}
        given = [limits[key] for key in _positions(grid.buses, keys.buses)]
        self.v_min = np.array([0.0 if low is None else low for low, _high in given])
        self.v_max = np.array([np.inf if high is None else high for _low, high in given])
        self.limited = sum(low is not None or high is not None for low, high in given)

    def n_vars(self) -> int:
        return len(self.open)

    def n_objectives(self) -> int:
        return 4

    def get_objectives_names(self) -> Any:
        return np.array(["losses", "overloads", "voltages", "cost"])

    def get_vars_names(self) -> Any:
        return np.array([self.lines[i].key for i in self.open])

    def objective_function(self, x: Any) -> Any:
        """Losses, overloads, voltages and cost of one choice, for VeraGrid's search."""
        self.calls += 1
        if self.calls > self.most or len(self.found) >= self.most:
            raise _Enough
        choice = self.solve([int(value) for value in x])
        if choice is None:
            return np.array([_NO_SOLUTION, _NO_SOLUTION, _NO_SOLUTION, _NO_SOLUTION])
        return np.array([choice.loss_mw, choice.overload, choice.voltage, choice.capex_usd])

    def solve(self, x: list[int]) -> _Choice | None:
        """Put the conductors on the lines and solve the power flow; None without a solution."""
        from VeraGridEngine.Simulations.CatalogueOptimization.catalogue_utils import (
            template_capex,
        )
        from VeraGridEngine.Utils.scores import get_overload_score, get_voltage_module_score

        picked = [0] * len(self.lines)
        for place, value in zip(self.open, x, strict=True):
            picked[place] = value
        name = tuple(picked)
        if name in self.found:
            return self.found[name]
        capex = 0.0
        for line, value in zip(self.lines, picked, strict=True):
            line.device.apply_template(
                obj=line.pool[value],
                Sbase=float(self.grid.Sbase),
                freq=float(self.grid.fBase),
                logger=self.logger,
                # VeraGrid's own six decimals lose the resistance of a short line.
                decimals_rounding=14,
            )
            capex += template_capex(branch=line.device, template=line.pool[value])
        network = RepeatedPowerFlow(self.grid, self.keys, self.document)
        solved = network.solve()
        choice = None
        if solved is not None:
            # In percent, so an overload counts what it is past its rating. One without a
            # rating has none.
            loading = np.array([(value or 0.0) for value in network.loadings(solved)])
            size = np.abs(solved.voltage)
            choice = _Choice(
                picked=name,
                capex_usd=capex,
                loss_mw=float((solved.s_from + solved.s_to).real.sum()),
                overload=float(
                    get_overload_score(
                        loading=loading, branches_cost=np.ones(len(loading)), threshold=100.0
                    )
                ),
                voltage=float(
                    get_voltage_module_score(
                        voltage=solved.voltage,
                        # Nothing is at a voltage where nothing holds one.
                        vm_cost=np.where(size > 0.0, 1.0, 0.0),
                        vm_max=self.v_max,
                        vm_min=self.v_min,
                    )
                ),
            )
        self.found[name] = choice
        return choice


def _search(trial: _Trial, evaluations: int) -> bool:
    """Try the choices, all of them where there are few enough. Says whether all were."""
    from VeraGridEngine.Devices.multi_circuit import MultiCircuit
    from VeraGridEngine.Simulations.CatalogueOptimization.catalogue_optimization_driver import (
        CatalogueOptimizationDriver,
        CatalogueOptimizationOptions,
    )

    if math.prod(len(pool) for pool in trial.pools) <= evaluations:
        for x in itertools.product(*(range(len(pool)) for pool in trial.pools)):
            trial.solve(list(x))
        return True
    # VeraGrid begins with the first conductor of each line, which is the cheapest one. The one
    # with the highest rating on each line says whether the overloads can be met at all.
    if evaluations > 1:
        trial.solve([
            max(range(len(pool)), key=lambda i, pool=pool: float(pool[i].Imax))  # type: ignore[misc]
            for pool in trial.pools
        ])
    before = np.random.get_state()
    np.random.seed(0)
    try:
        driver = CatalogueOptimizationDriver(
            # A driver lets nothing be written into its grid while it runs, and every choice is
            # written into the lines. The grid of this study is no one else's, so the driver,
            # which asks the problem for everything, is given an empty one.
            grid=MultiCircuit(), options=CatalogueOptimizationOptions(max_eval=evaluations), problem=trial
        )
        # The search prints a line for each generation.
        with contextlib.redirect_stdout(io.StringIO()), contextlib.suppress(_Enough):
            driver.run()
    finally:
        np.random.set_state(before)
    return False


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Give each line that has a length the conductor of the best choice."""
    _exchange, document, _held_grid, _held_keys = state.require()
    grid, keys = state.fresh_grid()
    conductors = _conductors(options["conductors"])
    lengths = _lengths(document, options["lengths"])
    network = RepeatedPowerFlow(grid, keys, document)
    now = network.solve()
    if now is not None and not np.any(now.voltage):
        raise ElementValidationError(
            "the choice of conductors needs a generator in service that holds a voltage"
        )
    lines, left_alone = _lines(document, keys, lengths, conductors)
    evaluations = int(options["evaluations"])
    trial = _Trial(grid, keys, document, lines, evaluations)
    every = _search(trial, evaluations)

    worth = float(options["loss_value_usd_mw"])
    choices = sorted(
        (choice for choice in trial.found.values() if choice is not None),
        key=lambda choice: (
            round(choice.overload, 6),
            round(choice.voltage, 9),
            choice.capex_usd + worth * choice.loss_mw,
            choice.loss_mw,
            choice.picked,
        ),
    )
    notes = [*state.notes, *network.notes(), *left_alone]
    notes.append(
        "The best choice is the one with the least overloads, then the least voltages past their "
        "limits, then the lowest cost"
        + (f" with a MW of losses worth ${worth:g}." if worth else ", in which losses count nothing.")
    )
    if not trial.limited:
        notes.append("The case has no voltage limits, so the voltage score is zero.")
    unsolved = sum(choice is None for choice in trial.found.values())
    if unsolved:
        notes.append(
            f"{unsolved} of the {len(trial.found)} choices tried have no power flow solution and "
            "are not listed."
        )
    if now is None:
        notes.append("The power flow of the case as it is has no solution.")
    method = (
        "VeraGrid applies the conductors to the lines and solves an AC power flow for "
        + (
            "every possible choice."
            if every
            else f"{len(trial.found)} choices, which its genetic search (NSGA-III, fixed seed) "
            "makes from the ones before; a better one can exist."
        )
    )
    loss_before = None if now is None else float((now.s_from + now.s_to).real.sum())
    if not choices:
        return Answer(
            method=method,
            converged=False,
            status="no choice of conductors tried has a power flow solution",
            summary={"loss_before_mw": loss_before},
            notes=notes,
        )
    best = choices[0]
    return Answer(
        method=method,
        summary={
            "capex_usd": best.capex_usd,
            "loss_mw": best.loss_mw,
            "loss_before_mw": loss_before,
        },
        tables={
            "lines": [
                {
                    "key": line.key,
                    "conductor": line.pool[value].name,
                    "cost_usd": float(line.pool[value].capex) * lengths[line.key],
                }
                for line, value in zip(lines, best.picked, strict=True)
            ],
            "choices": [
                {
                    "choice": place,
                    "capex_usd": choice.capex_usd,
                    "loss_mw": choice.loss_mw,
                    "overload_score": choice.overload,
                    "voltage_score": choice.voltage,
                }
                for place, choice in enumerate(choices, start=1)
            ],
        },
        notes=notes,
    )


__all__ = ["run"]
