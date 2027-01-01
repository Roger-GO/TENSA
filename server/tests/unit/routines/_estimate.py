"""A state estimator of the tests' own, and the cases both engines are held to it on."""

from __future__ import annotations

import cmath
import math
from collections.abc import Sequence
from typing import Any

import numpy as np
from scipy.optimize import least_squares


def two_buses(**changes: Any) -> dict[str, Any]:
    """One lossless line of 0.1 pu from the reference to a load of 100 MW."""
    return {
        "name": "two-bus", "base_mva": 100.0,
        "buses": [
            {"key": f"bus:{n}", "number": n, "vn_kv": 110.0, "type": kind, "v_pu": 1.0,
             "angle_deg": 0.0} for n, kind in ((1, "ref"), (2, "pq"))],
        "lines": [{"key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1", "r_pu": 0.0,
                   "x_pu": 0.1, "b_pu": 0.0}],
        "generators": [
            {"key": f"gen:1-{ident}", "bus": 1, "id": ident, "p_mw": 50.0, "q_mvar": 0.0,
             "v_set_pu": 1.0, "q_min_mvar": -900.0, "q_max_mvar": 900.0} for ident in "12"],
        "loads": [{"key": "load:2-1", "bus": 2, "id": "1", "p_mw": 100.0, "q_mvar": 0.0}],
        **changes,
    }


def awkward() -> dict[str, Any]:
    """A transformer with a ratio, a shift and charging, written against its key; a shunt; a
    branch that is off; and two buses nothing feeds."""
    document = two_buses()
    line = document["lines"][0]
    document["buses"] += [
        {"key": f"bus:{n}", "number": n, "vn_kv": vn, "type": "pq", "v_pu": 1.0, "angle_deg": 0.0}
        for n, vn in ((3, 33.0), (4, 33.0), (5, 33.0), (6, 33.0))]
    document["lines"] = [
        {**line, "r_pu": 0.02, "b_pu": 0.06},
        {**line, "key": "branch:1-2-2", "ckt": "2", "in_service": False},
        {**line, "key": "branch:3-4-1", "from": 4, "to": 3, "r_pu": 0.05},
        {**line, "key": "branch:5-6-1", "from": 5, "to": 6}]
    document["transformers"] = [
        {"key": "branch:2-3-1", "from": 3, "to": 2, "ckt": "1", "r_pu": 0.01, "x_pu": 0.12,
         "b_pu": 0.08, "tap": 1.04, "shift_deg": 5.0}]
    document["loads"] = [
        {"key": f"load:{n}-1", "bus": n, "id": "1", "p_mw": 20.0, "q_mvar": 8.0}
        for n in (2, 4, 5)]
    document["shunts"] = [
        {"key": "shunt:3-1", "bus": 3, "id": "1", "g_mw": 2.0, "b_mvar": 15.0}]
    return document


