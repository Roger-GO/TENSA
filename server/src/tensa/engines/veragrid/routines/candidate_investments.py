"""What could be built against the overloads of a case, with VeraGrid's candidate generator.

VeraGrid 7.0.4 looks for overloads with the active power of one end of a branch, passes over
the outage of a branch without a rating, and lists a branch that is overloaded anyway once more
for every outage there is. The search for them is therefore done here, on VeraGrid's power flow
and outage factors. The candidates, their sizes and their prices are VeraGrid's.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from tensa.engines.loading import loading_pct
from tensa.engines.routines import Answer
from tensa.engines.veragrid.routines.contingency import _bridges
from tensa.engines.veragrid.static import _positions, _rate

_METHOD = (
    "An AC power flow of VeraGrid finds the overloads of the intact case, and its outage factors "
    "what active power each other branch takes over when one is lost. Its candidate generator "
    "then sizes, prices and ranks what could be built, by its estimate from flow factors. Each "
    "candidate is built in a copy of the case and the search for overloads made again."
)


def _driver(grid: Any, options: dict[str, Any]) -> Any:
    """VeraGrid's candidate generator with a search for overloads of its own."""
    import VeraGridEngine as vg
    from VeraGridEngine.Simulations.InvestmentsEvaluation.CandidateGeneration.candidate_generation_driver import (
        CandidateGenerationDriver,
        ViolationRecord,
    )
    from VeraGridEngine.Simulations.InvestmentsEvaluation.CandidateGeneration.candidate_generation_options import (
        CandidateGenerationOptions,
    )

    class Driver(CandidateGenerationDriver):  # type: ignore[misc]
        # What the last search found, and how many branches the candidates are made for.
        found: list[Any]
        most: int = int(options["corridors"])

        def _run_ac_pf(self, grid: Any, t_idx: int | None = None) -> tuple[bool, Any, Any]:
            solved = vg.power_flow(grid, self.pf_options)
            self.solved_grid = grid
            self.ends = np.asarray(solved.Sf), np.asarray(solved.St)
            voltages = np.abs(np.asarray(solved.voltage))
            good = bool(solved.converged) and all(
                bool(np.all(np.isfinite(end))) for end in (*self.ends, voltages)
            )
            return good, self.ends[0].real, voltages

        def _screen(self, nc: Any, lodf: Any, base_flow: Any, **_thresholds: float) -> list[Any]:
            self.found = self._overloads(np.asarray(lodf), base_flow)
            worst: dict[int, float] = {}
            for item in self.found:
                worst[item.monitored_idx] = max(worst.get(item.monitored_idx, 0.0), item.loading)
            chosen = set(sorted(worst, key=lambda i: -worst[i])[: self.most])
            return [item for item in self.found if item.monitored_idx in chosen]

        def _overloads(self, lodf: Any, flows: Any) -> list[Any]:
            """Those of the intact network, and of each outage that puts a branch past its rating.

            A branch that is past it with nothing out has a second entry for the worst outage.
            """
            branches = self.solved_grid.get_branches()
            split = _bridges(self.solved_grid)
            taken = np.array(
                [i for i, item in enumerate(branches) if item.active and id(item) not in split],
                dtype=int,
            )
            s_from, s_to = self.ends
            found = []
            for i, branch in enumerate(branches):
                rate = _rate(branch)
                if rate is None or not branch.active:
                    continue
                # The active power the branch takes over goes in at one end and out at the other.
                more = np.concatenate([[0.0], lodf[i, taken] * flows[taken]])
                more[1:][taken == i] = 0.0
                size = np.maximum(np.abs(s_from[i] + more), np.abs(s_to[i] - more))
                over = size > rate * (1.0 + 1.0e-6)
                if over[0]:
                    worst = int(np.argmax(size))
                    listed = [0] if size[worst] <= size[0] * (1.0 + 1.0e-6) else [0, worst]
                else:
                    listed = np.flatnonzero(over).tolist()
                for case in listed:
                    out = int(taken[case - 1]) if case else -1
                    way = 1.0 if flows[i] + more[case] >= 0.0 else -1.0
                    found.append(
                        ViolationRecord(
                            monitored_idx=i,
                            monitored_name=str(branch.name),
                            flow=way * float(size[case]),
                            limit=rate,
                            outage_idx=out,
                            outage_name=str(branches[out].name) if case else "",
                        )
                    )
            return found

        def _screen_voltage(self, **_given: Any) -> list[Any]:
            # The study is of overloads, and a case has no voltage limits.
            return []

        def left(self, candidate: Any) -> int | None:
            """How many overloads there are with the candidate built."""
            self._verify(candidate, set(), set())
            return len(self.found) if candidate.verification_converged else None

    return Driver(
        grid=grid,
        scn_idx=0,
        options=CandidateGenerationOptions(
            # By VeraGrid's rule, how many of the nearest buses to try a new line to. A case has
            # no coordinates, so there are none.
            top_n_corridors=0,
            verify_top_k=0,
            battery_duration_hours=float(options["battery_hours"]),
            max_injection_mw=float(options["max_injection_mw"]),
            static_gen_cost_per_mw=float(options["generator_cost_per_mw"]),
            battery_cost_per_mwh=float(options["battery_cost_per_mwh"]),
            line_cost_per_mva=float(options["line_cost_per_mva"]),
            # There are no candidates of this kind.
            shunt_cost_per_mvar=0.0,
        ),
        # Off, or VeraGrid answers a case without a solution with that of a linear method.
        pf_options=vg.PowerFlowOptions(retry_with_other_methods=False),
    )


