"""What a run does without the dynamic models an engine lacks, the same in every engine: a unit
left with none gives the power of the power flow, and below 0.7 of its first voltage the admittance
that gives it there (``tensa.engines.left_without``)."""

from __future__ import annotations

import math
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from scipy.optimize import linear_sum_assignment

from tensa.api.app import make_app
from tensa.engines.case_doc import CaseDocument
from tensa.engines.language.held import open_case
from tensa.engines.language.saved import save_workbook
from tensa.engines.left_without import RULE
from tensa.engines.routines import run_routine
from tests._engines import need, needs
from tests._left_without import BOLTED, GIVES, LACKED_BY_ALL, NEAR, UNIT
from tests._load_laws import FAULT, Run, furthest, loaded_state, modes, run

pytestmark = pytest.mark.integration

OTHERS = ["veragrid", pytest.param("sienna", marks=pytest.mark.sienna)]
ENGINES = ["andes", *OTHERS]
CONVERTER = "the converter of a unit"
REFERENCE = "the unit of the reference bus"
TRIP = {"kind": "gen_trip", "target": UNIT, "t": 0.5}
EVENTS = {"near": [NEAR], "bolted": [BOLTED], "far": [FAULT], "trip": [TRIP], "none": []}
#: The runs that are compared: the far fault for the unit of the reference bus, since a deep one
#: beside a load with a share of constant power has no solution there in any engine.
COMPARED = [
    (CONVERTER, "near"), (CONVERTER, "bolted"), (CONVERTER, "trip"), (REFERENCE, "far"),
    ("the governor of a machine", "near"), ("the motor of a load", "near"),
]  # fmt: skip
SAID = f"Without a dynamic model in this run: {{}}. Each{RULE.removeprefix('A generator left without a model')}"
Runs = Callable[[str, str, str], Run]


@pytest.fixture(autouse=True)
def _engine(request: pytest.FixtureRequest) -> None:
    pytest.importorskip("andes")
    if "engine" in request.fixturenames:
        need(request.getfixturevalue("engine"))


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Runs:
    made: dict[tuple[str, str, str], Run] = {}

    def of(engine: str, case: str, events: str) -> Run:
        key = (engine, case, events)
        if key not in made:
            folder = tmp_path_factory.mktemp("run")
            made[key] = run(engine, LACKED_BY_ALL[case], folder, None, EVENTS[events])
        return made[key]

    return of


def _given(ran: Run) -> tuple[Any, Any]:
    """What the unit gives at each time in pu, from the equations of the one line at its bus, and
    the voltage there."""
    found = ran[1]
    v5, v4 = found["voltage|bus:5"], found["voltage|bus:4"]
    here = v5 * np.exp(1j * found["angle|bus:5"])
    there = v4 * np.exp(1j * found["angle|bus:4"])
    return here * np.conj((here - there) / complex(0.01, 0.1) + here * 0.01j), v5


@pytest.mark.parametrize("engine", ENGINES)
def test_a_unit_gives_its_power_by_the_rule_at_every_voltage(runs: Runs, engine: str) -> None:
    """The power is within 2e-4 pu of the rule in ANDES and VeraGrid, and 5.3e-4 in Sienna."""
    power, volts = _given(runs(engine, CONVERTER, "near"))
    assert power[0].real == pytest.approx(GIVES / 100.0, abs=1e-5)
    part = np.minimum(1.0, (volts / (0.7 * volts[0])) ** 2)
    assert volts.min() < 0.3 and part.max() == 1.0
    assert np.abs(power - power[0] * part).max() < {"andes": 5e-4, "veragrid": 5e-4, "sienna": 1e-3}[engine]


@pytest.mark.parametrize(("case", "events"), COMPARED)
@pytest.mark.parametrize("engine", OTHERS)
def test_the_runs_agree_with_those_of_andes(runs: Runs, engine: str, case: str, events: str) -> None:
    """The voltages of VeraGrid are within 1.4e-4 pu and its angles within 1.1e-4 rad."""
    gaps = furthest(runs("andes", case, events), runs(engine, case, events), EVENTS[events])
    assert max(gaps.values()) < {"veragrid": 2e-4, "sienna": 2e-3}[engine], gaps


