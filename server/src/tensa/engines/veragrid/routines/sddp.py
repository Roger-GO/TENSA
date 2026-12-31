"""Multi-stage dispatch with storage by VeraGrid's stochastic dual dynamic programming.

The horizon is cut into stages of a few steps. In each stage one of the scenarios comes true,
and the storage is all that ties one stage to the next. VeraGrid trains a policy with one linear
program per stage and tries it on paths of its own.
"""

from __future__ import annotations

import math
from importlib.util import find_spec
from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import CaseDocument
from tensa.engines.routines import Answer
from tensa.engines.veragrid.cost_pieces import cost_pieces
from tensa.engines.veragrid.grid import _logger_sentences
from tensa.engines.veragrid.keymap import KeyMap
from tensa.engines.veragrid.static import _OPF_SLACK_MW, OVERLOAD_TIMES, _positions, _put_costs

_METHOD = "Stochastic dual dynamic programming on a {network}"


def _check_storage(rows: list[dict[str, Any]], keys: KeyMap) -> None:
    names: set[str] = set()
    for row in rows:
        name = str(row["name"])
        if not name.strip():
            raise ElementValidationError("a storage needs a name")
        if name in names:
            raise ElementValidationError(f"two storages have the name {name!r}")
        names.add(name)
        if row["bus"] not in keys.buses:
            raise ElementValidationError(f"the case has no bus {row['bus']!r} for storage {name!r}")
        if not keys.buses[row["bus"]].active:
            raise ElementValidationError(f"{row['bus']} of storage {name!r} is out of service")
        for field in ("p_max_mw", "energy_mwh"):
            if not row[field] > 0.0:
                raise ElementValidationError(f"{field} of storage {name!r} must be above zero")
        if not 0.0 <= row["start_pct"] <= 100.0:
            raise ElementValidationError(f"start_pct of storage {name!r} must be from 0 to 100")
        if not 0.0 < row["efficiency_pct"] <= 100.0:
            raise ElementValidationError(
                f"efficiency_pct of storage {name!r} must be above 0 and at most 100"
            )


def _scenarios(options: dict[str, Any]) -> list[dict[str, Any]]:
    """The scenarios, one that is certain where none are given."""
    rows: list[dict[str, Any]] = options["scenarios"] or []
    names = [str(row["name"]) for row in rows]
    if len(set(names)) != len(names) or any(not name.strip() for name in names):
        raise ElementValidationError("every scenario needs a name of its own")
    if any(row["probability"] < 0.0 or row["load_factor"] < 0.0 for row in rows):
        raise ElementValidationError("a scenario has a negative probability or load factor")
    if rows and not math.isclose(sum(row["probability"] for row in rows), 1.0, abs_tol=1e-6):
        raise ElementValidationError("the probabilities of the scenarios do not add up to 1")
    if not rows and (options["scenario_steps"] or options["transitions"]):
        raise ElementValidationError("scenario_steps and transitions need scenarios")
    return rows or [{"name": "profile", "probability": 1.0, "load_factor": 1.0}]


def _transitions(
    rows: list[dict[str, Any]], scenarios: list[dict[str, Any]]
) -> dict[tuple[str, str], float]:
    """The chance of each scenario after each other one, which has to add up."""
    names = [str(row["name"]) for row in scenarios]
    chances: dict[tuple[str, str], float] = {}
    for row in rows:
        pair = (str(row["from_scenario"]), str(row["to_scenario"]))
        for name in pair:
            if name not in names:
                raise ElementValidationError(f"transitions names an unknown scenario {name!r}")
        if pair in chances:
            raise ElementValidationError(f"transitions gives {pair[0]!r} to {pair[1]!r} twice")
        if not 0.0 <= row["probability"] <= 1.0:
            raise ElementValidationError("the probability of a transition must be from 0 to 1")
        chances[pair] = float(row["probability"])
    for name in names if rows else []:
        total = sum(chances.get((name, other), 0.0) for other in names)
        if not math.isclose(total, 1.0, abs_tol=1e-6):
            raise ElementValidationError(
                f"the chances of what follows scenario {name!r} add up to {total:g}, not to 1"
            )
        for other in names:
            chances[name, other] = chances.get((name, other), 0.0) / total
    return chances


