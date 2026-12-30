"""What is said of a network as data: its parts, its balance, its faults and its equivalent."""

from __future__ import annotations

from collections import deque
from typing import Any

import numpy as np
import pytest

from tests.published._bench import CASES, Bench
from tests.published._net import GS, PG, PMAX, PMIN, Net
from tests.published._run import column

pytestmark = pytest.mark.integration

_SEARCH = "a breadth-first search over the branches in service, in the test"


def _parts(net: Net, without: int | None = None) -> tuple[list[int], list[float]]:
    """The part each bus is in and its distance to the reference in branches."""
    part, distance = [-1] * net.n, [np.inf] * net.n
    for first in [net.ref, *range(net.n)]:
        if part[first] >= 0:
            continue
        name, queue = max(part) + 1, deque([(first, 0)])
        part[first] = name
        while queue:
            bus, far = queue.popleft()
            distance[bus] = far if part[net.ref] == name else np.inf
            for m in np.flatnonzero(net.on):
                for one, two in ((net.f[m], net.t[m]), (net.t[m], net.f[m])):
                    if m != without and one == bus and part[two] < 0:
                        part[two] = name
                        queue.append((int(two), far + 1))
    return part, distance


@pytest.mark.parametrize(
    ("system", "file"), [("7 buses with a phase shifter", "shifter7.m"), ("6 buses in three parts", "islands6.m")]
)
def test_the_parts_of_a_network(bench: Bench, system: str, file: str) -> None:
    bench.open(system, file)
    net = Net(CASES / file)
    keys, buses = net.branch_keys(), net.bus_keys()
    part, distance = _parts(net)
    count = max(part) + 1
    cut = {}
    for m in np.flatnonzero(net.on):
        after, _ = _parts(net, without=int(m))
        if max(after) + 1 > count:
            ends = after[net.f[m]], after[net.t[m]]
            home = after[net.ref]
            # What loses the reference, or the smaller side where neither end has it.
            sizes = {end: after.count(end) for end in ends}
            cut[keys[m]] = float(sizes[next(e for e in ends if e != home)] if home in ends
                                 else min(sizes.values()))
    degree = {k: float((net.on & ((net.f == i) | (net.t == i))).sum()) for i, k in enumerate(buses)}
    for engine, tables in bench.run("topology").items():
        study = tables["study"]
        rows = study["tables"]["buses"]
        bench.check("topology", engine, "number of parts", study["summary"]["islands"], count,
                    kind="closed-form", source=_SEARCH)
        bench.check("topology", engine, "branches at each bus", column(rows, "branches"), degree,
                    kind="closed-form", source=_SEARCH)
        bench.check("topology", engine, "distance to the reference", column(rows, "distance"),
                    {k: d for k, d in zip(buses, distance, strict=True) if np.isfinite(d)},
                    kind="closed-form", source=_SEARCH)
        bench.check("topology", engine, "buses each bridge cuts off",
                    column(study["tables"]["bridges"], "buses_cut_off"), cut,
                    kind="closed-form", source=_SEARCH)
        assert set(cut) == {row["key"] for row in study["tables"]["bridges"]}
        assert study["summary"]["bridges"] == len(cut)
        island = column(rows, "island")
        for i, one in enumerate(buses):
            assert rows[[row["key"] for row in rows].index(one)]["supplied"] == (part[i] == part[net.ref])
            for j, two in enumerate(buses):
                assert (island[one] == island[two]) == (part[i] == part[j]), (engine, one, two)


def test_the_balance_by_area(bench: Bench) -> None:
    bench.open("7 buses with a phase shifter", "shifter7.m")
    net = Net(CASES / "shifter7.m")
    source = "the sums over the tables of the case, in the test"
    area = net.bus[:, 6].astype(int)
    of_unit = area[net.unit_at]
    expected: dict[str, dict[str, float]] = {
        name: {} for name in ("generation_mw", "load_mw", "balance_mw", "p_min_mw", "p_max_mw")
    }
    for one in (1, 2):
        mine, here = net.gen[of_unit == one], net.bus[area == one]
        name = str(one)
        expected["generation_mw"][name] = float(mine[:, PG].sum())
        expected["load_mw"][name] = float(here[:, 2].sum())
        expected["balance_mw"][name] = float(mine[:, PG].sum() - here[:, 2].sum() - here[:, GS].sum())
        expected["p_min_mw"][name] = float(mine[:, PMIN].sum())
        expected["p_max_mw"][name] = float(mine[:, PMAX].sum())
    for engine, tables in bench.run("inputs_analysis", options={"by": "area"}).items():
        rows = tables["study"]["tables"]["groups"]
        for name, values in expected.items():
            bench.check("inputs_analysis", engine, name, column(rows, name, "group"), values,
                        unit="MW", abs=1e-6, kind="closed-form", source=source)


