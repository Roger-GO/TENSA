"""The operations studies of the Sienna engine: dispatch over a profile, unit commitment and
the day in two stages.

The tests without Julia give the studies answers in the shape the Julia module writes, through
the engine's own conversion. Those marked ``sienna`` run Julia on a case worked out by hand.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Iterator
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError, SiennaError
from tensa.engines.case_doc import validate_case_document
from tensa.engines.keys import KeyBook, KeyEntry
from tensa.engines.routines import run_routine
from tensa.engines.sienna.dispatch import dispatch_result
from tensa.engines.sienna.sim import sim_result
from tensa.engines.sienna.uc import uc_result

# Unit A at bus 1 gives 50 to 200 MW and costs 500 $ to start, unit B at bus 2 up to 200 MW. A
# third unit, beside B, is off. The three reactances are equal and the line 1-3 takes 60 MVA.
CASE = """function mpc = three
mpc.version = '2';
mpc.baseMVA = 100.0;
mpc.bus = [
  1  3  0  0  0  0  1  1.0  0.0  230.0  1  1.1  0.9;
  2  2  0  0  0  0  1  1.0  0.0  230.0  1  1.1  0.9;
  3  1  100.0  30.0  0  0  1  1.0  0.0  230.0  1  1.1  0.9;
];
mpc.gen = [
  1  0  0  9999  -9999  1.0  100.0  1  200.0  50.0  0  0  0  0  0  0  0  0  0  0  0;
  2  0  0  9999  -9999  1.0  100.0  1  200.0  0  0  0  0  0  0  0  0  0  0  0  0;
  2  0  0  9999  -9999  1.0  100.0  0  200.0  0  0  0  0  0  0  0  0  0  0  0  0;
];
mpc.branch = [
  1  2  0.0  0.1  0.0  0  0  0  0  0  1  -360  360;
  1  3  0.0  0.1  0.0  60  60  60  0  0  1  -360  360;
  2  3  0.0  0.1  0.0  0  0  0  0  0  1  -360  360;
];
mpc.gencost = [
%s
];
"""
STRAIGHT = CASE % "  2 500 0 2 10 7;\n  2 0 0 2 30 3;\n  2 0 0 2 1 0;"
CURVED = CASE % "  2 500 0 3 0.02 10 7;\n  2 0 0 3 0 30 3;\n  2 0 0 3 0 1 0;"
# PowerSystems takes a wind unit's limits and cost away and leaves a storage out.
LABELS = "mpc.genfuel = {\n  'wind';\n  'ess';\n  'coal';\n};\n"
BENT = CASE % (
    "  1 500 0 3 0 100 100 1100 200 3100;\n  2 0 0 2 30 3 0 0 0 0;\n  2 0 0 2 1 0 0 0 0 0;"
)


# ---- without Julia ---------------------------------------------------------


def _document() -> dict[str, Any]:
    def unit(bus: int, ident: str, on: bool, cost: list[float], low: float) -> dict[str, Any]:
        return {"key": f"gen:{bus}-{ident}", "bus": bus, "id": ident, "in_service": on,
                "op": {"p_min_mw": low, "p_max_mw": 200.0,
                       "cost": {"kind": "polynomial", "coefficients": cost}}}

    def branch(first: int, second: int, rate: float | None) -> dict[str, Any]:
        return {"key": f"branch:{first}-{second}-1", "from": first, "to": second, "ckt": "1",
                "r_pu": 0.0, "x_pu": 0.1, "rate_a_mva": rate}

    return {
        "name": "three", "base_mva": 100.0,
        "buses": [
            {"key": f"bus:{n}", "number": n, "vn_kv": 230.0, "type": kind, "v_min_pu": 0.9,
             "v_max_pu": 1.1}
            for n, kind in ((1, "ref"), (2, "pv"), (3, "pq"))
        ],
        "lines": [branch(1, 2, None), branch(1, 3, 60.0), branch(2, 3, None)],
        "generators": [unit(1, "1", True, [10.0, 7.0], 50.0), unit(2, "1", True, [30.0, 3.0], 0.0),
                       unit(2, "2", False, [1.0, 0.0], 0.0)],
        "loads": [{"key": "load:3-1", "bus": 3, "id": "1", "p_mw": 100.0, "q_mvar": 30.0}],
    }


def _book() -> KeyBook:
    """As a load of the case fills it: a MATPOWER unit is named by its row of the file."""
    book = KeyBook()
    for n in (1, 2, 3):
        book.assign(KeyEntry(f"bus:{n}", "bus", "Bus", n, "engine"))
    for key, kind, name in (("gen:1-1", "Slack", "gen-1"), ("gen:2-1", "PV", "gen-2"),
                            ("gen:2-2", "PV", "gen-3")):
        book.assign(KeyEntry(key, "generator", kind, name, "engine"))
    for key, name in (("branch:1-2-1", "bus-1-bus-2-i_1"), ("branch:1-3-1", "bus-1-bus-3-i_2"),
                      ("branch:2-3-1", "bus-2-bus-3-i_3")):
        book.assign(KeyEntry(key, "line", "Line", name, "engine"))
    book.assign(KeyEntry("load:3-1", "load", "PQ", "bus3", "engine"))
    return book


class _Recorded:
    """What the studies ask of a Sienna session, with Julia's answers written down."""

    def __init__(self, answers: list[dict[str, Any] | str]) -> None:
        self.answers = answers
        self.edits: list[Any] = []

    def _next(self) -> dict[str, Any]:
        answer = self.answers.pop(0)
        if isinstance(answer, str):
            raise SiennaError(answer)
        return answer

    def study_copy(self) -> _Recorded:
        return self

    def keys(self) -> KeyBook:
        return _book()

    def _require_session(self) -> None:
        return None

    def _require_bridge(self) -> _Recorded:
        return self

    def apply_edits(self, _session: None, edits: Any) -> dict[str, Any]:
        self.edits.append(json.loads(edits) if isinstance(edits, str) else edits)
        return {"refused": []}

    def run_dispatch(self, _network_model: str, duals: bool = False) -> Any:
        assert duals
        return dispatch_result(self._next(), _book())

    def run_uc(self, **_request: Any) -> Any:
        return uc_result(self._next(), _book())

    def run_sim(self, **_request: Any) -> Any:
        return sim_result(self._next(), _book())


