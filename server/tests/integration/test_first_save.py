"""The first save of a system built from scratch makes its file the open case."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import openpyxl
import pytest
from fastapi.testclient import TestClient

from tensa.api.app import make_app
from tests._engines import need

pytestmark = pytest.mark.integration


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    folder = tmp_path / "ws"
    folder.mkdir(mode=0o700)
    return folder


@pytest.fixture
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


def _ok(answer: Any) -> Any:
    assert answer.status_code < 300, answer.text
    return answer.json()


@pytest.fixture
def built(client: TestClient) -> Iterator[str]:
    """A session with a bus and a load on it, and no file."""
    path = f"/api/sessions/{_ok(client.post('/api/sessions'))['session_id']}"
    _ok(client.post(f"{path}/blank"))
    _bus(client, path, "1")
    yield path
    client.delete(path)


def _bus(client: TestClient, session: str, number: str) -> None:
    params = {"idx": number, "name": f"Bus {number}", "vn_kv": 20.0}
    _ok(client.post(f"{session}/elements", json={"model": "Bus", "params": params}))


def _save(client: TestClient, session: str, name: str, form: str, **more: Any) -> dict[str, Any]:
    return dict(_ok(client.post(f"{session}/save", json={"filename": name, "format": form, **more})))


def _names(client: TestClient, session: str) -> list[str]:
    return [bus["name"] for bus in _ok(client.get(f"{session}/topology"))["buses"]]


def _sheet_name(file: Path) -> str:
    sheet = openpyxl.load_workbook(file)["System"]
    cells = [str(cell.value) for row in sheet.iter_rows() for cell in row if cell.value is not None]
    return " ".join(cells)


def test_the_first_save_is_the_open_case(client: TestClient, built: str, workspace: Path) -> None:
    assert _save(client, built, "my feeder.xlsx", "tensa")["opened"] is True
    # The system had no name of its own.
    assert "my feeder" in _sheet_name(workspace / "my feeder.xlsx")
    assert "untitled" not in _sheet_name(workspace / "my feeder.xlsx")

    # Its edits are in the file, so the ones that come after are all there is to undo.
    topology = _ok(client.get(f"{built}/topology"))
    assert topology["undo"] is None
    _bus(client, built, "2")
    assert _names(client, built) == ["Bus 1", "Bus 2"]
    # Going back to the file is going back to what was saved.
    _ok(client.post(f"{built}/reload"))
    assert _names(client, built) == ["Bus 1"]

    # Save writes to it, and a second name is a copy.
    _bus(client, built, "3")
    assert _save(client, built, "my feeder.xlsx", "tensa", overwrite=True)["opened"] is False
    assert _save(client, built, "a copy.xlsx", "tensa")["opened"] is False
    assert "my feeder" in _sheet_name(workspace / "a copy.xlsx")
    _ok(client.post(f"{built}/reload"))
    assert _names(client, built) == ["Bus 1", "Bus 3"]


def test_an_export_is_not_the_case(client: TestClient, built: str) -> None:
    # A .raw file numbers the elements afresh and could not be saved over.
    assert _save(client, built, "feeder.raw", "raw")["opened"] is False
    assert _ok(client.get(f"{built}/topology"))["undo"] is not None
    assert _save(client, built, "feeder.json", "json")["opened"] is True


def test_a_save_that_fails_opens_nothing(client: TestClient, built: str, workspace: Path) -> None:
    (workspace / "taken.xlsx").mkdir()
    answer = client.post(
        f"{built}/save", json={"filename": "taken.xlsx", "format": "tensa", "overwrite": True}
    )
    assert answer.status_code >= 400
    assert _ok(client.get(f"{built}/topology"))["undo"] is not None
    assert _save(client, built, "named.xlsx", "tensa")["opened"] is True
    assert "named" in _sheet_name(workspace / "named.xlsx")


def _network(client: TestClient, session: str) -> None:
    """A second bus, a line between the two, a source and a load."""
    _bus(client, session, "2")
    for model, params in (
        ("Grid", {"bus": 1, "v_set_pu": 1.0}),
        ("Load", {"bus": 2, "p_mw": 5.0, "q_mvar": 1.0}),
        ("Line", {"from_bus": 1, "to_bus": 2, "r_pu": 0.01, "x_pu": 0.05}),
    ):
        _ok(client.post(f"{session}/elements", json={"model": model, "params": params}))


@pytest.mark.parametrize("engine", ["andes", "pandapower"])
def test_the_name_of_a_file_takes_no_result_with_it(client: TestClient, built: str, engine: str) -> None:
    need(engine)
    _network(client, built)
    solved = _ok(client.post(f"{built}/pflow", json={"engine": engine}))
    assert solved["converged"]
    assert _save(client, built, "named.xlsx", "tensa")["opened"] is True
    read = _ok(client.get(f"{built}/operating-point"))
    assert (read["engine"], read["bus_voltages"]) == (engine, solved["bus_voltages"])


@pytest.mark.parametrize("form", ["tensa", "xlsx"])
def test_a_file_has_the_disturbances_of_the_next_run(client: TestClient, built: str, form: str) -> None:
    _network(client, built)
    fault = {"kind": "fault", "bus_idx": 2, "tf": 0.2, "tc": 0.25, "xf": 0.05, "rf": 0.0}
    _ok(client.post(f"{built}/disturbances", json={"disturbances": [fault]}))
    _save(client, built, "with a fault.xlsx", form)
    # The one that is open still has it to run.
    assert len(_ok(client.get(f"{built}/disturbances"))["disturbances"]) == 1

    other = f"/api/sessions/{_ok(client.post('/api/sessions'))['session_id']}"
    _ok(client.post(f"{other}/case", json={"primary_path": "with a fault.xlsx"}))
    (event,) = _ok(client.get(f"{other}/topology"))["events"]
    assert event["t"] == 0.2
    client.delete(other)

    # Going back to the file is going to what the file has.
    _ok(client.post(f"{built}/reload"))
    assert _ok(client.get(f"{built}/disturbances"))["disturbances"] == []
    assert len(_ok(client.get(f"{built}/topology"))["events"]) == (1 if form == "tensa" else 0)
