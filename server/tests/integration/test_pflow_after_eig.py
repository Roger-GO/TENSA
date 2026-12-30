"""A power flow after an eigenvalue analysis, an initialisation check or a run.

Each of those initialises the dynamic state of ANDES's System, and ``PFlow.run`` on one that is
gives voltages that are not numbers (``kundur_full``), while ``ss.reset(force=True)`` raises
``Does not know how to shrink arrays``. The wrapper builds the System again from the case, so the
power flow answers as the first one did.
"""

from __future__ import annotations

import shutil
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

from tensa.api.app import make_app
from tensa.core.session import SessionManager


def _bundled_ieee14_dir() -> Path:
    pytest.importorskip("andes")
    import andes

    return Path(andes.__file__).parent / "cases" / "ieee14"


@pytest.fixture
async def client(tmp_path: Path) -> AsyncIterator[httpx.AsyncClient]:
    workspace = tmp_path / "ws"
    workspace.mkdir(mode=0o700)
    src = _bundled_ieee14_dir()
    for name in ["ieee14.raw", "ieee14.dyr"]:
        shutil.copy2(src / name, workspace / name)

    app = make_app(
        workspace=workspace,
        bind_host="127.0.0.1",
        bind_port=8000,
        max_sessions=2,
        idle_timeout_seconds=180.0,
    )
    mgr = SessionManager(max_sessions=2, idle_timeout=180.0)
    await mgr.start()
    app.state.session_manager = mgr
    app.state.workspace = workspace
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://127.0.0.1:8000",
        ) as ac:
            yield ac
    finally:
        await mgr.shutdown()


async def _create_session_with_dyr(client: httpx.AsyncClient) -> str:
    resp = await client.post("/api/sessions")
    sid = str(resp.json()["session_id"])
    await client.post(
        f"/api/sessions/{sid}/case",
        json={"primary_path": "ieee14.raw", "addfiles": ["ieee14.dyr"]},
    )
    return sid


@pytest.mark.integration
@pytest.mark.parametrize("before", ["eig", "tds/init", "tds"])
async def test_a_power_flow_after_the_dynamic_state_was_initialised_answers_as_before(
    client: httpx.AsyncClient, before: str
) -> None:
    sid = await _create_session_with_dyr(client)
    first = await client.post(f"/api/sessions/{sid}/pflow", json={})
    assert first.status_code == 200, first.text

    body = {"tf": 0.2} if before == "tds" else {}
    ran = await client.post(f"/api/sessions/{sid}/{before}", json=body)
    assert ran.status_code == 200, ran.text

    again = await client.post(f"/api/sessions/{sid}/pflow", json={})
    assert again.status_code == 200, again.text
    assert again.json()["converged"] is True
    assert again.json()["bus_voltages"] == pytest.approx(first.json()["bus_voltages"], abs=1e-9)