def _study(
    monkeypatch: pytest.MonkeyPatch,
    routine: str,
    answers: list[dict[str, Any] | str],
    document: dict[str, Any] | None = None,
    **options: Any,
) -> dict[str, Any]:
    import importlib

    module = importlib.import_module(f"tensa.engines.sienna.routines.{routine}")
    checked = validate_case_document(document or _document())
    monkeypatch.setattr(module, "case_document", lambda _state: checked)
    return run_routine("sienna", _Recorded(answers), {"routine": routine, "options": options})


def _dispatch(a_mw: float, b_mw: float, flow_mw: float) -> dict[str, Any]:
    return {
        "status": "completed", "network_model": "dc",
        "generators": [{"name": "gen-1", "bus": 1, "id": "1", "p_mw": a_mw},
                       {"name": "gen-2", "bus": 2, "id": "2", "p_mw": b_mw}],
        "prices": [{"bus": 1, "price": 10.0}, {"bus": 2, "price": 30.0}, {"bus": 3, "price": 50.0}],
        "flows": [{"name": "bus-1-bus-2-i_1", "p_mw": 900.0},
                  {"name": "bus-1-bus-3-i_2", "p_mw": flow_mw}],
        "notes": [{"level": "warning", "text": "a note"}],
    }


def test_dispatch_steps_are_read_by_key(monkeypatch: pytest.MonkeyPatch) -> None:
    answers = [_dispatch(80.0, 20.0, -60.0),
               "economic dispatch did not solve: RunStatus.FAILED = 2", _dispatch(50.0, 0.0, 30.0)]
    answer = _study(monkeypatch, "opf_series", answers, load_profile=[1.0, 5.0, 0.5], step_min=30.0)
    first, second, third = answer["tables"]["steps"]
    assert first == {"step": 0, "solved": True, "load_mw": 100.0, "cost_usd_h": 1410.0,
                     "max_loading_pct": 100.0, "max_loading_key": "branch:1-3-1"}
    assert second == {"step": 1, "solved": False, "load_mw": 500.0, "cost_usd_h": None,
                      "max_loading_pct": None, "max_loading_key": None}
    assert third["cost_usd_h"] == 510.0 and third["max_loading_pct"] == 50.0
    assert answer["summary"] == {"cost_usd": 960.0, "not_solved": 1}
    assert answer["curves"]["dispatch"] == {
        "x": [0.0, 0.5, 1.0],
        "lines": {"gen:1-1": [80.0, None, 50.0], "gen:2-1": [20.0, None, 0.0]},
    }
    assert answer["curves"]["price"]["lines"]["bus:3"] == [50.0, None, 50.0]
    assert answer["notes"].count("a note") == 1


