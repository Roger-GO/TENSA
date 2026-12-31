"""Systems built element by element, with the parameters and models the form used to lack."""

from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tensa.api.app import make_app
from tensa.core.andes_models import group_of
from tensa.core.errors import AndesAppError, ElementValidationError
from tensa.core.wrapper import Wrapper
from tensa.engines.andes.build import build_system
from tensa.engines.language.psse import split_records, write_records
from tensa.engines.registry import ENGINE_NAMES, engine_unavailable_reason
from tests._build_models import BASE, base_system
from tests._crash import NO_CORE_DUMP_CODE
from tests._repo import SERVER_DIR
from tests._varied import varied_document

pytestmark = pytest.mark.integration


@pytest.fixture
def wrapper(tmp_path: Path) -> Wrapper:
    held = Wrapper(workspace=tmp_path, session_id="built")
    base_system(held)
    return held


def _machine(wrapper: Wrapper, idx: str, gen: str, bus: int, **more: Any) -> None:
    wrapper.add_element(
        "GENROU",
        {"idx": idx, "name": idx, "gen": gen, "bus": bus, "Sn": 100, "Vn": 110, "H": 5.0,
         "D": 1.0, "ra": 0.003, "xl": 0.1, "xd": 1.8, "xd1": 0.3, "xd2": 0.2, "xq": 1.7,
         "xq1": 0.5, "xq2": 0.2, "Td10": 8.0, "Td20": 0.03, "Tq10": 0.4, "Tq20": 0.05} | more,
    )  # fmt: skip


def _runs(wrapper: Wrapper) -> float:
    """Power flow, eigenvalues and one second of time domain; the largest speed deviation."""
    assert wrapper.run_pflow().converged
    eig = wrapper.run_eig()
    assert eig.eigenvalues
    assert all(value.real < 1e-6 for value in eig.eigenvalues)
    speeds: list[float] = []

    def watch(_t: float, ss: Any) -> None:
        speeds.append(max(abs(float(w) - 1.0) for w in ss.GENROU.omega.v))

    result = wrapper.run_tds(tf=1.0, on_step=watch)
    assert result.converged
    assert result.final_t == pytest.approx(1.0)
    return max(speeds)


def test_two_saturated_machines_with_ieeet1_exciters_run(wrapper: Wrapper) -> None:
    for idx, gen, bus in (("M1", "G1", 1), ("M2", "G2", 2)):
        _machine(wrapper, idx, gen, bus, S10=0.12, S12=0.48)
        wrapper.add_element("IEEET1", {"idx": f"E{bus}", "name": f"E{bus}", "syn": idx})
    held = {str(entry.idx): entry for entry in wrapper.topology_snapshot().generators}
    assert held["M1"].params["S10"] == 0.12 and held["M1"].params["S12"] == 0.48
    saturated = _runs(wrapper)
    # Nothing acts on it, so it stands still.
    assert saturated < 1e-6
    # The saturation reached the machine: its field at rest is above that of a linear one.
    field = float(wrapper._require_loaded().GENROU.vf.v[0])  # noqa: SLF001
    linear = Wrapper(workspace=wrapper._workspace, session_id="linear")  # noqa: SLF001
    base_system(linear)
    for idx, gen, bus in (("M1", "G1", 1), ("M2", "G2", 2)):
        _machine(linear, idx, gen, bus, S10=0.0, S12=0.0)
        linear.add_element("IEEET1", {"idx": f"E{bus}", "name": f"E{bus}", "syn": idx})
    _runs(linear)
    assert field > float(linear._require_loaded().GENROU.vf.v[0]) + 0.01  # noqa: SLF001


def test_two_machines_with_esac1a_and_hygov4_run(wrapper: Wrapper) -> None:
    for idx, gen, bus in (("M1", "G1", 1), ("M2", "G2", 2)):
        _machine(wrapper, idx, gen, bus)
        wrapper.add_element("ESAC1A", {"idx": f"E{bus}", "name": f"E{bus}", "syn": idx})
        wrapper.add_element("HYGOV4", {"idx": f"T{bus}", "name": f"T{bus}", "syn": idx})
    assert {entry.kind for entry in wrapper.topology_snapshot().controllers} == {"ESAC1A", "HYGOV4"}
    assert _runs(wrapper) < 1e-6


