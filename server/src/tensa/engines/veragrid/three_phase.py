"""VeraGrid's power flow of the three phases, for one case and for a series of them.

VeraGrid solves the network in phases. Its transformer is three single-phase units, so the
zero sequence sees the leakage of the positive one, and it has no transformer with two
stars that are both unearthed. A second, delta-delta transformer beside the first supplies
what is missing: it carries the positive and the negative sequence and no zero sequence.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from typing import Any, cast

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import CaseDocument
from tensa.engines.veragrid.grid import _logger_sentences
from tensa.engines.veragrid.keymap import KeyMap
from tensa.engines.veragrid.sequence import set_branches, set_machines
from tensa.engines.veragrid.static import _positions

NOTES = (
    "A machine has its source resistance in all three sequences, and a shunt is from each phase to "
    "earth.",
    "Every machine keeps its total power and is a path for the negative and the zero sequence; "
    "the reference holds the positive-sequence voltage.",
)

# How closely a step is solved, per unit of the system base.
_TOLERANCE = 1.0e-9

# The leakage of a transformer that carries no more than its charging.
_OPEN_PU = 1.0e12


def phase_shares(rows: Any, keys: KeyMap) -> dict[str, tuple[float, float, float]]:
    """The parts of each listed load on the three phases, checked."""
    shares: dict[str, tuple[float, float, float]] = {}
    for row in rows:
        key = str(row["key"])
        if key not in keys.loads:
            raise ElementValidationError(f"unknown load key {key!r} in load_shares")
        if key in shares:
            raise ElementValidationError(f"load_shares lists load {key!r} more than once")
        try:
            part = (float(row["a"]), float(row["b"]), float(row["c"]))
        except (KeyError, TypeError, ValueError):
            raise ElementValidationError(
                f"load_shares for {key!r} must give a number for each of a, b and c"
            ) from None
        if not abs(sum(part) - 1.0) <= 1.0e-6:
            raise ElementValidationError(
                f"load_shares for {key!r} sum to {sum(part):.12g}, not 1 within 1e-6"
            )
        shares[key] = part
    return shares


def set_loads(keys: KeyMap, shares: dict[str, tuple[float, float, float]]) -> None:
    """Put the parts of the listed loads on the phases; VeraGrid splits the others evenly.

    A load keeps its make-up: each part has the same constant power, current and impedance.
    """
    for key, part in shares.items():
        load = keys.loads[key]
        for phase, letter, share in zip("123", "abc", part, strict=True):
            for name in ("P", "Q"):
                setattr(load, f"{name}{letter}", float(getattr(load, name)) * share)
            for name in ("Ir", "Ii", "G", "B"):
                setattr(load, f"{name}{phase}", float(getattr(load, name)) * share)


def _companion(grid: Any, branch: Any) -> Any:
    """Leave the zero sequence of ``branch`` to it, and add what it then lacks of the others."""
    import VeraGridEngine as vg
    from VeraGridEngine.enumerations import WindingType

    positive = 1.0 / complex(float(branch.R), float(branch.X))
    zero = 1.0 / complex(float(branch.R0), float(branch.X0))
    # With the same leakage in both, only the charging is left for the second one.
    rest = 1.0 / (positive - zero) if positive != zero else complex(0.0, _OPEN_PU)
    other = vg.Transformer2W(
        bus_from=branch.bus_from,
        bus_to=branch.bus_to,
        name=f"{branch.name} positive sequence",
        HV=float(branch.HV),
        LV=float(branch.LV),
        r=rest.real,
        x=rest.imag,
        g=0.0,
        b=float(branch.B) - float(branch.B0),
        rate=0.0,
        tap_module=float(branch.tap_module),
        tap_phase=float(branch.tap_phase),
        active=bool(branch.active),
        conn_f=WindingType.Delta,
        conn_t=WindingType.Delta,
    )
    grid.add_transformer2w(other)
    other.delete_virtual_taps()
    other.tap_module = float(branch.tap_module)
    branch.R, branch.X, branch.B = float(branch.R0), float(branch.X0), float(branch.B0)
    return other


@cache
def _turning(kind: Any) -> Any:
    """The transformer class ``kind`` with the angle of its tap turned as its clock is.

    VeraGrid turns the negative sequence back by the clock of a vector group and leaves the zero
    sequence as it is, and turns all three phases the one way with a tap's angle, which is right
    for the positive sequence alone. Only the matrices of the phases change: the balanced power
    flow reads the angle itself.
    """

    from VeraGridEngine.Utils.NumericalMethods.common import fortescue_012_to_abc

    class Turning(kind):  # type: ignore[misc]
        __slots__ = ()

        def transformer_admittance(self, *args: Any, **how: Any) -> Any:
            y_ff, y_ft, y_tf, y_tt = super().transformer_admittance(*args, **how)
            turn = np.exp(1j * float(self.tap_phase))
            phases = fortescue_012_to_abc(1.0, turn, turn.conjugate()).real
            y_ft[-3:, -3:] = y_ft[-3:, -3:] @ phases / turn
            y_tf[-3:, -3:] = phases.T @ y_tf[-3:, -3:] * turn
            return y_ff, y_ft, y_tf, y_tt

    return Turning


def prepare(
    grid: Any, keys: KeyMap, document: CaseDocument, options: dict[str, Any]
) -> dict[str, Any]:
    """Give the grid its sequence data; the answer has each branch's second transformer."""
    from VeraGridEngine.enumerations import WindingType

    set_branches(document, keys, options)
    set_machines(document, keys, options, float(grid.Sbase))
    companions: dict[str, Any] = {}
    for key, branch in keys.branches.items():
        if not hasattr(branch, "conn_f"):
            continue
        if WindingType.FloatingStar in (branch.conn_f, branch.conn_t):
            # Two unearthed stars and two deltas are one thing to the three sequences.
            branch.conn_f = branch.conn_t = WindingType.Delta
            continue
        if (branch.R, branch.X, branch.B) == (branch.R0, branch.X0, branch.B0):
            continue
        if branch.R0 == 0.0 and branch.X0 == 0.0:
            raise ElementValidationError(
                f"branch {key} has no zero-sequence impedance with these ratios; "
                "transformer_x0_x1 must be above 0"
            )
        companions[key] = _companion(grid, branch)
    for branch in (*keys.branches.values(), *companions.values()):
        if hasattr(branch, "transformer_admittance") and float(branch.tap_phase):
            branch.__class__ = _turning(cast(Any, type(branch)))
    return companions