class Network:
    """The admittances of a case document's buses that a reference feeds."""

    def __init__(self, document: dict[str, Any]) -> None:
        self.base = document["base_mva"]
        self.buses = {bus["number"]: bus for bus in document["buses"]}
        self.branches = {
            branch["key"]: branch
            for branch in [*document["lines"], *document["transformers"]] if branch["in_service"]}
        fed = {bus["number"] for bus in document["buses"] if bus["type"] == "ref"}
        self.held = sorted(fed)
        while more := {
            end for branch in self.branches.values()
            for end in (branch["from"], branch["to"])
            if {branch["from"], branch["to"]} & fed} - fed:
            fed |= more
        self.numbers = [n for n in self.buses if n in fed]
        self.place = {n: i for i, n in enumerate(self.numbers)}
        self.bus = np.zeros((len(fed), len(fed)), dtype=complex)
        self.ends: dict[tuple[str, str], tuple[int, Any]] = {}
        for key, branch in self.branches.items():
            if branch["from"] not in fed:
                continue
            f, t = self.place[branch["from"]], self.place[branch["to"]]
            # A transformer's impedances are on its own rating and first rated voltage, and its
            # ratio on both rated voltages.
            rated = [
                (branch.get(name) or self.buses[branch[end]]["vn_kv"])
                / self.buses[branch[end]]["vn_kv"]
                for name, end in (("vn_from_kv", "from"), ("vn_to_kv", "to"))]
            unit = rated[0] ** 2 * self.base / (branch.get("rate_mva") or self.base)
            series = 1.0 / complex(branch["r_pu"] or 0.0, branch["x_pu"]) / unit
            half = 0.5j * (branch["b_pu"] or 0.0) / unit
            tap = cmath.rect(
                (branch.get("tap") or 1.0) * rated[0] / rated[1],
                math.radians(branch.get("shift_deg") or 0.0))
            for end, at, own, other in (
                ("from", f, (series + half) / abs(tap) ** 2, -series / tap.conjugate()),
                ("to", t, series + half, -series / tap)):
                row = np.zeros(len(fed), dtype=complex)
                row[at], row[t if at == f else f] = own, other
                self.ends[key, end] = at, row
                self.bus[at] += row
        for shunt in document["shunts"]:
            if shunt["in_service"] and shunt["bus"] in fed:
                i = self.place[shunt["bus"]]
                self.bus[i, i] += complex(shunt["g_mw"] or 0.0, shunt["b_mvar"] or 0.0) / self.base

    def value(self, v: Any, row: dict[str, Any]) -> float:
        """What the voltages make of one measurement."""
        if row["type"] in ("v", "angle", "p_inj", "q_inj"):
            i = self.place[next(n for n, bus in self.buses.items() if bus["key"] == row["key"])]
            power = v[i] * np.conj(self.bus[i] @ v) * self.base
            return float({"v": abs(v[i]), "angle": math.degrees(cmath.phase(v[i])),
                          "p_inj": power.real, "q_inj": power.imag}[row["type"]])
        i, admittance = self.ends[row["key"], row["end"]]
        current = admittance @ v
        if row["type"] == "i_flow":
            kv = self.buses[self.numbers[i]]["vn_kv"]
            return float(abs(current) * self.base / math.sqrt(3.0) / kv)
        power = v[i] * np.conj(current) * self.base
        return float(power.real if row["type"] == "p_flow" else power.imag)

    def fit(self, rows: Sequence[dict[str, Any]]) -> tuple[dict[str, complex], float, Any]:
        """The least-squares voltages, their weighted squares and the normalised residuals."""
        free = [i for i, n in enumerate(self.numbers) if n not in self.held]
        start = np.array([math.radians(self.buses[n]["angle_deg"] or 0.0) for n in self.numbers])

        def voltage(x: Any) -> Any:
            angle = start.copy()
            angle[free] = x[: len(free)]
            return x[len(free):] * np.exp(1j * angle)

        def residual(x: Any) -> Any:
            v = voltage(x)
            return np.array([(row["value"] - self.value(v, row)) / row["sigma"] for row in rows])

        found = least_squares(
            residual, np.r_[start[free], np.ones(len(start))], jac="3-point", x_scale="jac",
            xtol=1e-14, ftol=1e-14, gtol=1e-14)
        gain = np.linalg.inv(found.jac.T @ found.jac)
        left = 1.0 - np.einsum("ij,jk,ik->i", found.jac, gain, found.jac)
        v = voltage(found.x)
        with np.errstate(all="ignore"):
            normalised = np.where(left > 1e-6, found.fun / np.sqrt(np.abs(left)), np.nan)
        return ({self.buses[n]["key"]: complex(v[i]) for i, n in enumerate(self.numbers)},
                float(found.fun @ found.fun), normalised)


def hold(answer: dict[str, Any], document: dict[str, Any], *, tight: float = 1.0) -> None:
    """Hold an answer to the tests' own fit of the measurements it says it used."""
    assert answer["converged"], answer["status"]
    network = Network(document)
    table = answer["tables"]["measurements"]
    used = [row for row in table if row["used"]]
    voltages, objective, normalised = network.fit(used)
    buses = {row["key"]: row for row in answer["tables"]["buses"]}
    assert set(buses) == set(voltages)
    for key, voltage in voltages.items():
        found = cmath.rect(buses[key]["v_pu"], math.radians(buses[key]["angle_deg"]))
        assert abs(found - voltage) < 2e-6 * tight
    assert answer["summary"]["objective"] == abs_or_close(objective)
    unknowns = 2 * len(network.numbers) - len(network.held)
    assert answer["summary"]["degrees_of_freedom"] == len(used) - unknowns
    v = np.array([voltages[network.buses[n]["key"]] for n in network.numbers])
    for row, expected in zip(used, normalised, strict=True):
        assert abs(row["estimate"] - network.value(v, row)) < 1e-3 * tight
        if math.isnan(expected):
            assert row["normalised_residual"] is None
        else:
            assert abs(row["normalised_residual"] - expected) < 1e-3 * tight


def abs_or_close(value: float) -> Any:
    import pytest

    return pytest.approx(value, rel=1e-4, abs=1e-6)
