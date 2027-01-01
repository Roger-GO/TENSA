"""The analyses API against the real application and real engine workers."""

from __future__ import annotations

import asyncio
import importlib.util
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tensa.api.app import make_app
from tensa.api.routes import analyses as analyses_routes
from tensa.core.examples import _andes_cases_dir
from tensa.core.session import SessionManager, WorkerError
from tensa.engines.analyses import ANALYSES
from tests._engines import needs

pytestmark = pytest.mark.integration

_ENGINES = ("andes", "pandapower", "veragrid")


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    cases = _andes_cases_dir()
    assert cases is not None
    workspace = tmp_path_factory.mktemp("analyses-api") / "workspace"
    workspace.mkdir(mode=0o700)
    for folder, names in (
        ("ieee14", ("ieee14.raw", "ieee14.dyr")),
        ("kundur", ("kundur.raw", "kundur_gencls.dyr")),
        ("ieee14", ("ieee14_full.xlsx",)),
        ("wscc9", ("wscc9.xlsx",)),
        ("ieee39", ("ieee39_full.xlsx",)),
    ):
        for name in names:
            (workspace / name).write_bytes((cases / folder / name).read_bytes())
    app = make_app(
        workspace=workspace,
        bind_host="127.0.0.1",
        bind_port=8000,
        extra_allowed_hosts=frozenset({"testserver"}),
        extra_allowed_origins=frozenset({"http://testserver", "http://localhost"}),
    )
    with TestClient(app) as test_client:
        yield test_client


@contextmanager
def _session(
    client: TestClient, raw: str = "ieee14.raw", dyr: str | None = None
) -> Iterator[str]:
    response = client.post("/api/sessions")
    assert response.status_code == 201, response.text
    session_id = response.json()["session_id"]
    try:
        body: dict[str, Any] = {"primary_path": raw}
        if dyr is not None:
            body["addfiles"] = [dyr]
        loaded = client.post(f"/api/sessions/{session_id}/case", json=body)
        assert loaded.status_code == 200, loaded.text
        yield session_id
    finally:
        client.delete(f"/api/sessions/{session_id}")


def _all_ran(outcomes: list[dict[str, Any]]) -> None:
    problems = [(row["engine"], row["problem"], row["notes"]) for row in outcomes if not row["ran"]]
    assert problems == []


