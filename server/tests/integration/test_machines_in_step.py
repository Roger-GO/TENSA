"""What ends a run for machines out of step, and what does not (``tensa.core.in_step``)."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import andes
import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from tensa.api.app import make_app
from tensa.core.disturbance import FaultSpec, ToggleSpec
from tensa.core.session import SessionManager
from tensa.core.wrapper import Wrapper
from tensa.engines.analyses import analysis
from tensa.engines.registry import engine_unavailable_reason

pytestmark = pytest.mark.integration


def _ieee14(folder: Path) -> Wrapper:
    shutil.copy(andes.utils.paths.get_case("ieee14/ieee14_full.xlsx"), folder / "case.xlsx")
    wrapper = Wrapper(workspace=folder, session_id="step")
    wrapper.load_case(folder / "case.xlsx")
    return wrapper


def _spread(wrapper: Any) -> float:
    ss = wrapper._ss
    angles = np.concatenate(
        [np.asarray(ss.dae.x)[m.delta.a] for m in ss.SynGen.models.values() if m.n]
    )
    return float(np.rad2deg(np.ptp(angles)))


@pytest.mark.parametrize("unit", ["GENROU_2", "GENROU_5"])
def test_a_tripped_machine_does_not_end_the_run(tmp_path: Path, unit: str) -> None:
    """Its angle stays while the frequency carries the others past half a turn from it."""
    wrapper = _ieee14(tmp_path)
    wrapper.add_disturbance(ToggleSpec(model="GENROU", dev_idx=unit, t=1.0))
    result = wrapper.run_tds(6.0)
    assert result.converged and result.final_t == pytest.approx(6.0)
    assert result.message is None
    assert _spread(wrapper) > 180.0


def _two_islands(folder: Path, *, joined: bool, second: str = "Slack") -> Wrapper:
    """Two networks of one machine and one load each, and a line between them that is open.

    ``second`` is the kind of the static generator of the second: with the two joined, ``PV``
    leaves one reference bus.
    """
    wrapper = Wrapper(workspace=folder, session_id="step")
    wrapper.create_blank()
    for bus in (1, 2, 3, 4):
        wrapper.add_element("Bus", {"idx": bus, "name": f"B{bus}", "Vn": 110.0})
    for one, other in ((1, 2), (3, 4)):
        wrapper.add_element("Line", {"bus1": one, "bus2": other, "r": 0.0, "x": 0.1, "b": 0.0,
                                     "Vn1": 110.0, "Vn2": 110.0})
    if joined:
        wrapper.add_element("Line", {"idx": "tie", "bus1": 1, "bus2": 3, "r": 0.0, "x": 0.2,
                                     "b": 0.0, "Vn1": 110.0, "Vn2": 110.0})
    for bus, name in ((1, "A"), (3, "B")):
        kind, power = ("Slack", {}) if bus == 1 or second == "Slack" else (second, {"p0": 0.4})
        given = {"idx": name, "bus": bus, "v0": 1.0, "Vn": 110.0, "Sn": 100.0, **power}
        wrapper.add_element(kind, given)
        wrapper.add_element("GENCLS", {"idx": f"G{name}", "bus": bus, "gen": name, "Vn": 110.0,
                                       "Sn": 100.0, "M": 8.0, "xd1": 0.2, "D": 0.0})
    wrapper.add_element("PQ", {"idx": "L2", "bus": 2, "p0": 0.4, "q0": 0.1, "Vn": 110.0})
    wrapper.add_element("PQ", {"idx": "L4", "bus": 4, "p0": 0.4, "q0": 0.1, "Vn": 110.0})
    return wrapper


def _fault(wrapper: Wrapper, bus: int, clears: float) -> None:
    wrapper.add_disturbance(FaultSpec(bus_idx=bus, tf=1.0, tc=clears, xf=1e-4, rf=0.0))


def test_the_machines_of_two_islands_may_drift_apart(tmp_path: Path) -> None:
    wrapper = _two_islands(tmp_path, joined=False)
    _fault(wrapper, 1, 1.2)
    result = wrapper.run_tds(6.0)
    assert result.converged and result.final_t == pytest.approx(6.0)
    assert _spread(wrapper) > 180.0


def test_machines_of_one_network_that_part_end_the_run_and_it_says_so(tmp_path: Path) -> None:
    wrapper = _two_islands(tmp_path, joined=True)
    _fault(wrapper, 1, 3.0)
    result = wrapper.run_tds(6.0)
    assert not result.converged and result.final_t < 6.0
    assert result.message is not None
    assert "fell out of step" in result.message
    assert "buses 1 and 3" in result.message


def test_the_check_can_be_turned_off_and_a_later_run_says_nothing_of_an_earlier(tmp_path: Path) -> None:
    wrapper = _two_islands(tmp_path, joined=True)
    _fault(wrapper, 1, 3.0)
    assert wrapper.run_tds(6.0).message is not None
    wrapper.reload_case(keep_edits=True)
    wrapper.clear_disturbances()
    _fault(wrapper, 1, 3.0)
    result = wrapper.run_tds(4.0, tds_config_overrides={"criteria": 0})
    assert result.final_t == pytest.approx(4.0)
    assert result.message is None


async def test_the_api_says_why_the_run_ended(tmp_path: Path) -> None:
    shutil.copy(andes.utils.paths.get_case("kundur/kundur_full.xlsx"), tmp_path / "case.xlsx")
    app = make_app(workspace=tmp_path, bind_host="127.0.0.1", bind_port=8000)
    manager = SessionManager(max_sessions=1, idle_timeout=180.0)
    await manager.start()
    app.state.session_manager, app.state.workspace = manager, tmp_path
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000", timeout=180.0
        ) as client:
            at = f"/api/sessions/{(await client.post('/api/sessions')).json()['session_id']}"
            assert (await client.post(f"{at}/case", json={"primary_path": "case.xlsx"})).is_success
            fault = {"kind": "fault", "bus_idx": 7, "tf": 1.0, "tc": 1.8, "xf": 1e-4, "rf": 0.0}
            made = await client.post(f"{at}/disturbances", json={"disturbances": [fault]})
            assert made.is_success, made.text
            body = (await client.post(f"{at}/tds", json={"tf": 8.0})).json()
    finally:
        await manager.shutdown()
    assert body["converged"] is False and body["final_t"] < 8.0
    assert "fell out of step" in body["message"]


def test_every_engine_says_when_and_which_machines_lost_step(tmp_path: Path) -> None:
    """The same event in each: one ends its run there and the others go on to the end."""
    engines = [one for one in analysis("tds").engines if engine_unavailable_reason(one) is None]
    if len(engines) < 2:
        pytest.skip("one engine with a time domain only")
    built = _two_islands(tmp_path, joined=True, second="PV")
    file = built.save_case("xlsx", str(tmp_path / "two.xlsx")).name
    app = make_app(
        workspace=tmp_path,
        bind_host="127.0.0.1",
        bind_port=8000,
        extra_allowed_hosts=frozenset({"testserver"}),
        extra_allowed_origins=frozenset({"http://testserver"}),
    )
    fault = {"kind": "bus_fault", "bus": "bus:1", "t_on": 1.0, "t_clear": 3.0, "r_pu": 0.0, "x_pu": 1e-4}
    with TestClient(app) as client:
        at = f"/api/sessions/{client.post('/api/sessions').json()['session_id']}"
        opened = client.post(f"{at}/case", json={"primary_path": file})
        assert opened.is_success, opened.text
        body = {
            "routine": "tds",
            "engines": engines,
            "options": {"t_end": 5.0},
            "disturbances": [fault],
        }
        answer = client.post(f"{at}/analyses", json=body, timeout=900.0)
        assert answer.is_success, answer.text
        still = client.post(f"{at}/analyses", json=body | {"disturbances": []}, timeout=900.0).json()
    outcomes = answer.json()["outcomes"]
    assert [one["engine"] for one in outcomes] == engines
    found = [one["out_of_step"] for one in outcomes]
    assert all(found), [one["notes"] for one in outcomes]
    assert {frozenset((one["ahead"], one["behind"])) for one in found} == {
        frozenset(("gen:1-1", "gen:3-1"))
    }
    assert np.ptp([one["t"] for one in found]) < 0.05
    for one in outcomes:
        assert one["notes"][0].startswith("The machines fell out of step")
        assert sum("fell out of step" in note for note in one["notes"]) == 1
        ended = one["document"]["status"] != "completed"
        assert ("The run ended there" in one["notes"][0]) is ended
    assert [one["out_of_step"] for one in still["outcomes"]] == [None] * len(engines)


def test_the_angles_of_a_run_that_was_streamed_are_judged_by_the_same_rule(tmp_path: Path) -> None:
    """Whichever engine names them, and with the branches the session's disturbances open."""
    _two_islands(tmp_path, joined=True, second="PV").save_case("xlsx", str(tmp_path / "two.xlsx"))
    app = make_app(
        workspace=tmp_path,
        bind_host="127.0.0.1",
        bind_port=8000,
        extra_allowed_hosts=frozenset({"testserver"}),
        extra_allowed_origins=frozenset({"http://testserver"}),
    )
    times = [0.0, 1.0, 2.0, 3.0]
    with TestClient(app) as client:
        at = f"/api/sessions/{client.post('/api/sessions').json()['session_id']}"
        assert client.post(f"{at}/case", json={"primary_path": "two.xlsx"}).is_success

        def judged(engine: str, names: tuple[str, str], ahead: list[float]) -> Any:
            columns = [
                {"name": names[0], "values": ahead},
                {"name": names[1], "values": [0.0] * 4},
            ]
            traces = {"t": times, "variables": columns, "truncated": False}
            answer = client.post(f"{at}/tds/in-step", json={"engine": engine, "traces": traces})
            assert answer.is_success, answer.text
            return answer.json()["out_of_step"]

        parting, together = [0.0, 1.0, 3.5, 9.0], [0.0, 1.0, 2.0, 3.0]
        own = ("Gen_GA_delta", "Gen_GB_delta")
        keys = ("rotor_angle|gen:1-1", "rotor_angle|gen:3-1")
        for engine, names in (("andes", own), ("sienna", keys)):
            assert judged(engine, names, together) is None
            assert judged(engine, names, parting) == {
                "t": 2.0,
                "ahead": "gen:1-1",
                "behind": "gen:3-1",
            }
        # Two networks once the tie is open, and each may drift.
        trip = {"kind": "branch_trip", "target": "branch:1-3-1", "t": 1.0}
        assert client.post(f"{at}/disturbances", json={"disturbances": [trip]}).is_success
        assert judged("sienna", keys, parting) is None
        refused = client.post(
            f"{at}/tds/in-step",
            json={
                "engine": "sienna",
                "traces": {"t": times, "variables": [{"name": "x", "values": times}], "truncated": False},
            },
        )
        assert refused.status_code == 422