def _factors(
    options: dict[str, Any], scenarios: list[dict[str, Any]], keys: KeyMap
) -> tuple[dict[str, Any], dict[str, Any]]:
    """What multiplies each load, and the largest output of some units, by step and scenario."""
    profile = np.asarray(options["load_profile"], dtype=float)
    common = np.outer(profile, [float(row["load_factor"]) for row in scenarios])
    loads = {key: common.copy() for key in keys.loads}
    units: dict[str, Any] = {}
    names = [str(row["name"]) for row in scenarios]
    for row in options["scenario_steps"] or []:
        key, step, factor = row["key"], row["step"], float(row["factor"])
        if str(row["scenario"]) not in names:
            raise ElementValidationError(f"scenario_steps names an unknown scenario {row['scenario']!r}")
        if step != int(step) or not 0 <= step < len(profile):
            raise ElementValidationError(
                f"scenario_steps has step {step:g}; the profile has steps 0 to {len(profile) - 1}"
            )
        if factor < 0.0:
            raise ElementValidationError("a factor of scenario_steps is negative")
        place = (int(step), names.index(str(row["scenario"])))
        if not key:
            for values in loads.values():
                values[place] *= factor
        elif key in loads:
            loads[key][place] *= factor
        elif key in keys.generators:
            units.setdefault(key, np.ones_like(common))[place] *= factor
        else:
            raise ElementValidationError(f"the case has no load or unit {key!r}")
    return loads, units


def _put_horizon(grid: Any, keys: KeyMap, options: dict[str, Any], document: CaseDocument) -> Any:
    """Give the grid its steps, scenarios, loads and storage; answer the steps to solve."""
    import pandas as pd  # type: ignore[import-untyped]
    import VeraGridEngine as vg
    from VeraGridEngine.Devices.Profiles.scenario import StochasticScenario

    scenarios = _scenarios(options)
    chances = _transitions(options["transitions"] or [], scenarios)
    loads, units = _factors(options, scenarios, keys)
    for row in options["storage"]:
        share = float(row["efficiency_pct"]) / 100.0
        battery = vg.Battery(name=str(row["name"]))
        battery.Pmax, battery.Pmin = float(row["p_max_mw"]), -float(row["p_max_mw"])
        battery.Enom = float(row["energy_mwh"])
        battery.soc_0 = float(row["start_pct"]) / 100.0
        battery.min_soc, battery.max_soc = 0.0, 1.0
        battery.charge_efficiency = battery.discharge_efficiency = share
        battery.Cost = battery.Cost0 = 0.0
        # VeraGrid refuses a grid with two set points for the voltage of one bus.
        bus = keys.buses[row["bus"]]
        held = [unit.Vset for unit in keys.generators.values() if (unit.control_bus or unit.bus) is bus]
        if held:
            battery.Vset = held[0]
        grid.add_battery(keys.buses[row["bus"]], battery)

    steps = len(options["load_profile"])
    # VeraGrid takes the length of a step from the one before, and an hour for a horizon of
    # one step. One step more than is solved gives that one its length too.
    grid.time_profile = pd.date_range(
        "2000-01-01", periods=steps + 1, freq=pd.to_timedelta(options["step_min"], unit="min")
    )
    made = [
        StochasticScenario(name=str(row["name"]), probability=float(row["probability"]))
        for row in scenarios
    ]
    for (first, second), chance in chances.items():
        names = [scenario.name for scenario in made]
        made[names.index(first)].transition_probabilities.add_object(
            made[names.index(second)], chance
        )
    grid.set_scenarios(made)
    grid.ensure_profiles_exist()

    def put(values: Any) -> Any:
        """The values with the step that is not solved, in the shape VeraGrid has for them."""
        longer = np.vstack([values, values[-1:]])
        return longer if len(scenarios) > 1 else longer[:, 0]

    for key, load in keys.loads.items():
        load.P_prof = put(float(load.P) * loads[key])
        if options["not_served_usd_mwh"] is not None:
            load.Cost_prof = put(np.full_like(loads[key], float(options["not_served_usd_mwh"])))
    for load in keys.drawn:
        flat = np.ones((steps, len(scenarios)))
        load.P_prof = put(float(load.P) * flat)
        if options["not_served_usd_mwh"] is not None:
            load.Cost_prof = put(float(options["not_served_usd_mwh"]) * flat)
    records = {record.key: record for record in document.generators}
    for key, factor in units.items():
        unit = keys.generators[key]
        lowest = float(unit.Pmin)
        most = float(unit.Pmax) * factor
        if records[key].in_service and np.any(most < lowest - 1e-9):
            raise ElementValidationError(
                f"scenario_steps takes the largest output of {key} below its lowest of {lowest:g} MW"
            )
        unit.Pmax_prof = put(most)
    return np.arange(steps)


