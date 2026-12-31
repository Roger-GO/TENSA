"""Network equivalents with VeraGrid: Ward, Di-Shi and the two PTDF reductions.

VeraGrid's own Ward and Di-Shi functions do not give back the voltages they start from. The
first (``ward_standard_reduction``) works out its shunts without the branches that go away
with the buses; the second (``di_shi_reduction``) moves units to kept buses with the set
points they had elsewhere, loses all but one of the units of a bus and refuses a selection in
which every kept bus borders the part taken away. Both use the elimination and the search for
the nearest bus that are called here directly, and the loads are worked out from the solved
flows. The PTDF reductions are VeraGrid's, held to the DC flows of the case afterwards.
"""

from __future__ import annotations

import cmath
from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.routines import Answer
from tensa.engines.veragrid.grid import reason_of
from tensa.engines.veragrid.static import run_dcpf, run_pflow

_METHODS = {
    "ward": (
        "Ward equivalent: VeraGrid eliminates the buses outside the kept ones from the "
        "admittance matrix at its solved AC power flow. The branches come in addition to those "
        "between kept buses, and what they do not carry of the flow into the part taken away "
        "is a constant-power load."
    ),
    "di_shi": (
        "Di-Shi equivalent: the branches of VeraGrid's Ward elimination, the units of the part "
        "taken away moved to the nearest kept bus, and loads that give back the solved AC "
        "power flow."
    ),
    "ptdf": (
        "PTDF reduction: VeraGrid moves the units and loads of the part taken away to the "
        "nearest kept bus and adds loads that keep the DC flows of the kept branches."
    ),
    "ptdf_projected": (
        "Projected PTDF reduction: VeraGrid replaces the generation and the load of the part "
        "taken away, each by itself, with injections at the kept buses that keep the DC flows "
        "of the kept branches."
    ),
}
# An admittance under this, in pu, is rounding: its flow is part of the added load anyway.
_NO_COUPLING_PU = 1.0e-9
# VeraGrid's Di-Shi reduction leaves out an equivalent branch of a larger reactance.
_DI_SHI_LARGEST_X_PU = 5.0
_TOLERANCE_PU = 1.0e-8
# What an equivalent may miss before it is not one: volts per unit and MW.
_SAME_VOLTAGE_PU = 1.0e-6
_SAME_FLOW_MW = 1.0e-4


