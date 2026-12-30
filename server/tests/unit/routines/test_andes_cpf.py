"""Tests of the ANDES continuation power flow study."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError
from tensa.core.wrapper import Wrapper
from tensa.engines.case_doc import validate_case_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.routines import run_routine
from tests._exchange import andes_case


def _write_case(path: Path, *, with_load: bool = True, past_q_limit: bool = False) -> None:
    """A lossless two-bus case, plus an out-of-service island and load."""
    loads = [
        {"key": "load:20-1", "bus": 20, "id": "1", "p_mw": 100.0, "q_mvar": 0.0},
        {"key": "load:20-2", "bus": 20, "id": "2", "p_mw": 50.0, "q_mvar": 20.0,
         "in_service": False},
    ] if with_load else []
    generators: list[dict[str, Any]] = [
        {"key": "gen:10-1", "bus": 10, "id": "1", "p_mw": 100.0 if with_load else 0.0,
         "v_set_pu": 1.0, "q_min_mvar": -1000.0, "q_max_mvar": 1000.0},
    ]
    if past_q_limit:
        generators.append(
            {"key": "gen:20-1", "bus": 20, "id": "1", "p_mw": 0.0, "v_set_pu": 1.0,
             "q_min_mvar": -100.0, "q_max_mvar": 0.0}
        )
        loads[0]["q_mvar"] = 100.0
    document = validate_case_document({
        "name": "cpf-small",
        "base_mva": 100.0,
        "buses": [
            {"key": "bus:10", "number": 10, "vn_kv": 100.0, "type": "ref", "v_pu": 1.0},
            {"key": "bus:20", "number": 20, "vn_kv": 100.0, "type": "pq", "v_pu": 1.0},
            {"key": "bus:30", "number": 30, "vn_kv": 100.0, "type": "isolated",
             "in_service": False},
        ],
        "lines": [
            {"key": "branch:10-20-1", "from": 10, "to": 20, "ckt": "1",
             "r_pu": 0.0, "x_pu": 0.1, "b_pu": 0.0, "rate_a_mva": 0.0},
            {"key": "branch:20-30-1", "from": 20, "to": 30, "ckt": "1",
             "r_pu": 0.0, "x_pu": 0.1, "b_pu": 0.0, "in_service": False},
        ],
        "generators": generators,
        "loads": loads,
    })
    write_raw_document(document, path)


def _small_wrapper(tmp_path: Path, **kwargs: Any) -> Wrapper:
    case = tmp_path / "small.raw"
    _write_case(case, **kwargs)
    wrapper = Wrapper(workspace=tmp_path, session_id="test")
    wrapper.load_case(case)
    return wrapper


def test_lossless_two_bus_nose_matches_hand_calculation(tmp_path: Path) -> None:
    """For P=1 pu and X=0.1, the nose is P=1/(2X), hence L=4 and V=sqrt(1/2)."""
    wrapper = _small_wrapper(tmp_path)
    answer = run_routine("andes", wrapper, {"routine": "cpf", "options": {}})

    assert answer["converged"]
    assert answer["summary"]["nose_found"] is True
    # ANDES's own steps stop up to 1 % short of a nose; those of the study may not.
    assert answer["summary"]["max_loading"] == pytest.approx(4.0, abs=0.002)
    assert answer["summary"]["load_margin_mw"] == pytest.approx(400.0, abs=0.2)
    rows = {row["key"]: row for row in answer["tables"]["buses"]}
    assert rows["bus:20"]["v_pu"] == pytest.approx(2**-0.5, abs=0.005)
    # Independently, the base voltage is sqrt(0.5 + sqrt(0.25 - X^2 P^2)).
    assert rows["bus:20"]["v_base_pu"] == pytest.approx(0.9949367, abs=1e-6)
    curve = answer["curves"]["voltage"]
    assert curve["x"] == sorted(curve["x"])
    assert curve["x"][-1] == answer["summary"]["max_loading"]
    assert len(curve["lines"]["bus:20"]) == len(curve["x"])


def test_nothing_to_increase_is_refused(tmp_path: Path) -> None:
    wrapper = _small_wrapper(tmp_path, with_load=False)
    with pytest.raises(ElementValidationError, match="nothing to increase"):
        run_routine("andes", wrapper, {"routine": "cpf", "options": {}})


def test_a_base_case_past_a_limit_is_solved_with_the_limit(tmp_path: Path) -> None:
    """The unit at bus 20 would give the 100 MVAr of the load and may give none."""
    wrapper = _small_wrapper(tmp_path, past_q_limit=True)
    answer = run_routine(
        "andes", wrapper, {"routine": "cpf", "options": {"enforce_q_limits": True}}
    )
    # A load of 1 + 1j behind X = 0.1 at 1 pu: its power factor is 1/sqrt(2), so the most active
    # power is cos / (2 X (1 + sin)), and the voltage before solves the usual quadratic.
    half = 2**-0.5
    assert answer["summary"]["max_loading"] == pytest.approx(half / 0.2 / (1 + half) - 1, abs=0.002)
    rows = {row["key"]: row for row in answer["tables"]["buses"]}
    b = 1 - 2 * 0.1
    assert rows["bus:20"]["v_base_pu"] == pytest.approx(
        ((b + (b * b - 4 * 0.02) ** 0.5) / 2) ** 0.5, abs=1e-6)
    assert any("reference unit" in note for note in answer["notes"])


@pytest.fixture(scope="module")
def ieee14(tmp_path_factory: pytest.TempPathFactory) -> Wrapper:
    folder = tmp_path_factory.mktemp("andes-cpf-ieee14")
    raw = Path(shutil.copy(andes_case("ieee14/ieee14.raw"), folder / "ieee14.raw"))
    dyr = Path(shutil.copy(andes_case("ieee14/ieee14.dyr"), folder / "ieee14.dyr"))
    wrapper = Wrapper(workspace=folder, session_id="test")
    wrapper.load_case(raw, [dyr])
    return wrapper


def test_ieee14_base_voltages_and_load_margin(ieee14: Wrapper) -> None:
    answer = run_routine("andes", ieee14, {"routine": "cpf", "options": {}})
    assert answer["converged"]
    assert answer["summary"]["nose_found"] is True

    # A fresh power flow is an independent source for the first curve point.
    solved = ieee14.run_pflow()
    assert solved.converged
    rows = {row["key"]: row for row in answer["tables"]["buses"]}
    for idx, voltage in solved.bus_voltages.items():
        key = solved.keys["bus"][str(idx)]
        assert rows[key]["v_base_pu"] == pytest.approx(voltage, abs=1e-8)

    system = ieee14._require_loaded()  # noqa: SLF001
    base_mw = sum(
        float(p) * float(system.config.mva)
        for p, online in zip(system.PQ.p0.v, system.PQ.ue.v, strict=True)
        if float(online) > 0.5
    )
    assert answer["summary"]["load_margin_mw"] == pytest.approx(
        answer["summary"]["max_loading"] * base_mw, rel=1e-12
    )


def test_ieee14_load_and_generation_direction(ieee14: Wrapper) -> None:
    answer = run_routine(
        "andes", ieee14,
        {"routine": "cpf", "options": {"direction": "load_and_generation"}},
    )
    assert answer["converged"]
    # ANDES's documented IEEE 14 continuation reaches lambda about 3.258.
    assert answer["summary"]["max_loading"] == pytest.approx(3.258, abs=0.03)
