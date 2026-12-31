"""The Sienna engine through the real API, against the real Julia runtime.

A real FastAPI app over an ASGI transport, with real worker subprocesses (the
fixture pattern of ``tests/integration/test_keys_api.py``, with the session
manager given the workspace as ``make_app`` gives it). A Sienna worker starts
Julia, which takes a minute or more, and its first case and power flow take
about as long again, so the module shares one app and one session (``world``),
whose runs name their engine, and which loads its cases one after another.
Only the test of a second session at once, the one that kills the worker and the
samples script start Julia again. Nothing asserts a time.

Skipped where ``sienna_unavailable_reason()`` is not ``None`` (CI has no Julia);
a machine with ``TENSA_JULIA`` and ``TENSA_SIENNA_PROJECT`` set runs every test.
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest
import pytest_asyncio

from tensa.api.app import make_app
from tensa.core.examples import _andes_cases_dir
from tensa.core.session import SessionManager
from tensa.core.session_dirs import OWNER_MARKER_NAME, SESSIONS_DIRNAME, pid_is_alive
from tensa.engines.ops import ENGINE_OPS
from tensa.engines.sienna.environment import sienna_unavailable_reason

_REASON = sienna_unavailable_reason()

pytestmark = [
    pytest.mark.integration,
    pytest.mark.sienna,
    pytest.mark.skipif(_REASON is not None, reason=f"the Sienna engine is not available: {_REASON}"),
    pytest.mark.asyncio(loop_scope="module"),
]

_SAMPLES = Path(__file__).parents[1] / "unit" / "sienna_samples"
_SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "make_sienna_samples.py"

# A first Sienna op waits for Julia; nothing here should take ten minutes.
_LONG = httpx.Timeout(600.0, connect=10.0)
# Any one request of the route sweep; a route that hangs fails the test.
_SWEEP_REQUEST_SECONDS = 120.0

_SIENNA_OPS = sorted(ENGINE_OPS["sienna"])

# The case files the module loads, from ANDES's cases folder, by the name they
# have in the workspace.
_CASES = {
    "kundur.raw": "kundur/kundur.raw",
    "kundur_full.dyr": "kundur/kundur_full.dyr",
    "ieee39.raw": "ieee39/ieee39.raw",
    "case14.m": "matpower/case14.m",
    "npcc.raw": "npcc/npcc.raw",
}

_SIENNA = {"engine": "sienna"}
_ANDES = {"engine": "andes"}
_WITHOUT = {"leave_out_unsupported": True}

# What the comparison with ANDES allows, and the largest differences it saw.
_V_TOL = 2e-5
_ANGLE_TOL = 2e-5
_POWER_TOL = 0.05


@dataclass
class World:
    client: httpx.AsyncClient
    manager: SessionManager
    root: Path
    workspace: Path
    sid: str
    times: dict[str, float] = field(default_factory=dict)
    diffs: dict[str, dict[str, float]] = field(default_factory=dict)


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def world(tmp_path_factory: pytest.TempPathFactory) -> AsyncIterator[World]:
    """One app with a workspace holding the cases and one session; the manager's idle timeout leaves room for Julia's start."""
    cases = _andes_cases_dir()
    assert cases is not None
    root = tmp_path_factory.mktemp("sienna")
    workspace = root / "ws"
    workspace.mkdir(mode=0o700)
    for name, rel in _CASES.items():
        shutil.copy2(cases / rel, workspace / name)
    (workspace / "case.xlsx").write_bytes(b"PK\x03\x04 not a workbook")
    (workspace / "junk.raw").write_text("this is not a PSS/E case\n1, 2, 3\n", encoding="utf-8")
    shutil.copy2(cases / "kundur" / "kundur.raw", root / "outside.raw")

    app = make_app(
        workspace=workspace,
        bind_host="127.0.0.1",
        bind_port=8000,
        max_sessions=6,
        idle_timeout_seconds=1800.0,
    )
    manager = SessionManager(max_sessions=6, idle_timeout=1800.0, workspace=str(workspace))
    await manager.start()
    app.state.session_manager = manager
    app.state.workspace = workspace
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(
            transport=transport, base_url="http://127.0.0.1:8000", timeout=_LONG
        ) as client:
            resp = await client.post("/api/sessions")
            assert resp.status_code == 201, resp.text
            yield World(client, manager, root, workspace, str(resp.json()["session_id"]))
    finally:
        await manager.shutdown()


async def _load(
    client: httpx.AsyncClient,
    sid: str,
    primary: str,
    addfiles: list[str] | None = None,
) -> httpx.Response:
    body: dict[str, Any] = {"primary_path": primary}
    if addfiles:
        body["addfiles"] = addfiles
    return await client.post(f"/api/sessions/{sid}/case", json=body)


async def _ok(resp_coro: Any) -> Any:
    resp = await resp_coro
    assert resp.status_code in (200, 201), resp.text
    return resp.json()


async def _messages(client: httpx.AsyncClient, sid: str) -> list[dict[str, Any]]:
    body = await _ok(client.get(f"/api/sessions/{sid}/messages"))
    return list(body["messages"])


def _entries(topology: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        entry
        for bucket in ("buses", "lines", "transformers", "generators", "loads", "shunts", "controllers")
        for entry in topology[bucket]
    ]


def _alike(these: Any, others: Any) -> bool:
    """Whether two answers are the same but for rounding."""
    if isinstance(others, dict):
        return set(these) == set(others) and all(_alike(these[key], others[key]) for key in others)
    if isinstance(others, float):
        return bool(these == pytest.approx(others, abs=1e-9))
    return bool(these == others)


def _by_key(values: dict[str, Any], keys: dict[str, str]) -> dict[str, Any]:
    """A map of a power flow result re-keyed from idx to element key."""
    out: dict[str, Any] = {}
    for idx, value in values.items():
        key = keys.get(str(idx))
        assert key is not None, f"no key for {idx}"
        assert key not in out, f"two entries keyed {key}"
        out[key] = value
    return out


def _compare(name: str, sienna: dict[str, Any], andes: dict[str, Any]) -> dict[str, float]:
    """Hold the Sienna power flow to the ANDES one through the keys; answer the
    largest difference of each kind."""
    assert sienna["converged"] is True
    assert andes["converged"] is True
    worst: dict[str, float] = {}

    def note(kind: str, value: float) -> None:
        worst[kind] = max(worst.get(kind, 0.0), value)

    s_bus, a_bus = sienna["keys"]["bus"], andes["keys"]["bus"]
    assert set(s_bus.values()) == set(a_bus.values())
    s_v = _by_key(sienna["bus_voltages"], s_bus)
    a_v = _by_key(andes["bus_voltages"], a_bus)
    for key in s_v:
        note("v_pu", abs(s_v[key] - a_v[key]))

    def relative(result: dict[str, Any], keys: dict[str, str]) -> dict[str, float]:
        angles = {int(idx): float(a) for idx, a in result["bus_angles"].items()}
        reference = angles[min(angles)]
        return {keys[str(idx)]: a - reference for idx, a in angles.items()}

    s_a, a_a = relative(sienna, s_bus), relative(andes, a_bus)
    for key in s_a:
        note("angle_rad", abs(s_a[key] - a_a[key]))

    s_lines = _by_key(sienna["line_flows"], sienna["keys"]["line"])
    a_lines = _by_key(andes["line_flows"], andes["keys"]["line"])
    assert set(s_lines) == set(a_lines)
    for key, s in s_lines.items():
        a = a_lines[key]
        s_ends = (s_bus[str(s["from_idx"])], s_bus[str(s["to_idx"])])
        a_ends = (a_bus[str(a["from_idx"])], a_bus[str(a["to_idx"])])
        if s_ends == a_ends:
            pairs = [("p", "p"), ("q", "q"), ("p_to", "p_to"), ("q_to", "q_to")]
        else:
            assert s_ends == a_ends[::-1], key
            pairs = [("p", "p_to"), ("q", "q_to"), ("p_to", "p"), ("q_to", "q")]
        for s_field, a_field in pairs:
            note("branch_" + s_field[0], abs(float(s[s_field]) - float(a[a_field])))
        assert s["rate_a"] == pytest.approx(a["rate_a"]), key
        assert s["loading_pct"] == pytest.approx(a["loading_pct"], abs=0.01), key

    for kind, bucket in (("generator", "generator_outputs"), ("load", "load_consumption")):
        s_map = _by_key(sienna[bucket], sienna["keys"][kind])
        a_map = _by_key(andes[bucket], andes["keys"][kind])
        assert set(s_map) == set(a_map), kind
        for key in s_map:
            note(f"{kind}_p", abs(float(s_map[key]["p"]) - float(a_map[key]["p"])))
            note(f"{kind}_q", abs(float(s_map[key]["q"]) - float(a_map[key]["q"])))

    for kind, value in worst.items():
        if kind == "v_pu":
            limit = _V_TOL
        elif kind == "angle_rad":
            limit = _ANGLE_TOL
        else:
            limit = _POWER_TOL
        assert value <= limit, f"{name}: largest {kind} difference {value:.3g} over {limit}"
    return worst


async def _against_andes(world: World, name: str, addfiles: list[str] | None = None) -> dict[str, Any]:
    """Load ``name``, solve it in both engines, compare; answer the topology."""
    c, sid = world.client, world.sid
    topology = await _ok(_load(c, sid, name, addfiles))
    sienna = await _ok(c.post(f"/api/sessions/{sid}/pflow", json=_SIENNA))
    andes = await _ok(c.post(f"/api/sessions/{sid}/pflow", json=_ANDES))
    assert (sienna["engine"], andes["engine"]) == ("sienna", "andes")
    world.diffs[name] = _compare(name, sienna, andes)
    return topology  # type: ignore[no-any-return]


async def test_engines_lists_sienna(world: World) -> None:
    body = await _ok(world.client.get("/api/engines"))
    sienna = next(e for e in body["engines"] if e["name"] == "sienna")
    assert sienna["available"] is True
    assert sienna["unavailable_reason"] is None
    assert sienna["ops"] == _SIENNA_OPS
    # Its own System file is written and not read.
    assert sienna["formats"] == {"read": [], "write": ["sienna"]}
    assert sienna["routines"] == ["matrices", "pflow", "eig", "tds", "dispatch", "uc", "sim"]
    assert sienna["routine_options"]["tds"]["disturbances"] == ["branch_trip", "branch_close", "bus_fault", "gen_trip", "load_step", "setpoint", "set"]
    assert sienna["routine_options"]["tds"]["streaming"] is True
    # Read from the project's Manifest without starting Julia.
    assert sienna["versions"]["julia"].startswith("1.")
    assert sienna["versions"]["PowerSystems"]


async def test_a_whole_session(world: World) -> None:
    """Load Kundur, read what the case and the power flow give, reload, solve
    again, then IEEE 39 and case14.m in the same session; every power flow is
    held to ANDES's of the same case."""
    c, sid = world.client, world.sid
    descriptor = await _ok(c.get(f"/api/sessions/{sid}"))
    assert descriptor["state"] == "live"

    started = time.monotonic()
    topology = await _ok(_load(c, sid, "kundur.raw"))
    world.times["first load (kundur)"] = time.monotonic() - started
    assert len(topology["buses"]) == 10
    assert len(topology["lines"]) + len(topology["transformers"]) == 15
    assert topology["state"] == "pre-setup"
    assert topology["has_dynamics"] is False
    assert all(entry["key"] for entry in _entries(topology))
    assert await _ok(c.get(f"/api/sessions/{sid}/topology")) == {**topology, "job_id": None}

    started = time.monotonic()
    first = await _ok(c.post(f"/api/sessions/{sid}/pflow", json=_SIENNA))
    world.times["first power flow (kundur)"] = time.monotonic() - started
    assert first["converged"] is True
    assert first["settings"]["flat_start"] is False
    keys_before = await _ok(c.get(f"/api/sessions/{sid}/keys"))
    assert keys_before["keys"]
    point = await _ok(c.get(f"/api/sessions/{sid}/operating-point"))
    assert point["converged"] is True
    assert point["bus_voltages"] == first["bus_voltages"]

    started = time.monotonic()
    reloaded = await _ok(c.post(f"/api/sessions/{sid}/reload"))
    world.times["reload (kundur)"] = time.monotonic() - started
    assert [e["key"] for e in _entries(reloaded)] == [e["key"] for e in _entries(topology)]
    assert await _ok(c.get(f"/api/sessions/{sid}/keys")) == keys_before
    # The reload's case as loaded, of which there is no power flow yet.
    none = await _ok(c.get(f"/api/sessions/{sid}/operating-point"))
    assert (none["converged"], none["bus_voltages"]) == (False, {})
    started = time.monotonic()
    again = await _ok(c.post(f"/api/sessions/{sid}/pflow", json=_SIENNA))
    world.times["later power flow (kundur)"] = time.monotonic() - started
    for field_name in ("bus_voltages", "bus_angles", "line_flows", "generator_outputs", "load_consumption", "keys"):
        assert _alike(again[field_name], first[field_name]), field_name

    await _against_andes(world, "kundur.raw")

    started = time.monotonic()
    await _against_andes(world, "ieee39.raw")
    world.times["ieee39 load + power flow + ANDES"] = time.monotonic() - started

    await c.delete(f"/api/sessions/{sid}/messages")
    case14 = await _against_andes(world, "case14.m")
    # The three transformers have the file's ratios.
    taps = {(e["params"]["bus1"], e["params"]["bus2"]): e["params"]["tap"] for e in case14["transformers"]}
    assert taps == pytest.approx({(4, 7): 0.978, (4, 9): 0.969, (5, 6): 0.932})

    print("\nSienna against ANDES, largest differences:")
    for name, worst in world.diffs.items():
        print(f"  {name}: " + ", ".join(f"{k} {v:.2e}" for k, v in sorted(worst.items())))
    print("Times (s): " + ", ".join(f"{k} {v:.1f}" for k, v in world.times.items()))


