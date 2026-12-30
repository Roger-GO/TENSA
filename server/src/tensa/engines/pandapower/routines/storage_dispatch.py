"""The cheapest dispatch over a load profile with storage, solved by PowerModels."""

from __future__ import annotations

import math
from typing import Any

from tensa.core.errors import ElementValidationError
from tensa.engines.pandapower import powermodels
from tensa.engines.pandapower.network import BuiltNetwork
from tensa.engines.routines import Answer

_METHOD = (
    "PowerModels dispatches the units and the storage over all steps at once, with the lossless DC "
    "equations and either charging or discharging at a step, as a mixed-integer program HiGHS "
    "solves; units have no ramp limits and no start-up."
)


def _storage(built: BuiltNetwork, rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The storage rows checked, by name."""
    numbers = {bus.key: bus.number for bus in built.document.buses}
    units = {row.key for row in built.generators}
    found: dict[str, dict[str, Any]] = {}
    for place, row in enumerate(rows, start=1):
        name = row.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ElementValidationError(f"storage {place} has no name")
        if name in found or name in units:
            raise ElementValidationError(f"the name {name!r} of a storage is taken already")
        if row.get("bus") not in numbers:
            raise ElementValidationError(f"storage {name!r} is on {row.get('bus')!r}, which is no bus of the case")
        for column, what in (("p_max_mw", "a power"), ("energy_mwh", "an energy")):
            if row.get(column) is None or row[column] <= 0.0:
                raise ElementValidationError(f"storage {name!r} needs {what} above 0 ({column})")
        if row.get("start_pct") is None or not 0.0 <= row["start_pct"] <= 100.0:
            raise ElementValidationError(f"storage {name!r} needs a charge at the start of 0 to 100 % (start_pct)")
        if row.get("efficiency_pct") is None or not 0.0 < row["efficiency_pct"] <= 100.0:
            raise ElementValidationError(
                f"storage {name!r} needs an efficiency above 0 and up to 100 % (efficiency_pct)"
            )
        found[name] = {**row, "number": numbers[row["bus"]]}
    return found


def _put_storage(problem: powermodels.Problem, storage: dict[str, dict[str, Any]]) -> None:
    base = problem.base
    for index, (name, row) in enumerate(storage.items(), start=1):
        bus = problem.buses.get(f"bus:{row['number']}")
        if bus is None:
            raise ElementValidationError(
                f"storage {name!r} is on {row['bus']}, which no generator supplies"
            )
        power, energy = row["p_max_mw"] / base, row["energy_mwh"] / base
        efficiency = row["efficiency_pct"] / 100.0
        problem.data["storage"][str(index)] = {
            "index": index,
            "storage_bus": bus,
            "status": 1,
            "ps": 0.0,
            "qs": 0.0,
            "energy": energy * row["start_pct"] / 100.0,
            "energy_rating": energy,
            "charge_rating": power,
            "discharge_rating": power,
            "thermal_rating": power,
            "charge_efficiency": efficiency,
            "discharge_efficiency": efficiency,
            "qmin": 0.0,
            "qmax": 0.0,
            "r": 0.0,
            "x": 0.0,
            "p_loss": 0.0,
            "q_loss": 0.0,
        }


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Dispatch the units and the storage over the profile at the least cost."""
    built = state.require_built()
    storage = _storage(built, options["storage"])
    problem = powermodels.build_problem(built, dc=True, costs=True)
    _put_storage(problem, storage)
    profile = options["load_profile"]
    step_h = options["step_min"] / 60.0
    found = powermodels.solve(
        {
            "study": "storage",
            "data": problem.data,
            "profile": profile,
            "step_h": step_h,
            "scaled_loads": sorted(int(index) for index in problem.data["load"]),
            "time_limit_s": options["time_limit_s"],
        }
    )
    notes = problem.notes
    notes.append("The storage ends with at least the energy it starts with.")
    solution = found["solution"]
    if solution is None:
        return Answer(
            method=_METHOD,
            converged=False,
            status=powermodels.failure(found["ending"], "dispatch over the profile"),
            notes=notes,
        )

    def outputs(of: dict[str, Any], step: int) -> dict[str, float]:
        return {row["key"]: row["p_mw"] for row in problem.generator_rows(of["nw"][str(step)])}

    def cost(of: dict[str, Any]) -> float:
        return math.fsum(
            problem.cost_per_hour(outputs(of, step)) * step_h for step in range(1, len(profile) + 1)
        )

    powermodels.note_angles(problem, *solution["nw"].values())
    without = found["without"] if found["ending_without"] == "solved" else None
    if without is None:
        notes.append(
            "There is no cost without the storage: "
            + powermodels.failure(found["ending_without"], "dispatch over the profile")
            + "."
        )
    proven = bool(found["proven"])
    if not proven:
        notes.append("The time ran out before this was proven to be the best; a longer search may find better.")
    lines: dict[str, list[float]] = {
        name: [] for name in (*(row.key for row in built.generators), *storage)
    }
    rows = []
    for step in range(1, len(profile) + 1):
        for key, p in outputs(solution, step).items():
            lines[key].append(p)
        for index, name in enumerate(storage, start=1):
            held = solution["nw"][str(step)]["storage"][str(index)]
            # PowerModels counts what a storage draws; here it is what it gives.
            p = -held["ps"] * problem.base
            lines[name].append(p)
            rows.append(
                {"name": name, "step": step - 1, "p_mw": p, "energy_mwh": held["se"] * problem.base}
            )
    return Answer(
        method=_METHOD,
        status="solved" if proven else "stopped at the time limit",
        summary={
            "cost_usd": cost(solution),
            "cost_without_usd": None if without is None else cost(without),
        },
        tables={"storage": rows},
        curves={
            "dispatch": {"x": [index * step_h for index in range(len(profile))], "lines": lines}
        },
        notes=notes,
    )
