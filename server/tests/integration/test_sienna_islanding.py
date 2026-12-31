"""Integration tests of the Sienna islanding refusal with a real Julia.

Marked ``sienna`` and ``integration``: they start a worker with Julia and load
Kundur (``kundur/kundur.raw`` of the ANDES examples, copied into the
workspace). A branch trip that would island the network is refused with 422
when it is posted, before any run; the branch keys and the areas cut off are
read against the recorded sample topology
(``server/tests/unit/sienna_samples/kundur.topology.json``).
"""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tensa.engines.registry import engine_unavailable_reason

_REASON = engine_unavailable_reason("sienna")

pytestmark = [
    pytest.mark.sienna,
    pytest.mark.integration,
    pytest.mark.skipif(_REASON is not None, reason=f"Sienna is not available: {_REASON}"),
]



def _andes_cases_dir() -> Path:
    andes = pytest.importorskip("andes")
    return Path(andes.__file__).parent / "cases"


@pytest.fixture(scope="module")
def kundur(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[Any, str]]:
    """One app, one client and one session with Kundur loaded, through
    a real worker, shared by the islanding tests (Julia starts once). The
    client talks to the host the app was made for, which the Host check
    takes."""
    from fastapi.testclient import TestClient

    from tensa.api.app import make_app

    workspace = tmp_path_factory.mktemp("islanding-ws")
    for name in ("kundur.raw", "kundur_full.dyr"):
        shutil.copy(_andes_cases_dir() / "kundur" / name, workspace)
    app = make_app(workspace=workspace, bind_host="127.0.0.1", bind_port=8000)
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        created = client.post("/api/sessions")
        assert created.status_code == 201, created.text
        session = created.json()["session_id"]
        loaded = client.post(
            f"/api/sessions/{session}/case", json={"primary_path": "kundur.raw", "addfiles": ["kundur_full.dyr"]}
        )
        assert loaded.status_code == 200, loaded.text
        yield client, session


def _trips(client: Any, session: str, *branches: str) -> list[dict[str, Any]]:
    """A trip at 1 s of each branch, by the id the case has it by."""
    listed = client.get(f"/api/sessions/{session}/topology").json()
    idx = {entry["key"]: entry["idx"] for entry in (*listed["lines"], *listed["transformers"])}
    return [{"kind": "toggle", "model": "Line", "dev_idx": idx[key], "t": 1.0} for key in branches]


def _refusal(client: Any, session: str, *branches: str) -> str:
    """Why Sienna does not run with these branches tripped, from a list that is then taken away."""
    path = f"/api/sessions/{session}/disturbances"
    trips = _trips(client, session, *branches)
    added = client.post(path, json={"disturbances": trips})
    assert added.status_code == 200, added.text
    response = client.post(
        f"/api/sessions/{session}/tds",
        json={"engine": "sienna", "leave_out_unsupported": True, "tf": 0.1},
    )
    # The disturbances are the case's, whatever one engine has against them.
    held = client.get(path).json()["disturbances"]
    assert [row["dev_idx"] for row in held] == [trip["dev_idx"] for trip in trips]
    assert client.delete(path).status_code < 300
    assert response.status_code == 422, response.text
    return str(response.json()["detail"])


def test_tripping_the_step_up_transformer_of_bus_1_is_refused(kundur: tuple[Any, str]) -> None:
    detail = _refusal(*kundur, "branch:1-5-1")
    assert "branch:1-5-1" in detail
    # Bus 1 hangs off the network by that transformer alone, so it is the bus cut off.
    assert "buses 1 lose their connection" in detail
    assert "before the run" in detail


def test_the_three_circuits_of_7_8(kundur: tuple[Any, str]) -> None:
    # The third trip opens the only way to the far side. By hand from the file: with 7-8 open,
    # buses 8, 9, 10, 3 and 4 reach the rest only through bus 7 (8-9, 9-10, 9-3, 10-4), so the
    # smallest new component is [3, 4, 8, 9, 10].
    detail = _refusal(*kundur, "branch:7-8-1", "branch:7-8-2", "branch:7-8-3")
    assert "branch:7-8-3" in detail
    assert "buses 3, 4, 8, 9, 10 lose their connection" in detail
    # With two of them tripped one circuit is left, and the run goes through both trips.
    client, session = kundur
    path = f"/api/sessions/{session}"
    trips = [{**trip, "t": 0.05} for trip in _trips(client, session, "branch:7-8-1", "branch:7-8-2")]
    assert client.post(f"{path}/disturbances", json={"disturbances": trips}).status_code == 200
    ran = client.post(f"{path}/tds", json={"engine": "sienna", "leave_out_unsupported": True, "tf": 0.1})
    assert ran.status_code == 200 and ran.json()["converged"] is True, ran.text
