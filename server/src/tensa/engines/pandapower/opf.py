"""The optimal power flow of pandapower on a case: its data, its limits, one solve.

What pandapower's own functions would answer otherwise:

- ``runopp`` holds the current of a branch, at 1 pu voltage, to its rating. The rating is in
  MVA, and so is the loading this program reports, so the apparent power is limited here. That
  way of pandapower 3.5 stops at an attribute scipy no longer has, and on a case with no rated
  branch; ``_power_limits`` mends both. What a branch has to earth and pandapower's branch has no
  place for stands beside it as shunts, and is part of the power that is limited all the same.
- It has no curve that mixes a quadratic unit with a piecewise one, and leaves the cost at the
  first point of a piecewise curve out. The first is refused, and the cost is worked out from
  the curves of the case at the dispatch.
- Its solver sets out from multipliers of 1. Where a pu of power costs thousands of times that,
  it can take ever shorter steps and stop, though the case has a dispatch. The same problem is
  then given to it with every cost divided by one number, which moves no dispatch, and the
  prices are multiplied back (``_scaled_costs``).
"""

from __future__ import annotations

import copy
import math
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.costs import convex_polynomial, convex_segments, dispatch_cost
from tensa.engines.keys import named
from tensa.engines.pandapower.network import BuiltNetwork, branch_places, follow_the_case
from tensa.engines.voltage_limits import opf_voltage_limits


def _check(built: BuiltNetwork) -> None:
    missing, crossed, curved, piecewise = [], [], [], []
    for unit in built.document.generators:
        if not unit.in_service:
            continue
        op = unit.op
        if op is None or op.cost is None or op.p_min_mw is None or op.p_max_mw is None:
            missing.append(unit.key)
            continue
        low, high = unit.q_min_mvar, unit.q_max_mvar
        if low is not None and high is not None and low > high:
            crossed.append(unit.key)
        if op.cost.kind == "piecewise":
            convex_segments(unit)
            piecewise.append(unit.key)
        elif convex_polynomial(unit)[0] != 0.0:
            curved.append(unit.key)
    if missing:
        raise ElementValidationError(
            "an OPF needs active-power limits and a cost on every generator in service; "
            "missing on " + named(missing)
        )
    if crossed:
        raise ElementValidationError(
            f"the lower reactive limit of these generators is above the upper one: {named(crossed)}"
        )
    if curved and piecewise:
        raise ElementValidationError(
            "pandapower's OPF does not take piecewise linear costs together with quadratic ones; "
            f"piecewise: {named(piecewise)}; quadratic: {named(curved)}"
        )
    if not any(row.table == "ext_grid" and row.in_service for row in built.generators):
        raise ElementValidationError(
            "an OPF needs a reference bus with a generator in service; the case has none"
        )


def _put_costs(built: BuiltNetwork) -> None:
    import pandapower as pp

    units = {unit.key: unit for unit in built.document.generators if unit.in_service}
    rows = [row for row in built.generators if row.key in units]
    kinds = {row.key: op.cost.kind for row in rows if (op := units[row.key].op) and op.cost}
    linear = "piecewise" in kinds.values()
    for row in rows:
        unit = units[row.key]
        if kinds[row.key] == "piecewise":
            points = [list(segment) for segment in convex_segments(unit)]
            pp.create_pwl_cost(built.net, row.index, row.table, points)
            continue
        c2, c1, c0 = convex_polynomial(unit)
        if linear:
            # pandapower makes the line itself otherwise, between the unit's limits, and
            # divides by zero where they are the same.
            pp.create_pwl_cost(built.net, row.index, row.table, [[0.0, 1.0, c1]])
        else:
            pp.create_poly_cost(
                built.net,
                row.index,
                row.table,
                cp2_eur_per_mw2=c2,
                cp1_eur_per_mw=c1,
                cp0_eur=c0,
            )


#: The marginal cost in $/h of a pu of the dearest unit, once the costs are scaled.
_SCALED_TO = 100.0
#: What the products of multipliers and slacks may come to then: a part of the cost as small as
#: the solver's own 1e-6 is of costs that are not scaled.
_SCALED_TOLERANCE = 1e-8