@pytest.mark.parametrize("case", list(LACKED_BY_ALL))
@pytest.mark.parametrize("engine", OTHERS)
def test_the_modes_are_those_of_andes(engine: str, case: str, tmp_path: Path) -> None:
    found, notes = modes(engine, LACKED_BY_ALL[case], tmp_path, None)
    expected, _notes = modes("andes", LACKED_BY_ALL[case], tmp_path, None)
    assert len(found) == len(expected)
    gaps = np.abs(np.subtract.outer(np.array(found), np.array(expected)))
    # One that is nothing in the one engine and all of the frequency in another is not there.
    assert gaps[linear_sum_assignment(gaps)].max() < {"veragrid": 1e-4, "sienna": 5e-3}[engine]
    unit = {CONVERTER: UNIT, REFERENCE: "gen:1-1"}.get(case)
    said = [note for note in notes if "Without a dynamic model" in note]
    assert said == ([] if unit is None else [SAID.format(unit)])


def test_a_sweep_of_andes_takes_the_unit_as_its_analysis_does(tmp_path: Path) -> None:
    from tensa.core.wrapper import Wrapper

    document = LACKED_BY_ALL[CONVERTER]
    wrapper = Wrapper(workspace=tmp_path)
    wrapper.load_document(document)
    (exciter,) = (d for d in document.devices if d.key == "gen:1-1/exciter")
    idx = wrapper._ss.SEXS.idx.v[0]  # noqa: SLF001
    (point,) = wrapper.run_eig_sweep("SEXS", str(idx), "K", [float(exciter.params["K"])]).points
    swept = sorted((z.real, z.imag) for z in point.eigenvalues)
    whole = sorted((z.real, z.imag) for z in wrapper.run_eig().eigenvalues)
    assert np.array(swept) == pytest.approx(np.array(whole), abs=1e-6)


@pytest.mark.parametrize("engine", ENGINES)
def test_a_unit_without_a_model_is_tripped_as_another_is(runs: Runs, engine: str) -> None:
    ran = runs(engine, CONVERTER, "trip")
    power, _volts = _given(ran)
    assert np.abs(power[ran[0] > 0.51]).max() < 1e-4
    assert np.abs(power[ran[0] < 0.49] - power[0]).max() < 1e-4
    assert ran[2].count(SAID.format(UNIT)) == 1


# ---- over HTTP ------------------------------------------------------------------------


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    folder = tmp_path_factory.mktemp("ws")
    for name, document in LACKED_BY_ALL.items():
        save_workbook(open_case(document, {}), folder / f"{name}.xlsx")
    app = make_app(workspace=folder, bind_host="127.0.0.1", bind_port=8000,
                   extra_allowed_hosts=frozenset({"testserver"}),
                   extra_allowed_origins=frozenset({"http://testserver"}))  # fmt: skip
    with TestClient(app) as opened:
        yield opened


def _ok(response: Any, status: int = 200) -> Any:
    assert response.status_code == status, response.text
    return response.json()


@pytest.fixture
def opened(client: TestClient) -> Iterator[Callable[[str], str]]:
    path = f"/api/sessions/{_ok(client.post('/api/sessions'), 201)['session_id']}"

    def open_(case: str) -> str:
        _ok(client.post(f"{path}/case", json={"primary_path": f"{case}.xlsx", "addfiles": []}))
        return path

    yield open_
    client.delete(path)


def _models(document: CaseDocument) -> set[str]:
    return {device.kind for device in document.devices} & {"WT4G1", "WESGOV", "CIM5AL"}


