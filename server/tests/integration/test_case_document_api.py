"""Route tests of ``GET /sessions/{id}/case/neutral`` through a real worker."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from tensa.api.app import make_app
from tensa.engines.case_doc import CaseDocument


def _kundur() -> Path:
    import andes

    return Path(andes.__file__).parent / "cases" / "kundur" / "kundur.raw"


pytestmark = pytest.mark.integration


@pytest.fixture()
def client(tmp_path: Path) -> Iterator[TestClient]:
    """An app over a workspace holding kundur.raw, and a client that talks to
    the host the app was made for, which the Host check takes."""
    case = tmp_path / "kundur.raw"
    case.write_bytes(_kundur().read_bytes())
    app = make_app(workspace=tmp_path, bind_host="127.0.0.1", bind_port=8000)
    with TestClient(app, base_url="http://127.0.0.1:8000") as test_client:
        yield test_client


def _session(client: TestClient) -> str:
    response = client.post("/api/sessions")
    assert response.status_code == 201, response.text
    return str(response.json()["session_id"])


def test_case_document_of_an_open_case(client: TestClient) -> None:
    session_id = _session(client)
    response = client.post(
        f"/api/sessions/{session_id}/case", json={"primary_path": "kundur.raw"}
    )
    assert response.status_code == 200
    response = client.get(f"/api/sessions/{session_id}/case/neutral")
    assert response.status_code == 200
    document = CaseDocument.model_validate(response.json())
    assert document.tensa_case == 1
    assert document.name == "kundur"
    assert document.base_mva == 100.0
    assert document.freq_hz == 60.0
    assert len(document.buses) == 10
    assert len(document.lines) == 11
    assert len(document.transformers) == 4
    assert len(document.generators) == 4
    assert len(document.loads) == 2
    body = response.json()
    for field in (
        "buses",
        "lines",
        "transformers",
        "generators",
        "loads",
        "shunts",
        "dynamics",
        "events",
        "notes",
        "ext",
    ):
        assert field in body
    # The JSON names are the spec's: from, to, zip.
    assert "from" in body["lines"][0]
    assert "to" in body["lines"][0]


def test_case_document_keys_equal_the_keys_listing(client: TestClient) -> None:
    session_id = _session(client)
    client.post(f"/api/sessions/{session_id}/case", json={"primary_path": "kundur.raw"})
    document = client.get(f"/api/sessions/{session_id}/case/neutral").json()
    listing = client.get(f"/api/sessions/{session_id}/keys").json()
    served = {
        entry["key"]
        for entry in listing["keys"]
        if entry["bucket"] in ("bus", "line", "transformer", "generator", "load", "shunt")
    }
    in_document = {
        record["key"]
        for name in ("buses", "lines", "transformers", "generators", "loads", "shunts")
        for record in document[name]
    }
    assert in_document == served


def test_unknown_session_is_404(client: TestClient) -> None:
    response = client.get("/api/sessions/nope/case/neutral")
    assert response.status_code == 404


def test_no_case_loaded_is_409(client: TestClient) -> None:
    session_id = _session(client)
    response = client.get(f"/api/sessions/{session_id}/case/neutral")
    assert response.status_code == 409
    assert "no case has been loaded" in response.json()["detail"]
