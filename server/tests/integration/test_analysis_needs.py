"""Each need of an analysis, on a system that lacks exactly that: told, filled in and run.

A scenario takes one thing away from a system that has all of them. The listing has to name it
and nothing else. The engines it says are waiting have to refuse the system themselves, which is
asked of them with the check of the server turned off, so the rules cannot say more than the
engines' code does. Then the values go in through the route that takes them, and every engine
that has the analysis and is installed here has to run it.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tensa.api.app import make_app
from tensa.api.routes import analyses as analyses_routes
from tensa.engines.case_doc import CaseDocument
from tensa.engines.language.workbook import write_workbook
from tests._bare_cases import (
    whole_case,
    with_operation_of,
    with_values,
    without_cost,
    without_machine,
)

pytestmark = pytest.mark.integration

_SEQUENCE = {
    "line_r0_r1": 3.0, "line_x0_x1": 3.0, "line_b0_b1": 0.6, "transformer_connection": "YNyn",
    "transformer_x0_x1": 0.9, "machine_x2_x1": 1.0, "machine_x0_x1": 0.5,
}  # fmt: skip
_AREAS = {"from_area": 1, "to_area": 2}
_PROFILE = {"load_profile": [0.9, 1.0]}
_DAY = {"load_profile": [0.8, 1.0, 0.9, 0.7]}
_MACHINE = {"GENCLS.M": 6.0, "GENCLS.xd1": 0.3}
_REACTANCE = {"x_subtransient_pu": 0.2}
_LIMITS = {"p_min_mw": 0.0, "p_max_mw": 60.0}
_VOLTAGES = {"v_min_pu": 0.92, "v_max_pu": 1.08}


@dataclass(frozen=True)
class Scenario:
    """One thing taken away, and one analysis that waits for it.

    ``waits`` are the engines the listing says wait for it, empty for all of them. ``rows`` are
    the options whose rows are asked of the case.
    """

    need: str
    routine: str
    take: Callable[[CaseDocument], CaseDocument]
    fill: Mapping[str, Mapping[str, Any]]
    options: Mapping[str, Any] = field(default_factory=dict)
    rows: tuple[str, ...] = ()
    waits: tuple[str, ...] = ()
    when: str = ""
    machines: bool = False
    #: Needs told beside it, since the same data is behind both.
    beside: tuple[str, ...] = ()
    #: Engines that answer all the same: with a value of their own that nobody gave, or with
    #: nothing in the answer. It is why the server asks before any of them starts.
    guess: tuple[str, ...] = ()


def _values(values: Mapping[str, Mapping[str, Any]]) -> Callable[[CaseDocument], CaseDocument]:
    return lambda document: with_values(document, values)


def _unrated(document: CaseDocument) -> CaseDocument:
    branches = [branch.key for branch in (*document.lines, *document.transformers)]
    return with_values(document, {key: {"rate_a_mva": None} for key in branches})


def _no_reactances(document: CaseDocument) -> CaseDocument:
    return with_values(document, {unit.key: {"x_subtransient_pu": None} for unit in document.generators})


def _each(keys: str, values: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return dict.fromkeys(keys.split(), values)


def _no_machine(*units: str) -> Callable[[CaseDocument], CaseDocument]:
    """The case without the machines of ``units``, and without the unit that is out of service.

    A .dyr file has no place for a machine out of service, and PowerSystems stops on a bus where
    one unit has a record there and another has none.
    """

    def take(document: CaseDocument) -> CaseDocument:
        left = without_machine(document, *units, "gen:2-2")
        return left.model_copy(update={"generators": [unit for unit in left.generators if unit.key != "gen:2-2"]})

    return take


_UNITS = "gen:1-1 gen:2-1"
_BUSES = "bus:1 bus:2 bus:3 bus:4"
_no_cost = lambda document: without_cost(document, *_UNITS.split())  # noqa: E731
_no_limits = lambda document: with_operation_of(  # noqa: E731
    with_operation_of(document, "gen:1-1", p_min_mw=None, p_max_mw=None), "gen:2-1", p_max_mw=None
)
_TWO_COSTS = {"gen:1-1": {"cost_c1": 21.0}, "gen:2-1": {"cost_c1": 34.0, "cost_c2": 0.01}}
_TWO_LINEAR = {"gen:1-1": {"cost_c1": 21.0}, "gen:2-1": {"cost_c1": 34.0}}
_TWO_LIMITS = {"gen:1-1": _LIMITS, "gen:2-1": {"p_max_mw": 50.0}}
_RATED = {"branch:1-2-1": {"rate_a_mva": 60.0}, "branch:3-4-1": {"rate_a_mva": 45.0}}
_no_reference = _values({"bus:1": {"type": "pv"}})
_one_area = _values(_each(_BUSES, {"area": 7}))
_TWO_AREAS = {**_each("bus:1", {"area": 1}), **_each("bus:2 bus:3 bus:4", {"area": 2})}

SCENARIOS: tuple[Scenario, ...] = (
    # The network.
    Scenario("reference", "pflow", _no_reference, {"bus:2": {"type": "ref"}}, guess=("sienna", "veragrid")),
    Scenario("reference", "dcpf", _no_reference, {"bus:1": {"type": "ref"}}, guess=("sienna", "veragrid")),
    Scenario("branch-reactance", "dcpf", _values({"branch:1-3-1": {"x_pu": None}}), {"branch:1-3-1": {"x_pu": 0.09}}),
    # Dispatch. The MATPOWER file two engines read has no way to leave a limit out, so they are
    # given 0 and 9999 MW, and VeraGrid has a cost of its own for a unit that has none.
    Scenario("cost", "opf", _no_cost, _TWO_COSTS, guess=("veragrid",)),
    Scenario("active-limits", "opf", _no_limits, _TWO_LIMITS, guess=("sienna", "veragrid")),
    Scenario("voltage-limits", "opf", _values(_each("bus:3 bus:4", {"v_min_pu": None})),
             _each("bus:3 bus:4", {"v_min_pu": 0.9}), {"network_model": "ac"}, when="with an AC network"),
    Scenario("cost", "opf_series", _no_cost, _TWO_LINEAR, _PROFILE),
    Scenario("cost", "uc", _no_cost, _TWO_LINEAR, _DAY),
    Scenario("active-limits", "uc", _no_limits, _TWO_LIMITS, _DAY, guess=("sienna",)),
    Scenario("cost", "sddp", _no_cost, _TWO_LINEAR, _DAY, ("storage",)),
    Scenario("cost", "switching", _no_cost, _TWO_LINEAR),
    Scenario("nonzero-reactance", "switching", _values({"branch:1-3-1": {"x_pu": 0.0}}),
             {"branch:1-3-1": {"x_pu": 0.09}}),
    Scenario("active-limits", "storage_dispatch", _no_limits, _TWO_LIMITS, _DAY, ("storage",)),
    Scenario("active-limits", "opf_aims", _no_limits, _TWO_LIMITS),
    Scenario("cost", "opf_aims", _no_cost, _TWO_LINEAR, {"aim": "cost"}, when="for the least cost"),
    Scenario("rating", "opf_aims", _unrated, _RATED, {"aim": "loading"}, when="for the least loading"),
    Scenario("setpoint", "opf_aims", _values(_each(_UNITS, {"v_set_pu": None})), {"gen:2-1": {"v_set_pu": 1.01}},
             {"aim": "voltage_error"}, when="for the least voltage error"),
    Scenario("active-limits", "expansion", _no_limits, _TWO_LIMITS, rows=("candidates",)),
    # Faults.
    Scenario("machine-reactance", "short_circuit", _no_reactances, {"gen:1-1": _REACTANCE}),
    Scenario("bus-voltage", "short_circuit", _values({"bus:3": {"vn_kv": None}}), {"bus:3": {"vn_kv": 110.0}},
             waits=("pandapower",)),
    Scenario("rated-power-factor", "short_circuit",
             lambda document: with_operation_of(document, "gen:1-1", p_max_mw=95.0),
             {"gen:1-1": {"p_max_mw": 68.0}}, waits=("pandapower",),
             when="unless a rated power factor is given with the run"),
    Scenario("machine-reactance", "unbalanced_fault", _no_reactances, _each(_UNITS, _REACTANCE), _SEQUENCE),
    Scenario("machine-reactance", "pflow_3ph", _no_reactances, _each(_UNITS, _REACTANCE), _SEQUENCE,
             ("load_shares",)),
    Scenario("machine-reactance", "harmonics", _no_reactances, _each(_UNITS, _REACTANCE), _SEQUENCE, ("sources",)),
    Scenario("machine-reactance", "protection", _no_reactances, _each(_UNITS, _REACTANCE),
             {"fault_bus": "bus:3"}, ("relays",)),
    Scenario("machine-reactance", "protection_sequence", _no_reactances, _each(_UNITS, _REACTANCE),
             {"fault_bus": "bus:3"}, ("relays",)),
    # Dynamics.
    Scenario("machine", "eig", _no_machine("gen:1-1", "gen:2-1"),
             _each(_UNITS, _MACHINE), machines=True, beside=("every-machine",), guess=("andes",)),
    Scenario("every-machine", "eig", _no_machine("gen:2-1"), {"gen:2-1": _MACHINE},
             machines=True, waits=("veragrid",)),
    Scenario("every-machine", "tds", _no_machine("gen:2-1"), {"gen:2-1": _MACHINE},
             {"t_end": 0.5}, machines=True, waits=("veragrid",)),
    Scenario("every-machine", "ring_down", lambda d: without_machine(d, "gen:2-1"), {"gen:2-1": _MACHINE},
             {"load": "load:3-1"}, machines=True),
    Scenario("load", "ring_down", _values(_each("load:3-1 load:4-1", {"p_mw": 0.0, "q_mvar": 0.0})),
             {"load:3-1": {"p_mw": 30.0, "q_mvar": 8.0}}, {"load": "load:3-1"}, machines=True),
    Scenario("every-reactance", "emt_eig", _values({"gen:2-1": {"x_subtransient_pu": None}}),
             {"gen:2-1": _REACTANCE}, _SEQUENCE),
    Scenario("positive-reactance", "emt_eig", _values({"branch:1-2-2": {"x_pu": -0.02}}),
             {"branch:1-2-2": {"x_pu": 0.07}}, _SEQUENCE),
    # Limits and transfers. With no rating these run and find that nothing is overloaded.
    Scenario("rating", "contingency", _unrated, _RATED, guess=("sienna", "pandapower", "veragrid")),
    Scenario("rating", "cascade", _unrated, _RATED, {"outages": ["branch:1-3-1"]}, guess=("veragrid",)),
    Scenario("rating", "nodal_capacity", _unrated, _RATED, guess=("veragrid",)),
    Scenario("area", "transfer_capacity", _one_area, _TWO_AREAS, _AREAS),
    Scenario("rating", "transfer_capacity", _unrated, _RATED, _AREAS, guess=("veragrid",)),
    Scenario("area-generation", "transfer_capacity",
             _values({"gen:2-1": {"p_mw": 0.0}}),
             {"gen:2-1": {"p_mw": 25.0}}, _AREAS),
    Scenario("active-limits", "optimal_transfer_capacity", _no_limits, _TWO_LIMITS, _AREAS,
             when="for the generators of the two areas"),
    Scenario("active-maximum", "reliability", _no_limits, {"gen:1-1": {"p_max_mw": 60.0}, "gen:2-1": {"p_max_mw": 50.0}},
             {"generator_mttf_h": 1200.0, "generator_mttr_h": 50.0, "branch_mttf_h": 20000.0,
              "branch_mttr_h": 10.0, "samples": 100}, when="for the study of generation adequacy"),
    # Conductors.
    Scenario("line-resistance", "line_temperature",
             _values({key: {"r_pu": 0.0} for key in ("branch:1-2-1", "branch:1-2-2", "branch:1-3-1", "branch:2-3-1")}),
             {"branch:1-2-1": {"r_pu": 0.01}, "branch:1-2-2": {"r_pu": 0.012}, "branch:1-3-1": {"r_pu": 0.02},
              "branch:2-3-1": {"r_pu": 0.015}},
             {"air_celsius": 40.0, "wind_m_s": 0.61, "wind_angle_deg": 90.0, "sun_w_m2": 1000.0}, ("lines",),
             when="for the lines that are studied"),
    Scenario("rating", "line_temperature", _unrated, _each("branch:1-2-1 branch:1-2-2 branch:1-3-1 branch:2-3-1",
             {"rate_a_mva": 60.0}), {"air_celsius": 40.0, "model": "rated_rise"}, ("lines",),
             when="for the temperature rise at the rating"),
)  # fmt: skip


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    workspace = tmp_path_factory.mktemp("needs") / "workspace"
    workspace.mkdir(mode=0o700)
    app = make_app(
        workspace=workspace,
        bind_host="127.0.0.1",
        bind_port=8000,
        extra_allowed_hosts=frozenset({"testserver"}),
        extra_allowed_origins=frozenset({"http://testserver"}),
    )
    app.state.test_workspace = workspace
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def session(client: TestClient) -> Iterator[str]:
    """One session for all the scenarios, so that each engine starts once."""
    answer = client.post("/api/sessions", json={"engine": "andes"})
    assert answer.status_code == 201, answer.text
    yield answer.json()["session_id"]
    client.delete(f"/api/sessions/{answer.json()['session_id']}")


def open_case(client: TestClient, session: str, document: CaseDocument) -> None:
    """Open ``document`` in the session, from a workbook as a person would send it."""
    path = Path(client.app.state.test_workspace) / "system.xlsx"  # type: ignore[attr-defined]
    write_workbook(document, path)
    loaded = client.post(f"/api/sessions/{session}/case", json={"primary_path": path.name})
    assert loaded.status_code == 200, loaded.text


def entry_of(client: TestClient, session: str, routine: str) -> dict[str, Any]:
    answer = client.get(f"/api/sessions/{session}/analyses", params={"routine": routine})
    assert answer.status_code == 200, answer.text
    (entry,) = answer.json()["analyses"]
    return dict(entry)


def _options(client: TestClient, session: str, scenario: Scenario) -> dict[str, Any]:
    options = dict(scenario.options)
    for name in scenario.rows:
        answer = client.post(
            f"/api/sessions/{session}/analyses/rows",
            json={"routine": scenario.routine, "option": name, "keys": None},
        )
        assert answer.status_code == 200, answer.text
        rows = [{k: v for k, v in row.items() if v is not None} for row in answer.json()["rows"]]
        if scenario.options.get("model") == "rated_rise":
            rows = [row | {"rated_rise_k": 35.0} for row in rows]
        options[name] = rows[:2]
    return options


def _run(
    client: TestClient,
    session: str,
    routine: str,
    engines: list[str],
    options: Mapping[str, Any],
    *,
    refusal: bool = False,
) -> dict[str, dict[str, Any]]:
    """What each engine answered. With ``refusal``, a request refused as a whole has no answers."""
    answer = client.post(
        f"/api/sessions/{session}/analyses",
        json={"routine": routine, "engines": engines, "options": dict(options)},
    )
    if refusal and answer.status_code != 200:
        return {}
    assert answer.status_code == 200, answer.text
    return {row["engine"]: row for row in answer.json()["outcomes"]}


def _ids(entry: Mapping[str, Any], part: str) -> set[str]:
    return {item["id"] for item in entry[part]}


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: f"{s.routine}-{s.need}")
def test_what_is_missing_is_told_filled_in_and_then_it_runs(
    client: TestClient, session: str, monkeypatch: pytest.MonkeyPatch, scenario: Scenario
) -> None:
    document = scenario.take(whole_case(machines=scenario.machines))
    optional = bool(scenario.waits or scenario.when)
    open_case(client, session, document)
    entry = entry_of(client, session, scenario.routine)
    here = [engine["engine"] for engine in entry["engines"] if engine["available"]]
    if not here:
        pytest.skip("no engine of this analysis is installed here")
    told = {item["id"]: item for item in (*entry["missing"], *entry["conditional"])}
    assert set(told) == {scenario.need, *scenario.beside}
    need = told[scenario.need]
    assert entry["ready"] is optional
    assert tuple(need["engines"]) == scenario.waits
    assert need["when"] == scenario.when
    assert need["count"] == len(need["places"]) >= need["values"] > 0

    options = {} if scenario.rows else _options(client, session, scenario)
    if not optional:
        refused = client.post(
            f"/api/sessions/{session}/analyses",
            json={"routine": scenario.routine, "engines": here, "options": dict(scenario.options) | {
                name: [] for name in scenario.rows
            }},
        )
        assert refused.status_code == 422, refused.text
    waiting = [engine for engine in here if not scenario.waits or engine in scenario.waits]
    if waiting and not scenario.rows:
        # Without the check of the server: the engines refuse it themselves.
        real = analyses_routes.readiness
        with monkeypatch.context() as patched:
            patched.setattr(
                analyses_routes, "readiness",
                lambda case: [replace(row, ready=True, missing=()) for row in real(case)],
            )
            without = _run(client, session, scenario.routine, waiting, options, refusal=True)
        ran_anyway = {name for name, row in without.items() if row["ran"]}
        assert ran_anyway == {engine for engine in scenario.guess if engine in waiting}

    places = {(place["key"], place["field"]) for place in need["places"]}
    filled = client.post(
        f"/api/sessions/{session}/analyses/fill",
        json={"values": scenario.fill, "routine": scenario.routine},
    )
    assert filled.status_code == 200, filled.text
    optional_fields = {"cost_c2", "q_mvar"}
    assert {
        (key, name) for key, given in scenario.fill.items() for name in given if name not in optional_fields
    } <= places
    (after,) = filled.json()["readiness"]["analyses"]
    assert after["ready"], after["missing"]
    assert not _ids(after, "missing") | _ids(after, "conditional")

    ran = _run(client, session, scenario.routine, here, _options(client, session, scenario))
    problems = {name: (row["problem"], row["notes"]) for name, row in ran.items() if not row["ran"]}
    assert problems == {}
