"""The open case as the engines of an analysis are handed it, through real ANDES Systems."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from tensa.core.disturbance import FaultSpec
from tensa.core.worker import HANDLERS
from tensa.core.wrapper import Wrapper
from tensa.engines.andes.exchange import export_exchange
from tensa.engines.exchange import held_case_of
from tests._exchange import andes_case


def _wrapper(tmp_path: Path, *names: str) -> Wrapper:
    folder = tmp_path / "input"
    folder.mkdir(exist_ok=True)
    files = [Path(shutil.copy(andes_case(name), folder / Path(name).name)) for name in names]
    wrapper = Wrapper(workspace=tmp_path, session_id="session")
    wrapper.load_case(files[0], files[1:] or None)
    return wrapper


def _given_to_andes(answer: dict[str, Any], tmp_path: Path) -> Wrapper:
    """A side session of ANDES that was handed ``answer``, as it comes over the pipe."""
    wrapper = Wrapper(workspace=tmp_path, session_id="other")
    HANDLERS["load_document"](wrapper, json.loads(json.dumps(answer)))
    return wrapper


@pytest.mark.parametrize(
    "files",
    [
        ("ieee14/ieee14.raw", "ieee14/ieee14.dyr"),
        ("kundur/kundur_full.xlsx",),
        ("wecc/wecc.raw", "wecc/wecc_full.dyr"),
    ],
)
def test_a_side_session_has_the_case_itself(tmp_path: Path, files: tuple[str, ...]) -> None:
    original = _wrapper(tmp_path, *files)
    given = _given_to_andes(export_exchange(original), tmp_path)
    assert given.held == original.held
    assert {entry.key for entry in given.keys().entries()} == {
        entry.key for entry in original.keys().entries()
    }
    before, after = original.run_pflow(), given.run_pflow()
    assert after.bus_voltages == pytest.approx(before.bus_voltages, abs=1e-12)
    want, got = original.run_eig().eigenvalues, given.run_eig().eigenvalues
    assert [one.real for one in got] == pytest.approx([one.real for one in want])
    assert [one.imag for one in got] == pytest.approx([one.imag for one in want])


def test_a_session_that_keeps_no_ids_still_hands_over_the_case(tmp_path: Path) -> None:
    original = _wrapper(tmp_path, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    answer = export_exchange(original) | {"held": None}
    given = _given_to_andes(answer, tmp_path)
    assert set(given.held.records) == set(original.held.records)
    assert list(given.run_pflow().bus_voltages.values()) == pytest.approx(
        list(original.run_pflow().bus_voltages.values()), abs=1e-9
    )


def test_an_edit_changes_the_fingerprint_and_its_undo_brings_it_back(tmp_path: Path) -> None:
    wrapper = _wrapper(tmp_path, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    first = export_exchange(wrapper)
    assert export_exchange(wrapper) == first

    load = wrapper.topology_snapshot().loads[0]
    wrapper.edit_element("PQ", load.idx, {"p0": float(load.params["p0"]) + 0.01})
    assert export_exchange(wrapper)["fingerprint"] != first["fingerprint"]
    wrapper.undo_last_edit()
    assert export_exchange(wrapper)["fingerprint"] == first["fingerprint"]

    wrapper.run_pflow()
    assert export_exchange(wrapper)["fingerprint"] == first["fingerprint"]


def test_it_is_a_read_and_writes_no_file(tmp_path: Path) -> None:
    wrapper = _wrapper(tmp_path, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    wrapper.add_disturbance(FaultSpec(kind="fault", bus_idx=3, tf=1.0, tc=1.1, xf=0.01, rf=0.0))
    before = sorted(tmp_path.rglob("*"))
    export_exchange(wrapper)
    assert not wrapper._require_loaded().is_setup
    assert len(wrapper.list_disturbances()) == 1
    assert sorted(tmp_path.rglob("*")) == before


def test_a_model_other_formats_write_as_another_goes_along_whole(tmp_path: Path) -> None:
    wrapper = _wrapper(tmp_path, "kundur/kundur.raw", "kundur/kundur_full.dyr")
    wrapper.add_element("TGOV1N", {"syn": "GENROU_1"})
    answer = export_exchange(wrapper)
    assert held_case_of(answer) == wrapper.held
    assert any(device["kind"] == "TGOV1N" for device in answer["document"]["devices"])


def test_the_events_of_a_case_travel_as_disturbances(tmp_path: Path) -> None:
    answer = export_exchange(_wrapper(tmp_path, "kundur/kundur_full.xlsx"))
    assert answer["document"]["events"]
    assert [row["kind"] for row in answer["acting"]] == ["branch_trip"], answer["acting"]
