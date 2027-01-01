"""Optimal power flow with an aim other than the cost, solved by PowerModels."""

from __future__ import annotations

import copy
import math
from dataclasses import replace
from typing import Any

from tensa.core.errors import ElementValidationError
from tensa.engines.keys import named
from tensa.engines.pandapower import powermodels
from tensa.engines.pandapower.convert import pflow_result
from tensa.engines.pandapower.network import BuiltNetwork, follow_the_case
from tensa.engines.routines import Answer

_FORMULATIONS = {
    "ac_polar": "the AC equations in polar voltages",
    "ac_rectangular": "the AC equations in rectangular voltages",
    "dc": "the lossless DC equations",
    "dc_losses": "the DC equations with the losses r p^2 of every branch",
    "lpac": "the linear-programming approximation of the AC equations (LPAC)",
    "soc": "the second-order cone relaxation of the AC equations",
    "qc": "the quadratic convex relaxation of the AC equations",
}
_AIMS = {
    "losses": ("losses", "MW"),
    "loading": ("highest branch loading", "%"),
    "voltage_error": ("sum of squared voltage errors", "pu^2"),
    "redispatch": ("sum of squared changes of the active schedule", "MW^2"),
    "cost": ("cost", "$/h"),
}
_DC = ("dc", "dc_losses")
_RELAXED = ("soc", "qc")
# These bound the tangent or the cosine of the angle between two buses.
_SHORT_ANGLES = ("ac_rectangular", "lpac", "soc", "qc")


def _check(aim: str, formulation: str) -> None:
    if aim == "losses" and formulation == "dc":
        raise ElementValidationError(
            "the DC equations have no losses to make least; choose dc_losses or an AC formulation"
        )
    if aim == "voltage_error" and formulation in _DC:
        raise ElementValidationError(
            "the DC equations take every voltage as 1 pu, so there is no voltage error to make "
            "least; choose an AC formulation"
        )


def _targets(problem: powermodels.Problem, asked: float | None) -> dict[str, float]:
    """The voltage each bus should have: the one asked for, or its generators' set point."""
    if asked is not None:
        if asked <= 0.0:
            raise ElementValidationError("v_target_pu must be above 0")
        return {str(index): asked for index in problem.buses.values()}
    targets = {
        str(problem.buses[f"bus:{unit.bus}"]): unit.v_set_pu
        for unit in problem.built.document.generators
        if unit.key in problem.generators
        and unit.v_set_pu is not None
        and problem.built.buses[unit.bus].type != "pq"
    }
    if not targets:
        raise ElementValidationError(
            "no generator of the case has a voltage set point; give v_target_pu"
        )
    return targets