@dataclass(frozen=True)
class Phases:
    """One solved step, by the keys of the case; None where the case has no voltage."""

    buses: dict[str, tuple[complex, complex, complex] | None]
    branches: dict[str, tuple[complex, complex, complex]]
    loss_mw: float

    def unbalance_pct(self) -> dict[str, float | None]:
        """The negative over the positive sequence voltage at every bus, in percent."""
        turn = np.exp(2j * np.pi / 3.0)
        found: dict[str, float | None] = {}
        for key, voltages in self.buses.items():
            if voltages is None:
                found[key] = None
                continue
            a, b, c = voltages
            positive = abs(a + turn * b + turn**2 * c)
            found[key] = 100.0 * abs(a + turn**2 * b + turn * c) / positive
        return found


def solve(grid: Any, keys: KeyMap, companions: dict[str, Any]) -> Phases | str:
    """Solve the grid as it stands: the phases, or why there is no solution."""
    import VeraGridEngine as vg
    from VeraGridEngine.basic_structures import Logger
    from VeraGridEngine.Simulations.PowerFlow3ph.power_flow_worker_3ph import multi_island_pf_3ph

    logger = Logger()
    try:
        result = multi_island_pf_3ph(
            multi_circuit=grid, options=vg.PowerFlowOptions(tolerance=_TOLERANCE), logger=logger
        )
    except MemoryError:
        raise ElementValidationError(
            "VeraGrid's power flow of the phases keeps a full matrix of the network, and this "
            f"computer has no room for one of {4 * len(grid.buses)} rows"
        ) from None
    errors = _logger_sentences(logger, "error")
    if not result.convergence_reports or not bool(result.converged) or errors:
        said = [text for text in errors if "Did not converge" not in text]
        return "; ".join(["the power flow of the phases did not converge", *said[:3]])

    volts = np.column_stack([result.voltage_A, result.voltage_B, result.voltage_C])
    out = np.column_stack([result.Sf_A, result.Sf_B, result.Sf_C])
    back = np.column_stack([result.St_A, result.St_B, result.St_C])
    branches = grid.get_branches()
    place = {id(branch): i for i, branch in enumerate(branches)}
    buses: dict[str, tuple[complex, complex, complex] | None] = {}
    for i, key in enumerate(_positions(grid.buses, keys.buses)):
        a, b, c = (complex(value) for value in volts[i])
        alive = bool(grid.buses[i].active) and abs(a) + abs(b) + abs(c) > 0.0
        buses[key] = (a, b, c) if alive else None
    flows: dict[str, tuple[complex, complex, complex]] = {}
    for key, branch in keys.branches.items():
        flow = out[place[id(branch)]]
        if key in companions:
            flow = flow + out[place[id(companions[key])]]
        flows[key] = (complex(flow[0]), complex(flow[1]), complex(flow[2]))
    return Phases(buses, flows, float(np.sum(out + back).real))


__all__ = ["NOTES", "Phases", "phase_shares", "prepare", "set_loads", "solve"]
