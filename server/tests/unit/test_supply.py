"""What an outage leaves without supply, held to a plain search of the network left behind."""

from __future__ import annotations

import random

import pytest

from tensa.engines.case_doc import CaseDocument
from tensa.engines.supply import Supply, leave_load_dark, with_supply


def _case(ends: list[tuple[int, int]], refs: set[int], off: set[int] = frozenset()) -> CaseDocument:  # type: ignore[assignment]
    buses = sorted({bus for pair in ends for bus in pair} | refs)
    return CaseDocument.model_validate(
        {
            "name": "outages",
            "base_mva": 100.0,
            "buses": [
                {
                    "key": f"bus:{n}", "number": n, "vn_kv": 20.0,
                    "type": "ref" if n in refs else "pq", "in_service": n not in off,
                }
                for n in buses
            ],
            "lines": [
                {
                    "key": f"line:{i}", "from_bus": one, "to_bus": other,
                    "ckt": str(i), "r_pu": 0.0, "x_pu": 0.1, "in_service": True,
                }
                for i, (one, other) in enumerate(ends)
            ],
            "generators": [
                {"key": f"gen:{n}-1", "bus": n, "id": "1", "in_service": True} for n in sorted(refs)
            ],
            "loads": [
                {"key": f"load:{n}-1", "bus": n, "id": "1", "p_mw": float(n), "q_mvar": 0.0,
                 "in_service": True}
                for n in buses
            ],
        }
    )


def _supplied(case: CaseDocument, out: str | None) -> set[int]:
    """The buses a reference reaches, found the slow way."""
    live = {bus.number for bus in case.buses if bus.in_service}
    reached = {bus.number for bus in case.buses if bus.type == "ref"} & live
    while True:
        more = {
            other
            for line in case.lines
            if line.key != out and {line.from_bus, line.to_bus} <= live
            for one, other in ((line.from_bus, line.to_bus), (line.to_bus, line.from_bus))
            if one in reached
        }
        if more <= reached:
            return reached
        reached |= more


@pytest.mark.parametrize("seed", range(60))
def test_every_outage_is_what_a_search_of_what_is_left_finds(seed: int) -> None:
    pick = random.Random(seed)
    size = pick.randint(2, 14)
    ends = [(pick.randint(1, size), pick.randint(1, size)) for _ in range(pick.randint(1, 20))]
    ends = [(one, other) for one, other in ends if one != other] or [(1, 2)]
    buses = sorted({bus for pair in ends for bus in pair})
    refs = set(pick.sample(buses, pick.randint(1, min(3, len(buses)))))
    off = {bus for bus in buses if bus not in refs and pick.random() < 0.15}
    case = _case(ends, refs, off)
    supply, before = Supply(case), _supplied(case, None)
    for line in case.lines:
        dark = before - _supplied(case, line.key)
        buses_dark, load = supply.without(line.key)
        assert buses_dark == len(dark), line.key
        assert load == pytest.approx(sum(dark)), line.key


def test_the_line_that_feeds_all_the_load_is_not_harmless() -> None:
    case = _case([(1, 2), (2, 3), (2, 3)], {1})
    rows = with_supply(case, [{"key": "line:0", "violations": 0}, {"key": "line:1", "violations": 0}])
    assert [(row["buses_without_supply"], row["load_lost_mw"]) for row in rows] == [(2, 5.0), (0, 0.0)]
    assert leave_load_dark(rows) == 1


def test_the_only_unit_of_a_reference_bus_is_left_to_the_engine() -> None:
    assert Supply(_case([(1, 2)], {1})).without("gen:1-1") == (None, None)


def test_a_long_line_of_buses_is_walked_without_running_out_of_stack() -> None:
    case = _case([(n, n + 1) for n in range(1, 5000)], {1})
    assert Supply(case).without("line:4998") == (1, 5000.0)
