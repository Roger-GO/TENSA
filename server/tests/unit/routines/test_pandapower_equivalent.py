"""The Ward equivalent of pandapower, rebuilt as a case of its own and solved again."""

from __future__ import annotations

import copy
from typing import Any

import numpy as np
import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import validate_case_document
from tensa.engines.pandapower.runtime import pandapower_runtime
from tensa.engines.routines import run_routine
from tests._engines import need
from tests._exchange import make_exchange

need("pandapower")


def _bus(number: int, kind: str = "pq", *, in_service: bool = True) -> dict[str, Any]:
    return {
        "key": f"bus:{number}",
        "number": number,
        "vn_kv": 110.0,
        "type": kind,
        "v_pu": 1.0,
        "angle_deg": 0.0,
        "in_service": in_service,
    }


def _line(first: int, second: int, **values: Any) -> dict[str, Any]:
    return {
        "key": f"branch:{first}-{second}-{values.get('ckt', '1')}",
        "from": first,
        "to": second,
        "ckt": "1",
        "r_pu": 0.0,
        "x_pu": 0.1,
        "b_pu": 0.0,
        "rate_a_mva": None,
        "in_service": True,
        **values,
    }


def _unit(number: int, unit: int = 1, *, p_mw: float = 0.0, v_pu: float = 1.0) -> dict[str, Any]:
    return {
        "key": f"gen:{number}-{unit}",
        "bus": number,
        "id": str(unit),
        "p_mw": p_mw,
        "q_mvar": 0.0,
        "v_set_pu": v_pu,
        "in_service": True,
    }


def _load(number: int, p_mw: float, q_mvar: float, ident: str = "1") -> dict[str, Any]:
    return {
        "key": f"load:{number}-{ident}",
        "bus": number,
        "id": ident,
        "p_mw": p_mw,
        "q_mvar": q_mvar,
        "in_service": True,
    }


def _document(**parts: Any) -> dict[str, Any]:
    return {"tensa_case": 1, "name": "equivalent", "base_mva": 100.0, "freq_hz": 60.0, **parts}


def _state(document: dict[str, Any]) -> Any:
    checked = validate_case_document(document).model_dump(mode="json", by_alias=True)
    runtime = pandapower_runtime()
    state = runtime.make_state(None, "test", None)
    runtime.dispatch(state, "load_exchange", {"document": checked}, None, None, None)
    return state


def _equivalent(state: Any, keep: list[str]) -> dict[str, Any]:
    return run_routine(
        "pandapower", state, {"routine": "equivalent", "options": {"keep": keep}}
    )


def _voltages(state: Any) -> dict[str, complex]:
    result = pandapower_runtime().dispatch(state, "run_pflow", {}, None, None, None)
    assert result["converged"]
    return {
        key: magnitude * np.exp(1j * np.radians(result["bus_angles"][key]))
        for key, magnitude in result["bus_voltages"].items()
    }


def _rebuilt(document: dict[str, Any], keep: list[str], answer: dict[str, Any]) -> dict[str, Any]:
    """The case someone would type in from the answer: the kept part, the branches, the loads."""
    small = copy.deepcopy(document)
    numbers = {int(key.split(":")[1]) for key in keep}
    small["buses"] = [bus for bus in small["buses"] if bus["number"] in numbers]
    for table in ("lines", "transformers"):
        small[table] = [
            row for row in small.get(table, []) if {row["from"], row["to"]} <= numbers
        ]
    for table in ("generators", "loads", "shunts"):
        small[table] = [row for row in small.get(table, []) if row["bus"] in numbers]
    small["dynamics"], small["events"] = [], []
    for row in answer["tables"]["branches"]:
        first, second = (int(row[end].split(":")[1]) for end in ("from_key", "to_key"))
        small["lines"].append(
            _line(first, second, ckt="EQ", r_pu=row["r_pu"], x_pu=row["x_pu"])
        )
    for row in answer["tables"]["buses"]:
        number = int(row["key"].split(":")[1])
        small["loads"].append(_load(number, row["p_mw"], row["q_mvar"], "EQ"))
    return small


def _assert_gives_the_voltages_back(
    document: dict[str, Any], keep: list[str], answer: dict[str, Any]
) -> None:
    """Magnitude and angle, from a start of its own, to the accuracy of two Newton solves."""
    assert answer["converged"], answer["status"]
    before = _voltages(_state(document))
    after = _voltages(_state(_rebuilt(document, keep, answer)))
    assert set(after) == set(keep)
    for key in keep:
        assert abs(after[key] - before[key]) < 1.0e-6, key
    for row in answer["tables"]["buses"]:
        assert row["v_before_pu"] == pytest.approx(abs(before[row["key"]]), abs=1e-7)
        assert row["v_pu"] == pytest.approx(abs(before[row["key"]]), abs=1e-6)


