"""VeraGrid small-signal and RMS time-domain analyses.

The setup order here is the one VeraGrid's RMS models require: restore voltage
control, initialise buses, then attach branch and injection models before the
power flow. Engine imports stay inside functions so importing TENSA does not
load VeraGrid.
"""

from __future__ import annotations

import math
import re
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from importlib import metadata
from typing import Any

import numpy as np

from tensa.core.eig_math import (
    _compute_damping_ratio,
    _compute_frequency_hz,
    _settle_axis,
    _settle_zero,
)
from tensa.core.errors import AndesAppError
from tensa.engines.case_doc import CaseDocument
from tensa.engines.series_names import build_name
from tensa.engines.veragrid.keymap import KeyMap
from tensa.engines.veragrid.rms_solver import prepared, shared_parts
from tensa.engines.veragrid.rotor import rotor_of
from tensa.engines.veragrid.static import case_angles, give_units_their_share, newton_options
from tensa.engines.zero_sequence import named

_CLEARING_STEPS = 12
_CLEARING_DT = 1e-6


#: An eigenvalue over this, in 1/s, is an infinite one that rounding made finite.
_INFINITE = 1.0e9


def attach_rms(grid: Any, load_model: str) -> list[str]:
    """Attach every RMS model VeraGrid needs and return what was changed.

    Buses without models are initialised before
    the branch, load and shunt templates are attached; omitting any of these
    steps can produce plausible but incorrect dynamics without an exception.
    """
    if load_model not in ("impedance", "power"):
        raise AndesAppError(
            f"unknown load_model {load_model!r}; expected 'impedance' or 'power'"
        )

    from VeraGridEngine.enumerations import VoltageDependentPowerModel
    from VeraGridEngine.Templates.default_load_rms_template import get_load_rms_template
    from VeraGridEngine.Templates.Rms.buses.bus_rms_template import initialize_bus_rms
    from VeraGridEngine.Templates.Rms.buses.shunt_template import ShuntLoadBuild
    from VeraGridEngine.Templates.Rms.line.line_rms_template import get_line_rms_template
    from VeraGridEngine.Templates.Rms.load_characteristics.load_rms_template import (
        get_voltage_dependent_power_rms_template,
    )
    from VeraGridEngine.Templates.Rms.transformers.transformer_rms_template import (
        get_transformer2w_rms,
    )
    from VeraGridEngine.Utils.Symbolic.templates_common_functions import set_rms_model

    factory = grid.var_factory
    for bus in grid.buses:
        if bus.rms_model.empty():
            initialize_bus_rms(bus, factory)
    for line in grid.lines:
        set_rms_model(line, get_line_rms_template(factory).block, factory)
    for transformer in grid.transformers2w:
        set_rms_model(transformer, get_transformer2w_rms(factory).block, factory)
    for load in grid.get_loads():
        if not load.rms_model.empty():
            continue  # A motor or a composite load of the case.
        # The voltage-dependent template has a constant-current and a constant-impedance
        # law only; constant power is VeraGrid's plain load template.
        template = (
            get_voltage_dependent_power_rms_template(
                factory, VoltageDependentPowerModel.ConstantImpedance
            )
            if load_model == "impedance"
            else get_load_rms_template(factory)
        )
        set_rms_model(load, template.block, factory)
    for shunt in grid.get_shunts():
        set_rms_model(shunt, ShuntLoadBuild(factory).block, factory)

    model_name = "ConstantImpedance" if load_model == "impedance" else "ConstantPower"
    return [
        f"Loads use VeraGrid's {model_name} RMS model.",
    ]


def _machine_model(generator: Any) -> str:
    """The imported machine model's name, for a useful refusal."""
    rms_model = getattr(generator, "rms_model", None)
    if rms_model is None or rms_model.empty():
        return "no dynamic model"
    name = str(getattr(rms_model, "name", "")).strip()
    return name or "unnamed dynamic model"


def _check_machines(keys: KeyMap) -> None:
    """Refuse a case with a dynamic model VeraGrid did not take, or a unit that has none.

    VeraGrid itself would run without it: a unit as a source of constant power, a load without
    its motor.
    """
    devices = {**keys.generators, **keys.loads}
    reasons = [
        said
        for key, said in keys.left_out.items()
        if key not in devices or devices[key].active
    ]
    static = [
        key
        for key, generator in keys.generators.items()
        if generator.active
        and key not in keys.left_out
        and _machine_model(generator) == "no dynamic model"
    ]
    if static:
        reasons.append(f"the case has no machine model for {_listed(static)}")
    if reasons:
        raise AndesAppError(
            "VeraGrid needs the dynamic models of the case, and a machine model on every "
            "generator in service: " + "; ".join(reasons)
        )


def _logger_errors(driver: Any) -> list[str]:
    """Error records VeraGrid logged while building or running its RMS problem."""
    records = driver.logger.to_df().to_dict(orient="records")
    errors: list[str] = []
    for record in records:
        values = [str(value) for value in record.values()]
        if values and "error" in values[0].lower():
            reason = "; ".join(value for value in values[1:] if value and value != "nan")
            errors.append(reason or values[0])
    return errors


def _model_refusal(keys: KeyMap, reason: str) -> AndesAppError:
    """VeraGrid's reason with the generator its model belongs to, where the reason names one."""
    for key, generator in keys.generators.items():
        model = _machine_model(generator)
        if model in reason:
            return AndesAppError(f"VeraGrid refused generator {key}, model {model!r}: {reason}")
    return AndesAppError(f"VeraGrid refused the dynamic models of the case: {reason}")


