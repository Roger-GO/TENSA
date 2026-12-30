"""VeraGrid's harmonic study against a hand-solved one-line equivalent."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import validate_case_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.routines import run_routine
from tensa.engines.veragrid.runtime import veragrid_runtime
from tests._exchange import make_exchange

_SEQUENCE = {
    "line_r0_r1": 3.0,
    "line_x0_x1": 3.0,
    "line_b0_b1": 1.0,
    "transformer_connection": "YNyn",
    "transformer_x0_x1": 1.0,
    "machine_x2_x1": 1.0,
    "machine_x0_x1": 1.0,
}


def _document(machine: bool = True) -> dict[str, Any]:
    """Two independent islands; the second is reached only by an open branch."""
    return {
        "tensa_case": 1,
        "name": "harmonic_hand_case",
        "base_mva": 100.0,
        "freq_hz": 50.0,
        "buses": [
            {"key": "bus:1", "number": 1, "vn_kv": 100.0, "type": "ref", "v_pu": 1.0},
            {"key": "bus:2", "number": 2, "vn_kv": 100.0, "type": "pq", "v_pu": 1.0},
            {"key": "bus:3", "number": 3, "vn_kv": 100.0, "type": "ref", "v_pu": 1.0},
            {"key": "bus:4", "number": 4, "vn_kv": 100.0, "type": "pq", "v_pu": 1.0},
        ],
        "lines": [
            {
                "key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1",
                "r_pu": 0.0, "x_pu": 0.1, "b_pu": 0.0, "rate_a_mva": 0.0,
            },
            {
                "key": "branch:2-3-1", "from": 2, "to": 3, "ckt": "1",
                "r_pu": 0.0, "x_pu": 0.1, "b_pu": 0.0, "rate_a_mva": 100.0,
                "in_service": False,
            },
            {
                "key": "branch:3-4-1", "from": 3, "to": 4, "ckt": "1",
                "r_pu": 0.0, "x_pu": 0.1, "b_pu": 0.0, "rate_a_mva": 100.0,
            },
        ],
        "generators": [
            {
                "key": "gen:1-1", "bus": 1, "id": "1", "p_mw": 100.0, "q_mvar": 0.0,
                "v_set_pu": 1.0, "q_min_mvar": -100.0, "q_max_mvar": 100.0,
                "mbase_mva": 100.0, "r_source_pu": 0.0,
                "x_subtransient_pu": 0.1 if machine else None,
            },
            {
                "key": "gen:3-1", "bus": 3, "id": "1", "p_mw": 0.0, "q_mvar": 0.0,
                "v_set_pu": 1.0, "q_min_mvar": -100.0, "q_max_mvar": 100.0,
                "mbase_mva": 100.0, "r_source_pu": 0.0,
                "x_subtransient_pu": 0.1 if machine else None,
            },
        ],
        "loads": [
            {"key": "load:2-1", "bus": 2, "id": "1", "p_mw": 100.0, "q_mvar": 0.0},
            {"key": "load:4-1", "bus": 4, "id": "1", "p_mw": 0.0, "q_mvar": 0.0},
        ],
    }


def _exchange(folder: Path, *, machine: bool = True) -> dict[str, Any]:
    document = validate_case_document(_document(machine))
    raw = folder / "case.raw"
    write_raw_document(document, raw)
    return {
        "document": document.model_dump(mode="json", by_alias=True),
        "raw": str(raw), "dyr": None, "matpower": None, "native": None,
        "fingerprint": "test", "notes": [],
    }


def _run(exchange: dict[str, Any], sources: list[dict[str, Any]]) -> dict[str, Any]:
    state = veragrid_runtime().make_state(None, "test", None)
    state.load_exchange(exchange)
    return run_routine(
        "veragrid", state, {"routine": "harmonics", "options": {**_SEQUENCE, "sources": sources}}
    )


@pytest.fixture(scope="module")
def small_exchange(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    return _exchange(tmp_path_factory.mktemp("harmonic_small"))


@pytest.fixture(scope="module")
def ieee_exchange(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    return make_exchange(tmp_path_factory.mktemp("harmonic_ieee"), "ieee14/ieee14.raw", "ieee14/ieee14.dyr")


def test_hand_solved_voltage_and_islands(small_exchange: dict[str, Any]) -> None:
    answer = _run(
        small_exchange,
        [{"key": "load:2-1", "order": 5.0, "percent": 10.0, "angle_deg": 20.0}],
    )
    assert answer["converged"], answer["status"]

    # At harmonic h the slack is shorted and bus 2 sees only Z=h*j0.1. Independently
    # solve V=1-j0.1*conj(1/V) for the 1 pu constant-power load, then |Vh|=|Z*0.1*I|.
    voltage = 1.0 + 0.0j
    for _ in range(100):
        current = (1.0 / voltage).conjugate()
        voltage = 1.0 - 0.1j * current
    current = (1.0 / voltage).conjugate()
    expected_pct = 100.0 * abs(0.5j * 0.1 * current) / abs(voltage)
    row = next(row for row in answer["tables"]["voltages"] if row["key"] == "bus:2")
    # 1e-4 percentage points covers the fundamental power-flow tolerance, not the model.
    assert row["va_pct"] == pytest.approx(expected_pct, abs=1e-4)
    assert row["vb_pct"] == pytest.approx(expected_pct, abs=1e-4)
    assert row["vc_pct"] == pytest.approx(expected_pct, abs=1e-4)
    distortion = {row["key"]: row for row in answer["tables"]["distortion"]}
    assert distortion["bus:2"]["thd_a_pct"] == pytest.approx(expected_pct, abs=1e-4)
    assert distortion["bus:1"]["thd_a_pct"] == 0.0
    assert distortion["bus:4"]["thd_a_pct"] == 0.0
    assert len(answer["tables"]["voltages"]) == 4


def test_ieee14_single_order_thd(ieee_exchange: dict[str, Any]) -> None:
    answer = _run(
        ieee_exchange,
        [{"key": "load:9-1", "order": 5.0, "percent": 5.0, "angle_deg": 30.0}],
    )
    assert answer["converged"], answer["status"]
    assert len(answer["tables"]["distortion"]) == 14
    assert len(answer["tables"]["voltages"]) == 14
    distortion = {row["key"]: row for row in answer["tables"]["distortion"]}
    for row in answer["tables"]["voltages"]:
        # With one integer harmonic, THD is exactly that harmonic's percentage.
        assert distortion[row["key"]]["thd_a_pct"] == pytest.approx(row["va_pct"], abs=1e-9)
    assert max(row["va_pct"] or 0.0 for row in answer["tables"]["voltages"]) > 0.0


def test_unknown_source_load_is_refused(small_exchange: dict[str, Any]) -> None:
    with pytest.raises(ElementValidationError, match="load:99-1"):
        _run(small_exchange, [{"key": "load:99-1", "order": 5, "percent": 5, "angle_deg": 0}])


def test_fundamental_order_is_refused(small_exchange: dict[str, Any]) -> None:
    with pytest.raises(ElementValidationError, match="greater than one"):
        _run(small_exchange, [{"key": "load:2-1", "order": 1, "percent": 5, "angle_deg": 0}])


def test_missing_machine_impedance_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ElementValidationError, match="no generator in service has a subtransient"):
        _run(
            _exchange(tmp_path, machine=False),
            [{"key": "load:2-1", "order": 5, "percent": 5, "angle_deg": 0}],
        )


@pytest.mark.parametrize(("kind", "unit"), [("pv", True), ("ref", False), ("pq", False)])
def test_a_part_without_a_reference_is_left_out_by_name(
    tmp_path: Path, kind: str, unit: bool
) -> None:
    """Buses 3 and 4 have a unit but no reference, a reference but no unit, or neither."""
    made = _document()
    made["buses"][2]["type"] = kind
    made["generators"][1]["in_service"] = unit
    made["loads"][1]["p_mw"] = 20.0
    document = validate_case_document(made)
    raw = tmp_path / "case.raw"
    write_raw_document(document, raw)
    exchange = {
        "document": document.model_dump(mode="json", by_alias=True), "raw": str(raw), "dyr": None,
        "matpower": None, "native": None, "fingerprint": "test", "notes": [],
    }
    fed = {"key": "load:2-1", "order": 5.0, "percent": 10.0, "angle_deg": 0.0}
    dark = {**fed, "key": "load:4-1"}
    answer = _run(exchange, [fed, dark])
    assert answer["converged"], answer["status"]
    distortion = {row["key"]: row for row in answer["tables"]["distortion"]}
    assert distortion["bus:2"]["thd_a_pct"] > 1.0
    assert distortion["bus:4"]["thd_a_pct"] is None
    assert any("reaches load:4-1" in note for note in answer["notes"])
    assert any("bus:3, bus:4" in note for note in answer["notes"])
    with pytest.raises(ElementValidationError, match="reaches load:4-1"):
        _run(exchange, [dark])


def _behind_a_transformer(folder: Path) -> dict[str, Any]:
    """Bus 2 is fed through a transformer, and nothing but its load is on it."""
    made = _document()
    line = made["lines"].pop(0)
    made["transformers"] = [{
        "key": line["key"], "from": 1, "to": 2, "ckt": "1", "r_pu": 0.0, "x_pu": 0.1,
        "rate_mva": 100.0, "vn_from_kv": 100.0, "vn_to_kv": 100.0, "tap": 1.0,
    }]
    document = validate_case_document(made)
    raw = folder / "case.raw"
    write_raw_document(document, raw)
    return {
        "document": document.model_dump(mode="json", by_alias=True), "raw": str(raw), "dyr": None,
        "matpower": None, "native": None, "fingerprint": "test", "notes": [],
    }


def _ask(exchange: dict[str, Any], order: float, **sequence: Any) -> dict[str, Any]:
    state = veragrid_runtime().make_state(None, "test", None)
    state.load_exchange(exchange)
    sources = [{"key": "load:2-1", "order": order, "percent": 10.0, "angle_deg": 0.0}]
    options = {**_SEQUENCE, **sequence, "sources": sources}
    return run_routine("veragrid", state, {"routine": "harmonics", "options": options})


def test_the_third_harmonic_meets_the_zero_sequence_of_a_transformer(tmp_path: Path) -> None:
    exchange = _behind_a_transformer(tmp_path)
    found = {
        (ratio, order): next(
            row["va_pct"] for row in _ask(exchange, order, transformer_x0_x1=ratio)["tables"]["voltages"]
            if row["key"] == "bus:2"
        )
        for ratio in (1.0, 0.5)
        for order in (3.0, 5.0)
    }
    assert found[1.0, 3.0] > 1.0
    assert found[0.5, 3.0] == pytest.approx(0.5 * found[1.0, 3.0], rel=1e-6)
    assert found[0.5, 5.0] == pytest.approx(found[1.0, 5.0], rel=1e-9)
    # A delta on the side of the source earths the star of the load, at the same impedance.
    earthed = _ask(exchange, 3.0, transformer_connection="Dyn")["tables"]["voltages"]
    assert next(r["va_pct"] for r in earthed if r["key"] == "bus:2") == pytest.approx(found[1.0, 3.0], rel=1e-6)


def test_a_third_harmonic_with_no_path_to_ground_is_refused(tmp_path: Path) -> None:
    exchange = _behind_a_transformer(tmp_path)
    with pytest.raises(ElementValidationError, match="load:2-1"):
        _ask(exchange, 3.0, transformer_connection="YNd")
    answer = _ask(exchange, 5.0, transformer_connection="YNd")
    assert any("bus:2" in note and "to ground" in note for note in answer["notes"])
    voltages = [row for row in answer["tables"]["voltages"] if row["key"] == "bus:2"]
    assert voltages[0]["va_pct"] == pytest.approx(voltages[0]["vb_pct"], rel=1e-6)