def _row(candidate: Any, names: list[str]) -> dict[str, Any]:
    """One candidate, with the most overloaded of the branches it is meant for."""
    from VeraGridEngine.enumerations import CandidateKind

    to_bus = None
    if candidate.kind == CandidateKind.NewLine:
        kind, size = "line", candidate.rate
        bus, to_bus = candidate.bus_from.name, candidate.bus_to.name
        name = f"line {bus} to {to_bus}"
    elif candidate.kind == CandidateKind.Upgrade:
        branch = candidate.target_branch
        kind, size = "upgrade", candidate.new_rate
        bus, to_bus = branch.bus_from.name, branch.bus_to.name
        name = f"upgrade {branch.name}"
    else:
        kind = "battery" if candidate.kind == CandidateKind.Battery else "generator"
        bus, size = candidate.injection_bus.name, candidate.injection_p
        name = f"{kind} {bus}"
    relieved = max(candidate.relieved_violations, key=lambda item: item.loading)
    return {
        "name": name,
        "kind": kind,
        "bus": bus,
        "to_bus": to_bus,
        "size": float(size),
        "cost_usd": float(candidate.capex),
        "relieves": names[relieved.monitored_idx],
    }


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Find the overloads, let VeraGrid propose what to build, and try each proposal."""
    grid, keys = state.fresh_grid()
    # VeraGrid tells the elements apart by their names.
    for devices in (keys.buses, keys.branches):
        for key, device in devices.items():
            device.name = key
    for branch in keys.branches.values():
        branch.contingency_factor = 1.0
    names = _positions(grid.get_branches(), keys.branches)
    driver = _driver(grid, options)
    driver.run()
    if not driver.results.base_case_converged:
        return Answer(
            method=_METHOD,
            converged=False,
            status="the power flow of the case did not converge",
            notes=list(state.notes),
        )
    found = list(driver.found)
    notes = [
        *state.notes,
        "The rating is the same with a branch out as without. A branch that is overloaded with "
        "nothing out is listed once more, for the worst outage, if one makes it worse.",
        "What an outage does to the voltages and the reactive power is not counted.",
    ]
    split = len(_bridges(grid))
    if split:
        notes.append(
            f"The loss of any of {split} branches would split the network, and is not among the "
            "outages."
        )
    rows: list[dict[str, Any]] = []
    left: dict[tuple[str, float], int | None] = {}
    for candidate in (*driver.results.candidates, *driver.results.injection_candidates):
        row = _row(candidate, names)
        # A battery gives what the new unit at its bus does, and is tried as one: VeraGrid would
        # have it hold 1 pu, whatever the bus is held to.
        place = (row["bus"] if row["to_bus"] is None else row["name"], row["size"])
        if place not in left:
            left[place] = driver.left(candidate)
        rows.append({**row, "overloads_left": left[place]})
    if found:
        overloaded = len({item.monitored_idx for item in found})
        if overloaded > driver.most:
            notes.append(
                f"The candidates are for the {driver.most} most overloaded of {overloaded} branches."
            )
        notes += [
            "VeraGrid lists a candidate if it reckons that it clears one overload or more by "
            "itself, and reckons with a new line that carries its whole rating.",
            "A new line is one more circuit like the overloaded one. An upgrade is priced as a "
            "whole branch of the new rating and keeps the impedance of the old one. A new unit "
            "gives active power only.",
        ]
    return Answer(
        method=_METHOD,
        status="solved" if found else "no branch is past its rating, so nothing needs to be built",
        summary={"overloads": len(found), "candidates": len(rows)},
        tables={
            "overloads": [
                {
                    "key": names[item.monitored_idx],
                    "outage": None if item.is_base_case else names[item.outage_idx],
                    "loading_pct": loading_pct(item.limit, item.flow, 0.0, -item.flow, 0.0),
                }
                for item in found
            ],
            "candidates": rows,
        },
        notes=notes,
    )


__all__ = ["run"]
