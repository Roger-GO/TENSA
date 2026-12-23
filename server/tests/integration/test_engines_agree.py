"""The two engines agree on a time-domain run of the same case, through the API.

Kundur with its machines alone (the GENROU records of ``kundur_full.dyr``;
the exciters, governors and the case's own line trip are left out), the same
bus fault in both engines, constant-impedance loads in both: ANDES streams the
run over the WebSocket, Sienna runs it in batch, each result goes through
``POST /results/convert`` into a results document, and ``POST /compare`` holds
the two documents to each other. This is the like-for-like check of the Phase 1
spike (``design/multiengine/reports/phase-1-spike.md``, section 1), which found
the machine and network models the same in both engines to solver accuracy;
the bounds below say how close, and why.

Markers: ``sienna`` and ``integration``; skipped where the Sienna engine is
not available.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator
from functools import partial
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tensa.api.analysis_runs import add_disturbances
from tensa.api.app import make_app
from tensa.core.examples import _andes_cases_dir
from tensa.core.stream import decode_batch
from tensa.engines.sienna.environment import sienna_unavailable_reason
from tensa.engines.study_doc import Disturbance
from tests._ws import websocket_session

_REASON = sienna_unavailable_reason()

pytestmark = [
    pytest.mark.integration,
    pytest.mark.sienna,
    pytest.mark.skipif(_REASON is not None, reason=f"the Sienna engine is not available: {_REASON}"),
]

_TF = 5.0
# A three-phase fault on bus 8, the midpoint of the tie, from 1.0 s to 1.1 s.
_FAULT = {"kind": "fault", "bus_idx": 8, "tf": 1.0, "tc": 1.1, "xf": 0.0001, "rf": 0.0}


def _records(text: str, *models: str) -> str:
    """The records of these models in a PSS/E .dyr, each ended by its ``/``."""
    records = [r.strip() for r in text.split("/") if r.strip()]
    kept = [r for r in records if re.split(r"[\s,]+", r)[1].strip("'") in models]
    return "".join(f"{r} /\n" for r in kept)


def _ok(response: Any) -> Any:
    assert response.status_code == 200, response.text
    return response.json()


# Gives a session of an engine what acts in the run, before its power flow.
_Acts = Callable[[TestClient, str], None]


def _posted(*specs: dict[str, Any]) -> _Acts:
    """The disturbances of the route, the same for either engine."""

    def add(client: TestClient, sid: str) -> None:
        _ok(client.post(f"/api/sessions/{sid}/disturbances", json={"disturbances": list(specs)}))

    return add


def _neutral(engine: str, *disturbances: dict[str, Any]) -> _Acts:
    """Disturbances of a study document, given to the engine as a study gives them."""

    def add(client: TestClient, sid: str) -> None:
        manager = client.app.state.session_manager  # type: ignore[attr-defined]
        assert client.portal is not None
        acting = [Disturbance.model_validate(item) for item in disturbances]
        client.portal.call(
            partial(add_disturbances, manager, engine, sid, acting, "impedance", alone=True)
        )

    return add


def _the_same(client: TestClient, *disturbances: dict[str, Any], dyr: str = "kundur_genrou.dyr") -> Any:
    """A run of both engines through the same disturbances."""
    acts = {engine: _neutral(engine, *disturbances) for engine in ("andes", "sienna")}
    return _run_both(client, acts, dyr)


def _with_siennas_torque(acts: _Acts, dyr: str) -> _Acts:
    """``acts`` on an ANDES session whose machines have the damping that the torque
    Sienna's TGOV1 hands them comes to (the known difference ``tgov1-torque``): D
    raised by the machine's P_m0 on its own base. P_m0 is read from the power flow of
    a session of its own, since an ANDES System takes an edit only before one."""

    def add(client: TestClient, sid: str) -> None:
        created = client.post("/api/sessions", json={"engine": "andes"})
        assert created.status_code == 201, created.text
        other = str(created.json()["session_id"])
        _ok(client.post(f"/api/sessions/{other}/case", json={"primary_path": "kundur.raw", "addfiles": [dyr]}))
        outputs = _ok(client.post(f"/api/sessions/{other}/pflow", json={}))["generator_outputs"]
        client.delete(f"/api/sessions/{other}")
        generators = _ok(client.get(f"/api/sessions/{sid}/topology"))["generators"]
        machines = [entry for entry in generators if entry["kind"] == "GENROU"]
        assert len(machines) == 4
        for entry in machines:
            params = entry["params"]
            damping = float(params["D"]) + float(outputs[str(params["gen"])]["p"]) / float(params["Sn"])
            path = f"/api/sessions/{sid}/elements/GENROU/{entry['idx']}"
            _ok(client.put(path, json={"params": {"D": damping}}))
        acts(client, sid)

    return add


def _streamed(client: TestClient, sid: str) -> dict[str, Any]:
    """The run of an ANDES session over the WebSocket.

    ANDES streams its columns (Bus_<n>_v, Gen_<n>_omega, ...) at a step of
    1/120 s, which keeps its trapezoidal integration error below the
    differences held below."""
    with websocket_session(client, f"/api/ws/{sid}") as ws:
        ready = json.loads(ws.receive_text())
        assert ready["type"] == "ready", ready
        ws.send_text(json.dumps({"type": "start_tds", "tf": _TF, "h": 1 / 120}))
        start = json.loads(ws.receive_text())
        assert start["type"] == "stream_start", start
        names = start["metadata"]["var_columns"]
        times: list[float] = []
        rows: list[list[float]] = []
        while True:
            message = ws.receive()
            if message.get("text") is not None:
                done = json.loads(message["text"])
                assert done["type"] == "done" and done["converged"] is True, done
                break
            t, values = decode_batch(message["bytes"])
            times.extend(float(v) for v in t)
            rows.extend(values.tolist())
    variables = [{"name": name, "values": [row[i] for row in rows]} for i, name in enumerate(names)]
    return {"t": times, "variables": variables, "truncated": False}


def _batch(client: TestClient, sid: str) -> Any:
    """The run of a Sienna session."""
    run = _ok(client.post(f"/api/sessions/{sid}/tds", json={"tf": _TF, "load_model": "impedance"}))
    assert run["converged"] is True
    return run["traces"]


def _run_both(
    client: TestClient, acts: dict[str, _Acts], dyr: str = "kundur_genrou.dyr"
) -> dict[str, Any]:
    """Both engines' results documents of a run, and their comparison.

    One engine after the other: a session that waits while the other engine
    starts can be idle for so long that it is closed."""
    documents = {}
    for engine, traces_of in (("andes", _streamed), ("sienna", _batch)):
        created = client.post("/api/sessions", json={"engine": engine})
        assert created.status_code == 201, created.text
        sid = str(created.json()["session_id"])
        case = {"primary_path": "kundur.raw", "addfiles": [dyr]}
        _ok(client.post(f"/api/sessions/{sid}/case", json=case))
        # Before the power flow: an ANDES System takes a disturbance only
        # before setup, which the power flow commits.
        acts[engine](client, sid)
        assert _ok(client.post(f"/api/sessions/{sid}/pflow", json={}))["converged"] is True
        traces = traces_of(client, sid)
        keys = _ok(client.get(f"/api/sessions/{sid}/keys"))["keys"]
        body = {"kind": "tds", "engine": engine, "result": traces, "keys": keys}
        documents[engine] = _ok(client.post("/api/results/convert", json=body))["document"]
        client.delete(f"/api/sessions/{sid}")
    return {"documents": documents, "compare": _compare(client, documents["andes"], documents["sienna"])}


@pytest.fixture(scope="module")
def results(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    """The run with the fault, and the client of the app it ran in."""
    cases = _andes_cases_dir()
    assert cases is not None
    workspace = tmp_path_factory.mktemp("agree") / "ws"
    workspace.mkdir(mode=0o700)
    (workspace / "kundur.raw").write_bytes((cases / "kundur" / "kundur.raw").read_bytes())
    full = (cases / "kundur" / "kundur_full.dyr").read_text()
    for name, models in (("genrou", ("GENROU",)), ("governors", ("GENROU", "TGOV1"))):
        dyr = _records(full, *models)
        assert all(dyr.count(f"'{model}'") == 4 for model in models)
        (workspace / f"kundur_{name}.dyr").write_text(dyr)
    app = make_app(
        workspace=workspace,
        bind_host="127.0.0.1",
        bind_port=8000,
        extra_allowed_hosts=frozenset({"testserver"}),
        extra_allowed_origins=frozenset({"http://testserver", "http://localhost"}),
    )
    with TestClient(app) as client:
        fault = _posted(_FAULT)
        yield {**_run_both(client, {"andes": fault, "sienna": fault}), "client": client}


@pytest.fixture(scope="module")
def client(results: dict[str, Any]) -> TestClient:
    """The client of the module's app, still open while the tests run."""
    c: TestClient = results["client"]
    return c


