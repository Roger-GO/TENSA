"""A plant control that watches no line runs in ANDES whatever its bus is called."""

from __future__ import annotations

from typing import Any

import pytest

from tensa.core.wrapper import Wrapper

_UNIT: list[tuple[str, dict[str, Any]]] = [
    ("PV", {"idx": "wind", "bus": 1, "p0": 0.1, "v0": 1.0, "Sn": 20.0, "Vn": 33.0}),
    ("REGCA1", {"idx": "conv", "bus": 1, "gen": "wind", "Sn": 20.0}),
    ("REECB1", {"idx": "ctrl", "reg": "conv", "PFFLAG": 0, "VFLAG": 1, "QFLAG": 0, "PQFLAG": 1}),
    (
        "REPCA1",
        {
            "idx": "plant",
            "ree": "ctrl",
            "VCFlag": 0,
            "RefFlag": 0,
            "Fflag": 0,
            "Rc": 0.0,
            "Xc": 0.0,
        },
    ),
]


def _modes(names: tuple[Any, Any]) -> list[complex]:
    wrapper = Wrapper()
    wrapper.create_blank()
    grid, quay = names
    for name in names:
        wrapper.add_element("Bus", {"idx": name, "name": f"bus {name}", "Vn": 33.0})
    wrapper.add_element("Slack", {"idx": "grid", "bus": grid, "Vn": 33.0, "Sn": 100.0, "v0": 1.0})
    wrapper.add_element(
        "Line",
        {"idx": "l", "bus1": grid, "bus2": quay, "r": 0.01, "x": 0.1, "Vn1": 33.0, "Vn2": 33.0},
    )
    wrapper.add_element(
        "GENCLS",
        {"idx": "m", "bus": grid, "gen": "grid", "Sn": 100.0, "Vn": 33.0, "M": 10.0, "xd1": 0.3},
    )
    for model, params in _UNIT:
        wrapper.add_element(model, {**params, **({"bus": quay} if "bus" in params else {})})
    return sorted(
        (complex(z.real, z.imag) for z in wrapper.run_eig().eigenvalues),
        key=lambda z: (z.real, z.imag),
    )


@pytest.mark.parametrize("names", [("1", "5"), ("Hill", "Quay")])
def test_the_modes_are_those_of_buses_with_numbers(names: tuple[str, str]) -> None:
    assert _modes(names) == pytest.approx(_modes((1, 5)), abs=1e-6)