def _drop_apart(grid: Any, keys: KeyMap) -> list[str]:
    """Take the buses that are no part of a network off the grid, with what is on them.

    A bus no generator in service reaches has no voltage, and VeraGrid's equations for it have
    no solution, which ends the run of the whole network. A bus no branch joins to another
    one gets no power flow from VeraGrid: a unit there would start with its schedule and
    nothing to give it to, and run away.
    """
    joined = {
        id(bus)
        for branch in keys.branches.values()
        if branch.active
        for bus in (branch.bus_from, branch.bus_to)
    }
    fed = keys.fed_buses() & joined
    apart = [key for key, bus in keys.buses.items() if id(bus) not in fed]
    if not apart:
        return []
    if not fed:
        raise AndesAppError("no generator is in service, so there is nothing to simulate")
    for key, branch in list(keys.branches.items()):
        if id(branch.bus_from) not in fed or id(branch.bus_to) not in fed:
            grid.delete_branch(keys.branches.pop(key))
    for devices in (keys.generators, keys.loads, keys.shunts):
        for key, device in list(devices.items()):
            if id(device.bus) not in fed:
                grid.delete_injection_device(devices.pop(key))
    for key in apart:
        grid.delete_bus(keys.buses.pop(key), delete_associated=True)
    return [
        "Left out, with what is on them, because no generator in service or no branch reaches "
        f"them: {_listed(apart)}."
    ]


@contextmanager
def _modes_as_they_are() -> Iterator[None]:
    """Have VeraGrid's generalized eigenvalue problem solved without the shift it adds.

    VeraGrid adds 1e-7 to the whole diagonal of a problem with a derivative of an algebraic
    variable in it. That moves every mode, and the one of the angle reference, which is zero,
    comes out at some 1e-6 to 1e-4 and is then taken for one that grows. Its own answer is kept
    where the problem has no solution without the shift.
    """
    from VeraGridEngine.Simulations.SmallSignalStabilityRms import small_signal_driver as driver

    own = driver.run_dense_small_signal_stability

    def dense(problem: Any, x: Any, dx: Any, verbose: int = 0) -> Any:
        from scipy import linalg, sparse  # type: ignore[import-untyped]

        answer = own(problem, x, dx, verbose)
        if problem.get_diff_var_number() == 0:
            return answer
        matrix, storage = (
            sparse.csc_matrix(driver._to_scipy_csc(part)).toarray()
            for part in (problem.get_static_state_matrix(x, dx), problem.get_E_matrix(x, dx))
        )
        values, left, right = linalg.eig(matrix, -storage, left=True, right=True)
        # A problem that is singular with any value has modes that are 0 / 0.
        if np.isnan(values).any():
            return answer
        right = right.astype(complex)
        shares = driver.compute_participation_factors_generalized(
            v=right, w=left.conj().astype(complex), E=storage
        )
        damping, frequencies = driver.compute_damping_ratios_and_frequencies(
            values, driver.select_eigs_without_conjugates(values)
        )
        return values, right, shares, damping, frequencies, matrix, *answer[6:]

    driver.run_dense_small_signal_stability = dense
    try:
        yield
    finally:
        driver.run_dense_small_signal_stability = own


def _solved_power_flow(grid: Any, keys: KeyMap, document: CaseDocument) -> Any:
    """The operating point the dynamics start from, the one a power flow of the case shows."""
    import VeraGridEngine as vg

    solved = vg.power_flow(grid, newton_options())
    if not solved.converged:
        raise AndesAppError(
            "VeraGrid's power flow did not converge, so there is no operating point to start from"
        )
    give_units_their_share(grid, keys, document, solved)
    return solved


def run_eig(
    grid: Any, keys: KeyMap, *, document: CaseDocument, load_model: str
) -> dict[str, Any]:
    """Linearise the attached RMS system and serialise TENSA's ``EigResult``.

    Eigenvalues and participation factors come from one decomposition of the
    returned state matrix. The shared zero and imaginary-axis rules prevent
    processor-dependent rounding noise from becoming a growing mode.
    """
    from VeraGridEngine.Simulations.Rms.rms_options import RmsOptions
    from VeraGridEngine.Simulations.SmallSignalStabilityRms.small_signal_driver import (
        SmallSignalStabilityRmsDriver,
    )
    from VeraGridEngine.Simulations.SmallSignalStabilityRms.small_signal_options import (
        RmsSmallSignalStabilityOptions,
    )

    notes = _drop_apart(grid, keys)
    _check_machines(keys)
    notes += attach_rms(grid, load_model)
    pf_results = _solved_power_flow(grid, keys, document)
    driver: Any = None
    try:
        with shared_parts(), _modes_as_they_are():
            driver = SmallSignalStabilityRmsDriver(
                grid,
                rms_options=RmsOptions(),
                sss_options=RmsSmallSignalStabilityOptions(),
                pf_results=pf_results,
            )
            driver.run()
    except Exception as exc:  # noqa: BLE001 - VeraGrid reports model errors in its logger
        errors = _logger_errors(driver) if driver is not None else []
        reason = "; ".join(errors) if errors else str(exc)
        raise _model_refusal(keys, reason) from exc
    errors = _logger_errors(driver)
    if errors:
        raise _model_refusal(keys, "; ".join(errors))

    # VeraGrid's dense solver can use a generalized eigenproblem internally.
    # Its returned state matrix alone is not sufficient to reproduce that
    # decomposition, so keep the solver's paired eigenvalues and factors.
    names = [str(name) for name in driver.results.stat_vars_array]
    solved = np.asarray(driver.results.eigenvalues, dtype=complex)
    # With a model that takes the derivative of an algebraic variable, such as EXDC2, the
    # generalized problem has every variable in it: the states come first, and an algebraic
    # equation gives an infinite eigenvalue, which is no mode.
    modal = np.isfinite(solved) & (np.abs(solved) < _INFINITE)
    values = [complex(value) for value in solved[modal]]
    shares = np.asarray(driver.results.participation_factors, dtype=float)
    factors = shares[: len(names), modal].T.tolist()
    modes = [_settle_axis(_settle_zero(value, 1e-6)) for value in values]
    notes.append(
        "Eigenvalues and participation factors come from VeraGrid's paired "
        "decomposition; TENSA's shared zero-eigenvalue rules are applied."
    )
    return {
        "eigenvalues": [{"real": float(z.real), "imag": float(z.imag)} for z in modes],
        "damping_ratios": [_compute_damping_ratio(z) for z in modes],
        "frequencies_hz": [_compute_frequency_hz(z) for z in modes],
        "mode_count": len(modes),
        "state_count": len(names),
        "participation_factors": factors,
        "state_names": names,
        "load_model": load_model,
        "notes": notes,
    }


