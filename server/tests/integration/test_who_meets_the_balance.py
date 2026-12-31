"""The units of a reference bus give their output, and those with none meet the balance.

Every engine is given the same network with other units on its reference bus, and the outputs are
held to what the rule of ``engines/language/holding.py`` gives by hand. The network has no losses
in a DC power flow, so there the balance is the load less what the case has units give. In an AC
one it is what the total says.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tensa.api.app import make_app
from tensa.engines.sienna.environment import sienna_unavailable_reason

pytestmark = pytest.mark.integration

_WITHOUT_JULIA = ("andes", "pandapower", "veragrid")
_LOAD = 60.0
_AWAY = 25.0  # the output of the unit on the other bus

#: By case, each unit of the reference bus: its output (``None`` where the case gives none), its
#: voltage set point and whether it runs. Then the units that meet the balance.
_Unit = tuple[float | None, float | None, bool]
_CASES: dict[str, tuple[tuple[_Unit, ...], tuple[int, ...]]] = {
    "one_is_free": (((None, 1.02, True), (12.0, 1.02, True)), (1,)),
    "the_second_is_free": (((12.0, 1.02, True), (None, 1.02, True)), (2,)),
    "each_has_an_output": (((10.0, 1.02, True), (12.0, 1.02, True)), (1, 2)),
    "two_are_free": (((None, 1.02, True), (12.0, 1.02, True), (None, 1.02, True)), (1, 3)),
    "the_free_one_is_off": (((None, 1.02, False), (12.0, 1.02, True), (8.0, 1.02, True)), (2, 3)),
    "one_holds_no_voltage": (((None, 1.02, True), (12.0, None, True)), (1,)),
}


def _document(units: tuple[_Unit, ...]) -> dict[str, Any]:
    line = {"from_bus": 1, "to_bus": 2, "r_pu": 0.01, "x_pu": 0.1, "b_pu": 0.02, "rate_a_mva": 200.0}
    return {
        "tensa_case": 1,
        "name": "balance",
        "base_mva": 50.0,
        "freq_hz": 60.0,
        "buses": [
            {"key": "bus:1", "number": 1, "name": "A", "vn_kv": 110.0, "type": "ref"},
            {"key": "bus:2", "number": 2, "name": "B", "vn_kv": 110.0, "type": "pv"},
        ],
        "lines": [{"key": "branch:1-2-1", "ckt": "1", **line}],
        "generators": [
            {"key": f"gen:1-{n}", "bus": 1, "id": str(n), "p_mw": p, "q_mvar": 0.0, "v_set_pu": v,
             "mbase_mva": 50.0, "in_service": on}
            for n, (p, v, on) in enumerate(units, 1)
        ]
        + [{"key": "gen:2-1", "bus": 2, "id": "1", "p_mw": _AWAY, "q_mvar": 0.0, "v_set_pu": 1.0, "mbase_mva": 50.0}],
        "loads": [{"key": "load:2-1", "bus": 2, "id": "1", "p_mw": _LOAD, "q_mvar": 10.0}],
    }  # fmt: skip


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    workspace = tmp_path_factory.mktemp("balance") / "workspace"
    workspace.mkdir(mode=0o700)
    for name, (units, _) in _CASES.items():
        (workspace / f"{name}.json").write_text(json.dumps(_document(units)), encoding="utf-8")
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
    """One session for every test, since a case that is opened leaves nothing of the one before."""
    session: str = client.post("/api/sessions").json()["session_id"]
    yield session
    client.delete(f"/api/sessions/{session}")


def _open(client: TestClient, session: str, path: str) -> None:
    loaded = client.post(f"/api/sessions/{session}/case", json={"primary_path": path})
    assert loaded.status_code == 200, loaded.text


def _run(client: TestClient, session: str, engine: str, routine: str, **more: Any) -> Any:
    answer = client.post(
        f"/api/sessions/{session}/analyses", json={"routine": routine, "engines": [engine], **more}
    )
    assert answer.status_code == 200, answer.text
    [outcome] = answer.json()["outcomes"]
    assert outcome["ran"], outcome["problem"]
    return outcome["document"]


def _outputs(client: TestClient, session: str, engine: str, routine: str) -> dict[str, float]:
    rows = _run(client, session, engine, routine)["tables"]["pflow"]["generators"]
    return {row["key"]: row["p_mw"] for row in rows if row["key"].startswith("gen:1-")}


def _by_the_rule(name: str, total: float) -> dict[str, float]:
    """What each unit that runs on the reference bus gives when the bus gives ``total``."""
    units, meeting = _CASES[name]
    given = {n: p or 0.0 for n, (p, _, on) in enumerate(units, 1) if on}
    rest = (total - sum(given.values())) / len(meeting)
    return {f"gen:1-{n}": p + (rest if n in meeting else 0.0) for n, p in given.items()}


def _hold(found: Mapping[str, float], wanted: Mapping[str, float]) -> None:
    assert {key: p for key, p in found.items() if key in wanted} == pytest.approx(wanted, abs=1e-4)
    assert all(p == pytest.approx(0.0, abs=1e-9) for key, p in found.items() if key not in wanted)


def _holds_in(client: TestClient, session: str, engine: str, name: str) -> None:
    _open(client, session, f"{name}.json")
    if engine != "andes":  # it has no DC power flow
        _hold(_outputs(client, session, engine, "dcpf"), _by_the_rule(name, _LOAD - _AWAY))
    found = _outputs(client, session, engine, "pflow")
    total = sum(found.values())
    assert _LOAD - _AWAY < total < _LOAD - _AWAY + 1.0  # the loss of the line
    _hold(found, _by_the_rule(name, total))


@pytest.mark.parametrize("name", _CASES)
@pytest.mark.parametrize("engine", _WITHOUT_JULIA)
def test_the_units_without_an_output_meet_the_balance(
    client: TestClient, session: str, engine: str, name: str
) -> None:
    _holds_in(client, session, engine, name)


@pytest.mark.sienna
@pytest.mark.skipif(sienna_unavailable_reason() is not None, reason=str(sienna_unavailable_reason()))
@pytest.mark.parametrize("name", _CASES)
def test_they_do_in_sienna(client: TestClient, session: str, name: str) -> None:
    _holds_in(client, session, "sienna", name)


@pytest.mark.parametrize("name", _CASES)
@pytest.mark.parametrize("form", ["xlsx", "tensa"])
def test_a_workbook_keeps_who_meets_it(client: TestClient, session: str, form: str, name: str) -> None:
    """ANDES's workbook has no word for a unit without an output, but tells the two apart."""
    _open(client, session, f"{name}.json")
    target = f"{name}-{form}.xlsx"
    saved = client.post(
        f"/api/sessions/{session}/export", json={"format": form, "filename": target, "overwrite": True}
    )
    assert saved.status_code == 201, saved.text
    _open(client, session, target)
    found = _outputs(client, session, "veragrid", "pflow")
    _hold(found, _by_the_rule(name, sum(found.values())))


