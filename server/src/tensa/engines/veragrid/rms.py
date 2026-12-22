"""VeraGrid small-signal and RMS time-domain analyses.

The setup order here is the one VeraGrid's RMS models require: restore voltage
control, initialise buses, then attach branch and injection models before the
power flow. Engine imports stay inside functions so importing TENSA does not
load VeraGrid.
"""

from __future__ import annotations

import math
import threading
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

_CLEARING_STEPS = 12
_CLEARING_DT = 1e-6


def attach_rms(grid: Any, load_model: str) -> list[str]:
    """Attach every RMS model VeraGrid needs and return what was changed.

    A generator with equal reactive limits is imported as fixed-Q, so voltage
    control is restored explicitly. Buses without models are initialised before
    the branch, load and shunt templates are attached; omitting any of these
    steps can produce plausible but incorrect dynamics without an exception.
    """
    if load_model not in ("impedance", "power"):
        raise AndesAppError(
            f"unknown load_model {load_model!r}; expected 'impedance' or 'power'"
        )

    from VeraGridEngine.enumerations import VoltageDependentPowerModel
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
    for generator in grid.get_generators():
        generator.is_controlled = True
    for bus in grid.buses:
        if bus.rms_model.empty():
            initialize_bus_rms(bus, factory)
    for line in grid.lines:
        set_rms_model(line, get_line_rms_template(factory).block, factory)
    for transformer in grid.transformers2w:
        set_rms_model(transformer, get_transformer2w_rms(factory).block, factory)
    voltage_model = (
        VoltageDependentPowerModel.ConstantImpedance
        if load_model == "impedance"
        else VoltageDependentPowerModel.ConstantPower
    )
    for load in grid.get_loads():
        set_rms_model(
            load,
            get_voltage_dependent_power_rms_template(factory, voltage_model).block,
            factory,
        )
    for shunt in grid.get_shunts():
        set_rms_model(shunt, ShuntLoadBuild(factory).block, factory)

    model_name = "ConstantImpedance" if load_model == "impedance" else "ConstantPower"
    return [
        "Generator voltage control was restored after the PSS/E import.",
        f"Loads use VeraGrid's {model_name} voltage-dependent RMS model.",
    ]


def _machine_model(generator: Any) -> str:
    """The imported machine model's name, for a useful refusal."""
    rms_model = getattr(generator, "rms_model", None)
    if rms_model is None or rms_model.empty():
        return "no dynamic model"
    name = str(getattr(rms_model, "name", "")).strip()
    return name or "unnamed dynamic model"