def _event_parameters(device: Any) -> list[tuple[str, Any]]:
    """Every parameter of a device's RMS model that an event can change, with its block.

    A model is a tree of blocks (a line is a template around one block, a unit
    its machine, exciter, governor and stabiliser), and each block declares its
    own parameters: ``event_dict`` the continuous ones, ``mode_dict`` the
    switched ones. Two blocks of one unit can use one name (``T1``), so this is a
    list and the caller refuses a name it cannot settle.
    """
    rms_model = getattr(device, "rms_model", None)
    if rms_model is None:
        return []
    return [
        (str(block.name), variable)
        for block in rms_model.get_all_blocks()
        for variable in (*block.event_dict, *block.mode_dict)
    ]


def _event_parameter(device: Any, name: str) -> Any | None:
    """A switchable RMS parameter by name, or None when the model has none."""
    return next((found for _block, found in _event_parameters(device) if found.name == name), None)


def _add_event(grid: Any, **kwargs: Any) -> None:
    """Add one aligned event, keeping VeraGrid's event construction in one place."""
    from VeraGridEngine.Devices.Events.rms_event import RmsEvent

    grid.add_rms_event(RmsEvent(force_step_alignment=True, **kwargs))


def _add_bus_fault(
    grid: Any,
    bus: Any,
    group: Any,
    disturbance: dict[str, Any],
    number: int,
) -> None:
    """Add an admittance fault and its twelve-step susceptance/conductance release."""
    from VeraGridEngine.Devices.Injections.shunt import Shunt
    from VeraGridEngine.Templates.Rms.buses.rms_bus_fault_template import (
        get_rms_bus_fault_template,
    )
    from VeraGridEngine.Utils.Symbolic.templates_common_functions import set_rms_model

    shunt = Shunt(name=f"tensa_fault_{number}", code=f"tensa_fault_{number}")
    grid.add_shunt(bus=bus, api_obj=shunt)
    set_rms_model(shunt, get_rms_bus_fault_template(grid.var_factory).block, grid.var_factory)
    t_on = float(disturbance["t_on"])
    t_clear = float(disturbance["t_clear"])
    resistance = float(disturbance["r_pu"])
    reactance = float(disturbance["x_pu"])
    if resistance == 0.0 and reactance == 0.0:
        active = _event_parameter(shunt, "bolted_fault_active")
        if active is None:
            raise AndesAppError("bus_fault bolted: VeraGrid's fault template has no bolted switch")
        _add_event(grid, device=shunt, parameter=active, time=t_on, value=1.0, group=group)
        _add_event(
            grid,
            device=shunt,
            parameter=active,
            time=t_clear + _CLEARING_STEPS * _CLEARING_DT,
            value=0.0,
            group=group,
        )
        return

    admittance = 1.0 / complex(resistance, reactance)
    components = (("fault_g_pu", admittance.real), ("fault_b_pu", admittance.imag))
    for name, value in components:
        parameter = _event_parameter(shunt, name)
        if parameter is None:
            raise AndesAppError(f"bus_fault: VeraGrid's fault template has no parameter {name}")
        _add_event(grid, device=shunt, parameter=parameter, time=t_on, value=value, group=group)
        for step in range(1, _CLEARING_STEPS + 1):
            fraction = 0.001 ** (step / _CLEARING_STEPS) if step < _CLEARING_STEPS else 0.0
            _add_event(
                grid,
                device=shunt,
                parameter=parameter,
                time=t_clear + step * _CLEARING_DT,
                value=value * fraction,
                group=group,
            )


# What each signal of a ``setpoint`` is called in the RMS models VeraGrid builds from
# a .dyr file. Only the names whose equation takes the signal itself are here: a
# governor whose reference is a power times its droop is refused, and changed by ``set``.
_SIGNAL_NAMES = {
    "p_ref": re.compile(r"(gov[._])?(pref0|PmRefPu|PRefPu)(_|$)"),
    "v_ref": re.compile(
        r"(avr\.)?(vref0?|Vref|UsRefPu|URefPu|VRefPu|VrefPu|VoltageReferencePu)(_|$)"
    ),
    "omega_ref": re.compile(r"(gov[._])?(wref|omegaRefPu|OmegaRefPu)(_|$)"),
}
_HELD_TORQUE = re.compile(r"Tm_(DYR_)?hold$")
"""The mechanical torque of a machine that no governor drives, on the system base."""


