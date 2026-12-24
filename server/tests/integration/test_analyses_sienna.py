"""The analyses API with Sienna beside the other engines, on real workers.

The case is open in an ANDES session, so Sienna reads it from the files the
exchange writes and its answers come back in the open case's keys.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tensa.api.app import make_app
from tensa.core.examples import _andes_cases_dir
from tensa.engines.sienna.environment import sienna_unavailable_reason

_REASON = sienna_unavailable_reason()

pytestmark = [
    pytest.mark.integration,
    pytest.mark.sienna,
    pytest.mark.skipif(_REASON is not None, reason=f"the Sienna engine is not available: {_REASON}"),
]


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    cases = _andes_cases_dir()
    assert cases is not None
    workspace = tmp_path_factory.mktemp("analyses-sienna") / "workspace"
    workspace.mkdir(mode=0o700)
    for path in (
        "ieee14/ieee14_full.xlsx",
        "kundur/kundur.raw",
        "kundur/kundur_gencls.dyr",
        "kundur/kundur_full.xlsx",
        "matpower/case14.m",
    ):
        source = cases / path
        (workspace / source.name).write_bytes(source.read_bytes())
    # MATPOWER's case14 gives its buses no base voltage, which pandapower needs.
    text, count = re.subn(r"\t0(\t1\t1\.06\t0\.94;)", r"\t138\1", (workspace / "case14.m").read_text())
    assert count == 14
    (workspace / "case14.m").write_text(text)
    without, count = re.subn(r"1\.06\s+0\.94;", "0\t0;", text)
    assert count == 14
    (workspace / "case14_no_limits.m").write_text(without)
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
def sid(client: TestClient) -> Iterator[str]:
    """One session that opens every case, so Julia starts once."""
    created = client.post("/api/sessions", json={"engine": "andes"})
    assert created.status_code == 201, created.text
    held = str(created.json()["session_id"])
    yield held
    client.delete(f"/api/sessions/{held}")


def _open(client: TestClient, sid: str, primary: str, *addfiles: str) -> None:
    body = {"primary_path": primary, "addfiles": list(addfiles)}
    loaded = client.post(f"/api/sessions/{sid}/case", json=body)
    assert loaded.status_code == 200, loaded.text


def _run(client: TestClient, sid: str, routine: str, engines: list[str], **extra: Any) -> Any:
    """The answer of a run in which every engine ran."""
    body = {"routine": routine, "engines": engines, **extra}
    response = client.post(f"/api/sessions/{sid}/analyses", json=body)
    assert response.status_code == 200, response.text
    answer = response.json()
    problems = [(row["engine"], row["problem"]) for row in answer["outcomes"] if not row["ran"]]
    assert problems == []
    return answer


def test_a_workbook_keeps_its_keys(client: TestClient, sid: str) -> None:
    """IEEE 14 as a workbook, whose branch 5-6 runs from bus 6 to bus 5."""
    _open(client, sid, "ieee14_full.xlsx")
    (comparison,) = _run(client, sid, "pflow", ["andes", "sienna"])["comparisons"]
    assert not any(comparison["power_flow"]["unmatched"].values())
    rows = comparison["power_flow"]["rows"]
    assert rows
    assert [row for row in rows if row["within_tolerance"] is False] == []


def test_the_eigenvalues_of_kundur_agree(client: TestClient, sid: str) -> None:
    _open(client, sid, "kundur.raw", "kundur_gencls.dyr")
    (comparison,) = _run(client, sid, "eig", ["andes", "sienna"])["comparisons"]
    assert comparison["eigenvalues"]
    assert [pair for pair in comparison["eigenvalues"] if not pair["within_tolerance"]] == []


def test_a_comparison_says_what_the_engines_model_differently(client: TestClient, sid: str) -> None:
    """Sienna has no EXDC2, and its TGOV1 hands the machine another torque."""
    _open(client, sid, "kundur_full.xlsx")
    options = {"engine_options": {"sienna": {"leave_out_unsupported": True}}}
    answer = _run(client, sid, "eig", ["andes", "sienna"], **options)
    (comparison,) = answer["comparisons"]
    without, governor = comparison["model_notes"]
    assert without == (
        "Sienna ran without these models, which it does not have: "
        "EXDC2 of gen:1-1, gen:2-1, gen:3-1, gen:4-1."
    )
    assert governor.startswith("TGOV1 is not the same model in every engine: ")
    sienna = next(row for row in answer["outcomes"] if row["engine"] == "sienna")
    assert {without, governor} <= set(sienna["notes"])
    assert not any("event" in note for note in sienna["notes"])


def test_a_run_through_a_trip_a_load_step_and_a_setpoint(client: TestClient, sid: str) -> None:
    """Both engines take one list of disturbances of the study document. The
    bounds are those of ``test_engines_agree.py``; the voltages at the two
    instants something switches are either side of a step, so the root mean
    square is what is held for them."""
    _open(client, sid, "kundur.raw", "kundur_gencls.dyr")
    solved = _run(client, sid, "pflow", ["andes"])["outcomes"][0]
    loads = solved["document"]["tables"]["pflow"]["loads"]
    load = next(row for row in loads if row["key"].startswith("load:7-"))
    disturbances = [
        {"kind": "branch_trip", "target": "branch:7-8-1", "t": 0.5},
        {
            "kind": "load_step",
            "target": load["key"],
            "t": 1.0,
            "p_mw": 1.1 * load["p_mw"],
            "q_mvar": load["q_mvar"] + 60.0,
        },
        {
            "kind": "setpoint",
            "target": "gen:1-1",
            "t": 1.5,
            "signal": "p_ref",
            "value": -0.5,
            "method": "+",
        },
    ]
    answer = _run(
        client,
        sid,
        "tds",
        ["andes", "sienna"],
        options={"t_end": 3.0, "step": 1 / 120},
        load_model="impedance",
        disturbances=disturbances,
    )
    told = [outcome["document"]["study"]["disturbances"] for outcome in answer["outcomes"]]
    assert told[0] == told[1] == disturbances
    series = answer["comparisons"][0]["series"]
    speeds = [row for row in series if row["quantity"] == "rotor_speed"]
    volts = [row for row in series if row["quantity"] == "voltage"]
    for row in (*speeds, *volts):
        print(row["quantity"], row["key"], row["max_diff"], row["rms_diff"], row["swing_ref"])
    assert len(speeds) == 4 and len(volts) == 10
    for row in speeds:
        assert row["swing_ref"] > 1e-3, row
        assert row["max_diff"] <= 2e-5, row
    for row in volts:
        # At most 2.9e-4 in this run, nearly all of it at the two steps.
        assert row["rms_diff"] <= 1e-3, row


_CASE14_USD_H = {"dc": 7642.59, "ac": 8081.53}
"""MATPOWER's own optima of case14."""


