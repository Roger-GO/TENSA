"""VeraGrid's power flow over a load profile, against arithmetic and against pandapower."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import validate_case_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.pandapower.runtime import pandapower_runtime
from tensa.engines.routines import compare_answers, run_routine
from tensa.engines.veragrid.runtime import veragrid_runtime
from tests._exchange import make_exchange


def _bus(number: int, kind: str = "pq", **extra: Any) -> dict[str, Any]:
    return {"key": f"bus:{number}", "number": number, "type": kind, "vn_kv": 100.0, **extra}


def _line(first: int, second: int, ckt: str = "1", **extra: Any) -> dict[str, Any]:
    return {
        "key": f"branch:{first}-{second}-{ckt}", "from": first, "to": second, "ckt": ckt,
        "r_pu": 0.0, "x_pu": 0.1, "b_pu": 0.0, "rate_a_mva": None, **extra,
    }


def _unit(bus: int, p_mw: float, name: str = "1", **extra: Any) -> dict[str, Any]:
    return {
        "key": f"gen:{bus}-{name}", "bus": bus, "id": name, "p_mw": p_mw, "q_mvar": 0.0,
        "v_set_pu": 1.0, "q_min_mvar": -200.0, "q_max_mvar": 200.0, **extra,
    }


def _load(bus: int, p_mw: float, q_mvar: float = 0.0, name: str = "1", **extra: Any) -> dict[str, Any]:
    return {
        "key": f"load:{bus}-{name}", "bus": bus, "id": name, "p_mw": p_mw, "q_mvar": q_mvar, **extra
    }


def _exchange(folder: Path, **parts: Any) -> dict[str, Any]:
    document = validate_case_document(
        {"tensa_case": 1, "name": "series", "base_mva": 100.0, "freq_hz": 50.0, **parts}
    )
    raw = folder / "series.raw"
    write_raw_document(document, raw)
    return {
        "document": document.model_dump(mode="json", by_alias=True),
        "raw": str(raw), "dyr": None, "matpower": None, "native": None,
        "fingerprint": "test", "notes": [],
    }


def _two_buses(folder: Path, **line: Any) -> dict[str, Any]:
    return _exchange(
        folder,
        buses=[_bus(1, "ref"), _bus(2)],
        lines=[_line(1, 2, **line)],
        generators=[_unit(1, 100.0)],
        loads=[_load(2, 100.0)],
    )


def _state(exchange: dict[str, Any]) -> Any:
    state = veragrid_runtime().make_state(None, "test", None)
    state.load_exchange(exchange)
    return state


def _pandapower(exchange: dict[str, Any]) -> Any:
    state = pandapower_runtime().make_state(None, "test", None)
    pandapower_runtime().dispatch(state, "load_exchange", exchange, None, None, None)
    return state


def _run(state: Any, profile: list[float], engine: str = "veragrid", **options: Any) -> dict[str, Any]:
    return run_routine(
        engine, state, {"routine": "pflow_series", "options": {"load_profile": profile, **options}}
    )


def test_two_buses_match_the_lossless_equations(tmp_path: Path) -> None:
    answer = _run(_state(_two_buses(tmp_path, rate_a_mva=80.0)), [0.5, 1.0], step_min=30.0)

    assert answer["converged"] and answer["status"] == "solved"
    assert answer["curves"]["voltage"]["x"] == [0.0, 0.5]
    for index, (row, p_mw) in enumerate(
        zip(answer["tables"]["steps"], (50.0, 100.0), strict=True)
    ):
        # A load of P and no Q behind X: V2 = cos(d) and P X = sin(d) cos(d).
        angle = 0.5 * math.asin(2.0 * 0.1 * p_mw / 100.0)
        voltage = answer["curves"]["voltage"]["lines"]["bus:2"][index]
        assert voltage == pytest.approx(math.cos(angle), abs=1e-9)
        assert row["load_mw"] == pytest.approx(p_mw, abs=1e-9)
        assert (row["v_min_pu"], row["v_min_key"]) == (voltage, "bus:2")
        assert answer["curves"]["flow"]["lines"]["branch:1-2-1"][index] == pytest.approx(
            p_mw, abs=1e-6
        )
        # The end at the reference bus carries the more: the line's reactive power is there.
        sent = 100.0 * math.hypot(p_mw / 100.0, (1.0 - math.cos(angle) ** 2) / 0.1)
        assert row["max_loading_pct"] == pytest.approx(100.0 * sent / 80.0, rel=1e-8)
        assert row["loss_mw"] == pytest.approx(0.0, abs=1e-6)


def test_loss_is_added_up_over_the_hours(tmp_path: Path) -> None:
    answer = _run(_state(_two_buses(tmp_path, r_pu=0.02)), [0.5, 1.0, 0.5], step_min=15.0)

    losses = []
    for p in (0.5, 1.0, 0.5):
        # With z = r + jx and a load of P alone, u = V2^2 solves
        # u^2 + (2 r P - 1) u + |z|^2 P^2 = 0, and the loss is r P^2 / u.
        half = 0.5 * (1.0 - 2.0 * 0.02 * p)
        squared = half + math.sqrt(half**2 - (0.02**2 + 0.1**2) * p**2)
        losses.append(100.0 * 0.02 * p**2 / squared)
    rows = answer["tables"]["steps"]
    assert [row["loss_mw"] for row in rows] == pytest.approx(losses, abs=1e-7)
    assert answer["summary"]["energy_loss_mwh"] == pytest.approx(sum(losses) * 0.25, abs=1e-7)


def test_a_step_past_the_limit_is_null_and_the_next_one_solves(tmp_path: Path) -> None:
    # The line carries at most 1 / (2 X) = 5 pu to a load without reactive power.
    state = _state(_two_buses(tmp_path))
    answer = _run(state, [1.0, 5.2, 1.0])

    first, lost, last = answer["tables"]["steps"]
    assert answer["converged"] and answer["status"] == "2 of 3 steps solved"
    assert answer["summary"]["not_solved"] == 1
    assert lost["load_mw"] == pytest.approx(520.0)
    assert not lost["solved"]
    assert all(lost[name] is None for name in ("loss_mw", "v_min_pu", "v_min_key"))
    assert answer["curves"]["voltage"]["lines"]["bus:2"][1] is None
    assert {**first, "step": 2} == last

    nothing = _run(state, [6.0])
    assert not nothing["converged"]
    assert nothing["summary"] == {"steps": 1, "not_solved": 1, "energy_loss_mwh": None}


def _awkward(folder: Path) -> dict[str, Any]:
    """Parallel and unrated branches, one out of service, a dead bus, several units on a
    bus, a negative load, a unit that is off and one that takes power, and a load that
    depends on its voltage."""
    return _exchange(
        folder,
        buses=[_bus(10, "ref"), _bus(7, "pv"), _bus(300), _bus(4), _bus(5, "isolated")],
        lines=[
            _line(10, 7, r_pu=0.01, rate_a_mva=100.0),
            _line(10, 7, "2", r_pu=0.02, x_pu=0.2),
            _line(7, 300, r_pu=0.01, b_pu=0.04, rate_a_mva=0.0),
            _line(300, 10, r_pu=0.02, x_pu=0.3, rate_a_mva=60.0),
            _line(300, 4, in_service=False, rate_a_mva=1.0),
        ],
        generators=[
            _unit(10, 5.0, v_set_pu=1.02),
            _unit(10, 0.0, "2", v_set_pu=1.02),
            _unit(7, 30.0),
            _unit(7, 20.0, "2"),
            _unit(7, -8.0, "3"),
            _unit(7, 99.0, "4", in_service=False),
        ],
        loads=[
            _load(300, 90.0, 30.0, zip={"p": [0.5, 0.3, 0.2], "q": [0.4, 0.4, 0.2]}),
            _load(300, 40.0, 5.0, "2", in_service=False),
            _load(7, -15.0, 2.0),
            _load(4, 12.0),
        ],
    )


def _agree(answer: dict[str, Any], other: dict[str, Any], *, pu: float, mw: float) -> None:
    found = compare_answers(other, answer)
    assert found["disagreements"] == []
    assert found["only"] == {"reference": [], "other": []}
    assert {row["quantity"] for row in found["quantities"]} >= {
        "curves.voltage", "curves.flow", "steps.loss_mw", "steps.load_mw",
    }
    for row in found["quantities"]:
        bound = pu if row["quantity"] in ("curves.voltage", "steps.v_min_pu") else mw
        assert abs(row["largest"]) <= bound, row


@pytest.mark.parametrize("follows", [True, False])
def test_an_awkward_case_agrees_with_pandapower(tmp_path: Path, follows: bool) -> None:
    exchange = _awkward(tmp_path)
    profile = [1.0, 0.6, 1.3, 0.0]
    answer = _run(_state(exchange), profile, generation_follows=follows)
    other = _run(
        _pandapower(exchange), profile, "pandapower", generation_follows=follows
    )

    # pandapower rounds a branch out of its case to 1e-7 pu, which is the gap left here.
    _agree(answer, other, pu=1e-6, mw=1e-4)
    voltages, flows = answer["curves"]["voltage"]["lines"], answer["curves"]["flow"]["lines"]
    assert voltages["bus:4"] == voltages["bus:5"] == [None] * 4
    assert flows["branch:300-4-1"] == [0.0] * 4
    assert answer["tables"]["steps"][0]["max_loading_key"] in ("branch:10-7-1", "branch:300-10-1")


@pytest.mark.parametrize("follows", [True, False])
def test_only_units_that_give_power_away_from_the_reference_follow(
    tmp_path: Path, follows: bool
) -> None:
    exchange = _exchange(
        tmp_path,
        buses=[_bus(1, "ref"), _bus(2, "pv")],
        lines=[_line(2, 1)],
        generators=[
            _unit(1, 40.0), _unit(2, 30.0), _unit(2, 20.0, "2"), _unit(2, -8.0, "3"),
            _unit(2, 99.0, "4", in_service=False),
        ],
        loads=[_load(2, 10.0), _load(1, 60.0)],
    )
    answer = _run(_state(exchange), [0.5, 2.0], generation_follows=follows)

    expected = [(50.0 * factor if follows else 50.0) - 8.0 - 10.0 * factor for factor in (0.5, 2.0)]
    assert answer["curves"]["flow"]["lines"]["branch:2-1-1"] == pytest.approx(expected, abs=1e-6)


def test_loads_of_one_bus_keep_their_own_voltage_dependence(tmp_path: Path) -> None:
    exchange = _exchange(
        tmp_path,
        buses=[_bus(1, "ref"), _bus(2)],
        lines=[_line(1, 2)],
        generators=[_unit(1, 0.0)],
        loads=[
            _load(2, 60.0, 30.0, zip={"p": [1.0, 0.0, 0.0], "q": [1.0, 0.0, 0.0]}),
            _load(2, 40.0, 10.0, "2"),
        ],
    )
    answer = _run(_state(exchange), [1.0])

    voltage = answer["curves"]["voltage"]["lines"]["bus:2"][0]
    assert answer["tables"]["steps"][0]["load_mw"] == pytest.approx(60 * voltage**2 + 40, abs=1e-7)
    # S at the far end of a line without resistance: |V1 V2| = |V2^2 + jX S*|.
    p, q = 0.6 * voltage**2 + 0.4, 0.3 * voltage**2 + 0.1
    assert math.hypot(voltage**2 + 0.1 * q, 0.1 * p) == pytest.approx(voltage, abs=1e-9)
    # pandapower holds one dependence for a bus, the mean by power, which is the same demand.
    solved = pandapower_runtime().dispatch(_pandapower(exchange), "run_pflow", {}, None, None, None)
    assert solved["bus_voltages"]["bus:2"] == pytest.approx(voltage, abs=1e-8)


def test_an_island_without_a_reference_is_said(tmp_path: Path) -> None:
    exchange = _exchange(
        tmp_path,
        buses=[_bus(1, "ref"), _bus(2), _bus(3, "pv"), _bus(4)],
        lines=[_line(1, 2), _line(3, 4)],
        generators=[_unit(1, 0.0), _unit(3, 10.0)],
        loads=[_load(2, 50.0), _load(4, 30.0)],
    )
    answer = _run(_state(exchange), [1.0])

    assert answer["curves"]["flow"]["lines"]["branch:3-4-1"][0] == pytest.approx(30.0, abs=1e-6)
    assert any("island of bus:3 has no reference bus" in note for note in answer["notes"])


def test_refusals_name_what_is_missing(tmp_path: Path) -> None:
    state = _state(_two_buses(tmp_path))
    for options in ({}, {"load_profile": []}):
        with pytest.raises(ElementValidationError, match="load_profile"):
            run_routine("veragrid", state, {"routine": "pflow_series", "options": options})
    dead = _exchange(
        tmp_path, buses=[_bus(1, "ref"), _bus(2)], lines=[_line(1, 2)],
        generators=[_unit(1, 10.0, in_service=False)], loads=[_load(2, 10.0)],
    )
    with pytest.raises(ElementValidationError, match="holds a voltage"):
        _run(_state(dead), [1.0])


@pytest.fixture(scope="module")
def ieee14(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    folder = tmp_path_factory.mktemp("veragrid-series-ieee14")
    return make_exchange(folder, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")


@pytest.mark.parametrize("follows", [True, False])
def test_ieee14_agrees_with_pandapower_and_leaves_the_session(
    ieee14: dict[str, Any], follows: bool
) -> None:
    state = _state(ieee14)
    before = [(load.P, load.Q) for load in state.grid.loads]
    profile = [0.7, 1.0, 1.25, 1.1]
    answer = _run(state, profile, step_min=30.0, generation_follows=follows)
    other = _run(
        _pandapower(ieee14), profile, "pandapower",
        step_min=30.0, generation_follows=follows,
    )

    _agree(answer, other, pu=1e-6, mw=1e-4)
    assert [(load.P, load.Q) for load in state.grid.loads] == before