class _Reduction:
    """One grid on its way from the case to its equivalent."""

    def __init__(self, state: Any, options: dict[str, Any]) -> None:
        _exchange, self.document, _grid, _keys = state.require()
        self.method = str(options["reduction"])
        self.grid, self.keys = state.fresh_grid(for_dc=self.method not in ("ward", "di_shi"))
        self.notes: list[str] = list(state.notes)
        for key in options["keep"]:
            if key not in self.keys.buses:
                raise ElementValidationError(f"keep names {key!r}, which is not a bus of the case")
        self.kept: list[str] = list(dict.fromkeys(options["keep"]))
        self.key_of = {id(bus): key for key, bus in self.keys.buses.items()}
        self.before: dict[str, Any] = {}
        self.moved: list[dict[str, Any]] = []
        self.branches: list[dict[str, Any]] = []
        self.loads: dict[str, complex] = {}
        self._check_references()

    def _check_references(self) -> None:
        missing = [
            bus.key
            for bus in self.document.buses
            if bus.type == "ref" and bus.in_service and bus.key not in self.kept
        ]
        if missing:
            raise ElementValidationError(
                "every reference bus must be kept for an equivalent; missing " + ", ".join(missing)
            )

    def ends(self, branch: Any) -> tuple[str, str]:
        return self.key_of[id(branch.bus_from)], self.key_of[id(branch.bus_to)]

    def take_solution(self, solved: dict[str, Any]) -> None:
        """Hold the solved case, and clear away what no equivalent has to stand for."""
        self.before = solved
        dead = [key for key in self.kept if solved["bus_voltages"][key] == 0.0]
        if dead:
            raise ElementValidationError(
                "a kept bus must have a voltage; these are out of service or have no supply: "
                + ", ".join(dead)
            )
        # Buses no path in service joins to a kept one have no part in the equivalent, and
        # their equations alone may have no solution.
        joined: dict[str, list[str]] = {}
        for branch in self.keys.branches.values():
            if branch.active:
                first, second = self.ends(branch)
                joined.setdefault(first, []).append(second)
                joined.setdefault(second, []).append(first)
        reached = set(self.kept)
        waiting = list(self.kept)
        while waiting:
            for other in joined.get(waiting.pop(), []):
                if other not in reached and solved["bus_voltages"][other] != 0.0:
                    reached.add(other)
                    waiting.append(other)
        self.outside = [key for key in self.keys.buses if key in reached and key not in self.kept]
        for branch in self.keys.branches.values():
            if not branch.active and not set(self.ends(branch)) <= set(self.kept):
                self.grid.delete_branch(branch)
        self._delete(key for key in self.keys.buses if key not in reached)

    def _delete(self, keys: Any) -> None:
        buses = [self.keys.buses[key] for key in keys]
        if buses:
            self.grid.delete_buses(lst=buses, delete_associated=True)

    def places(self, keys: list[str]) -> Any:
        """Where the buses ``keys`` are in the arrays of the grid as it is now."""
        place = {id(bus): i for i, bus in enumerate(self.grid.buses)}
        return np.array([place[id(self.keys.buses[key])] for key in keys], dtype=int)

    def into(self, flows: dict[str, Any], kept: set[str]) -> dict[str, complex]:
        """What flows from each of the ``kept`` buses into the part taken away, in MVA."""
        answer: dict[str, complex] = {}
        for key, branch in self.keys.branches.items():
            first, second = self.ends(branch)
            if not branch.active or (first in kept) == (second in kept):
                continue
            flow = flows[key]
            if first in kept:
                answer[first] = answer.get(first, 0j) + complex(flow["p"], flow["q"] or 0.0)
            else:
                answer[second] = answer.get(second, 0j) + complex(
                    flow["p_to"], flow["q_to"] or 0.0
                )
        return answer

    def note_moved(self, units: dict[str, Any], own_bus: dict[str, str]) -> None:
        """List the units that hang on another bus than their own."""
        for key, unit in units.items():
            if unit.active and self.key_of[id(unit.bus)] != own_bus[key]:
                self.moved.append(
                    {
                        "key": key,
                        "bus": self.key_of[id(unit.bus)],
                        "p_mw": float(self.before["generator_outputs"][key]["p"]),
                    }
                )

    # The Ward elimination, and Di-Shi's units on top of it.

    def ward(self) -> None:
        """Branches between the kept buses that border the part taken away, and loads."""
        self.loads = self.into(self.before["line_flows"], set(self.kept))
        boundary = sorted(self.loads)
        rows = self._eliminated(boundary) if len(boundary) > 1 else []
        if self.method == "di_shi":
            left_out = [row for row in rows if row[2].imag > _DI_SHI_LARGEST_X_PU]
            rows = [row for row in rows if row[2].imag <= _DI_SHI_LARGEST_X_PU]
            if left_out:
                self.notes.append(
                    f"{len(left_out)} equivalent branches of more than "
                    f"{_DI_SHI_LARGEST_X_PU:g} pu are left out, as VeraGrid's Di-Shi reduction "
                    "does; the added loads hold their flows."
                )
            self._move_units()
        self._delete(self.outside)
        self._add(rows)

    def _eliminated(self, boundary: list[str]) -> list[tuple[str, str, complex]]:
        """The equivalent branches: their buses and impedance in per unit."""
        from VeraGridEngine.Compilers.circuit_to_data import compile_numerical_circuit_at
        from VeraGridEngine.Topology.GridReduction.di_shi_grid_reduction import (
            ward_reduction_linear,
        )

        # The first end of a branch of the equivalent is the bus the case names first.
        order = {key: place for place, key in enumerate(self.keys.buses)}
        boundary = sorted(boundary, key=order.__getitem__)
        ybus = (
            compile_numerical_circuit_at(self.grid, scn_idx=0, t_idx=None)
            .get_admittance_matrices()
            .Ybus
        )
        coupling, _boundary_matrix = ward_reduction_linear(
            Ybus=ybus,
            e_buses=self.places(self.outside),
            b_buses=self.places(boundary),
            i_buses=self.places([key for key in self.kept if key not in set(boundary)]),
        )
        joined = -np.asarray(coupling)
        if not np.all(np.isfinite(joined)):
            raise RuntimeError("its admittance matrix is singular")
        # A phase shift in the part taken away makes the two directions differ. A branch of R
        # and X has one value, their mean, and the rest of the flow goes to the loads.
        mean = (joined + joined.T) / 2.0
        first, second = np.nonzero(np.triu(np.abs(mean) > _NO_COUPLING_PU, k=1))
        shifted = int(
            np.sum(
                np.abs(joined - joined.T)[first, second] > 1.0e-6 * np.abs(mean[first, second])
            )
        )
        if shifted:
            self.notes.append(
                f"{shifted} branches of the equivalent stand for paths through a phase shift, "
                "which R and X alone cannot hold. The added loads make up for it at this "
                "operating point only."
            )
        return [
            (boundary[int(i)], boundary[int(j)], complex(1.0 / mean[i, j]))
            for i, j in zip(first, second, strict=True)
        ]

    def _move_units(self) -> None:
        """Hang the units of the part taken away on the kept bus VeraGrid finds nearest."""
        from VeraGridEngine.Topology.GridReduction.di_shi_grid_reduction import (
            find_gen_relocation,
        )

        gone = set(self.outside)
        units = {
            key: unit
            for key, unit in self.keys.generators.items()
            if self.key_of.get(id(unit.bus)) in gone
        }
        own_bus = {key: self.key_of[id(unit.bus)] for key, unit in units.items()}
        find_gen_relocation(grid=self.grid, reduction_bus_indices=self.places(self.outside))
        # VeraGrid moves one unit of each bus. The others belong where that one went.
        went = {
            own_bus[key]: unit.bus
            for key, unit in units.items()
            if self.key_of[id(unit.bus)] != own_bus[key]
        }
        for key, unit in units.items():
            unit.bus = went.get(own_bus[key], unit.bus)
        self.note_moved(units, own_bus)
        for row in self.moved:
            unit, output = units[row["key"]], self.before["generator_outputs"][row["key"]]
            # At its new bus the unit holds the voltage that bus has, not the one it held
            # before, and the load there takes what the unit now brings.
            unit.Vset = self.before["bus_voltages"][row["bus"]]
            self.loads[row["bus"]] = self.loads.get(row["bus"], 0j) + complex(
                output["p"], output["q"] or 0.0
            )
        stayed = sum(unit.active for unit in units.values()) - len(self.moved)
        if stayed:
            self.notes.append(
                f"{stayed} units found no kept bus to move to and are part of the added loads."
            )

    def voltage(self, key: str) -> complex:
        return cmath.rect(self.before["bus_voltages"][key], self.before["bus_angles"][key])

    def _add(self, rows: list[tuple[str, str, complex]]) -> None:
        """Put the equivalent's branches and loads into the grid."""
        import VeraGridEngine.Devices as dev

        base = float(self.grid.Sbase)
        for first, second, z in rows:
            current = (self.voltage(first) - self.voltage(second)) / z
            self.loads[first] -= self.voltage(first) * current.conjugate() * base
            self.loads[second] += self.voltage(second) * current.conjugate() * base
            # Between buses of two nominal voltages VeraGrid gives a line or a reactance a
            # ratio of its own; a transformer takes its two sides from its buses.
            branch = dev.Transformer2W(
                name=f"equivalent {first} {second}",
                bus_from=self.keys.buses[first],
                bus_to=self.keys.buses[second],
                r=z.real,
                x=z.imag,
            )
            self.grid.add_transformer2w(branch)
            self.branches.append(
                {"from_key": first, "to_key": second, "r_pu": z.real, "x_pu": z.imag}
            )
        for key, power in self.loads.items():
            self.grid.add_load(
                bus=self.keys.buses[key],
                api_obj=dev.Load(name=f"equivalent {key}", P=power.real, Q=power.imag),
            )

    def solved_voltages(self) -> dict[str, float] | None:
        """The voltages of the equivalent, solved from those it has to give back."""
        import VeraGridEngine as vg

        for key in self.kept:
            bus = self.keys.buses[key]
            bus.Vm0 = self.before["bus_voltages"][key]
            bus.Va0 = self.before["bus_angles"][key]
        result = vg.power_flow(
            self.grid,
            vg.PowerFlowOptions(
                tolerance=_TOLERANCE_PU, use_stored_guess=True, retry_with_other_methods=False
            ),
        )
        if not bool(result.converged):
            return None
        return {
            self.key_of[id(bus)]: abs(complex(result.voltage[i]))
            for i, bus in enumerate(self.grid.buses)
        }

    # The PTDF reductions.

    def ptdf(self, *, share_slack: bool) -> float:
        """Run VeraGrid's reduction; the largest change of a kept branch's flow, in MW."""
        from VeraGridEngine.Topology.GridReduction.ptdf_grid_reduction import (
            ptdf_reduction,
            ptdf_reduction_projected,
        )

        flows = self._shared_flows() if share_slack else {
            key: flow["p"] for key, flow in self.before["line_flows"].items()
        }
        own_bus = {key: self.key_of[id(unit.bus)] for key, unit in self.keys.generators.items()}
        if self.outside:
            places = self.places(self.outside)
            if self.method == "ptdf":
                ptdf_reduction(self.grid, places)
            else:
                ptdf_reduction_projected(
                    self.grid, places, scn_idx=0, distribute_slack=share_slack
                )
        self._drop_absorbed()
        kept = set(self.kept)
        left = {id(unit) for unit in self.grid.get_generators()}
        self.note_moved(
            {key: unit for key, unit in self.keys.generators.items() if id(unit) in left}, own_bus
        )
        self.loads = self._new_loads()
        if not share_slack:
            self._correct(self.into(self.before["line_flows"], kept))
        after = self._shared_flows() if share_slack else self._dc_flows()
        return max(
            (
                abs(after[key] - flows[key])
                for key, branch in self.keys.branches.items()
                if branch.active and set(self.ends(branch)) <= kept
            ),
            default=0.0,
        )

    def _drop_absorbed(self) -> None:
        """Take account of the kept buses VeraGrid took away with their neighbours."""
        there = {id(bus) for bus in self.grid.buses}
        if any(id(self.keys.buses[key]) in there for key in self.outside):
            raise ElementValidationError(
                "a PTDF reduction keeps the flows between kept buses, and no two of these are "
                "joined by a branch; use the ward or the di_shi reduction"
            )
        absorbed = [key for key in self.kept if id(self.keys.buses[key]) not in there]
        if not absorbed:
            return
        references = {bus.key for bus in self.document.buses if bus.type == "ref"}
        named = ", ".join(absorbed[:5]) + (" and others" if len(absorbed) > 5 else "")
        if references & set(absorbed):
            raise ElementValidationError(
                "a PTDF reduction takes a kept bus away when all its neighbours go, and one of "
                f"these is a reference bus: {named}. Keep a neighbour of it too."
            )
        self.kept = [key for key in self.kept if key not in absorbed]
        self.notes.append(
            f"{len(absorbed)} kept buses have no kept neighbour, so the PTDF reduction took "
            f"them away as well: {named}."
        )

    def _new_loads(self) -> dict[str, complex]:
        """The load now at each kept bus beyond its own, generation counted against it."""
        own = {
            id(device)
            for key, device in [*self.keys.loads.items(), *self.keys.generators.items()]
            if key in self._at_home
        } | self._drawn_at_home
        added: dict[str, complex] = {}
        for sign, devices in ((1.0, self.grid.get_loads()), (-1.0, self.grid.get_generators())):
            for device in devices:
                moved_unit = sign < 0 and id(device) in self._units
                if device.active and id(device) not in own and not moved_unit:
                    key = self.key_of[id(device.bus)]
                    added[key] = added.get(key, 0j) + sign * float(device.P)
        return added

    def remember_home(self) -> None:
        """Note which loads and units are at a kept bus before anything moves."""
        kept = set(self.kept)
        self._units = {id(unit) for unit in self.keys.generators.values()}
        self._at_home = {
            key
            for key, device in [*self.keys.loads.items(), *self.keys.generators.items()]
            if self.key_of[id(device.bus)] in kept
        }
        self._drawn_at_home = {
            id(load) for load in self.keys.drawn if self.key_of[id(load.bus)] in kept
        }

    def _correct(self, into: dict[str, complex]) -> None:
        """Make the added loads those the flows ask for.

        VeraGrid's least squares cannot see the reference bus, where it leaves a load as large
        as the generation there, and does not count the shift of a phase-shifting transformer.
        """
        import VeraGridEngine.Devices as dev

        wanted = {key: complex(power.real) for key, power in into.items()}
        for row in self.moved:
            wanted[row["bus"]] = wanted.get(row["bus"], 0j) + float(
                self.keys.generators[row["key"]].P
            )
        for key in self.kept:
            missing = wanted.get(key, 0j).real - self.loads.get(key, 0j).real
            if missing:
                self.grid.add_load(
                    bus=self.keys.buses[key], api_obj=dev.Load(name=f"correction {key}", P=missing)
                )
        self.loads = wanted

    def _dc_flows(self) -> dict[str, float]:
        import VeraGridEngine as vg

        result = vg.power_flow(self.grid, vg.PowerFlowOptions(solver_type=vg.SolverType.Linear))
        return self._by_branch(np.real(np.asarray(result.Sf)))

    def _shared_flows(self) -> dict[str, float]:
        """The DC flows when every bus that holds a voltage takes a part of the imbalance."""
        from VeraGridEngine.Compilers.circuit_to_data import compile_numerical_circuit_at
        from VeraGridEngine.Simulations.LinearFactors.linear_analysis import LinearAnalysis

        circuit = compile_numerical_circuit_at(self.grid, scn_idx=0, t_idx=None)
        factors = LinearAnalysis(circuit, distributed_slack=True)
        return self._by_branch(factors.get_flows(self.grid.get_Pbus(apply_active=True)))

    def _by_branch(self, values: Any) -> dict[str, float]:
        names = {id(branch): key for key, branch in self.keys.branches.items()}
        return {
            names[id(branch)]: float(values[i])
            for i, branch in enumerate(self.grid.get_branches())
            if id(branch) in names
        }

    def answer(self, after: dict[str, float] | None) -> Answer:
        """The equivalent; ``after`` its voltages, None for a DC method, which has none."""
        dc = after is None
        return Answer(
            method=_METHODS[self.method],
            summary={"buses_before": len(self.keys.buses), "buses_after": len(self.kept)},
            tables={
                "branches": self.branches,
                "buses": [
                    {
                        "key": key,
                        "p_mw": self.loads.get(key, 0j).real,
                        "q_mvar": None if dc else self.loads.get(key, 0j).imag,
                        "v_pu": None if after is None else after[key],
                        "v_before_pu": None if dc else self.before["bus_voltages"][key],
                    }
                    for key in self.kept
                ],
                "generators": self.moved,
            },
            notes=self.notes,
        )

    def failed(self, status: str) -> Answer:
        return Answer(
            method=_METHODS[self.method], converged=False, status=status, notes=self.notes
        )


