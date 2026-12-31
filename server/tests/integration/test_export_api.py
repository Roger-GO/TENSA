"""Export to every engine's format, each file read back by the package it is for."""

from __future__ import annotations

import importlib.util
import json
import math
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tensa.api import case_export
from tensa.api.app import make_app
from tensa.core.examples import _andes_cases_dir
from tensa.engines.case_doc import validate_case_document
from tensa.engines.export_formats import EXPORT_FORMATS
from tensa.engines.registry import engine_unavailable_reason

pytestmark = pytest.mark.integration

_NEW_LOAD_PU = 0.3


@pytest.fixture(scope="module")
def workspace(tmp_path_factory: pytest.TempPathFactory) -> Path:
    cases = _andes_cases_dir()
    assert cases is not None
    folder = tmp_path_factory.mktemp("export-api") / "workspace"
    folder.mkdir(mode=0o700)
    for name in ("ieee14.raw", "ieee14.dyr"):
        (folder / name).write_bytes((cases / "ieee14" / name).read_bytes())
    return folder


@pytest.fixture(scope="module")
def client(workspace: Path) -> Iterator[TestClient]:
    app = make_app(
        workspace=workspace,
        bind_host="127.0.0.1",
        bind_port=8000,
        extra_allowed_hosts=frozenset({"testserver"}),
        extra_allowed_origins=frozenset({"http://testserver", "http://localhost"}),
    )
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def session(client: TestClient) -> Iterator[str]:
    """IEEE 14 with its dynamics and one load changed, which every file has to hold."""
    session_id = client.post("/api/sessions", json={}).json()["session_id"]
    body = {"primary_path": "ieee14.raw", "addfiles": ["ieee14.dyr"]}
    assert client.post(f"/api/sessions/{session_id}/case", json=body).status_code == 200
    load = client.get(f"/api/sessions/{session_id}/topology").json()["loads"][0]
    edited = client.put(
        f"/api/sessions/{session_id}/elements/{load['kind']}/{load['idx']}",
        json={"params": {"p0": _NEW_LOAD_PU}},
    )
    assert edited.status_code == 200, edited.text
    yield session_id
    client.delete(f"/api/sessions/{session_id}")


@pytest.fixture(scope="module")
def expected(session: str, workspace: Path) -> dict[int, float]:
    """Bus voltages by number, solved by ANDES itself on the case with the load changed."""
    import andes

    system = andes.load(str(workspace / "ieee14.raw"), setup=False, no_output=True)
    first = system.PQ.idx.v[0]
    system.PQ.set("p0", first, attr="v", value=_NEW_LOAD_PU)
    return _andes_voltages(system)


def _andes_voltages(system: Any) -> dict[int, float]:
    system.setup()
    assert system.PFlow.run()
    return {
        int(idx): float(value)
        for idx, value in zip(system.Bus.idx.v, system.Bus.v.v, strict=True)
    }


def _export(client: TestClient, session: str, fmt: str, name: str) -> dict[str, Any]:
    answer = client.post(
        f"/api/sessions/{session}/export", json={"format": fmt, "filename": name}
    )
    assert answer.status_code == 201, answer.text
    result: dict[str, Any] = answer.json()
    return result


def _agree(found: dict[int, float], expected: dict[int, float]) -> None:
    assert found.keys() == expected.keys()
    assert max(abs(found[bus] - expected[bus]) for bus in expected) < 1e-5


def _of_this_file(notes: list[str]) -> None:
    """The notes say what the file written lacks, and nothing of a file made on the way."""
    assert any("not in the file" in note and "dynamic models" in note for note in notes)
    assert not any("RAW" in note for note in notes), notes


@pytest.mark.parametrize(
    ("fmt", "files"),
    [
        ("xlsx", ["out-xlsx.xlsx"]),
        ("andes-json", ["out-andes-json.json"]),
        ("psse", ["out-psse.raw", "out-psse.dyr"]),
        ("matpower", ["out-matpower.m"]),
    ],
)
def test_andes_opens_the_file_with_the_edit_and_the_dynamics(
    client: TestClient,
    session: str,
    workspace: Path,
    expected: dict[int, float],
    fmt: str,
    files: list[str],
) -> None:
    import andes

    answer = _export(client, session, fmt, f"out-{fmt}")
    assert answer["files"] == files
    system = andes.load(
        str(workspace / files[0]),
        addfile=str(workspace / files[1]) if len(files) > 1 else None,
        setup=False,
        no_output=True,
    )
    if fmt == "matpower":
        assert any("dynamic" in note for note in answer["notes"])
    else:
        original = andes.load(
            str(workspace / "ieee14.raw"),
            addfile=str(workspace / "ieee14.dyr"),
            setup=False,
            no_output=True,
        )
        assert system.GENROU.n == original.GENROU.n > 0
        assert not any("dynamic" in note for note in answer["notes"])
    _agree(_andes_voltages(system), expected)