# ----- a transformer on its own rating -----


def _with_transformer(folder: Path, name: str, **params: Any) -> Wrapper:
    held = Wrapper(workspace=folder, session_id=name)
    base_system(held)
    held.add_element("Bus", {"idx": 4, "name": "Bus 4", "Vn": 20})
    held.add_element(
        "Line",
        {"idx": "T34", "name": "T34", "bus1": 3, "bus2": 4, "r": 0, "b": 0, "tap": 1.02,
         "phi": 0} | params,
    )  # fmt: skip
    held.add_element("PQ", {"idx": "D4", "name": "D4", "bus": 4, "Vn": 20, "p0": 3.0, "q0": 0.6})
    held.add_element("PV", {"idx": "G4", "name": "G4", "bus": 4, "Sn": 900, "Vn": 20, "p0": 2.8, "v0": 1.0})
    return held


def _voltages(held: Wrapper) -> dict[str, complex]:
    result = held.run_pflow()
    assert result.converged
    return {
        str(idx): v * complex(math.cos(result.bus_angles[idx]), math.sin(result.bus_angles[idx]))
        for idx, v in result.bus_voltages.items()
    }


def _same_voltages(a: dict[str, complex], b: dict[str, complex], tol: float = 1e-9) -> None:
    assert a.keys() == b.keys()
    assert max(abs(a[bus] - b[bus]) for bus in a) < tol


def test_a_transformer_on_900_mva_is_the_same_one_on_the_system_base(tmp_path: Path) -> None:
    rated = _with_transformer(tmp_path, "rated", x=0.15, Sn=900)
    on_base = _with_transformer(tmp_path, "on-base", x=0.15 / 9)
    # Left out, the base is the system's and the voltages are the buses'.
    entry = on_base.topology_snapshot().transformers[0]
    assert (entry.params["Sn"], entry.params["Vn1"], entry.params["Vn2"]) == (100, 110, 20)
    expected = _voltages(on_base)
    # 0.15 pu read on 100 MVA would be nine times the impedance.
    wrong = _voltages(_with_transformer(tmp_path, "wrong", x=0.15))
    assert max(abs(wrong[bus] - expected[bus]) for bus in expected) > 0.01
    _same_voltages(_voltages(rated), expected)

    # What a table shows after the run is what was entered, not ANDES's converted value.
    shown = rated.topology_snapshot().transformers[0].params
    assert (shown["x"], shown["Sn"]) == (0.15, 900)

    # Every format of a save holds it.
    for suffix in ("xlsx", "json", "raw", "m"):
        path = tmp_path / f"rated.{suffix}"
        rated.save_case(suffix, str(path))  # type: ignore[arg-type]
        again = Wrapper(workspace=tmp_path, session_id=f"again-{suffix}")
        again.load_case(path)
        _same_voltages(_voltages(again), expected, 1e-6)


def test_the_rating_of_a_transformer_is_edited_undone_and_redone(tmp_path: Path) -> None:
    expected = _voltages(_with_transformer(tmp_path, "on-base", x=0.15 / 9))
    held = _with_transformer(tmp_path, "edited", x=0.15)
    held.edit_element("Line", "T34", {"Sn": 900})
    held.undo_last_edit()
    assert held.topology_snapshot().transformers[0].params["Sn"] == 100
    held.redo_edit()
    _same_voltages(_voltages(held), expected)


# ----- the same system in every engine -----


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    app = make_app(
        workspace=tmp_path_factory.mktemp("built"),
        bind_host="127.0.0.1",
        bind_port=8000,
        extra_allowed_hosts=frozenset({"testserver"}),
        extra_allowed_origins=frozenset({"http://testserver"}),
    )
    with TestClient(app) as test_client:
        yield test_client


def _available() -> list[str]:
    return [name for name in ENGINE_NAMES if engine_unavailable_reason(name) is None]


