"""A generator on a bus whose voltage no unit holds gives its stated reactive power, in every engine.

A ``.raw`` or ``.m`` file can have a unit on a bus of type 1 (a load bus). The networks here are
IEEE 14 with the unit of bus 3 made one, and with a second unit put beside it.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tensa.api.app import make_app
from tensa.core.examples import _andes_cases_dir

pytestmark = pytest.mark.integration

_ENGINES = ("andes", "pandapower", "veragrid")
#: The name of a case, the type of its bus 3, and the units put beside the one there: the id
#: and the voltage set point of each.
_CASES = (("held", " 2"), ("free", " 1"), ("two", " 2", "2@1.03"))


def _case(folder: Path, bus_type: str, *units: str) -> Path:
    cases = _andes_cases_dir()
    assert cases is not None
    lines = (cases / "ieee14/ieee14.raw").read_text(encoding="utf-8").split("\n")
    for place, line in enumerate(lines[3:], 3):
        fields = line.split(",")
        if fields[0].strip() == "3" and len(fields) > 8:
            fields[3] = bus_type
            lines[place] = ",".join(fields)
            break
    start = next(at for at, line in enumerate(lines) if "BEGIN GENERATOR" in line.upper())
    at = next(i for i in range(start + 1, len(lines)) if lines[i].split(",")[0].strip() == "3")
    for unit in units:
        ident, volts = unit.split("@")
        fields = lines[at].split(",")
        fields[1], fields[6] = f"'{ident} '", volts
        lines.insert(at + 1, ",".join(fields))
    path = folder / "case.raw"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    workspace = tmp_path_factory.mktemp("holding") / "workspace"
    workspace.mkdir(mode=0o700)
    for name, bus_type, *units in _CASES:
        _case(workspace, bus_type, *units).rename(workspace / f"{name}.raw")
    app = make_app(
        workspace=workspace,
        bind_host="127.0.0.1",
        bind_port=8000,
        extra_allowed_hosts=frozenset({"testserver"}),
        extra_allowed_origins=frozenset({"http://testserver", "http://localhost"}),
    )
    with TestClient(app) as test_client:
        yield test_client


@contextmanager
def _open(client: TestClient, name: str) -> Iterator[str]:
    session = client.post("/api/sessions", json={"engine": "andes"}).json()["session_id"]
    try:
        loaded = client.post(f"/api/sessions/{session}/case", json={"primary_path": f"{name}.raw"})
        assert loaded.status_code == 200, loaded.text
        yield session
    finally:
        client.delete(f"/api/sessions/{session}")


def _bus_3(client: TestClient, session: str) -> dict[str, tuple[float, dict[str, float]]]:
    """By engine: the voltage of bus 3 and the reactive power of each of its units, in MVAr."""
    answer = client.post(
        f"/api/sessions/{session}/analyses", json={"routine": "pflow", "engines": list(_ENGINES)}
    )
    assert answer.status_code == 200, answer.text
    found = {}
    for outcome in answer.json()["outcomes"]:
        assert outcome["ran"], outcome["problem"]
        tables = outcome["document"]["tables"]["pflow"]
        volts = next(row["v_pu"] for row in tables["buses"] if row["key"] == "bus:3")
        found[outcome["engine"]] = (
            volts,
            {row["key"]: row["q_mvar"] for row in tables["generators"] if row["key"].startswith("gen:3-")},
        )
    return found


def _alike(found: dict[str, tuple[float, dict[str, float]]]) -> tuple[float, dict[str, float]]:
    """What ANDES gives, which every other engine gives too."""
    volts, powers = found["andes"]
    for engine, (other, theirs) in found.items():
        assert other == pytest.approx(volts, abs=1e-7), engine
        assert theirs == pytest.approx(powers, abs=1e-4), engine
    return volts, powers


def test_a_unit_on_a_load_bus_gives_what_it_is_set_to(client: TestClient) -> None:
    with _open(client, "held") as session:
        volts, powers = _alike(_bus_3(client, session))
    assert volts == pytest.approx(1.01)
    assert abs(powers["gen:3-1"] - 15.0) > 0.5  # so that the next case differs
    with _open(client, "free") as session:
        free, given = _alike(_bus_3(client, session))
    assert given == {"gen:3-1": pytest.approx(15.0, abs=1e-6)}
    assert abs(free - volts) > 1e-3


def test_the_limits_of_a_unit_that_holds_no_voltage_are_those_of_the_case(client: TestClient) -> None:
    with _open(client, "free") as session:
        answer = client.post(f"/api/sessions/{session}/pflow", json={"enforce_q_limits": True})
        assert answer.status_code == 200, answer.text
        unit = answer.json()["generator_outputs"]["3"]
        assert (unit["q"], unit["q_min"], unit["q_max"]) == pytest.approx((15.0, -10.0, 15.0))
        messages = client.get(f"/api/sessions/{session}/messages").json()["messages"]
    # Being on its set value is not being held at a limit.
    assert not any("PV 3 at" in message["text"] for message in messages)


def test_units_set_to_different_voltages_hold_that_of_the_first(client: TestClient) -> None:
    with _open(client, "two") as session:
        volts, powers = _alike(_bus_3(client, session))
    assert volts == pytest.approx(1.01)
    assert len(powers) == 2


def test_giving_a_unit_a_voltage_has_it_hold_that(client: TestClient) -> None:
    """An edit of its power leaves the bus as it is, and one of its set point does not."""
    with _open(client, "free") as session:
        path = f"/api/sessions/{session}/elements/PV/3"
        assert client.put(path, json={"params": {"q0": 0.05}}).status_code == 200
        _, given = _alike(_bus_3(client, session))
        assert given["gen:3-1"] == pytest.approx(5.0, abs=1e-6)
        assert client.put(path, json={"params": {"v0": 1.02}}).status_code == 200
        volts, _ = _alike(_bus_3(client, session))
        assert volts == pytest.approx(1.02)
