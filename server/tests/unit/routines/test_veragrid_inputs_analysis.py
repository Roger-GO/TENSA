"""VeraGrid's balance by area and zone against sums over the case document."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tensa.engines.case_doc import validate_case_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.routines import run_routine
from tensa.engines.veragrid.runtime import veragrid_runtime
from tests._exchange import make_exchange


def _unit(bus: int, ident: str, p_mw: float, limits: Any, **more: Any) -> dict[str, Any]:
    op = None if limits is None else {"p_min_mw": limits[0], "p_max_mw": limits[1]}
    return {
        "key": f"gen:{bus}-{ident}", "bus": bus, "id": ident, "p_mw": p_mw, "q_mvar": 0.0,
        "v_set_pu": 1.0, "op": op, **more,
    }


def _state(folder: Path, areas: tuple[int | None, ...]) -> Any:
    """Four buses in the given areas; buses 1 and 2 are in zone 7, 3 and 4 in zone 3."""
    buses = zip((1, 2, 3, 4), areas, (7, 7, 3, 3), strict=True)
    document = validate_case_document({
        "tensa_case": 1, "name": "balance", "base_mva": 100.0, "freq_hz": 50.0,
        "buses": [
            {
                "key": f"bus:{n}", "number": n, "vn_kv": 110.0, "area": area, "zone": zone,
                "type": "ref" if n == 1 else "isolated" if n == 4 else "pq", "in_service": n != 4,
            }
            for n, area, zone in buses
        ],
        "lines": [
            {
                "key": f"branch:{a}-{b}-1", "from": a, "to": b, "ckt": "1",
                "r_pu": 0.01, "x_pu": 0.1, "b_pu": 0.0, "rate_a_mva": 0.0,
            }
            for a, b in ((1, 2), (2, 3))
        ],
        "generators": [
            _unit(1, "1", 100.0, (20.0, 180.0)),
            _unit(1, "2", 40.0, (5.0, 60.0)),
            _unit(2, "1", 70.0, (30.0, 90.0), in_service=False),
            _unit(3, "1", 15.0, None),
        ],
        "loads": [
            # Of 50 MW a fifth is constant impedance and three tenths constant current.
            {
                "key": "load:2-1", "bus": 2, "id": "1", "p_mw": 50.0, "q_mvar": 8.0,
                "zip": {"p": [0.2, 0.3, 0.5], "q": [0.0, 0.0, 1.0]},
            },
            {"key": "load:1-1", "bus": 1, "id": "1", "p_mw": 30.0, "q_mvar": 5.0},
            {
                "key": "load:1-2", "bus": 1, "id": "2", "p_mw": 11.0, "q_mvar": 0.0,
                "in_service": False,
            },
            {"key": "load:3-1", "bus": 3, "id": "1", "p_mw": 25.0, "q_mvar": 4.0},
            {"key": "load:4-1", "bus": 4, "id": "1", "p_mw": 9.0, "q_mvar": 4.0},
        ],
        "shunts": [{"key": "shunt:3-1", "bus": 3, "id": "1", "g_mw": 2.0, "b_mvar": 10.0}],
    })
    folder.mkdir()
    write_raw_document(document, folder / "case.raw")
    state = veragrid_runtime().make_state(None, "test", None)
    state.load_exchange({
        "document": document.model_dump(mode="json", by_alias=True),
        "raw": str(folder / "case.raw"), "dyr": None, "matpower": None, "native": None,
        "fingerprint": "test", "notes": [],
    })
    return state


def _run(state: Any, by: str) -> dict[str, Any]:
    return run_routine("veragrid", state, {"routine": "inputs_analysis", "options": {"by": by}})


def _rows(answer: dict[str, Any]) -> dict[str, tuple[Any, ...]]:
    """Generation, load, balance and the two limits of each group."""
    names = ("generation_mw", "load_mw", "balance_mw", "p_min_mw", "p_max_mw")
    return {row["group"]: tuple(row[name] for name in names) for row in answer["tables"]["groups"]}


def test_sums_by_hand(tmp_path: Path) -> None:
    # Area 10 has buses 1 and 3, area 2 has buses 2 and 4. Generation in 10: 100 + 40 + 15.
    # Load: 30 + 25, and the shunt's 2 MW come off the balance. The unit at bus 3 has no
    # limits in the case, so neither has the area. The unit at bus 2 is switched off: neither
    # its output nor its limits count. Bus 4 is out of service with its load.
    state = _state(tmp_path / "case", (10, 2, 10, 2))
    answer = _run(state, "area")
    assert _rows(answer) == {
        "2": (0.0, 50.0, -50.0, 0.0, 0.0),
        "10": (155.0, 55.0, 98.0, None, None),
    }
    assert [row["group"] for row in answer["tables"]["groups"]] == ["2", "10"]
    assert any("the 2 MW the shunts draw" in note for note in answer["notes"])
    assert any("no total for area 10." in note for note in answer["notes"])
    # By zone the limits of the units at bus 1 add up on their own: 20 + 5 and 180 + 60.
    assert _rows(_run(state, "zone")) == {
        "3": (15.0, 25.0, -12.0, None, None),
        "7": (140.0, 80.0, 60.0, 25.0, 240.0),
    }


def test_a_bus_without_an_area_is_not_put_in_area_one(tmp_path: Path) -> None:
    rows = _rows(_run(_state(tmp_path / "case", (1, 1, None, None)), "area"))
    assert rows["1"][:3] == (140.0, 80.0, 60.0)
    assert rows["no area"][:3] == (15.0, 25.0, -12.0)


def test_a_case_without_areas_is_one_group(tmp_path: Path) -> None:
    answer = _run(_state(tmp_path / "case", (None, None, None, None)), "area")
    assert {name: row[:3] for name, row in _rows(answer).items()} == {"no area": (155.0, 105.0, 48.0)}
    assert any("no bus an area, so all of it is one group" in note for note in answer["notes"])


def test_ieee14_agrees_with_its_records(tmp_path: Path) -> None:
    exchange = make_exchange(tmp_path / "case", "ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    state = veragrid_runtime().make_state(None, "test", None)
    state.load_exchange(exchange)
    document = validate_case_document(exchange["document"])
    rows = _rows(_run(state, "area"))
    area = {bus.number: str(bus.area) for bus in document.buses}
    assert set(rows) == set(area.values()) and len(rows) == 2
    for name, (generation, load, balance, low, high) in rows.items():
        units = [unit for unit in document.generators if area[unit.bus] == name]
        loads = [record for record in document.loads if area[record.bus] == name]
        # Sums of the same decimals in another order.
        assert generation == pytest.approx(sum(unit.p_mw for unit in units), abs=1e-9)
        assert load == pytest.approx(sum(record.p_mw for record in loads), abs=1e-9)
        assert balance == pytest.approx(generation - load, abs=1e-9)
        assert low == pytest.approx(sum(unit.op.p_min_mw for unit in units), abs=1e-9)
        assert high == pytest.approx(sum(unit.op.p_max_mw for unit in units), abs=1e-9)
