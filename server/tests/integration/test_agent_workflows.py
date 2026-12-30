"""Whole pieces of work as an AI agent does them: the real ``tensa serve`` and, over its
standard input and output, the real ``tensa mcp``. What an agent fills a request with comes
from the answers before it, never from this file."""

from __future__ import annotations

import importlib.util
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("mcp")

from tests._exchange import andes_case
from tests._mcp import McpProgram
from tests.integration.test_serve_logging import _serve, _stop

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        importlib.util.find_spec("pandapower") is None
        or importlib.util.find_spec("VeraGridEngine") is None,
        reason="pandapower and VeraGrid are not installed",
    ),
]


@pytest.fixture(scope="module")
def agent(tmp_path_factory: pytest.TempPathFactory) -> Iterator[McpProgram]:
    place = tmp_path_factory.mktemp("agent")
    workspace = place / "ws"
    workspace.mkdir(mode=0o700)
    for name in ("ieee14/ieee14.raw", "ieee14/ieee14.dyr", "wscc9/wscc9.xlsx"):
        source = Path(andes_case(name))
        (workspace / source.name).write_bytes(source.read_bytes())
    program, port, _ = _serve(place, "--port", "0")
    try:
        with McpProgram(f"http://127.0.0.1:{port}", place / "mcp.log") as client:
            yield client
    finally:
        _stop(program)


@pytest.fixture
def session(agent: McpProgram) -> Iterator[str]:
    """IEEE 14 with its dynamics."""
    created: str = agent.call("create_session")["session_id"]
    agent.call(
        "load_case", session_id=created, primary_path="ieee14.raw", addfiles=["ieee14.dyr"]
    )
    yield created
    agent.text("close_session", session_id=created)


def _ended(agent: McpProgram, answer: dict[str, Any]) -> dict[str, Any]:
    while answer["state"] == "running":
        answer = agent.call("wait_for_analysis", result_id=answer["result_id"], wait_s=60)
    return answer


def test_what_a_case_lacks_is_said_filled_in_and_run(agent: McpProgram) -> None:
    session = agent.call("create_session")["session_id"]
    try:
        agent.call("load_case", session_id=session, primary_path="ieee14.raw")
        refused = agent.refusal(
            "run_analysis", session_id=session, routine="tds", engines=["andes"]
        )
        assert "no dynamic models" in refused and ".dyr" in refused
        agent.call(
            "load_case", session_id=session, primary_path="ieee14.raw", addfiles=["ieee14.dyr"]
        )
        asked = agent.call("describe_analysis", session_id=session, routine="tds")
        assert asked["ready"] and asked["takes"] == ["load_model", "disturbances"]
        fault = next(row for row in asked["disturbances"] if row["kind"] == "bus_fault")
        bus = asked["case_elements"][fault["elements"][0]]["first"][-1]
        values = {"bus": bus, "t_on": 0.1, "t_clear": 0.2, "r_pu": 0.0, "x_pu": 0.05}
        assert set(values) == set(fault["required"])
        answer = _ended(agent, agent.call(
            "run_analysis", session_id=session, routine="tds", engines=["andes", "veragrid"],
            options={"t_end": 0.5}, disturbances=[{"kind": "bus_fault", **values}],
        ))
        assert [row["ran"] for row in answer["outcomes"]] == [True, True], answer["outcomes"]
        # Far more than one answer holds, so it was shortened and can be read in full.
        assert len(json.dumps(answer)) <= 41_000 and answer["cut"]
        whole = agent.call(
            "read_result", result_id=answer["result_id"], path="outcomes[0].document.series"
        )
        assert whole["length"] > len(answer["outcomes"][0]["document"]["series"])
        name = f"{answer['result_id']}/outcomes[%d].document"
        agent.call("compare_results", reference=name % 0, comparison=name % 1)
    finally:
        agent.call("close_session", session_id=session)
    gone = agent.refusal("list_analyses", session_id=session)
    assert "Create a session and load the case again" in gone


def test_a_long_run_is_followed_stopped_and_leaves_the_session_free(
    agent: McpProgram, session: str
) -> None:
    both = {"session_id": session, "routine": "tds", "engines": ["andes", "veragrid"],
            "disturbances": []}
    # With the engines up already the stop finds a run under way, not one that starts.
    _ended(agent, agent.call("run_analysis", **both, options={"t_end": 0.1}))
    began = agent.call("run_analysis", **both, options={"t_end": 5000}, wait_s=0)
    assert began["state"] == "running" and "stop_analysis" in began["next"]
    still = agent.call("wait_for_analysis", result_id=began["result_id"], wait_s=5)
    assert still["state"] == "running" and still["seconds"] >= 5
    # Another engine is free for another analysis meanwhile.
    aside = _ended(agent, agent.call(
        "run_analysis", session_id=session, routine="pflow", engines=["pandapower"]
    ))
    assert aside["outcomes"][0]["ran"], aside
    stopped = _ended(agent, agent.call("stop_analysis", result_id=began["result_id"]))
    for outcome in stopped["outcomes"]:
        assert outcome["document"]["status"] == "aborted", outcome["engine"]
        assert any("stopped at t =" in note for note in outcome["notes"]), outcome["notes"]
    # The stop was for that run, and not for the next one of either engine.
    after = _ended(agent, agent.call("run_analysis", **both, options={"t_end": 0.1}))
    assert [row["document"]["status"] for row in after["outcomes"]] == ["completed"] * 2