@pytest.mark.parametrize("engine", ["andes", "veragrid"])
@pytest.mark.parametrize("kinds", [("Slack", "PV"), ("Slack", "Slack")])
def test_a_unit_added_beside_another_is_what_the_case_makes_it(
    client: TestClient, session: str, engine: str, kinds: tuple[str, str]
) -> None:
    """A unit the page adds has a kind of its own, and the engines go by its output alone."""

    def add(model: str, **params: Any) -> None:
        answer = client.post(f"/api/sessions/{session}/elements", json={"model": model, "params": params})
        assert answer.status_code == 201, answer.text

    started = client.post(f"/api/sessions/{session}/blank", json={"base_mva": 50.0, "replace": True})
    assert started.status_code == 201, started.text
    for number in (1, 2):
        add("Bus", idx=number, name=f"B{number}", Vn=110.0)
    add("Line", idx="L", bus1=1, bus2=2, r=0.0, x=0.1, b=0.0, Vn1=110.0, Vn2=110.0)
    add(kinds[0], idx="first", bus=1, v0=1.02, Vn=110.0, Sn=50.0)
    add(kinds[1], idx="second", bus=1, p0=0.24, v0=1.02, Vn=110.0, Sn=50.0)
    add("PQ", idx="load", bus=2, p0=1.2, q0=0.2, Vn=110.0)
    found = _outputs(client, session, engine, "pflow")
    assert sorted(found.values()) == pytest.approx([12.0, 48.0], abs=1e-4)
