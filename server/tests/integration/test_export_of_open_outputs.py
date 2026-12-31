"""A unit that meets the balance beside others gives the same after an export to any format.

The case leaves its output open. Four of the formats have a number for every unit, and with 0
there a reader shares the balance among the units of the bus.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tensa.api import case_export
from tensa.api.app import make_app
from tensa.engines.balance_written import open_beside_stated, with_outputs
from tensa.engines.case_doc import validate_case_document
from tensa.engines.export_formats import EXPORT_FORMATS
from tensa.engines.registry import engine_unavailable_reason

pytestmark = pytest.mark.integration


def _case(load_mw: float = 90.0) -> dict[str, Any]:
    line = {"from": 1, "to": 2, "ckt": "1", "r_pu": 0.02, "x_pu": 0.1, "b_pu": 0.02}
    unit = {"bus": 1, "v_set_pu": 1.02, "mbase_mva": 80.0, "x_subtransient_pu": 0.2}
    return {
        "tensa_case": 1, "name": "two", "base_mva": 100.0, "freq_hz": 50.0,
        "buses": [
            {"key": "bus:1", "number": 1, "type": "ref", "vn_kv": 110.0},
            {"key": "bus:2", "number": 2, "type": "pq", "vn_kv": 110.0},
        ],
        "lines": [{"key": "branch:1-2-1", **line}],
        "generators": [
            {"key": "gen:1-1", "id": "1", **unit},
            {"key": "gen:1-2", "id": "2", "p_mw": 60.0, **unit},
        ],
        "loads": [{"key": "load:2-1", "bus": 2, "id": "1", "p_mw": load_mw, "q_mvar": 20.0}],
    }  # fmt: skip


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    folder = tmp_path_factory.mktemp("open-outputs") / "workspace"
    folder.mkdir(mode=0o700)
    (folder / "two.tensa.json").write_text(json.dumps(_case()), encoding="utf-8")
    (folder / "far.tensa.json").write_text(json.dumps(_case(5000.0)), encoding="utf-8")
    app = make_app(
        workspace=folder, bind_host="127.0.0.1", bind_port=8000,
        extra_allowed_hosts=frozenset({"testserver"}),
        extra_allowed_origins=frozenset({"http://testserver"}),
    )  # fmt: skip
    with TestClient(app) as test_client:
        yield test_client


@contextmanager
def _open(client: TestClient, name: str) -> Iterator[str]:
    session = str(client.post("/api/sessions", json={}).json()["session_id"])
    opened = client.post(f"/api/sessions/{session}/case", json={"primary_path": name})
    assert opened.status_code == 200, opened.text
    yield session
    client.delete(f"/api/sessions/{session}")


def _outputs(client: TestClient, session: str) -> dict[str, float]:
    asked = {"routine": "pflow", "engines": ["andes"], "options": {}}
    [answer] = client.post(f"/api/sessions/{session}/analyses", json=asked).json()["outcomes"]
    assert answer["ran"], answer["problem"]
    return {unit["key"]: unit["p_mw"] for unit in answer["document"]["tables"]["pflow"]["generators"]}


@pytest.mark.parametrize("fmt", [item.format for item in EXPORT_FORMATS if item.format != "sienna"])
def test_the_units_of_a_reference_bus_keep_their_shares(client: TestClient, fmt: str) -> None:
    form = next(item for item in EXPORT_FORMATS if item.format == fmt)
    if form.written_by is not None and engine_unavailable_reason(form.written_by) is not None:
        pytest.skip(f"{form.written_by} is not installed")
    with _open(client, "two.tensa.json") as session:
        before = _outputs(client, session)
        assert before["gen:1-2"] == pytest.approx(60.0) and before["gen:1-1"] < 35.0
        name = f"{fmt}-copy{form.extensions[0]}"
        made = client.post(f"/api/sessions/{session}/export", json={"format": fmt, "filename": name})
        assert made.status_code == 201, made.text
        said = [note for note in made.json()["notes"] if "leaves the output" in note]
        assert len(said) == (1 if fmt in case_export.STATE_EVERY_OUTPUT else 0)
        with _open(client, name) as again:
            assert _outputs(client, again) == pytest.approx(before, abs=1e-5)
        # The open case has no output for the unit still, in the engine that wrote the file as well.
        document = client.get(f"/api/sessions/{session}/case/neutral").json()
        assert document.get("document", document)["generators"][0]["p_mw"] is None
        assert _outputs(client, session) == before


def test_a_case_with_no_solution_is_exported_and_says_so(client: TestClient) -> None:
    with _open(client, "far.tensa.json") as session:
        made = client.post(
            f"/api/sessions/{session}/export", json={"format": "matpower", "filename": "far.m"}
        )
        assert made.status_code == 201, made.text
        assert any("its power flow gave no answer to write" in note for note in made.json()["notes"])


def test_only_a_unit_beside_a_stated_one_needs_its_output() -> None:
    both = validate_case_document(_case())
    assert open_beside_stated(both) == ["gen:1-1"]
    alone = _case()
    alone["generators"][1]["in_service"] = False
    assert open_beside_stated(validate_case_document(alone)) == []
    stated = _case()
    stated["generators"][0]["p_mw"] = 0.0
    assert open_beside_stated(validate_case_document(stated)) == []
    unchanged, said = with_outputs(validate_case_document(stated), {"gen:1-1": 5.0})
    assert (unchanged.generators[0].p_mw, said) == (0.0, [])


def test_no_power_flow_is_solved_where_the_file_can_leave_it_open(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def never(*_: Any) -> None:
        raise AssertionError("a power flow was asked for")

    monkeypatch.setattr(case_export, "run_on_engine", never)
    exchange = {"document": _case(), "fingerprint": "one"}
    for form in EXPORT_FORMATS:
        if form.format not in case_export.STATE_EVERY_OUTPUT:
            asked = case_export._with_every_output(None, "s", form, exchange)  # type: ignore[arg-type]
            assert asyncio.run(asked) == (exchange, [])
