"""The outages of a list, once or at every step of a load profile, by one rule for every engine.

An engine gives the flows of its network with one element out. What the study makes of them
is here: the worst outage of each step, how full each branch gets, and how often it is past
the limit.

A DC power flow is linear in the injections, and every injection of the study is a constant
plus the step's factor times another one, so the flows of an outage at any factor lie on the
line through two solutions, as long as the same references meet the balance. A branch whose loss leaves nothing without supply needs none of
its own: what it carried spreads over the others in fixed shares (its outage factors).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import CaseDocument, LineRecord, TransformerRecord
from tensa.engines.loading import dc_loading_pct
from tensa.engines.routines import Answer
from tensa.engines.supply import leave_load_dark, with_supply

#: The outages whose flows are held at once.
_BLOCK = 256
#: Closer to one than this, the share of a branch's own transfer that comes back over it says
#: that nothing else carries it.
_ALONE = 1.0e-7
#: Loadings this close, in percent, and voltages, in per unit, are the same: the first outage,
#: branch or bus is named. Each engine rounds its own way, and two units often hold one voltage.
_SAME_PCT = 1.0e-6
_SAME_PU = 1.0e-7
#: A value this far past its limit is at it: a dispatch that ends on a limit is one the next
#: solution is a rounding error to either side of.
PAST_PCT = 1.0e-4
PAST_PU = 1.0e-6
#: Two DC solutions of one case agree to this, relative to the largest flow.
_SAME_FLOW = 1.0e-6


@dataclass(frozen=True)
class DcNetwork:
    """What a DC power flow makes of the branches: the flow of one is its susceptance times
    the angle between its ends, plus a constant."""

    ends: Any
    """The places of the two buses of each branch, one row per branch."""
    susceptance: Any
    """Zero for a branch that is off."""
    held: Any
    """Which buses have an angle that does not move: the references."""


class OutageNetwork(Protocol):
    """What the study needs of an engine's network. Arrays go by ``branch_keys``."""

    @property
    def branch_keys(self) -> Sequence[str]: ...

    @property
    def rates(self) -> Sequence[float | None]: ...

    def is_on(self, key: str) -> bool:
        """Whether the network is another one without this branch or unit, which it is not
        when the element is out of service already."""

    def scale(self, factor: float) -> None:
        """The loads of the case, and what follows them, times ``factor``."""

    def loadings(self, out: str | None) -> Any | None:
        """The loadings of an AC power flow in percent with ``out`` out of service; not a
        number where there is none, and None without a solution."""

    def flows(self, out: str | None) -> Any | None:
        """The same for the MW of a DC power flow."""

    def is_linear(self, out: str | None) -> bool:
        """Whether the same buses are the references at every step with ``out`` out."""

    def dc_network(self) -> DcNetwork | None:
        """The DC network with everything in service, where the engine can tell."""


def read_outages(document: CaseDocument, requested: Sequence[str] | None) -> list[str]:
    """The elements asked for, or every branch that carries something: one in service between
    two buses in service."""
    branches: list[LineRecord | TransformerRecord] = [*document.lines, *document.transformers]
    if requested is None:
        off = {bus.number for bus in document.buses if not bus.in_service}
        found = [
            branch.key
            for branch in branches
            if branch.in_service and branch.from_bus not in off and branch.to_bus not in off
        ]
    else:
        known = {branch.key for branch in branches} | {unit.key for unit in document.generators}
        for key in requested:
            if key not in known:
                raise ElementValidationError(
                    f"outages names {key!r}, which is not a branch or generator of the case"
                )
        found = list(dict.fromkeys(requested))
    if not found:
        raise ElementValidationError("there is no branch or generator to take out")
    return found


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


def extremes(
    keys: Sequence[str], loadings: Any, bus_keys: Sequence[str], volts: Any
) -> dict[str, Any]:
    """The highest loading, the lowest and the highest voltage of a solved outage and the first
    element with each. A value that is not a number is of an element that carries nothing."""
    row: dict[str, Any] = {}
    for name, names, values, sign, within in (
        ("max_loading", keys, loadings, 1.0, _SAME_PCT),
        ("v_min", bus_keys, volts, -1.0, _SAME_PU),
        ("v_max", bus_keys, volts, 1.0, _SAME_PU),
    ):
        sizes = sign * np.asarray(values, dtype=float)
        if np.all(np.isnan(sizes)):
            continue
        most = np.nanmax(sizes)
        unit = "pct" if name == "max_loading" else "pu"
        row[f"{name}_{unit}"] = float(sign * most)
        row[f"{name}_key"] = names[int(np.flatnonzero(sizes >= most - within)[0])]
    return row