@contextmanager
def _built(client: TestClient, more: list[tuple[str, dict[str, Any]]]) -> Iterator[str]:
    """A session with the small system and ``more``, built over HTTP."""
    session_id = client.post("/api/sessions").json()["session_id"]
    try:
        assert client.post(f"/api/sessions/{session_id}/blank").status_code in (200, 201)
        for model, params in (*BASE, *more):
            answer = client.post(
                f"/api/sessions/{session_id}/elements", json={"model": model, "params": params}
            )
            assert answer.status_code == 201, answer.text
        yield session_id
    finally:
        client.delete(f"/api/sessions/{session_id}")


def _voltages_by_engine(client: TestClient, session_id: str) -> dict[str, dict[str, Any]]:
    answer = client.post(
        f"/api/sessions/{session_id}/analyses", json={"routine": "pflow", "engines": _available()}
    )
    assert answer.status_code == 200, answer.text
    found = {}
    for outcome in answer.json()["outcomes"]:
        assert outcome["ran"], (outcome["engine"], outcome["problem"], outcome["notes"])
        rows = outcome["document"]["tables"]["pflow"]["buses"]
        found[outcome["engine"]] = {row["key"]: row["v_pu"] for row in rows}
    return found


def _transformer(**params: Any) -> list[tuple[str, dict[str, Any]]]:
    line = {"idx": "T34", "name": "T34", "bus1": 3, "bus2": 4, "r": 0, "b": 0, "tap": 1.02}
    return [
        ("Bus", {"idx": 4, "name": "Bus 4", "Vn": 20}),
        ("Line", {**line, "phi": 0, "Vn1": 110, "Vn2": 20, **params}),
        ("PQ", {"idx": "D4", "name": "D4", "bus": 4, "Vn": 20, "p0": 0.9, "q0": 0.6}),
    ]


def test_every_engine_solves_the_rated_transformer_alike(client: TestClient) -> None:
    with _built(client, _transformer(x=0.15 / 9)) as session_id:
        expected = _voltages_by_engine(client, session_id)["andes"]
    with _built(client, _transformer(x=0.15, Sn=900)) as session_id:
        for engine, voltages in _voltages_by_engine(client, session_id).items():
            assert voltages == pytest.approx(expected, abs=1e-5), engine


def test_what_is_out_of_service_is_so_in_every_engine(client: TestClient) -> None:
    with _built(client, []) as session_id:
        expected = _voltages_by_engine(client, session_id)["andes"]
    off: list[tuple[str, dict[str, Any]]] = [
        ("PQ", {"idx": "D2", "name": "D2", "bus": 2, "Vn": 110, "p0": 0.5, "q0": 0.4, "u": 0}),
        ("Shunt", {"idx": "S3", "name": "S3", "bus": 3, "Vn": 110, "g": 0, "b": 0.5, "u": 0}),
        ("PV", {"idx": "G3", "name": "G3", "bus": 3, "Sn": 100, "Vn": 110, "p0": 0.3, "v0": 1.05,
                "u": 0}),
        # In service as they are added, taken out by an edit.
        ("PQ", {"idx": "D1", "name": "D1", "bus": 3, "Vn": 110, "p0": 0.5, "q0": 0.4}),
        ("Shunt", {"idx": "S2", "name": "S2", "bus": 3, "Vn": 110, "g": 0, "b": 0.5}),
    ]  # fmt: skip
    with _built(client, off) as session_id:
        for model, idx in (("PQ", "D1"), ("Shunt", "S2")):
            edited = client.put(
                f"/api/sessions/{session_id}/elements/{model}/{idx}", json={"params": {"u": 0}}
            )
            assert edited.status_code == 200, edited.text
        for engine, voltages in _voltages_by_engine(client, session_id).items():
            assert voltages == pytest.approx(expected, abs=1e-5), engine