def _rows(compared: dict[str, Any], quantity: str) -> list[dict[str, Any]]:
    rows = [row for row in compared["series"] if row["quantity"] == quantity]
    for row in rows:
        print(
            f"{quantity:12} {row['key']:10} max {row['max_diff']:.3e} at {row['max_diff_t']:.3f} s,"
            f" rms {row['rms_diff']:.3e}, swing {row['swing_ref']:.3e}"
        )
    return rows


def _document_of(document: dict[str, Any], series: list[dict[str, Any]]) -> dict[str, Any]:
    """``document`` with its series replaced, its tables left out."""
    return {**document, "series": series, "tables": {}}


def _after(document: dict[str, Any], quantity: str, t0: float) -> dict[str, Any]:
    """The document's series of one quantity, from ``t0`` on."""
    series = []
    for s in document["series"]:
        if s["quantity"] != quantity:
            continue
        kept = [(t, y) for t, y in zip(s["t"], s["y"], strict=True) if t >= t0]
        series.append({**s, "t": [t for t, _ in kept], "y": [y for _, y in kept]})
    return _document_of(document, series)


def _relative_angles(document: dict[str, Any], reference: str) -> dict[str, Any]:
    """Each bus's angle less the reference bus's, as ``angle`` series (the
    times of one document are the same for all its series)."""
    angles = {s["of"]: s for s in document["series"] if s["quantity"] == "angle"}
    ref = angles[reference]["y"]
    series = [
        {**s, "y": [None if a is None or r is None else a - r for a, r in zip(s["y"], ref, strict=True)]}
        for key, s in angles.items()
        if key != reference
    ]
    return _document_of(document, series)