def test_an_engine_failure_that_is_no_infeasibility_is_not_hidden(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for routine, options in (("opf_series", {"load_profile": [1.0]}), ("uc", {"load_profile": [1.0]}),
                             ("sim", {"load_profile": [1.0] * 96})):
        with pytest.raises(SiennaError, match="MethodError"):
            _study(monkeypatch, routine, ["MethodError: no method matching f"], **options)


def test_a_day_is_read_by_stage(monkeypatch: pytest.MonkeyPatch) -> None:
    def rows(field: str, first: list[float], second: list[float]) -> list[dict[str, Any]]:
        return [{"name": "gen-1", "bus": 1, "id": "1", field: first},
                {"name": "gen-2", "bus": 2, "id": "2", field: second}]

    payload = {
        "status": "completed", "network_model": "copper_plate", "interval_minutes": 60,
        "stages": [
            {"name": "DA", "kind": "uc", "resolution_minutes": 60, "steps": 24, "horizon_hours": 24,
             "objective": 29600.0, "commitment": rows("on", [0.0, 1.0] + [0.0] * 22, [1.0] * 24),
             "dispatch": rows("p_mw", [0.0, 120.0] + [0.0] * 22, [40.0] * 24)},
            {"name": "RT", "kind": "dispatch", "resolution_minutes": 15, "steps": 96,
             "horizon_hours": 1, "objective": 29100.0,
             "dispatch": rows("p_mw", [float(k) for k in range(96)], [40.0] * 96)},
        ],
        "slacks": [], "notes": [],
    }
    answer = _study(monkeypatch, "sim", [payload], load_profile=[1.0] * 96)
    assert answer["summary"] == {"day_ahead_cost_usd": 29600.0, "real_time_cost_usd": 29100.0}
    rows_of = {(row["key"], row["hour"]): row for row in answer["tables"]["commitment"]}
    assert len(rows_of) == 3 * 24
    assert rows_of["gen:1-1", 1] == {"key": "gen:1-1", "hour": 1, "on": True, "p_mw": 120.0}
    assert rows_of["gen:2-2", 1] == {"key": "gen:2-2", "hour": 1, "on": False, "p_mw": 0.0}
    curve = answer["curves"]["real_time"]
    assert curve["x"][:3] == [0.0, 0.25, 0.5] and len(curve["x"]) == 96
    assert curve["lines"]["gen:1-1"][5] == 5.0
    failed = _study(monkeypatch, "sim", ["Model failed to initialize"], load_profile=[1.0] * 96)
    assert failed["converged"] is False and "limits of the case" in failed["status"]


def test_load_that_is_not_served_is_counted(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = {
        "status": "completed", "horizon_h": 1, "resolution_min": 30, "total_load_mw": [100.0, 100.0],
        "generators": [
            {"name": "gen-1", "bus": 1, "id": "1", "on": [True, True], "p_mw": [70.0, 60.0]},
            {"name": "gen-2", "bus": 2, "id": "2", "on": [False, True], "p_mw": [0.0, 40.0]},
        ],
        "cost": {"energy": 1.0, "startup": 2.0, "shutdown": 0.0, "fixed": 3.0, "total": 6.0}, "notes": [],
    }
    answer = _study(monkeypatch, "uc", [payload], load_profile=[1.0, 1.0], step_min=30.0)
    assert answer["summary"] == {"cost_usd": 6.0, "unserved_mwh": 15.0}
    assert answer["tables"]["units"][:2] == [
        {"key": "gen:1-1", "step": 0, "on": True, "p_mw": 70.0},
        {"key": "gen:1-1", "step": 1, "on": True, "p_mw": 60.0},
    ]
    assert answer["notes"] == [
        "The case gives gen:1-1, gen:2-1 no ramp rate up and no ramp rate down and no minimum "
        "time on and no minimum time off, so none holds there.",
        "Every unit is taken to be off before the first step, so one that runs in it pays its start.",
    ]
    failed = _study(monkeypatch, "uc", ["unit commitment did not build: FAILED"], load_profile=[9.0])
    assert failed["converged"] is False


def _with(edit: Any) -> dict[str, Any]:
    document = copy.deepcopy(_document())
    edit(document)
    return document


def _cost(kind: str, **curve: Any) -> Any:
    def edit(document: dict[str, Any]) -> None:
        document["generators"][1]["op"]["cost"] = {"kind": kind, **curve}

    return edit


def _shifter(document: dict[str, Any]) -> None:
    line = document["lines"].pop()
    line.pop("rate_a_mva")
    document["transformers"] = [{**line, "shift_deg": 5.0}]


@pytest.mark.parametrize(
    ("routine", "edit", "options", "message"),
    [
        ("uc", _cost("polynomial", coefficients=[0.1, 1.0, 0.0]), {}, "HiGHS.*gen:2-1"),
        ("sim", _cost("piecewise", points=[[0, 0], [10, 5]]), {}, "HiGHS.*gen:2-1"),
        ("opf_series", _cost("piecewise", points=[[0, 0], [10, 50], [20, 60]]), {}, "gen:2-1 falls"),
        ("opf_series", _cost("polynomial", coefficients=[1.0, 0.0, 0.0, 0.0]), {}, "degree 3"),
        ("uc", lambda d: d["generators"][1]["op"].update(cost=None), {}, "missing on gen:2-1"),
        ("sim", lambda d: d["generators"][1]["op"].update(p_max_mw=None), {}, "missing on gen:2-1"),
        ("opf_series", lambda d: d["generators"][1].update(op=None), {}, "missing on gen:2-1"),
        ("opf_series", _shifter, {}, "phase-shifting.*branch:2-3-1"),
        ("sim", _shifter, {"network_model": "ptdf"}, "phase-shifting.*branch:2-3-1"),
        ("uc", lambda d: [u.update(in_service=False) for u in d["generators"]], {}, "no generator"),
        ("opf_series", lambda d: d["buses"][0].update(v_max_pu=None), {"network_model": "ac"},
         "voltage limits for bus:1, .*not from the request"),
    ],
)
def test_refusals_by_name(
    monkeypatch: pytest.MonkeyPatch, routine: str, edit: Any, options: dict[str, Any], message: str
) -> None:
    profile = [1.0] * (96 if routine == "sim" else 1)
    with pytest.raises(ElementValidationError, match=message):
        _study(monkeypatch, routine, [], _with(edit), load_profile=profile, **options)


@pytest.mark.parametrize(
    ("routine", "options", "message"),
    [
        ("sim", {"load_profile": [1.0] * 95}, "96 values"),
        ("sim", {"load_profile": [0.0] * 96}, "all zero"),
        ("uc", {"load_profile": [1.0, 0.0]}, "zero factor"),
        ("uc", {"load_profile": [1.0], "step_min": 20.0}, "step_min"),
        ("uc", {"load_profile": [1.0], "step_min": 30.0}, "whole-hour horizon"),
    ],
)
def test_requests_it_cannot_take(
    monkeypatch: pytest.MonkeyPatch, routine: str, options: dict[str, Any], message: str
) -> None:
    with pytest.raises(ElementValidationError, match=message):
        _study(monkeypatch, routine, [], **options)


def test_a_unit_the_answer_leaves_out_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = _dispatch(80.0, 20.0, 60.0)
    payload["generators"].pop()
    with pytest.raises(ElementValidationError, match="no model for.*gen:2-1"):
        _study(monkeypatch, "opf_series", [payload], load_profile=[1.0])


# ---- with Julia ------------------------------------------------------------


@pytest.fixture(scope="module")
def julia(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Any]:
    """Opens a case by its text, every one on the one Julia of the process."""
    from tensa.engines.registry import engine_unavailable_reason
    from tensa.engines.sienna.state import SiennaState

    if (reason := engine_unavailable_reason("sienna")) is not None:
        pytest.skip(reason)
    folder = tmp_path_factory.mktemp("operations")
    opened: list[SiennaState] = []

    def load(text: str) -> SiennaState:
        name = f"case{len(opened)}"
        (folder / f"{name}.m").write_text(text, encoding="utf-8")
        bridge = {"bridge": opened[0]._require_bridge()} if opened else {}
        state = SiennaState(workspace=str(folder), session_id=name, owner_pid=None, **bridge)
        state.load_case(folder / f"{name}.m")
        opened.append(state)
        return state

    yield load


def _real(state: Any, routine: str, **options: Any) -> dict[str, Any]:
    return run_routine("sienna", state, {"routine": routine, "options": options})


@pytest.mark.sienna
def test_dispatch_by_hand(julia: Any) -> None:
    """The line 1-3 carries (2 A + B) / 3 and is full at A = 80 MW, B = 20 MW. One MW more at bus
    3 takes two more of B and one less of A: 2 * 30 - 13.2 = 46.8 $/MWh. At 60 MW A is alone."""
    state = julia(CURVED)
    before = state.topology()
    answer = _real(state, "opf_series", load_profile=[1.0, 0.6, 5.0])
    first, second, third = answer["tables"]["steps"]
    assert first["cost_usd_h"] == pytest.approx(0.02 * 6400 + 800 + 7 + 600 + 3, abs=1e-3)
    assert (first["max_loading_key"], first["max_loading_pct"]) == (
        "branch:1-3-1", pytest.approx(100.0, abs=1e-4))
    assert second["cost_usd_h"] == pytest.approx(0.02 * 3600 + 600 + 7 + 3, abs=1e-3)
    assert second["max_loading_pct"] == pytest.approx(100.0 * 40.0 / 60.0, abs=1e-4)
    assert third["solved"] is False
    lines = answer["curves"]["dispatch"]["lines"]
    assert lines["gen:1-1"][:2] == pytest.approx([80.0, 60.0], abs=1e-4)
    assert lines["gen:2-1"][:2] == pytest.approx([20.0, 0.0], abs=1e-4)
    prices = answer["curves"]["price"]["lines"]
    assert [prices[f"bus:{n}"][0] for n in (1, 2, 3)] == pytest.approx([13.2, 30.0, 46.8], abs=1e-4)
    assert [prices[f"bus:{n}"][1] for n in (1, 2, 3)] == pytest.approx([12.4] * 3, abs=1e-4)
    assert state.topology() == before


@pytest.mark.sienna
def test_the_ac_dispatch_keeps_its_equations(julia: Any) -> None:
    """Without resistance nothing is lost, so the units give the load, and the line is held to
    60 MVA at the end that carries more."""
    answer = _real(julia(CURVED), "opf_series", load_profile=[1.0], network_model="ac")
    step = answer["tables"]["steps"][0]
    lines = answer["curves"]["dispatch"]["lines"]
    a_mw, b_mw = lines["gen:1-1"][0], lines["gen:2-1"][0]
    assert a_mw + b_mw == pytest.approx(100.0, abs=1e-4)
    assert step["cost_usd_h"] == pytest.approx(0.02 * a_mw**2 + 10 * a_mw + 7 + 30 * b_mw + 3)
    assert step["max_loading_pct"] == pytest.approx(100.0, abs=1e-3)
    prices = answer["curves"]["price"]["lines"]
    assert prices["bus:1"][0] == pytest.approx(0.04 * a_mw + 10.0, abs=1e-3)
    assert prices["bus:2"][0] == pytest.approx(30.0, abs=1e-3)


@pytest.mark.sienna
def test_a_piecewise_cost(julia: Any) -> None:
    """A costs 100 $/h plus 10 $/MWh up to 100 MW, B 30: the dispatch of the case above."""
    answer = _real(julia(BENT), "opf_series", load_profile=[1.0])
    assert answer["summary"]["cost_usd"] == pytest.approx(900.0 + 603.0, abs=1e-3)


@pytest.mark.sienna
def test_commitment_by_hand(julia: Any) -> None:
    """The loads are 40, 120, 150 and 40 MW. A cannot run at 40, so it starts for the middle
    hours: energy 1200 + 1200 + 1500 + 1200, the constant terms 3 + 7 + 7 + 3, 500 to start."""
    state = julia(STRAIGHT + LABELS)
    answer = _real(state, "uc", load_profile=[0.4, 1.2, 1.5, 0.4], network_model="copper_plate")
    assert answer["summary"] == {"cost_usd": pytest.approx(5620.0, abs=1e-3), "unserved_mwh": 0.0}
    on = {key: [row["on"] for row in answer["tables"]["units"] if row["key"] == key]
          for key in ("gen:1-1", "gen:2-1", "gen:2-2")}
    assert on == {"gen:1-1": [False, True, True, False], "gen:2-1": [True, False, False, True],
                  "gen:2-2": [False] * 4}
    assert _real(state, "uc", load_profile=[0.4, 5.0])["converged"] is False


@pytest.mark.sienna
def test_a_day_by_hand(julia: Any) -> None:
    """The same loads, then 40 MW until two hours before midnight and none after. The energy is
    20 hours of B at 40 MW and A at 120 and 150; B has 20 hours of its constant term."""
    state = julia(STRAIGHT)
    profile = [0.4] * 4 + [1.2] * 4 + [1.5] * 4 + [0.4] * 76 + [0.0] * 8
    answer = _real(state, "sim", load_profile=profile)
    energy = 20 * 40 * 30.0 + 10 * 270.0
    assert answer["summary"]["real_time_cost_usd"] == pytest.approx(energy, abs=1e-2)
    assert answer["summary"]["day_ahead_cost_usd"] == pytest.approx(energy + 500 + 14 + 60, abs=1e-2)
    curve = answer["curves"]["real_time"]
    assert curve["x"][-1] == 23.75
    assert curve["lines"]["gen:1-1"] == pytest.approx([0] * 4 + [120] * 4 + [150] * 4 + [0] * 84,
                                                      abs=1e-3)
    late = _real(state, "sim", load_profile=[1.0] * 90 + [5.0] * 6)
    assert late["converged"] is False