def test_an_agent_finds_any_model_and_what_it_takes(agent: McpProgram) -> None:
    """From the list of the groups to a device in the case, with nothing known before."""
    groups = agent.call("describe_element")["groups"]
    assert sum(len(models) for models in groups.values()) > 90
    assert groups["Motor"]["Motor5"].startswith("Fifth-order")
    assert set(agent.call("describe_element", model="Motor")["models"]) == {"Motor3", "Motor5"}
    told = agent.call("describe_element", model="IEEEST")
    params = {row["name"]: row for row in told["params"]}
    assert params["avr"]["refers_to"] == "Exciter" and params["avr"]["required"]
    assert params["KS"]["info"] and "default" in params["KS"]
    assert "no model 'IEEESTT'" in agent.refusal("describe_element", model="IEEESTT")
    session = agent.call("create_session")["session_id"]
    try:
        agent.call("start_blank_system", session_id=session)
        agent.call("add_element", session_id=session, model="Bus",
                   params={"idx": 1, "name": "A", "Vn": 110.0})  # fmt: skip
        agent.call("add_element", session_id=session, model="Motor5",
                   params={"idx": "M", "name": "Pump", "bus": 1, "Sn": 5.0})  # fmt: skip
        others = agent.call("get_topology", session_id=session)["others"]
        assert [(row["kind"], row["group"]) for row in others] == [("Motor5", "Motor")]
    finally:
        agent.call("close_session", session_id=session)


def test_an_agent_builds_a_system_and_every_engine_solves_it(agent: McpProgram) -> None:
    session = agent.call("create_session")["session_id"]
    try:
        agent.call("start_blank_system", session_id=session)
        needed = {
            model: {row["name"] for row in agent.call("describe_element", model=model)["params"]
                    if row["required"]}
            for model in ("Bus", "Slack", "PQ", "Line")
        }
        for model, params in (
            ("Bus", {"idx": 1, "name": "A", "Vn": 110.0}),
            ("Bus", {"idx": 2, "name": "B", "Vn": 110.0}),
            ("Slack", {"bus": 1, "Sn": 100.0, "Vn": 110.0, "v0": 1.0, "a0": 0.0}),
            ("PQ", {"bus": 2, "Vn": 110.0, "p0": 0.5, "q0": 0.1}),
            ("Line", {"bus1": 1, "bus2": 2, "r": 0.01, "x": 0.1, "b": 0.0}),
        ):
            assert needed[model] <= set(params) | {"idx", "name"}, model
            agent.call("add_element", session_id=session, model=model, params=params)
        wrong = agent.refusal(
            "add_element", session_id=session, model="PQ", params={"bus": 9, "p0": 1, "q0": 0}
        )
        assert "bus of the PQ names 9" in wrong and "It has 1, 2." in wrong
        answer = _ended(agent, agent.call(
            "run_analysis", session_id=session, routine="pflow",
            engines=["andes", "pandapower", "veragrid"],
        ))
        for outcome in answer["outcomes"]:
            assert outcome["ran"], outcome
            buses = {r["key"]: r["v_pu"] for r in outcome["document"]["tables"]["pflow"]["buses"]}
            # By hand: v^4 - v^2 (1 - 2 (r p + x q)) + (r^2 + x^2) (p^2 + q^2) = 0.
            b, c = 1 - 2 * (0.01 * 0.5 + 0.1 * 0.1), (0.01**2 + 0.1**2) * (0.5**2 + 0.1**2)
            assert buses["bus:2"] == pytest.approx(((b + (b * b - 4 * c) ** 0.5) / 2) ** 0.5, abs=1e-6)
    finally:
        agent.call("close_session", session_id=session)


def test_every_answer_is_short_enough_to_read(agent: McpProgram, session: str) -> None:
    for tool, arguments in (
        ("get_topology", {"session_id": session}),
        ("get_keys", {"session_id": session}),
        ("list_analyses", {"session_id": session}),
        ("list_api", {}),
        ("call_api", {"method": "GET", "path": "/api/topology/schema"}),
        ("run_tds", {"session_id": session, "tf": 1.0, "dae_vars": ["omega GENROU 1"]}),
        ("call_api", {"method": "GET", "path": f"/sessions/{session}/models"}),
    ):
        assert len(agent.text(tool, **arguments)[1]) <= 45_000, tool


def test_the_tools_say_how_to_go_on(agent: McpProgram) -> None:
    tools = agent.tools()
    kinds = ("bus_fault", "branch_trip", "branch_close", "gen_trip", "load_step", "setpoint", "set")
    said = tools["run_analysis"]["description"]
    assert all(f'"{kind}"' in said or kind in said for kind in kinds)
    for name in ("wait_for_analysis", "stop_analysis", "read_result"):
        assert name in tools and name in said