def _put_ramps(document: CaseDocument, keys: KeyMap, notes: list[str]) -> None:
    """Give the units the ramp rates of the case, which VeraGrid has in MW per hour."""
    without = 0
    for record in document.generators:
        op, unit = record.op, keys.generators[record.key]
        up = op.ramp_up_mw_per_min if op is not None else None
        down = op.ramp_down_mw_per_min if op is not None else None
        # A rate of zero is one VeraGrid does not hold.
        unit.ramp_up, unit.ramp_down = 60.0 * (up or 0.0), 60.0 * (down or 0.0)
        without += record.in_service and up is None and down is None
    if without:
        notes.append(f"{without} units have no ramp rate in the case and none is held for them.")


def _put_limits(
    keys: KeyMap, notes: list[str], *, held: bool, overload_usd_mwh: float | None, not_served_usd_mwh: float | None
) -> None:
    """Leave the branches without a rating unlimited, and all of them where none is ``held``.

    VeraGrid's own network without limits, its copper plate, loses track of the storage from
    the second iteration on, so this is the DC network with every rating taken off.
    """
    unrated = 0
    for key, branch in keys.branches.items():
        if branch.active and branch.X == 0.0:
            raise ElementValidationError(
                f"branch {key} has no reactance, and VeraGrid's DC network has no flow for it"
            )
        branch.monitor_loading = held and bool(branch.rate)
        unrated += branch.active and not branch.rate
        if overload_usd_mwh is None and not_served_usd_mwh is not None:
            branch.Cost = max(float(branch.Cost), OVERLOAD_TIMES * not_served_usd_mwh)
        elif overload_usd_mwh is not None:
            branch.Cost = overload_usd_mwh
    if held and unrated:
        notes.append(f"{unrated} branches have no rating in the case and no limit here.")


def _put_unit_costs(
    grid: Any, keys: KeyMap, document: CaseDocument, notes: list[str], pieces: int
) -> bool:
    """Give the units their costs, and say whether any is quadratic."""
    quadratic = _put_costs(document, keys)
    for unit in keys.generators.values():
        # The program has powers per unit and is scaled back with the base, its fixed costs too.
        unit.Cost0 = float(unit.Cost0) / float(grid.Sbase)
    if quadratic:
        notes.append(
            f"VeraGrid takes a quadratic cost in {pieces} straight pieces over the output from 0 to "
            "the largest, so the costs here are slightly above those of the curves."
        )
        odd = [
            key
            for key, unit in keys.generators.items()
            if unit.active and unit.Cost2 and (unit.Pmin < 0.0 or unit.Pmax <= 0.0)
        ]
        if odd:
            raise ElementValidationError(
                f"{odd[0]} has a quadratic cost and can take power in, for which VeraGrid has no "
                "pieces; give it a linear cost"
            )
    return quadratic


