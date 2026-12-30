"""Round trips of the ANDES exchange through real ANDES Systems."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from tensa.core.disturbance import FaultSpec
from tensa.core.errors import AndesAppError
from tensa.core.wrapper import Wrapper
from tensa.engines.andes.exchange import export_exchange
from tensa.engines.language.held import from_dict
from tests._exchange import andes_case


def _wrapper(tmp_path: Path, *names: str) -> Wrapper:
    folder = tmp_path / "input"
    folder.mkdir(exist_ok=True)
    files = [Path(shutil.copy(andes_case(name), folder / Path(name).name)) for name in names]
    wrapper = Wrapper(workspace=tmp_path, session_id="session")
    wrapper.load_case(files[0], files[1:] or None)
    return wrapper


def _export(wrapper: Wrapper, tmp_path: Path, name: str = "out") -> dict[str, Any]:
    return export_exchange(wrapper, str(tmp_path / ".sessions" / "session" / name))


def _reloaded(answer: dict[str, Any], tmp_path: Path) -> Wrapper:
    wrapper = Wrapper(workspace=tmp_path, session_id="other")
    wrapper.load_case(answer["raw"], [answer["dyr"]] if answer["dyr"] else None)
    return wrapper


def _keys(wrapper: Wrapper) -> set[str]:
    return {entry.key for entry in wrapper.keys().entries()}


def _voltages(wrapper: Wrapper) -> dict[str, float]:
    result = wrapper.run_pflow()
    return {str(idx): value for idx, value in result.bus_voltages.items()}


@pytest.mark.parametrize(
    "files",
    [
        ("ieee14/ieee14.raw", "ieee14/ieee14.dyr"),
        ("kundur/kundur.raw", "kundur/kundur_full.dyr"),
        ("wecc/wecc.raw", "wecc/wecc_full.dyr"),
    ],
)
def test_exchange_round_trip_keys_and_power_flow(tmp_path: Path, files: tuple[str, str]) -> None:
    original = _wrapper(tmp_path, *files)
    answer = _export(original, tmp_path)
    restored = _reloaded(answer, tmp_path)
    assert _keys(restored) == _keys(original)
    before = _voltages(original)
    after = _voltages(restored)
    assert after == pytest.approx(before, abs=1e-6)


@pytest.mark.parametrize(
    "files",
    [
        ("ieee14/ieee14.raw", "ieee14/ieee14.dyr"),
        ("kundur/kundur.raw", "kundur/kundur_full.dyr"),
    ],
)
def test_exchange_round_trip_eigenvalues(tmp_path: Path, files: tuple[str, str]) -> None:
    original = _wrapper(tmp_path, *files)
    original.run_pflow()
    expected = original.run_eig().eigenvalues
    restored = _reloaded(_export(original, tmp_path), tmp_path)
    restored.run_pflow()
    actual = restored.run_eig().eigenvalues
    assert len(actual) == len(expected)
    for got, want in zip(actual, expected, strict=True):
        assert got.real == pytest.approx(want.real, abs=1e-4)
        assert got.imag == pytest.approx(want.imag, abs=1e-4)


def test_edit_undo_setup_and_repeat_export(tmp_path: Path) -> None:
    wrapper = _wrapper(tmp_path, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    first = _export(wrapper, tmp_path)
    second = _export(wrapper, tmp_path)
    assert second["fingerprint"] == first["fingerprint"]
    assert Path(second["raw"]).read_bytes() == Path(first["raw"]).read_bytes()
    assert Path(second["dyr"]).read_bytes() == Path(first["dyr"]).read_bytes()

    load = wrapper.topology_snapshot().loads[0]
    wrapper.edit_element("PQ", load.idx, {"p0": float(load.params["p0"]) + 0.01})
    edited = _export(wrapper, tmp_path, "edited")
    assert edited["fingerprint"] != first["fingerprint"]
    assert Path(edited["raw"]).read_bytes() != Path(first["raw"]).read_bytes()
    wrapper.undo_last_edit()
    assert _export(wrapper, tmp_path)["fingerprint"] == first["fingerprint"]

    wrapper._ensure_setup()
    wrapper.run_pflow()
    assert _export(wrapper, tmp_path)["fingerprint"] == first["fingerprint"]


def test_export_is_a_read_and_refuses_an_outside_directory(tmp_path: Path) -> None:
    wrapper = _wrapper(tmp_path, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    _export(wrapper, tmp_path)
    assert not wrapper._require_loaded().is_setup
    wrapper.add_disturbance(
        FaultSpec(kind="fault", bus_idx=3, tf=1.0, tc=1.1, xf=0.01, rf=0.0)
    )
    assert len(wrapper.list_disturbances()) == 1
    with pytest.raises(AndesAppError, match="scratch"):
        export_exchange(wrapper, str(tmp_path / "elsewhere"))


def test_a_model_written_as_another_gets_a_note_and_the_case_goes_along_whole(tmp_path: Path) -> None:
    wrapper = _wrapper(tmp_path, "kundur/kundur.raw", "kundur/kundur_full.dyr")
    wrapper.add_element("TGOV1N", {"syn": "GENROU_1"})
    answer = _export(wrapper, tmp_path)
    assert any("TGOV1N" in note for note in answer["notes"])
    held = from_dict(json.loads(Path(answer["native"]["path"]).read_text(encoding="utf-8")))
    assert held == wrapper.held
    again = _export(wrapper, tmp_path)
    assert Path(again["native"]["path"]).read_bytes() == Path(answer["native"]["path"]).read_bytes()


def test_the_events_of_a_case_travel_beside_its_files(tmp_path: Path) -> None:
    """They are handed to the other engine as disturbances, so no note says they are lost."""
    answer = _export(_wrapper(tmp_path, "kundur/kundur_full.xlsx"), tmp_path)
    assert answer["document"]["events"]
    assert [row["kind"] for row in answer["acting"]] == ["branch_trip"], answer["acting"]
    assert not [note for note in [*answer["notes"], *answer["matpower_notes"]] if "event" in note]