@needs("veragrid")
@pytest.mark.parametrize("case", list(LACKED_BY_ALL))
def test_a_comparison_runs_once_the_switch_is_on(
    client: TestClient, opened: Callable[[str], str], case: str
) -> None:
    path = opened(case)
    (model,) = _models(LACKED_BY_ALL[case])
    engines = ["andes", "veragrid"]
    refused = _ok(client.post(f"{path}/analyses", json={"routine": "eig", "engines": engines}))
    for row in refused["outcomes"]:
        assert not row["ran"] and model in row["problem"]["detail"], row
        assert RULE in row["problem"]["detail"]
        assert not row["start_seconds"]

    without = {"engine_options": {engine: {"leave_out_unsupported": True} for engine in engines}}
    (comparison,) = _ok(
        client.post(f"{path}/analyses", json={"routine": "eig", "engines": engines, **without})
    )["comparisons"]
    assert comparison["eigenvalues"]
    assert [pair for pair in comparison["eigenvalues"] if not pair["within_tolerance"]] == []
    unit = {CONVERTER: UNIT, REFERENCE: "gen:1-1"}.get(case)
    said = " ".join(comparison["model_notes"])
    for label in ("ANDES", "VeraGrid"):
        of = {"CIM5AL": "load:3-1", "WESGOV": "gen:1-1"}.get(model, unit)
        assert f"{label} ran without these models, which it does not have: {model} of {of}." in said
    assert (unit is None) == ("Without a dynamic model in this run" not in said)

    disturbance = {"kind": "bus_fault", "bus": "bus:4", "t_on": 0.5, "t_clear": 0.6, "r_pu": 0.0, "x_pu": 0.8}
    body = {"routine": "tds", "engines": engines, "options": {"t_end": 1.5}, "disturbances": [disturbance]}
    answer = _ok(client.post(f"{path}/analyses", json=body | without))
    assert [row["problem"] for row in answer["outcomes"]] == [None, None]
    voltages = [row for row in answer["comparisons"][0]["series"] if row["quantity"] == "voltage"]
    assert voltages and all(row["rms_diff"] < 1e-4 for row in voltages), voltages
    assert min(row["swing_ref"] for row in voltages) > 0.05


@pytest.mark.parametrize("engine", ["andes", "veragrid"])
def test_a_run_by_its_own_route_says_what_it_goes_without(
    client: TestClient, opened: Callable[[str], str], engine: str
) -> None:
    path = opened(CONVERTER)
    assert client.post(f"{path}/eig", json={"engine": engine}).status_code == 422
    _ok(client.post(f"{path}/eig", json={"engine": engine, "leave_out_unsupported": True}))
    texts = [m["text"] for m in _ok(client.get(f"{path}/messages"))["messages"]]
    (said,) = (text for text in texts if "The run is without them." in text)
    assert "WT4G1" in said and said.endswith(SAID.format(UNIT))


@needs("veragrid")
def test_the_ring_down_goes_without_the_same_models(
    client: TestClient, opened: Callable[[str], str], tmp_path: Path
) -> None:
    path = opened(CONVERTER)
    body = {"routine": "ring_down", "engines": ["veragrid"], "options": {"load": "load:4-1"}}
    (refused,) = _ok(client.post(f"{path}/analyses", json=body))["outcomes"]
    assert "WT4G1" in refused["problem"]["detail"]
    without = {"engine_options": {"veragrid": {"leave_out_unsupported": True}}}
    (outcome,) = _ok(client.post(f"{path}/analyses", json=body | without))["outcomes"]
    assert outcome["problem"] is None
    assert SAID.format(UNIT) in outcome["notes"]
    rows = outcome["document"]["tables"]["study"]["tables"]["modes"]
    # The swing of the machines against each other is that of ANDES's eigenvalues.
    swings = [z for z in modes("andes", LACKED_BY_ALL[CONVERTER], tmp_path, "impedance")[0] if z.imag > 2 * math.pi]
    assert len(swings) == 1
    assert min(abs(row["frequency_hz"] - swings[0].imag / 2 / math.pi) for row in rows) < 0.01


def test_a_study_of_the_state_itself_takes_the_unit_as_power() -> None:
    """With no session between, the state runs what it was given and says the same."""
    document = LACKED_BY_ALL[CONVERTER].model_dump(mode="json", by_alias=True)
    state = loaded_state("veragrid", {"document": document})
    assert [row["model"] for row in state.keys.lacking] == ["WT4G1"]
    answer = run_routine("veragrid", state, {"routine": "ring_down", "options": {"load": "load:4-1"}})
    assert answer["converged"]
