"""VeraGrid's overcurrent protection against fault currents worked out by hand and by numpy."""

from __future__ import annotations

import cmath
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import validate_case_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.routines import run_routine
from tensa.engines.veragrid.runtime import veragrid_runtime
from tensa.engines.veragrid.static import run_pflow
from tests._exchange import make_exchange


def _state(folder: Path, data: dict[str, Any]) -> Any:
    document = validate_case_document(data)
    folder.mkdir(parents=True, exist_ok=True)
    write_raw_document(document, folder / "case.raw")
    state = veragrid_runtime().make_state(None, "test", None)
    state.load_exchange({
        "document": document.model_dump(mode="json", by_alias=True),
        "raw": str(folder / "case.raw"), "dyr": None, "matpower": None, "native": None,
        "fingerprint": "test", "notes": [],
    })
    return state


def _unit(bus: int, ident: str, x_pu: float | None, mbase: float, **more: Any) -> dict[str, Any]:
    return {
        "key": f"gen:{bus}-{ident}", "bus": bus, "id": ident, "p_mw": 0.0, "q_mvar": 0.0,
        "v_set_pu": 1.0, "mbase_mva": mbase, "x_subtransient_pu": x_pu, **more,
    }


def _case(**changes: Any) -> dict[str, Any]:
    """Nothing flows before the fault: 10 (110 kV) - line - 20 - transformer - 30 (20 kV).

    Bus 40 has no branch in service. Unit 2 of bus 10 is out of service.
    """
    buses = {10: ("ref", 110.0), 20: ("pq", 110.0), 30: ("pv", 20.0), 40: ("pq", 20.0)}
    return {
        "tensa_case": 1, "name": "relays", "base_mva": 100.0, "freq_hz": 50.0,
        "buses": [
            {"key": f"bus:{number}", "number": number, "vn_kv": kv, "type": kind, "v_pu": 1.0}
            for number, (kind, kv) in buses.items()
        ],
        "lines": [
            {
                "key": f"branch:{first}-{second}-1", "from": first, "to": second, "ckt": "1",
                "r_pu": 0.0, "x_pu": 0.1, "b_pu": 0.0, "in_service": second != 40,
            }
            for first, second in ((10, 20), (30, 40))
        ],
        "transformers": [{
            "key": "branch:20-30-1", "from": 20, "to": 30, "ckt": "1", "r_pu": 0.0, "x_pu": 0.15,
        }],
        "generators": [
            _unit(10, "1", 0.3, 150.0), _unit(10, "2", 0.1, 500.0, in_service=False),
            _unit(30, "1", 0.25, 50.0),
        ],
        "loads": [],
        **changes,
    }


def _relay(key: str, end: str = "from", **more: Any) -> dict[str, Any]:
    return {
        "key": key, "end": end, "curve": "standard", "pickup_ka": 0.5, "time_multiplier": 0.2, **more,
    }


def _run(state: Any, relays: list[dict[str, Any]], bus: str = "bus:20") -> dict[str, Any]:
    return run_routine("veragrid", state, {
        "routine": "protection", "options": {"relays": relays, "fault_bus": bus},
    })


def test_currents_and_times_by_hand(tmp_path: Path) -> None:
    # On 100 MVA the machines have 0.3 * 100 / 150 = 0.2 and 0.25 * 100 / 50 = 0.5 pu. For a
    # fault at bus 20 the line carries 1 / (0.2 + 0.1) pu and the transformer
    # 1 / (0.5 + 0.15) pu, each the same at its two ends but for the voltage.
    relays = [
        _relay("branch:10-20-1"), _relay("branch:10-20-1", "to", curve="very"),
        _relay("branch:20-30-1", "from", pickup_ka=0.9),
        _relay("branch:20-30-1", "to", curve="extremely", pickup_ka=2.0),
        _relay("branch:30-40-1"),
    ]
    answer = _run(_state(tmp_path, _case()), relays)
    assert answer["converged"] is True
    line, line_to, trafo, trafo_to, off = answer["tables"]["relays"]
    high, low = 100.0 / (math.sqrt(3) * 110.0), 100.0 / (math.sqrt(3) * 20.0)
    assert line["current_ka"] == pytest.approx(high / 0.3, rel=1e-6)
    assert line_to["current_ka"] == pytest.approx(high / 0.3, rel=1e-6)
    assert trafo["current_ka"] == pytest.approx(high / 0.65, rel=1e-6)
    assert trafo_to["current_ka"] == pytest.approx(low / 0.65, rel=1e-6)
    # IEC 60255: k / (M^a - 1), with M the current over the pickup.
    assert line["trip_time_s"] == pytest.approx(
        0.2 * 0.14 / ((high / 0.3 / 0.5) ** 0.02 - 1.0), rel=1e-5
    )
    assert line_to["trip_time_s"] == pytest.approx(0.2 * 13.5 / (high / 0.3 / 0.5 - 1.0), rel=1e-5)
    assert trafo_to["trip_time_s"] == pytest.approx(
        0.2 * 80.0 / ((low / 0.65 / 2.0) ** 2 - 1.0), rel=1e-5
    )
    # 0.81 kA is under a pickup of 0.9, and a line out of service carries nothing.
    assert trafo["trips"] is False and trafo["trip_time_s"] is None
    assert off["current_ka"] == 0.0 and off["trips"] is False


