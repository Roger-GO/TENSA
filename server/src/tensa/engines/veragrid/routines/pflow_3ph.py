"""The power flow of each phase, for loads that are not the same on all three."""

from __future__ import annotations

from typing import Any

from tensa.engines.routines import Answer
from tensa.engines.veragrid.three_phase import NOTES, phase_shares, prepare, set_loads, solve
from tensa.engines.zero_sequence import open_sequences

_METHOD = (
    "VeraGrid's Newton power flow of the network in phases, with every load from phase to "
    "earth and the machines behind their negative and zero-sequence impedances."
)


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Solve the case with the listed loads split over the phases as asked."""
    _exchange, document, _grid, held_keys = state.require()
    shares = phase_shares(options["load_shares"], held_keys)
    grid, keys = state.fresh_grid()
    set_loads(keys, shares)
    companions = prepare(grid, keys, document, options)
    notes = [*state.notes, *NOTES, *open_sequences(document)]
    phases = solve(grid, keys, companions)
    if isinstance(phases, str):
        return Answer(_METHOD, converged=False, status=phases, notes=notes)

    unbalance = phases.unbalance_pct()
    buses: list[dict[str, Any]] = []
    for key, voltages in phases.buses.items():
        row: dict[str, Any] = {"key": key, "unbalance_pct": unbalance[key]}
        for i, phase in enumerate("abc"):
            row[f"v{phase}_pu"] = None if voltages is None else abs(voltages[i])
        buses.append(row)
    branches: list[dict[str, Any]] = []
    for key, flow in phases.branches.items():
        row = {"key": key}
        for i, phase in enumerate("abc"):
            row[f"p{phase}_mw"], row[f"q{phase}_mvar"] = flow[i].real, flow[i].imag
        branches.append(row)
    return Answer(
        _METHOD,
        summary={
            "max_unbalance_pct": max(
                (value for value in unbalance.values() if value is not None), default=None
            ),
            "loss_mw": phases.loss_mw,
        },
        tables={"buses": buses, "branches": branches},
        notes=notes,
    )


__all__ = ["run"]
