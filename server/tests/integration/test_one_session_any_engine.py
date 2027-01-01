"""One session, whichever engine runs: over HTTP, with real workers.

Section "A session is TENSA's" of ``design/multiengine/hub.md`` has the rules that are held here.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tensa.api.app import make_app
from tensa.engines.case_doc import DeviceRecord
from tensa.engines.language.held import open_case
from tensa.engines.language.saved import save_workbook
from tensa.engines.registry import engine_unavailable_reason
from tests._bare_cases import whole_case
from tests._dynamic_constants import constants
from tests._exchange import andes_case
from tests._ws import websocket_session

pytestmark = pytest.mark.integration

_FAULT = {"kind": "fault", "bus_idx": 7, "tf": 0.2, "tc": 0.25, "xf": 0.05, "rf": 0.0}


def _with(engine: str, *more: Any) -> Any:
    reason = engine_unavailable_reason(engine)
    marks = [pytest.mark.skipif(reason is not None, reason=f"{engine} is not available: {reason}")]
    return pytest.param(engine, *more, marks=[*marks, *([pytest.mark.sienna] if engine == "sienna" else [])])


BESIDE_ANDES = [_with("veragrid"), _with("sienna")]


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    folder = tmp_path / "ws"
    folder.mkdir(mode=0o700)
    for name in ("kundur/kundur.raw", "kundur/kundur_full.dyr", "ieee14/ieee14.raw"):
        shutil.copy(andes_case(name), folder)
    # What both engines beside ANDES have: machines alone, whose other models are left out.
    records = [r.strip() for r in (folder / "kundur_full.dyr").read_text().split("/") if "GENROU" in r]
    (folder / "machines.dyr").write_text("".join(f"{r} /\n" for r in records))
    app = make_app(workspace=folder, bind_host="127.0.0.1", bind_port=8000,
                   extra_allowed_hosts=frozenset({"testserver"}),
                   extra_allowed_origins=frozenset({"http://testserver"}))  # fmt: skip
    with TestClient(app) as opened:
        yield opened


def _ok(response: Any, status: int = 200) -> Any:
    assert response.status_code == status, response.text
    return response.json()


def _session(client: TestClient, primary: str, *added: str, body: Any = None) -> str:
    made = _ok(client.post("/api/sessions", json=body) if body else client.post("/api/sessions"), 201)
    assert "engine" not in made
    path = f"/api/sessions/{made['session_id']}"
    assert "engine" not in _ok(client.get(path))
    _ok(client.post(f"{path}/case", json={"primary_path": primary, "addfiles": list(added)}))
    return path


@pytest.mark.parametrize("engine", ["andes", "sienna", "pandapower", "one of tomorrow"])
def test_an_engine_of_an_older_client_is_taken_and_not_used(client: TestClient, engine: str) -> None:
    path = _session(client, "ieee14.raw", body={"engine": engine})
    assert _ok(client.post(f"{path}/pflow", json={"engine": "andes"}))["engine"] == "andes"


@pytest.mark.parametrize("engine", BESIDE_ANDES)
def test_a_disturbance_added_once_acts_in_every_engine(client: TestClient, engine: str) -> None:
    """The same session solves and simulates in ANDES and then in another engine."""
    path = _session(client, "kundur.raw", "machines.dyr")
    _ok(client.post(f"{path}/disturbances", json={"disturbances": [_FAULT]}))
    lowest: dict[str, float] = {}
    voltages: dict[str, dict[str, float]] = {}
    for name in ("andes", engine):
        solved = _ok(client.post(f"{path}/pflow", json={"engine": name}))
        assert solved["converged"] and solved["engine"] == name
        voltages[name] = solved["bus_voltages"]
        read = _ok(client.get(f"{path}/operating-point"))
        assert (read["engine"], read["bus_voltages"]) == (name, solved["bus_voltages"])
        # A batch run of ANDES gives the variables it is asked for, and the others all of theirs.
        more, column = ({"dae_vars": ["v Bus 7"]}, "v Bus 7") if name == "andes" else ({}, "voltage|bus:7")
        run = _ok(client.post(f"{path}/tds", json={"engine": name, "tf": 0.5, **more}))
        assert run["converged"] and run["engine"] == name
        (bus,) = (v["values"] for v in run["traces"]["variables"] if v["name"] == column)
        lowest[name] = min(value for value in bus if value is not None)
        assert len(_ok(client.get(f"{path}/disturbances"))["disturbances"]) == 1
    assert voltages[engine] == pytest.approx(voltages["andes"], abs=1e-4)
    # The bus stands at 0.96 pu, and the fault on it takes it far down in both.
    assert lowest["andes"] < 0.7 and lowest[engine] == pytest.approx(lowest["andes"], abs=0.05)

    jobs = _ok(client.get(f"{path}/jobs"))
    ran = {(job["kind"], job["request_summary"].get("engine")) for job in jobs}
    assert {("pflow", "andes"), ("pflow", engine)} <= ran
    assert {name for kind, name in ran if kind.startswith("tds")} == {"andes", engine}


@pytest.mark.parametrize("engine", [_with("andes"), _with("sienna")])
def test_an_analysis_starts_from_the_power_flow_its_request_describes(client: TestClient, engine: str) -> None:
    """And not from the one that ran last. A unit of this case is far past its reactive limit,
    one away from the reference bus, which not every engine holds."""
    path = _session(client, "kundur.raw", "machines.dyr")
    units = _ok(client.get(f"{path}/topology"))["generators"]
    unit = next(one for one in units if one["kind"] == "PV")
    at = unit["params"]["bus"]
    _ok(client.put(f"{path}/elements/PV/{unit['idx']}", json={"params": {"qmax": 0.5, "qmin": -0.5}}))
    limits = {"enforce_q_limits": True}

    def real(**body: Any) -> list[float]:
        found = _ok(client.post(f"{path}/eig", json={"engine": engine, **body}))
        return sorted(one["real"] for one in found["eigenvalues"])

    def start(**body: Any) -> float:
        more = {"dae_vars": [f"v Bus {at}"]} if engine == "andes" else {}
        run = _ok(client.post(f"{path}/tds", json={"engine": engine, "tf": 0.05, **more, **body}))
        name = f"v Bus {at}" if engine == "andes" else f"voltage|bus:{at}"
        (bus,) = (v["values"] for v in run["traces"]["variables"] if v["name"] == name)
        return float(bus[0])

    free, held = real(), real(pflow=limits)
    v_free, v_held = start(), start(pflow=limits)
    assert abs(v_free - v_held) > 1e-3 and held != pytest.approx(free, abs=1e-6)
    solved = _ok(client.post(f"{path}/pflow", json={"engine": engine, **limits}))
    # An engine balances the machines anew at the start of a run, to a tolerance of its own.
    assert solved["bus_voltages"][str(at)] == pytest.approx(v_held, abs=1e-5)
    assert (real(), start()) == (pytest.approx(free, abs=1e-6), pytest.approx(v_free, abs=1e-6))
    _ok(client.post(f"{path}/pflow", json={"engine": engine}))
    assert real(pflow=limits) == pytest.approx(held, abs=1e-6)
    refused = client.post(f"{path}/eig", json={"engine": engine, "pflow": {"method": "dc"}})
    assert refused.status_code == 422, refused.text


@pytest.mark.parametrize("engine", BESIDE_ANDES)
def test_a_run_an_engine_refuses_has_not_run_on_the_case(client: TestClient, engine: str) -> None:
    path = _session(client, "kundur.raw")  # no machine models
    refused = client.post(f"{path}/eig", json={"engine": engine})
    assert refused.status_code == 422, refused.text
    assert _ok(client.get(f"{path}/topology"))["state"] == "pre-setup"
    _ok(client.post(f"{path}/pflow", json={"engine": engine}))
    assert _ok(client.get(f"{path}/topology"))["state"] == "committed"


@pytest.mark.parametrize("engine", [_with("pandapower"), *BESIDE_ANDES])
def test_an_undo_after_a_run_of_each_gives_each_the_case_before(client: TestClient, engine: str) -> None:
    path = _session(client, "kundur.raw", "machines.dyr")
    both = ("andes", engine)

    def solved(name: str) -> dict[str, float]:
        found = _ok(client.post(f"{path}/pflow", json={"engine": name}))
        assert found["converged"]
        return dict(found["bus_voltages"])

    before = {name: solved(name) for name in both}
    load = _ok(client.get(f"{path}/topology"))["loads"][0]
    _ok(client.put(f"{path}/elements/PQ/{load['idx']}", json={"params": {"p0": 0.5 * load["params"]["p0"]}}))
    # What the runs left is of the case before the edit.
    refused = client.get(f"{path}/operating-point")
    assert refused.status_code == 409 and "changed" in refused.json()["detail"]
    after = {name: solved(name) for name in both}
    assert after[engine] == pytest.approx(after["andes"], abs=1e-4)
    assert max(abs(after["andes"][bus] - v) for bus, v in before["andes"].items()) > 1e-3
    undone = _ok(client.post(f"{path}/undo-last-edit"))
    assert undone["state"] == "pre-setup"
    assert {name: solved(name) for name in both} == {
        name: pytest.approx(found, abs=1e-9) for name, found in before.items()
    }


@pytest.mark.parametrize("engine", [_with("veragrid")])
def test_a_case_andes_has_no_models_for_opens_is_changed_kept_and_runs_elsewhere(
    client: TestClient, tmp_path: Path, engine: str
) -> None:
    document = whole_case(machines=True)
    exciter = DeviceRecord(
        key="gen:1-1/exciter", kind="AC7B", refs={"syn": "gen:1-1/machine"},
        params={name: float(value) for name, value in constants("AC7B")},
    )  # fmt: skip
    document = document.model_copy(update={"devices": [*document.devices, exciter]})
    machines = [
        d.model_copy(update={"kind": "GENROU", "params": {"Sn": d.params["Sn"], "Vn": 110.0, "M": 8.0, "D": 0.0}})
        if d.key == "gen:1-1/machine"
        else d
        for d in document.devices
    ]
    save_workbook(
        open_case(document.model_copy(update={"devices": machines}), {}), tmp_path / "ws" / "beyond.xlsx"
    )

    path = _session(client, "beyond.xlsx")
    listed = _ok(client.get(f"{path}/topology"))
    (held,) = [entry for entry in listed["controllers"] if entry["kind"] == "AC7B"]
    refused = client.post(f"{path}/eig", json={"engine": "andes"})
    assert refused.status_code == 422, refused.text
    assert [row["model"] for row in refused.json()["unsupported"]] == ["AC7B"]
    # Neither the refusal nor the engine it came from is in the way of an edit or a save.
    _ok(client.put(f"{path}/elements/PQ/{listed['loads'][0]['idx']}", json={"params": {"p0": 0.12}}))
    _ok(client.post(f"{path}/save", json={"filename": "kept.xlsx", "format": "tensa"}), 201)
    again = _session(client, "kept.xlsx")
    listed = _ok(client.get(f"{again}/topology"))
    assert [entry["key"] for entry in listed["controllers"] if entry["kind"] == "AC7B"] == [held["key"]]

    found = _ok(client.post(f"{again}/eig", json={"engine": engine}))
    assert found["engine"] == engine and found["mode_count"] > 0
    assert _ok(client.post(f"{again}/eig", json={"engine": "andes", "leave_out_unsupported": True}))["engine"] == "andes"
    # Read with no engine named, they are the modes of the last analysis.
    assert _ok(client.get(f"{again}/eig/modes/0/participation"))["engine"] == "andes"


def test_an_engine_without_the_operation_is_refused_and_named(client: TestClient) -> None:
    path = _session(client, "ieee14.raw")
    refused = client.post(f"{path}/cpf", json={"engine": "pandapower"})
    assert refused.status_code == 409
    told = refused.json()
    assert (told["category"], told["engines_with_op"]) == ("engine_unsupported", ["andes"])
    # And nothing is left behind: another engine has it.
    assert _ok(client.post(f"{path}/pflow", json={}))["converged"]


@pytest.mark.parametrize("engine", [_with("andes"), _with("sienna")])
def test_a_streamed_run_names_its_engine(client: TestClient, engine: str) -> None:
    path = _session(client, "kundur.raw", "machines.dyr")
    _ok(client.post(f"{path}/disturbances", json={"disturbances": [_FAULT]}))
    with websocket_session(client, f"/api/ws/{path.rsplit('/', 1)[1]}") as ws:
        assert json.loads(ws.receive_text())["type"] == "ready"
        ws.send_text(json.dumps({"type": "start_tds", "tf": 0.4, "engine": engine}))
        start = json.loads(ws.receive_text())
        assert (start["type"], start["engine"]) == ("stream_start", engine), start
        while True:
            message = ws.receive()
            if message.get("text") is not None:
                done = json.loads(message["text"])
                break
    assert (done["type"], done["engine"], done["converged"]) == ("done", engine, True), done


@pytest.mark.parametrize("engine", [_with("veragrid")])
def test_an_engine_that_does_not_stream_says_so(client: TestClient, engine: str) -> None:
    path = _session(client, "kundur.raw", "machines.dyr")
    with websocket_session(client, f"/api/ws/{path.rsplit('/', 1)[1]}") as ws:
        assert json.loads(ws.receive_text())["type"] == "ready"
        ws.send_text(json.dumps({"type": "start_tds", "tf": 0.4, "engine": engine}))
        refused = json.loads(ws.receive_text())
    assert refused["type"] == "error" and "batch" in refused["reason"], refused


@pytest.mark.parametrize("engine", [_with("andes"), *BESIDE_ANDES])
def test_a_run_on_several_engines_gives_each_answer_as_its_own_route_does(
    client: TestClient, engine: str
) -> None:
    path = _session(client, "kundur.raw", "machines.dyr")
    for routine in ("pflow", "eig"):
        body = {"routine": routine, "engines": [engine]}
        [outcome] = _ok(client.post(f"{path}/analyses", json=body))["outcomes"]
        assert outcome["problem"] is None
        alone = _ok(client.post(f"{path}/{routine}", json={"engine": engine}))
        both = outcome["result"]
        assert both.keys() == alone.keys()
        assert both["engine"] == engine
        if routine == "pflow":
            assert both["bus_voltages"] == pytest.approx(alone["bus_voltages"], abs=1e-6)
            assert both["line_flows"].keys() == alone["line_flows"].keys()
            assert both["keys"] == alone["keys"]
        else:
            assert both["mode_count"] == alone["mode_count"]
            assert both["state_names"] == alone["state_names"]