def _compare(client: TestClient, reference: dict[str, Any], comparison: dict[str, Any]) -> Any:
    return _ok(client.post("/api/compare", json={"reference": reference, "comparison": comparison}))


def test_every_machine_and_bus_is_compared(results: dict[str, Any]) -> None:
    compared = results["compare"]
    assert len(_rows(compared, "rotor_speed")) == 4
    assert len(_rows(compared, "voltage")) == 10
    assert len(_rows(compared, "angle")) == 10


def test_rotor_speeds_agree_to_solver_accuracy(results: dict[str, Any]) -> None:
    """The spike found 1.0e-5 pu on a swing of 1.0e-2 with these models; this
    run gives 5.0e-6 pu on a swing of 9.2e-3. Held at 2e-5 pu and a quarter of
    a percent of the swing, so a change of either engine's machine or network
    model, which moves them by far more, fails here."""
    for row in _rows(results["compare"], "rotor_speed"):
        assert row["swing_ref"] > 5e-3, row
        assert row["max_diff"] <= 2e-5, row
        assert row["max_diff"] <= 2.5e-3 * row["swing_ref"], row


def test_bus_voltages_agree_once_the_fault_is_cleared(results: dict[str, Any], client: TestClient) -> None:
    """At the instant the fault is applied the engines record the value on
    either side of the step (the whole run's largest difference, at
    t = 1.000 s, is the depth of the fault), so the voltages are held from
    1.2 s on, after it is cleared at 1.1 s."""
    for row in _rows(results["compare"], "voltage"):
        assert row["max_diff_t"] == pytest.approx(_FAULT["tf"], abs=1e-6), row
    docs = results["documents"]
    after = _compare(client, _after(docs["andes"], "voltage", 1.2), _after(docs["sienna"], "voltage", 1.2))
    # This run: at most 2.3e-4 pu, RMS below 3e-5 pu (the spike: RMS 5e-5 to
    # 9e-5 pu). Held at about three times that.
    for row in _rows(after, "voltage"):
        assert row["max_diff"] <= 7e-4, row
        assert row["rms_diff"] <= 1e-4, row


