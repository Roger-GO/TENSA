"""A line that is open when a run starts and is closed in it connects its two ends.

ANDES 2.0.0 leaves such a line without a series admittance (contract 18 in
``ANDES_VERSIONS.md``). The check needs nothing of ANDES's own: at a bus with no device, the
powers that enter its lines, worked out here from the lines' data and the voltages at the end
of the run, add up to nothing. The line that was closed must carry power among them.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import andes
import numpy as np
import pytest

from tensa.core.disturbance import ToggleSpec
from tensa.core.wrapper import Wrapper

# A line that ends on a bus with no device, and the network stays in one piece without it.
CASES = [("kundur/kundur_full.xlsx", "6", "7"), ("ieee14/ieee14_full.xlsx", "4", "7")]


def _entering(system: Any, u: Any, voltage: dict[str, complex]) -> list[tuple[str, str, complex, complex]]:
    """What enters each line at its two ends, by the pi model."""
    line = system.Line
    rows = []
    for i in range(line.n):
        if not u[i]:
            continue
        first, second = str(line.bus1.v[i]), str(line.bus2.v[i])
        ratio = line.tap.v[i] * np.exp(1j * line.phi.v[i])
        series = 1 / complex(line.r.v[i], line.x.v[i])
        half = complex(line.g.v[i], line.b.v[i]) / 2
        here = half + complex(line.g1.v[i], line.b1.v[i])
        there = half + complex(line.g2.v[i], line.b2.v[i])
        v1, v2 = voltage[first] / ratio, voltage[second]
        rows.append((first, second,
                     v1 * np.conj((v1 - v2) * series + v1 * here),
                     v2 * np.conj((v2 - v1) * series + v2 * there)))
    return rows


@pytest.mark.parametrize(("case", "one", "other"), CASES)
def test_a_line_that_starts_open_carries_power_once_closed(
    tmp_path: Path, case: str, one: str, other: str
) -> None:
    path = tmp_path / Path(case).name
    path.write_bytes(Path(andes.get_case(case)).read_bytes())
    wrapper = Wrapper(workspace=tmp_path)
    wrapper.load_case(path)
    wrapper.load_document(wrapper.held.document.model_copy(update={"events": []}), wrapper.held.handles)
    document = wrapper.held.document
    joined = next(
        branch.key
        for branch in (*document.lines, *document.transformers)
        if {str(branch.from_bus), str(branch.to_bus)} == {one, other}
    )
    line = wrapper.held.handles[joined][1]
    wrapper.edit_element("Line", line, {"u": 0})
    wrapper.add_disturbance(ToggleSpec(model="Line", dev_idx=line, t=0.5))
    assert wrapper.run_pflow().converged
    wrapper.run_tds(tf=5.0, h=1 / 120)

    system = wrapper._ss
    assert system.Line.get("u", line) == 1
    buses = [str(idx) for idx in system.Bus.idx.v]
    voltage = dict(zip(buses, system.Bus.v.v * np.exp(1j * system.Bus.a.v), strict=True))
    rows = _entering(system, system.Line.u.v, voltage)
    balance = dict.fromkeys(buses, 0j)
    for first, second, at_first, at_second in rows:
        balance[first] += at_first
        balance[second] += at_second
    passive = [bus for bus in (one, other) if abs(balance[bus]) < 1e-4]
    held = {str(b) for m in ("PQ", "PV", "Slack", "Shunt") for b in getattr(system, m).bus.v}
    assert passive, balance
    assert set(passive) >= {bus for bus in (one, other) if bus not in held}
    closed = next(row for row in rows if {row[0], row[1]} == {one, other})
    assert abs(closed[2].real) > 0.01