def test_a_machine_out_of_service_is_no_machine_of_any_engine(wrapper: Wrapper) -> None:
    """Its static generator stays in, as ANDES has it, and its controllers go with it."""
    _machine(wrapper, "M1", "G1", 1)
    _machine(wrapper, "M2", "G2", 2, u=0)
    for bus in (1, 2):
        wrapper.add_element("IEEET1", {"idx": f"E{bus}", "name": f"E{bus}", "syn": f"M{bus}"})
    document = wrapper.case_document()
    assert {record.model for record in document.dynamics} == {"GENROU", "IEEET1"}
    assert {record.unit for record in document.dynamics} == {"gen:1-1"}
    assert any(
        "GENROU of gen:2-1" in note and "IEEET1 of gen:2-1" in note for note in document.notes
    )
    # The case keeps the machine, as one that is off.
    running = {record.key: record.in_service for record in document.devices}
    assert running["gen:1-1/machine"] and not running["gen:2-1/machine"]
    assert all(generator.in_service for generator in document.generators)

    written = write_records(document)
    # The one that is written is the one in service.
    assert [tokens[:2] for tokens in split_records(written.text)] == [["1", "GENROU"], ["1", "IEEET1"]]
    assert any("gen:2-1/machine" in note and "out of service" in note for note in written.said())


def test_a_device_the_other_engines_have_no_record_of_is_named(wrapper: Wrapper) -> None:
    wrapper.add_element(
        "ShuntSw",
        {"idx": "SW", "name": "SW", "bus": 3, "Vn": 110, "b": 0.05, "gs": "[0]", "bs": "[0.1]",
         "ns": "[2]"},
    )  # fmt: skip
    wrapper.add_element("Motor3", {"idx": "MO", "name": "MO", "bus": 3, "Vn": 110, "Sn": 20})
    wrapper.edit_element("Line", "L12", {"b1": 0.01, "b2": 0.01})
    wrapper.edit_element("Line", "L23", {"g1": 0.01})
    document = wrapper.case_document()
    notes = " ".join(document.notes)
    assert "switched shunts are fixed ones here" in notes
    assert "shunt:3-1" in notes and "Motor3 (1)" in notes
    # The case holds all of them, and what a line has at one end more than at the other.
    assert {record.kind for record in document.devices} == {"ShuntSw", "Motor3"}
    assert {line.key: line.more for line in document.lines if line.more} == {"branch:2-3-1": {"g1": 0.01}}
    # Equal susceptances at both ends are part of the line's own.
    assert {line.key: line.b_pu for line in document.lines}["branch:1-2-1"] == pytest.approx(0.04)
    assert [shunt.b_mvar for shunt in document.shunts] == [pytest.approx(5.0)]
    # A power flow switches blocks in for its own answer, and the case stays as it was given.
    assert wrapper.run_pflow().converged
    beff = float(wrapper._require_loaded().ShuntSw.beff.v[0])  # noqa: SLF001
    assert 100 * beff != pytest.approx(5.0)
    assert wrapper.case_document() == document


# ----- what is refused -----


@pytest.mark.parametrize(
    ("model", "params", "said"),
    [
        ("IEEET1", {"syn": "nobody"}, "IEEET1.syn: the case has no synchronous machine 'nobody'. It has M1"),
        ("IEEET1", {"syn": "M1", "KA": "high"}, "KA"),
        ("IEEET1", {"syn": "M1", "gain": 20}, "gain"),
        ("IEEET1", {}, "syn"),
        # ANDES gives neither of these references a target.
        ("DGPRCT1", {"dev": "nobody", "busfreq": "f"}, "DGPRCT1.dev: the case has no distributed unit 'nobody'. It has"),
        ("R", {"node1": "n1", "node2": "n2", "Vdcn1": 1, "Vdcn2": 1, "R": 1}, "node1"),
        ("ShuntSw", {"bus": 1, "Vn": 110, "bs": "0.1, 0.2; 3"}, "must be a list"),
        ("ShuntSw", {"bus": 1, "Vn": 110, "bs": "[0.1, 0.2]", "ns": "[1]"}, "equally long"),
        ("TGOV1", {"syn": "M1"}, "already has a TGOV1"),
        ("TimeSeries", {"path": "../profile.xlsx", "sheet": "S", "fields": "p", "model": "PQ",
                        "dev": "D3", "dests": "Ppf"}, "file of the workspace"),
        ("TimeSeries", {"path": "none.xlsx", "sheet": "S", "fields": "p", "model": "PQ",
                        "dev": "D3", "dests": "Ppf"}, "does not exist"),
    ],
)  # fmt: skip
def test_a_wrong_value_is_refused_and_leaves_the_system_sound(
    model: str, params: dict[str, Any], said: str, wrapper: Wrapper
) -> None:
    _machine(wrapper, "M1", "G1", 1)
    wrapper.add_element("TGOV1", {"idx": "T1", "name": "T1", "syn": "M1"})
    with pytest.raises(AndesAppError, match=re.escape(said)):
        wrapper.add_element(model, {"idx": "bad", "name": "bad", **params})
    assert wrapper.run_pflow().converged
    assert wrapper.run_tds(tf=0.05).final_t == pytest.approx(0.05)