def _target(keys: KeyMap, kind: str, target: str) -> Any:
    """The device a disturbance names, refusing a key of another sort by name."""
    groups: dict[str, tuple[str, tuple[dict[str, Any], ...]]] = {
        "branch_trip": ("branch", (keys.branches,)),
        "branch_close": ("branch", (keys.branches,)),
        "gen_trip": ("generator", (keys.generators,)),
        "load_step": ("load", (keys.loads,)),
        "setpoint": ("generator", (keys.generators,)),
        "set": (
            "element",
            (keys.buses, keys.branches, keys.generators, keys.loads, keys.shunts),
        ),
    }
    noun, maps = groups[kind]
    for devices in maps:
        if target in devices:
            return devices[target]
    raise AndesAppError(f"{kind} names unknown {noun} {target!r}")


def _listed(names: list[str]) -> str:
    """Names for a refusal, cut where a unit with every control has over a hundred."""
    ordered = sorted(set(names))
    more = f" and {len(ordered) - 60} more" if len(ordered) > 60 else ""
    return (", ".join(ordered[:60]) or "none") + more


def _full_name(block: str, variable: Any) -> str:
    """A parameter's name, with its block's in front where the name does not hold it."""
    name = str(variable.name)
    return name if block in name else f"{block}.{name}"


def _named_parameter(device: Any, kind: str, target: str, name: str) -> Any:
    """The event parameter a ``set`` names.

    VeraGrid ends most parameters of an imported unit with the record they came from
    (``PmRefPu_PSSE_1_1_GENROU_IEEEG1_DYR_hold``). The whole name is taken, the name
    before that ending, or either after the name of its block and a dot, whichever
    leaves one parameter.
    """
    parameters = _event_parameters(device)
    matches: list[tuple[str, Any]] = []
    for ending in (None, re.compile(r"_PSSE_|_DYR_hold")):
        for block, variable in parameters:
            short = variable.name if ending is None else ending.split(variable.name)[0]
            if name in (short, f"{block}.{short}"):
                matches.append((block, variable))
        if matches:
            break
    if len(matches) == 1:
        return matches[0][1]
    if matches:
        raise AndesAppError(
            f"{kind} {target}: {name!r} is the name of more than one parameter of VeraGrid's RMS "
            f"model; name one of {_listed([_full_name(block, v) for block, v in matches])}"
        )
    raise AndesAppError(
        f"{kind} {target}: VeraGrid's RMS model has no parameter {name!r} that an event can "
        f"change; it has {_listed([v.name for _block, v in parameters])}"
    )


def _signal_parameter(device: Any, target: str, signal: str) -> Any:
    """The reference of a unit's governor or exciter that a ``setpoint`` moves."""
    parameters = _event_parameters(device)
    pattern = _SIGNAL_NAMES.get(signal)
    matches = [v for _block, v in parameters if pattern is not None and pattern.match(v.name)]
    if not matches and signal == "p_ref":
        matches = [v for _block, v in parameters if _HELD_TORQUE.match(v.name)]
    if len(matches) == 1:
        return matches[0]
    listed = _listed([v.name for _block, v in parameters if "ref" in v.name.lower()])
    raise AndesAppError(
        f"setpoint {target}: VeraGrid's RMS model {_machine_model(device)!r} has "
        f"{'more than one' if matches else 'no'} reference known as {signal}; a disturbance of "
        f"kind 'set' takes any parameter by name, and those with a reference in their name are "
        f"{listed}"
    )


def _power_reference_line(device: Any, target: str, parameter: Any) -> tuple[float, float]:
    """``(slope, offset)`` of a power reference against the turbine power it asks for.

    The power is per unit of the system base. The reference may be on the turbine's own
    base, or be a speed or a gate opening (``R (P / At + qNL)`` for a HYGOV), and the
    imported model holds the formula: it is what the reference starts from, worked out
    from the machine's torque, which is the power at nominal speed.
    """
    from VeraGridEngine.Utils.Symbolic.symbolic import get_expression_vars

    if _HELD_TORQUE.match(parameter.name):
        return 1.0, 0.0
    start = next(
        found[parameter]
        for block in device.rms_model.get_all_blocks()
        for found in (block.event_dict, block.mode_dict)
        if parameter in found
    )
    torque = {v.uid for v in get_expression_vars(start) if v.name in ("Te", "Te_", "Tm")}
    if len(torque) == 1 and len({v.uid for v in get_expression_vars(start)}) == 1:
        at = [float(start.eval_uid(dict.fromkeys(torque, x))) for x in (0.0, 1.0, 2.0)]
        slope = at[1] - at[0]
        if slope > 0.0 and math.isclose(at[2] - at[1], slope, rel_tol=1e-9):
            return slope, at[0]
    raise AndesAppError(
        f"setpoint {target}: how {parameter.name} of VeraGrid's RMS model stands to the turbine's "
        "power is not known; a disturbance of kind 'set' changes it in its own unit"
    )