def test_the_diagnosis_names_what_was_planted(bench: Bench) -> None:
    """Two buses without a reference and one bus behind an open branch. A sound case has no
    such finding."""
    source = "the faults planted in the case, which are listed in its file"
    lost = "Not connected to a reference"
    bench.open("6 buses in three parts", "islands6.m")
    for engine, tables in bench.run("diagnostic").items():
        rows = tables["study"]["tables"]["findings"]
        dark = {row["key"] for row in rows if row["check"] == lost}
        assert "branch:4-5-1" in dark and "branch:3-6-1" not in dark, rows
        buses = {key: float(key in dark) for key in (f"bus:{number}" for number in range(1, 7))}
        bench.check("diagnostic", engine, "buses said to have no reference", buses,
                    {key: float(int(key[4:]) > 3) for key in buses}, kind="closed-form", source=source)
    bench.open("Wood and Wollenberg 6-bus", "ww6.m")
    for engine, tables in bench.run("diagnostic").items():
        rows = tables["study"]["tables"]["findings"]
        found = [row for row in rows if row["check"] == lost]
        bench.check("diagnostic", engine, "planted faults in a sound case", len(found), 0,
                    kind="closed-form", source=source)


@pytest.mark.parametrize(
    ("system", "file", "keep"),
    [("Wood and Wollenberg 6-bus", "ww6.m", [1, 2, 3, 4]),
     ("7 buses with a phase shifter", "shifter7.m", [1, 2, 3, 5])],
)
def test_the_ward_equivalent(bench: Bench, system: str, file: str, keep: list[int]) -> None:
    """The admittances between the kept buses once the others are eliminated, and the loads
    that hold what flowed into the part taken away. The voltages do not change."""
    bench.open(system, file)
    net = Net(CASES / file)
    v, y = net.solve(), net.ybus()
    inside = [net.at[bus] for bus in keep]
    outside = [i for i in range(net.n) if i not in inside]
    through = y[np.ix_(inside, outside)] @ np.linalg.solve(
        y[np.ix_(outside, outside)], y[np.ix_(outside, inside)])
    names = [f"bus:{bus}" for bus in keep]
    branches: dict[Any, complex] = {}
    # What each kept bus sent into the part taken away, by the branches of the case.
    into = np.zeros(net.n, complex)
    one, two = net.flows(v)
    for m in np.flatnonzero(net.on):
        ends = int(net.f[m]), int(net.t[m])
        for here, there, power in ((ends[0], ends[1], one[m]), (ends[1], ends[0], two[m])):
            if here in inside and there in outside:
                into[here] += power
    for a in range(len(keep)):
        for b in range(a + 1, len(keep)):
            mean = (through[a, b] + through[b, a]) / 2
            if abs(mean) < 1e-9:
                continue
            branches[names[a], names[b]] = 1 / mean
            for here, there in ((inside[a], inside[b]), (inside[b], inside[a])):
                into[here] -= v[here] * ((v[here] - v[there]) * mean).conj() * net.base
    source = "the elimination of the buses from the admittance matrix with numpy, in the test"
    for engine, tables in bench.run("equivalent", options={"keep": names}).items():
        study = tables["study"]
        got = {}
        for row in study["tables"]["branches"]:
            pair = tuple(sorted((row["from_key"], row["to_key"])))
            got[pair] = complex(row["r_pu"], row["x_pu"])
        assert set(got) == set(branches), engine
        for part in ("real", "imag"):
            bench.check("equivalent", engine, f"{'r' if part == 'real' else 'x'} of the branches",
                        {k: getattr(z, part) for k, z in got.items()},
                        {k: float(getattr(z, part)) for k, z in branches.items()}, unit="pu",
                        rel=1e-5, abs=1e-7, kind="closed-form", source=source)
        rows = study["tables"]["buses"]
        for name, take, unit in (("p_mw", np.real, "MW"), ("q_mvar", np.imag, "MVAr")):
            bench.check("equivalent", engine, f"added loads, {name}", column(rows, name),
                        {k: float(take(into[i])) for k, i in zip(names, inside, strict=True)},
                        unit=unit, abs=1e-3, kind="closed-form", source=source)
        bench.check("equivalent", engine, "voltages of the smaller network", column(rows, "v_pu"),
                    {k: float(abs(v[i])) for k, i in zip(names, inside, strict=True)}, unit="pu",
                    abs=1e-6, kind="closed-form", source=source)
        assert study["summary"] == {"buses_before": net.n, "buses_after": len(keep)}
