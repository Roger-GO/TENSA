"""A switched shunt in Sienna's network: in its matrices and in what its dynamics start from.

PowerNetworkMatrices writes a switched shunt as zero in the Ybus, and PowerSimulationsDynamics
builds its network from that matrix, so a run of the IEEE 14-bus case of ANDES (0.2 and 0.15 pu
of capacitors at buses 9 and 14) was without them and began away from the power flow. Its
frequency then took up the difference, and with no governor in the case there was no state to
begin from at all. ``TensaSienna.jl`` gives the copy a study works on fixed shunts instead.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tensa.api.app import make_app
from tensa.engines.sienna.environment import sienna_unavailable_reason

_REASON = sienna_unavailable_reason()
pytestmark = [
    pytest.mark.sienna,
    pytest.mark.skipif(_REASON is not None, reason=str(_REASON)),
]


@pytest.fixture()
def client(tmp_path: Path) -> Iterator[TestClient]:
    import andes

    folder = Path(andes.__file__).parent / "cases" / "ieee14"
    records = re.findall(r"^\s*\d+\s+'GENROU'.*?/", (folder / "ieee14.dyr").read_text(), re.M | re.S)
    assert len(records) == 5
    (tmp_path / "machines.raw").write_bytes((folder / "ieee14.raw").read_bytes())
    (tmp_path / "machines.dyr").write_text("\n".join(records) + "\n")
    app = make_app(
        workspace=tmp_path,
        bind_host="127.0.0.1",
        bind_port=8000,
        extra_allowed_hosts=frozenset({"testserver"}),
        extra_allowed_origins=frozenset({"http://testserver"}),
    )
    with TestClient(app) as client:
        yield client


def test_switched_shunts_are_in_the_matrix_and_in_the_run(client: TestClient) -> None:
    sid = client.post("/api/sessions", json={}).json()["session_id"]
    opened = client.post(
        f"/api/sessions/{sid}/case",
        json={"primary_path": "machines.raw", "addfiles": ["machines.dyr"]},
    )
    assert opened.status_code == 200, opened.text

    def study(routine: str, engines: list[str], options: Any) -> list[Any]:
        body = {"routine": routine, "engines": engines, "options": options}
        answer = client.post(f"/api/sessions/{sid}/analyses", json=body).json()
        assert all(one["ran"] for one in answer["outcomes"]), [one["problem"] for one in answer["outcomes"]]
        return [answer, *(one["document"] for one in answer["outcomes"])]

    _, sienna, pandapower = study("matrices", ["sienna", "pandapower"], {"kind": "ybus"})
    for bus in ("bus:9", "bus:14", "bus:5"):
        of_sienna, of_pandapower = (
            matrix["im"][matrix["row_keys"].index(bus)][matrix["col_keys"].index(bus)]
            for matrix in (document["tables"]["matrix"] for document in (sienna, pandapower))
        )
        # PowerNetworkMatrices keeps its Ybus in single precision.
        assert of_sienna == pytest.approx(of_pandapower, rel=1e-5), bus

    # Machines alone: five GENROU, no governor to take up a difference.
    answer, andes, sienna = study("tds", ["andes", "sienna"], {"t_end": 1.0})
    assert sienna["status"] == "completed"
    (compared,) = answer["comparisons"]
    series = compared.get("comparison", compared)["series"]
    volts = [row for row in series if row["quantity"] == "voltage"]
    assert len(volts) == 14
    assert max(row["max_diff"] for row in volts) < 1e-5, volts