def _check_machines(keys: KeyMap) -> None:
    """Refuse a static-only generating unit before VeraGrid solves silently."""
    for key, generator in keys.generators.items():
        model = _machine_model(generator)
        if model == "no dynamic model":
            raise AndesAppError(
                f"generator {key} has model 'no dynamic model': VeraGrid requires "
                "an RMS machine model for eigenvalues and time-domain simulation"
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
    """Tie VeraGrid's reason to the generator and model that caused it."""
    candidates = list(keys.generators.items())
    selected: tuple[str, Any] | None = None
    for key, generator in candidates:
        model = _machine_model(generator)
        bus_code = str(getattr(getattr(generator, "bus", None), "code", ""))
        if (model != "unnamed dynamic model" and model in reason) or (
            bus_code and bus_code in reason
        ):
            selected = (key, generator)
            break
    if selected is None and candidates:
        selected = candidates[0]
    if selected is None:
        return AndesAppError(f"VeraGrid refused the RMS dynamic models: {reason}")
    key, generator = selected
    return AndesAppError(
        f"VeraGrid refused generator {key}, model {_machine_model(generator)!r}: {reason}"
    )


def _solved_power_flow(grid: Any) -> Any:
    """The operating point the dynamics start from."""
    import VeraGridEngine as vg

    solved = vg.power_flow(grid)
    if not solved.converged:
        raise AndesAppError(
            "VeraGrid's power flow did not converge, so there is no operating point to start from"
        )
    return solved


def run_eig(grid: Any, keys: KeyMap, *, load_model: str) -> dict[str, Any]:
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

    _check_machines(keys)
    notes = attach_rms(grid, load_model)
    pf_results = _solved_power_flow(grid)
    driver: Any = None
    try:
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
    values = [complex(value) for value in driver.results.eigenvalues]
    factors = np.asarray(driver.results.participation_factors, dtype=float).T.tolist()
    modes: list[dict[str, float]] = []
    for value in values:
        settled = _settle_axis(_settle_zero(value, 1e-6))
        modes.append(
            {
                "real": float(settled.real),
                "imag": float(settled.imag),
                "frequency_hz": _compute_frequency_hz(settled),
                "damping_ratio": _compute_damping_ratio(settled),
            }
        )
    notes.append(
        "Eigenvalues and participation factors come from VeraGrid's paired "
        "decomposition; TENSA's shared zero-eigenvalue rules are applied."
    )
    return {
        "eigenvalues": modes,
        "participation_factors": factors,
        "state_names": [str(name) for name in driver.results.stat_vars_array],
        "load_model": load_model,
        "notes": notes,
    }


def _event_parameter(device: Any, name: str) -> Any | None:
    """A switchable RMS parameter by name, or None when the model has none."""
    rms_model = getattr(device, "rms_model", None)
    if rms_model is None:
        return None
    return {var.name: var for var in rms_model.mode_dict}.get(name)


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


def _add_disturbances(
    grid: Any, keys: KeyMap, disturbances: list[dict[str, Any]]
) -> None:
    """Translate study disturbances, refusing every kind VeraGrid cannot switch."""
    from VeraGridEngine.Devices.Events.rms_events_group import RmsEventsGroup

    group = RmsEventsGroup(name="tensa_study")
    grid.add_rms_events_group(group)
    for number, disturbance in enumerate(disturbances, start=1):
        kind = str(disturbance.get("kind"))
        if kind == "bus_fault":
            bus_key = str(disturbance.get("bus"))
            bus = keys.buses.get(bus_key)
            if bus is None:
                raise AndesAppError(f"bus_fault names unknown bus {bus_key!r}")
            _add_bus_fault(grid, bus, group, disturbance, number)
        elif kind in ("branch_trip", "branch_close"):
            target = str(disturbance.get("target"))
            branch = keys.branches.get(target)
            if branch is None:
                raise AndesAppError(f"{kind} names unknown branch {target!r}")
            parameter = _event_parameter(branch, "u")
            if parameter is None:
                raise AndesAppError(
                    f"{kind} {target}: the branch's RMS model has no switchable "
                    "status parameter and VeraGrid's event system cannot switch it"
                )
            _add_event(
                grid,
                device=branch,
                parameter=parameter,
                time=float(disturbance["t"]),
                value=0.0 if kind == "branch_trip" else 1.0,
                group=group,
            )
        else:
            raise AndesAppError(f"VeraGrid does not run disturbance kind {kind!r}")


def _versions() -> dict[str, str]:
    """The engine version without importing VeraGrid at module import time."""
    try:
        return {"veragrid": metadata.version("VeraGridEngine")}
    except metadata.PackageNotFoundError:
        return {"veragrid": "unknown"}


def _empty_run(message: str, status: str) -> dict[str, Any]:
    """A truthful run summary for cancellation before results were allocated."""
    return {
        "converged": False,
        "final_t": 0.0,
        "status": status,
        "message": message,
        "versions": _versions(),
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

    ``document`` identifies the case being run; device identity and result
    columns come from ``keys`` and VeraGrid's uid maps. If ``abort_event`` is
    supplied, a watcher calls ``driver.cancel()``, whose cancel checker is
    consulted by the solver between accepted chunks of work.
    """
    del document  # The loaded grid and KeyMap are the executable form of this document.
    from VeraGridEngine.enumerations import DynamicIntegrationMethod
    from VeraGridEngine.Simulations.Rms.rms_driver import RmsSimulationDriver
    from VeraGridEngine.Simulations.Rms.rms_options import RmsOptions

    if not math.isfinite(t_end) or t_end <= 0.0:
        raise AndesAppError(f"t_end must be finite and positive, got {t_end!r}")
    if not math.isfinite(step) or step <= 0.0:
        raise AndesAppError(f"step must be finite and positive, got {step!r}")
    _check_machines(keys)
    attach_rms(grid, load_model)
    _add_disturbances(grid, keys, disturbances)
    pf_results = _solved_power_flow(grid)
    driver = RmsSimulationDriver(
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
        driver.run()
    finally:
        stop_watcher.set()
        if watcher is not None:
            watcher.join(timeout=1.0)

    results = driver.results
    if results is None:
        cancelled = abort_event is not None and abort_event.is_set()
        message = (
            "The VeraGrid run was cancelled before it produced results."
            if cancelled
            else "VeraGrid's solver did not converge and produced no results at t = 0 s."
        )
        return _empty_run(message, "cancelled" if cancelled else "failed")

    values = np.asarray(results.values, dtype=float)
    if values.ndim != 3 or values.shape[2] == 0:
        return _empty_run(
            "VeraGrid's solver did not converge and produced no samples at t = 0 s.",
            "failed",
        )
    samples = values[:, :, 0]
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
    for quantity, prefix in (("rotor_speed", "omega"), ("rotor_angle", "delta")):
        for key, generator in keys.generators.items():
            code = str(generator.bus.code)
            columns.append(
                (
                    build_name(quantity, key),
                    _required_column(
                        results,
                        generator,
                        (prefix,),
                        (f"{prefix}{code}_1",),
                        f"{quantity} of {key}",
                    ),
                )
            )

    selected = np.column_stack([samples[:, column] for _name, column in columns])
    finite_rows = np.all(np.isfinite(selected), axis=1)
    count = 0
    while count < len(times) and finite_rows[count]:
        count += 1
    times = times[:count]
    variables = [
        {"name": name, "values": [float(value) for value in samples[:count, column]]}
        for name, column in columns
    ]
    final_t = float(times[-1]) if len(times) else 0.0
    reached_end = final_t >= t_end - 1e-9
    converged = bool(results.converged[0]) and count == samples.shape[0] and reached_end
    if converged:
        status = "success"
        message = f"VeraGrid's solver converged to t = {final_t:g} s."
    else:
        status = "failed"
        message = (
            f"VeraGrid's solver did not converge; it stopped at t = {final_t:g} s "
            f"of the requested {t_end:g} s."
        )
    return {
        "converged": converged,
        "final_t": final_t,
        "status": status,
        "message": message,
        "versions": _versions(),
        "traces": {
            "t": [float(value) for value in times],
            "variables": variables,
            "truncated": False,
        },
    }


__all__ = ["attach_rms", "run_eig", "run_tds"]
