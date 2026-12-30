"""State estimation with pandapower's estimators.

The estimator works on pandapower's admittance matrices, which know a transformer without its
charging: the net of this engine holds that as shunts at the buses. A flow measured at the end
of a transformer includes the charging, so for the estimate it goes back into the branch.
"""

from __future__ import annotations

import copy
import logging
import math
import warnings
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.estimation import (
    BRANCH_QUANTITIES,
    BUS_QUANTITIES,
    Estimate,
    Measurement,
    NoEstimateError,
    check_observable,
    estimation_answer,
    given_or_made,
)
from tensa.engines.pandapower.network import BuiltNetwork, follow_the_case
from tensa.engines.routines import Answer

# The estimator of the study as pandapower's algorithm and the estimator inside it.
_ESTIMATORS = {
    "least_squares": ("wls", "wls", "weighted least squares"),
    "least_absolute": ("lp", "lav", "least absolute values"),
    "huber": ("irwls", "shgm", "the Schweppe-Huber generalised M estimator"),
    "quadratic_constant": ("opt", "qc", "the quadratic-constant estimator"),
    "quadratic_linear": ("opt", "ql", "the quadratic-linear estimator"),
}
_OPTIMISERS = {"truncated_newton": "TNC", "newton_cg": "Newton-CG", "l_bfgs_b": "L-BFGS-B"}
# pandapower's own defaults.
_TOLERANCE_PU, _ITERATIONS = 1e-6, 50
# Its least squares counts a smaller deviation, in pu, as this one.
_SIGMA_FLOOR_PU = 1e-5
# Its deviation of the injection of a bus without a unit or a load, in pu.
_ZERO_INJECTION_SIGMA_PU = 0.001


