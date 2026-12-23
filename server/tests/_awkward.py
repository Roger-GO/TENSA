"""Systems with what a plain test case does not have, for whatever writes or translates one."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from tests._exchange import andes_case


def read_system(path: Path, *, setup: bool = False) -> Any:
    """What ANDES itself reads of a file."""
    import andes

    return andes.load(str(path), setup=setup, no_output=True, default_config=True)


def opened(
    folder: Path, case: str = "ieee14/ieee14.raw", change: Callable[[Any], None] | None = None
) -> Any:
    """A wrapper on a case of ANDES's, changed first and kept as the workbook ``case.xlsx``."""
    from andes.io import xlsx

    from tensa.core.wrapper import Wrapper

    system = read_system(andes_case(case))
    if change is not None:
        change(system)
    copy = folder / "case.xlsx"
    xlsx.write(system, str(copy), overwrite=True)
    wrapper = Wrapper(workspace=folder)
    wrapper.load_case(copy)
    return wrapper


def _some_off(system: Any) -> None:
    for model in (system.Line, system.PQ, system.PV, system.Shunt):
        model.u.v[0] = 0


def _own_bases(system: Any) -> None:
    """Impedances of few digits, ratings and rated voltages of their own, charging, a shift."""
    line = system.Line
    line.r.v[0], line.x.v[0], line.b.v[0] = 0.000123456, 0.00234567, 0.0456789
    line.Sn.v[1] = 250.0
    first, second = [i for i in range(line.n) if line.tap.v[i] != 1.0][:2]
    line.b.v[first], line.Sn.v[first] = 0.031, 40.0
    line.Vn1.v[first] = 1.05 * line.Vn1.v[first]
    line.phi.v[first] = 0.05
    line.Vn2.v[second] = 0.96 * line.Vn2.v[second]
    system.Shunt.Sn.v[0], system.Shunt.Vn.v[0] = 50.0, 1.1 * system.Shunt.Vn.v[0]


def _renumbered(name: Callable[[Any], Any]) -> Callable[[Any], None]:
    def change(system: Any) -> None:
        for model in system.models.values():
            for param in ("bus", "bus1", "bus2"):
                if param in model.__dict__ and model.n:
                    getattr(model, param).v = [name(idx) for idx in getattr(model, param).v]
        system.Bus.idx.v = [name(idx) for idx in system.Bus.idx.v]

    return change


#: By name, a case of ANDES's and what is changed in it.
AWKWARD: dict[str, tuple[str, Callable[[Any], None] | None]] = {
    "plain": ("ieee14/ieee14.raw", None),
    # Machines, and a load that depends on the voltage with parts of 90 % in all.
    "dynamic": ("ieee14/ieee14_zip.json", None),
    "some-off": ("ieee14/ieee14.raw", _some_off),
    "own-bases": ("ieee14/ieee14.raw", _own_bases),
    # Buses with names, and with numbers a PSS/E or MATPOWER file has no place for.
    "named": ("ieee14/ieee14.raw", _renumbered(lambda idx: f"N{idx}")),
    "from-zero": ("ieee14/ieee14.raw", _renumbered(lambda idx: int(idx) - 1)),
    "large": ("ieee14/ieee14.raw", _renumbered(lambda idx: 10_000_000 + int(idx))),
    "pjm5bus": ("5bus/pjm5bus.xlsx", None),
}
