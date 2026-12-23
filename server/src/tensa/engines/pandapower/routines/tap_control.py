"""Transformer taps moved in whole steps until each holds a voltage, solved by pandapower.

pandapower's ``DiscreteTapControl`` holds only a bus the transformer is connected to, so
the steps are those of ``tensa.engines.tap_steps``.
"""

from __future__ import annotations

import copy
from typing import Any

from tensa.core.errors import ElementValidationError
from tensa.engines.pandapower.convert import _finite
from tensa.engines.pandapower.network import BuiltNetwork
from tensa.engines.routines import Answer
from tensa.engines.tap_steps import hold_voltages, read_controls

_METHOD = (
    "pandapower's Newton power flow, solved again after every whole step of the taps, which "
    "move together from the ratios of the case."
)


class _Taps:
    """The case's network with the ratios the taps are at."""

    def __init__(self, built: BuiltNetwork) -> None:
        self.net = copy.deepcopy(built.net)
        self._solved = False
        self._rows = {row.key: row.index for row in built.branches if row.table == "trafo"}
        self._bus = {record.key: number for number, record in built.buses.items()}
        self._rated_kv = self.net.trafo["vn_hv_kv"].astype(float).to_dict()
        # The charging of a transformer stands behind its ratio, as a shunt at the from bus
        # (the first of its two), so it goes with the ratio squared.
        self._charging: dict[str, tuple[int, float]] = {}
        for index, name, mvar in zip(
            self.net.shunt.index, self.net.shunt["name"], self.net.shunt["q_mvar"], strict=True
        ):
            self._charging.setdefault(str(name), (int(index), float(mvar)))

    def scale_ratio(self, key: str, factor: float) -> None:
        index = self._rows[key]
        self.net.trafo.at[index, "vn_hv_kv"] = self._rated_kv[index] * factor
        if f"{key} charging" in self._charging:
            shunt, mvar = self._charging[f"{key} charging"]
            self.net.shunt.at[shunt, "q_mvar"] = mvar / factor**2

    def solve_voltages(self) -> bool:
        import pandapower as pp
        from pandapower.powerflow import LoadflowNotConverged

        try:
            pp.runpp(
                self.net,
                algorithm="nr",
                # A step of a tap leaves the last solution close to the next.
                init="results" if self._solved else "auto",
                calculate_voltage_angles=True,
                trafo_model="pi",
                numba=False,
            )
        except LoadflowNotConverged:
            self._solved = False
            return False
        self._solved = True
        return True

    def voltage(self, bus: str) -> float | None:
        return _finite(self.net.res_bus.at[self._bus[bus], "vm_pu"])

    def buses(self) -> list[dict[str, Any]]:
        found = self.net.res_bus[["vm_pu", "va_degree"]].to_dict("index")
        return [
            {
                "key": key,
                "v_pu": _finite(found[number]["vm_pu"]),
                "angle_deg": _finite(found[number]["va_degree"]),
            }
            for key, number in self._bus.items()
        ]


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Move the taps of the given transformers until each holds its voltage."""
    built = state.require_built()
    if not any(row.table == "ext_grid" and row.in_service for row in built.generators):
        raise ElementValidationError(
            "pandapower's power flow needs a unit in service at a reference bus"
        )
    controls = read_controls(options["controls"], built.document)
    taps = _Taps(built)
    answer = hold_voltages(taps, controls, _METHOD)
    answer.notes = list(built.notes)
    if answer.converged:
        answer.tables["buses"] = taps.buses()
    return answer