class _Network:
    """The buses and branches of the estimate, and what any voltages make of a measurement."""

    def __init__(self, built: BuiltNetwork) -> None:
        self.built = built
        self.base = float(built.net.sn_mva)
        self.net = copy.deepcopy(built.net)
        follow_the_case(built, self.net, constant_power=True)
        charging = [i for i in self.net.shunt.index if i not in set(built.shunts.values())]
        self.net.shunt.loc[charging, "in_service"] = False
        self.solved = self._power_flow()
        # The estimator wants a measurement to build its arrays; this one is replaced.
        first = next(iter(built.buses))
        self.v = np.array([])
        eppci = self.arrays([Measurement("v", built.buses[first].key, "", 1.0, 1.0)], 1.0)
        size = len(eppci["bus"])
        lookup = self.net._pd2ppc_lookups["bus"]  # noqa: SLF001 - pandapower's own numbering
        self.bus = {
            bus.key: int(lookup[number])
            for number, bus in built.buses.items()
            if 0 <= lookup[number] < size
        }
        self.keys = [""] * size
        for key, place in self.bus.items():
            self.keys[place] = key
        self.branch = self._branches(eppci)
        self.ybus, self.yf, self.yt = eppci.get_Y()
        self.free_angle = eppci.non_slack_bus_mask

    def _power_flow(self) -> dict[str, complex] | None:
        """The voltages of the case's own power flow, or none when it has no solution."""
        import pandapower as pp
        from pandapower.powerflow import LoadflowNotConverged

        net = copy.deepcopy(self.built.net)
        try:
            pp.runpp(
                net, algorithm="nr", init="auto", calculate_voltage_angles=True,
                tolerance_mva=1e-8, trafo_model="pi", numba=False,
            )
        except (LoadflowNotConverged, np.linalg.LinAlgError):
            return None
        polar = net.res_bus.vm_pu * np.exp(1j * np.radians(net.res_bus.va_degree))
        return {bus.key: complex(polar.at[number]) for number, bus in self.built.buses.items()}

    def arrays(self, rows: Sequence[Measurement], widen: float) -> Any:
        """pandapower's arrays of the network with the measurements on them."""
        import pandapower as pp
        from pandapower.estimation.ppc_conversion import pp2eppci
        from pandapower.pypower.idx_brch import BR_B, BR_B_ASYM, BR_G, BR_G_ASYM, TAP

        net = self.net
        net.measurement = net.measurement.iloc[0:0]
        numbers = {bus.key: number for number, bus in self.built.buses.items()}
        branches = {row.key: row for row in self.built.branches}
        for row in rows:
            sigma = row.sigma * widen
            if row.type in BUS_QUANTITIES:
                kind = {"v": "v", "angle": "va", "p_inj": "p", "q_inj": "q"}[row.type]
                # pandapower counts a bus's power as drawn from the network.
                sign = -1.0 if kind in ("p", "q") else 1.0
                pp.create_measurement(net, kind, "bus", sign * row.value, sigma, numbers[row.key])
                continue
            branch = branches[row.key]
            side = row.end if branch.table == "line" else {"from": "hv", "to": "lv"}[row.end]
            pp.create_measurement(
                net, row.type[0], branch.table, row.value, sigma, branch.index, side=side
            )
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # pandas on pandapower's use of it
            _net, _ppc, eppci = pp2eppci(net, v_start=None, delta_start=None, zero_injection=None)
        places = self._branches(eppci)
        for branch in self.built.branches:
            if branch.key in places and branch.shunts:
                # Its shunts are off here and stand in the branch, the first behind the ratio.
                at = eppci["branch"][places[branch.key]]
                square = float(np.real(at[TAP]) or 1.0) ** 2
                for own, more, mva in (
                    (BR_G, BR_G_ASYM, branch.loss_mw), (BR_B, BR_B_ASYM, branch.charging_mvar)
                ):
                    first, second = mva[0] * square / self.base, mva[1] / self.base
                    at[own] += 2.0 * first
                    at[more] += 2.0 * (second - first)
        eppci["internal"].pop("Ybus", None)
        return eppci

    def _branches(self, eppci: Any) -> dict[str, int]:
        """The row of each branch in pandapower's arrays, which leave out what is off."""
        on = np.asarray(eppci["internal"]["branch_is"], dtype=bool)
        places = np.cumsum(on) - 1
        answer = {}
        for table in ("line", "trafo"):
            if not len(self.net[table]):
                continue
            start = self.net._pd2ppc_lookups["branch"][table][0]  # noqa: SLF001
            row_of = {int(index): start + i for i, index in enumerate(self.net[table].index)}
            for branch in self.built.branches:
                if branch.table == table and on[row_of[branch.index]]:
                    answer[branch.key] = int(places[row_of[branch.index]])
        return answer

    def supplied(self, key: str) -> bool:
        """Whether a bus is joined to a reference."""
        return key in self.bus

    def start(self, flat: bool) -> Any:
        """The voltages the estimate starts from, with the angles of the references held."""
        grids = self.net.ext_grid[self.net.ext_grid.in_service]
        held = {
            self.built.buses[int(bus)].key: math.radians(float(angle))
            for bus, angle in zip(grids.bus, grids.va_degree, strict=True)
        }
        if self.solved is not None and not flat:
            return np.array([self.solved[key] for key in self.keys])
        angle = next(iter(held.values()), 0.0)
        return np.exp(1j * np.array([held.get(key, angle) for key in self.keys]))

    def values(self, voltage: Any, rows: Sequence[Measurement]) -> Any:
        """What the voltages make of each measurement, in its own unit."""
        at_bus = voltage * np.conj(self.ybus @ voltage) * self.base
        # The rows of the branch arrays hold the buses in the numbering of the voltages.
        current = {"from": self.yf @ voltage, "to": self.yt @ voltage}
        ends = {branch.key: (branch.from_bus, branch.to_bus) for branch in self.built.branches}
        answer = np.empty(len(rows))
        for i, row in enumerate(rows):
            if row.type in BUS_QUANTITIES:
                place = self.bus[row.key]
                answer[i] = {
                    "v": abs(voltage[place]),
                    "angle": math.degrees(np.angle(voltage[place])),
                    "p_inj": at_bus[place].real,
                    "q_inj": at_bus[place].imag,
                }[row.type]
                continue
            bus = self.built.buses[ends[row.key][0 if row.end == "from" else 1]]
            through = complex(current[row.end][self.branch[row.key]])
            if row.type == "i_flow":
                answer[i] = abs(through) * self.base / (math.sqrt(3.0) * float(bus.vn_kv or 0.0))
                continue
            power = complex(voltage[self.bus[bus.key]]) * through.conjugate() * self.base
            answer[i] = power.real if row.type == "p_flow" else power.imag
        return answer

    def per_unit(self, row: Measurement) -> float:
        """What one unit of a measurement is in the units of pandapower's arrays."""
        if row.type == "v":
            return 1.0
        if row.type == "angle":
            return math.radians(1.0)
        if row.type != "i_flow":
            return 1.0 / self.base
        branch = next(branch for branch in self.built.branches if branch.key == row.key)
        number = branch.from_bus if row.end == "from" else branch.to_bus
        return math.sqrt(3.0) * float(self.built.buses[number].vn_kv or 0.0) / self.base


