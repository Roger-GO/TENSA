"""VeraGrid's three-phase power flow over a load profile."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.routines import run_routine
from tests._engines import need
from tests._exchange import document_exchange, loaded_state, make_exchange
from tests._unbalanced import SEQUENCE, fault_document, phase_voltages

need("veragrid")

_SHARES = [{"key": "load:31-1", "a": 0.5, "b": 0.3, "c": 0.2}]


def _document() -> dict[str, Any]:
    document = fault_document()
    document["loads"] = [
        {"key": "load:31-1", "bus": 31, "id": "1", "p_mw": 60.0, "q_mvar": 20.0},
        {"key": "load:25-1", "bus": 25, "id": "1", "p_mw": 15.0, "q_mvar": 5.0},
    ]
    return document


def _scaled(document: dict[str, Any], factor: float) -> dict[str, Any]:
    """The case at one step: every load, and every unit with an output off the reference."""
    scaled = copy.deepcopy(document)
    reference = {bus["number"] for bus in scaled["buses"] if bus["type"] == "ref"}
    for load in scaled["loads"]:
        load["p_mw"], load["q_mvar"] = load["p_mw"] * factor, load["q_mvar"] * factor
    for unit in scaled["generators"]:
        if unit["bus"] not in reference and unit["p_mw"] > 0.0:
            unit["p_mw"] *= factor
    return scaled


def _run(
    state: Any, routine: str = "pflow_3ph_series", engine: str = "veragrid", **options: Any
) -> dict[str, Any]:
    given = {**SEQUENCE, "load_shares": _SHARES, **options}
    return run_routine(engine, state, {"routine": routine, "options": given})


@pytest.fixture(scope="module")
def state(tmp_path_factory: pytest.TempPathFactory) -> Any:
    return loaded_state(
        "veragrid", document_exchange(tmp_path_factory.mktemp("phases"), _document())
    )


def test_every_step_is_an_independent_solution(state: Any) -> None:
    profile = [1.0, 0.5, 1.4]
    answer = _run(state, load_profile=profile, step_min=30.0)
    assert answer["status"] == "solved"
    a = complex(-0.5, 3**0.5 / 2)
    curve = answer["curves"]["unbalance"]
    assert curve["x"] == [0.0, 0.5, 1.0]
    rows = answer["tables"]["steps"]
    for step, factor in enumerate(profile):
        shares = {"load:31-1": (0.5, 0.3, 0.2)}
        expected = phase_voltages(_scaled(_document(), factor), SEQUENCE, shares)
        unbalance = {}
        for number, phases in expected.items():
            positive = phases[0] + a * phases[1] + a**2 * phases[2]
            negative = phases[0] + a**2 * phases[1] + a * phases[2]
            unbalance[f"bus:{number}"] = 100.0 * abs(negative / positive)
            found = curve["lines"][f"bus:{number}"][step]
            assert found == pytest.approx(unbalance[f"bus:{number}"], abs=1e-5)
        lowest = min((min(abs(phases)), f"bus:{number}") for number, phases in expected.items())
        assert rows[step]["v_min_pu"] == pytest.approx(lowest[0], abs=1e-7)
        assert rows[step]["v_min_key"] == lowest[1]
        assert rows[step]["max_unbalance_key"] == max(unbalance, key=unbalance.__getitem__)
    losses = [row["loss_mw"] for row in rows]
    assert losses[1] < losses[0] < losses[2]
    assert answer["summary"]["energy_loss_mwh"] == pytest.approx(0.5 * sum(losses))
    assert answer["summary"]["max_unbalance_pct"] == rows[2]["max_unbalance_pct"] > 1.0


def test_a_step_is_the_study_of_one_state_with_mixed_loads(tmp_path: Path) -> None:
    document = _document()
    document["loads"][0]["zip"] = {"p": [0.3, 0.4, 0.3], "q": [0.5, 0.2, 0.3]}
    series = _run(loaded_state("veragrid", document_exchange(tmp_path / "a", document)),
                  load_profile=[1.0, 0.6])
    held = loaded_state("veragrid", document_exchange(tmp_path / "b", _scaled(document, 0.6)))
    single = _run(held, "pflow_3ph")
    row = series["tables"]["steps"][1]
    assert row["loss_mw"] == pytest.approx(single["summary"]["loss_mw"], abs=1e-6)
    assert row["max_unbalance_pct"] == pytest.approx(
        single["summary"]["max_unbalance_pct"], abs=1e-6
    )


def test_pandapower_gives_the_same_at_each_step(tmp_path: Path) -> None:
    pytest.importorskip("pandapower")
    document = _document()
    # pandapower gives no machine but the reference a path for the negative sequence.
    document["generators"] = document["generators"][:1]
    document["buses"][3]["type"] = "pq"
    mine = _run(loaded_state("veragrid", document_exchange(tmp_path / "a", document)),
                load_profile=[1.0, 0.7])
    for step, factor in enumerate((1.0, 0.7)):
        exchange = document_exchange(tmp_path / f"p{step}", _scaled(document, factor))
        other = _run(loaded_state("pandapower", exchange), "pflow_3ph", "pandapower")
        row = mine["tables"]["steps"][step]
        assert row["max_unbalance_pct"] == pytest.approx(
            other["summary"]["max_unbalance_pct"], abs=2e-4
        )
        assert row["loss_mw"] == pytest.approx(other["summary"]["loss_mw"], abs=2e-3)


def test_ieee14_balanced_has_no_unbalance_and_the_ordinary_losses(tmp_path: Path) -> None:
    exchange = make_exchange(tmp_path, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    state = loaded_state("veragrid", exchange)
    third = 1.0 / 3.0
    even = [{"key": exchange["document"]["loads"][0]["key"], "a": third, "b": third, "c": third}]
    answer = _run(state, transformer_connection="Dyn", load_shares=even, load_profile=[1.0, 0.8])
    flat = run_routine(
        "veragrid", state, {"routine": "pflow_series", "options": {"load_profile": [1.0, 0.8]}}
    )
    for row, other in zip(answer["tables"]["steps"], flat["tables"]["steps"], strict=True):
        assert row["max_unbalance_pct"] == pytest.approx(0.0, abs=1e-6)
        assert row["loss_mw"] == pytest.approx(other["loss_mw"], abs=1e-4)
        assert row["v_min_pu"] == pytest.approx(other["v_min_pu"], abs=1e-6)


def test_a_step_without_a_solution_is_left_out(state: Any) -> None:
    answer = _run(state, load_profile=[1.0, 200.0])
    assert answer["converged"] is True and answer["status"] == "1 of 2 steps solved"
    assert answer["tables"]["steps"][1]["solved"] is False
    assert answer["tables"]["steps"][1]["loss_mw"] is None
    assert answer["curves"]["unbalance"]["lines"]["bus:31"][1] is None
    assert any(note.startswith("Step 1: ") for note in answer["notes"])
    # The step after one that failed starts afresh.
    again = _run(state, load_profile=[200.0, 1.0])
    assert again["tables"]["steps"][1]["loss_mw"] == pytest.approx(
        answer["tables"]["steps"][0]["loss_mw"], abs=1e-7
    )
    none = _run(state, load_profile=[200.0])
    assert none["converged"] is False and none["summary"]["energy_loss_mwh"] is None


def test_what_cannot_be_used_is_refused(state: Any) -> None:
    with pytest.raises(ElementValidationError, match="unknown load key 'load:9-9'"):
        _run(state, load_profile=[1.0], load_shares=[{"key": "load:9-9", "a": 1, "b": 0, "c": 0}])
    with pytest.raises(ElementValidationError, match="sum to 0.9"):
        _run(state, load_profile=[1.0],
             load_shares=[{"key": "load:31-1", "a": 0.4, "b": 0.3, "c": 0.2}])