async def test_unsupported_dynamic_records(world: World) -> None:
    """The case opens with the exciters PowerSystems has no model of. A run that needs them is
    refused with each, and leaves them out where it is asked to."""
    c, sid = world.client, world.sid
    topology = await _ok(_load(c, sid, "kundur.raw", ["kundur_full.dyr"]))
    assert topology["has_dynamics"] is True
    held = {entry["key"] for entry in topology["controllers"] if entry["kind"] == "EXDC2"}
    assert len(held) == 4
    for path in ("eig", "tds/init", "tds"):
        body = {**_SIENNA, **({"tf": 0.1} if path == "tds" else {})}
        resp = await c.post(f"/api/sessions/{sid}/{path}", json=body)
        assert resp.status_code == 422, resp.text
        refused = resp.json()["unsupported"]
        assert {row["model"] for row in refused} == {"EXDC2"} and len(refused) == 4, (path, refused)
    # The refusals took nothing from the case, and a power flow needs none of the four.
    assert await _ok(c.get(f"/api/sessions/{sid}/topology")) == {**topology, "job_id": None}
    assert (await _ok(c.post(f"/api/sessions/{sid}/pflow", json=_SIENNA)))["converged"] is True

    await c.delete(f"/api/sessions/{sid}/messages")
    init = await _ok(c.post(f"/api/sessions/{sid}/tds/init", json={**_SIENNA, **_WITHOUT}))
    assert init["n_states"] == 32
    warnings = [m["text"] for m in await _messages(c, sid) if m["level"] == "warning"]
    for bus in (1, 2, 3, 4):
        assert any(f"EXDC2 at bus {bus}, id 1" in text for text in warnings), warnings