def _radial() -> dict[str, Any]:
    return _document(
        buses=[_bus(1, "ref"), _bus(2), _bus(3)],
        lines=[_line(1, 2), _line(2, 3)],
        generators=[_unit(1)],
        loads=[_load(3, 0.0, 20.0)],
    )


@pytest.fixture(scope="module")
def ieee14(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    document: dict[str, Any] = make_exchange(
        tmp_path_factory.mktemp("ieee14"), "ieee14/ieee14.raw"
    )["document"]
    return document


def test_a_bus_at_the_end_of_a_line_becomes_the_flow_into_it() -> None:
    document = _radial()
    answer = _equivalent(_state(document), ["bus:1", "bus:2"])

    assert answer["summary"] == {"buses_before": 3, "buses_after": 2}
    assert answer["tables"]["branches"] == []
    # By hand: reactive balance at bus 2 gives V3 = 2 V2 - 1, and the load at bus 3 gives
    # V3 (V2 - V3) / 0.1 = 0.2, so (1 - V2)(2 V2 - 1) = 0.02.
    v2 = (3.0 + (1.0 - 4.0 * 0.2 * 0.2) ** 0.5) / 4.0
    v3 = 2.0 * v2 - 1.0
    bus1, bus2 = answer["tables"]["buses"]
    assert (bus1["p_mw"], bus1["q_mvar"]) == (0.0, 0.0)
    assert bus2["v_pu"] == pytest.approx(v2, abs=1e-8)
    assert bus2["p_mw"] == pytest.approx(0.0, abs=1e-6)
    assert bus2["q_mvar"] == pytest.approx(100.0 * v2 * (v2 - v3) / 0.1, abs=1e-5)
    _assert_gives_the_voltages_back(document, ["bus:1", "bus:2"], answer)


def test_a_star_becomes_a_triangle_beside_the_lines_that_stay() -> None:
    """Bus 9 joins buses 2, 3 and 5 with x of 0.1, 0.2 and 0.4 pu, so y of 10, 5 and 2.5.

    Star to triangle: the branch i-j has y_i y_j / (sum of y), with a sum of 17.5. Line 2-3 of
    the case and the shunt at bus 3 stay in the kept part and are in no row of the answer.
    """
    document = _document(
        buses=[_bus(2, "ref"), _bus(3), _bus(5), _bus(9)],
        lines=[
            _line(9, 2),
            _line(3, 9, x_pu=0.2),
            _line(5, 9, x_pu=0.4),
            _line(2, 3, x_pu=0.3, r_pu=0.05, b_pu=0.2),
            _line(5, 3, x_pu=0.01, in_service=False),
        ],
        generators=[_unit(2)],
        loads=[_load(3, 30.0, 10.0), _load(5, -12.0, 4.0), _load(9, 20.0, 5.0)],
        shunts=[
            {"key": "shunt:3-1", "bus": 3, "id": "1", "g_mw": 2.0, "b_mvar": 15.0,
             "in_service": True}
        ],
    )
    keep = ["bus:5", "bus:3", "bus:2"]
    answer = _equivalent(_state(document), keep)

    found = {(r["from_key"], r["to_key"]): (r["r_pu"], r["x_pu"])
             for r in answer["tables"]["branches"]}
    assert set(found) == {("bus:2", "bus:3"), ("bus:2", "bus:5"), ("bus:3", "bus:5")}
    for pair, product in (
        (("bus:2", "bus:3"), 10.0 * 5.0),
        (("bus:2", "bus:5"), 10.0 * 2.5),
        (("bus:3", "bus:5"), 5.0 * 2.5),
    ):
        assert found[pair] == pytest.approx((0.0, 17.5 / product), abs=1e-6)
    _assert_gives_the_voltages_back(document, keep, answer)


def test_ieee14_and_the_units_it_loses(ieee14: dict[str, Any]) -> None:
    """The part taken away holds units with a voltage, a shunt and three transformers."""
    keep = [f"bus:{number}" for number in range(1, 6)]
    state = _state(ieee14)
    session = state.require_built().net
    lines, buses = session.line.copy(), session.bus.copy()
    answer = _equivalent(state, keep)

    assert answer["summary"] == {"buses_before": 14, "buses_after": 5}
    # Only buses 4 and 5 touch what is taken away, and line 4-5 of the case is not repeated.
    (branch,) = answer["tables"]["branches"]
    assert (branch["from_key"], branch["to_key"]) == ("bus:4", "bus:5")
    own = next(row for row in ieee14["lines"] if row["key"] == "branch:4-5-1")
    assert branch["x_pu"] > 5.0 * own["x_pu"]
    _assert_gives_the_voltages_back(ieee14, keep, answer)
    assert session.line.equals(lines) and session.bus.equals(buses)


def test_a_phase_shift_in_the_part_taken_away_is_said() -> None:
    """The admittances through a phase shift differ by direction, which R and X cannot hold."""
    document = _document(
        buses=[_bus(1, "ref"), _bus(2), _bus(3), _bus(4)],
        lines=[_line(1, 2), _line(1, 3, x_pu=0.2), _line(3, 4, x_pu=0.05)],
        transformers=[
            {"key": "branch:2-4-1", "from": 2, "to": 4, "ckt": "1", "r_pu": 0.0, "x_pu": 0.1,
             "tap": 0.98, "shift_deg": 5.0, "b_pu": 0.04, "in_service": True}
        ],
        generators=[_unit(1)],
        loads=[_load(3, 40.0, 10.0), _load(4, 20.0, 5.0)],
    )
    keep = ["bus:1", "bus:2", "bus:3"]
    answer = _equivalent(_state(document), keep)
    assert any("phase shift" in note for note in answer["notes"])
    # y of 1/0.1 through the ratio 0.98 at 5 degrees, and 1/0.05: the mean of both directions,
    # over all that meets at bus 4, where half the charging of the transformer stands too.
    tap = 0.98 * np.exp(1j * np.radians(5.0))
    near, far = -10j, -20j
    total = near + far + 0.02j
    joined = [near / np.conj(tap) * far / total, near / tap * far / total]
    expected = 2.0 / sum(joined)
    (branch,) = answer["tables"]["branches"]
    assert complex(branch["r_pu"], branch["x_pu"]) == pytest.approx(expected, abs=1e-6)
    _assert_gives_the_voltages_back(document, keep, answer)


def test_islands_units_on_one_bus_and_dead_buses() -> None:
    document = _document(
        buses=[
            _bus(10, "ref"),
            _bus(20, "pv"),
            _bus(30),
            _bus(40, "ref"),
            _bus(50),
            _bus(60, in_service=False),
            _bus(70),
        ],
        lines=[
            _line(10, 20),
            _line(20, 30),
            _line(20, 30, ckt="2", x_pu=0.3),
            _line(10, 30, in_service=False),
            _line(40, 50),
            _line(60, 70),
        ],
        generators=[
            _unit(10),
            _unit(20, 1, p_mw=10.0, v_pu=1.01),
            _unit(20, 2, p_mw=5.0, v_pu=1.01),
            _unit(40, v_pu=1.02),
        ],
        loads=[_load(30, 30.0, 10.0), _load(50, 10.0, 5.0), _load(70, 9.0, 1.0)],
    )
    keep = ["bus:10", "bus:20", "bus:40"]
    answer = _equivalent(_state(document), keep)
    assert answer["tables"]["branches"] == []
    added = {row["key"]: row["p_mw"] for row in answer["tables"]["buses"]}
    # Lossless lines: what is taken away draws its loads through the one bus it hangs on.
    assert added == pytest.approx({"bus:10": 0.0, "bus:20": 30.0, "bus:40": 10.0}, abs=1e-5)
    _assert_gives_the_voltages_back(document, keep, answer)

    with pytest.raises(ElementValidationError, match="no supply: bus:70"):
        _equivalent(_state(document), [*keep, "bus:70"])


def test_every_bus_kept_changes_nothing() -> None:
    answer = _equivalent(_state(_radial()), ["bus:1", "bus:2", "bus:3"])
    assert answer["tables"]["branches"] == []
    assert [(row["p_mw"], row["q_mvar"]) for row in answer["tables"]["buses"]] == [(0.0, 0.0)] * 3


def test_a_case_with_no_solution_says_so() -> None:
    document = _radial()
    document["loads"][0]["p_mw"] = 5000.0
    answer = _equivalent(_state(document), ["bus:1", "bus:2"])
    assert not answer["converged"]
    assert "power flow of the case has no solution" in answer["status"]


def test_refusals_name_what_is_wrong() -> None:
    with pytest.raises(ElementValidationError, match="bus:999"):
        _equivalent(_state(_radial()), ["bus:1", "bus:999"])
    with pytest.raises(ElementValidationError, match="reference bus.*bus:1"):
        _equivalent(_state(_radial()), ["bus:2"])
    document = _radial()
    document["generators"][0]["in_service"] = False
    with pytest.raises(ElementValidationError, match="no reference generator"):
        _equivalent(_state(document), ["bus:1"])
