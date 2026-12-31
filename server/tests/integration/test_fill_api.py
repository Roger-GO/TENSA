"""``POST /sessions/{id}/analyses/fill`` and what the rest of a session makes of it: one step to
undo, a case a run has fixed, the workbook that is saved, and the same over the MCP tools."""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import openpyxl
import pytest
from fastapi.testclient import TestClient

from tensa.api.app import make_app
from tensa.engines.case_doc import CaseDocument
from tensa.engines.language.workbook import write_workbook
from tests._bare_cases import bare_case, whole_case, without_machine

pytestmark = pytest.mark.integration

COSTS = {
    "gen:1-1": {"cost_c1": 21.0, "p_min_mw": 5.0, "p_max_mw": 70.0},
    "gen:2-1": {"cost_c1": 34.0, "p_min_mw": 0.0, "p_max_mw": 50.0},
}


@pytest.fixture(scope="module")
def workspace(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("fill") / "workspace"
    folder.mkdir(mode=0o700)
    return folder


@pytest.fixture(scope="module")
def client(workspace: Path) -> Iterator[TestClient]:
    app = make_app(
        workspace=workspace,
        bind_host="127.0.0.1",
        bind_port=8000,
        extra_allowed_hosts=frozenset({"testserver"}),
        extra_allowed_origins=frozenset({"http://testserver"}),
    )
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def session(client: TestClient) -> Iterator[str]:
    created = client.post("/api/sessions", json={"engine": "andes"})
    assert created.status_code == 201, created.text
    path = f"/api/sessions/{created.json()['session_id']}"
    yield path
    client.delete(path)


def _open(client: TestClient, session: str, workspace: Path, document: CaseDocument) -> None:
    write_workbook(document, workspace / "bare.xlsx")
    _ok(client.post(f"{session}/case", json={"primary_path": "bare.xlsx"}))


def _ok(answer: Any, status: int = 200) -> Any:
    assert answer.status_code == status, answer.text
    return answer.json()


def _entry(client: TestClient, session: str, routine: str) -> dict[str, Any]:
    (entry,) = _ok(client.get(f"{session}/analyses", params={"routine": routine}))["analyses"]
    return dict(entry)


def _document(client: TestClient, session: str) -> CaseDocument:
    return CaseDocument.model_validate(_ok(client.get(f"{session}/case/neutral")))


def test_the_list_counts_and_one_analysis_names_its_places(
    client: TestClient, session: str, workspace: Path
) -> None:
    _open(client, session, workspace, bare_case())
    listing = _ok(client.get(f"{session}/analyses"))
    assert listing["can_fill"] is True and listing["can_fill_reason"] is None
    opf = next(row for row in listing["analyses"] if row["routine"] == "opf")
    assert [(need["id"], need["count"], need["places"]) for need in opf["missing"]] == [
        ("cost", 2, []), ("active-limits", 4, []),
    ]
    cost = _entry(client, session, "opf")["missing"][0]["places"][0]
    assert cost["name"] == "Generator 1 at North" and cost["unit"] == "$/MWh"
    assert (cost["sheet"], cost["column"]) == ("Generator costs", "Cost values")
    unknown = client.get(f"{session}/analyses", params={"routine": "nothing"})
    assert unknown.status_code == 422, unknown.text


def test_a_run_that_is_refused_says_what_to_fill_in(client: TestClient, session: str, workspace: Path) -> None:
    _open(client, session, workspace, bare_case())
    refused = client.post(f"{session}/analyses", json={"routine": "opf", "engines": ["pandapower"], "options": {}})
    assert refused.status_code == 422
    places = [place for need in refused.json()["missing"] for place in need["places"]]
    assert {(place["key"], place["field"]) for place in places} == {
        (key, name) for key, fields in COSTS.items() for name in fields
    }


def test_a_fill_is_all_or_nothing_and_says_what_is_wrong_of_each(
    client: TestClient, session: str, workspace: Path
) -> None:
    _open(client, session, workspace, bare_case())
    before = _document(client, session)
    wrong = {**COSTS, "gen:2-1": {"cost_c1": "many"}, "branch:9-9-1": {"rate_a_mva": 5.0}}
    refused = client.post(f"{session}/analyses/fill", json={"values": wrong})
    assert refused.status_code == 422, refused.text
    assert [(row["key"], row["field"]) for row in refused.json()["problems"]] == [
        ("gen:2-1", "cost_c1"), ("branch:9-9-1", ""),
    ]
    assert _document(client, session) == before
    assert not _ok(client.get(f"{session}/topology"))["undo"]


def test_one_undo_takes_a_fill_back_and_a_redo_puts_it_in_again(
    client: TestClient, session: str, workspace: Path
) -> None:
    _open(client, session, workspace, bare_case())
    before = _document(client, session)
    _ok(client.put(f"{session}/elements/PQ/{_idx(client, session, 'load:3-1')}", json={"params": {"q0": 0.2}}))
    edited = _document(client, session)
    done = _ok(client.post(f"{session}/analyses/fill", json={"values": COSTS, "routine": "opf"}))
    assert done["reset"] is False
    assert {(row["key"], row["field"], row["value"], row["before"]) for row in done["filled"]} == {
        (key, name, value, None) for key, fields in COSTS.items() for name, value in fields.items()
    }
    (opf,) = done["readiness"]["analyses"]
    assert opf["routine"] == "opf" and opf["ready"]
    filled = _document(client, session)

    step = _ok(client.get(f"{session}/topology"))["undo"]
    assert (step["op"], step["idx"], step["also"]) == ("fill", "gen:1-1", 1)
    _ok(client.post(f"{session}/undo-last-edit", json={}))
    assert _document(client, session) == edited
    assert not _entry(client, session, "opf")["ready"]
    _ok(client.post(f"{session}/redo-edit", json={}))
    assert _document(client, session) == filled
    for _ in range(2):
        _ok(client.post(f"{session}/undo-last-edit", json={}))
    assert _document(client, session) == before


def _idx(client: TestClient, session: str, key: str) -> str:
    topology = _ok(client.get(f"{session}/topology"))
    return next(
        str(row["idx"]) for name in ("buses", "generators", "loads") for row in topology[name] if row["key"] == key
    )


def test_after_a_run_the_system_is_built_again_with_the_edits_and_the_disturbances(
    client: TestClient, session: str, workspace: Path
) -> None:
    _open(client, session, workspace, without_machine(whole_case(machines=True), "gen:2-1"))
    load = _idx(client, session, "load:4-1")
    _ok(client.put(f"{session}/elements/PQ/{load}", json={"params": {"p0": 0.3}}))
    fault = {"kind": "fault", "bus_idx": _idx(client, session, "bus:3"), "tf": 0.2, "tc": 0.25}
    _ok(client.post(f"{session}/disturbances", json={"disturbances": [fault]}))
    run = _ok(client.post(f"{session}/pflow", json={}))
    assert run["converged"]
    assert _ok(client.get(f"{session}/topology"))["state"] != "pre-setup"

    values = {"gen:2-1": {"GENCLS.M": 5.5, "GENCLS.xd1": 0.25}}
    done = _ok(client.post(f"{session}/analyses/fill", json={"values": values}))
    assert done["reset"] is True
    topology = _ok(client.get(f"{session}/topology"))
    assert topology["state"] == "pre-setup"
    document = _document(client, session)
    assert next(row.p_mw for row in document.loads if row.key == "load:4-1") == pytest.approx(15.0)
    assert {device.refs["gen"] for device in document.devices if device.kind == "GENCLS"} >= {"gen:1-1", "gen:2-1"}
    # The fault still acts: the machines swing in a run made now.
    assert _ok(client.post(f"{session}/pflow", json={}))["converged"]
    tds = _ok(client.post(f"{session}/tds", json={"tf": 1.0, "h": 0.01, "dae_vars": ["omega GENCLS 1"]}))
    assert tds["converged"], tds
    (speed,) = [series["values"] for series in tds["traces"]["variables"]]
    assert max(abs(value - 1.0) for value in speed) > 1e-4


def test_a_saved_workbook_says_what_each_analysis_waits_for_and_colours_the_cells(
    client: TestClient, session: str, workspace: Path
) -> None:
    _open(client, session, workspace, bare_case())
    _ok(client.post(f"{session}/analyses/fill", json={"values": {"gen:1-1": COSTS["gen:1-1"]}}))
    _ok(client.post(f"{session}/save", json={"filename": "told.xlsx", "format": "tensa"}), 201)
    book = openpyxl.load_workbook(workspace / "told.xlsx")
    rows = [[cell.value for cell in row] for row in book["Analyses"].iter_rows()]
    opf = [row for row in rows if row and row[0] == "Optimal power flow"]
    assert any("Upper active limit (MW)" in row and "Generator costs" in row for row in opf)
    assert any("gen:2-1" in str(cell) and "gen:1-1" not in str(cell) for row in opf for cell in row)

    costs = book["Generator costs"]
    grid = list(costs.iter_rows())
    top = next(at for at, row in enumerate(grid) if any(cell.value == "Upper active limit (MW)" for cell in row))
    column = next(at for at, cell in enumerate(grid[top]) if cell.value == "Upper active limit (MW)")
    cells = {
        key: row[column] for row in grid[top + 1:] for key in ("gen:1-1", "gen:2-1", "gen:2-2")
        if any(cell.value == key for cell in row)
    }
    plain = cells["gen:1-1"]
    assert plain.value == 70.0 and cells["gen:2-1"].value is None
    assert cells["gen:2-1"].fill.fgColor.rgb != plain.fill.fgColor.rgb
    # The unit out of service is not waited for.
    assert cells["gen:2-2"].fill.fgColor.rgb == plain.fill.fgColor.rgb
    # It opens again as the case that was saved.
    shutil.copy(workspace / "told.xlsx", workspace / "again.xlsx")
    saved = _document(client, session)
    _ok(client.post(f"{session}/case", json={"primary_path": "again.xlsx"}))
    again = _document(client, session)
    assert again.generators == saved.generators and again.buses == saved.buses


def test_an_agent_asks_what_is_missing_and_fills_it_in(
    client: TestClient, session: str, workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("mcp")
    from tensa import mcp_server

    def api(method: str, path: str, body: Any = None, timeout: float = 330, root: str = "/api") -> Any:
        del timeout
        answer = client.request(method, f"{root}{path}", json=body)
        if answer.status_code >= 400:
            raise mcp_server._ToolError(mcp_server._problem_text(answer.json(), answer.status_code))
        return answer.json()

    monkeypatch.setattr(mcp_server, "_api", api)
    _open(client, session, workspace, bare_case())
    name = session.rpartition("/")[2]
    listed = {row["routine"]: row for row in mcp_server.list_analyses(name)}
    assert listed["opf"]["values_to_fill"] == 6
    assert any(said.startswith("with an AC network: ") for said in listed["opf"]["some_wait"])
    assert any("veragrid" in said.partition(": ")[0] for said in listed["tds"]["some_wait"])

    told = mcp_server.analysis_needs(name, "opf")
    assert not told["ready"] and told["can_fill"]
    places = [place for need in told["missing"] for place in need["places"]]
    assert {(place["key"], place["field"]) for place in places} == {
        (key, field) for key, fields in COSTS.items() for field in fields
    }
    most = next(place for place in places if (place["key"], place["field"]) == ("gen:1-1", "p_max_mw"))
    assert most["unit"] == "MW" and most["suggestion"]["value"] == 80.0 and most["suggestion"]["source"]
    assert {"unrated", "reactive-limits"} <= {need["id"] for need in told["assumed"]}

    with pytest.raises(mcp_server._ToolError, match="nothing was filled in.*gen:1-1.*p_max_mw"):
        mcp_server.fill_values(name, {"gen:1-1": {"p_min_mw": 9.0, "p_max_mw": 1.0}})
    done = mcp_server.fill_values(name, COSTS, routine="opf")
    assert done["ready"] and done["missing"] == [] and len(done["filled"]) == 6
    assert "opf" in mcp_server.fill_values(name, {"bus:3": {"area": 2}})["ready"]