def _schedule(built: BuiltNetwork, *, dc: bool) -> tuple[dict[str, float | None], str]:
    """The planned output of each unit in MW, and a note on those the case plans none for.

    That is the unit of a reference bus as a rule, which meets what the others leave: its plan is
    what the power flow of the case gives it. None where there is no such power flow.
    """
    import pandapower as pp
    from pandapower.powerflow import LoadflowNotConverged

    planned = {unit.key: unit.p_mw for unit in built.document.generators}
    open_ones = [row.key for row in built.generators if row.in_service and planned[row.key] is None]
    if not open_ones:
        return dict(planned), ""
    unplanned = named(open_ones)
    net = copy.deepcopy(built.net)
    follow_the_case(built, net, dc=dc)
    try:
        if dc:
            pp.rundcpp(net, trafo_model="pi", numba=False)
        else:
            pp.runpp(net, calculate_voltage_angles=True, trafo_model="pi", numba=False)
    except LoadflowNotConverged:
        return dict(planned), (
            f"The case plans no output for {unplanned}, and its power flow has no solution that "
            "would give one, so no change is told for it."
        )
    solved = pflow_result(replace(built, net=net), dc=dc).generator_outputs
    planned |= {key: float(solved[key].p) for key in open_ones}
    return planned, (
        f"The case plans no output for {unplanned}: the change is from what the power flow gives it."
    )


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Set the generators for the aim asked for, within the limits of the case."""
    aim, formulation = options["aim"], options["formulation"]
    _check(aim, formulation)
    dc = formulation in _DC
    problem = powermodels.build_problem(
        state.require_built(),
        dc=dc,
        costs=aim == "cost",
        v_min_pu=options["v_min_pu"],
        v_max_pu=options["v_max_pu"],
        short_angles=formulation in _SHORT_ANGLES,
    )
    request: dict[str, Any] = {
        "study": "aim",
        "aim": aim,
        "formulation": formulation,
        "data": problem.data,
        "linear_cost": all(
            unit["model"] == 1 or unit["cost"][0] == 0.0 for unit in problem.data["gen"].values()
        ),
    }
    notes = problem.notes
    planned, said = _schedule(problem.built, dc=dc)
    if said:
        notes.append(said)
    if aim == "loading":
        request["ratings"] = problem.ratings()
        if not request["ratings"]:
            raise ElementValidationError(
                "no branch in service has a rating, so there is no loading to make least"
            )
        for branch in problem.data["branch"].values():
            branch.pop("rate_a", None)
        notes.append("The ratings are what is made least here, not limits: a loading may pass 100 %.")
    elif aim == "voltage_error":
        request["targets"] = _targets(problem, options["v_target_pu"])
        if options["v_target_pu"] is None:
            notes.append("The voltages held are the set points of the generators, at their buses.")
    elif aim == "redispatch":
        unplanned = [key for key in problem.generators if planned[key] is None]
        if unplanned:
            raise ElementValidationError(
                f"the case plans no output for {named(unplanned)}, and its power flow "
                "has no solution that would give one; give it an active power"
            )
        request["schedule"] = {
            str(index): float(planned[key] or 0.0) / problem.base
            for key, index in problem.generators.items()
        }
    if dc and (options["v_min_pu"] is not None or options["v_max_pu"] is not None):
        notes.append("The DC equations have no voltages, so the voltage limits have no effect.")

    name, unit = _AIMS[aim]
    linear = formulation == "dc" and (
        aim == "loading" or (aim == "cost" and request["linear_cost"])
    )
    method = (
        f"PowerModels finds the least {name} ({unit}) with {_FORMULATIONS[formulation]}, "
        f"solved by {'HiGHS' if linear else 'Ipopt'}, from the data pandapower's converter writes."
    )
    found = powermodels.solve(request)
    if found["ending"] != "solved":
        return Answer(
            method=method,
            converged=False,
            status=powermodels.failure(found["ending"], "dispatch"),
            notes=notes,
        )
    solution = found["solution"]
    generators = problem.generator_rows(solution)
    branches = problem.branch_rows(solution)
    powermodels.note_angles(problem, solution)
    if formulation in _RELAXED:
        notes.append(
            "This formulation relaxes the AC equations: the value of the aim is a bound no real "
            "dispatch can be better than, and the flows need not be a solution of the AC equations."
        )
    if formulation == "lpac":
        notes.append("This formulation approximates the AC equations, so a power flow of the "
                     "same dispatch differs from it.")
    if formulation == "dc_losses":
        _note_extra_losses(problem, solution)
    if formulation in ("ac_polar", "ac_rectangular"):
        notes.append("The AC equations are not convex: this is a local best, found from a flat start.")

    scale = {"losses": problem.base, "loading": 100.0, "redispatch": problem.base**2}
    loadings = [row["loading_pct"] for row in branches if row["loading_pct"] is not None]
    return Answer(
        method=method,
        status="solved",
        summary={
            "objective": found["objective"] * scale.get(aim, 1.0),
            "loss_mw": None if formulation == "dc" else math.fsum(row["loss_mw"] for row in branches),
            "max_loading_pct": max(loadings, default=None),
        },
        tables={
            "generators": [
                {
                    "key": row["key"],
                    "p_mw": row["p_mw"],
                    "change_mw": _change(row["p_mw"], planned[row["key"]], row["key"] in problem.generators),
                    "q_mvar": None if dc else row["q_mvar"],
                }
                for row in generators
            ],
            "buses": [
                {**row, "v_pu": None if dc else row["v_pu"]} for row in problem.bus_rows(solution)
            ],
            "branches": [
                {name: row[name] for name in ("key", "p_mw", "loading_pct")} for row in branches
            ],
        },
        notes=notes,
    )


def _change(output: float, planned: float | None, running: bool) -> float | None:
    """What a unit gives more than planned; one that is out of service has no plan to leave."""
    if not running:
        return 0.0
    return None if planned is None else output - planned


def _note_extra_losses(problem: powermodels.Problem, solution: dict[str, Any]) -> None:
    """The losses are held to at least r p^2; say where the answer has more than that."""
    more = []
    for key, index in problem.branches.items():
        flow, resistance = solution["branch"][str(index)], problem.data["branch"][str(index)]["br_r"]
        if flow["pf"] + flow["pt"] > resistance * flow["pf"] ** 2 + 1e-5:
            more.append(key)
    if more:
        problem.notes.append(
            "These branches lose more than r p^2 in the answer, which the equations allow and a "
            f"real branch does not: {named(more)}."
        )