def test_relative_bus_angles_agree(results: dict[str, Any], client: TestClient) -> None:
    """Absolute bus angles drift with the system's frequency in a frame each
    engine chooses (they differ by up to pi here), so they are compared against
    the reference bus, bus 1: what the network carries. Over the whole run the
    largest differences are at the fault's two steps (1.0 s and 1.1 s), where
    the engines record either side of a step, so the angles are held from
    1.2 s on."""
    docs = results["documents"]
    whole = _compare(
        client, _relative_angles(docs["andes"], "bus:1"), _relative_angles(docs["sienna"], "bus:1")
    )
    for row in _rows(whole, "angle"):
        assert min(abs(row["max_diff_t"] - 1.0), abs(row["max_diff_t"] - 1.1)) <= 1e-6, row
    relative = _compare(
        client,
        _relative_angles(_after(docs["andes"], "angle", 1.2), "bus:1"),
        _relative_angles(_after(docs["sienna"], "angle", 1.2), "bus:1"),
    )
    rows = _rows(relative, "angle")
    assert len(rows) == 9
    # This run: at most 4.5e-4 rad on swings of up to 0.4 rad (0.13 percent);
    # the spike: 1.3e-3 rad for relative rotor angles. Held at 1.5e-3 rad and
    # half a percent of the swing.
    for row in rows:
        assert row["max_diff"] <= 1.5e-3, row
        assert row["max_diff"] <= 5e-3 * row["swing_ref"], row


def _held_to_each_other(client: TestClient, run: dict[str, Any], since: float) -> None:
    """The rotor speeds over the whole run, and the voltages and relative
    angles from ``since`` on, within the bounds of the run with the fault."""
    speeds = _rows(run["compare"], "rotor_speed")
    assert len(speeds) == 4
    for row in speeds:
        assert row["swing_ref"] > 1e-4, row
        assert row["max_diff"] <= 2e-5, row
    docs = run["documents"]
    andes, sienna = (_after(docs[name], "voltage", since) for name in ("andes", "sienna"))
    for row in _rows(_compare(client, andes, sienna), "voltage"):
        assert row["max_diff"] <= 7e-4, row
        assert row["rms_diff"] <= 1e-4, row
    andes, sienna = (
        _relative_angles(_after(docs[name], "angle", since), "bus:1") for name in ("andes", "sienna")
    )
    for row in _rows(_compare(client, andes, sienna), "angle"):
        assert row["max_diff"] <= 1.5e-3, row


def test_a_load_step_agrees(client: TestClient) -> None:
    """The load of bus 7 takes a tenth more MW and 60 MVAr more at 1 s, as a
    constant impedance in both engines."""
    created = client.post("/api/sessions", json={"engine": "andes"})
    sid = str(created.json()["session_id"])
    topology = _ok(client.post(f"/api/sessions/{sid}/case", json={"primary_path": "kundur.raw"}))
    client.delete(f"/api/sessions/{sid}")
    load = next(item for item in topology["loads"] if item["params"]["bus"] == 7)
    base = 100.0
    step = {
        "kind": "load_step",
        "target": load["key"],
        "t": 1.0,
        "p_mw": 1.1 * base * load["params"]["p0"],
        "q_mvar": base * load["params"]["q0"] + 60.0,
    }
    _held_to_each_other(client, _the_same(client, step), 1.05)


def test_a_line_that_is_closed_again_agrees(client: TestClient) -> None:
    """One of the circuits of the tie opens at 1 s and closes at 2 s."""
    switched = [
        {"kind": "branch_trip", "target": "branch:7-8-1", "t": 1.0},
        {"kind": "branch_close", "target": "branch:7-8-1", "t": 2.0},
    ]
    _held_to_each_other(client, _the_same(client, *switched), 2.05)


@pytest.mark.parametrize("dyr", ["kundur_genrou.dyr", "kundur_governors.dyr"])
def test_a_step_of_a_power_reference_agrees(client: TestClient, dyr: str) -> None:
    """Machine 1 is asked for 50 MW less at 1 s: as its mechanical power where
    it has no governor, and as the reference of its TGOV1 where it has. The TGOV1 of
    the engines differ in the torque they hand the machine, which moves the speeds by
    9.4e-5 pu here, and ANDES's machines are given the damping it comes to."""
    step = {
        "kind": "setpoint",
        "target": "gen:1-1",
        "t": 1.0,
        "signal": "p_ref",
        "value": -0.5,
        "method": "+",
    }
    acts = {engine: _neutral(engine, step) for engine in ("andes", "sienna")}
    if dyr == "kundur_governors.dyr":
        acts["andes"] = _with_siennas_torque(acts["andes"], dyr)
    _held_to_each_other(client, _run_both(client, acts, dyr), 1.05)
