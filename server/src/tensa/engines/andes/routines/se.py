"""State estimation with ANDES's SE routine, through the wrapper's ``run_se``."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from tensa.core.errors import SeNonConvergentError, SePrerequisiteError, SeUnderDeterminedError
from tensa.core.open_lines import ends_out_of_service_count
from tensa.engines.andes.case_doc import build_case_document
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

_ALGORITHMS = {
    "least_squares": ("wls", "weighted least squares"),
    "least_absolute": ("lav", "least absolute values"),
}
# What ANDES holds the angle of a reference to, in rad.
_REFERENCE_SIGMA = 1e-6


class _Network:
    """The System as an estimate reads it: keys, units and the buses that are supplied."""

    def __init__(self, wrapper: Any) -> None:
        self.wrapper = wrapper
        self.ss = wrapper._require_loaded()  # noqa: SLF001 - the wrapper's loaded System
        self.base = float(self.ss.config.mva)
        book = wrapper.keys()
        bus, line = self.ss.Bus, self.ss.Line
        self.bus_keys = [str(book.key_of("Bus", idx)) for idx in bus.idx.v]
        self.idx = dict(zip(self.bus_keys, bus.idx.v, strict=True))
        self.idx |= {str(book.key_of("Line", idx)): idx for idx in line.idx.v}
        dark = set(bus.islanded_buses)
        for number in bus.nosw_island:
            dark |= set(bus.island_sets[number])
        self.dark = sorted(int(place) for place in dark)
        self._supplied = {key for i, key in enumerate(self.bus_keys) if i not in dark}

    def supplied(self, key: str) -> bool:
        """Whether a bus is joined to a reference."""
        return key in self._supplied

    def per_unit(self, row: Measurement) -> float:
        """What one unit of a measurement is in ANDES's units."""
        return {"v": 1.0, "angle": math.radians(1.0)}.get(row.type, 1.0 / self.base)

    def measured(self, rows: Sequence[Measurement]) -> Any:
        """The rows as ANDES's own measurements, in the same order."""
        from andes.se import Measurements

        made = Measurements(self.ss)
        for row in rows:
            model = "Bus" if row.type in BUS_QUANTITIES else "Line"
            name = {"v": "v", "angle": "a"}.get(row.type, row.type)
            kind = "direct" if row.type in ("v", "angle") else row.type
            # Its public calls add P and Q in pairs; one meter can read one of them.
            made._append(  # noqa: SLF001
                model, name, self.idx[row.key], row.sigma * self.per_unit(row), kind
            )
        made.finalize()
        made.z = np.array([row.value * self.per_unit(row) for row in rows], dtype=float)
        return made

    def values(self, angle: Any, magnitude: Any, rows: Sequence[Measurement]) -> Any:
        """What the voltages make of each measurement, in its own unit."""
        from andes.se import StaticEvaluator

        scale = np.array([self.per_unit(row) for row in rows])
        return StaticEvaluator(self.ss, self.measured(rows)).h(angle, magnitude) / scale

    def estimate(self, angle: Any, magnitude: Any, rows: Sequence[Measurement]) -> Estimate:
        """The fit at these voltages, without the buses that have no supply."""
        from andes.se import StaticEvaluator

        size = len(self.bus_keys)
        measured = self.measured(rows)
        derivative = StaticEvaluator(self.ss, measured).H_numerical(angle, magnitude)
        derivative /= np.array([self.per_unit(row) for row in rows])[:, None]
        fixed = set(self.dark) | self.references(rows)
        columns = [i for i in range(size) if i not in fixed]
        columns += [size + i for i in range(size) if i not in set(self.dark)]
        lit = [i for i in range(size) if i not in set(self.dark)]
        return Estimate(
            v_pu={self.bus_keys[i]: float(magnitude[i]) for i in lit},
            angle_deg={self.bus_keys[i]: math.degrees(float(angle[i])) for i in lit},
            values=lambda asked: self.values(angle, magnitude, asked),
            jacobian=derivative[:, columns],
            state_keys=[self.bus_keys[i % size] for i in columns],
        )

    def references(self, rows: Sequence[Measurement]) -> set[int]:
        """The buses whose angle ANDES holds: one in each island where no angle is measured."""
        bus = self.ss.Bus
        measured = {self.bus_keys.index(row.key) for row in rows if row.type == "angle"}
        slack = [int(bus.idx2uid(idx)) for idx in self.ss.Slack.bus.v]
        held = set()
        for island in bus.island_sets:
            if measured & set(island) or set(island) & set(self.dark):
                continue
            held.add(next((place for place in slack if place in island), int(island[0])))
        return held