def _move_behind_breaker(grid: Any, generator: Any, key: str) -> Any:
    """Put a breaker between a unit and its bus, and return it.

    The machine models VeraGrid builds from a .dyr record have no status parameter,
    so the unit gets a terminal bus of its own and an ideal connector to the bus it
    was on, whose model is the engine's circuit breaker: closed, the two buses are
    one point; open, no power crosses it and the machine runs on unloaded.

    Opened on both sides at once, as the template has it, the engine's Newton solve can
    settle on a voltage of zero at the bus that lost the unit, which satisfies its power
    balance and is not the answer (measured on Kundur). Two event parameters take the
    template's own ``Open`` apart for that reason: ``share``, the part of the unit's
    power that reaches the network, goes from 1 to 0, and ``Open`` lets go of the
    terminal a microsecond later.
    """
    import VeraGridEngine as vg
    from VeraGridEngine.Devices.Branches.switch import Switch
    from VeraGridEngine.enumerations import VarPowerFlowReferenceType as Reference
    from VeraGridEngine.Templates.Rms.buses.breaker import build_breaker_template
    from VeraGridEngine.Templates.Rms.buses.bus_rms_template import initialize_bus_rms
    from VeraGridEngine.Utils.Symbolic.templates_common_functions import set_rms_model

    factory = grid.var_factory
    network = generator.bus
    name = f"tensa_breaker_{key}"
    terminal = vg.Bus(name=name, code=name, Vnom=network.Vnom, is_slack=network.is_slack)
    terminal.Vm0, terminal.Va0 = network.Vm0, network.Va0
    grid.add_bus(terminal)
    initialize_bus_rms(terminal, factory)
    generator.bus = terminal
    # The unit's equations hold the voltage of the bus it was read on until they are set again.
    set_rms_model(generator, generator.rms_model, factory)
    breaker = Switch(name=name, code=name, bus_from=terminal, bus_to=network, active=True)
    grid.add_switch(breaker)

    block = build_breaker_template(factory, name=name).block
    opened = next(variable for variable in block.algebraic_vars if variable.name == "Open")
    row = block.algebraic_vars.index(opened)
    del block.algebraic_vars[row], block.init_eqs[opened]
    block.out_vars.remove(opened)
    clock = next(variable for variable in block.event_dict if variable.name == "t_o")
    del block.event_dict[clock]
    share = factory.add_var("share")
    block.event_dict[opened] = factory.add_const(0.0)
    block.event_dict[share] = factory.add_const(1.0)
    end = block.external_mapping
    p_from, q_from = end[Reference.Pf], end[Reference.Qf]
    block.algebraic_eqs = [
        end[Reference.Pt] + share * p_from,
        end[Reference.Qt] + share * q_from,
        (1.0 - opened) * (end[Reference.Vmf] - end[Reference.Vmt]) + opened * p_from,
        (1.0 - opened) * (end[Reference.Vaf] - end[Reference.Vat]) + opened * q_from,
    ]
    set_rms_model(breaker, block, factory)
    return breaker


def _starting_values(
    grid: Any, keys: KeyMap, document: CaseDocument, parameters: list[Any]
) -> dict[int, float]:
    """What the named event parameters stand at when the run starts.

    A reference is worked out by the model's own initialisation, so the problem is
    built and initialised once more and read. Needed only by a change that adds to or
    scales a value.
    """
    from VeraGridEngine.Simulations.Rms.problems.rms_problem_dae import RmsProblemDae
    from VeraGridEngine.Simulations.Rms.rms_options import RmsOptions

    problem = RmsProblemDae(
        grid=grid, options=RmsOptions(), pf_results=_solved_power_flow(grid, keys, document)
    )
    problem.set_events_group(None)
    values = problem._variable_parameters_values
    return {
        parameter.uid: float(values[problem._uid2idx_event_params[parameter.uid]])
        for parameter in parameters
    }


def _applied(old: float, method: str, amount: float) -> float:
    """The value a ``set`` or a ``setpoint`` leaves, by its method."""
    if method == "+":
        return old + amount
    if method == "-":
        return old - amount
    if method == "*":
        return old * amount
    if method == "/":
        if amount == 0.0:
            raise AndesAppError("a disturbance cannot divide by zero")
        return old / amount
    return amount


@dataclass(frozen=True)
class _Change:
    """One event parameter changed at one time.

    ``method`` and ``amount`` act on a value in the study's unit, of which the
    parameter is ``slope`` times plus ``offset``.
    """

    t: float
    device: Any
    parameter: Any
    amount: float
    method: str = "="
    slope: float = 1.0
    offset: float = 0.0

    def after(self, old: float) -> float:
        """What the parameter is changed to from ``old``."""
        if self.method == "=":
            return self.offset + self.slope * self.amount
        value = _applied((old - self.offset) / self.slope, self.method, self.amount)
        return self.offset + self.slope * value


def _without_what_changes_nothing(
    keys: KeyMap, disturbances: list[dict[str, Any]], notes: list[str]
) -> list[dict[str, Any]]:
    """The disturbances that act, in the order of their times.

    A trip of what is out by then, a closing of what is in, and a change to an element
    that is out of service from the start are left out with a note, as a switch that is
    told to go where it stands does nothing.
    """
    kinds = ("bus_fault", "branch_trip", "branch_close", "gen_trip", "load_step", "setpoint", "set")
    in_service: dict[str, bool] = {}
    acting: list[dict[str, Any]] = []
    for item in sorted(disturbances, key=lambda one: float(one.get("t") or one.get("t_on") or 0.0)):
        kind = str(item.get("kind"))
        if kind not in kinds:
            raise AndesAppError(f"VeraGrid does not run disturbance kind {kind!r}")
        if kind == "bus_fault":
            acting.append(item)
            continue
        target = str(item.get("target"))
        now = in_service.setdefault(target, bool(_target(keys, kind, target).active))
        switched = kind in ("branch_trip", "branch_close", "gen_trip")
        wanted = kind == "branch_close"
        if switched and now == wanted:
            state = "in service" if now else "out of service"
            notes.append(f"{kind} {target} at {float(item['t']):g} s: it is {state} by then.")
        elif not switched and not _target(keys, kind, target).active:
            notes.append(f"{kind} {target} at {float(item['t']):g} s: it is out of service.")
        else:
            acting.append(item)
            if switched:
                in_service[target] = wanted
    if len(acting) < len(disturbances):
        notes.append("What changes nothing was left out of the run.")
    return acting


