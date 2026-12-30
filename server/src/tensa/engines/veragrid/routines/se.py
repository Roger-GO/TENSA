"""State estimation with VeraGrid's estimators.

VeraGrid stops each of its solvers by another rule: Newton's method by the gradient, which
grows with the weights, the other two by a step their damping shortens. Here a fit has settled
once an undamped step would move no voltage by more than the tolerance, and a solver that
stopped before that goes on from where it was.

Two things VeraGrid has are not offered. The derivative of a measured current is taken without
its sign, so a fit to currents ends beside the least squares. The decoupled solver leaves the
measured voltages out and divides the reactive readings by the voltages of the buses, one by
one, which works only where there are as many of the one as of the other.
"""

from __future__ import annotations

import math
import warnings
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.estimation import (
    BUS_QUANTITIES,
    Estimate,
    Measurement,
    NoEstimateError,
    check_observable,
    estimation_answer,
    given_or_made,
)
from tensa.engines.routines import Answer
from tensa.engines.veragrid.grid import reason_of
from tensa.engines.veragrid.repeated import RepeatedPowerFlow
from tensa.engines.veragrid.static import case_angles

_SOLVERS = {
    "newton": ("solve_se_nr", "Newton's method on the normal equations"),
    "gauss_newton": ("solve_se_gauss_newton", "the Gauss-Newton method with a bounded step"),
    "levenberg_marquardt": ("solve_se_lm", "the Levenberg-Marquardt method"),
}
# VeraGrid's own defaults.
_TOLERANCE_PU, _ITERATIONS = 1e-8, 100
# Its Gauss-Newton counts a smaller deviation, in pu, as this one.
_SIGMA_FLOOR_PU = 1e-5
# Its order of the measurements, by quantity and end, with the names of its lists of each and
# the class it reads them from.
_ORDER = (
    ("p_inj", "", "p_inj", "p_idx", "PiMeasurement"),
    ("q_inj", "", "q_inj", "q_idx", "QiMeasurement"),
    ("p_flow", "from", "pf_value", "pf_idx", "PfMeasurement"),
    ("p_flow", "to", "pt_value", "pt_idx", "PtMeasurement"),
    ("q_flow", "from", "qf_value", "qf_idx", "QfMeasurement"),
    ("q_flow", "to", "qt_value", "qt_idx", "QtMeasurement"),
    ("v", "", "vm_value", "vm_idx", "VmMeasurement"),
    ("angle", "", "va_value", "va_idx", "VaMeasurement"),
)


@dataclass(frozen=True)
class _Island:
    """One part of the network with a reference, in VeraGrid's arrays."""

    circuit: Any
    admittances: Any
    connections: Any
    indices: Any
    #: The places of its buses among all buses.
    buses: Any
    bus_place: Mapping[str, int]
    branch_place: Mapping[str, int]


class _Network:
    """The parts of the case that have a reference, and what voltages make of a measurement."""

    def __init__(self, flow: RepeatedPowerFlow) -> None:
        self.flow = flow
        self.base = float(flow.network.Sbase)
        self.keys = flow.bus_keys
        self.islands: list[_Island] = []
        for circuit in flow.network.split_into_islands():
            indices = circuit.get_simulation_indices()
            if not len(indices.vd):
                continue
            buses = np.asarray(circuit.bus_data.original_idx, dtype=int)
            branches = np.asarray(circuit.passive_branch_data.original_idx, dtype=int)
            self.islands.append(
                _Island(
                    circuit=circuit,
                    admittances=circuit.get_admittance_matrices(),
                    connections=circuit.get_connectivity_matrices(),
                    indices=indices,
                    buses=buses,
                    bus_place={self.keys[at]: i for i, at in enumerate(buses)},
                    branch_place={flow.branch_keys[at]: i for i, at in enumerate(branches)},
                )
            )
        self.island_of = {
            key: island
            for island in self.islands
            for key in (*island.bus_place, *island.branch_place)
        }
        solved = flow.solve()
        # VeraGrid holds a reference at zero, and the case may give it an angle.
        size = len(self.keys)
        self.reference = np.array(case_angles(flow.grid, flow.document, np.ones(size)))
        self.solved = None
        if solved is not None:
            found = np.asarray(solved.voltage)
            self.solved = np.abs(found) * np.exp(
                1j * np.array(case_angles(flow.grid, flow.document, found))
            )

    def supplied(self, key: str) -> bool:
        """Whether a bus is in a part with a reference."""
        return key in self.island_of

    def start(self, *, flat: bool) -> Any:
        """The voltages the estimate starts from: the solved ones, or 1 pu at the angle of the
        reference with the references at their set points."""
        if self.solved is not None and not flat:
            return self.solved.copy()
        voltage = np.ones(len(self.keys), dtype=complex)
        for island in self.islands:
            given = np.asarray(island.circuit.bus_data.Vbus)
            held = np.asarray(island.indices.vd)
            voltage[island.buses] = np.exp(1j * self.reference[island.buses])
            voltage[island.buses[held]] *= np.abs(given[held])
        return voltage

    def values(self, voltage: Any, rows: Sequence[Measurement]) -> Any:
        """What the voltages make of each measurement, in its own unit."""
        parts = {}
        for island in self.islands:
            at, matrices = voltage[island.buses], island.admittances
            data = island.circuit.passive_branch_data
            parts[id(island)] = (
                at,
                at * np.conj(matrices.Ybus @ at) * self.base,
                {
                    "from": at[data.F] * np.conj(matrices.Yf @ at) * self.base,
                    "to": at[data.T] * np.conj(matrices.Yt @ at) * self.base,
                },
            )
        answer = np.empty(len(rows))
        for i, row in enumerate(rows):
            island = self.island_of[row.key]
            at, injected, flows = parts[id(island)]
            if row.type in BUS_QUANTITIES:
                place = island.bus_place[row.key]
                answer[i] = {
                    "v": abs(at[place]),
                    "angle": math.degrees(np.angle(at[place])),
                    "p_inj": injected[place].real,
                    "q_inj": injected[place].imag,
                }[row.type]
                continue
            power = flows[row.end][island.branch_place[row.key]]
            answer[i] = power.real if row.type == "p_flow" else power.imag
        return answer

    def per_unit(self, row: Measurement) -> float:
        """What one unit of a measurement is in VeraGrid's per-unit arrays."""
        return {"v": 1.0, "angle": math.radians(1.0)}.get(row.type, 1.0 / self.base)