def _dearest(net: Any) -> float:
    """The largest marginal cost in $/MWh any unit has within its limits."""
    found = [0.0]
    for row in net.poly_cost.itertuples():
        for end in ("min_p_mw", "max_p_mw"):
            p = float(net[row.et].at[row.element, end])
            found.append(abs(row.cp1_eur_per_mw + (2 * row.cp2_eur_per_mw2 * p if math.isfinite(p) else 0.0)))
    found += [abs(slope) for points in net.pwl_cost.points for _low, _high, slope in points]
    return max(found)


@contextmanager
def _scaled_costs(net: Any, by: float) -> Iterator[None]:
    """Every cost of ``net`` times ``by`` for one solve, and its prices as of the costs given."""
    poly, piecewise = net.poly_cost.copy(), net.pwl_cost.copy()
    columns = [name for name in net.poly_cost if name.startswith("cp") or name.startswith("cq")]
    net.poly_cost[columns] *= by
    if len(piecewise):
        net.pwl_cost["points"] = [
            [[low, high, slope * by] for low, high, slope in points] for points in piecewise.points
        ]
    try:
        yield
        for name in ("lam_p", "lam_q"):
            if name in net.res_bus:
                net.res_bus[name] /= by
    finally:
        net["poly_cost"], net["pwl_cost"] = poly, piecewise


class _ToEarth:
    """What the shunts that belong to branches add to the matrices of the flows at their ends."""

    def __init__(self, built: BuiltNetwork) -> None:
        self.built = built
        self.found: tuple[Any, Any] | None = None

    def _matrices(self, columns: int) -> tuple[Any, Any]:
        from pandapower.pypower.idx_brch import F_BUS, T_BUS
        from scipy.sparse import csr_matrix  # type: ignore[import-untyped]

        net = self.built.net
        arrays = net["_ppc_opf"]
        places = branch_places(self.built, net, arrays)
        rows = [row for row in self.built.branches if row.shunts and row.key in places]
        at = [places[row.key] for row in rows]
        branch = np.real(arrays["branch"])
        return tuple(
            csr_matrix(
                (
                    [complex(row.loss_mw[side], row.charging_mvar[side]) / arrays["baseMVA"] for row in rows],
                    (at, branch[at, end].astype(int)),
                ),
                shape=(len(branch), columns),
                dtype=complex,
            )
            for side, end in enumerate((F_BUS, T_BUS))
        )

    def add(self, y_from: Any, y_to: Any, limited: Any) -> tuple[Any, Any]:
        if self.found is None:
            self.found = self._matrices(y_from.shape[1])
        first, second = self.found
        return y_from + first[limited, :], y_to + second[limited, :]


@contextmanager
def _power_limits(built: BuiltNetwork) -> Iterator[None]:
    """Mend pandapower's limit on the apparent power of a branch, for one solve.

    The branch matrix of the second derivatives gets its ``H``. With no branch to limit, the
    second derivatives come from the way that limits the current, which takes an empty list
    of branches; there is no limit then for the two ways to differ in. The constraint and its
    derivatives have what belongs to a branch and stands beside it.
    """
    from pandapower.pypower import d2ASbr_dV2 as module
    from pandapower.pypower import pipsopf_solver as solver
    from scipy.sparse import csr_matrix

    class WithHermitian(csr_matrix):  # type: ignore[misc]
        @property
        def H(self) -> Any:  # noqa: N802 - scipy's own name for it
            return self.conj().T

    own = module.d2Sbr_dV2
    module.d2Sbr_dV2 = lambda ends, matrix, voltage, weight: own(
        ends, WithHermitian(matrix), voltage, weight
    )
    second_derivatives, constraints = solver.opf_hessfcn, solver.opf_consfcn
    to_earth = _ToEarth(built)

    def for_the_limited(
        x: Any, duals: Any, model: Any, y: Any, y_from: Any, y_to: Any, options: Any, limited: Any, scale: Any
    ) -> Any:
        if len(limited) == 0:
            options = {**options, "OPF_FLOW_LIM": 2}
        else:
            y_from, y_to = to_earth.add(y_from, y_to, limited)
        return second_derivatives(x, duals, model, y, y_from, y_to, options, limited, scale)

    def with_what_is_beside(
        x: Any, model: Any, y: Any, y_from: Any, y_to: Any, options: Any, limited: Any, *rest: Any
    ) -> Any:
        if len(limited):
            y_from, y_to = to_earth.add(y_from, y_to, limited)
        return constraints(x, model, y, y_from, y_to, options, limited, *rest)

    solver.opf_hessfcn, solver.opf_consfcn = for_the_limited, with_what_is_beside
    try:
        yield
    finally:
        module.d2Sbr_dV2 = own
        solver.opf_hessfcn, solver.opf_consfcn = second_derivatives, constraints