async def test_failure_paths(world: World) -> None:
    c, sid = world.client, world.sid
    await _ok(_load(c, sid, "kundur.raw"))

    resp = await _load(c, sid, "case.xlsx")
    assert resp.status_code == 422, resp.text

    for missing in ("missing.raw", "../outside.raw", str(world.root / "outside.raw")):
        resp = await _load(c, sid, missing)
        assert resp.status_code == 400, (missing, resp.text)

    # Dynamic data goes with a case of any format. A record of a unit the case does not have is
    # said and left out.
    await c.delete(f"/api/sessions/{sid}/messages")
    await _ok(_load(c, sid, "case14.m", ["kundur_full.dyr"]))
    texts = [message["text"] for message in await _messages(c, sid)]
    assert "kundur_full.dyr: 4 GENROU 1: there is no generator for it at 4" in texts, texts
    await _ok(_load(c, sid, "kundur.raw"))

    resp = await _load(c, sid, "junk.raw")
    assert resp.status_code == 422, resp.text
    detail = resp.json()["detail"]
    assert detail
    assert str(world.root) not in detail and str(world.workspace) not in detail
    assert not re.search(r"[A-Za-z]:[\\/]", detail), detail
    print(f"\njunk.raw: {detail}")
    # A failed load leaves the case held before.
    assert len((await _ok(c.get(f"/api/sessions/{sid}/topology")))["buses"]) == 10

    for option, value in (("flat_start", True), ("flat_start", False)):
        resp = await c.post(f"/api/sessions/{sid}/pflow", json={**_SIENNA, option: value})
        assert resp.status_code == 422, (option, resp.text)
        assert option in resp.json()["detail"]
        assert "Sienna engine does not take" in resp.json()["detail"]
    # Newton's method is the same by the name another engine has for it. A method that only
    # another engine has is refused with the list.
    assert (await _ok(c.post(f"/api/sessions/{sid}/pflow", json={**_SIENNA, "method": "NR"})))["converged"]
    resp = await c.post(f"/api/sessions/{sid}/pflow", json={**_SIENNA, "method": "NK"})
    assert resp.status_code == 422, resp.text
    assert resp.json()["detail"] == (
        "the Sienna engine does not have method 'NK'; it has ac, newton, trust_region, "
        "levenberg_marquardt, robust_homotopy, gradient_descent, dc, ptdf-dc"
    )

    await _ok(_load(c, sid, "ieee39.raw"))
    stalled = await _ok(c.post(f"/api/sessions/{sid}/pflow", json={**_SIENNA, "max_iterations": 1}))
    assert stalled["converged"] is False
    for table in ("bus_voltages", "bus_angles", "line_flows", "generator_outputs", "load_consumption"):
        assert stalled[table] == {}, table
    assert stalled["settings"]["max_iterations"] == 1
    # A second load after the failed ones works.
    assert len((await _ok(_load(c, sid, "kundur.raw")))["buses"]) == 10


