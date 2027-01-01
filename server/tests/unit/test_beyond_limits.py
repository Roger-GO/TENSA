"""A run and the modes of a system say which model starts beyond one of its limits, and what the
engine does about it (``tensa.engines.beyond_limits``)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import SiennaError
from tensa.engines.beyond_limits import Beyond, said_of_starts
from tensa.engines.sienna.starts import notes_on_start, start_refused
from tests._exchange import document_exchange, exchange_of, loaded_state, make_exchange

ASKED = "The power flow asks more of these models than their limits allow: "


@pytest.fixture(scope="module")
def system(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """Two areas whose machines all have an exciter and a governor, none at a limit."""
    exchange = make_exchange(tmp_path_factory.mktemp("case"), "kundur/kundur_full.xlsx")
    document: dict[str, Any] = exchange["document"]
    return document


def with_limit(system: dict[str, Any], kind: str, unit: str | None, **limits: float) -> Any:
    """The system with ``limits`` on the ``kind`` of ``unit``, or on every one."""
    document = json.loads(json.dumps(system))
    machine = None if unit is None else f"{unit}/machine"
    changed = [
        device
        for device in document["devices"]
        if device["kind"] == kind and (machine is None or device["refs"].get("syn") == machine)
    ]
    assert changed
    for device in changed:
        device["params"].update(limits)
    return document


def andes_answers(document: dict[str, Any], folder: Path) -> tuple[Any, Any]:
    from tensa.core.wrapper import Wrapper

    (folder / "case.tensa.json").write_text(json.dumps(document), encoding="utf-8")
    wrapper = Wrapper(workspace=folder)
    wrapper.load_case(folder / "case.tensa.json")
    assert exchange_of(wrapper)["document"]["devices"]
    return wrapper.run_tds(tf=0.5, h=1 / 120), wrapper.run_eig()


def veragrid_run(document: dict[str, Any], folder: Path) -> dict[str, Any]:
    state = loaded_state("veragrid", document_exchange(folder, document))
    answer: dict[str, Any] = state.run_tds(
        t_end=0.5, step=1 / 120, disturbances=[], load_model=None
    )
    return answer


def of_the_start(notes: list[str]) -> list[str]:
    return [note for note in notes if "power flow asks" in note or "stand still" in note]


def test_a_system_within_its_limits_says_nothing(system: dict[str, Any], tmp_path: Path) -> None:
    run, modes = andes_answers(system, tmp_path)
    assert of_the_start(run.notes) == of_the_start(modes.notes) == []
    assert of_the_start(veragrid_run(system, tmp_path)["notes"]) == []


def test_the_exciter_a_limit_is_too_low_for_is_named(
    system: dict[str, Any], tmp_path: Path
) -> None:
    document = with_limit(system, "EXDC2", "gen:3-1", VRMAX=1.5)
    run, modes = andes_answers(document, tmp_path)
    for notes in (run.notes, modes.notes):
        (note,) = of_the_start(notes)
        assert note.startswith(ASKED + "the EXDC2 of gen:3-1 starts at ")
        assert "its upper limit is 1.5." in note
        assert "ANDES moves the limit to where the model starts" in note
    (note,) = of_the_start(veragrid_run(document, tmp_path)["notes"])
    assert "gen:3-1" in note
    assert "gen:4-1" not in note


def test_both_engines_give_the_same_start_of_a_governor(
    system: dict[str, Any], tmp_path: Path
) -> None:
    document = with_limit(system, "TGOV1", None, VMAX=0.5)
    run, _ = andes_answers(document, tmp_path)
    (andes,) = of_the_start(run.notes)
    (veragrid,) = of_the_start(veragrid_run(document, tmp_path)["notes"])
    named = [note.removeprefix(ASKED).split(". ")[0].split("; ") for note in (andes, veragrid)]
    assert sorted(named[0]) == sorted(named[1])
    assert len(named[0]) == 4
    assert "VeraGrid lets the model stand there" in veragrid


def test_a_note_names_a_few_and_counts_the_rest() -> None:
    found = [Beyond(f"the SEXS of gen:{n}-1", n % 2 == 0, n, 0.5) for n in range(1, 7)]
    (note,) = said_of_starts(found, "It does this.")
    assert "gen:1-1 starts at 1 and its lower limit is 0.5; the SEXS of gen:2-1" in note
    assert "gen:4-1" in note
    assert "gen:5-1" not in note
    assert "; and 2 more. It does this." in note
    assert said_of_starts([], "It does this.") == []
    (bare,) = said_of_starts([Beyond("the IEEET1 of gen:1-1", True)], "It does this.")
    assert "the IEEET1 of gen:1-1 starts beyond its upper limit." in bare


def test_what_the_packages_of_sienna_say_of_a_limit_is_in_the_answer() -> None:
    logged = [
        {"level": "error", "text": "Regulator Voltage V_R = 7.1 outside the limits for AVR of "
         "generator-60-1. Consider updating its limits."},
        {"level": "info", "text": "generator-60-1: outside the limits"},
        {"level": "warning", "text": "Initialization of AVR in generator-50-1 failed"},
    ]  # fmt: skip
    (note,) = notes_on_start(logged)
    assert "AVR of gen:60-1. Consider" in note
    assert "50-1" not in note
    assert notes_on_start(logged[1:]) == []


def test_a_start_sienna_refuses_says_why_in_words_of_the_case() -> None:
    said = (
        "PSID could not build the simulation: Valve limits for TG in generator-50-1 (x_g1 = "
        "0.2153), outside its limits V_max = 0.01, Vmin = 0.0.  Consider updating the operating "
        "point."
    )
    told = start_refused(SiennaError(said, stage="build"))
    assert str(told).startswith("The power flow asks more of a model than its limits allow, and ")
    assert "Valve limits for TG in gen:50-1 (x_g1 = 0.2153), outside its limits" in str(told)
    assert "PSID" not in str(told)
    assert told.stage == "build"
    other = SiennaError("PSID could not build the simulation: no steady state", stage="build")
    assert start_refused(other) is other