class _Fit:
    """The measurements of one island as VeraGrid reads them."""

    def __init__(
        self, network: _Network, island: _Island, rows: Sequence[Measurement], *,
        hold_reference: bool,
    ) -> None:
        from VeraGridEngine.Devices import measurement as devices
        from VeraGridEngine.Simulations.StateEstimation.state_estimation_inputs import (
            StateEstimationInput,
        )

        self.island = island
        self.hold_reference = hold_reference
        #: The places of its measurements among all, in VeraGrid's order.
        self.places: list[int] = []
        self.unit: list[float] = []
        self.inputs = StateEstimationInput()
        self.devices: list[Any] = []
        mine = {**island.bus_place, **island.branch_place}
        for kind, end, held, index, name in _ORDER:
            for i, row in enumerate(rows):
                if (row.type, row.end) != (kind, end) or row.key not in mine:
                    continue
                # A voltage is read in pu and an angle in radians, a power in MW or MVAr.
                scale = network.per_unit(row) if kind in ("v", "angle") else 1.0
                device = getattr(devices, name)(row.value * scale, row.sigma * scale)
                getattr(self.inputs, held).append(device)
                getattr(self.inputs, index).append(mine[row.key])
                self.devices.append(device)
                self.places.append(i)
                self.unit.append(network.per_unit(row))
        self.sigma = np.array([rows[i].sigma for i in self.places]) * np.array(self.unit)
        self.value = np.array([rows[i].value for i in self.places]) * np.array(self.unit)
        free = np.asarray(island.indices.no_slack, dtype=int)
        size = free if hold_reference else np.arange(len(island.buses))
        self.state = np.concatenate([free, size])
        self.free_angles = len(free)

    def linearise(self, voltage: Any) -> tuple[Any, Any]:
        """The derivative of the measurements by the state and their values, in per unit."""
        from VeraGridEngine.Simulations.StateEstimation.state_estimation import Jacobian_SE

        circuit, matrices = self.island.circuit, self.island.admittances
        data, joined = circuit.passive_branch_data, self.island.connections
        derivative, found, _power = Jacobian_SE(
            matrices.Ybus, matrices.Yf, matrices.Yt, voltage, data.F, data.T,
            joined.Cf, joined.Ct, self.inputs, self.island.indices.no_slack,
            np.zeros(len(voltage), dtype=complex), self.hold_reference,
        )
        return derivative.tocsc(), found

    def step(self, voltage: Any) -> float:
        """The most an undamped step moves an angle, in radians, or a voltage, in pu."""
        from scipy.sparse import diags  # type: ignore[import-untyped]
        from scipy.sparse.linalg import splu  # type: ignore[import-untyped]

        derivative, found = self.linearise(voltage)
        weighted = diags(1.0 / self.sigma) @ derivative
        size = np.sqrt(np.asarray(weighted.multiply(weighted).sum(axis=0)).ravel())
        size[size == 0.0] = 1.0
        scaled = (weighted @ diags(1.0 / size)).tocsc()
        try:
            moved = splu((scaled.T @ scaled).tocsc()).solve(
                scaled.T @ ((self.value - found) / self.sigma)
            )
        except RuntimeError:  # a matrix without an inverse
            return math.inf
        moved = np.abs(moved / size)
        return float(np.max(moved)) if np.all(np.isfinite(moved)) else math.inf

    def solve(self, start: Any, solver: str, tolerance: float, most: int) -> Any | None:
        """The voltages of the fit, or none where it has not settled."""
        from VeraGridEngine.Simulations.StateEstimation import state_estimation

        name, _label = _SOLVERS[solver]
        circuit, matrices = self.island.circuit, self.island.admittances
        data, indices, joined = (
            circuit.passive_branch_data, self.island.indices, self.island.connections
        )
        # The fit does not change when every deviation is multiplied by one number.
        widen = max(1.0, _SIGMA_FLOOR_PU / float(np.min(self.sigma)))
        if solver == "gauss_newton" and widen > 1.0:
            for device in self.devices:
                device.sigma = device.sigma * widen
        voltage, before = start, np.array(circuit.bus_data.Vbus)
        try:
            while most > 0:
                circuit.bus_data.Vbus = voltage
                found = getattr(state_estimation, name)(
                    nc=circuit, Ybus=matrices.Ybus, Yf=matrices.Yf, Yt=matrices.Yt,
                    Yshunt_bus=matrices.Yshunt_bus, F=data.F, T=data.T, Cf=joined.Cf,
                    Ct=joined.Ct, se_input=self.inputs, vd=indices.vd, pv=indices.pv,
                    no_slack=indices.no_slack, scn_idx=0, tol=tolerance, max_iter=most,
                    fixed_slack=self.hold_reference,
                )
                voltage = np.asarray(found.V)
                if not np.all(np.isfinite(voltage)):
                    return None
                if self.step(voltage) <= tolerance:
                    return voltage
                most -= max(1, int(found.iterations))
        finally:
            circuit.bus_data.Vbus = before
        return None


