"""End-to-end HTTP integration tests for case-load + topology + PF endpoints.

These tests stand up a FastAPI app pointed at a real workspace with the
IEEE 14 case files copied in, drive it via httpx ASGITransport, and assert
on full request/response round-trips through the SessionManager and into a
real worker subprocess running ANDES.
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
    """Return ANDES's bundled IEEE 14 case directory (read-only source for
    fixtures)."""
    pytest.importorskip("andes")
    import andes

    return Path(andes.__file__).parent / "cases" / "ieee14"


def _copy_ieee14_files(src: Path, dst: Path, names: list[str]) -> None:
    """Copy a subset of IEEE 14 fixtures into the test workspace."""
    for name in names:
        shutil.copy2(src / name, dst / name)


@pytest.fixture
async def app_workspace(tmp_path: Path) -> AsyncIterator[tuple[httpx.AsyncClient, Path]]:
    """Spin up a FastAPI app over an isolated workspace seeded with the IEEE
    14 .raw + .dyr fixtures. Yields the httpx client and the workspace path
    so individual tests can assert on file presence / placement."""
    workspace = tmp_path / "ws"
    workspace.mkdir(mode=0o700)
    src = _bundled_ieee14_dir()
    _copy_ieee14_files(src, workspace, ["ieee14.raw", "ieee14.dyr"])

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
        ) as client:
            yield client, workspace
    finally:
        await mgr.shutdown()


async def _create_session(client: httpx.AsyncClient) -> str:
    resp = await client.post("/api/sessions")
    assert resp.status_code == 201, resp.text
    return str(resp.json()["session_id"])


@pytest.mark.integration
async def test_load_case_returns_topology(
    app_workspace: tuple[httpx.AsyncClient, Path],
) -> None:
    client, _ws = app_workspace
    sid = await _create_session(client)

    resp = await client.post(
        f"/api/sessions/{sid}/case",
        json={"primary_path": "ieee14.raw"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["state"] == "pre-setup"
    assert len(body["buses"]) == 14


@pytest.mark.integration
async def test_load_case_with_addfile(
    app_workspace: tuple[httpx.AsyncClient, Path],
) -> None:
    client, _ws = app_workspace
    sid = await _create_session(client)
    resp = await client.post(
        f"/api/sessions/{sid}/case",
        json={"primary_path": "ieee14.raw", "addfiles": ["ieee14.dyr"]},
    )
    assert resp.status_code == 200, resp.text


@pytest.mark.integration
async def test_load_case_traversal_returns_400(
    app_workspace: tuple[httpx.AsyncClient, Path],
) -> None:
    client, _ws = app_workspace
    sid = await _create_session(client)
    resp = await client.post(
        f"/api/sessions/{sid}/case",
        json={"primary_path": "../../etc/passwd"},
    )
    assert resp.status_code == 400, resp.text


@pytest.mark.integration
async def test_load_case_absolute_path_returns_400(
    app_workspace: tuple[httpx.AsyncClient, Path],
) -> None:
    client, _ws = app_workspace
    sid = await _create_session(client)
    resp = await client.post(
        f"/api/sessions/{sid}/case",
        json={"primary_path": "/etc/passwd"},
    )
    assert resp.status_code == 400, resp.text


@pytest.mark.integration
async def test_load_case_missing_file_returns_400(
    app_workspace: tuple[httpx.AsyncClient, Path],
) -> None:
    client, _ws = app_workspace
    sid = await _create_session(client)
    resp = await client.post(
        f"/api/sessions/{sid}/case",
        json={"primary_path": "no-such-case.xlsx"},
    )
    assert resp.status_code == 400, resp.text


@pytest.mark.integration
async def test_load_case_unknown_session_returns_404(
    app_workspace: tuple[httpx.AsyncClient, Path],
) -> None:
    client, _ws = app_workspace
    resp = await client.post(
        "/api/sessions/does-not-exist/case",
        json={"primary_path": "ieee14.raw"},
    )
    assert resp.status_code == 404, resp.text


@pytest.mark.integration
async def test_topology_before_load_returns_409(
    app_workspace: tuple[httpx.AsyncClient, Path],
) -> None:
    client, _ws = app_workspace
    sid = await _create_session(client)
    resp = await client.get(
        f"/api/sessions/{sid}/topology",
    )
    assert resp.status_code == 409, resp.text


@pytest.mark.integration
async def test_run_pflow_after_load_returns_converged(
    app_workspace: tuple[httpx.AsyncClient, Path],
) -> None:
    client, _ws = app_workspace
    sid = await _create_session(client)
    await client.post(
        f"/api/sessions/{sid}/case",
        json={"primary_path": "ieee14.raw"},
    )
    resp = await client.post(
        f"/api/sessions/{sid}/pflow",
        json={},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["converged"] is True
    assert body["iterations"] <= 10
    assert isinstance(body["bus_voltages"], dict)
    # 14 buses → 14 voltage entries
    assert len(body["bus_voltages"]) == 14
    # v3.1 Unit 5b: the routine is mirrored as a job; the response carries the
    # job_id and GET /jobs/{id} returns the matching done record.
    job_id = body["job_id"]
    assert isinstance(job_id, str) and job_id
    job = await client.get(
        f"/api/sessions/{sid}/jobs/{job_id}",
    )
    assert job.status_code == 200, job.text
    assert job.json()["kind"] == "pflow"
    assert job.json()["status"] == "done"

    # Topology after PF reflects the committed state
    topo_resp = await client.get(
        f"/api/sessions/{sid}/topology",
    )
    assert topo_resp.json()["state"] == "committed"


@pytest.mark.integration
async def test_pflow_returns_line_flows(
    app_workspace: tuple[httpx.AsyncClient, Path],
) -> None:
    """``PflowResult.line_flows`` is populated on a converged IEEE 14 PF."""
    client, _ws = app_workspace
    sid = await _create_session(client)
    await client.post(
        f"/api/sessions/{sid}/case",
        json={"primary_path": "ieee14.raw"},
    )
    resp = await client.post(
        f"/api/sessions/{sid}/pflow",
        json={},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    line_flows = body["line_flows"]
    assert isinstance(line_flows, dict)
    # IEEE 14 has 20 branches; we expect a non-zero count and shape on each.
    assert len(line_flows) > 0
    for line_idx, flow in line_flows.items():
        assert isinstance(line_idx, str)
        assert "p" in flow
        assert "q" in flow
        assert "from_idx" in flow
        assert "to_idx" in flow
        assert isinstance(flow["p"], (int, float))
        assert isinstance(flow["q"], (int, float))
    # At least one branch carries non-trivial real power (MW), confirming
    # the values aren't all zero.
    assert any(abs(flow["p"]) > 1.0 for flow in line_flows.values())


@pytest.mark.integration
async def test_pflow_line_flows_report_both_ends_and_the_loading(
    app_workspace: tuple[httpx.AsyncClient, Path],
) -> None:
    """Each line reports the power at its far end, its loss, and (when the case
    rates it) its rating and loading, on the wire."""
    client, _ws = app_workspace
    sid = await _create_session(client)
    await client.post(f"/api/sessions/{sid}/case", json={"primary_path": "ieee14.raw"})
    resp = await client.post(f"/api/sessions/{sid}/pflow", json={})
    assert resp.status_code == 200, resp.text
    line_flows = resp.json()["line_flows"]
    assert len(line_flows) == 20
    for flow in line_flows.values():
        assert flow["loss"] == pytest.approx(flow["p"] + flow["p_to"])
        assert flow["loss"] >= 0.0
        assert flow["rate_a"] > 0.0
        s_max = max(
            (flow["p"] ** 2 + flow["q"] ** 2) ** 0.5,
            (flow["p_to"] ** 2 + flow["q_to"] ** 2) ** 0.5,
        )
        assert flow["loading_pct"] == pytest.approx(s_max / flow["rate_a"] * 100.0)
    # Power enters one end and leaves the other: the busiest branch shows it.
    busiest = max(line_flows.values(), key=lambda f: abs(f["p"]))
    assert busiest["p"] * busiest["p_to"] < 0.0


@pytest.mark.integration
async def test_pflow_generator_outputs_report_the_reactive_limits(
    app_workspace: tuple[httpx.AsyncClient, Path],
) -> None:
    client, _ws = app_workspace
    sid = await _create_session(client)
    await client.post(f"/api/sessions/{sid}/case", json={"primary_path": "ieee14.raw"})
    resp = await client.post(f"/api/sessions/{sid}/pflow", json={})
    assert resp.status_code == 200, resp.text
    outputs = resp.json()["generator_outputs"]
    assert outputs
    for out in outputs.values():
        assert out["q_min"] < out["q_max"]
    # Without Q-limit enforcement, the generator on bus 2 solves past its 15 MVAr.
    assert outputs["2"]["q_max"] == pytest.approx(15.0)
    assert outputs["2"]["q"] > outputs["2"]["q_max"]


@pytest.mark.integration
async def test_pflow_with_no_body_fields_reports_the_default_settings(
    app_workspace: tuple[httpx.AsyncClient, Path],
) -> None:
    client, _ws = app_workspace
    sid = await _create_session(client)
    await client.post(f"/api/sessions/{sid}/case", json={"primary_path": "ieee14.raw"})
    resp = await client.post(f"/api/sessions/{sid}/pflow", json={})
    assert resp.status_code == 200, resp.text
    assert resp.json()["settings"] == {
        "tolerance": 1e-6,
        "max_iterations": 25,
        "flat_start": False,
        "enforce_q_limits": False,
        "method": "NR",
        "n_factorize": 4,
        "linesearch": True,
    }


@pytest.mark.integration
async def test_pflow_settings_in_the_body_apply_to_that_run_only(
    app_workspace: tuple[httpx.AsyncClient, Path],
) -> None:
    client, _ws = app_workspace
    sid = await _create_session(client)
    await client.post(f"/api/sessions/{sid}/case", json={"primary_path": "ieee14.raw"})
    url = f"/api/sessions/{sid}/pflow"

    held = await client.post(
        url,
        json={"enforce_q_limits": True, "tolerance": 1e-8, "max_iterations": 40, "flat_start": True},
    )
    assert held.status_code == 200, held.text
    body = held.json()
    assert body["converged"] is True
    assert body["settings"] == {
        "tolerance": 1e-8,
        "max_iterations": 40,
        "flat_start": True,
        "enforce_q_limits": True,
        "method": "NR",
        "n_factorize": 4,
        "linesearch": True,
    }
    # The generator on bus 2 is held at its 15 MVAr limit instead of solving to 30.
    assert body["generator_outputs"]["2"]["q"] == pytest.approx(15.0, abs=1e-3)

    free = await client.post(url, json={})
    assert free.json()["settings"]["enforce_q_limits"] is False
    assert free.json()["generator_outputs"]["2"]["q"] > 30.0
    # The job record keeps what the run was asked to do.
    job = await client.get(f"/api/sessions/{sid}/jobs/{body['job_id']}")
    assert job.json()["request_summary"]["enforce_q_limits"] is True


@pytest.mark.integration
async def test_pflow_that_does_not_converge_says_so_with_its_settings_and_no_summary(
    app_workspace: tuple[httpx.AsyncClient, Path],
) -> None:
    client, _ws = app_workspace
    sid = await _create_session(client)
    await client.post(f"/api/sessions/{sid}/case", json={"primary_path": "ieee14.raw"})
    url = f"/api/sessions/{sid}/pflow"

    resp = await client.post(url, json={"max_iterations": 1})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["converged"] is False
    assert body["iterations"] == 2
    assert body["settings"]["max_iterations"] == 1
    assert body["summary"] is None

    retry = await client.post(url, json={"max_iterations": 25})
    assert retry.json()["converged"] is True


@pytest.mark.integration
@pytest.mark.parametrize(
    "payload",
    [
        {"tolerance": 0},
        {"tolerance": 0.5},
        {"max_iterations": 0},
        {"max_iterations": 100000},
        {"flat_start": "sometimes"},
        {"method": "newton"},
        {"n_factorize": 0},
        {"solver": "NR"},  # a setting this request does not have
    ],
)
async def test_pflow_refuses_a_setting_out_of_range_and_stays_usable(
    app_workspace: tuple[httpx.AsyncClient, Path], payload: dict[str, object]
) -> None:
    client, _ws = app_workspace
    sid = await _create_session(client)
    await client.post(f"/api/sessions/{sid}/case", json={"primary_path": "ieee14.raw"})
    url = f"/api/sessions/{sid}/pflow"

    resp = await client.post(url, json=payload)
    assert resp.status_code == 422, resp.text
    # Refused before anything ran: the case is still editable.
    topology = await client.get(f"/api/sessions/{sid}/topology")
    assert topology.json()["state"] == "pre-setup"
    assert (await client.post(url, json={})).status_code == 200


@pytest.mark.integration
async def test_pflow_returns_the_system_summary(
    app_workspace: tuple[httpx.AsyncClient, Path],
) -> None:
    client, _ws = app_workspace
    sid = await _create_session(client)
    await client.post(f"/api/sessions/{sid}/case", json={"primary_path": "ieee14.raw"})
    resp = await client.post(f"/api/sessions/{sid}/pflow", json={})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    s = body["summary"]
    assert set(s) == {
        "generation_p", "generation_q", "load_p", "load_q", "shunt_p", "shunt_q",
        "loss_p", "loss_q", "slack_p", "slack_q",
    }  # fmt: skip
    # The books balance, and the totals are the rows' sums.
    assert s["generation_p"] - s["load_p"] - s["shunt_p"] - s["loss_p"] == pytest.approx(0, abs=1e-3)
    assert s["generation_q"] - s["load_q"] - s["shunt_q"] - s["loss_q"] == pytest.approx(0, abs=1e-3)
    assert s["generation_p"] == pytest.approx(
        sum(g["p"] for g in body["generator_outputs"].values())
    )
    assert s["loss_p"] == pytest.approx(sum(f["loss"] for f in body["line_flows"].values()))
    assert s["slack_p"] == pytest.approx(body["generator_outputs"]["1"]["p"])


@pytest.mark.integration
async def test_pflow_line_rating_is_a_topology_param_and_editable(
    app_workspace: tuple[httpx.AsyncClient, Path],
) -> None:
    """A line's rating shows in the topology and a client can change it before
    the run; the loading then follows it."""
    client, _ws = app_workspace
    sid = await _create_session(client)
    topology = (
        await client.post(f"/api/sessions/{sid}/case", json={"primary_path": "ieee14.raw"})
    ).json()
    line = topology["lines"][0]
    assert line["params"]["rate_a"] > 0.0

    edited = await client.put(
        f"/api/sessions/{sid}/elements/Line/{line['idx']}", json={"params": {"rate_a": 25.0}}
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["params"]["rate_a"] == 25.0

    flow = (await client.post(f"/api/sessions/{sid}/pflow", json={})).json()["line_flows"][
        str(line["idx"])
    ]
    assert flow["rate_a"] == 25.0
    s_max = max(
        (flow["p"] ** 2 + flow["q"] ** 2) ** 0.5,
        (flow["p_to"] ** 2 + flow["q_to"] ** 2) ** 0.5,
    )
    assert flow["loading_pct"] == pytest.approx(s_max / 25.0 * 100.0)


@pytest.mark.integration
async def test_topology_includes_params(
    app_workspace: tuple[httpx.AsyncClient, Path],
) -> None:
    """``TopologyEntry.params`` is populated for buses + generators."""
    client, _ws = app_workspace
    sid = await _create_session(client)
    resp = await client.post(
        f"/api/sessions/{sid}/case",
        json={"primary_path": "ieee14.raw", "addfiles": ["ieee14.dyr"]},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["buses"], "expected non-empty buses"
    bus0 = body["buses"][0]
    assert "params" in bus0
    # IEEE 14 buses always have Vn, vmax, vmin
    assert "Vn" in bus0["params"]
    assert "vmax" in bus0["params"]
    assert "vmin" in bus0["params"]
    assert isinstance(bus0["params"]["Vn"], (int, float))

    # Generators are PV/Slack pre-setup (GENROU/GENCLS show up after addfile
    # has been parsed; they're in ``generators``).
    assert body["generators"], "expected at least one generator"
    gen0 = body["generators"][0]
    assert "params" in gen0
    # Sn / Vn / bus are always present on PV/Slack/GENROU/GENCLS
    assert "Sn" in gen0["params"] or "bus" in gen0["params"]


@pytest.mark.integration
async def test_topology_reports_the_case_frequency(
    app_workspace: tuple[httpx.AsyncClient, Path],
) -> None:
    """``freq_hz`` is the case's own base frequency on a load and on a plain
    read: 60 for IEEE 14, and 50 once the RAW header says so."""
    client, ws = app_workspace

    sid = await _create_session(client)
    loaded = await client.post(
        f"/api/sessions/{sid}/case",
        json={"primary_path": "ieee14.raw"},
    )
    assert loaded.status_code == 200, loaded.text
    assert loaded.json()["freq_hz"] == 60.0
    read = await client.get(f"/api/sessions/{sid}/topology")
    assert read.json()["freq_hz"] == 60.0

    # The base frequency is the sixth field of the RAW header line.
    raw = (ws / "ieee14.raw").read_text(encoding="latin-1")
    header, rest = raw.split("\n", 1)
    assert "60.00" in header
    (ws / "ieee14_50hz.raw").write_text(
        header.replace("60.00", "50.00", 1) + "\n" + rest, encoding="latin-1"
    )
    sid50 = await _create_session(client)
    loaded50 = await client.post(
        f"/api/sessions/{sid50}/case",
        json={"primary_path": "ieee14_50hz.raw"},
    )
    assert loaded50.status_code == 200, loaded50.text
    assert loaded50.json()["freq_hz"] == 50.0


@pytest.mark.integration
async def test_topology_names_the_buses_the_case_gives_no_rated_voltage(
    app_workspace: tuple[httpx.AsyncClient, Path],
) -> None:
    """``buses_without_vn`` is empty for a case that rates its buses, and lists
    every bus of one that does not (MATPOWER's ``case14.m`` has a baseKV of 0, so
    ANDES holds its 110 kV fill-in), on a load and on a plain read."""
    client, ws = app_workspace
    shutil.copy2(_bundled_ieee14_dir().parent / "matpower" / "case14.m", ws)

    rated = await _create_session(client)
    loaded = await client.post(f"/api/sessions/{rated}/case", json={"primary_path": "ieee14.raw"})
    assert loaded.status_code == 200, loaded.text
    assert loaded.json()["buses_without_vn"] == []

    unrated = await _create_session(client)
    loaded = await client.post(f"/api/sessions/{unrated}/case", json={"primary_path": "case14.m"})
    assert loaded.status_code == 200, loaded.text
    assert loaded.json()["buses_without_vn"] == list(range(1, 15))
    read = await client.get(f"/api/sessions/{unrated}/topology")
    assert read.json()["buses_without_vn"] == list(range(1, 15))
    # The fill-in is still what the bus's params say, and is no base.
    assert {b["params"]["Vn"] for b in read.json()["buses"]} == {110}


@pytest.mark.integration
async def test_topology_lists_the_events_the_case_file_defines(
    app_workspace: tuple[httpx.AsyncClient, Path],
) -> None:
    """``events`` names what a run applies besides what the client schedules:
    nothing for IEEE 14, and the line trip that ``kundur_full.xlsx`` defines at
    2 s, on a load and on a plain read. A fault the client commits is not added."""
    client, ws = app_workspace
    shutil.copy2(_bundled_ieee14_dir().parent / "kundur" / "kundur_full.xlsx", ws)

    plain = await _create_session(client)
    loaded = await client.post(f"/api/sessions/{plain}/case", json={"primary_path": "ieee14.raw"})
    assert loaded.status_code == 200, loaded.text
    assert loaded.json()["events"] == []

    kundur = await _create_session(client)
    loaded = await client.post(
        f"/api/sessions/{kundur}/case", json={"primary_path": "kundur_full.xlsx"}
    )
    assert loaded.status_code == 200, loaded.text
    trip = {
        "source": "case",
        "kind": "toggle",
        "t": 2.0,
        "name": "Toggler_1",
        "tc": None,
        "model": "Line",
        "dev_idx": "Line_8",
        "src": None,
        "method": None,
        "amount": None,
        "disturbance": {"kind": "branch_trip", "target": "branch:8-9-2", "t": 2.0},
    }
    assert loaded.json()["events"] == [trip]
    added = await client.post(
        f"/api/sessions/{kundur}/disturbances",
        json={"disturbances": [{"kind": "fault", "bus_idx": 3, "tf": 1.0, "tc": 1.1}]},
    )
    assert added.status_code in (200, 201), added.text
    read = await client.get(f"/api/sessions/{kundur}/topology")
    assert read.json()["events"] == [trip]


@pytest.mark.integration
async def test_topology_line_params_include_r_x(
    app_workspace: tuple[httpx.AsyncClient, Path],
) -> None:
    client, _ws = app_workspace
    sid = await _create_session(client)
    await client.post(
        f"/api/sessions/{sid}/case",
        json={"primary_path": "ieee14.raw"},
    )
    topo_resp = await client.get(
        f"/api/sessions/{sid}/topology",
    )
    assert topo_resp.status_code == 200
    body = topo_resp.json()
    assert body["lines"], "expected non-empty lines"
    line0 = body["lines"][0]
    assert "r" in line0["params"]
    assert "x" in line0["params"]


@pytest.mark.integration
async def test_run_pflow_before_load_returns_409(
    app_workspace: tuple[httpx.AsyncClient, Path],
) -> None:
    client, _ws = app_workspace
    sid = await _create_session(client)
    resp = await client.post(
        f"/api/sessions/{sid}/pflow",
        json={},
    )
    assert resp.status_code == 409, resp.text


@pytest.mark.integration
async def test_reload_returns_to_pre_setup(
    app_workspace: tuple[httpx.AsyncClient, Path],
) -> None:
    client, _ws = app_workspace
    sid = await _create_session(client)
    await client.post(
        f"/api/sessions/{sid}/case",
        json={"primary_path": "ieee14.raw"},
    )
    await client.post(
        f"/api/sessions/{sid}/pflow",
        json={},
    )
    # State is committed
    topo = await client.get(
        f"/api/sessions/{sid}/topology",
    )
    assert topo.json()["state"] == "committed"

    # Reload returns to pre-setup
    reload_resp = await client.post(
        f"/api/sessions/{sid}/reload",
    )
    assert reload_resp.status_code == 200
    assert reload_resp.json()["state"] == "pre-setup"


@pytest.mark.integration
async def test_operating_point_after_pflow_matches_pflow(
    app_workspace: tuple[httpx.AsyncClient, Path],
) -> None:
    """GET /operating-point returns the solved bus V/θ without re-running.
    After a PF it must agree with the PF result (reads the same arrays)."""
    client, _ws = app_workspace
    sid = await _create_session(client)
    await client.post(
        f"/api/sessions/{sid}/case",
        json={"primary_path": "ieee14.raw"},
    )
    pf = await client.post(
        f"/api/sessions/{sid}/pflow",
        json={},
    )
    assert pf.status_code == 200, pf.text

    op = await client.get(
        f"/api/sessions/{sid}/operating-point",
    )
    assert op.status_code == 200, op.text
    body = op.json()
    assert body["converged"] is True
    assert len(body["bus_voltages"]) == 14
    assert body["bus_voltages"] == pf.json()["bus_voltages"]
    assert body["bus_angles"] == pf.json()["bus_angles"]
    # It ran nothing, so it has no settings or totals of a run to report.
    assert body["settings"] is None
    assert body["summary"] is None


@pytest.mark.integration
async def test_operating_point_before_any_run_says_there_is_none(
    app_workspace: tuple[httpx.AsyncClient, Path],
) -> None:
    """Before setup the buses have no values: that is an answer, not a server error."""
    client, _ws = app_workspace
    sid = await _create_session(client)
    await client.post(f"/api/sessions/{sid}/case", json={"primary_path": "ieee14.raw"})
    resp = await client.get(f"/api/sessions/{sid}/operating-point")
    assert resp.status_code == 200, resp.text
    assert resp.json()["converged"] is False
    assert resp.json()["bus_voltages"] == {}


@pytest.mark.integration
async def test_operating_point_before_load_returns_409(
    app_workspace: tuple[httpx.AsyncClient, Path],
) -> None:
    """No case loaded → the read-only operating-point endpoint 409s, same as
    other routines that require a loaded system."""
    client, _ws = app_workspace
    sid = await _create_session(client)
    resp = await client.get(
        f"/api/sessions/{sid}/operating-point",
    )
    assert resp.status_code == 409, resp.text


@pytest.mark.integration
async def test_a_file_that_is_no_case_is_refused_by_its_name_alone(
    app_workspace: tuple[httpx.AsyncClient, Path],
) -> None:
    client, workspace = app_workspace
    (workspace / "junk.raw").write_text("this is not a PSS/E case\n1, 2, 3\n", encoding="utf-8")
    sid = await _create_session(client)
    resp = await client.post(f"/api/sessions/{sid}/case", json={"primary_path": "junk.raw"})
    assert resp.status_code == 422, resp.text
    detail = resp.json()["detail"]
    assert "'junk.raw'" in detail and str(workspace) not in detail and workspace.name not in detail
