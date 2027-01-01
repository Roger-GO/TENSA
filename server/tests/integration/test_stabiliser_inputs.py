"""What the stabilisers of ANDES and Sienna measure, for each input code of an IEEEST.

Kundur's Example 12.6 with an ESST1A and an IEEEST on each machine. The engines have the same
modes for the rotor speed, and Sienna refuses the rest: PowerSimulationsDynamics would run them
on another signal, or stop without saying why.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tensa.api.app import make_app
from tensa.engines.sienna.environment import sienna_unavailable_reason
from tests.published._bench import CASES

_REASON = sienna_unavailable_reason()
pytestmark = [
    pytest.mark.integration,
    pytest.mark.sienna,
    pytest.mark.skipif(_REASON is not None, reason=str(_REASON)),
]


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    workspace = tmp_path_factory.mktemp("inputs")
    (workspace / "case.raw").write_bytes((CASES / "kundur12_6.raw").read_bytes())
    app = make_app(
        workspace=workspace,
        bind_host="127.0.0.1",
        bind_port=8000,
        extra_allowed_hosts=frozenset({"testserver"}),
        extra_allowed_origins=frozenset({"http://testserver"}),
        idle_timeout_seconds=3600.0,
    )
    with TestClient(app) as client:
        client.workspace = workspace  # type: ignore[attr-defined]
        yield client


def _eig(client: TestClient, code: int, gain: float, vos: int = 1) -> dict[str, dict[str, Any]]:
    workspace: Path = client.workspace  # type: ignore[attr-defined]
    controls = "".join(
        f"{n} 'ESST1A' 1 1 {vos} 0.01 99 -99 1 1 1 1 200 0 99 -99 99 -99 0 0 1 0 0 /\n"
        f"{n} 'IEEEST' 1 {code} 0 0.01 0.0001 0.01 0.0001 0 0 0.05 0.02 3 5.4 10 10 {gain} 0.2 -0.2 0 0 /\n"
        for n in (1, 2, 3, 4)
    )
    (workspace / "case.dyr").write_text((CASES / "kundur12_6.dyr").read_text() + controls)
    sid = client.post("/api/sessions", json={}).json()["session_id"]
    opened = client.post(f"/api/sessions/{sid}/case", json={"primary_path": "case.raw", "addfiles": ["case.dyr"]})
    assert opened.status_code == 200, opened.text
    answer = client.post(f"/api/sessions/{sid}/analyses", json={"routine": "eig", "engines": ["andes", "sienna"]})
    assert answer.status_code == 200, answer.text
    client.delete(f"/api/sessions/{sid}")
    return {outcome["engine"]: outcome for outcome in answer.json()["outcomes"]}


def _swings(outcome: dict[str, Any]) -> list[complex]:
    assert outcome["ran"], outcome["problem"]
    modes = [complex(row["re"], row["im"]) for row in outcome["document"]["tables"]["eig"]["eigenvalues"]]
    return sorted((z for z in modes if 2.5 < z.imag < 12.0 and z.real > -5.0), key=lambda z: z.imag)


def test_a_stabiliser_on_the_rotor_speed_gives_the_same_modes(client: TestClient) -> None:
    found = {engine: _swings(outcome) for engine, outcome in _eig(client, 1, 20.0).items()}
    assert len(found["andes"]) >= 3
    assert found["sienna"] == pytest.approx(found["andes"], abs=2e-3)


@pytest.mark.parametrize(
    ("code", "said"),
    [
        (2, "the frequency of the bus"),
        (3, "the electrical power"),
        (4, "the accelerating power"),
        (5, "the bus voltage"),
        (6, "the derivative of the bus voltage"),
    ],
)
def test_another_input_is_refused_by_name(client: TestClient, code: int, said: str) -> None:
    outcome = _eig(client, code, 0.1)["sienna"]
    assert not outcome["ran"]
    assert f"IEEEST at bus 1, id 1 takes {said} (input code {code})" in outcome["problem"]["detail"]


def test_a_record_that_names_no_place_for_the_stabiliser_runs_as_in_andes(client: TestClient) -> None:
    """VOS 0, which PowerSimulationsDynamics has no voltage reference for."""
    found = {engine: _swings(outcome) for engine, outcome in _eig(client, 1, 20.0, vos=0).items()}
    assert found["sienna"] == pytest.approx(found["andes"], abs=2e-3)