class OutageReader:
    """Reads one solved outage for the ``contingency`` study. What counts as a violation is one
    loading limit, and each bus's own voltage limits with those of the request where the case
    has none."""

    def __init__(
        self,
        branch_keys: Sequence[str],
        bus_keys: Sequence[str],
        document: CaseDocument,
        options: dict[str, Any],
    ) -> None:
        self.branch_keys, self.bus_keys = branch_keys, bus_keys
        self.loading = float(options["loading_limit_pct"])
        records = {bus.key: bus for bus in document.buses}
        self.low, self.high = (
            [
                options[name] if (own := getattr(records[key], name)) is None else own
                for key in self.bus_keys
            ]
            for name in ("v_min_pu", "v_max_pu")
        )

    def read(
        self, outage: str, loadings: Any, voltages: list[float | None] | None
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """The row of one solved outage and its violations."""
        row = {**_unsolved_row(outage), "solved": True}
        found: list[tuple[str, str, float, float]] = []
        volts = [float("nan") if size is None else size for size in voltages or []]
        row.update(extremes(self.branch_keys, loadings, self.bus_keys, volts))
        for place in np.flatnonzero(loadings > self.loading + PAST_PCT).tolist():
            found.append((self.branch_keys[place], "loading", loadings[place], self.loading))
        # A bus without supply has no voltage to check.
        for key, size, low, high in zip(
            self.bus_keys, voltages or [None] * len(self.bus_keys), self.low, self.high, strict=True
        ):
            if size is None:
                continue
            if low is not None and size < low - PAST_PU:
                found.append((key, "v_min", size, float(low)))
            if high is not None and size > high + PAST_PU:
                found.append((key, "v_max", size, float(high)))
        row["violations"] = len(found)
        return row, [
            {"outage": outage, "key": key, "quantity": quantity, "value": float(value), "limit": at}
            for key, quantity, value, at in found
        ]


def outage_answer(
    document: CaseDocument,
    outages: Sequence[str],
    answers: dict[str, tuple[dict[str, Any], list[dict[str, Any]]]],
    *,
    method: str,
    notes: list[str],
) -> Answer:
    """The ``contingency`` study: what :class:`OutageReader` read of each outage that has a
    solution, in the order they were asked for."""
    rows = with_supply(
        document, [answers[key][0] if key in answers else _unsolved_row(key) for key in outages]
    )
    not_solved = len(outages) - len(answers)
    return Answer(
        method=method,
        status="solved" if not_solved == 0 else f"{not_solved} outage(s) did not solve",
        summary={
            "studied": len(rows),
            "with_violations": sum(row["violations"] > 0 for row in rows),
            "not_solved": not_solved,
            "with_load_lost": leave_load_dark(rows),
        },
        tables={
            "outages": rows,
            "violations": [item for key in outages if key in answers for item in answers[key][1]],
        },
        notes=notes,
    )


def _first_highest(values: Any) -> Any:
    """The place of the highest value of each row, the first of those that are the same. A
    row with no value gives the first place."""
    filled = np.where(np.isnan(values), -np.inf, values)
    return np.argmax(filled >= filled.max(axis=1, keepdims=True) - _SAME_PCT, axis=1)


class _Record:
    """The worst of what has been seen, whatever order the outages come in."""

    def __init__(self, outages: list[str], branches: int, steps: int, limit: float) -> None:
        self.outages, self.limit = outages, limit
        self.solved = 0
        self.not_solved = 0
        self.step_value = np.full(steps, np.nan)
        self.step_outage = np.full(steps, -1)
        self.step_branch = np.full(steps, -1)
        self.step_over = np.zeros(steps, dtype=int)
        self.past_limit = np.zeros(steps, dtype=bool)
        self.highest = np.full((steps, branches), np.nan)
        self.worst_outage = np.full((steps, branches), -1)
        self.times_over = np.zeros(branches, dtype=int)

    def add(self, step: int, places: Any, values: Any) -> None:
        """The loadings of solved outages (rows) on the branches (columns) at one step."""
        self.solved += len(places)
        if not values.size:
            return
        over = values > self.limit + PAST_PCT
        self.times_over += over.sum(axis=0)
        self.past_limit[step] |= bool(over.any())
        branch = _first_highest(values)
        peaks = values[np.arange(len(places)), branch]
        if not np.all(np.isnan(peaks)):
            row = int(_first_highest(peaks[None, :])[0])
            if self._beats(peaks[row], places[row], self.step_value[step], self.step_outage[step]):
                self.step_value[step], self.step_outage[step] = peaks[row], places[row]
                self.step_branch[step], self.step_over[step] = branch[row], over[row].sum()
        rows = _first_highest(values.T)
        best = values[rows, np.arange(values.shape[1])]
        place = np.asarray(places)[rows]
        taken = self._beats(best, place, self.highest[step], self.worst_outage[step])
        self.highest[step] = np.where(taken, best, self.highest[step])
        self.worst_outage[step] = np.where(taken, place, self.worst_outage[step])

    @staticmethod
    def _beats(value: Any, place: Any, best: Any, best_place: Any) -> Any:
        """Higher, or the same and earlier in the list of outages."""
        first = ~np.isnan(value) & np.isnan(best)
        with np.errstate(invalid="ignore"):
            higher = value > best + _SAME_PCT
            same = (np.abs(value - best) <= _SAME_PCT) & (place < best_place)
        return first | higher | same


def _own_solutions(
    network: OutageNetwork, keys: Sequence[str | None], factors: Sequence[float] = (0.0, 1.0)
) -> dict[str | None, Any]:
    """The flows of each outage at some factors, from the engine's own power flow."""
    found: dict[str | None, list[Any]] = {key: [] for key in keys}
    for factor in factors:
        network.scale(factor)
        for key in keys:
            found[key].append(network.flows(key))
    return {
        key: None if any(part is None for part in parts) else np.array(parts)
        for key, parts in found.items()
    }


class _Factors:
    """The share of a lost branch's flow that every other branch takes over."""

    def __init__(self, network: DcNetwork, base: Any) -> None:
        from scipy.sparse import coo_matrix  # type: ignore[import-untyped]
        from scipy.sparse.linalg import splu  # type: ignore[import-untyped]

        live = ~np.isnan(base).any(axis=0) & (network.susceptance != 0.0)
        self.on = np.flatnonzero(live)
        self.ends = np.asarray(network.ends)[self.on]
        self.susceptance = np.asarray(network.susceptance, dtype=float)[self.on]
        if not np.all(np.isfinite(self.susceptance)):
            raise ValueError("a branch has no reactance")
        self.count = base.shape[1]
        buses = len(network.held)
        # A bus that no live branch reaches has no angle to solve for.
        free = np.zeros(buses, dtype=bool)
        free[self.ends] = True
        free &= ~np.asarray(network.held, dtype=bool)
        self.place = np.full(buses, -1)
        self.place[free] = np.arange(int(free.sum()))
        self.size = int(free.sum())
        rows, columns, values = [], [], []
        for a, b, sign in ((0, 0, 1.0), (1, 1, 1.0), (0, 1, -1.0), (1, 0, -1.0)):
            first, second = self.place[self.ends[:, a]], self.place[self.ends[:, b]]
            both = (first >= 0) & (second >= 0)
            rows.append(first[both])
            columns.append(second[both])
            values.append(sign * self.susceptance[both])
        matrix = coo_matrix(
            (np.concatenate(values), (np.concatenate(rows), np.concatenate(columns))),
            shape=(self.size, self.size),
        )
        self.solver = splu(matrix.tocsc()) if self.size else None
        self.position = {int(branch): i for i, branch in enumerate(self.on)}

    def of(self, branches: Any) -> tuple[Any, Any]:
        """One row per lost branch, and which of them another path can stand in for."""
        lost = np.array([self.position[int(branch)] for branch in branches], dtype=int)
        columns = np.arange(len(lost))
        transfer = np.zeros((self.size, len(lost)))
        for side, sign in ((0, 1.0), (1, -1.0)):
            place = self.place[self.ends[lost, side]]
            transfer[place[place >= 0], columns[place >= 0]] += sign
        angles = np.zeros((self.size + 1, len(lost)))
        if self.solver is not None:
            angles[:-1] = self.solver.solve(transfer)
        # The last row stands for the references, whose place is -1.
        first, second = (angles[self.place[self.ends[:, side]]] for side in (0, 1))
        shares = self.susceptance[:, None] * (first - second)
        rest = 1.0 - shares[lost, columns]
        possible = np.abs(rest) > _ALONE
        rows = np.zeros((len(lost), self.count))
        rows[:, self.on] = (shares / np.where(possible, rest, 1.0)).T
        return rows, possible


def _factors(network: OutageNetwork, base: Any, keys: list[str], place: dict[str, int]) -> Any:
    """The factors of the engine's DC network, where they give back its own answer."""
    dc = network.dc_network()
    if dc is None:
        return None
    try:
        factors = _Factors(dc, base)
    except (ValueError, RuntimeError):
        return None
    usable = [place[key] for key in keys if place[key] in factors.position]
    if not usable:
        return None
    # The first outage the factors cover is also solved by the engine, as a check of what was
    # read of its network.
    for start in range(0, len(usable), _BLOCK):
        rows, possible = factors.of(usable[start : start + _BLOCK])
        if possible.any():
            first = int(np.argmax(possible))
            lost = usable[start + first]
            network.scale(1.0)
            own = network.flows(network.branch_keys[lost])
            if own is None:
                return None
            mine = _after(base[1], rows[first][None, :], np.array([lost]))[0]
            size = max(1.0, float(np.nanmax(np.abs(base[1]))))
            agree = np.array_equal(np.isnan(own), np.isnan(mine)) and bool(
                np.all(np.nan_to_num(np.abs(own - mine)) <= _SAME_FLOW * size)
            )
            return factors if agree else None
    return None


def _after(flows: Any, shares: Any, lost: Any) -> Any:
    """The flows with each of ``lost`` out, one row for each."""
    after = flows[None, :] + shares * flows[lost][:, None]
    after[np.arange(len(lost)), lost] = np.nan
    return after


def dc_outages(
    network: OutageNetwork,
    outages: list[str],
    profile: list[float],
    take: Callable[[int, Any, Any], None],
) -> bool:
    """Every outage at every step in DC; whether the intact case has a solution.

    ``take`` is given a step, the places of some outages in the list, and their loadings, one
    row for each. An outage it is never given has no solution.
    """
    linear = network.is_linear(None)
    base = _own_solutions(network, [None], (0.0, 1.0) if linear else profile)[None]
    if base is None:
        return False
    place = {key: i for i, key in enumerate(network.branch_keys)}
    limits = network.rates
    at = {key: i for i, key in enumerate(outages)}

    def add_lines(keys: list[str], lines: dict[Any, Any], linear: bool) -> None:
        solved = [key for key in keys if lines[key] is not None]
        for start in range(0, len(solved), _BLOCK):
            block = solved[start : start + _BLOCK]
            points = np.array([lines[key] for key in block])
            places = np.array([at[key] for key in block])
            for step, factor in enumerate(profile):
                flows = (
                    points[:, 0] + factor * (points[:, 1] - points[:, 0])
                    if linear
                    else points[:, step]
                )
                take(step, places, dc_loading_pct(limits, flows))

    off = [key for key in outages if not network.is_on(key)]
    add_lines(off, dict.fromkeys(off, base), linear)
    branches = [key for key in outages if key in place and network.is_on(key)]
    alone = [key for key in outages if key not in place and network.is_on(key)]
    factors = (
        _factors(network, base, branches, place) if linear and len(branches) > 1 else None
    )
    if factors is None:
        alone += branches
    else:
        alone += [key for key in branches if place[key] not in factors.position]
        usable = [key for key in branches if place[key] in factors.position]
        for start in range(0, len(usable), _BLOCK):
            block = usable[start : start + _BLOCK]
            lost = np.array([place[key] for key in block])
            shares, possible = factors.of(lost)
            alone += [key for key, fine in zip(block, possible, strict=True) if not fine]
            places = np.array([at[key] for key in block])[possible]
            shares, lost = shares[possible], lost[possible]
            for step, factor in enumerate(profile):
                flows = _after(base[0] + factor * (base[1] - base[0]), shares, lost)
                take(step, places, dc_loading_pct(limits, flows))
    for start in range(0, len(alone), _BLOCK):
        part = alone[start : start + _BLOCK]
        lines = [key for key in part if network.is_linear(key)]
        add_lines(lines, _own_solutions(network, lines), True)
        others = [key for key in part if key not in set(lines)]
        add_lines(others, _own_solutions(network, others, profile), False)
    return True


def _ac(network: OutageNetwork, outages: list[str], profile: list[float], record: _Record) -> int:
    """Every step of the profile in AC; how many steps the intact case has a solution at."""
    intact_steps = 0
    for step, factor in enumerate(profile):
        network.scale(factor)
        intact = network.loadings(None)
        if intact is None:
            record.not_solved += len(outages)
            continue
        intact_steps += 1
        for place, key in enumerate(outages):
            found = network.loadings(key) if network.is_on(key) else intact
            if found is None:
                record.not_solved += 1
            else:
                record.add(step, np.array([place]), found[None, :])
    return intact_steps


def study_outages(
    network: OutageNetwork,
    document: CaseDocument,
    options: dict[str, Any],
    *,
    method: str,
    notes: Sequence[str] = (),
) -> Answer:
    """Take each element out at every step and answer with the ``contingency_series`` study."""
    profile = [float(value) for value in options["load_profile"]]
    step_h = float(options["step_min"]) / 60.0
    outages = read_outages(document, options["outages"])
    keys = list(network.branch_keys)
    record = _Record(outages, len(keys), len(profile), float(options["loading_limit_pct"]))
    said = list(notes)
    if options["method"] == "dc":
        intact_steps = len(profile) if dc_outages(network, outages, profile, record.add) else 0
        record.not_solved = len(profile) * len(outages) - record.solved
    else:
        intact_steps = _ac(network, outages, profile, record)
        if 0 < intact_steps < len(profile):
            said.append(
                f"{len(profile) - intact_steps} step(s) have no solution with every element in "
                "service, so none of their outages counts as solved."
            )
    if not intact_steps or not record.solved:
        return Answer(
            method=method,
            converged=False,
            status="the case has no solution at any step"
            if not intact_steps
            else "no outage has a solution at any step",
            summary={"steps": len(profile), "not_solved": len(profile) * len(outages)},
            notes=said,
        )
    rated = [
        i
        for i, (key, rate) in enumerate(zip(keys, network.rates, strict=True))
        if rate is not None and rate > 0.0 and network.is_on(key)
    ]
    unrated = sum(network.is_on(key) for key in keys) - len(rated)
    if unrated:
        said.append(f"{unrated} branch(es) in service have no rating and so no loading.")
    if record.not_solved:
        said.append("An outage with no solution gives no loading.")

    def number(value: Any) -> float | None:
        return None if np.isnan(value) else float(value)

    steps = [
        {
            "step": step,
            "outage": outages[record.step_outage[step]] if record.step_outage[step] >= 0 else None,
            "max_loading_pct": number(record.step_value[step]),
            "max_loading_key": keys[record.step_branch[step]]
            if record.step_branch[step] >= 0
            else None,
            "violations": int(record.step_over[step]),
        }
        for step in range(len(profile))
    ]
    worst_step = _first_highest(record.highest.T)
    branches = []
    for i in rated:
        step = int(worst_step[i])
        value = number(record.highest[step, i])
        branches.append(
            {
                "key": keys[i],
                "max_loading_pct": value,
                "outage": None if value is None else outages[record.worst_outage[step, i]],
                "step": None if value is None else step,
                "times_over": int(record.times_over[i]),
            }
        )
    return Answer(
        method=method,
        status=f"{record.not_solved} outage(s) have no solution" if record.not_solved else "solved",
        summary={
            "steps": len(profile),
            "steps_with_violations": int(record.past_limit.sum()),
            "not_solved": record.not_solved,
        },
        tables={"steps": steps, "branches": branches},
        curves={
            "loading": {
                "x": [step * step_h for step in range(len(profile))],
                "lines": {keys[i]: [number(value) for value in record.highest[:, i]] for i in rated},
            }
        },
        notes=said,
    )


__all__ = [
    "DcNetwork",
    "OutageNetwork",
    "OutageReader",
    "dc_outages",
    "extremes",
    "outage_answer",
    "read_outages",
    "study_outages",
]