def test_pandapower_opens_its_file(
    client: TestClient, session: str, workspace: Path, expected: dict[int, float]
) -> None:
    import pandapower as pp

    answer = _export(client, session, "pandapower", "out-pp.json")
    _of_this_file(answer["notes"])
    net = pp.from_json(str(workspace / "out-pp.json"))
    pp.runpp(net, tolerance_mva=1e-8)
    found = {
        int(str(key).removeprefix("bus:")): float(net.res_bus.vm_pu[index])
        for index, key in net.bus["tensa_key"].items()
    }
    _agree(found, expected)


def test_veragrid_opens_its_file(
    client: TestClient, session: str, workspace: Path, expected: dict[int, float]
) -> None:
    import VeraGridEngine as vg

    notes = _export(client, session, "veragrid", "out-vg.veragrid")["notes"]
    assert not any("RAW" in note for note in notes), notes
    grid = vg.open_file(str(workspace / "out-vg.veragrid"))
    # The file holds the dynamic models, as equations, which is all that is said of them.
    of_models = [note for note in notes if "dynamic models" in note]
    assert [note.split(",")[0] for note in of_models] == ["The dynamic models are in the file as equations"]
    assert not any(unit.rms_model.empty() for unit in grid.generators)
    solved = vg.power_flow(grid, vg.PowerFlowOptions(tolerance=1e-8))
    assert solved.converged
    found = {
        int(bus.code): float(abs(voltage))
        for bus, voltage in zip(grid.buses, solved.voltage, strict=True)
    }
    _agree(found, expected)