async def test_no_message_of_a_load_has_a_path(world: World) -> None:
    c, sid = world.client, world.sid
    paths = re.compile(r"[A-Za-z]:[\\/]|\\\\|/(?:home|Users|tmp)/")
    for name in ("ieee39.raw", "npcc.raw"):
        await c.delete(f"/api/sessions/{sid}/messages")
        await _ok(_load(c, sid, name))
        await _ok(c.post(f"/api/sessions/{sid}/pflow", json=_SIENNA))
        texts = [message["text"] for message in await _messages(c, sid)]
        assert texts
        assert not [text for text in texts if str(world.root) in text or paths.search(text)]


# ---- every session route in a session whose runs are Sienna's ------------------

def _openapi() -> dict[str, Any]:
    app = make_app(workspace=Path.cwd(), bind_host="127.0.0.1", bind_port=8000)
    spec: dict[str, Any] = app.openapi()
    return spec


_SPEC = _openapi()


def _session_routes(spec: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    routes = []
    for path, operations in spec["paths"].items():
        if "{session_id}" not in path:
            continue
        for method, operation in operations.items():
            routes.append((method.upper(), path, operation))
    return routes


_SPEC_ROUTES = _session_routes(_SPEC)

# The routes that calculate and that Sienna has no operation for. Asked to run in it, each
# answers 409 with the engines that have it.
_LACKS = {
    ("POST", f"/api/sessions/{{session_id}}/{path}")
    for path in ("eig/sweep", "cpf", "cpf/qv", "se/measurements/generate", "se", "sweep")
} | {
    ("GET", f"/api/sessions/{{session_id}}/{path}")
    for path in (
        "ybus",
        "connectivity",
        "dae-variables",
        "tds/controllers",
        "report",
        "eig/state-matrix.mat",
        "pmu/{run_id}/export.csv",
    )
}

# What the generator below cannot make a request of that is taken: no element ``x``, no cost
# data in the case, no file of the name, nothing to undo.
_REFUSED = {400, 404, 409, 415, 422}

_PATH_VALUES = {
    "model": "Bus",
    "idx": "1",
    "param": "v0",
    "mode_idx": "0",
    "name": "snap",
    "job_id": "0123456789abcdef0123456789abcdef",
    "run_id": "0123456789abcdef0123456789abcdef",
    "pmu_idx": "PMU_1",
    "profile_idx": "1",
    "routine": "pflow",
}

# Bodies the generator below cannot make valid on its own.
_BODIES: dict[tuple[str, str], Any] = {
    ("POST", "/api/sessions/{session_id}/case"): {"primary_path": "kundur.raw"},
    ("POST", "/api/sessions/{session_id}/pflow"): {},
    ("POST", "/api/sessions/{session_id}/eig"): {**_WITHOUT},
    ("POST", "/api/sessions/{session_id}/tds"): {"tf": 0.1, **_WITHOUT},
    ("POST", "/api/sessions/{session_id}/tds/init"): {**_WITHOUT},
    ("POST", "/api/sessions/{session_id}/tds/in-step"): {
        **_SIENNA,
        "traces": {
            "t": [0.0, 0.1],
            "variables": [
                {"name": f"rotor_angle|gen:{bus}-1", "values": [0.0, 0.1 * bus]} for bus in (1, 2)
            ],
            "truncated": False,
        },
    },
    ("POST", "/api/sessions/{session_id}/disturbances"): {
        "disturbances": [{"kind": "fault", "bus_idx": 7, "tf": 0.02, "tc": 0.05, "xf": 0.0001, "rf": 0.0}]
    },
    ("POST", "/api/sessions/{session_id}/analyses"): {"routine": "pflow", "engines": ["sienna"]},
    ("POST", "/api/sessions/{session_id}/analyses/rows"): {"routine": "harmonics", "option": "sources"},
    ("POST", "/api/sessions/{session_id}/analyses/engines"): {"engines": ["pandapower"]},
    ("POST", "/api/sessions/{session_id}/export"): {"format": "matpower", "filename": "exported", "overwrite": True},
    ("POST", "/api/sessions/{session_id}/save"): {"filename": "copy.xlsx", "format": "xlsx"},
}



def _resolve(schema: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    while "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[1]
        schema = spec["components"]["schemas"][name]
    return schema


def _minimal(schema: dict[str, Any], spec: dict[str, Any]) -> Any:
    """A minimal value the schema accepts: required fields only, the first of
    an enum or a union, a default where one is given."""
    schema = _resolve(schema, spec)
    for union in ("anyOf", "oneOf"):
        if union in schema:
            options = [o for o in schema[union] if _resolve(o, spec).get("type") != "null"]
            return _minimal(options[0], spec)
    if "allOf" in schema:
        return _minimal(schema["allOf"][0], spec)
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return schema["enum"][0]
    if schema.get("default") is not None:
        return schema["default"]
    kind = schema.get("type")
    if kind == "object" or "properties" in schema:
        props = schema.get("properties", {})
        return {name: _minimal(props[name], spec) for name in schema.get("required", [])}
    if kind == "array":
        return [_minimal(schema.get("items", {}), spec) for _ in range(schema.get("minItems", 0))]
    if kind == "string":
        return "x" * max(1, schema.get("minLength", 1))
    if kind == "integer":
        return max(1, int(schema.get("minimum", 1)))
    if kind == "number":
        return max(1.0, float(schema.get("minimum", 1.0)))
    if kind == "boolean":
        return False
    return None


def _request_for(method: str, path: str, operation: dict[str, Any], sid: str, spec: dict[str, Any]) -> dict[str, Any]:
    url = path.replace("{session_id}", sid)
    for name, value in _PATH_VALUES.items():
        url = url.replace("{" + name + "}", value)
    kwargs: dict[str, Any] = {}
    params = {
        p["name"]: _minimal(p.get("schema", {}), spec)
        for p in operation.get("parameters", [])
        if p["in"] == "query" and p.get("required")
    }
    if path.endswith("/report"):
        params["routine"] = "pflow"
    if params:
        kwargs["params"] = params
    body = operation.get("requestBody")
    if (method, path) in _BODIES:
        kwargs["json"] = _BODIES[(method, path)]
    elif body is not None:
        content = body["content"]
        if "application/json" in content:
            kwargs["json"] = _minimal(content["application/json"]["schema"], spec)
        else:
            schema = _resolve(content["multipart/form-data"]["schema"], spec)
            files, data = {}, {}
            for name in schema.get("required", []):
                prop = _resolve(schema["properties"][name], spec)
                if prop.get("format") == "binary" or prop.get("contentMediaType"):
                    files[name] = (f"{name}.bin", b"t,v\n0,1\n")
                else:
                    data[name] = str(_minimal(prop, spec))
            kwargs["files"] = files
            if data:
                kwargs["data"] = data
    return {"method": method, "url": "/" + url.lstrip("/"), **kwargs}


def _takes_engine(operation: dict[str, Any], spec: dict[str, Any]) -> str | None:
    """Where the route takes the engine of the run: ``query``, ``json`` or nowhere. Without one
    the session chooses, so a route that cannot do without is told what an earlier run ran in.
    """
    if any(p["name"] == "engine" for p in operation.get("parameters", [])):
        return "query"
    content = operation.get("requestBody", {}).get("content", {})
    schemas = [content["application/json"]["schema"]] if "application/json" in content else []
    while schemas:
        schema = _resolve(schemas.pop(), spec)
        if "engine" in schema.get("properties", {}):
            return None if "engine" in schema.get("required", []) else "json"
        schemas += [*schema.get("anyOf", []), *schema.get("allOf", []), *schema.get("oneOf", [])]
    return None


@pytest.mark.parametrize(
    ("method", "path", "operation"),
    _SPEC_ROUTES,
    ids=[f"{m} {p}" for m, p, _ in _SPEC_ROUTES],
)
async def test_every_session_route_works_or_is_refused(
    world: World, method: str, path: str, operation: dict[str, Any]
) -> None:
    """A session route answers, or refuses with a reason. One that calculates and that Sienna
    has runs in it; one it lacks is refused with the engines that have it. None answers 500 or
    hangs."""
    c, sid = world.client, world.sid
    closes = (method, path) == ("DELETE", "/api/sessions/{session_id}")
    if closes:
        sid = str((await _ok(c.post("/api/sessions")))["session_id"])
    topology = await c.get(f"/api/sessions/{sid}/topology")
    if not closes and (topology.status_code != 200 or not topology.json()["has_dynamics"]):
        await _ok(_load(c, sid, "kundur.raw", ["kundur_full.dyr"]))
    if path.endswith("/participation"):
        await _ok(c.post(f"/api/sessions/{sid}/eig", json={**_SIENNA, **_WITHOUT}))
    if path.endswith("/operating-point"):
        await _ok(c.post(f"/api/sessions/{sid}/pflow", json=_SIENNA))
    request = _request_for(method, path, operation, sid, _SPEC)
    where_engine = _takes_engine(operation, _SPEC)
    if where_engine == "query":
        request["params"] = {**request.get("params", {}), **_SIENNA}
    elif where_engine == "json":
        request["json"] = {**(request.get("json") or {}), **_SIENNA}
    resp = await asyncio.wait_for(c.request(**request), timeout=_SWEEP_REQUEST_SECONDS)
    where = f"{method} {path}: {resp.status_code} {resp.text[:400]}"
    if (method, path) in _LACKS:
        assert where_engine is not None and resp.status_code == 409, where
        problem = resp.json()
        assert problem["category"] == "engine_unsupported", where
        assert problem["engines_with_op"] and "sienna" not in problem["engines_with_op"], where
        return
    assert resp.status_code < 300 or resp.status_code in _REFUSED, where
    if resp.status_code >= 300:
        assert resp.json().get("category") != "engine_unsupported" and resp.json()["detail"], where
    if where_engine is not None and resp.status_code == 200 and "json" in resp.headers["content-type"]:
        assert resp.json()["engine"] == "sienna", where
    if (method, path) in _BODIES:
        assert resp.status_code < 300, where


# ---- the eigenvalue analysis -------------------------------------------------

async def test_eig_against_andes(world: World) -> None:
    """Kundur with its .dyr in both engines: the four oscillatory modes of the
    P5-A table match within the tolerance, the Sienna result carries the PSID
    validation note, and the participation route answers on both."""
    c = world.client
    sid = world.sid
    await _ok(_load(c, sid, "kundur.raw", ["kundur_full.dyr"]))

    started = time.monotonic()
    asked = {**_SIENNA, **_WITHOUT, "load_model": "impedance"}
    sienna = await _ok(c.post(f"/api/sessions/{sid}/eig", json=asked))
    world.times["first eig (kundur)"] = time.monotonic() - started
    andes = await _ok(c.post(f"/api/sessions/{sid}/eig", json=_ANDES))
    assert sienna["mode_count"] == 32
    assert sienna["load_model"] == "impedance"
    assert sienna["notes"] == [
        "PSID's small-signal results are work in progress in validation, "
        "by PSID's own documentation.",
        "Every load is a constant impedance, as asked",
    ]
    assert andes["load_model"] is None
    assert andes["notes"] == [
        "The case does not say how its loads vary with the voltage, so each is a constant impedance"
    ]

    def has_mode(result: dict[str, Any], frequency: float, damping: float) -> bool:
        return any(
            abs(result["frequencies_hz"][i] - frequency) <= 5e-4
            and abs(result["damping_ratios"][i] - damping) <= 5e-4
            for i in range(result["mode_count"])
        )

    # The spike's four modes are those of four GENROU with TGOV1 and impedance
    # loads, which is what Sienna simulates of this file (PowerSystems leaves
    # the EXDC2 exciters out). ANDES keeps the exciters, so its modes are not
    # these; the like-for-like comparison builds a .dyr without them.
    for frequency, damping in (
        (0.0684, 0.6295),
        (0.6540, 0.0458),
        (1.1077, 0.0921),
        (1.1411, 0.0941),
    ):
        assert has_mode(sienna, frequency, damping), (frequency, damping)
    assert andes["mode_count"] > 32

    # Each engine keeps its own, and with none named they are of the last analysis.
    for query, engine, modes in (
        ("?engine=sienna", "sienna", 32),
        ("?engine=andes", "andes", andes["mode_count"]),
        ("", "andes", andes["mode_count"]),
    ):
        part = await _ok(c.get(f"/api/sessions/{sid}/eig/modes/0/participation{query}"))
        assert (part["engine"], part["mode_idx"]) == (engine, 0)
        assert len(part["participation"]) == modes


async def test_eig_refusals(world: World) -> None:
    c, sid = world.client, world.sid
    await _ok(_load(c, sid, "kundur.raw", ["kundur_full.dyr"]))
    resp = await c.get(f"/api/sessions/{sid}/eig/modes/0/participation")
    assert resp.status_code == 409, resp.text

    for engine in (_SIENNA, _ANDES):
        resp = await c.post(f"/api/sessions/{sid}/eig", json={**engine, "load_model": "bad"})
        assert resp.status_code == 422, resp.text

    # A case with no dynamic models is refused with what it lacks.
    await _ok(_load(c, sid, "kundur.raw"))
    resp = await c.post(f"/api/sessions/{sid}/eig", json=_SIENNA)
    assert resp.status_code == 422, resp.text
    assert "dynamic" in resp.json()["detail"]


# ---- the batch time-domain run and its disturbances ---------------------------

async def test_tds_batch_against_the_api(world: World) -> None:
    """One batch run on Kundur with its .dyr: converged, final_t at tf, neutral
    trace names, and the disturbances round-trip through the route."""
    c, sid = world.client, world.sid
    await _ok(_load(c, sid, "kundur.raw", ["kundur_full.dyr"]))
    await _ok(c.post(f"/api/sessions/{sid}/pflow", json=_SIENNA))

    assert (await _ok(c.get(f"/api/sessions/{sid}/disturbances")))["disturbances"] == []
    fault = {"kind": "fault", "bus_idx": 7, "tf": 0.05, "tc": 0.1, "xf": 0.0001, "rf": 0.0}
    posted = await _ok(c.post(f"/api/sessions/{sid}/disturbances", json={"disturbances": [fault]}))
    assert [row["kind"] for row in posted["accepted"]] == ["fault"]
    listed = await _ok(c.get(f"/api/sessions/{sid}/disturbances"))
    assert listed["disturbances"] == [fault]

    started = time.monotonic()
    result = await _ok(c.post(f"/api/sessions/{sid}/tds", json={**_SIENNA, **_WITHOUT, "tf": 0.2}))
    world.times["first tds (kundur, fault)"] = time.monotonic() - started
    if result["converged"] is not True:
        messages = await _ok(c.get(f"/api/sessions/{sid}/messages"))
        texts = [m["text"] for m in messages["messages"]][-8:]
        raise AssertionError(f"the run did not converge: final_t {result['final_t']}; {texts}")
    assert result["final_t"] == pytest.approx(0.2)
    assert result["integrator"] == "ida"
    names = [v["name"] for v in result["traces"]["variables"]]
    assert "voltage|bus:7" in names
    assert "rotor_speed|gen:1-1" in names
    assert "angle_rel|bus:7" in names
    assert not [n for n in names if n.startswith("rotor_angle_rel|")]

    # What the engine has no way to do at a time of a run is refused where the run is asked for.
    alter = {"kind": "alter", "model": "GENROU", "dev_idx": 1, "src": "M", "t": 0.1, "method": "*", "amount": 1.2}
    alter["dev_idx"] = next(
        entry["idx"] for entry in _entries(await _ok(c.get(f"/api/sessions/{sid}/topology")))
        if entry["kind"] == "GENROU"
    )
    await _ok(c.post(f"/api/sessions/{sid}/disturbances", json={"disturbances": [alter]}))
    resp = await c.post(f"/api/sessions/{sid}/tds", json={**_SIENNA, **_WITHOUT, "tf": 0.2})
    assert resp.status_code == 422, resp.text
    await c.delete(f"/api/sessions/{sid}/disturbances")

    # An option the engine does not have is a 422 naming it.
    resp = await c.post(f"/api/sessions/{sid}/tds", json={**_SIENNA, **_WITHOUT, "tf": 0.2, "integrator": "qndf"})
    assert resp.status_code == 422, resp.text
    assert "integrator" in resp.json()["detail"]

    # tds_init answers the initialisation report.
    init = await _ok(c.post(f"/api/sessions/{sid}/tds/init", json={**_SIENNA, **_WITHOUT}))
    assert init["initialized"] is True
    assert init["test_ok"] is True
    # Four machines of eight states each, and the real and imaginary voltage
    # of each of the ten buses.
    assert init["n_states"] == 32
    assert init["n_algeb"] == 20
    resp = await c.post(f"/api/sessions/{sid}/tds/init", json={**_SIENNA, **_WITHOUT, "test_init": False})
    assert resp.status_code == 422, resp.text
    assert "test_init" in resp.json()["detail"]


async def test_tds_abort_lands_short_of_tf(world: World) -> None:
    """An abort signalled while a run is in flight ends it with 0 < final_t <
    tf, the spec's abort channel (section 13), and is spent by that run. The
    run is an hour of simulated time, and the abort comes some seconds after a
    short run of the same case would have ended, so it lands while it steps."""
    c, sid = world.client, world.sid
    await _ok(_load(c, sid, "kundur.raw", ["kundur_full.dyr"]))
    await _ok(c.post(f"/api/sessions/{sid}/pflow", json=_SIENNA))
    tf = 3600.0
    short = {**_SIENNA, **_WITHOUT, "tf": 0.1}
    started = time.monotonic()
    await _ok(c.post(f"/api/sessions/{sid}/tds", json=short))
    before_it_steps = time.monotonic() - started

    async def _abort_soon() -> None:
        await asyncio.sleep(before_it_steps + 3.0)
        await c.post(f"/api/sessions/{sid}/abort")

    aborter = asyncio.create_task(_abort_soon())
    try:
        result = await _ok(c.post(f"/api/sessions/{sid}/tds", json={**_SIENNA, **_WITHOUT, "tf": tf}))
    finally:
        await aborter
    assert result["converged"] is False
    assert 0.0 < result["final_t"] < tf, result["final_t"]
    after = await _ok(c.post(f"/api/sessions/{sid}/tds", json=short))
    assert after["converged"] is True


# ---- a second session: two Julias, a quiet worker, a close -------------------

async def test_a_second_session(world: World, capfd: pytest.CaptureFixture[str]) -> None:
    """A second session's runs in Sienna have a worker, and so a Julia, of their own; it prints
    nothing but what it logs on ``tensa.notice`` (no strict-fs warning for the
    Sienna project folder, no juliapkg or Julia output); closing the session
    ends it and removes its scratch folder. The worker inherits this test's
    stderr, which ``capfd`` reads."""
    c, manager = world.client, world.manager
    started = time.monotonic()
    other = str((await _ok(c.post("/api/sessions")))["session_id"])
    await _ok(_load(c, other, "kundur.raw"))
    world.times["second session: create + first load"] = time.monotonic() - started
    started = time.monotonic()
    assert (await _ok(c.post(f"/api/sessions/{other}/pflow", json=_SIENNA)))["converged"] is True
    world.times["second session: first power flow"] = time.monotonic() - started

    await _ok(c.post(f"/api/sessions/{world.sid}/pflow", json=_SIENNA))
    beside = (await manager.side_session(other, "sienna")).session_id
    first_proc = manager._sessions[(await manager.side_session(world.sid, "sienna")).session_id].process
    other_proc = manager._sessions[beside].process
    assert first_proc.pid != other_proc.pid
    assert first_proc.is_alive() and other_proc.is_alive()
    session_root = world.workspace / SESSIONS_DIRNAME / beside
    assert (session_root / "sienna").is_dir()
    assert (session_root / OWNER_MARKER_NAME).is_file()
    logged = {m["text"] for m in await _messages(c, other)}

    resp = await c.delete(f"/api/sessions/{other}")
    assert resp.status_code in (200, 204), resp.text
    assert not other_proc.is_alive()
    assert other_proc.pid is not None and not pid_is_alive(other_proc.pid)
    assert not session_root.exists()
    assert first_proc.is_alive()

    captured = capfd.readouterr()
    assert "strict-fs" not in captured.err, captured.err
    assert "juliapkg" not in captured.out + captured.err
    assert "julia:" not in captured.err
    stray = [
        line
        for line in captured.err.splitlines()
        if line.strip() and line.strip() not in logged and "SPA bundle" not in line
    ]
    assert stray == [], captured.err
    assert captured.out.strip() == "", captured.out
    print("\nTimes (s): " + ", ".join(f"{k} {v:.1f}" for k, v in world.times.items()))


async def test_samples_script_matches_the_committed_samples(tmp_path: Path) -> None:
    """``scripts/make_sienna_samples.py`` into a temporary folder answers what
    the committed samples hold, every number within 1e-9."""
    out = tmp_path / "samples"
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[2] / "src")}
    done = await asyncio.to_thread(
        subprocess.run,
        [sys.executable, str(_SCRIPT), str(out)],
        capture_output=True,
        text=True,
        timeout=1800,
        env=env,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.splitlines() == [f"{name}: ok" for name in _sample_names()]
    for path in sorted(_SAMPLES.glob("*.json")):
        fresh = json.loads((out / path.name).read_text("utf-8"))
        _same(fresh, json.loads(path.read_text("utf-8")), path.name)


def _sample_names() -> list[str]:
    return ["kundur", "kundur_dyr", "ieee14", "ieee14_dyr", "ieee39", "wscc9", "npcc", "wecc", "case14_m"]


def _same(fresh: Any, recorded: Any, where: str) -> None:
    """Equal JSON values, their numbers within 1e-9."""
    if isinstance(recorded, dict):
        assert isinstance(fresh, dict) and set(fresh) == set(recorded), where
        for key in recorded:
            _same(fresh[key], recorded[key], f"{where}.{key}")
    elif isinstance(recorded, list):
        assert isinstance(fresh, list) and len(fresh) == len(recorded), where
        for index, item in enumerate(recorded):
            _same(fresh[index], item, f"{where}[{index}]")
    elif isinstance(recorded, bool) or recorded is None or isinstance(recorded, str):
        assert fresh == recorded, where
    else:
        assert isinstance(fresh, int | float) and not isinstance(fresh, bool), where
        assert math.isclose(fresh, recorded, rel_tol=1e-9, abs_tol=1e-9), where


# ---- last: a worker that dies -------------------------------------------------

async def test_a_killed_engine_is_started_again_with_the_case(world: World) -> None:
    """The case is not the engine's: with the worker of the engine dead it is still open, and
    the next run starts another and gives it the case, the disturbances with it."""
    c, manager, sid = world.client, world.manager, world.sid
    await _ok(_load(c, sid, "kundur.raw"))
    before = await _ok(c.post(f"/api/sessions/{sid}/pflow", json=_SIENNA))
    proc = manager._sessions[(await manager.side_session(sid, "sienna")).session_id].process
    proc.kill()
    await asyncio.to_thread(proc.join, 30)
    assert len((await _ok(c.get(f"/api/sessions/{sid}/topology")))["buses"]) == 10
    after = await _ok(c.post(f"/api/sessions/{sid}/pflow", json=_SIENNA))
    assert after["bus_voltages"] == pytest.approx(before["bus_voltages"], abs=1e-9)
