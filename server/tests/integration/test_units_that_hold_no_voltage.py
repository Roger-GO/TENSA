"""A generator on a bus whose voltage no unit holds gives its stated reactive power, in every engine.

A ``.raw`` or ``.m`` file can have a unit on a bus of type 1 (a load bus). The networks here are
IEEE 14 with the unit of bus 3 made one, and with a second unit put beside it. Two more have a
unit with no voltage set point, which no such file can say: beside one that has it, and alone.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tensa.api.app import make_app
from tensa.core.examples import _andes_cases_dir
from tensa.engines.sienna.environment import sienna_unavailable_reason

pytestmark = pytest.mark.integration

_ENGINES = ("andes", "pandapower", "veragrid")
#: The name of a case, the type of its bus 3, and the units put beside the one there: the id
#: and the voltage set point of each.
_CASES = (("held", " 2"), ("free", " 1"), ("two", " 2", "2@1.03"))
_WITHOUT_SET_POINT = ("beside", "alone")

#: Solves the documents of its input in the Julia of a process of its own, since this one has
#: worker processes and a TestClient, and writes what `_bus_3` answers of each.
_IN_SIENNA = """
import json, os, sys
from tensa.engines.case_doc import validate_case_document
from tensa.engines.sienna.bridge import JuliaBridge
from tensa.engines.sienna.state import SiennaState

state = SiennaState(sys.argv[1], "holding", os.getpid(), JuliaBridge())
found = {}
for name, document in json.load(sys.stdin).items():
    state.load_document(validate_case_document(document))
    result = state.run_pflow()
    keys = {str(idx): key for idx, key in result.keys["generator"].items()}
    powers = {keys[str(idx)]: unit.q for idx, unit in result.generator_outputs.items()}
    found[name] = result.bus_voltages[3], {k: q for k, q in powers.items() if k.startswith("gen:3-")}
print(json.dumps(found))
"""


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
        with _open(test_client, "two") as session:
            document = _document(test_client, session)
        beside, alone = (json.loads(json.dumps(document)) for _ in range(2))
        first, second = ([u for u in case["generators"] if u["bus"] == 3] for case in (beside, alone))
        first[1]["v_set_pu"] = second[0]["v_set_pu"] = second[1]["v_set_pu"] = None
        first[1]["q_mvar"] = second[1]["q_mvar"] = -7.0
        for name, case in (("beside", beside), ("alone", alone)):
            (workspace / f"{name}.json").write_text(json.dumps(case), encoding="utf-8")
        yield test_client


def _document(client: TestClient, session: str) -> dict[str, Any]:
    answer = client.get(f"/api/sessions/{session}/case/neutral")
    assert answer.status_code == 200, answer.text
    document: dict[str, Any] = answer.json()
    return document


@contextmanager
def _open(client: TestClient, name: str) -> Iterator[str]:
    session = client.post("/api/sessions", json={"engine": "andes"}).json()["session_id"]
    path = f"{name}.json" if name in _WITHOUT_SET_POINT else f"{name}.raw"
    try:
        loaded = client.post(f"/api/sessions/{session}/case", json={"primary_path": path})
        assert loaded.status_code == 200, loaded.text
        yield session
    finally:
        client.delete(f"/api/sessions/{session}")


def _bus_3(
    client: TestClient, session: str, engines: Sequence[str] = _ENGINES
) -> dict[str, tuple[float, dict[str, float]]]:
    """By engine: the voltage of bus 3 and the reactive power of each of its units, in MVAr."""
    answer = client.post(
        f"/api/sessions/{session}/analyses", json={"routine": "pflow", "engines": list(engines)}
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


def test_a_unit_without_a_set_point_stands_back_for_one_that_has_it(client: TestClient) -> None:
    with _open(client, "beside") as session:
        volts, powers = _alike(_bus_3(client, session))
    assert volts == pytest.approx(1.01)
    assert powers["gen:3-2"] == pytest.approx(-7.0, abs=1e-6)


@pytest.mark.sienna
@pytest.mark.skipif(sienna_unavailable_reason() is not None, reason=str(sienna_unavailable_reason()))
def test_sienna_has_each_unit_do_the_same(client: TestClient, tmp_path: Path) -> None:
    others, documents = {}, {}
    for name in (*(case[0] for case in _CASES), *_WITHOUT_SET_POINT):
        with _open(client, name) as session:
            others[name] = _bus_3(client, session, ["andes"])
            documents[name] = _document(client, session)
    ran = subprocess.run(
        [sys.executable, "-c", _IN_SIENNA, str(tmp_path)],
        input=json.dumps(documents), capture_output=True, text=True, encoding="utf-8",
        env=os.environ | {"PYTHONUTF8": "1"}, timeout=900, check=False,
    )  # fmt: skip
    assert ran.returncode == 0, ran.stderr[-4000:]
    found = json.loads(ran.stdout.strip().splitlines()[-1])
    assert list(found) == list(others)
    # With no set point at all, the first unit holds 1 pu and the second gives what it is set to.
    assert found["alone"][0] == pytest.approx(1.0)
    assert found["alone"][1]["gen:3-2"] == pytest.approx(-7.0, abs=1e-6)
    for name, (volts, powers) in found.items():
        _alike(others[name] | {"sienna": (volts, powers)})