def _fit(network: _Network, rows: list[Measurement], options: Mapping[str, Any]) -> Estimate:
    """One run of VeraGrid's estimator over the measurements, a part of the network at a time."""
    hold = bool(options["hold_reference_voltage"])
    fits = [_Fit(network, island, rows, hold_reference=hold) for island in network.islands]
    keys = np.array(network.keys)
    state_keys = [str(key) for fit in fits for key in keys[fit.island.buses[fit.state]]]

    def estimate(voltage: Any) -> Estimate:
        derivative = np.zeros((len(rows), len(state_keys)))
        column = 0
        for fit in fits:
            width = len(fit.state)
            if fit.places:
                part, _found = fit.linearise(voltage[fit.island.buses])
                derivative[fit.places, column : column + width] = (
                    part.toarray() / np.array(fit.unit)[:, None]
                )
            column += width
        at = {
            key: complex(voltage[island.buses[place]])
            for island in network.islands
            for key, place in island.bus_place.items()
        }
        order = [key for key in network.keys if key in at]
        return Estimate(
            v_pu={key: abs(at[key]) for key in order},
            angle_deg={key: math.degrees(float(np.angle(at[key]))) for key in order},
            values=lambda asked: network.values(voltage, asked),
            jacobian=derivative,
            state_keys=state_keys,
        )

    voltage = network.start(flat=bool(options["flat_start"]))
    check_observable(estimate(voltage), np.array([row.sigma for row in rows]))
    tolerance = float(options["tolerance"] or _TOLERANCE_PU)
    most = int(options["max_iterations"] or _ITERATIONS)
    for fit in fits:
        try:
            with warnings.catch_warnings(), np.errstate(all="ignore"):
                warnings.simplefilter("ignore")  # scipy on a matrix without an inverse
                found = fit.solve(
                    voltage[fit.island.buses], options["solver"], tolerance, most
                )
        except (ArithmeticError, RuntimeError, ValueError) as exc:
            raise NoEstimateError(f"VeraGrid's estimator found no solution: {reason_of(exc)}") from exc
        if found is None:
            raise NoEstimateError(
                f"VeraGrid's estimator did not settle to {tolerance:g} pu in {most} iterations; "
                "a larger tolerance, more iterations or another solver may help"
            )
        voltage[fit.island.buses] = found
    return estimate(voltage)


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Estimate the voltages of the case and test the measurements against them."""
    _exchange, document, grid, keys = state.require()
    method = f"VeraGrid's weighted least squares by {_SOLVERS[options['solver']][1]}"
    network = _Network(RepeatedPowerFlow(grid, keys, document))
    if not network.islands:
        raise ElementValidationError("state estimation needs a reference bus with a unit in service")
    notes = [*state.notes, *network.flow.notes()]
    if network.solved is None:
        if options["measurements"] is None:
            return Answer(
                method=method, converged=False, notes=notes,
                status="the power flow the measurements are made from did not converge",
            )
        if not options["flat_start"]:
            notes.append("The power flow of the case did not converge; the start is 1 pu.")
    truth = network.start(flat=False)
    rows = given_or_made(
        document, options, lambda asked: network.values(truth, asked), network.supplied,
        engine="VeraGrid", quantities=(*BUS_QUANTITIES, "p_flow", "q_flow"),
    )
    left = sum(not network.supplied(key) for key in network.keys)
    if left:
        notes.append(f"{left} buses are not supplied and have no estimate.")
    return estimation_answer(
        rows, lambda used: _fit(network, used, options), options,
        method=method, least_squares=True, notes=notes,
    )


__all__ = ["run"]