def _options(options: dict[str, Any], *, quadratic: bool, stages: int) -> Any:
    from VeraGridEngine.enumerations import SddpCutSelection
    from VeraGridEngine.Simulations.OPF.opf_options import OptimalPowerFlowOptions
    from VeraGridEngine.Simulations.Sddp.sddp_options import SddpOptions

    discounts = [float(options["discount_factor"])] * stages
    if not options["cyclic"]:
        # Nothing follows the last stage, and a discount would cut the worth of what is left.
        discounts[-1] = 1.0
    return SddpOptions(
        stage_length=int(options["steps_per_stage"]),
        max_iterations=int(options["iterations"]),
        n_forward_samples=int(options["training_paths"]),
        n_policy_samples=int(options["policy_paths"]),
        convergence_tol=float(options["tolerance_pct"]) / 100.0,
        risk_measure_lambda=float(options["risk_weight"]),
        cvar_alpha=float(options["risk_tail_pct"]) / 100.0,
        stage_discount_factors=discounts,
        terminal_battery_value=float(options["end_value_usd_mwh"] or 0.0),
        cyclic_horizon=bool(options["cyclic"]),
        max_cuts_per_stage=int(options["cuts_per_stage"]),
        cut_selection=(
            SddpCutSelection.Level1 if options["cuts"] == "level1" else SddpCutSelection.Dominance
        ),
        random_seed=int(options["seed"]),
        n_backward_workers=1,
        opf_options=OptimalPowerFlowOptions(
            consider_ramps=bool(options["ramps"]),
            quadratic_costs=quadratic,
        ),
    )


def _settled(results: Any, options: dict[str, Any]) -> bool:
    """Whether the bound of a horizon that repeats has come to rest.

    VeraGrid compares its bound, which counts what the end is worth, with a cost that does not,
    and so never finds such a run converged.
    """
    bounds = np.asarray(results.lower_bounds, dtype=float)
    if not options["cyclic"] or len(bounds) < 3:
        return False
    allowed = float(options["tolerance_pct"]) / 100.0 * max(1.0, abs(float(bounds[-1])))
    return bool(np.ptp(bounds[-3:]) <= allowed)