def _add_disturbances(
    grid: Any,
    keys: KeyMap,
    document: CaseDocument,
    disturbances: list[dict[str, Any]],
    load_model: str,
) -> list[str]:
    """Translate study disturbances into VeraGrid's RMS events, and return notes.

    Every kind of the study document is taken. The value of a ``setpoint`` is in the
    unit the document gives it, whatever the unit of the model's own reference; that of
    a ``set`` is in the unit of the parameter it names.
    """
    from VeraGridEngine.Devices.Events.rms_events_group import RmsEventsGroup

    group = RmsEventsGroup(name="tensa_study")
    grid.add_rms_events_group(group)
    notes: list[str] = []
    breakers: dict[str, Any] = {}
    changes: list[_Change] = []
    acting = _without_what_changes_nothing(keys, disturbances, notes)
    for number, disturbance in enumerate(acting, start=1):
        kind = str(disturbance["kind"])
        if kind == "bus_fault":
            bus_key = str(disturbance.get("bus"))
            bus = keys.buses.get(bus_key)
            if bus is None:
                raise AndesAppError(f"bus_fault names unknown bus {bus_key!r}")
            _add_bus_fault(grid, bus, group, disturbance, number)
            continue
        target = str(disturbance["target"])
        device = _target(keys, kind, target)
        when = float(disturbance["t"])
        method = str(disturbance.get("method") or "=")
        if kind in ("branch_trip", "branch_close"):
            parameter = _event_parameter(device, "u")
            if parameter is None:
                raise AndesAppError(
                    f"{kind} {target}: the branch's RMS model has no switchable "
                    "status parameter and VeraGrid's event system cannot switch it"
                )
            changes.append(_Change(when, device, parameter, float(kind == "branch_close")))
        elif kind == "gen_trip":
            breaker = breakers[target] = _move_behind_breaker(grid, device, target)
            share = _event_parameter(breaker, "share")
            opened = when + _CLEARING_DT
            changes.append(_Change(when, breaker, share, 0.0))
            changes.append(_Change(opened, breaker, _event_parameter(breaker, "Open"), 1.0))
            # One more point right after the opening: the trapezoidal rule would take the slope
            # of the loaded machine into half of the first full step.
            changes.append(_Change(opened + _CLEARING_DT, breaker, share, 0.0))
        elif kind == "load_step":
            # A load is an injection in VeraGrid's RMS models, so what it draws is negative.
            names = ("P0", "Q0") if load_model == "impedance" else ("Pl0", "Ql0")
            for name, field in zip(names, ("p_mw", "q_mvar"), strict=True):
                parameter = _named_parameter(device, kind, target, name)
                slope = -1.0 / float(grid.Sbase)
                changes.append(
                    _Change(when, device, parameter, float(disturbance[field]), slope=slope)
                )
        elif kind == "setpoint":
            signal = str(disturbance["signal"])
            parameter = _signal_parameter(device, target, signal)
            slope, offset = 1.0, 0.0
            if signal == "p_ref":
                slope, offset = _power_reference_line(device, target, parameter)
                if _HELD_TORQUE.match(parameter.name):
                    notes.append(f"{target} has no governor: its p_ref is its mechanical power.")
            amount = float(disturbance["value"])
            changes.append(_Change(when, device, parameter, amount, method, slope, offset))
        else:
            parameter = _named_parameter(device, kind, target, str(disturbance["param"]))
            changes.append(
                _Change(when, device, parameter, float(disturbance["value"]), method)
            )

    relative = [change.parameter for change in changes if change.method != "="]
    values = _starting_values(grid, keys, document, relative) if relative else {}
    for change in sorted(changes, key=lambda one: one.t):
        parameter = change.parameter
        value = values[parameter.uid] = change.after(values.get(parameter.uid, 0.0))
        _add_event(
            grid, device=change.device, parameter=parameter, time=change.t, value=value, group=group
        )
    return notes


def _versions() -> dict[str, str]:
    """The engine version without importing VeraGrid at module import time."""
    try:
        return {"veragrid": metadata.version("VeraGridEngine")}
    except metadata.PackageNotFoundError:
        return {"veragrid": "unknown"}


def _empty_run(message: str, status: str, notes: list[str]) -> dict[str, Any]:
    """A truthful run summary for cancellation before results were allocated."""
    return {
        "converged": False,
        "final_t": 0.0,
        "status": status,
        "message": message,
        "versions": _versions(),
        "notes": notes,
        "traces": {"t": [], "variables": [], "truncated": False},
    }


def _result_column(results: Any, candidates: tuple[str, ...]) -> int | None:
    """Find a result column only through VeraGrid's uid mapping."""
    for name in candidates:
        uid = results.vars_glob_name2uid.get(name)
        if uid is not None and uid in results.uid2idx:
            return int(results.uid2idx[uid])
    return None