def _opf(outcome: Any) -> Any:
    return outcome["document"]["tables"]["opf"]


def test_a_dc_optimal_power_flow_of_a_matpower_case(client: TestClient, sid: str) -> None:
    """No branch of case14 has a rating, so every bus has one price, in either engine."""
    _open(client, sid, "case14.m")
    answer = _run(client, sid, "opf", ["sienna", "pandapower"], options={"network_model": "dc"})
    for outcome in answer["outcomes"]:
        table = _opf(outcome)
        assert table["objective_usd_h"] == pytest.approx(_CASE14_USD_H["dc"], rel=1e-4)
        prices = [row["price_usd_mwh"] for row in table["buses"]]
        assert len(prices) == 14 and len(table["branches"]) == 20
        assert prices == pytest.approx([prices[0]] * 14, rel=1e-4)
        assert prices[0] == pytest.approx(39.01, abs=0.05)


@pytest.mark.parametrize("engine", ["sienna", "pandapower"])
def test_an_ac_optimal_power_flow_of_a_matpower_case(
    client: TestClient, sid: str, engine: str
) -> None:
    """PowerSimulations leaves the shunt at bus 9 out of an AC network, which costs
    0.08 percent, and says so."""
    _open(client, sid, "case14.m")
    (outcome,) = _run(client, sid, "opf", [engine], options={"network_model": "ac"})["outcomes"]
    tolerance = 1e-3 if engine == "sienna" else 1e-4
    assert _opf(outcome)["objective_usd_h"] == pytest.approx(_CASE14_USD_H["ac"], rel=tolerance)
    if engine == "sienna":
        assert any("leaves bus shunts out" in note for note in outcome["notes"])


@pytest.mark.parametrize("engine", ["sienna", "pandapower"])
def test_a_case_without_voltage_limits_takes_those_of_the_request(
    client: TestClient, sid: str, engine: str
) -> None:
    """case14 with its limits written as 0 and 0, which is none: an AC network
    is refused without limits in the request and held to those it gives."""
    _open(client, sid, "case14_no_limits.m")
    body = {"routine": "opf", "engines": [engine], "options": {"network_model": "ac"}}
    answer = client.post(f"/api/sessions/{sid}/analyses", json=body)
    assert answer.status_code == 200, answer.text
    (outcome,) = answer.json()["outcomes"]
    assert outcome["ran"] is False
    assert "no voltage limits for bus:1" in outcome["problem"]["detail"]
    options = {"network_model": "ac", "v_min_pu": 0.97, "v_max_pu": 1.02}
    (outcome,) = _run(client, sid, "opf", [engine], options=options)["outcomes"]
    volts = [row["v_pu"] for row in _opf(outcome)["buses"]]
    assert len(volts) == 14
    assert min(volts) >= 0.97 - 1e-6
    assert max(volts) == pytest.approx(1.02, abs=1e-5)
    assert any("no voltage limits for 14 of its 14 buses" in note for note in outcome["notes"])
    if engine == "sienna":
        # From 0.98 up the case has no solution without the shunt of bus 9, which
        # PowerSimulations' AC model leaves out (pandapower finds none either once
        # the shunt is gone, and one with it), and the refusal says so.
        body["options"] = {**options, "v_min_pu": 0.98}
        (outcome,) = client.post(f"/api/sessions/{sid}/analyses", json=body).json()["outcomes"]
        assert outcome["ran"] is False
        assert "leaves bus shunts out" in outcome["problem"]["detail"]
        assert "bus 9" in outcome["problem"]["detail"]


def test_a_dc_power_flow_agrees_on_every_value(client: TestClient, sid: str) -> None:
    """Angles, flows, and the voltages, which a DC power flow takes to be 1 pu at every
    bus, the generators' included."""
    _open(client, sid, "ieee14_full.xlsx")
    (comparison,) = _run(client, sid, "dcpf", ["pandapower", "sienna"])["comparisons"]
    rows = comparison["power_flow"]["rows"]
    assert {row["key"] for row in rows if row["quantity"] == "voltage"} >= {"bus:1", "bus:14"}
    assert [row for row in rows if row["within_tolerance"] is not True] == []