def test_a_bus_nothing_feeds_has_no_fault_current(tmp_path: Path) -> None:
    answer = _run(_state(tmp_path, _case()), [_relay("branch:10-20-1")], "bus:40")
    assert answer["converged"] is False
    assert "nothing feeds bus:40" in answer["status"]


def _by_itself(data: dict[str, Any], voltage: dict[str, float], angle: dict[str, float], bus: int) -> Any:
    """The currents of every branch in kA, by superposition on the voltages before the fault."""
    place = {row["number"]: i for i, row in enumerate(data["buses"])}
    before = np.array([
        cmath.rect(voltage[row["key"]], angle[row["key"]]) for row in data["buses"]
    ])
    branches = {}
    matrix = np.zeros((len(place), len(place)), dtype=complex)
    for row in [*data["lines"], *data["transformers"]]:
        i, j = place[row["from"]], place[row["to"]]
        series, half = 1.0 / complex(row["r_pu"], row["x_pu"]), 0.5j * (row.get("b_pu") or 0.0)
        tap = cmath.rect(row.get("tap") or 1.0, math.radians(row.get("shift_deg") or 0.0))
        four = np.array([
            [(series + half) / abs(tap) ** 2, -series / tap.conjugate()],
            [-series / tap, series + half],
        ])
        matrix[np.ix_([i, j], [i, j])] += four
        branches[row["key"]] = (i, j, four)
    for row in data["shunts"]:
        matrix[place[row["bus"]], place[row["bus"]]] += complex(row["g_mw"], row["b_mvar"]) / 100.0
    for row in data["generators"]:
        source = complex(row.get("r_source_pu") or 0.0, row["x_subtransient_pu"])
        matrix[place[row["bus"]], place[row["bus"]]] += row["mbase_mva"] / 100.0 / source
    column = np.linalg.inv(matrix)[:, place[bus]]
    after = before - column * before[place[bus]] / column[place[bus]]
    kv = [row["vn_kv"] for row in data["buses"]]
    answer = {}
    for key, (i, j, four) in branches.items():
        for end, k, current in zip(("from", "to"), (i, j), four @ after[[i, j]], strict=True):
            answer[key, end] = abs(current) * 100.0 / (math.sqrt(3) * kv[k])
    return answer


def test_ieee14_under_load_against_superposition(tmp_path: Path) -> None:
    data = make_exchange(tmp_path / "in", "ieee14/ieee14.raw", "ieee14/ieee14.dyr")["document"]
    state = _state(tmp_path / "case", data)
    _exchange, document, grid, keys = state.require()
    flow = run_pflow(grid, keys, document)
    ends = [(key, end) for key in keys.branches for end in ("from", "to")]
    answer = _run(state, [_relay(key, end) for key, end in ends], "bus:5")
    expected = _by_itself(data, flow["bus_voltages"], flow["bus_angles"], 5)
    assert len(expected) == 40
    for row in answer["tables"]["relays"]:
        # The power flow behind both is solved to 1e-6 pu.
        assert row["current_ka"] == pytest.approx(expected[row["key"], row["end"]], rel=1e-4, abs=1e-5)
    # The fault left the grid of the session as it was.
    assert not list(grid.short_circuit_event)


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"key": "branch:9-9-1"}, "'branch:9-9-1' is not a branch"),
        ({"end": "middle"}, "end in row . of relays must be one of from, to"),
        ({"curve": "long"}, "curve in row . of relays must be one of standard, very, extremely"),
        ({"pickup_ka": 0.0}, "pickup_ka must be above zero"),
        ({"time_multiplier": None}, "time_multiplier in row . of relays is missing"),
        ({"pickup_ka": 3.0}, "two relays are given for branch:10-20-1 at its from end"),
    ],
)
def test_a_relay_that_cannot_be(tmp_path: Path, change: dict[str, Any], reason: str) -> None:
    relay = _relay("branch:10-20-1")
    with pytest.raises(ElementValidationError, match=reason):
        _run(_state(tmp_path, _case()), [relay, {**relay, **change}])


def test_a_bus_that_cannot_be(tmp_path: Path) -> None:
    case = _case()
    case["buses"][3]["in_service"] = False
    state = _state(tmp_path / "bus", case)
    with pytest.raises(ElementValidationError, match="'bus:99' is not a bus"):
        _run(state, [_relay("branch:10-20-1")], "bus:99")
    with pytest.raises(ElementValidationError, match="bus:40 is out of service"):
        _run(state, [_relay("branch:10-20-1")], "bus:40")


def test_a_unit_without_a_reactance_feeds_no_fault(tmp_path: Path) -> None:
    """The branch from it to the fault carries nothing, and the other side what it did."""
    case = _case()
    case["generators"][2]["x_subtransient_pu"] = None
    relays = [_relay("branch:20-30-1"), _relay("branch:10-20-1")]
    before = _run(_state(tmp_path / "all", _case()), relays)["tables"]["relays"]
    answer = _run(_state(tmp_path / "without", case), relays)
    beside, other = answer["tables"]["relays"]
    assert before[0]["current_ka"] > 0.1
    assert beside["current_ka"] == pytest.approx(0.0, abs=1e-9)
    assert other["current_ka"] == pytest.approx(before[1]["current_ka"], rel=1e-7)
    assert any("no fault current: gen:30-1." in note for note in answer["notes"])
