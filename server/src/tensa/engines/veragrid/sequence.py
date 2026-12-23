"""The negative and zero sequence of a VeraGrid grid, from the ratios a study asks for.

VeraGrid holds them on every device and reads none of them from a PSS/E file, so what is
not set here stays at the constants VeraGrid gives a new device.
"""

from __future__ import annotations

from typing import Any

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import CaseDocument
from tensa.engines.veragrid.keymap import KeyMap


def set_branches(document: CaseDocument, keys: KeyMap, options: dict[str, Any]) -> None:
    """The three sequences of lines and transformers, and the transformers' connection."""
    from VeraGridEngine.enumerations import WindingType

    star, delta, open_star = (
        WindingType.GroundedStar, WindingType.Delta, WindingType.FloatingStar,
    )
    connection = {
        "YNyn": (star, star),
        "Dyn": (delta, star),
        "YNd": (star, delta),
        "Yy": (open_star, open_star),
    }[str(options["transformer_connection"])]
    lines = {line.key for line in document.lines}
    for key, branch in keys.branches.items():
        branch.R2, branch.X2, branch.B2 = float(branch.R), float(branch.X), float(branch.B)
        # A line between two nominal voltages is a transformer in VeraGrid and stays a line.
        if key in lines:
            branch.R0 = float(branch.R) * options["line_r0_r1"]
            branch.X0 = float(branch.X) * options["line_x0_x1"]
            branch.B0 = float(branch.B) * options["line_b0_b1"]
        else:
            branch.R0 = float(branch.R) * options["transformer_x0_x1"]
            branch.X0 = float(branch.X) * options["transformer_x0_x1"]
            branch.B0 = 0.0
        if hasattr(branch, "conn_f"):
            branch.conn_f, branch.conn_t = (star, star) if key in lines else connection


def set_machines(
    document: CaseDocument, keys: KeyMap, options: dict[str, Any], base_mva: float, what: str
) -> None:
    """The three sequences of the machines, on the system base.

    ``what`` names the study, for the refusal of a unit in service without a reactance.
    """
    records = {record.key: record for record in document.generators}
    for key, unit in keys.generators.items():
        record = records[key]
        if not unit.active:
            continue
        if not record.x_subtransient_pu or not record.mbase_mva:
            raise ElementValidationError(
                f"generator {key} has no subtransient reactance or no rating, which {what} needs"
            )
        # The case has them on the machine's base, VeraGrid on the system's.
        scale = base_mva / float(record.mbase_mva)
        unit.R1 = unit.R2 = unit.R0 = float(record.r_source_pu or 0.0) * scale
        unit.X1 = float(record.x_subtransient_pu) * scale
        unit.X2 = unit.X1 * options["machine_x2_x1"]
        unit.X0 = unit.X1 * options["machine_x0_x1"]
        for name in ("X2", "X0"):
            if getattr(unit, name) == 0.0 and unit.R1 == 0.0:
                raise ElementValidationError(
                    f"machine_{name.lower()}_x1 must be above 0: {key} has no resistance, so it "
                    "would have no impedance at all in that sequence"
                )


def add_companion(grid: Any, bus: Any) -> None:
    """Give a bus a second one, on the end of a branch that nothing leaves.

    VeraGrid answers no current at all for an island of one bus. The companion changes neither
    the voltage nor an impedance.
    """
    import VeraGridEngine as vg

    other = grid.add_bus(vg.Bus(name=f"{bus.name} companion", Vnom=float(bus.Vnom)))
    grid.add_line(
        vg.Line(bus_from=bus, bus_to=other, name=other.name, r=0.0, x=1.0, b=0.0,
                r0=0.0, x0=1.0, b0=0.0, r2=0.0, x2=1.0, b2=0.0, rate=0.0)
    )


__all__ = ["add_companion", "set_branches", "set_machines"]
