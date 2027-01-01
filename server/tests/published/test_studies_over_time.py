"""Power flows and outages at every step of a load profile, and the steps that stand for the rest."""

from __future__ import annotations

import numpy as np
import pytest

from tests.published._bench import CASES, Bench
from tests.published._net import RATE, Net
from tests.published._run import column, outcomes

pytestmark = pytest.mark.integration

_NEWTON = "a power flow of each step by Newton's method, tests/published/_net.py"
_PROFILE = [0.6, 1.0, 1.15, 0.8]


@pytest.mark.parametrize(
    ("system", "file"),
    [("Wood and Wollenberg 6-bus", "ww6.m"), ("7 buses with a phase shifter", "shifter7.m")],
)
@pytest.mark.parametrize("follows", [True, False])
def test_each_step_is_a_power_flow(bench: Bench, system: str, file: str, follows: bool) -> None:
    bench.open(system, file)
    net = Net(CASES / file)
    keys = net.branch_keys()
    options = {"load_profile": _PROFILE, "step_min": 30.0, "generation_follows": follows}
    solved = [net.solve(load=f, generation=f if follows else 1.0) for f in _PROFILE]
    flows = [net.flows(v) for v in solved]
    losses = [float((one + two).real.sum()) for one, two in flows]
    loadings = [np.maximum(abs(one), abs(two)) / net.branch[:, RATE] * 100 for one, two in flows]
    for engine, tables in bench.run("pflow_series", options=options).items():
        study = tables["study"]
        rows = study["tables"]["steps"]
        assert study["curves"]["voltage"]["x"] == pytest.approx([0.0, 0.5, 1.0, 1.5])
        for what, got, expected, unit, room in (
            ("load of each step", column(rows, "load_mw", "step"),
             [net.load.real.sum() * net.base * f for f in _PROFILE], "MW", 1e-4),
            ("losses of each step", column(rows, "loss_mw", "step"), losses, "MW", 1e-3),
            ("lowest voltage of each step", column(rows, "v_min_pu", "step"),
             [abs(v).min() for v in solved], "pu", 1e-5),
            ("highest loading of each step", column(rows, "max_loading_pct", "step"),
             [one.max() for one in loadings], "%", 1e-2),
        ):
            bench.check("pflow_series", engine, what, got, dict(enumerate(map(float, expected))),
                        unit=unit, abs=room, kind="independent", source=_NEWTON)
        assert [row["max_loading_key"] for row in rows] == [keys[int(one.argmax())] for one in loadings]
        bench.check("pflow_series", engine, "energy lost", study["summary"]["energy_loss_mwh"],
                    0.5 * sum(losses), unit="MWh", abs=2e-3, kind="independent", source=_NEWTON)
        for name, values, room, unit in (
            ("voltage", {k: [abs(v)[i] for v in solved] for i, k in enumerate(net.bus_keys())}, 1e-5, "pu"),
            ("flow", {k: [one.real[i] for one, _ in flows] for i, k in enumerate(keys) if net.on[i]},
             1e-2, "MW"),
        ):
            lines = study["curves"][name]["lines"]
            bench.check("pflow_series", engine, f"{name} curves", [x for k in values for x in lines[k]],
                        [float(x) for line in values.values() for x in line], unit=unit, abs=room,
                        kind="independent", source=_NEWTON)