def _fit(network: _Network, rows: list[Measurement], options: Mapping[str, Any]) -> Estimate:
    """One run of the wrapper's state estimation over the measurements."""
    wrapper, ss = network.wrapper, network.ss
    angle, magnitude = np.array(ss.Bus.a.v, dtype=float), np.array(ss.Bus.v.v, dtype=float)
    sigma = np.array([row.sigma for row in rows])
    check_observable(network.estimate(angle, magnitude, rows), sigma)
    measured = network.measured(rows)
    # A bus without supply is a state ANDES has all the same. Nothing joins it to the others,
    # so any value will do to settle it.
    for place in network.dark:
        for name, value in (("v", 1.0), ("a", 0.0)):
            measured._append("Bus", name, ss.Bus.idx.v[place], _REFERENCE_SIGMA, "direct")  # noqa: SLF001
            measured.z = np.append(measured.z, value)
    measured.finalize()
    held, flat = wrapper._se_measurements, ss.SE.config.flat_start  # noqa: SLF001
    wrapper._se_measurements = measured  # noqa: SLF001 - what run_se reads
    ss.SE.config.flat_start = int(bool(options["flat_start"]))
    try:
        wrapper.run_se(
            algorithm=_ALGORITHMS[options["estimator"]][0],
            tol=options["tolerance"],
            max_iter=options["max_iterations"],
        )
        found = np.array(ss.SE.a_est, dtype=float), np.array(ss.SE.v_est, dtype=float)
    except (SeNonConvergentError, SeUnderDeterminedError) as exc:
        raise NoEstimateError(str(exc)) from exc
    finally:
        wrapper._se_measurements = held  # noqa: SLF001
        ss.SE.config.flat_start = flat
    if not np.all(np.isfinite(found)):
        raise NoEstimateError("ANDES's state estimation ended without a finite voltage")
    return network.estimate(*found, rows)


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Estimate the voltages of the case and test the measurements against them."""
    method = f"ANDES's state estimation by {_ALGORITHMS[options['estimator']][1]}"
    try:
        ss = state._solved(SePrerequisiteError)  # noqa: SLF001 - the wrapper's loaded System
    except SePrerequisiteError:
        return Answer(
            method=method, converged=False,
            status="the power flow did not converge, and ANDES starts its estimate from it",
        )
    with ends_out_of_service_count(ss):
        return _estimated(state, options, method)


def _estimated(state: Any, options: dict[str, Any], method: str) -> Answer:
    ss = state._require_loaded()  # noqa: SLF001 - the wrapper's loaded System
    network = _Network(state)
    angle, magnitude = np.array(ss.Bus.a.v, dtype=float), np.array(ss.Bus.v.v, dtype=float)
    if not (np.all(np.isfinite(angle)) and np.all(np.isfinite(magnitude))):
        # A part of the network without a reference leaves its equations singular, and ANDES
        # answers such a power flow as solved.
        dark = ", ".join(network.bus_keys[place] for place in network.dark[:5])
        return Answer(
            method=method, converged=False,
            status="the power flow of ANDES has no finite voltages"
            + (f"; {len(network.dark)} buses are joined to no reference ({dark})" if dark else ""),
        )
    document = build_case_document(state)
    rows = given_or_made(
        document, options, lambda asked: network.values(angle, magnitude, asked),
        network.supplied, engine="ANDES",
        quantities=(*BUS_QUANTITIES, "p_flow", "q_flow"), ends=("from",),
    )
    notes = []
    if float(ss.dae.t) > 0.0:
        notes.append(
            "The case stands at the end of a time-domain run, and what is read from it is that "
            "state and not the power flow."
        )
    if network.dark:
        notes.append(f"{len(network.dark)} buses are not supplied and have no estimate.")
    return estimation_answer(
        rows, lambda used: _fit(network, used, options), options,
        method=method, least_squares=options["estimator"] == "least_squares", notes=notes,
    )


__all__ = ["run"]
