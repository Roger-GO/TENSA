"""A stabiliser whose filter is switched off with zeros, in ANDES and in Sienna.

A ``.dyr`` record leaves the filter of an IEEEST out by giving A1 to A6 as zero, as the IEEE
14-bus case of ANDES does. PowerSimulationsDynamics has no solution for a second-order block
with neither term in its denominator, so ``TensaSiennaDyn.jl`` gives such a block a lag
of 1e-5 s (two of 1e-4 s for a run) in the copy it works on. The modes and a run are held to those of ANDES, which bypasses the
block.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tensa.api.app import make_app
from tensa.engines.sienna.environment import sienna_unavailable_reason

_REASON = sienna_unavailable_reason()
pytestmark = [
    pytest.mark.sienna,
    pytest.mark.skipif(_REASON is not None, reason=str(_REASON)),
]

#: The records of the case whose models Sienna lacks, and the exciter and the governor the two
#: engines are known to differ in, so that the stabiliser is what is compared.
_LEFT_OUT = re.compile(r"^\s*\d+\s+'(ESST3A|IEEEG1|ST2CUT|EXST1|TGOV1)'.*?/\s*?$", re.M | re.S)


#: The input code of an IEEEST record, after the bus, the name and the id.
_INPUT = re.compile(r"('IEEEST'\s+\S+\s+)\d+")


@pytest.fixture()
def client(tmp_path: Path) -> Iterator[TestClient]:
    import andes

    folder = Path(andes.__file__).parent / "cases" / "ieee14"
    dyr = _LEFT_OUT.sub("", (folder / "ieee14.dyr").read_text())
    # The IEEEST needs an exciter to act on: a SEXS, which the engines have alike.
    dyr += "\n  3 'SEXS' 1  0.1  10.0  100.0  0.1  -5.0  5.0 /\n"
    # The record of the case has the electrical power for its input, which Sienna's stabiliser does
    # not measure and which is refused (``test_stabiliser_inputs.py``): here it is the rotor speed.
    dyr, changed = _INPUT.subn(r"\g<1>1", dyr)
    assert changed == 1 and "'ESST3A'" not in dyr
    (tmp_path / "bypass.raw").write_bytes((folder / "ieee14.raw").read_bytes())
    (tmp_path / "bypass.dyr").write_text(dyr)
    app = make_app(
        workspace=tmp_path,
        bind_host="127.0.0.1",
        bind_port=8000,
        extra_allowed_hosts=frozenset({"testserver"}),
        extra_allowed_origins=frozenset({"http://testserver"}),
    )
    with TestClient(app) as client:
        yield client


def _open(client: TestClient) -> str:
    sid: str = client.post("/api/sessions", json={}).json()["session_id"]
    opened = client.post(
        f"/api/sessions/{sid}/case", json={"primary_path": "bypass.raw", "addfiles": ["bypass.dyr"]}
    )
    assert opened.status_code == 200, opened.text
    return sid


def test_a_stabiliser_without_its_filter_has_the_modes_andes_finds(client: TestClient) -> None:
    sid = _open(client)
    answer = client.post(
        f"/api/sessions/{sid}/analyses", json={"routine": "eig", "engines": ["andes", "sienna"]}
    ).json()
    andes, sienna = answer["outcomes"]
    assert andes["ran"] and sienna["ran"], [one["problem"] for one in answer["outcomes"]]
    assert sum("IEEEST at bus 3, id 1: A3, A4 and A1, A2 are zero" in note for note in sienna["notes"]) == 1
    (compared,) = answer["comparisons"]
    compared = compared.get("comparison", compared)
    # Every mode of ANDES has its counterpart but the two of the frequency meter ANDES adds with
    # a stabiliser (its BusFreq, 0.1 s and 0.02 s), which acts on nothing here.
    of_andes = andes["document"]["tables"]["eig"]["eigenvalues"]
    alone = [of_andes[i] for i in compared["unmatched_eigenvalues_reference"]]
    assert sorted(round(value["re"]) for value in alone) == [-50, -10], alone
    assert max(pair["distance"] for pair in compared["eigenvalues"]) < 1e-3
    assert min(value["re"] for value in sienna["document"]["tables"]["eig"]["eigenvalues"]) < -90000


def test_a_run_with_such_a_stabiliser_gets_past_a_switching(client: TestClient) -> None:
    """The case trips a line at 1 s and closes it 0.1 s later, which the input of the filter
    jumps with. With a single lag in its place IDA stopped at the trip."""
    sid = _open(client)
    answer = client.post(
        f"/api/sessions/{sid}/analyses",
        json={"routine": "tds", "engines": ["andes", "sienna"], "options": {"t_end": 5.0}},
    ).json()
    andes, sienna = answer["outcomes"]
    assert andes["ran"] and sienna["ran"], [one["problem"] for one in answer["outcomes"]]
    assert sienna["document"]["status"] == "completed", sienna["notes"]
    assert sienna["document"]["series"][0]["t"][-1] == pytest.approx(5.0)
    (compared,) = answer["comparisons"]
    series = compared.get("comparison", compared)["series"]
    speeds = [row for row in series if row["quantity"] == "rotor_speed"]
    assert len(speeds) == 5
    # The trip moves the speeds by up to 1e-3 pu.
    assert max(row["max_diff"] for row in speeds) < 2e-5, speeds