def _opened_again(client: TestClient, name: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """The elements and the power flow of a file opened in a session of its own."""
    own = client.post("/api/sessions", json={}).json()["session_id"]
    try:
        opened = client.post(f"/api/sessions/{own}/case", json={"primary_path": name})
        assert opened.status_code == 200, opened.text
        topology = client.get(f"/api/sessions/{own}/topology").json()
        solved = client.post(f"/api/sessions/{own}/pflow", json={})
        assert solved.status_code == 200, solved.text
        return topology, solved.json()
    finally:
        client.delete(f"/api/sessions/{own}")


@pytest.mark.parametrize(
    ("fmt", "name"), [("tensa", "out-own.xlsx"), ("tensa-case", "out-own.tensa.json")]
)
def test_a_session_opens_tensas_own_files_with_everything(
    client: TestClient, session: str, workspace: Path, expected: dict[int, float], fmt: str, name: str
) -> None:
    placed = {
        "schema_version": "2",
        "andes_version": "2.0.0",
        "last_modified": "2026-12-30T00:00:00Z",
        "coordinates": {"1": {"x": 40.0, "y": 80.0}},
    }
    layout = workspace / "ieee14.raw.layout.json"
    layout.write_text(json.dumps(placed), encoding="utf-8")
    try:
        answer = _export(client, session, fmt, name)
    finally:
        layout.unlink()
    assert answer["files"] == [name]
    assert [("ids the tables" in note) for note in answer["notes"]] == ([] if fmt == "tensa" else [True])
    topology, solved = _opened_again(client, name)
    ours = client.get(f"/api/sessions/{session}/topology").json()
    for bucket in ("buses", "lines", "transformers", "generators", "loads", "shunts", "controllers"):
        assert {item["key"] for item in topology[bucket]} == {item["key"] for item in ours[bucket]}
        if fmt == "tensa":
            assert {item["idx"] for item in topology[bucket]} == {item["idx"] for item in ours[bucket]}
    found = {int(bus): float(value) for bus, value in solved["bus_voltages"].items()}
    _agree(found, expected)
    beside = workspace / f"{name}.layout.json"
    assert beside.exists() == (fmt == "tensa")
    if fmt == "tensa":
        kept = json.loads(beside.read_text(encoding="utf-8"))
        assert kept["coordinates"] == placed["coordinates"]


def test_the_case_document_holds_the_edit(
    client: TestClient, session: str, workspace: Path
) -> None:
    assert _export(client, session, "tensa-case", "out-doc")["files"] == ["out-doc.tensa.json"]
    document = validate_case_document(
        json.loads((workspace / "out-doc.tensa.json").read_text(encoding="utf-8"))
    )
    assert any(device.kind == "GENROU" for device in document.devices)
    assert any(
        math.isclose(load.p_mw, _NEW_LOAD_PU * 100.0, abs_tol=1e-9) for load in document.loads
    )


def test_an_export_leaves_the_open_case_and_its_undo_alone(
    client: TestClient, session: str
) -> None:
    before = client.get(f"/api/sessions/{session}/topology").json()
    _export(client, session, "xlsx", "out-leaves-alone.xlsx")
    assert client.get(f"/api/sessions/{session}/topology").json() == before


def test_what_is_refused(client: TestClient, session: str, workspace: Path) -> None:
    url = f"/api/sessions/{session}/export"
    (workspace / "taken.raw").write_text("mine", encoding="utf-8")
    # The second file of a pair counts too.
    (workspace / "half.dyr").write_text("mine", encoding="utf-8")
    for name in ("taken.raw", "half"):
        assert client.post(url, json={"format": "psse", "filename": name}).status_code == 409
    assert not (workspace / "half.raw").exists()
    assert (workspace / "taken.raw").read_text(encoding="utf-8") == "mine"
    own = client.post(url, json={"format": "psse", "filename": "ieee14.raw", "overwrite": True})
    assert own.status_code == 409
    assert "open" in own.json()["detail"]
    for name in ("../out", "nul", "C:/out"):
        assert client.post(url, json={"format": "psse", "filename": name}).status_code == 422
    unknown = client.post(url, json={"format": "dwg", "filename": "x"})
    assert unknown.status_code == 422
    empty = client.post("/api/sessions", json={}).json()["session_id"]
    try:
        answer = client.post(
            f"/api/sessions/{empty}/export", json={"format": "psse", "filename": "none"}
        )
        assert 400 <= answer.status_code < 500
        assert not (workspace / "none.raw").exists()
    finally:
        client.delete(f"/api/sessions/{empty}")


@pytest.mark.sienna
@pytest.mark.skipif(engine_unavailable_reason("sienna") is not None, reason="Sienna is not installed")
def test_a_system_of_powersystems_opens_again(
    client: TestClient, session: str, expected: dict[int, float]
) -> None:
    """With models Sienna has no equations for in the case: the file keeps them all the same."""
    answer = _export(client, session, "sienna", "for-sienna.json")
    assert answer["files"] == ["for-sienna.json", "for-sienna_metadata.json"]
    again = client.post("/api/sessions", json={}).json()["session_id"]
    opened = client.post(f"/api/sessions/{again}/case", json={"primary_path": "for-sienna.json"})
    assert opened.status_code == 200, opened.text
    first, second = (client.get(f"/api/sessions/{one}/topology").json() for one in (session, again))
    assert len(second["generators"]) == len(first["generators"])
    assert len(second["controllers"]) == len(first["controllers"])
    solved = client.post(f"/api/sessions/{again}/pflow", json={}).json()
    _agree({int(bus): v for bus, v in solved["bus_voltages"].items()}, expected)
    client.delete(f"/api/sessions/{again}")


def test_overwrite_replaces_both_files(
    client: TestClient, session: str, workspace: Path
) -> None:
    for name in ("again.raw", "again.dyr"):
        (workspace / name).write_text("old", encoding="utf-8")
    answer = client.post(
        f"/api/sessions/{session}/export",
        json={"format": "psse", "filename": "again.raw", "overwrite": True},
    )
    assert answer.status_code == 201, answer.text
    for name in ("again.raw", "again.dyr"):
        assert len((workspace / name).read_text(encoding="utf-8")) > 100


def test_nothing_is_left_in_scratch(client: TestClient, session: str, workspace: Path) -> None:
    _export(client, session, "matpower", "out-scratch")
    assert not list((workspace / ".sessions" / session).glob("export-*"))
    assert not list(workspace.glob(".*.tmp"))


def test_a_pair_is_put_in_place_whole_or_not_at_all(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = [tmp_path / "made.raw", tmp_path / "made.dyr"]
    targets = [tmp_path / "out.raw", tmp_path / "out.dyr"]
    for path in made:
        path.write_text("new", encoding="utf-8")
    targets[0].write_text("old", encoding="utf-8")
    replace = case_export.os.replace

    def second_fails(source: Any, target: Any) -> None:
        if Path(target) == targets[1]:
            raise PermissionError("held open")
        replace(source, target)

    monkeypatch.setattr(case_export.os, "replace", second_fails)
    with pytest.raises(PermissionError):
        case_export.put_in_place(list(zip(made, targets, strict=True)))
    assert targets[0].read_text(encoding="utf-8") == "old"
    assert not targets[1].exists()


def test_the_formats_name_their_readers_and_what_is_missing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = client.get("/api/export-formats").json()["formats"]
    assert [row["format"] for row in rows] == [item.format for item in EXPORT_FORMATS]
    first = rows[0]
    assert (first["format"], first["label"], first["leaves_out"]) == ("tensa", "TENSA workbook", [])
    assert next(row["label"] for row in rows if row["format"] == "xlsx") == "ANDES workbook"
    readers = {engine for row in rows for engine in row["read_by"]}
    assert readers == {"andes", "sienna", "pandapower", "veragrid"}
    found = importlib.util.find_spec
    monkeypatch.setattr(
        importlib.util,
        "find_spec",
        lambda name, *rest: None if name == "pandapower" else found(name, *rest),
    )
    rows = {row["format"]: row for row in client.get("/api/export-formats").json()["formats"]}
    assert rows["veragrid"]["available"]
    assert not rows["pandapower"]["available"]
    assert "pip install" in rows["pandapower"]["reason"]
