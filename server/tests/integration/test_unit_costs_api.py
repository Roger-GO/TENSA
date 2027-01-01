"""A system built in TENSA can say what its units cost, and every analysis that needs it runs.

ANDES has no parameter for a cost, so TENSA keeps it beside the System
(``tensa.core.unit_data``). These tests hold that it behaves as any other parameter does: in
the topology, through an undo, a redo, a delete and a reload, in each file format, and in the
case every engine is given.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from tensa.api.app import make_app
from tensa.core.session import SessionManager
from tests._engines import needs

pytestmark = pytest.mark.anyio


@pytest.fixture
async def client(tmp_path: Path) -> AsyncIterator[httpx.AsyncClient]:
    workspace = tmp_path / "ws"
    workspace.mkdir(mode=0o700)
    app = make_app(workspace=workspace, bind_host="127.0.0.1", bind_port=8000, max_sessions=6, idle_timeout_seconds=600.0)
    manager = SessionManager(max_sessions=6, idle_timeout=600.0, workspace=workspace)
    await manager.start()
    app.state.session_manager = manager
    app.state.workspace = workspace
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000/api", timeout=600.0
        ) as http:
            yield http
    finally:
        await manager.shutdown()


async def _ok(answer: Any) -> Any:
    response = await answer
    assert response.is_success, response.text
    return response.json() if response.content else None


async def _blank(client: httpx.AsyncClient) -> str:
    session = str((await _ok(client.post("/sessions")))["session_id"])
    await _ok(client.post(f"/sessions/{session}/blank"))
    return session


async def _add(client: httpx.AsyncClient, session: str, model: str, **params: Any) -> Any:
    return await _ok(client.post(f"/sessions/{session}/elements", json={"model": model, "params": params}))


async def _two_units(client: httpx.AsyncClient) -> str:
    """Two buses, a line that carries 60 MVA, a dear unit at the load and a cheap one far from it."""
    session = await _blank(client)
    for number in (1, 2):
        await _add(client, session, "Bus", idx=number, name=f"B{number}", Vn=230.0, area=number)
    await _add(client, session, "Line", idx="L1", name="L1", bus1=1, bus2=2, r=0.0, x=0.1, rate_a=60.0)
    await _add(client, session, "PQ", idx="D", name="D", bus=2, Vn=230.0, p0=1.0, q0=0.0)
    await _add(
        client, session, "Slack", idx="G1", name="G1", bus=1, Sn=200.0, Vn=230.0, v0=1.0, pmax=2.0, cost_c1=10.0
    )
    await _add(
        client, session, "PV", idx="G2", name="G2", bus=2, Sn=100.0, Vn=230.0, p0=0.2, v0=1.0, pmax=1.0, pmin=0.0,
        cost_c2=0.05, cost_c1=30.0, cost_c0=7.0, cost_startup=500.0, ramp_up=2.0, min_up=3.0,
    )
    return session


async def _unit(client: httpx.AsyncClient, session: str, idx: str) -> dict[str, Any]:
    topology = await _ok(client.get(f"/sessions/{session}/topology"))
    return next(g["params"] for g in topology["generators"] if str(g["idx"]) == idx)


COSTS = {"cost_c2": 0.05, "cost_c1": 30.0, "cost_c0": 7.0, "cost_startup": 500.0, "ramp_up": 2.0, "min_up": 3.0}


def _costs(params: dict[str, Any]) -> dict[str, float]:
    return {name: value for name, value in params.items() if name.startswith(("cost", "ramp", "min_"))}


@needs("pandapower", "veragrid")
async def test_a_built_system_is_dispatched_by_its_costs(client: httpx.AsyncClient) -> None:
    """The line holds the cheap unit to 60 MW, so the dear one gives 40: 600 + 80 + 1200 + 7 $/h."""
    session = await _two_units(client)
    ready = {row["routine"]: row for row in (await _ok(client.get(f"/sessions/{session}/analyses")))["analyses"]}
    assert ready["opf"]["missing"] == []
    answer = await _ok(
        client.post(
            f"/sessions/{session}/analyses",
            json={"routine": "opf", "engines": ["pandapower", "veragrid"], "options": {"network_model": "dc"}},
        )
    )
    for outcome in answer["outcomes"]:
        assert outcome["ran"], outcome
        tables = outcome["document"]["tables"]
        cost = tables["opf"]["objective_usd_h"]
        assert cost == pytest.approx(600.0 + 0.05 * 40**2 + 30 * 40 + 7, rel=1e-4), outcome["engine"]


async def test_an_undo_a_redo_a_delete_and_a_reload_take_the_costs_along(client: httpx.AsyncClient) -> None:
    session = await _two_units(client)
    assert _costs(await _unit(client, session, "G2")) == COSTS
    # A unit given an upper limit alone runs from zero, not from ANDES's -1 pu.
    assert (await _unit(client, session, "G1"))["pmin"] == 0.0

    edit = f"/sessions/{session}/elements/PV/G2"
    edited = await _ok(client.put(edit, json={"params": {"cost_c1": 25.0, "pmax": 0.9}}))
    assert edited["params"]["cost_c1"] == 25.0 and edited["params"]["pmax"] == 0.9
    assert edited["params"]["cost_c2"] == 0.05, "an edit of one coefficient keeps the others"
    await _ok(client.post(f"/sessions/{session}/undo-last-edit"))
    assert _costs(await _unit(client, session, "G2")) == COSTS
    await _ok(client.post(f"/sessions/{session}/redo-edit"))
    assert (await _unit(client, session, "G2"))["cost_c1"] == 25.0

    await _ok(client.put(edit, json={"params": {"cost_startup": ""}}))
    assert "cost_startup" not in await _unit(client, session, "G2")

    await _ok(client.post(f"/sessions/{session}/reload"))
    assert (await _unit(client, session, "G2"))["cost_c1"] == 25.0

    await _ok(client.delete(edit))
    await _add(client, session, "PV", idx="G2", name="G2", bus=2, Sn=100.0, Vn=230.0, p0=0.2, v0=1.0)
    assert _costs(await _unit(client, session, "G2")) == {}, "another unit under the same idx"
    ready = {row["routine"]: row for row in (await _ok(client.get(f"/sessions/{session}/analyses")))["analyses"]}
    assert "gen:2-1" in ready["opf"]["missing"][0]["detail"]


@pytest.mark.parametrize(
    ("params", "word"),
    [({"cost_c1": "dear"}, "number"), ({"cost_c2": -1.0}, "below 0"), ({"ramp_up": -2.0}, "below 0")],
)
async def test_a_value_no_run_can_use_is_refused(client: httpx.AsyncClient, params: dict[str, Any], word: str) -> None:
    session = await _two_units(client)
    refused = await client.put(f"/sessions/{session}/elements/PV/G2", json={"params": params})
    assert refused.status_code == 422 and word in refused.text
    assert _costs(await _unit(client, session, "G2")) == COSTS


@pytest.mark.parametrize("kind", ["xlsx", "json", "m"])
async def test_a_saved_file_has_the_costs(client: httpx.AsyncClient, kind: str) -> None:
    session = await _two_units(client)
    saved = await _ok(client.post(f"/sessions/{session}/save", json={"format": kind, "filename": f"built.{kind}"}))
    again = str((await _ok(client.post("/sessions")))["session_id"])
    await _ok(client.post(f"/sessions/{again}/case", json={"primary_path": saved.get("path", f"built.{kind}")}))
    topology = await _ok(client.get(f"/sessions/{again}/topology"))
    dear = next(g["params"] for g in topology["generators"] if g["kind"] == "PV")
    expected = dict(COSTS)
    if kind == "m":  # MATPOWER has one ramp rate, both ways, and no minimum times.
        expected |= {"ramp_down": 2.0, "cost_shutdown": 0.0}
        del expected["min_up"]
    assert _costs(dear) == expected
    assert [bus["params"]["area"] for bus in topology["buses"]] == [1, 2]
    messages = await _ok(client.get(f"/sessions/{again}/messages"))
    assert "TENSA_units" not in str(messages)
    # An edit saved over the open file is the file's from then on.
    if kind == "xlsx":
        await _ok(client.put(f"/sessions/{again}/elements/PV/G2", json={"params": {"cost_c1": 21.0}}))
        await _ok(
            client.post(f"/sessions/{again}/save", json={"format": kind, "filename": f"built.{kind}", "overwrite": True})
        )
        assert (await _unit(client, again, "G2"))["cost_c1"] == 21.0
        await _ok(client.post(f"/sessions/{again}/reload"))
        assert (await _unit(client, again, "G2"))["cost_c1"] == 21.0
