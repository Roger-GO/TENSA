"""A feeder built the way a person has its data: lines in ohm/km, a transformer by its nameplate,
powers in MW. The voltages are held to a solution worked out in ohms and volts, with nothing of
TENSA or of an engine in it."""

from __future__ import annotations

import cmath
import math
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tensa.api.app import make_app
from tests._engines import need

pytestmark = pytest.mark.integration

HV, MV = 66.0, 12.47
FREQ = 60.0
RATING, VK, LOSSES = 10.0, 8.0, 60.0
#: length in km, ohm/km, ohm/km, uF/km.
LINES = {(2, 3): (3.2, 0.2, 0.35, 0.25), (3, 4): (1.8, 0.3, 0.36, 0.22), (4, 5): (2.5, 0.4, 0.38, 0.2)}
LOADS = {3: (2.4, 0.8), 4: (1.1, 0.35), 5: (0.9, 0.3)}
NAMES = {1: "Substation", 2: "Busbar", 3: "Mill", 4: "Village", 5: "Pump"}


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    workspace = tmp_path_factory.mktemp("feeder") / "ws"
    workspace.mkdir(mode=0o700)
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


def _add(client: TestClient, session: str, model: str, **params: Any) -> dict[str, Any]:
    body = {"model": model, "params": params}
    return dict(_ok(client.post(f"{session}/elements", json=body))["element"])


@pytest.fixture(scope="module")
def session(client: TestClient) -> Iterator[str]:
    created = _ok(client.post("/api/sessions", json={"engine": "andes"}))
    path = f"/api/sessions/{created['session_id']}"
    _ok(client.post(f"{path}/blank"))
    for number, name in NAMES.items():
        _add(client, path, "Bus", idx=str(number), name=name, vn_kv=HV if number == 1 else MV)
    _add(client, path, "Grid", idx="G", name="Utility", bus="1", v_set_pu=1.02)
    _add(client, path, "Transformer", idx="T1", name="Main transformer", from_bus="1", to_bus="2",
         rate_mva=RATING, vk_percent=VK, pk_kw=LOSSES)
    for (a, b), (km, r, x, c) in LINES.items():
        _add(client, path, "Line", idx=f"L{a}{b}", name=f"{NAMES[a]} to {NAMES[b]}", from_bus=str(a),
             to_bus=str(b), length_km=km, r_ohm_per_km=r, x_ohm_per_km=x, c_uf_per_km=c, rate_a_mva=8.0)
    for bus, (p, q) in LOADS.items():
        _add(client, path, "Load", idx=f"D{bus}", name=f"{NAMES[bus]} load", bus=str(bus), p_mw=p, q_mvar=q)
    yield path
    client.delete(path)


def _by_hand() -> dict[int, complex]:
    """The voltages in per unit: a sweep down the feeder and back, per phase, in kV, kA and ohm."""
    phase = MV / math.sqrt(3.0)
    source = 1.02 * phase
    whole = VK / 100.0 * MV**2 / RATING
    r_t = LOSSES / 1000.0 / RATING * MV**2 / RATING
    branches = {(1, 2): complex(r_t, math.sqrt(whole**2 - r_t**2))}
    half = dict.fromkeys(NAMES, 0.0)
    for (a, b), (km, r, x, c) in LINES.items():
        branches[a, b] = km * complex(r, x)
        for end in (a, b):
            half[end] += 2.0 * math.pi * FREQ * c * 1e-6 * km / 2.0
    volts = {n: complex(source) for n in NAMES}
    for _ in range(200):
        current: dict[int, complex] = {}
        for n in (5, 4, 3, 2):
            p, q = LOADS.get(n, (0.0, 0.0))
            drawn = (complex(p, q) / 3.0 / volts[n]).conjugate() + 1j * half[n] * volts[n]
            current[n] = drawn + current.get(n + 1, 0j)
        for (a, b), z in branches.items():
            volts[b] = volts[a] - z * current[b]
    return {n: v / phase for n, v in volts.items()}


@pytest.mark.parametrize("engine", ["andes", "pandapower", "veragrid"])
def test_every_engine_gives_the_voltages_worked_out_by_hand(
    client: TestClient, session: str, engine: str
) -> None:
    need(engine)
    answer = _ok(client.post(f"{session}/analyses", json={"routine": "pflow", "engines": [engine]}))
    (outcome,) = answer["outcomes"]
    assert outcome["ran"], outcome
    rows = {row["key"]: row for row in outcome["document"]["tables"]["pflow"]["buses"]}
    for number, volts in _by_hand().items():
        row = rows[f"bus:{number}"]
        assert row["v_pu"] == pytest.approx(abs(volts), abs=2e-7)
        assert row["angle_rad"] == pytest.approx(cmath.phase(volts), abs=3e-7)


def test_the_topology_gives_back_what_was_typed(client: TestClient, session: str) -> None:
    topology = _ok(client.get(f"{session}/topology"))
    loads = {entry["name"]: entry["fields"] for entry in topology["loads"]}
    assert loads["Mill load"] == {"p_mw": 2.4, "q_mvar": 0.8, "in_service": True}
    (transformer,) = topology["transformers"]
    fields = transformer["fields"]
    assert (fields["rate_mva"], fields["vn_from_kv"], fields["vn_to_kv"]) == (RATING, HV, MV)
    assert fields["r_pu"] == 0.006 and "rate_a_mva" not in fields
    (grid,) = topology["generators"]
    assert "mbase_mva" not in grid["fields"] and grid["fields"]["v_set_pu"] == 1.02


def test_a_value_is_changed_by_the_same_name_and_undone(client: TestClient, session: str) -> None:
    changed = _ok(client.put(f"{session}/elements/PQ/D5", json={"params": {"p_mw": 1.3}}))
    assert changed["fields"]["p_mw"] == 1.3
    _ok(client.post(f"{session}/undo-last-edit"))
    topology = _ok(client.get(f"{session}/topology"))
    assert next(e for e in topology["loads"] if e["idx"] == "D5")["fields"]["p_mw"] == 0.9


@pytest.mark.parametrize(
    ("model", "params", "said"),
    [
        ("Load", {"bus": "3", "p_mw": 1.0, "q_mvar": 0.1, "colour": 2}, "colour"),
        ("Load", {"bus": "3", "p_mw": "much"}, "Active power (p_mw)"),
        ("Load", {"bus": "99", "p_mw": 1.0, "q_mvar": 0.0}, "no bus"),
        ("Transformer", {"from_bus": "1", "to_bus": "2", "rate_mva": 5, "vk_percent": 6, "x_pu": 0.1}, "twice"),
        ("Bus", {"name": "x", "vn_kv": 10.0, "area": 1.5}, "area"),
    ],
)
def test_what_cannot_be_taken_is_refused_in_words(
    client: TestClient, session: str, model: str, params: dict[str, Any], said: str
) -> None:
    answer = client.post(f"{session}/elements", json={"model": model, "params": params})
    assert answer.status_code == 422, answer.text
    assert said in answer.text
