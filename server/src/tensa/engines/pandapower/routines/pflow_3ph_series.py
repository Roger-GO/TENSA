"""Three-phase power flow at every step of a load profile with pandapower."""

from __future__ import annotations

import math
from typing import Any

from tensa.engines.pandapower.routines.pflow_3ph import (
    METHOD,
    branch_rows,
    bus_rows,
    solve_three_phase,
    three_phase_network,
)
from tensa.engines.routines import Answer

_LOADS = {
    "load": ("p_mw", "q_mvar"),
    "asymmetric_load": tuple(
        f"{quantity}_{phase}_{unit}"
        for quantity, unit in (("p", "mw"), ("q", "mvar"))
        for phase in "abc"
    ),
}


def _step(net: Any, built: Any, step: int) -> tuple[dict[str, Any], list[Any]]:
    """The row of a solved step and the unbalance of each bus."""
    buses = bus_rows(net, built)
    _branches, loss_mw = branch_rows(net, built)
    lowest = min(
        (
            (row[phase], row["key"])
            for row in buses
            for phase in ("va_pu", "vb_pu", "vc_pu")
            if row[phase] is not None
        ),
        key=lambda item: item[0],
        default=(None, None),
    )
    worst = max(
        ((row["unbalance_pct"], row["key"]) for row in buses if row["unbalance_pct"] is not None),
        key=lambda item: item[0],
        default=(None, None),
    )
    return {
        "step": step, "solved": True, "loss_mw": loss_mw,
        "v_min_pu": lowest[0], "v_min_key": lowest[1],
        "max_unbalance_pct": worst[0], "max_unbalance_key": worst[1],
    }, [row["unbalance_pct"] for row in buses]


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Scale the loads and the units that give power at each step, and solve the phases."""
    built = state.require_built()
    net, notes = three_phase_network(built, options)
    profile = [float(value) for value in options["load_profile"]]
    step_h = float(options["step_min"]) / 60.0
    intact = {
        (table, column): net[table][column].astype(float).copy()
        for table, columns in _LOADS.items()
        for column in columns
    }
    units = [
        row for row in built.generators
        if row.in_service and row.table != "ext_grid" and row.p_mw > 0.0
    ]
    rows: list[dict[str, Any]] = []
    unbalance: list[list[Any]] = []
    failure = ""
    for step, factor in enumerate(profile):
        for (table, column), values in intact.items():
            net[table][column] = values * factor
        for row in units:
            net[row.table].at[row.index, "p_mw"] = row.p_mw * factor
        failed = solve_three_phase(net, options)
        if failed is not None:
            failure = failed
            rows.append({
                "step": step, "solved": False, "loss_mw": None, "v_min_pu": None,
                "v_min_key": None, "max_unbalance_pct": None, "max_unbalance_key": None,
            })
            unbalance.append([None] * len(built.buses))
            continue
        found, by_bus = _step(net, built, step)
        rows.append(found)
        unbalance.append(by_bus)
    solved = [row for row in rows if row["solved"]]
    not_solved = len(rows) - len(solved)
    if not solved:
        return Answer(
            METHOD, converged=False, status=f"no step has a solution: {failure}",
            summary={"not_solved": not_solved}, notes=notes,
        )
    if not_solved:
        notes.append("The energy lost leaves out the steps without a solution.")
    notes.append(
        "Every load, and every unit with a positive output away from the reference bus, follows "
        "the profile; the reference bus takes the rest."
    )
    worst = [row["max_unbalance_pct"] for row in solved if row["max_unbalance_pct"] is not None]
    keys = [bus.key for bus in built.buses.values()]
    return Answer(
        METHOD,
        status="solved" if not not_solved else f"{not_solved} step(s) have no solution",
        summary={
            "not_solved": not_solved,
            "max_unbalance_pct": max(worst, default=None),
            "energy_loss_mwh": math.fsum((row["loss_mw"] or 0.0) * step_h for row in solved),
        },
        tables={"steps": rows},
        curves={
            "unbalance": {
                "x": [step * step_h for step in range(len(profile))],
                "lines": {key: [step[i] for step in unbalance] for i, key in enumerate(keys)},
            }
        },
        notes=notes,
    )