def _required_column(
    results: Any,
    device: Any,
    variable_names: tuple[str, ...],
    candidates: tuple[str, ...],
    series: str,
) -> int:
    """Find a device's variable by identity, with global names as a fallback.

    Global labels vary with the bus naming scheme. The device-to-variable map
    avoids guessing those labels while still resolving every column through
    VeraGrid's uid2idx mapping.
    """
    device_idtag = str(getattr(device, "idtag", ""))
    for mapped_device, variables in results.devices_vars_info.items():
        if mapped_device is not device and str(getattr(mapped_device, "idtag", "")) != device_idtag:
            continue
        by_name = {str(variable.name): variable for variable in variables}
        for name in variable_names:
            variable = by_name.get(name)
            if variable is not None and variable.uid in results.uid2idx:
                return int(results.uid2idx[variable.uid])
    column = _result_column(results, candidates)
    if column is None:
        raise AndesAppError(
            f"VeraGrid's results have no column for {series}; "
            f"tried device variables {', '.join(variable_names)} and {', '.join(candidates)}"
        )
    return column


class _SolverThatKeeps:
    """VeraGrid's solver, and what it had solved when it returned.

    The driver throws the answer of a solver away when the run was cancelled, and leaves
    zeros in its results.
    """

    def __init__(self, solver: Any) -> None:
        self._solver = solver
        self.solved: tuple[Any, Any, bool, bool] | None = None

    def simulate(self) -> tuple[Any, Any, bool, bool]:
        times, values, well_started, converged = self._solver.simulate()
        self.solved = (times, values, bool(well_started), bool(converged))
        return self.solved


def _out_of_step(times: Any, variables: list[dict[str, Any]]) -> float | None:
    """The first time two rotors stood more than half a turn apart."""
    angles = [v["values"] for v in variables if v["name"].startswith("rotor_angle|")]
    if len(angles) < 2 or not len(times):
        return None
    beyond = np.flatnonzero(np.ptp(np.asarray(angles, dtype=float), axis=0) > math.pi)
    return float(times[beyond[0]]) if beyond.size else None


def _cut_off(keys: KeyMap, disturbances: list[dict[str, Any]], until: float) -> list[str]:
    """The buses that no machine reaches once what was switched by ``until`` is switched."""
    branches = {key: bool(branch.active) for key, branch in keys.branches.items()}
    units = {key: bool(unit.active) for key, unit in keys.generators.items()}
    timed = [d for d in disturbances if d["kind"] in ("branch_trip", "branch_close", "gen_trip")]
    for event in sorted(timed, key=lambda d: float(d["t"])):
        if float(event["t"]) <= until:
            place = units if event["kind"] == "gen_trip" else branches
            place[str(event["target"])] = event["kind"] == "branch_close"
    reached = {id(keys.generators[key].bus) for key, running in units.items() if running and key in keys.generators}
    ends = [
        {id(keys.branches[key].bus_from), id(keys.branches[key].bus_to)}
        for key, closed in branches.items()
        if closed and key in keys.branches
    ]
    grown = True
    while grown:
        grown = False
        for pair in ends:
            if len(pair & reached) == 1:
                reached |= pair
                grown = True
    return [key for key, bus in keys.buses.items() if id(bus) not in reached]


def _dead_at_the_end(
    times: Any, variables: list[dict[str, Any]], disturbances: list[dict[str, Any]]
) -> list[str]:
    """The note on buses that end without a voltage where no fault acts any more."""
    if not len(times) or any(
        d["kind"] == "bus_fault" and float(d["t_on"]) <= times[-1] <= float(d["t_clear"]) + 0.05
        for d in disturbances
    ):
        return []
    dead = [
        v["name"].split("|", 1)[1]
        for v in variables
        if v["name"].startswith("voltage|") and abs(v["values"][-1]) < 1.0e-2
    ]
    if not dead:
        return []
    return [
        f"These buses have no voltage at the end of the run, with no fault on: {named(dead)}. "
        "VeraGrid's solver found no other answer to the balance of power there, and the run is "
        "not to be trusted from where the voltage goes."
    ]


