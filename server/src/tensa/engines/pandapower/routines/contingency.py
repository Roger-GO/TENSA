"""N-1 contingency analysis with pandapower's own contingency driver."""

from __future__ import annotations

import copy
import math
from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.outage_series import PAST_PCT, PAST_PU
from tensa.engines.pandapower.convert import branch_loadings
from tensa.engines.pandapower.network import (
    BranchRow,
    BuiltNetwork,
    GeneratorRow,
    follow_the_case,
    leaves_with,
)
from tensa.engines.routines import Answer
from tensa.engines.supply import leave_load_dark, with_supply


def _outages(
    built: BuiltNetwork, requested: list[str] | None
) -> list[tuple[str, BranchRow | GeneratorRow]]:
    """Match requested keys to elements, defaulting to every branch in service."""
    if requested is None:
        return [(row.key, row) for row in built.branches if row.in_service]
    elements: dict[str, BranchRow | GeneratorRow] = {row.key: row for row in built.branches}
    elements.update({row.key: row for row in built.generators})
    for key in requested:
        if key not in elements:
            raise ElementValidationError(
                f"outages key {key!r} is not a branch or generator of the case"
            )
    return [(key, elements[key]) for key in dict.fromkeys(requested)]


def _row(key: str) -> dict[str, Any]:
    return {
        "key": key,
        "solved": False,
        "max_loading_pct": None,
        "max_loading_key": None,
        "v_min_pu": None,
        "v_min_key": None,
        "v_max_pu": None,
        "v_max_key": None,
        "violations": 0,
    }


class _Reader:
    """Reads each solved case off the net before the driver solves the next one."""

    def __init__(self, built: BuiltNetwork, options: dict[str, Any]) -> None:
        self.built = built
        self.dc = options["method"] == "dc"
        self.limit = float(options["loading_limit_pct"])
        self.numbers = list(built.buses)
        self.bus_keys = [built.buses[number].key for number in self.numbers]
        self.low = self._limits("v_min_pu", options["v_min_pu"], -math.inf)
        self.high = self._limits("v_max_pu", options["v_max_pu"], math.inf)

    def _limits(self, name: str, default: float | None, none: float) -> Any:
        """The case's own limit of each bus, and the option's where the case has none."""
        values = [getattr(bus, name, None) for bus in self.built.buses.values()]
        fallback = none if default is None else float(default)
        return np.array([fallback if value is None else float(value) for value in values])

    def read(self, net: Any, key: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        row = _row(key)
        row["solved"] = True
        found: list[tuple[str, str, float, float]] = []
        loadings = branch_loadings(net, self.built, dc=self.dc)
        if loadings:
            worst = max(loadings, key=loadings.__getitem__)
            row.update(max_loading_pct=loadings[worst], max_loading_key=worst)
        found.extend(
            (branch, "loading", value, self.limit)
            for branch, value in loadings.items()
            if value > self.limit + PAST_PCT
        )
        if not self.dc:
            volts = net.res_bus["vm_pu"].reindex(self.numbers).to_numpy(dtype=float)
            supplied = np.flatnonzero(np.isfinite(volts))
            if supplied.size:
                lowest = supplied[np.argmin(volts[supplied])]
                highest = supplied[np.argmax(volts[supplied])]
                row.update(
                    v_min_pu=float(volts[lowest]),
                    v_min_key=self.bus_keys[lowest],
                    v_max_pu=float(volts[highest]),
                    v_max_key=self.bus_keys[highest],
                )
            for i in supplied:
                if volts[i] < self.low[i] - PAST_PU:
                    found.append((self.bus_keys[i], "v_min", float(volts[i]), float(self.low[i])))
                if volts[i] > self.high[i] + PAST_PU:
                    found.append((self.bus_keys[i], "v_max", float(volts[i]), float(self.high[i])))
        row["violations"] = len(found)
        return row, [
            {"outage": key, "key": name, "quantity": quantity, "value": value, "limit": limit}
            for name, quantity, value, limit in found
        ]


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Study each requested outage from the intact case and list limit violations."""
    import pandapower as pp
    from pandapower.contingency.contingency import run_contingency

    built = state.require_built()
    outages = _outages(built, options["outages"])
    reader = _Reader(built, options)
    pf_options: dict[str, Any] = {"trafo_model": "pi", "numba": False}
    if not reader.dc:
        # A flat start also solves branches with no reactance, which a DC start divides by.
        pf_options.update(
            algorithm="nr",
            init="flat",
            calculate_voltage_angles=True,
            tolerance_mva=1.0e-8,
        )

    # pandapower's driver goes through the elements of one table after the other and ends with
    # the intact case.
    cases: dict[str, dict[str, list[int]]] = {}
    names: dict[tuple[str, int], str] = {}
    for key, element in outages:
        if not leaves_with(built, element):
            continue
        cases.setdefault(element.table, {"index": []})["index"].append(element.index)
        names[(element.table, element.index)] = key
    order = [names[(table, index)] for table, case in cases.items() for index in case["index"]]
    solved: list[tuple[dict[str, Any], list[dict[str, Any]]] | None] = []
    failures: list[str] = []

    def evaluate(net: Any, **kwargs: Any) -> None:
        """Solve one case and keep what it shows; a case with no solution stops nothing."""
        follow_the_case(built, net, dc=reader.dc)
        try:
            (pp.rundcpp if reader.dc else pp.runpp)(net, **kwargs)
        except Exception as exc:  # noqa: BLE001 - every solver failure is this case's answer
            solved.append(None)
            failures.append(str(exc) or type(exc).__name__)
            return
        key = order[len(solved)] if len(solved) < len(order) else ""
        solved.append(reader.read(net, key))

    method = (
        f"pandapower's contingency driver takes each element out of the intact case and solves "
        f"a {'DC' if reader.dc else 'Newton'} power flow; the reference bus of each island "
        "meets the imbalance."
    )
    net = copy.deepcopy(built.net)
    run_contingency(
        net,
        cases,
        pf_options=pf_options,
        pf_options_nminus1=pf_options,
        write_to_net=False,
        contingency_evaluation_function=evaluate,
    )
    intact = solved[-1]
    if intact is None:
        return Answer(
            method=method,
            converged=False,
            status=f"the intact case has no solution: {failures[-1]}",
            notes=list(built.notes),
        )
    answers = dict(zip(order, solved, strict=False))
    rows: list[dict[str, Any]] = []
    violations: list[dict[str, Any]] = []
    for key, _element in outages:
        # What changes nothing when it is taken out leaves the intact case.
        answer = answers.get(key) if key in answers else intact
        if answer is None:
            rows.append(_row(key))
            continue
        rows.append({**answer[0], "key": key})
        violations.extend({**item, "outage": key} for item in answer[1])
    rows = with_supply(built.document, rows)
    not_solved = sum(not row["solved"] for row in rows)
    return Answer(
        method=method,
        status="solved" if not not_solved else f"{not_solved} outage(s) did not solve",
        summary={
            "studied": len(rows),
            "with_violations": sum(row["violations"] > 0 for row in rows),
            "not_solved": not_solved,
            "with_load_lost": leave_load_dark(rows),
        },
        tables={"outages": rows, "violations": violations},
        notes=[
            *built.notes,
            "Buses an outage leaves without a reference have no supply and are not counted.",
        ],
    )