def _slack_notes(results: Any, hours: float, notes: list[str]) -> float:
    """Say what the limits did not allow, and answer the energy not served in MWh."""
    shed = float(np.sum(np.asarray(results.load_shedding))) * hours
    if shed > _OPF_SLACK_MW * hours:
        notes.append(f"{shed:.4g} MWh of load is not served, in the mean, and its cost is counted.")
    over = float(np.max(np.abs(np.asarray(results.overloads)), initial=0.0))
    if over > _OPF_SLACK_MW:
        notes.append(
            f"A branch is over its rating by up to {over:.4g} MW, in the mean of the paths: "
            "VeraGrid lets a rating go at a cost, which is counted. overload_usd_mwh sets it."
        )
    return shed


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Train the policy, try it, and answer its mean dispatch and cost."""
    missing = [name for name in ("pulp", "highspy") if find_spec(name) is None]
    if missing:
        raise ElementValidationError(
            f"VeraGrid's SDDP solves with HiGHS through PuLP, and {' and '.join(missing)} is not "
            "installed"
        )
    if options["end_value_usd_mwh"] and options["cyclic"]:
        raise ElementValidationError(
            "end_value_usd_mwh and cyclic both say what energy at the end is worth; give one"
        )
    _exchange, document, _grid, _keys = state.require()
    grid, keys = state.fresh_grid(for_opf=True, for_dc=True)
    _check_storage(options["storage"], keys)
    held = options["network"] == "dc"
    method = _METHOD.format(network="DC network" if held else "network without limits")
    notes: list[str] = list(state.notes)
    quadratic = _put_unit_costs(grid, keys, document, notes, options["cost_pieces"])
    _put_limits(
        keys,
        notes,
        held=held,
        overload_usd_mwh=options["overload_usd_mwh"],
        not_served_usd_mwh=options["not_served_usd_mwh"],
    )
    if options["ramps"]:
        _put_ramps(document, keys, notes)
    steps = _put_horizon(grid, keys, options, document)

    from VeraGridEngine.Simulations.Sddp.sddp_driver import SddpDriver

    stages = math.ceil(len(steps) / int(options["steps_per_stage"]))
    driver = SddpDriver(
        grid=grid,
        options=_options(options, quadratic=quadratic, stages=stages),
        time_indices=steps,
    )
    with cost_pieces(options["cost_pieces"]):
        driver.run()
    results = driver.results
    notes += _logger_sentences(driver.logger, "warning")
    errors = _logger_sentences(driver.logger, "error")
    mean = float(results.policy_evaluation_mean)
    if errors or not np.all(results.converged) or not math.isfinite(mean):
        return Answer(
            method=method, converged=False, notes=notes,
            status="; ".join(errors) or "a stage has no solution within the limits of the units",
        )
    base, hours = float(grid.Sbase), float(options["step_min"]) / 60.0
    trained = bool(results.training_converged) or _settled(results, options)
    if not trained:
        notes.append(
            f"The training stopped at its {options['iterations']} iterations before the tolerance."
        )
    if options["cyclic"]:
        notes.append(
            "VeraGrid does not ask for the charge of the start back at the end: it counts what is "
            "missing at what it would save in the first stage. The bound has that in it and the "
            "cost does not."
        )
    uncertain = len(grid.scenarios) > 1
    bound = float(results.lower_bounds[-1]) * base
    # The bound is one on the cost only where both count the same: not with the worst cases
    # weighted, nor with a horizon that repeats, whose end the bound counts and the cost does not.
    comparable = not options["risk_weight"] and not options["cyclic"]
    gap = 100.0 * abs(mean * base - bound) / abs(bound) if comparable and bound else None
    if comparable and not bound:
        gap = 0.0 if abs(mean * base) < 1e-6 else None
    low, high = (float(value) * base for value in results.policy_evaluation_interval)
    if uncertain:
        notes.append(
            f"The cost and the curves are the mean of {options['policy_paths']} drawn paths, and "
            "the low and high end are where the expected cost lies with 95 %. The bound is not "
            "drawn, so the cost can come out under it."
        )
    not_served = _slack_notes(results, hours, notes)
    power = np.asarray(results.generator_power, dtype=float)
    energy = np.asarray(results.battery_energy, dtype=float)
    worth = np.asarray(results.battery_energy_value, dtype=float)
    x = [step * hours for step in range(len(steps))]
    names = [str(row["name"]) for row in options["storage"]]
    return Answer(
        method=method,
        status="converged" if trained else "stopped at the iteration limit",
        summary={
            "cost_usd": mean * base,
            "lower_bound_usd": bound,
            "gap_pct": gap,
            "cost_low_usd": low if uncertain else None,
            "cost_high_usd": high if uncertain else None,
            "not_served_mwh": not_served,
        },
        curves={
            "dispatch": {
                "x": x,
                "lines": {
                    key: power[:, i].tolist()
                    for i, key in enumerate(_positions(grid.get_generators(), keys.generators))
                },
            },
            "energy": {
                "x": [step * hours for step in range(1, len(steps) + 1)],
                "lines": {name: energy[:, i].tolist() for i, name in enumerate(names)},
            },
            "energy_value": {
                "x": [step * hours for step in range(1, len(steps) + 1)],
                "lines": {name: worth[:, i].tolist() for i, name in enumerate(names)},
            },
        },
        notes=notes,
    )


__all__ = ["run"]
