"""Contingency analysis at every step of a load profile, on one network changed in place."""

from __future__ import annotations

import copy
from typing import Any

import numpy as np

from tensa.engines.outage_series import DcNetwork, study_outages
from tensa.engines.pandapower.convert import branch_loadings
from tensa.engines.pandapower.network import (
    BranchRow,
    BuiltNetwork,
    GeneratorRow,
    follow_the_case,
    leaves_with,
)
from tensa.engines.routines import Answer


class _Network:
    """The case's net with its loads scaled and one element out at a time."""

    def __init__(self, built: BuiltNetwork, *, follows: bool) -> None:
        self.built = built
        self.net = copy.deepcopy(built.net)
        self.branch_keys = [row.key for row in built.branches]
        self.rates = [row.rate_a_mva for row in built.branches]
        self._rows: dict[str, BranchRow | GeneratorRow] = {row.key: row for row in built.branches}
        self._rows.update({row.key: row for row in built.generators})
        self._loads = self.net.load[["p_mw", "q_mvar"]].to_numpy(dtype=float)
        self._following: dict[str, Any] = {}
        for table in ("gen", "sgen"):
            rows = [
                row
                for row in built.generators
                if row.table == table
                and follows
                and row.in_service
                and not row.balances
                and row.p_mw > 0.0
            ]
            if rows:
                self._following[table] = ([r.index for r in rows], np.array([r.p_mw for r in rows]))

    def is_on(self, key: str) -> bool:
        return leaves_with(self.built, self._rows[key])

    def scale(self, factor: float) -> None:
        self.net.load[["p_mw", "q_mvar"]] = self._loads * factor
        for table, (index, schedule) in self._following.items():
            self.net[table].loc[index, "p_mw"] = schedule * factor

    def _solve(self, out: str | None, *, dc: bool) -> dict[str, float] | None:
        """The loadings the single-point study reads, from the power flow it runs."""
        import pandapower as pp

        row = self._rows[out] if out else None
        if row is not None:
            self.net[row.table].at[row.index, "in_service"] = False
        follow_the_case(self.built, self.net, dc=dc)
        try:
            if dc:
                pp.rundcpp(self.net, trafo_model="pi", numba=False)
            else:
                pp.runpp(
                    self.net,
                    algorithm="nr",
                    init="flat",
                    calculate_voltage_angles=True,
                    trafo_model="pi",
                    tolerance_mva=1.0e-8,
                    numba=False,
                )
            return branch_loadings(self.net, self.built, dc=dc)
        except Exception:  # noqa: BLE001 - every solver failure is this outage's answer
            return None
        finally:
            if row is not None:
                self.net[row.table].at[row.index, "in_service"] = row.in_service

    def loadings(self, out: str | None) -> Any | None:
        found = self._solve(out, dc=False)
        if found is None:
            return None
        return np.array([found.get(key, np.nan) for key in self.branch_keys])

    def flows(self, out: str | None) -> Any | None:
        if self._solve(out, dc=True) is None:
            return None
        answer = np.full(len(self.branch_keys), np.nan)
        angle = self.net.res_bus["va_degree"]
        for table, column in (("line", "p_from_mw"), ("trafo", "p_hv_mw")):
            place = [i for i, row in enumerate(self.built.branches) if row.table == table]
            rows = [self.built.branches[i] for i in place]
            index = [row.index for row in rows]
            power = self.net[f"res_{table}"][column].reindex(index).to_numpy(dtype=float)
            on = np.array([row.in_service and row.key != out for row in rows], dtype=bool)
            fed = np.isfinite(angle.reindex([row.from_bus for row in rows]).to_numpy(dtype=float))
            answer[place] = np.where(on & fed, power, np.nan)
        return answer

    def is_linear(self, out: str | None) -> bool:
        return True

    def dc_network(self) -> DcNetwork | None:
        """Read off the arrays pandapower made of the net for its last DC power flow."""
        from pandapower.pypower.idx_brch import BR_STATUS, F_BUS, T_BUS
        from pandapower.pypower.idx_bus import BUS_TYPE, REF
        from pandapower.pypower.makeBdc import calc_b_from_branch

        case, lookups = self.net._ppc, self.net._pd2ppc_lookups  # noqa: SLF001 - its only record
        place = [
            int(lookups["branch"][row.table][0]) + self.net[row.table].index.get_loc(row.index)
            for row in self.built.branches
        ]
        branch = np.real(case["branch"])[place]
        try:
            susceptance = calc_b_from_branch(branch, len(branch))
        except (FloatingPointError, ZeroDivisionError):
            return None
        return DcNetwork(
            ends=branch[:, [F_BUS, T_BUS]].astype(int),
            susceptance=np.where(branch[:, BR_STATUS] > 0, susceptance, 0.0),
            held=case["bus"][:, BUS_TYPE] == REF,
        )


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Take each element out at every step of the profile."""
    built = state.require_built()
    dc = options["method"] == "dc"
    return study_outages(
        _Network(built, follows=bool(options["generation_follows"])),
        built.document,
        options,
        method=(
            "pandapower's DC power flow gives the flows of every step; an outage that leaves no "
            "bus without supply is answered from outage factors, any other from a power flow of "
            "its own."
            if dc
            else "pandapower runs a Newton power flow for every outage at every step."
        )
        + " The reference bus of each island meets the imbalance.",
        notes=[
            *built.notes,
            "Buses an outage leaves without a reference have no supply and are not counted.",
        ],
    )