def _zero_injections(built: BuiltNetwork, network: _Network) -> list[str]:
    """The supplied buses that neither a unit nor a load in service stands on."""
    held = {row.bus for row in built.generators if row.in_service}
    held |= {load.bus for load in built.document.loads if load.in_service}
    return [
        bus.key
        for number, bus in built.buses.items()
        if number not in held and network.supplied(bus.key)
    ]


def _jacobian(eppci: Any, network: _Network, rows: Sequence[Measurement], voltage: Any) -> Any:
    """The derivative of the measurements at ``voltage``, a row each in the order given."""
    from pandapower.estimation.algorithm.matrix_base import BaseAlgebra

    algebra = BaseAlgebra(eppci)
    state = np.r_[np.angle(voltage)[eppci.non_slack_buses], np.abs(voltage)]
    derivative = algebra.create_hx_jacobian(state).toarray()
    # The rows of the measurement table are numbered in the order they were created.
    order = np.argsort(eppci.pp_meas_indices)
    return derivative[order] / np.array([network.per_unit(row) for row in rows])[:, None]


def _constraint_derivative(eppci: Any, places: list[int], voltage: Any) -> Any:
    from pandapower.estimation.algorithm.matrix_base import BaseAlgebraZeroInjConstraints

    algebra = BaseAlgebraZeroInjConstraints(eppci)
    state = np.r_[np.angle(voltage)[eppci.non_slack_buses], np.abs(voltage)]
    return algebra.create_cx_jacobian(state, places, places).toarray()


