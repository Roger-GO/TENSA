"""The MCP tools for analyses, against the real API and a real worker."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

pytest.importorskip("mcp")

from tensa import mcp_server
from tensa.api.app import make_app
from tests._engines import needs
from tests._exchange import andes_case

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def session_id(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """An open IEEE 14 case, with the tools' HTTP calls sent to the app in this process."""
    workspace = tmp_path_factory.mktemp("mcp") / "ws"
    workspace.mkdir(mode=0o700)
    source = andes_case("ieee14/ieee14.raw")
    (workspace / "ieee14.raw").write_bytes(Path(source).read_bytes())
    app = make_app(
        workspace=workspace,
        bind_host="127.0.0.1",
        bind_port=8000,
        extra_allowed_hosts=frozenset({"testserver"}),
        extra_allowed_origins=frozenset({"http://testserver"}),
    )
    patch = pytest.MonkeyPatch()
    with TestClient(app) as client:

        def api(
            method: str,
            path: str,
            body: dict[str, Any] | None = None,
            timeout: float = 330,
            root: str = "/api",
        ) -> Any:
            del timeout
            answer = client.request(method, f"{root}{path}", json=body)
            if answer.status_code >= 400:
                raise mcp_server._ToolError(answer.text)
            return answer.json()

        patch.setattr(mcp_server, "_api", api)
        created = mcp_server.create_session()["session_id"]
        mcp_server.load_case(created, "ieee14.raw")
        yield created
        patch.undo()


def test_the_listing_says_what_the_case_allows(session_id: str) -> None:
    listed = {row["routine"]: row for row in mcp_server.list_analyses(session_id)}
    assert listed["pflow"]["options_to_give"] == []
    assert listed["pflow_series"]["options_to_give"] == ["load_profile"]
    assert listed["pflow"]["ready"] and "andes" in listed["pflow"]["engines"]
    assert not listed["tds"]["ready"] and ".dyr" in listed["tds"]["missing"][0]
    ready = {row["routine"] for row in mcp_server.list_analyses(session_id, ready_only=True)}
    assert "pflow" in ready and "tds" not in ready
    # Every engine is either usable or says why it is not.
    for row in listed.values():
        assert row["engines"] or all(row["unavailable"].values())
    options = {row["name"] for row in mcp_server.describe_analysis(session_id, "pflow")["options"]}
    assert "enforce_q_limits" in options
    with pytest.raises(mcp_server._ToolError, match="no analysis 'nothing'.*pflow"):
        mcp_server.describe_analysis(session_id, "nothing")


@needs("pandapower", "veragrid")
def test_the_listing_names_every_engine_that_is_here(session_id: str) -> None:
    listed = {row["routine"]: row for row in mcp_server.list_analyses(session_id)}
    assert set(listed["pflow"]["engines"]) >= {"andes", "pandapower", "veragrid"}


@needs("pandapower", "veragrid")
def test_a_run_is_compared_shortened_and_read_in_full(session_id: str) -> None:
    answer = mcp_server.run_analysis(
        session_id, "pflow", ["pandapower", "veragrid"], options={"tolerance": 1e-10}, max_rows=5,
        wait_s=600,
    )
    assert [row["ran"] for row in answer["outcomes"]] == [True, True], answer
    assert len(answer["comparisons"]) == 1
    place = "outcomes[1].document.tables.pflow.buses"
    assert answer["cut"][place] == 14
    shown = answer["outcomes"][1]["document"]["tables"]["pflow"]["buses"]
    assert len(shown) == 5
    rest = mcp_server.read_result(answer["result_id"], place, offset=5)
    assert rest["length"] == 14 and len(rest["value"]) == 9
    assert {row["key"] for row in (*shown, *rest["value"])} == {f"bus:{n}" for n in range(1, 15)}
    json.dumps(answer)
    with pytest.raises(mcp_server._ToolError, match="nothing at"):
        mcp_server.read_result(answer["result_id"], "outcomes[7]")
    with pytest.raises(mcp_server._ToolError, match="run the analysis again"):
        mcp_server.read_result("gone", "outcomes")


def test_every_route_can_be_found_and_called(session_id: str) -> None:
    routes = mcp_server.list_api("keys")
    assert {"method": "GET", "path": "/sessions/{session_id}/keys"}.items() <= routes[0].items()
    keys = mcp_server.call_api("GET", f"/sessions/{session_id}/keys")
    assert any(row["key"] == "bus:1" for row in keys["keys"])
    with pytest.raises(mcp_server._ToolError):
        mcp_server.call_api("GET", "http://example.org/")


def test_a_shortened_curve_keeps_its_ends_and_its_axis() -> None:
    cut: dict[str, int] = {}
    t = [i / 100 for i in range(1001)]
    series = {"t": t, "y": [None if i == 0 else i for i in range(1001)], "rows": [{"n": i} for i in t]}
    short = mcp_server._excerpt(series, 11, "", cut)
    assert short["t"] == pytest.approx([float(i) for i in range(11)])
    assert short["y"] == [None, *range(100, 1001, 100)]
    assert short["rows"] == [{"n": i / 100} for i in range(11)]
    assert cut == {"t": 1001, "y": 1001, "rows": 1001}
    one = mcp_server._excerpt(series, 1, "", {})
    assert len(one["t"]) == len(one["y"]) == 1