class OptimalPowerFlow:
    """A case ready to be dispatched, at its own loads or at a multiple of them.

    The network is a copy, so the one the session holds keeps its state.
    """

    def __init__(
        self,
        built: BuiltNetwork,
        network_model: str,
        *,
        v_min_pu: float | None = None,
        v_max_pu: float | None = None,
    ) -> None:
        if network_model not in ("dc", "ac"):
            raise ElementValidationError(
                f"network_model must be 'dc' or 'ac', got {network_model!r}"
            )
        _check(built)
        self.dc = network_model == "dc"
        self.built = replace(built, net=copy.deepcopy(built.net))
        follow_the_case(self.built, self.built.net, dc=self.dc, constant_power=True)
        self.notes: list[str] = []
        net = self.built.net
        if not self.dc:
            limits, self.notes = opf_voltage_limits(built.document, v_min_pu, v_max_pu)
            numbers = list(limits)
            net.bus.loc[numbers, "min_vm_pu"] = [limits[bus][0] for bus in numbers]
            net.bus.loc[numbers, "max_vm_pu"] = [limits[bus][1] for bus in numbers]
        _put_costs(self.built)
        for table in ("ext_grid", "gen", "sgen"):
            for column in ("min_p_mw", "max_p_mw", "min_q_mvar", "max_q_mvar"):
                if column not in net[table]:
                    net[table][column] = math.nan  # which it takes for no limit
        if any(load.zip and any(load.zip.p[:2] + load.zip.q[:2]) for load in built.document.loads):
            self.notes.append(
                "pandapower's OPF takes every load as constant power, also those that follow "
                "the voltage."
            )

    def solve(self, factor: float = 1.0) -> str | None:
        """Dispatch the units with every load times ``factor``; why not, when it cannot."""
        net = self.built.net
        net.load["scaling"] = factor
        why = self._run()
        dearest = _dearest(net) * float(net.sn_mva)
        if why is not None and dearest > 0.0:
            with _scaled_costs(net, _SCALED_TO / dearest):
                why = self._run(PDIPM_COMPTOL=_SCALED_TOLERANCE)
        return why

    def _run(self, **settings: float) -> str | None:
        import pandapower as pp
        from pandapower.optimal_powerflow import OPFNotConverged

        net = self.built.net
        try:
            if self.dc:
                pp.rundcopp(net, numba=False, **settings)
            else:
                with _power_limits(self.built):
                    pp.runopp(
                        net, calculate_voltage_angles=True, numba=False, OPF_FLOW_LIM=0, **settings
                    )
        except (OPFNotConverged, np.linalg.LinAlgError, RuntimeError) as exc:
            return str(exc)
        return None

    def outputs(self) -> dict[str, float]:
        """The active power in MW of every unit the last solution runs: not that of one on a
        bus without a reference."""
        net = self.built.net
        angle = net.res_bus["va_degree"].to_dict()
        found: dict[str, float] = {}
        for table in ("ext_grid", "gen", "sgen"):
            power = net[f"res_{table}"]["p_mw"].to_dict()
            for row in self.built.generators:
                if row.table == table and row.in_service and math.isfinite(angle[row.bus]):
                    found[row.key] = float(power[row.index])
        return found

    def unsupplied(self) -> list[str]:
        """The buses in service that the last solution leaves without a reference."""
        angle = self.built.net.res_bus["va_degree"].to_dict()
        return [
            bus.key
            for number, bus in self.built.buses.items()
            if bus.in_service and bus.type != "isolated" and not math.isfinite(angle[number])
        ]

    def cost(self, outputs: dict[str, float]) -> float:
        """What a dispatch costs, in $/h."""
        return dispatch_cost(self.built.document, outputs)


__all__ = ["OptimalPowerFlow"]