def run_tds(
    grid: Any,
    keys: KeyMap,
    *,
    document: CaseDocument,
    t_end: float,
    step: float,
    disturbances: list[dict[str, Any]],
    load_model: str,
    abort_event: Any = None,
) -> dict[str, Any]:
    """Run a fixed-step trapezoidal RMS simulation and return neutral traces.

    ``document`` says at which angle the reference of each part of the network stands, where
    VeraGrid starts it at zero: all angles of a part are turned by that much. Device identity
    and result columns come from ``keys`` and VeraGrid's uid maps. If ``abort_event`` is
    supplied, a watcher calls ``driver.cancel()``, whose cancel checker is
    consulted by the solver between accepted chunks of work, and the answer holds
    the samples up to there with the status ``cancelled``.
    """
    from VeraGridEngine.enumerations import DynamicIntegrationMethod
    from VeraGridEngine.Simulations.Rms.rms_driver import RmsSimulationDriver
    from VeraGridEngine.Simulations.Rms.rms_options import RmsOptions

    if not math.isfinite(t_end) or t_end <= 0.0:
        raise AndesAppError(f"t_end must be finite and positive, got {t_end!r}")
    if not math.isfinite(step) or step <= 0.0:
        raise AndesAppError(f"step must be finite and positive, got {step!r}")
    notes = _drop_apart(grid, keys)
    _check_machines(keys)
    notes += attach_rms(grid, load_model)
    notes += _add_disturbances(grid, keys, document, disturbances, load_model)
    rotors = {key: rotor_of(unit) for key, unit in keys.generators.items() if unit.active}
    still = [key for key, pair in rotors.items() if pair is None]
    if still:
        notes.append(
            f"No rotor speed or angle for {_listed(still)}: the model has no rotor whose angle "
            "turns with one speed."
        )
    pf_results = _solved_power_flow(grid, keys, document)
    turn = {
        id(bus): angle - float(np.angle(own))
        for bus, angle, own in zip(
            grid.buses, case_angles(grid, document, pf_results.voltage), pf_results.voltage,
            strict=True,
        )
    }
    kept: list[_SolverThatKeeps] = []

    class Driver(RmsSimulationDriver):  # type: ignore[misc]
        def _build_back_euler_solver(self, *args: Any, **kwargs: Any) -> Any:
            solver = prepared(
                super()._build_back_euler_solver(*args, **kwargs),
                [float(event.time) for event in grid.rms_events],
            )
            kept.append(_SolverThatKeeps(solver))
            return kept[-1]

    driver = Driver(
        grid,
        RmsOptions(
            time_step=step,
            simulation_time=t_end,
            integration_method=DynamicIntegrationMethod.DaeTrapezoidal,
            max_iter=50,
        ),
        pf_results,
    )

    stop_watcher = threading.Event()

    def watch_abort() -> None:
        while not stop_watcher.wait(0.05):
            if abort_event.is_set():
                driver.cancel()
                return

    watcher: threading.Thread | None = None
    if abort_event is not None:
        watcher = threading.Thread(target=watch_abort, name="veragrid-rms-abort", daemon=True)
        watcher.start()
    try:
        with shared_parts():
            driver.run()
    finally:
        stop_watcher.set()
        if watcher is not None:
            watcher.join(timeout=1.0)
        cancelled = abort_event is not None and abort_event.is_set()
        if abort_event is not None:
            # The stop is spent by the run it ended; left set, it would end the next one.
            abort_event.clear()

    results = driver.results
    solved = kept[-1].solved if kept else None
    if results is None or (cancelled and solved is None):
        message = (
            "The VeraGrid run was cancelled before it produced results."
            if cancelled
            else "VeraGrid's solver did not converge and produced no results at t = 0 s."
        )
        return _empty_run(message, "cancelled" if cancelled else "failed", notes)

    values = np.asarray(results.values, dtype=float)
    if values.ndim != 3 or values.shape[2] == 0:
        return _empty_run(
            "The VeraGrid run was cancelled before it produced results."
            if cancelled
            else "VeraGrid's solver did not converge and produced no samples at t = 0 s.",
            "cancelled" if cancelled else "failed",
            notes,
        )
    whole = values.shape[0]
    samples = values[:, :, 0] if solved is None else np.asarray(solved[1], dtype=float)
    times = np.arange(samples.shape[0], dtype=float) * step
    columns: list[tuple[str, int]] = []
    for key, bus in keys.buses.items():
        code = str(bus.code)
        columns.append(
            (
                build_name("voltage", key),
                _required_column(
                    results,
                    bus,
                    ("Vm",),
                    (f"VmBUS{code}_1", f"Vm{code}_1"),
                    f"voltage of {key}",
                ),
            )
        )
    for key, bus in keys.buses.items():
        code = str(bus.code)
        columns.append(
            (
                build_name("angle", key),
                _required_column(
                    results,
                    bus,
                    ("Va",),
                    (f"VaBUS{code}_1", f"Va{code}_1"),
                    f"angle of {key}",
                ),
            )
        )
    for place, quantity in enumerate(("rotor_speed", "rotor_angle")):
        columns += [
            (build_name(quantity, key), int(results.uid2idx[pair[place].uid]))
            for key, pair in rotors.items()
            if pair is not None
        ]

    selected = np.column_stack([samples[:, column] for _name, column in columns])
    finite_rows = np.all(np.isfinite(selected), axis=1)
    count = 0
    while count < len(times) and finite_rows[count]:
        count += 1
    times = times[:count]
    turned = {build_name("angle", key): turn[id(bus)] for key, bus in keys.buses.items()} | {
        build_name("rotor_angle", key): turn[id(keys.generators[key].bus)] for key in rotors
    }
    variables = [
        {"name": name, "values": (samples[:count, column] + turned.get(name, 0.0)).tolist()}
        for name, column in columns
    ]
    notes += _dead_at_the_end(times, variables, disturbances)
    final_t = float(times[-1]) if len(times) else 0.0
    reached_end = final_t >= t_end - 1e-9
    converged = (
        bool(results.converged[0] if solved is None else solved[3])
        and count == whole
        and reached_end
    )
    if converged:
        status = "success"
        message = f"VeraGrid's solver converged to t = {final_t:g} s."
    elif cancelled and count == samples.shape[0]:
        status = "cancelled"
        message = f"The run was stopped at t = {final_t:g} s of the requested {t_end:g} s."
    else:
        status = "failed"
        message = (
            f"VeraGrid's solver did not converge; it stopped at t = {final_t:g} s "
            f"of the requested {t_end:g} s."
        )
        lost = _cut_off(keys, disturbances, final_t + step)
        if lost:
            message += (
                f" The switching left these buses without a machine: {named(lost)}. VeraGrid has "
                "no solution for a part of the network that nothing feeds."
            )
        apart = _out_of_step(times, variables)
        if apart is not None:
            message += (
                f" From t = {apart:g} s two rotor angles were more than 180 degrees apart, which is "
                "loss of synchronism unless the network had split."
            )
    return {
        "converged": converged,
        "final_t": final_t,
        "status": status,
        "message": message,
        "versions": _versions(),
        "notes": notes,
        "traces": {
            "t": [float(value) for value in times],
            "variables": variables,
            "truncated": False,
        },
    }


__all__ = ["attach_rms", "run_eig", "run_tds"]