@pytest.mark.parametrize("method", ["dc", "ac"])
def test_each_step_has_its_worst_outage(bench: Bench, method: str) -> None:
    """Every branch lost at every step, by a power flow of each of the 44 networks."""
    bench.open("Wood and Wollenberg 6-bus", "ww6.m")
    net = Net(CASES / "ww6.m")
    keys = net.branch_keys()
    count = len(keys)
    share = np.zeros((len(_PROFILE), count, count))
    for step, factor in enumerate(_PROFILE):
        for lost in range(count):
            net.on[lost] = False
            if method == "dc":
                used = np.abs(net.dc(load=factor, generation=factor)[1])
            else:
                used = np.maximum(*map(np.abs, net.flows(net.solve(load=factor, generation=factor))))
            share[step, lost] = 100 * used / net.branch[:, RATE]
            net.on[lost] = True
    source = f"the {method.upper()} power flow of each outage at each step, tests/published/_net.py"
    options = {"load_profile": _PROFILE, "method": method}
    for engine, tables in bench.run("contingency_series", options=options).items():
        study = tables["study"]
        rows, branches = study["tables"]["steps"], study["tables"]["branches"]
        name = f"highest loading of each step, {method.upper()}"
        bench.check("contingency_series", engine, name, column(rows, "max_loading_pct", "step"),
                    dict(enumerate(share.max(axis=(1, 2)).tolist())), unit="%", abs=2e-3,
                    kind="independent", source=source)
        for row in rows:
            step = row["step"]
            lost, on = np.unravel_index(share[step].argmax(), share[step].shape)
            assert (row["outage"], row["max_loading_key"]) == (keys[int(lost)], keys[int(on)])
            # The branches past their limit with the worst outage of the step.
            assert row["violations"] == int((share[step, lost] > 100 + 1e-4).sum())
        bench.check("contingency_series", engine, f"highest loading of each branch, {method.upper()}",
                    column(branches, "max_loading_pct"),
                    dict(zip(keys, share.max(axis=(0, 1)).tolist(), strict=True)), unit="%", abs=2e-3,
                    kind="independent", source=source)
        bench.check("contingency_series", engine, f"times over the limit, {method.upper()}",
                    column(branches, "times_over"),
                    dict(zip(keys, (share > 100 + 1e-4).sum(axis=(0, 1)).tolist(), strict=True)),
                    kind="independent", source=source)


def _best_groups(values: list[float], count: int) -> list[list[int]]:
    """The split of the steps into ``count`` groups with the least squares about their means. On
    a line the best groups are stretches of the sorted values, so all of those are tried."""
    from itertools import combinations

    order = sorted(range(len(values)), key=values.__getitem__)

    def groups(cuts: tuple[int, ...]) -> list[list[int]]:
        ends = [0, *cuts, len(order)]
        return [order[a:b] for a, b in zip(ends, ends[1:], strict=False)]

    def spread(cuts: tuple[int, ...]) -> float:
        return sum(float(np.var([values[i] for i in part]) * len(part)) for part in groups(cuts))

    return groups(min(combinations(range(1, len(order)), count - 1), key=spread))


@pytest.mark.parametrize("points", [2, 3, 4])
def test_the_steps_that_stand_for_a_day(bench: Bench, points: int) -> None:
    bench.open("Wood and Wollenberg 6-bus", "ww6.m")
    day = [0.50, 0.47, 0.45, 0.46, 0.52, 0.63, 0.78, 0.91, 0.97, 1.02, 1.05, 1.03,
           0.99, 0.95, 0.93, 0.96, 1.08, 1.21, 1.26, 1.19, 1.04, 0.86, 0.71, 0.58]
    weights, loads = {}, {}
    for part in _best_groups(day, points):
        middle = np.mean([day[i] for i in part])
        kept = min(part, key=lambda i: abs(day[i] - middle))
        weights[kept], loads[kept] = len(part) / len(day), 210.0 * day[kept]
    source = "the best of all splits of the sorted steps, tried one by one in the test"
    options = {"load_profile": day, "points": points}
    for engine, outcome in outcomes(bench, "clustering", options=options).items():
        rows = outcome["document"]["tables"]["study"]["tables"]["steps"]
        assert len(rows) == points
        bench.check("clustering", engine, f"weight of {points} steps", column(rows, "probability", "step"),
                    weights, unit="1", abs=1e-9, kind="closed-form", source=source)
        bench.check("clustering", engine, f"load of {points} steps", column(rows, "load_mw", "step"),
                    loads, unit="MW", abs=1e-6, kind="closed-form", source=source)