def _run(
    client: TestClient,
    session_id: str,
    routine: str,
    engines: list[str],
    **extra: Any,
) -> Any:
    response = client.post(
        f"/api/sessions/{session_id}/analyses",
        json={"routine": routine, "engines": engines, **extra},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _listing(client: TestClient, session_id: str) -> dict[str, Any]:
    response = client.get(f"/api/sessions/{session_id}/analyses")
    assert response.status_code == 200, response.text
    return {row["routine"]: row for row in response.json()["analyses"]}


def _voltages(outcome: dict[str, Any]) -> dict[str, float]:
    return {
        row["key"]: row["v_pu"]
        for row in outcome["document"]["tables"]["pflow"]["buses"]
    }


def _angles(outcome: dict[str, Any]) -> dict[str, float]:
    return {
        row["key"]: row["angle_rad"]
        for row in outcome["document"]["tables"]["pflow"]["buses"]
    }


def test_readiness_without_a_case_and_with_and_without_dynamics(
    client: TestClient,
) -> None:
    created = client.post("/api/sessions")
    assert created.status_code == 201, created.text
    bare = created.json()["session_id"]
    try:
        response = client.get(f"/api/sessions/{bare}/analyses")
        assert response.status_code == 409, response.text
    finally:
        client.delete(f"/api/sessions/{bare}")

    with _session(client) as session_id:
        listing = _listing(client, session_id)
        assert listing["pflow"]["ready"] is True
        assert listing["eig"]["ready"] is False
        assert [row["need"] for row in listing["eig"]["missing"]] == ["dynamics"]
        assert ".dyr" in listing["eig"]["missing"][0]["detail"]
        costs = client.post(
            f"/api/sessions/{session_id}/analyses",
            json={"routine": "opf", "engines": ["pandapower"]},
        )
        assert costs.status_code == 422, costs.text
        assert any(row["need"] == "costs" for row in costs.json()["missing"])

    with _session(client, dyr="ieee14.dyr") as session_id:
        listing = _listing(client, session_id)
        assert listing["eig"]["ready"] is True
        assert listing["tds"]["ready"] is True
        assert listing["short_circuit"]["ready"] is True


@needs("pandapower", "veragrid")
@pytest.mark.parametrize("case", ["ieee14_full.xlsx", "wscc9.xlsx", "ieee39_full.xlsx"])
def test_a_workbook_has_every_element_in_every_engine(client: TestClient, case: str) -> None:
    """A workbook has no circuit numbers, and its branches run either way between two buses."""
    with _session(client, case) as session_id:
        answer = _run(client, session_id, "pflow", list(_ENGINES))
        _all_ran(answer["outcomes"])
        for comparison in answer["comparisons"]:
            assert not any(comparison["power_flow"]["unmatched"].values())
            assert comparison["power_flow"]["rows"]
            assert all(
                row["within_tolerance"] is not False for row in comparison["power_flow"]["rows"]
            )


@needs("pandapower", "veragrid")
def test_pflow_agrees_edits_reload_and_home_session_stays_usable(
    client: TestClient,
) -> None:
    with _session(client) as session_id:
        first = _run(client, session_id, "pflow", list(_ENGINES))
        assert [row["engine"] for row in first["outcomes"]] == list(_ENGINES)
        _all_ran(first["outcomes"])
        reference = _voltages(first["outcomes"][0])
        for outcome in first["outcomes"][1:]:
            other = _voltages(outcome)
            assert other.keys() == reference.keys()
            assert max(abs(other[key] - reference[key]) for key in reference) < 1e-5
        assert len(first["comparisons"]) == 2
        for comparison in first["comparisons"]:
            assert comparison["power_flow"]["rows"]
            assert all(
                row["within_tolerance"] is not False
                for row in comparison["power_flow"]["rows"]
            )

        manager = client.app.state.session_manager
        assert isinstance(manager, SessionManager)
        # IEEE 14's first PQ is the 21.7 MW load at bus 2 on a 100 MVA base.
        # TestClient runs the application in its own portal; ask that portal to
        # drive the same async manager the routes use.
        edited = client.portal.call(
            manager.invoke,
            session_id,
            "edit_element",
            {"model": "PQ", "idx": "PQ_1", "params": {"p0": 0.217 * 1.01}},
        )
        assert edited is not None
        disturbance = client.portal.call(
            manager.invoke,
            session_id,
            "add_disturbance",
            {"spec": {"kind": "toggle", "model": "Line", "dev_idx": "Line_1", "t": 0.1}},
        )
        assert disturbance is not None

        original_invoke = manager.invoke
        loads: list[str] = []

        async def counting_invoke(
            sid: str,
            op: str,
            args: dict[str, Any] | None = None,
            **kwargs: Any,
        ) -> Any:
            if op == "load_exchange":
                loads.append(sid)
            return await original_invoke(sid, op, args, **kwargs)

        manager.invoke = counting_invoke  # type: ignore[method-assign]
        try:
            changed = _run(client, session_id, "pflow", list(_ENGINES))
            assert len(loads) == 2
            loads.clear()
            again = _run(client, session_id, "pflow", list(_ENGINES))
            assert loads == []
        finally:
            manager.invoke = original_invoke  # type: ignore[method-assign]

        for before, after in zip(first["outcomes"], changed["outcomes"], strict=True):
            old_angles = _angles(before)
            new_angles = _angles(after)
            assert abs(new_angles["bus:2"] - old_angles["bus:2"]) > 1e-6
        assert all(row["ran"] for row in again["outcomes"])


@needs("veragrid")
def test_eigenvalues_and_short_time_domain_on_two_engines(client: TestClient) -> None:
    with _session(client, "kundur.raw", "kundur_gencls.dyr") as session_id:
        eig = _run(client, session_id, "eig", ["andes", "veragrid"])
        _all_ran(eig["outcomes"])
        assert eig["outcomes"][0]["document"]["tables"]["eig"]["eigenvalues"]
        assert eig["outcomes"][1]["document"]["tables"]["eig"]["eigenvalues"]
        assert eig["comparisons"][0]["eigenvalues"]
        assert all(
            pair["within_tolerance"] for pair in eig["comparisons"][0]["eigenvalues"]
        )

        tds = _run(
            client,
            session_id,
            "tds",
            ["andes", "veragrid"],
            options={"t_end": 0.5, "step": 1 / 120},
            disturbances=[
                {
                    "kind": "bus_fault",
                    "bus": "bus:8",
                    "t_on": 0.1,
                    "t_clear": 0.2,
                    "r_pu": 0.0,
                    "x_pu": 0.0001,
                }
            ],
        )
        _all_ran(tds["outcomes"])
        for outcome in tds["outcomes"]:
            assert outcome["document"]["series"]
            assert max(series["t"][-1] for series in outcome["document"]["series"]) >= 0.49
        assert tds["comparisons"][0]["series"]


def test_a_run_that_does_not_get_through_says_why_first(client: TestClient) -> None:
    # A bus at zero volts for seconds, which no machine of the case rides through.
    fault = {"kind": "bus_fault", "bus": "bus:8", "t_on": 0.1, "t_clear": 4.1, "r_pu": 0.0, "x_pu": 0.0001}
    with _session(client, "kundur.raw", "kundur_gencls.dyr") as session_id:
        answer = _run(client, session_id, "tds", ["andes"], options={"t_end": 5.0}, disturbances=[fault])
    (outcome,) = answer["outcomes"]
    assert outcome["ran"]
    assert outcome["document"]["status"] == "failed"
    assert outcome["notes"][0].startswith("The machines fell out of step: at t = "), outcome["notes"]


def _series(outcome: dict[str, Any], quantity: str, of: str) -> tuple[list[float], list[float]]:
    row = next(
        item
        for item in outcome["document"]["series"]
        if item["quantity"] == quantity and item["of"] == of
    )
    return row["t"], row["y"]


def test_a_run_goes_through_what_acts_in_the_open_case_and_nothing_else(client: TestClient) -> None:
    """The case's .dyr opens and closes branch 1-2; the session adds a fault."""
    with _session(client, dyr="ieee14.dyr") as session_id:
        # A power flow first: it closes the side System to disturbances.
        assert _run(client, session_id, "pflow", ["andes"])["outcomes"][0]["ran"]
        added = client.post(
            f"/api/sessions/{session_id}/disturbances",
            json={
                "disturbances": [
                    {"kind": "fault", "bus_idx": 4, "tf": 0.2, "tc": 0.25, "xf": 0.05, "rf": 0.0}
                ]
            },
        )
        assert added.status_code == 200, added.text
        options = {"t_end": 1.5, "step": 1 / 120}
        own = _run(client, session_id, "tds", ["andes"], options=options)["outcomes"][0]
        assert own["ran"], own
        told = own["document"]["study"]["disturbances"]
        assert [(row["kind"], row.get("t", row.get("t_on"))) for row in told] == [
            ("bus_fault", 0.2),
            ("branch_trip", 1.0),
            ("branch_close", 1.1),
        ]
        assert told[0]["bus"] == "bus:4" and told[0]["x_pu"] == 0.05
        t, v = _series(own, "voltage", "bus:4")
        steady = v[0]
        assert min(y for x, y in zip(t, v, strict=True) if 0.2 < x < 0.25) < 0.8 * steady

        # An empty list is a run in which nothing happens, whatever the file holds.
        still = _run(client, session_id, "tds", ["andes"], options=options, disturbances=[])
        t, v = _series(still["outcomes"][0], "voltage", "bus:4")
        assert max(v) - min(v) < 1e-6


@pytest.mark.parametrize("load_model", ["impedance", "power"])
def test_a_load_step_draws_the_power_it_names(client: TestClient, load_model: str) -> None:
    """The step's power is what the load draws at the voltage it started from."""
    with _session(client, "kundur.raw", "kundur_gencls.dyr") as session_id:
        solved = _run(client, session_id, "pflow", ["andes"])["outcomes"][0]
        load = next(
            row
            for row in solved["document"]["tables"]["pflow"]["loads"]
            if row["key"].startswith("load:7-")
        )
        runs = [
            _run(
                client, session_id, "tds", ["andes"],
                options={"t_end": 0.3, "step": 1 / 120}, load_model=load_model,
                disturbances=[
                    {"kind": "load_step", "target": load["key"], "t": 0.1,
                     "p_mw": p, "q_mvar": load["q_mvar"]}
                ],
            )["outcomes"][0]
            for p in (load["p_mw"], load["p_mw"] + 200.0)
        ]
        _all_ran(runs)
        # A step to what the load draws already moves nothing.
        _, unmoved = _series(runs[0], "voltage", "bus:7")
        _, moved = _series(runs[1], "voltage", "bus:7")
        assert max(unmoved) - min(unmoved) < 1e-5
        assert moved[0] - moved[-1] > 1e-3


@needs("pandapower")
def test_one_failure_does_not_hide_another_engine(client: TestClient) -> None:
    with _session(client) as session_id:
        manager = client.app.state.session_manager
        assert isinstance(manager, SessionManager)
        original_invoke = manager.invoke

        async def fail_one(
            sid: str,
            op: str,
            args: dict[str, Any] | None = None,
            **kwargs: Any,
        ) -> Any:
            if op == "run_pflow" and manager._sessions[sid].engine == "pandapower":
                raise WorkerError(category="AndesAppError", detail="deliberate test failure")
            return await original_invoke(sid, op, args, **kwargs)

        manager.invoke = fail_one  # type: ignore[method-assign]
        try:
            answer = _run(client, session_id, "pflow", ["pandapower", "andes"])
        finally:
            manager.invoke = original_invoke  # type: ignore[method-assign]
        failed, ran = answer["outcomes"]
        assert failed["ran"] is False
        assert failed["document"] is None
        assert failed["problem"]["detail"] == "deliberate test failure"
        assert failed["problem"]["status"] == 422
        assert ran["ran"] is True
        assert ran["document"]["tables"]["pflow"]["converged"] is True
        assert answer["comparisons"] == []


def test_every_study_has_its_module() -> None:
    """What the table promises of an engine is in the tree."""
    absent = [
        (item.routine, engine)
        for item in ANALYSES
        if item.study
        for engine in item.engines
        if importlib.util.find_spec(f"tensa.engines.{engine}.routines.{item.routine}") is None
    ]
    assert absent == []


@needs("pandapower")
def test_a_study_gives_its_own_tables(client: TestClient) -> None:
    with _session(client) as session_id:
        outcome = _run(client, session_id, "topology", ["pandapower"])["outcomes"][0]
        assert outcome["ran"] is True, outcome
        study = outcome["document"]["tables"]["study"]
        assert study["routine"] == "topology"
        assert study["summary"]["islands"] == 1
        assert len(study["tables"]["buses"]) == 14


@needs("pandapower", "veragrid")
def test_two_runs_at_once_each_solve_the_case_they_were_asked_for(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A run whose engine is held up answers for the case as it was when it was asked, and the
    engine does not go on taking that one for the case as edited since."""

    def drawn(answer: Any) -> float:
        (outcome,) = answer["outcomes"]
        assert outcome["ran"], outcome["problem"]
        loads = outcome["document"]["tables"]["pflow"]["loads"]
        return float(next(row["p_mw"] for row in loads if row["key"] == "load:3-1"))

    manager = client.app.state.session_manager  # type: ignore[attr-defined]
    portal = client.portal
    assert portal is not None
    with _session(client) as session_id, ThreadPoolExecutor(1) as pool:
        before = drawn(_run(client, session_id, "pflow", ["veragrid"]))
        side = portal.call(manager.side_session, session_id, "veragrid")
        # Held, as by an analysis of its own or by an engine that takes long to start.
        portal.call(side.lock.acquire)
        side.loaded = None
        read = threading.Event()
        invoke = manager.invoke

        async def watched(session: str, op: str, args: dict[str, Any], **how: Any) -> Any:
            answer = await invoke(session, op, args, **how)
            if op == "export_exchange":
                read.set()
            return answer

        monkeypatch.setattr(manager, "invoke", watched)
        try:
            first = pool.submit(_run, client, session_id, "pflow", ["veragrid"])
            deadline = time.monotonic() + 60
            while not read.is_set():
                assert time.monotonic() < deadline
                time.sleep(0.05)
            while (
                edited := client.put(
                    f"/api/sessions/{session_id}/elements/PQ/PQ_2", json={"params": {"p0": 0.5}}
                )
            ).status_code == 409 and time.monotonic() < deadline:
                time.sleep(0.05)
            assert edited.status_code == 200, edited.text
            assert drawn(_run(client, session_id, "pflow", ["pandapower"])) == pytest.approx(50.0)
        finally:
            portal.call(side.lock.release)
        assert drawn(first.result(timeout=120)) == pytest.approx(before)
        assert drawn(_run(client, session_id, "pflow", ["veragrid"])) == pytest.approx(50.0)
        # Nothing of it was written on the way.
        assert not list((Path(manager._workspace) / ".sessions" / session_id).rglob("*.raw"))


@needs("pandapower")
def test_runs_sent_together_take_turns_at_the_case(client: TestClient) -> None:
    """Three runs sent in one go, as an agent sends its calls: all but the first were
    refused, since the session was busy writing the case for that one."""
    with _session(client) as session_id, ThreadPoolExecutor(3) as pool:
        asked = [("pflow", "andes"), ("topology", "pandapower"), ("dcpf", "pandapower")]
        runs = [pool.submit(_run, client, session_id, routine, [engine]) for routine, engine in asked]
        for run in runs:
            _all_ran(run.result(timeout=300)["outcomes"])


@needs("pandapower")
def test_engines_are_started_ahead_of_a_run(client: TestClient) -> None:
    with _session(client) as session_id:
        manager = client.app.state.session_manager
        path = f"/api/sessions/{session_id}/analyses/engines"
        answer = client.post(path, json={"engines": ["andes", "pandapower", "andes"]})
        assert answer.status_code == 200, answer.text
        assert answer.json() == {"started": ["andes", "pandapower"], "not_started": {}}
        early = {engine: manager._side_sessions[(session_id, engine)] for engine in ("andes", "pandapower")}
        assert all(manager.is_alive(side.session_id) for side in early.values())
        # The run uses what was started, and asking again starts nothing more.
        _all_ran(_run(client, session_id, "pflow", ["andes", "pandapower"])["outcomes"])
        assert client.post(path, json={"engines": ["andes"]}).status_code == 200
        for engine, side in early.items():
            assert manager._side_sessions[(session_id, engine)] is side
        assert client.post(path, json={"engines": ["psse"]}).status_code == 422
    gone = client.post(path, json={"engines": ["andes"]})
    assert gone.status_code == 404


def _rows(client: TestClient, session_id: str, **body: Any) -> Any:
    return client.post(f"/api/sessions/{session_id}/analyses/rows", json=body)


@needs("pandapower")
def test_a_study_runs_on_what_the_list_and_the_case_offer(client: TestClient) -> None:
    """The usual values and the rows of the case are all a first run needs: nothing is known
    by heart. The areas are those of the case."""
    with _session(client, "ieee14.raw", "ieee14.dyr") as session_id:
        entry = _listing(client, session_id)["pflow_3ph"]
        options: dict[str, Any] = {
            option["name"]: option["typical"]
            for option in entry["options"]
            if option["required"] and option["typical"] is not None
        }
        for option in entry["options"]:
            if option["kind"] == "rows":
                assert option["from_case"] and option["rows_of"] == ["load"]
                answer = _rows(client, session_id, routine="pflow_3ph", option=option["name"])
                assert answer.status_code == 200, answer.text
                options[option["name"]] = answer.json()["rows"]
        assert {"load:2-1", "load:14-1"} <= {row["key"] for row in options["load_shares"]}
        answer = _run(client, session_id, "pflow_3ph", ["pandapower"], options=options)
        _all_ran(answer["outcomes"])
        assert answer["outcomes"][0]["document"]["tables"]["study"]["converged"] is True

        area = _listing(client, session_id)["transfer_capacity"]["options"]
        (choices,) = [one["case_choices"] for one in area if one["name"] == "from_area"]
        assert choices and all(choice["label"].startswith("Area ") for choice in choices)
        (keep, _) = _listing(client, session_id)["equivalent"]["options"]
        assert [choice["value"] for choice in keep["case_choices"]] == ["bus:1"]


def test_rows_that_cannot_be_made_are_refused_by_name(client: TestClient) -> None:
    with _session(client) as session_id:
        for body, said in (
            ({"routine": "nothing", "option": "relays"}, "unknown analysis"),
            ({"routine": "pflow", "option": "relays"}, "asks for no table"),
            ({"routine": "protection", "option": "faults"}, "no option"),
            ({"routine": "protection", "option": "relays", "keys": ["bus:1"]}, "takes a line or a transformer"),
        ):
            answer = _rows(client, session_id, **body)
            assert answer.status_code == 422
            assert said in answer.json()["detail"]
    assert _rows(client, "none", routine="protection", option="relays").status_code == 404


@needs("pandapower", "veragrid")
def test_a_run_tells_what_it_has_before_its_last_engine_answers(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The one engine held back keeps nobody from the answers of the others."""
    let_go = threading.Event()
    real = analyses_routes.run_on_engine

    async def held(manager: Any, home_id: str, engine: str, *rest: Any) -> Any:
        while engine == "veragrid" and not let_go.is_set():
            await asyncio.sleep(0.05)
        return await real(manager, home_id, engine, *rest)

    monkeypatch.setattr(analyses_routes, "run_on_engine", held)
    engines = ["veragrid", "andes", "pandapower"]
    with _session(client) as session_id, ThreadPoolExecutor(1) as pool:
        path = f"/api/sessions/{session_id}/analyses/pflow/so-far"
        assert client.get(path).status_code == 404
        run = pool.submit(_run, client, session_id, "pflow", engines)
        try:
            give_up = time.monotonic() + 120
            sizes = []
            while time.monotonic() < give_up:
                answer = client.get(path)
                if answer.status_code == 200:
                    so_far = answer.json()
                    sizes.append(len(so_far["outcomes"]))
                    assert len(so_far["waiting"]) == 3 - sizes[-1]
                    if so_far["waiting"] == ["veragrid"]:
                        break
                time.sleep(0.1)
            assert sizes == sorted(sizes) and sizes[-1] == 2
            _all_ran(so_far["outcomes"])
            assert [row["engine"] for row in so_far["outcomes"]] == ["andes", "pandapower"]
            assert [row["engine"] for row in so_far["comparisons"]] == ["pandapower"]
            jobs = client.get(f"/api/sessions/{session_id}/jobs").json()
            assert next(job for job in jobs if job["kind"] == "analysis")["progress"] == (
                pytest.approx(2 / 3)
            )
            assert client.get(path.replace("pflow", "dcpf")).status_code == 404
        finally:
            let_go.set()
        whole = run.result(timeout=120)
        assert [row["engine"] for row in whole["outcomes"]] == engines
        assert len(whole["comparisons"]) == 2
        assert client.get(path).status_code == 404