def test_an_edit_is_checked_as_an_add_is(wrapper: Wrapper) -> None:
    _machine(wrapper, "M1", "G1", 1)
    wrapper.add_element("IEEET1", {"idx": "E1", "name": "E1", "syn": "M1"})
    with pytest.raises(ElementValidationError):
        wrapper.edit_element("IEEET1", "E1", {"KA": "high"})
    wrapper.edit_element("IEEET1", "E1", {"KA": 25})
    entry = next(e for e in wrapper.topology_snapshot().controllers if e.kind == "IEEET1")
    assert entry.params["KA"] == 25


def test_a_matrix_whose_entries_move_is_factorised_afresh() -> None:
    """KLU reads past the end of an old symbolic factorisation, which ends the process. An
    induction motor that starts from standstill has such a matrix."""
    code = """
import tempfile
from pathlib import Path
from tensa.core.wrapper import Wrapper
from tests._build_models import base_system
with tempfile.TemporaryDirectory() as folder:
    wrapper = Wrapper(workspace=Path(folder), session_id="motor")
    base_system(wrapper)
    wrapper.add_element("Motor3", {"idx": "MO", "name": "MO", "bus": 3, "Vn": 110})
    print("solved" if wrapper.run_pflow().converged else "not solved")
"""
    done = subprocess.run(
        [sys.executable, "-c", NO_CORE_DUMP_CODE + code],
        capture_output=True, text=True, cwd=SERVER_DIR, check=False, timeout=300,
        env={**os.environ, "PYTHONPATH": os.pathsep.join([str(SERVER_DIR / "src"), str(SERVER_DIR)])},
    )  # fmt: skip
    assert done.returncode == 0, done.stderr[-2000:]
    assert done.stdout.strip().endswith("solved") and "not solved" not in done.stdout


@pytest.mark.parametrize(
    ("case", "listed"),
    [
        ("kundur_motor.xlsx", {"Motor5": "Motor"}),
        ("kundur_vsc.xlsx", {"Node": "DCTopology", "VSCShunt": "StaticACDC"}),
    ],
)
def test_a_model_of_an_opened_case_is_listed(
    tmp_path: Path, case: str, listed: dict[str, str]
) -> None:
    """Every device of the file is somewhere in the topology, with its group and its values."""
    import andes

    held = Wrapper(workspace=tmp_path, session_id="opened")
    shutil.copy2(Path(andes.__file__).parent / "cases" / "kundur" / case, tmp_path / case)
    topology = held.load_case(tmp_path / case)
    # A motor is among the loads of its bus, and a device of a direct-current network by itself.
    beside = {(entry.kind, group_of(entry.kind)) for entry in (*topology.loads, *topology.others)}
    assert set(listed.items()) <= beside
    told = {
        (entry.kind, str(entry.idx))
        for bucket in ("buses", "lines", "transformers", "generators", "loads", "shunts",
                       "controllers", "others")
        for entry in getattr(topology, bucket)
    }  # fmt: skip
    timed = {"Fault", "Toggle", "Alter", "Toggler", "Summary", "Output"}
    held_by_andes = {
        (name, str(idx))
        for name, model in held._ss.models.items()
        if name not in timed
        for idx in model.idx.v
    }
    assert held_by_andes == told


def test_a_branch_without_a_resistance_has_none_in_andes() -> None:
    document = varied_document(0)
    lines = [line.model_copy(update={"r_pu": None}) for line in document.lines]
    built = build_system(document.model_copy(update={"lines": lines}))
    of_lines = [built.handles[line.key][1] for line in lines]
    assert list(built.system.Line.get("r", of_lines)) == [0.0] * len(lines)