def _alternating(work: _Reduction) -> Answer:
    """The Ward and Di-Shi equivalents, at the solved AC power flow."""
    solved = run_pflow(work.grid, work.keys, work.document, tolerance=_TOLERANCE_PU)
    if not solved["converged"]:
        return work.failed(f"the power flow of the case has no solution: {solved['message']}")
    work.take_solution(solved)
    try:
        work.ward()
    except (RuntimeError, np.linalg.LinAlgError) as exc:
        return work.failed(f"the part to take away cannot be eliminated: {reason_of(exc)}")
    after = work.solved_voltages()
    if after is None:
        return work.failed("the power flow of the equivalent has no solution")
    off = max(abs(after[key] - solved["bus_voltages"][key]) for key in work.kept)
    if off > _SAME_VOLTAGE_PU:
        return work.failed(
            f"the equivalent does not give back the voltages of the case: one is {off:.3g} pu off"
        )
    work.notes.append(
        "The added loads hold what the branches leave of the part taken away at this operating "
        "point, and do not follow the voltage."
    )
    return work.answer(after)


def _linear(work: _Reduction, *, share_slack: bool) -> Answer:
    """The PTDF reductions, held to the DC flows of the case."""
    work.take_solution(run_dcpf(work.grid, work.keys, work.document))
    work.remember_home()
    try:
        off = work.ptdf(share_slack=share_slack)
    except np.linalg.LinAlgError as exc:
        return work.failed(f"VeraGrid's PTDF reduction found no injections: {reason_of(exc)}")
    if not off <= _SAME_FLOW_MW:
        return work.failed(
            f"the kept branches do not have the flows of the case: one is {off:.3g} MW off. "
            "The kept buses may fall apart without the rest, as this method adds no branch."
        )
    work.notes.append(
        "The method keeps the DC flows of the branches between kept buses. It adds no branch and "
        "has no reactive power and no voltage."
    )
    return work.answer(None)


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Replace every bus outside ``keep`` by the method asked for."""
    method, share_slack = options["reduction"], bool(options["share_slack"])
    if share_slack and method != "ptdf_projected":
        raise ElementValidationError(
            "share_slack is for the projected PTDF reduction; the others start from a solved "
            "power flow, where the reference bus meets the imbalance"
        )
    work = _Reduction(state, options)
    if method in ("ptdf", "ptdf_projected"):
        return _linear(work, share_slack=share_slack)
    return _alternating(work)


__all__ = ["run"]