def _fit(
    network: _Network, rows: list[Measurement], options: Mapping[str, Any], exact: list[str]
) -> Estimate:
    """One run of pandapower's estimator over the measurements."""
    from pandapower.estimation.state_estimation import ALGORITHM_MAPPING

    algorithm, estimator, _label = _ESTIMATORS[options["estimator"]]
    if exact:
        algorithm = "wls_with_zero_constraint"
    sigma_pu = np.array([row.sigma * network.per_unit(row) for row in rows])
    # The fit does not change when every deviation is multiplied by one number.
    widen = max(1.0, _SIGMA_FLOOR_PU / float(np.min(sigma_pu))) if algorithm == "wls" else 1.0
    sigma = np.array([row.sigma for row in rows])
    eppci = network.arrays(rows, widen)
    voltage = network.start(bool(options["flat_start"]))
    places = [network.bus[key] for key in exact]
    names = np.array(network.keys)
    state_keys = [*names[eppci.non_slack_buses], *names]

    def estimate(at: Any) -> Estimate:
        return Estimate(
            v_pu={key: float(abs(at[place])) for key, place in network.bus.items()},
            angle_deg={
                key: math.degrees(float(np.angle(at[place]))) for key, place in network.bus.items()
            },
            values=lambda asked: network.values(at, asked),
            jacobian=_jacobian(eppci, network, rows, at),
            state_keys=state_keys,
            constraints=_constraint_derivative(eppci, places, at) if places else None,
        )

    check_observable(estimate(voltage), sigma)
    if places:
        from pandapower.estimation.idx_bus import ZERO_INJ_FLAG
        from pandapower.pypower.idx_bus import bus_cols

        eppci["bus"][places, bus_cols + ZERO_INJ_FLAG] = True
    eppci.v, eppci.delta = np.abs(voltage), np.angle(voltage)
    eppci.E = np.r_[eppci.delta[eppci.non_slack_buses], eppci.v]
    quiet = logging.getLogger("tensa.engines.pandapower.estimation")
    solver = ALGORITHM_MAPPING[algorithm](
        float(options["tolerance"] or _TOLERANCE_PU),
        int(options["max_iterations"] or _ITERATIONS),
        quiet,
    )
    extra: dict[str, Any] = {}
    if algorithm in ("opt", "irwls", "lp"):
        extra["estimator"] = estimator
    if algorithm in ("opt", "irwls"):
        extra["a"] = float(options["break_point"])
    if algorithm == "opt":
        extra.update(verbose=False, opt_method=_OPTIMISERS[options["optimiser"]])
    failure = (
        f"pandapower's estimator did not settle to {solver.tolerance:g} pu in "
        f"{solver.max_iterations} iterations; a larger tolerance or more iterations may help"
    )
    try:
        with warnings.catch_warnings(), np.errstate(all="ignore"):
            warnings.simplefilter("ignore")
            solver.estimate(eppci, **extra)
    except Exception as exc:  # noqa: BLE001 - its optimiser raises a bare Exception
        raise NoEstimateError(f"pandapower's estimator found no solution: {exc}") from exc
    found = np.asarray(eppci.v) * np.exp(1j * np.asarray(eppci.delta))
    if not solver.successful or not np.all(np.isfinite(found)):
        raise NoEstimateError(failure)
    return estimate(found)


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Estimate the voltages of the case and test the measurements against them."""
    built: BuiltNetwork = state.require_built()
    _algorithm, _estimator, label = _ESTIMATORS[options["estimator"]]
    method = f"pandapower's state estimation by {label}"
    least_squares = options["estimator"] == "least_squares"
    if options["zero_injection"] == "exact" and not least_squares:
        raise ElementValidationError(
            "pandapower holds an injection at zero exactly with least_squares alone; choose "
            "zero_injection measured or another estimator"
        )
    if not any(row.is_ref and row.in_service for row in built.generators):
        raise ElementValidationError("state estimation needs a reference bus with a unit in service")
    network = _Network(built)
    solved = network.solved
    notes: list[str] = []
    if solved is None:
        if options["measurements"] is None:
            return Answer(
                method=method, converged=False,
                status="the power flow the measurements are made from did not converge",
            )
        if not options["flat_start"]:
            notes.append("The power flow of the case did not converge; the start is 1 pu.")
    truth = network.start(flat=False)
    rows = given_or_made(
        built.document, options, lambda asked: network.values(truth, asked), network.supplied,
        engine="pandapower", quantities=(*BUS_QUANTITIES, *BRANCH_QUANTITIES),
    )
    if any(row.type == "i_flow" for row in rows) and not all(
        bus.vn_kv for bus in built.document.buses
    ):
        raise ElementValidationError(
            "a measured current in kA needs the base voltage of every bus, and the case lacks some"
        )
    if len(network.bus) < len(built.buses):
        notes.append(
            f"{len(built.buses) - len(network.bus)} buses are not supplied and have no estimate."
        )
    exact: list[str] = []
    replaced: set[tuple[str, str, str]] = set()
    if options["zero_injection"] != "none":
        empty = _zero_injections(built, network)
        injections = [(kind, key, "") for key in empty for kind in ("p_inj", "q_inj")]
        measured = {row.mark for row in rows}
        if options["zero_injection"] == "exact":
            exact, replaced = empty, measured & set(injections)
        else:
            sigma = _ZERO_INJECTION_SIGMA_PU * network.base
            added = [Measurement(*mark, 0.0, sigma) for mark in injections if mark not in measured]
            rows += added
            notes.append(f"{len(added)} injections of zero were added to the measurements.")
        if not empty:
            notes.append("Every supplied bus has a unit or a load, so no injection is known to be zero.")
    if options["estimator"] == "least_absolute":
        notes.append(
            "pandapower's least absolute values weigh a pu of every measurement alike and do not "
            "use the standard deviations."
        )
    return estimation_answer(
        rows, lambda used: _fit(network, used, options, exact), options,
        method=method, least_squares=least_squares, notes=notes, replaced=frozenset(replaced),
    )


__all__ = ["run"]
