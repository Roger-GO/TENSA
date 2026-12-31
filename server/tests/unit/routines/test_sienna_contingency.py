"""Contingency analysis with Sienna: the study over a stand-in, and PowerFlows itself."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from tensa.core.errors import ElementValidationError, EngineUnavailableError, SiennaError
from tensa.engines.case_doc import CaseDocument, validate_case_document
from tensa.engines.keys import KeyBook, KeyEntry
from tensa.engines.language.running import as_it_runs
from tensa.engines.routines import run_routine


def _case(**changes: Any) -> CaseDocument:
    """Two circuits from the reference to bus 2, and three spurs from there: a load at 3, a
    load with two units at 4, and a load at 6 behind 5. No line has losses."""
    def line(a: int, b: int, ckt: str = "1", rate: float | None = 50.0, **more: Any) -> dict[str, Any]:
        return {"key": f"branch:{a}-{b}-{ckt}", "from": a, "to": b, "ckt": ckt, "r_pu": 0.0,
                "x_pu": 0.1, "b_pu": 0.0, "rate_a_mva": rate, **more}

    def unit(bus: int, ident: str, p_mw: float) -> dict[str, Any]:
        return {"key": f"gen:{bus}-{ident}", "bus": bus, "id": ident, "p_mw": p_mw, "q_mvar": 0.0,
                "v_set_pu": 1.0, "q_min_mvar": -90.0, "q_max_mvar": 90.0}

    types = {1: "ref", 4: "pv"}
    raw = {
        "name": "spurs", "base_mva": 100.0,
        "buses": [{"key": f"bus:{n}", "number": n, "vn_kv": 110.0, "type": types.get(n, "pq"),
                   "v_pu": 1.0, "angle_deg": 0.0} for n in range(1, 7)],
        # The spur to 3 is recorded from 3 to 2 under the other name, and has no rating.
        "lines": [line(1, 2), line(1, 2, "2"), line(1, 2, "3", in_service=False),
                  {**line(2, 3, rate=None), "from": 3, "to": 2}, line(2, 4), line(2, 5), line(5, 6)],
        "generators": [unit(1, "1", 20.0), unit(1, "2", 10.0), unit(4, "1", 15.0), unit(4, "2", 5.0)],
        "loads": [{"key": f"load:{n}-1", "bus": n, "id": "1", "p_mw": p, "q_mvar": 0.0}
                  for n, p in ((2, 20.0), (3, 10.0), (4, 30.0), (6, 5.0))],
    }
    return validate_case_document({**raw, **changes})


def _reactance(branch: Any) -> float:
    """On 100 MVA and 110 kV, which are the bases of the case. Both windings of a transformer
    here have the same rated voltage."""
    mva = getattr(branch, "rate_mva", None) or branch.more.get("Sn", 100.0)
    kv = getattr(branch, "vn_from_kv", None) or branch.more.get("Vn1", 110.0)
    return float(branch.x_pu * (getattr(branch, "tap", None) or 1.0) * 100.0 / mva * (kv / 110.0) ** 2)


class _System:
    """What the study asks of ``SiennaState``. It solves the DC equations of what is in service
    and, as PowerFlows does, makes a reference of the first bus of a part that has none."""

    def __init__(self, document: CaseDocument, copies: list[_System] | None = None) -> None:
        self.document = document
        self.branches = [*document.lines, *document.transformers]
        self.copies = copies if copies is not None else []
        self.off: set[str] = set()
        self.refuse: set[str] = set()
        self.asked: list[dict[str, Any]] = []
        self.references = {bus.number for bus in document.buses if bus.type == "ref"}
        self.book = KeyBook()
        for bus in document.buses:
            self.book.assign(KeyEntry(bus.key, "bus", "Bus", bus.number, "test"))
        for bucket, model, items in (
            ("line", "Line", self.branches), ("generator", "PV", document.generators),
            ("load", "PQ", document.loads)):
            for item in items:
                self.book.assign(KeyEntry(item.key, bucket, model, f"name of {item.key}", "test"))

    def study_copy(self) -> _System:
        copy = _System(self.document, self.copies)
        copy.refuse = self.refuse
        self.copies.append(copy)
        return copy

    def keys(self) -> KeyBook:
        return self.book

    def set_in_system(self, changes: Any) -> None:
        for key, field, value in changes:
            assert field == "in_service"
            if key in self.refuse:
                raise ElementValidationError(f"{key}: not in the System")
            (self.off.discard if value else self.off.add)(key)

    def run_pflow(self, **options: Any) -> Any:
        self.asked.append(options)
        document = self.document
        units = [u for u in document.generators if u.key not in self.off]
        for number in self.references:
            if number not in {unit.bus for unit in units} and number == 1:
                raise SiennaError("No available sources at bus B1")
        numbers = [bus.number for bus in document.buses]
        lines = [b for b in self.branches if b.in_service and b.key not in self.off]
        if not lines:
            raise SiennaError("a network without a branch has nothing to factorise")
        part = {n: n for n in numbers}
        for _ in numbers:
            for b in lines:
                part[b.from_bus] = part[b.to_bus] = min(part[b.from_bus], part[b.to_bus])
        held = {part[n] for n in self.references}
        self.references |= {n for n in numbers if part[n] == n and n not in held}
        matrix, power = np.zeros((6, 6)), np.zeros(6)
        for b in lines:
            i, j = b.from_bus - 1, b.to_bus - 1
            matrix[[i, j], [i, j]] += 1.0 / _reactance(b)
            matrix[[i, j], [j, i]] -= 1.0 / _reactance(b)
        for sign, items in ((1.0, units), (-1.0, [x for x in document.loads if x.key not in self.off])):
            for item in items:
                power[item.bus - 1] += sign * item.p_mw
        free = [n - 1 for n in numbers if n not in self.references]
        angle = np.zeros(6)
        angle[free] = np.linalg.solve(matrix[np.ix_(free, free)], power[free])
        flows = {}
        for b in self.branches:
            on = b in lines
            p = (angle[b.from_bus - 1] - angle[b.to_bus - 1]) / _reactance(b) if on else 0.0
            loading = None if b.rate_a_mva is None else 100.0 * abs(p) / b.rate_a_mva
            flows[f"name of {b.key}"] = SimpleNamespace(p=p, loading_pct=loading)
        return SimpleNamespace(
            converged=True, line_flows=flows,
            bus_voltages={n: 1.0 - 0.01 * n for n in numbers},
            keys={"bus": {str(n): f"bus:{n}" for n in numbers},
                  "line": {f"name of {b.key}": b.key for b in self.branches}})


def _run(
    monkeypatch: pytest.MonkeyPatch, document: CaseDocument, refuse: str = "", **options: Any
) -> tuple[dict[str, Any], _System]:
    from tensa.engines.sienna.routines import contingency

    monkeypatch.setattr(contingency, "running_case", lambda state: as_it_runs(state.document))
    state = _System(document)
    state.refuse = {refuse}
    return run_routine("sienna", state, {"routine": "contingency", "options": options}), state


#: The highest loading of the 50 MVA circuits by hand. The import is 65 - 20 = 45 MW, on two
#: circuits. A part cut off takes its loads and its units with it.
_BY_HAND = {
    "branch:1-2-1": (90.0, "branch:1-2-2"),  # 45 on one circuit
    "branch:1-2-2": (90.0, "branch:1-2-1"),
    "branch:2-3-1": (35.0, "branch:1-2-1"),  # 45 - 10 = 35, 17.5 each
    "branch:2-4-1": (35.0, "branch:1-2-1"),  # 45 - (30 - 20) = 35
    "branch:2-5-1": (40.0, "branch:1-2-1"),  # 45 - 5 = 40, 20 each
    "branch:5-6-1": (40.0, "branch:1-2-1"),
    "gen:1-1": (45.0, "branch:1-2-1"),  # the other unit of the reference bus takes it over
    "gen:4-1": (60.0, "branch:1-2-1"),  # 45 + 15 = 60, 30 each
    "branch:1-2-3": (45.0, "branch:1-2-1"),  # out of service in the case
}


@pytest.mark.parametrize("method", ["dc", "ac"])
def test_the_outages_of_a_small_network_by_hand(
    monkeypatch: pytest.MonkeyPatch, method: str) -> None:
    answer, state = _run(
        monkeypatch, _case(), outages=list(_BY_HAND), method=method, loading_limit_pct=80.0)
    rows = {row["key"]: row for row in answer["tables"]["outages"]}
    assert list(rows) == list(_BY_HAND)
    for key, (loading, on) in _BY_HAND.items():
        assert rows[key]["solved"], key
        assert rows[key]["max_loading_pct"] == pytest.approx(loading, abs=1e-6), key
        assert rows[key]["max_loading_key"] == on, key
    assert answer["summary"] == {"studied": 9, "with_violations": 2, "not_solved": 0, "with_load_lost": 4}
    assert {key: (row["load_lost_mw"], row["buses_without_supply"]) for key, row in rows.items()
            if row["load_lost_mw"]} == {
        "branch:2-3-1": (10.0, 1), "branch:2-4-1": (30.0, 1), "branch:2-5-1": (5.0, 2),
        "branch:5-6-1": (5.0, 1)}
    assert [(row["outage"], row["key"], row["quantity"]) for row in answer["tables"]["violations"]
            ] == [("branch:1-2-1", "branch:1-2-2", "loading"), ("branch:1-2-2", "branch:1-2-1", "loading")]
    # Nothing was done to the session's own System.
    assert not state.off and not state.asked
    voltage = rows["branch:2-5-1"]["v_min_key"], rows["branch:1-2-1"]["v_min_key"]
    # Buses 5 and 6 have no supply, and the lowest voltage of the stand-in is at the last bus.
    assert voltage == ((None, None) if method == "dc" else ("bus:4", "bus:6"))


@pytest.mark.parametrize("method", ["dc", "ac"])
def test_an_outage_that_leaves_the_reference_alone_is_solved(
    monkeypatch: pytest.MonkeyPatch, method: str) -> None:
    lines = [line.model_dump(by_alias=True) for line in _case().lines]
    lines[1]["in_service"] = False
    answer, _state = _run(monkeypatch, _case(lines=lines), outages=["branch:1-2-1"], method=method)
    row = answer["tables"]["outages"][0]
    # Nothing flows, and all the load is lost: 20 + 10 + 30 + 5 MW at buses 2 to 6.
    assert row["solved"] and row["max_loading_pct"] is None
    assert (row["load_lost_mw"], row["buses_without_supply"]) == (65.0, 5)
    assert row["v_min_pu"] == (None if method == "dc" else pytest.approx(0.99))
    assert answer["summary"]["not_solved"] == 0


def test_left_out_every_branch_in_service_is_taken(monkeypatch: pytest.MonkeyPatch) -> None:
    answer, _state = _run(monkeypatch, _case())
    assert [row["key"] for row in answer["tables"]["outages"]] == [
        key for key in _BY_HAND if key.startswith("branch") and key != "branch:1-2-3"]


def test_a_part_that_has_no_reference_in_the_case_itself(monkeypatch: pytest.MonkeyPatch) -> None:
    document = _case()
    lines = [line.model_dump(by_alias=True) for line in document.lines]
    lines[4]["in_service"] = False
    answer, _state = _run(monkeypatch, _case(lines=lines), outages=["branch:1-2-1", "gen:4-1"])
    # Bus 4 is out from the start: 35 MW on the circuit that is left, and a unit that is not
    # joined to the rest changes nothing: 17.5 on each.
    assert [row["max_loading_pct"] for row in answer["tables"]["outages"]] == pytest.approx([70.0, 35.0])


def test_a_bus_out_of_service_takes_its_branches_with_it(monkeypatch: pytest.MonkeyPatch) -> None:
    buses = [bus.model_dump() for bus in _case().buses]
    buses[4]["in_service"] = False
    answer, _state = _run(monkeypatch, _case(buses=buses), outages=["branch:1-2-1"], method="ac")
    # Bus 6 hangs off bus 5 and goes too: 45 - 5 = 40 MW on the circuit that is left.
    row = answer["tables"]["outages"][0]
    assert row["max_loading_pct"] == pytest.approx(80.0) and row["v_min_key"] == "bus:4"


def test_voltage_limits_are_the_case_s_and_else_the_request_s(
    monkeypatch: pytest.MonkeyPatch) -> None:
    buses = [bus.model_dump() for bus in _case().buses]
    buses[5].update(v_min_pu=0.9, v_max_pu=1.1)
    answer, state = _run(
        monkeypatch, _case(buses=buses), method="ac", outages=["branch:1-2-1"], v_min_pu=0.955,
        solver="trust_region", enforce_q_limits=True)
    # The stand-in has 0.95 pu at bus 5 and 0.94 at bus 6, whose own limit is 0.9.
    assert [(row["key"], row["quantity"], row["limit"]) for row in answer["tables"]["violations"]
            ] == [("bus:5", "v_min", 0.955)]
    assert {tuple(sorted(call.items())) for copy in state.copies for call in copy.asked} == {
        (("enforce_q_limits", True), ("method", "trust_region"))}


def test_the_only_unit_of_the_reference_leaves_no_solution(monkeypatch: pytest.MonkeyPatch) -> None:
    units = [unit.model_dump() for unit in _case().generators]
    answer, _state = _run(
        monkeypatch, _case(generators=units[:1] + units[2:]), outages=["gen:1-1", "branch:1-2-1"])
    assert [row["solved"] for row in answer["tables"]["outages"]] == [False, True]
    assert answer["summary"]["not_solved"] == 1
    assert answer["tables"]["outages"][0]["max_loading_pct"] is None


def test_a_case_that_does_not_solve_says_why(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(self: _System, **options: Any) -> Any:
        raise SiennaError("more than one reference bus")

    monkeypatch.setattr(_System, "run_pflow", fail)
    answer, _state = _run(monkeypatch, _case())
    assert not answer["converged"]
    assert answer["status"] == "the intact case has no solution: more than one reference bus"


def test_what_it_cannot_do_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ElementValidationError, match="'gen:9-1', which is not a branch or gen"):
        _run(monkeypatch, _case(), outages=["gen:9-1"])
    with pytest.raises(ElementValidationError, match="needs method ac"):
        _run(monkeypatch, _case(), enforce_q_limits=True)
    with pytest.raises(ElementValidationError, match="gen:4-1: not in the System"):
        _run(monkeypatch, _case(), refuse="gen:4-1", outages=["gen:4-1"])


@pytest.mark.parametrize(
    ("line", "transformer"),
    [
        ({"x_pu": 0.2}, {"x_pu": 0.15, "rate_mva": 100.0, "vn_from_kv": 110.0, "vn_to_kv": 110.0}),
        # The same impedances on ratings of the branches' own.
        ({"x_pu": 0.1, "more": {"Sn": 50.0}}, {"x_pu": 0.06, "rate_mva": 40.0}),
        ({"x_pu": 0.2 / 1.21, "more": {"Vn1": 121.0}},
         {"x_pu": 0.15 / 1.21, "rate_mva": 100.0, "vn_from_kv": 121.0, "vn_to_kv": 121.0}),
    ],
)
def test_the_flow_of_an_outage_goes_by_the_reactances(
    line: dict[str, Any], transformer: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Three ways from bus 1 to bus 2 of 0.1, 0.2 and, by the ratio, 0.15 * 1.2 = 0.18 pu.
    case = _case().model_dump(mode="json", by_alias=True)
    case["lines"][1] |= line
    case["lines"].pop(2)
    case["transformers"] = [{
        "key": "branch:1-2-3", "from": 1, "to": 2, "ckt": "3", "r_pu": 0.0,
        "tap": 1.2, "rate_a_mva": 50.0, **transformer}]
    outages = ["branch:1-2-1", "branch:1-2-2", "branch:1-2-3"]
    answer, state = _run(monkeypatch, validate_case_document(case), outages=outages, method="dc")
    # What is left shares the import of 45 MW in proportion to 1 / x.
    expected = [45.0 * 0.2 / 0.38, 45.0 * 0.18 / 0.28, 45.0 * 0.2 / 0.3]
    rows = answer["tables"]["outages"]
    assert [row["max_loading_pct"] for row in rows] == pytest.approx([2.0 * p for p in expected])
    assert [row["max_loading_key"] for row in rows] == [outages[2], outages[0], outages[0]]
    # The factors are PowerFlows' own network: it solves the intact case, twice, and one of
    # the outages to hold them to. Without them it would solve every outage as well.
    assert sum(len(copy.asked) for copy in state.copies) == 3


@pytest.mark.sienna
def test_powerflows_and_pandapower_agree_on_ieee14(tmp_path: Path) -> None:
    from tensa.engines.pandapower.runtime import pandapower_runtime
    from tensa.engines.sienna.state import SiennaState
    from tests._exchange import make_exchange

    exchange = make_exchange(tmp_path, "ieee14/ieee14.raw")
    state = SiennaState(workspace=str(tmp_path), session_id="contingency", owner_pid=None)
    try:
        state.load_document(validate_case_document(exchange["document"]))
        before = state._require_bridge().topology(state._session)
    except EngineUnavailableError as exc:
        pytest.skip(str(exc))
    runtime = pandapower_runtime()
    other = runtime.make_state(None, "test", None)
    runtime.dispatch(other, "load_exchange", {"document": exchange["document"]}, None, None, None)
    branches = [b["key"] for name in ("lines", "transformers") for b in exchange["document"][name]]
    # One outage cuts bus 8 off, with its unit.
    outages = [*branches, "gen:2-1", "gen:6-1", "gen:8-1"]
    for method in ("dc", "ac"):
        options = {"outages": outages, "method": method, "loading_limit_pct": 60.0,
                   "v_min_pu": 0.98, "v_max_pu": 1.05}
        ours, theirs = (
            run_routine(engine, held, {"routine": "contingency", "options": options})
            for engine, held in (("sienna", state), ("pandapower", other)))
        assert ours["summary"] == theirs["summary"]
        for a, b in zip(ours["tables"]["outages"], theirs["tables"]["outages"], strict=True):
            assert (a["key"], a["solved"], a["violations"]) == (b["key"], True, b["violations"])
            assert a["max_loading_key"] == b["max_loading_key"]
            # Several buses hold the same voltage, so the bus named can be another one.
            for name in ("max_loading_pct", "v_min_pu", "v_max_pu"):
                assert a[name] == pytest.approx(b[name], abs=1e-4), (a["key"], name)
    # One at a time the outages are solved by PowerFlows, together by the factors.
    together = run_routine("sienna", state, {"routine": "contingency", "options": {}})
    for row in together["tables"]["outages"][::9]:
        alone = run_routine(
            "sienna", state, {"routine": "contingency", "options": {"outages": [row["key"]]}})
        assert alone["tables"]["outages"][0]["max_loading_pct"] == pytest.approx(
            row["max_loading_pct"], abs=1e-6)
    assert state._require_bridge().topology(state._session) == before
