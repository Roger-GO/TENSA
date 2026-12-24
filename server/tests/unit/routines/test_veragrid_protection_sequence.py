"""The order of relay operations with VeraGrid, against times and currents worked out by hand."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import validate_case_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.routines import run_routine
from tensa.engines.veragrid.runtime import veragrid_runtime
from tests._exchange import make_exchange

#: The current of 1 pu at 110 kV on 100 MVA, in kA.
_BASE = 100.0 / (math.sqrt(3.0) * 110.0)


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


def _case(*units: tuple[int, float]) -> dict[str, Any]:
    """No load: a source of 0.2 pu at bus 1, two unlike lines to bus 2, one line on to bus 3.

    ``units`` are further machines, each a bus and its reactance on 100 MVA.
    """
    def line(first: int, second: int, ckt: str, x: float) -> dict[str, Any]:
        return {"key": f"branch:{first}-{second}-{ckt}", "from": first, "to": second, "ckt": ckt,
                "r_pu": 0.0, "x_pu": x, "b_pu": 0.0}

    held = {bus for bus, _x in units}
    return {
        "name": "relays", "base_mva": 100.0, "freq_hz": 50.0,
        "buses": [{"key": f"bus:{n}", "number": n, "vn_kv": 110.0, "v_pu": 1.0,
                   "type": "ref" if n == 1 else "pv" if n in held else "pq"} for n in (1, 2, 3)],
        "lines": [line(1, 2, "1", 0.1), line(1, 2, "2", 0.3), line(2, 3, "1", 0.2)],
        "generators": [
            {"key": f"gen:{bus}-1", "bus": bus, "id": "1", "p_mw": 0.0, "q_mvar": 0.0,
             "v_set_pu": 1.0, "mbase_mva": 100.0, "x_subtransient_pu": x}
            for bus, x in ((1, 0.2), *units)],
    }


def _relay(name: str, branch: str, **more: Any) -> dict[str, Any]:
    return {"name": name, "branch": f"branch:{branch}", "end": "from", "pickup_ka": 0.3,
            "time_dial": 0.1, "curve": "IEC standard inverse", "breaker_s": 0.05, **more}


def _definite(name: str, branch: str, delay: float, **more: Any) -> dict[str, Any]:
    return _relay(name, branch, **{
        "curve": "Definite time", "delay_s": delay, "time_dial": None, **more})


def _run(state: Any, relays: list[dict[str, Any]], bus: int, **options: Any) -> dict[str, Any]:
    return run_routine("veragrid", state, {"routine": "protection_sequence", "options": {
        "relays": relays, "fault_bus": f"bus:{bus}", **options}})


def _events(answer: dict[str, Any]) -> list[tuple[Any, ...]]:
    return [(row["relay"], row["event"]) for row in answer["tables"]["events"]]


def _inverse(current: float, pickup: float = 0.3, dial: float = 0.1) -> float:
    """IEC 60255, standard inverse."""
    return dial * 0.14 / ((current / pickup) ** 0.02 - 1.0)


def test_the_second_relay_goes_on_from_where_the_first_left_it(tmp_path: Path) -> None:
    # A fault at bus 2 draws 1 / (0.2 + 0.1 || 0.3) = 3.636 pu, three quarters of it by line 1.
    # With that line open line 2 carries 1 / (0.2 + 0.3) = 2 pu alone.
    answer = _run(_state(tmp_path, _case()), [_relay("two", "1-2-2"), _relay("one", "1-2-1")], 2)
    both = _BASE / 0.275
    rows = answer["tables"]["events"]
    assert _events(answer) == [
        ("one", "relay trips"), ("one", "breaker opens"),
        ("two", "relay trips"), ("two", "breaker opens")]
    assert [row["order"] for row in rows] == [1, 2, 3, 4]
    assert [row["branch"] for row in rows] == ["branch:1-2-1"] * 2 + ["branch:1-2-2"] * 2
    first = _inverse(0.75 * both)
    opens = first + 0.05
    # The part of its way relay two has made by then counts, and the rest goes at the new current.
    second = opens + (1.0 - opens / _inverse(0.25 * both)) * _inverse(2.0 * _BASE)
    assert [row["t_s"] for row in rows] == pytest.approx(
        [first, opens, second, second + 0.05], rel=1e-5)
    assert [row["current_ka"] for row in rows] == pytest.approx(
        [0.75 * both, 0.75 * both, 2.0 * _BASE, 2.0 * _BASE], rel=1e-5)
    assert [row["fault_ka"] for row in rows] == pytest.approx(
        [both, 2.0 * _BASE, 2.0 * _BASE, 0.0], rel=1e-5, abs=1e-9)
    assert answer["summary"] == {
        "cleared": True, "clearing_s": pytest.approx(second + 0.05, rel=1e-5), "trips": 2}


def test_a_unit_at_the_faulted_bus_goes_on_feeding_the_fault(tmp_path: Path) -> None:
    # The line opens, and the machine of bus 3 still has 1 / 0.25 = 4 pu for the fault.
    state = _state(tmp_path, _case((3, 0.25)))
    answer = _run(state, [_relay("a", "2-3-1")], 3)
    assert answer["summary"]["cleared"] is False and answer["summary"]["clearing_s"] is None
    last = answer["tables"]["events"][-1]
    assert last["event"] == "breaker opens"
    assert last["fault_ka"] == pytest.approx(4.0 * _BASE, rel=1e-5)
    # At the source's own bus the same, 1 / 0.2 pu.
    both = [_relay("a", "1-2-1", end="from", pickup_ka=0.1), _relay("b", "1-2-2", pickup_ka=0.1)]
    answer = _run(state, both, 1)
    assert answer["summary"]["cleared"] is False
    assert answer["tables"]["events"][-1]["fault_ka"] == pytest.approx(5.0 * _BASE, rel=1e-5)


def test_a_fault_that_goes_away(tmp_path: Path) -> None:
    state = _state(tmp_path, _case())
    relays = [_relay("a", "2-3-1")]
    # 1 / (0.2 + 0.075 + 0.2) pu.
    trip = _inverse(_BASE / 0.475)
    early = _run(state, relays, 3, fault_clears_s=0.5 * trip)
    assert _events(early) == [(None, "fault goes away")]
    assert early["summary"] == {
        "cleared": True, "clearing_s": pytest.approx(0.5 * trip), "trips": 0}
    # Later than the breaker, it is the breaker that cleared it.
    late = _run(state, relays, 3, fault_clears_s=60.0)
    assert late["summary"]["clearing_s"] == pytest.approx(trip + 0.05, rel=1e-5)
    # Between the trip and the opening: a trip is not called back.
    between = _run(state, relays, 3, fault_clears_s=trip + 0.02)
    assert _events(between) == [
        ("a", "relay trips"), (None, "fault goes away"), ("a", "breaker opens")]
    assert between["summary"]["clearing_s"] == pytest.approx(trip + 0.02, rel=1e-5)


def test_closing_again(tmp_path: Path) -> None:
    state = _state(tmp_path, _case())
    relay = _definite("r", "2-3-1", 0.3, recloses=2, dead_time_s=0.5, reclaim_s=3.0)
    # 0.35 s to the opening, 0.5 s open, and all again; after the second closing it stays open.
    lasting = _run(state, [relay], 3)
    assert [(row["event"], row["t_s"]) for row in lasting["tables"]["events"]] == [
        ("relay trips", pytest.approx(0.3)), ("breaker opens", pytest.approx(0.35)),
        ("breaker closes", pytest.approx(0.85)), ("relay trips", pytest.approx(1.15)),
        ("breaker opens", pytest.approx(1.2)), ("breaker closes", pytest.approx(1.7)),
        ("relay trips", pytest.approx(2.0)), ("breaker opens", pytest.approx(2.05)),
        ("relay locks out", pytest.approx(2.05))]
    closing = lasting["tables"]["events"][2]
    assert closing["current_ka"] == pytest.approx(_BASE / 0.475, rel=1e-5)
    assert closing["fault_ka"] == pytest.approx(_BASE / 0.475, rel=1e-5)
    assert lasting["summary"] == {"cleared": True, "clearing_s": pytest.approx(2.05), "trips": 3}
    # Gone while the breaker is open, the fault is not met again.
    passing = _run(state, [relay], 3, fault_clears_s=0.6)
    assert _events(passing) == [
        ("r", "relay trips"), ("r", "breaker opens"), (None, "fault goes away"),
        ("r", "breaker closes"), ("r", "relay counts anew")]
    assert passing["tables"]["events"][-1]["t_s"] == pytest.approx(0.85 + 3.0)
    assert passing["summary"]["clearing_s"] == pytest.approx(0.35)


def test_every_shot_of_an_inverse_relay_goes_by_its_curve(tmp_path: Path) -> None:
    relay = _relay("r", "2-3-1", recloses=1, dead_time_s=0.5, reclaim_s=3.0)
    answer = _run(_state(tmp_path, _case()), [relay], 3)
    trip = _inverse(_BASE / 0.475)
    assert [(row["event"], row["t_s"]) for row in answer["tables"]["events"]] == [
        ("relay trips", pytest.approx(trip, rel=1e-5)),
        ("breaker opens", pytest.approx(trip + 0.05, rel=1e-5)),
        ("breaker closes", pytest.approx(trip + 0.55, rel=1e-5)),
        ("relay trips", pytest.approx(2.0 * trip + 0.55, rel=1e-5)),
        ("breaker opens", pytest.approx(2.0 * trip + 0.6, rel=1e-5)),
        ("relay locks out", pytest.approx(2.0 * trip + 0.6, rel=1e-5))]


def test_a_disc_on_its_way_back(tmp_path: Path) -> None:
    # A relay on the second line behind a breaker that closes again. It runs for 0.35 s, turns
    # back for 0.5 s and runs on. Reset at once it would begin at the closing.
    state = _state(tmp_path, _case())
    closing = _definite("r", "2-3-1", 0.3, recloses=1, dead_time_s=0.5, reclaim_s=3.0)
    behind = _relay("back", "1-2-1", time_dial=0.055)
    full = _inverse(0.75 * _BASE / 0.475, dial=0.055)
    run = [
        next((row["t_s"] for row in _run(state, [closing, relay], 3)["tables"]["events"]
              if row["relay"] == "back"), None)
        for relay in (behind, {**behind, "reset_s": 10.0})]
    assert full > 0.35
    begun = 0.35 / full - 0.5 / 10.0
    assert begun > 0.0
    turned = 0.85 + (1.0 - begun) * full
    expected = [0.85 + full, turned]
    # What is due only after the second opening at 1.2 s does not come.
    assert run == [pytest.approx(t, rel=1e-5) if t < 1.2 else None for t in expected]
    assert expected[1] < 1.2 < expected[0]


def test_trips_at_once_and_the_breaker_of_another_branch(tmp_path: Path) -> None:
    state = _state(tmp_path, _case())
    # 2.1 pu are 1.1 kA: over 1.0 and under 1.2.
    answer = _run(state, [
        _relay("quick", "2-3-1", instantaneous_ka=1.0), _relay("slow", "2-3-1", end="to",
                                                               instantaneous_ka=1.2)], 3)
    quick = answer["tables"]["events"][0]
    assert (quick["relay"], quick["t_s"]) == ("quick", pytest.approx(0.01))
    assert ("slow", "relay trips") not in _events(answer)
    # Relay of line 1 that opens line 2-3: its own line stays in.
    answer = _run(state, [_definite("far", "1-2-1", 0.2, opens="branch:2-3-1")], 3)
    assert [row["branch"] for row in answer["tables"]["events"]] == ["branch:2-3-1"] * 2
    assert answer["tables"]["events"][0]["current_ka"] == pytest.approx(
        0.75 * _BASE / 0.475, rel=1e-5)
    assert answer["summary"]["clearing_s"] == pytest.approx(0.25)


def test_fault_impedance_and_no_trip(tmp_path: Path) -> None:
    state = _state(tmp_path, _case())
    answer = _run(state, [_definite("a", "2-3-1", 0.2)], 3, x_fault_pu=0.525)
    assert answer["tables"]["events"][0]["fault_ka"] == pytest.approx(_BASE / 1.0, rel=1e-5)
    quiet = _run(state, [_definite("a", "2-3-1", 0.2, pickup_ka=0.6)], 3, x_fault_pu=0.525)
    assert quiet["converged"] and quiet["tables"]["events"] == []
    assert quiet["summary"] == {"cleared": False, "clearing_s": None, "trips": 0}


def test_ieee14_agrees_with_the_study_of_one_fault(tmp_path: Path) -> None:
    exchange = make_exchange(tmp_path, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    for unit in exchange["document"]["generators"]:
        unit["x_subtransient_pu"] = unit["x_subtransient_pu"] or 0.2

    def opened(document: dict[str, Any]) -> Any:
        folder = tmp_path / str(len(list(tmp_path.iterdir())))
        return _state(folder, document)

    document = exchange["document"]
    state = opened(document)
    # Bus 4 and everything that ends on it, by the record of each branch.
    at = [(row["key"], "from" if row["from"] == 4 else "to")
          for row in [*document["lines"], *document["transformers"]] if 4 in (row["from"], row["to"])]
    assert len(at) >= 4
    single = run_routine("veragrid", state, {"routine": "protection", "options": {
        "fault_bus": "bus:4", "relays": [
            {"key": key, "end": end, "curve": "standard", "pickup_ka": 0.2, "time_multiplier": 0.1}
            for key, end in at]}})["tables"]["relays"]
    answer = _run(state, [
        {**_relay(key, "", pickup_ka=0.2), "branch": key, "end": end} for key, end in at], 4)
    assert answer["converged"], answer["status"]
    first = answer["tables"]["events"][0]
    soonest = min((row for row in single if row["trips"]), key=lambda row: row["trip_time_s"])
    assert (first["relay"], first["branch"]) == (soonest["key"], soonest["key"])
    assert first["t_s"] == pytest.approx(soonest["trip_time_s"], rel=1e-5)
    assert first["current_ka"] == pytest.approx(soonest["current_ka"], rel=1e-5)
    # Relays that all trip at one instant measure what the study of one fault gives each: a
    # transformer's two ends are at two voltages.
    ends = [(key, end) for key, _end in at for end in ("from", "to")]
    measured = _run(state, [
        {**_definite(f"{key} {end}", "", 0.1, pickup_ka=1e-6), "branch": key, "end": end}
        for key, end in ends], 4)["tables"]["events"][:len(ends)]
    alone = run_routine("veragrid", state, {"routine": "protection", "options": {
        "fault_bus": "bus:4", "relays": [
            {"key": key, "end": end, "curve": "standard", "pickup_ka": 1.0, "time_multiplier": 1.0}
            for key, end in ends]}})["tables"]["relays"]
    assert {row["relay"]: row["current_ka"] for row in measured} == pytest.approx(
        {f"{row['key']} {row['end']}": row["current_ka"] for row in alone}, rel=1e-5)
    # Bus 4 has no unit, so with all of its branches open nothing feeds it.
    assert answer["summary"]["cleared"] is True and answer["summary"]["trips"] == len(at)
    # After the first opening: the fault of the case with that branch out of service.
    without = {**document, **{kind: [
        {**row, "in_service": row["in_service"] and row["key"] != first["branch"]}
        for row in document[kind]] for kind in ("lines", "transformers")}}
    other = next(key for key, _end in at if key != first["branch"])
    again = _run(opened(without), [
        {**_definite("x", "", 9.0, pickup_ka=0.001), "branch": other}], 4)
    opening = next(row for row in answer["tables"]["events"] if row["event"] == "breaker opens")
    assert opening["fault_ka"] == pytest.approx(
        again["tables"]["events"][0]["fault_ka"], rel=1e-5)


@pytest.mark.parametrize(("change", "message"), [
    ({"name": " "}, "needs a name"),
    ({"branch": "bus:1"}, "'bus:1', which is not a branch"),
    ({"end": "middle"}, "end in row 1 of relays must be one of from, to"),
    ({"curve": "Inverse time"}, "curve in row 1 of relays must be one of IEC standard inverse"),
    ({"pickup_ka": 0.0}, "pickup_ka must be a number above 0"),
    ({"time_dial": None}, "time_dial must be a number above 0"),
    ({"breaker_s": None}, "breaker_s in row 1 of relays is missing"),
    ({"delay_s": 1.0}, "delay_s is for the curve Definite time alone"),
    ({"curve": "Definite time", "delay_s": 1.0}, "time_dial has no part in a definite time"),
    ({"recloses": 5}, "whole number up to 4"),
    ({"recloses": 1, "dead_time_s": 1.0}, "reclaim_s must be a number above 0"),
    ({"dead_time_s": 1.0}, "is for a relay that closes again"),
    ({"opens": "branch:9-9-1"}, "opens is 'branch:9-9-1'"),
])
def test_what_a_relay_cannot_be_is_refused(
    tmp_path: Path, change: dict[str, Any], message: str) -> None:
    with pytest.raises(ElementValidationError, match=message):
        _run(_state(tmp_path, _case()), [{**_relay("a", "2-3-1"), **change}], 3)


def test_what_does_not_go_together_is_refused(tmp_path: Path) -> None:
    state = _state(tmp_path, _case())
    with pytest.raises(ElementValidationError, match="two relays have the name a"):
        _run(state, [_relay("a", "2-3-1"), _relay("a", "1-2-1")], 3)
    with pytest.raises(ElementValidationError, match="no other relay can open it"):
        _run(state, [_relay("a", "2-3-1", recloses=1, dead_time_s=1.0, reclaim_s=1.0),
                     _relay("b", "2-3-1", end="to")], 3)
    with pytest.raises(ElementValidationError, match="fault_bus 'bus:8' is not a bus"):
        _run(state, [_relay("a", "2-3-1")], 8)
    case = _case()
    case["lines"][2]["in_service"] = False
    dark = _state(tmp_path / "dark", case)
    with pytest.raises(ElementValidationError, match="is out of service"):
        _run(dark, [_relay("a", "2-3-1")], 2)
    unfed = _run(dark, [_relay("a", "1-2-1")], 3)
    assert not unfed["converged"] and "nothing feeds bus:3" in unfed["status"]


def test_the_curves_offered_are_those_veragrid_has() -> None:
    """The option names them without VeraGrid, which only the engine's worker imports."""
    from tensa.engines.routines import RELAY_CURVES
    from tensa.engines.veragrid.routines.protection_sequence import _curves

    assert set(RELAY_CURVES) == set(_curves())
