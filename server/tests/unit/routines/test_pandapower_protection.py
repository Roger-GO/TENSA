"""Overcurrent relays with pandapower, held to an IEC 60909 fault worked out in the test."""

from __future__ import annotations

import copy
import math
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


def _bus(number: int, kind: str = "pq", vn_kv: float = 110.0) -> dict[str, Any]:
    return {"key": f"bus:{number}", "number": number, "vn_kv": vn_kv, "type": kind}


def _line(first: int, second: int, x_pu: float, ckt: str = "1", **more: Any) -> dict[str, Any]:
    return {"key": f"branch:{first}-{second}-{ckt}", "from": first, "to": second, "ckt": ckt,
            "r_pu": 0.0, "x_pu": x_pu, "b_pu": 0.05, **more}


def _machine(bus: int, x_pu: float, mbase: float = 100.0, unit: int = 1) -> dict[str, Any]:
    return {"key": f"gen:{bus}-{unit}", "bus": bus, "id": str(unit), "p_mw": 10.0,
            "mbase_mva": mbase, "r_source_pu": 0.0, "x_subtransient_pu": x_pu}


def _document() -> dict[str, Any]:
    """Machines at 1 (110 kV) and 3 (20 kV, holding no voltage), a fault bus 2 between them."""
    return {
        "tensa_case": 1,
        "name": "protection",
        "base_mva": 100.0,
        "freq_hz": 60.0,
        "buses": [_bus(1, "ref"), _bus(2), _bus(3, vn_kv=20.0), _bus(4), _bus(5)],
        "lines": [
            _line(1, 2, 0.1),
            _line(1, 2, 0.1, "2", in_service=False),
            _line(2, 4, 0.3),
        ],
        "transformers": [
            {"key": "branch:2-3-1", "from": 2, "to": 3, "ckt": "1", "r_pu": 0.0, "x_pu": 0.08,
             "rate_mva": 50.0, "in_service": True}
        ],
        "generators": [_machine(1, 0.2), _machine(3, 0.25, 40.0)],
        "loads": [
            {"key": "load:4-1", "bus": 4, "id": "1", "p_mw": 30.0, "q_mvar": 10.0}
        ],
    }


def _state(document: dict[str, Any]) -> Any:
    checked = validate_case_document(document).model_dump(mode="json", by_alias=True)
    runtime = pandapower_runtime()
    state = runtime.make_state(None, "test", None)
    runtime.dispatch(state, "load_exchange", {"document": checked}, None, None, None)
    return state


def _relay(**changes: Any) -> dict[str, Any]:
    return {"key": "branch:1-2-1", "end": "from", "curve": "standard", "pickup_ka": 1.0,
            "time_multiplier": 0.5, **changes}


def _run(
    state: Any, relays: list[dict[str, Any]], fault_bus: str = "bus:2", **more: Any
) -> dict[str, Any]:
    options = {"relays": relays, "fault_bus": fault_bus, "rated_power_factor": 0.85, **more}
    return run_routine(
        "pandapower",
        state,
        {"routine": "protection", "options": options},
    )


def _kg(x_pu: float, factor: float = 0.85) -> float:
    return 1.1 / (1.0 + x_pu * math.sqrt(1.0 - factor**2))


@pytest.fixture(scope="module")
def small() -> Any:
    return _state(_document())


def test_currents_and_times_by_hand(small: Any) -> None:
    answer = _run(
        small,
        [
            _relay(),
            _relay(end="to", curve="very", pickup_ka=100.0),
            _relay(key="branch:2-3-1", curve="very", pickup_ka=0.1, time_multiplier=0.3),
            _relay(key="branch:2-3-1", end="to", curve="extremely", pickup_ka=0.5),
            _relay(key="branch:1-2-2"),
            _relay(key="branch:2-4-1"),
        ],
    )
    # Two sources of 1.1 pu, each alone behind its own path to bus 2, on 100 MVA:
    # the machine at 1 and line 1-2; the machine at 3 and the transformer, whose IEC factor
    # is 0.95 c / (1 + 0.6 x) with x on its own rating.
    left = 1.1 / (_kg(0.2) * 0.2 + 0.1) * 100.0 / math.sqrt(3.0)
    kt = 0.95 * 1.1 / (1.0 + 0.6 * 0.08)
    right = 1.1 / (_kg(0.25) * 0.25 * 100.0 / 40.0 + kt * 0.08 * 100.0 / 50.0)
    right *= 100.0 / math.sqrt(3.0)
    expected = [left / 110.0, left / 110.0, right / 110.0, right / 20.0, 0.0, 0.0]
    rows = answer["tables"]["relays"]
    assert [row["current_ka"] for row in rows] == pytest.approx(expected, rel=1e-6, abs=1e-9)
    assert [row["trips"] for row in rows] == [True, False, True, True, False, False]
    assert [row["trip_time_s"] for row in rows] == [
        pytest.approx(0.5 * 0.14 / ((expected[0] / 1.0) ** 0.02 - 1.0), rel=1e-5),
        None,
        pytest.approx(0.3 * 13.5 / (expected[2] / 0.1 - 1.0), rel=1e-5),
        pytest.approx(0.5 * 80.0 / ((expected[3] / 0.5) ** 2 - 1.0), rel=1e-5),
        None,
        None,
    ]


@pytest.fixture(scope="module")
def ieee14(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    document: dict[str, Any] = make_exchange(
        tmp_path_factory.mktemp("ieee14"), "ieee14/ieee14.raw", "ieee14/ieee14.dyr"
    )["document"]
    return document


def _iec_fault(document: dict[str, Any], fault: int) -> tuple[float, dict[tuple[str, str], float]]:
    """The fault current and the current at every branch end, in kA, on the admittance matrix."""
    places = {bus["number"]: i for i, bus in enumerate(document["buses"])}
    volts = {bus["number"]: bus["vn_kv"] for bus in document["buses"]}
    base = document["base_mva"]
    ybus = np.zeros((len(places), len(places)), dtype=complex)
    for unit in document["generators"]:
        z = complex(unit["r_source_pu"] or 0.0, unit["x_subtransient_pu"])
        z *= _kg(unit["x_subtransient_pu"]) * base / unit["mbase_mva"]
        ybus[places[unit["bus"]], places[unit["bus"]]] += 1.0 / z
    ends: dict[str, tuple[int, int, complex, float]] = {}
    for line in document["lines"]:
        ends[line["key"]] = (line["from"], line["to"], 1.0 / complex(line["r_pu"], line["x_pu"]),
                             1.0)
    for unit in document["transformers"]:
        rate = unit["rate_mva"] or base
        z = complex(unit["r_pu"], unit["x_pu"]) * base / rate
        z *= 0.95 * 1.1 / (1.0 + 0.6 * unit["x_pu"])
        ratio = (unit["tap"] or 1.0) * (unit["vn_from_kv"] or volts[unit["from"]])
        ratio /= volts[unit["from"]]
        ends[unit["key"]] = (unit["from"], unit["to"], 1.0 / z, ratio)
    for first, second, y, ratio in ends.values():
        i, j = places[first], places[second]
        ybus[i, i] += y / ratio**2
        ybus[j, j] += y
        ybus[i, j] -= y / ratio
        ybus[j, i] -= y / ratio
    unit_current = np.zeros(len(places), dtype=complex)
    unit_current[places[fault]] = 1.0
    column = np.linalg.solve(ybus, unit_current)
    current = 1.1 / column[places[fault]]
    v = -current * column
    found: dict[tuple[str, str], float] = {}
    for key, (first, second, y, ratio) in ends.items():
        i, j = places[first], places[second]
        kilo = base / math.sqrt(3.0)
        found[key, "from"] = abs(y * (v[i] / ratio - v[j]) / ratio) * kilo / volts[first]
        found[key, "to"] = abs(y * (v[j] - v[i] / ratio)) * kilo / volts[second]
    return abs(current) * base / math.sqrt(3.0) / volts[fault], found


def test_every_branch_end_of_ieee14(ieee14: dict[str, Any]) -> None:
    """Every current against a solve of its own, and the fault against the short-circuit study."""
    state = _state(ieee14)
    total, expected = _iec_fault(ieee14, 4)
    relays = [
        _relay(key=key, end=end, curve="extremely", pickup_ka=0.05, time_multiplier=0.2)
        for key, end in expected
    ]
    answer = _run(state, relays, "bus:4")
    assert answer["converged"], answer["status"]
    for row in answer["tables"]["relays"]:
        current = expected[row["key"], row["end"]]
        assert row["current_ka"] == pytest.approx(current, rel=1e-6, abs=1e-9), row["key"]
        assert row["trips"] == (current > 0.05)
        if row["trips"]:
            time = 0.2 * 80.0 / ((current / 0.05) ** 2 - 1.0)
            assert row["trip_time_s"] == pytest.approx(time, rel=1e-4)
    study = pandapower_runtime().dispatch(
        state, "run_short_circuit", {"buses": ["bus:4"], "rated_power_factor": 0.85}, None, None, None
    )
    assert study["buses"][0]["ik_ka"] == pytest.approx(total, rel=1e-6)


@pytest.mark.parametrize("factors", [None, (0.8, 0.95), (0.95, 0.8)])
def test_two_different_machines_on_one_bus_keep_their_own_correction(
    factors: tuple[float, float] | None,
) -> None:
    """With the factor of the request, and with each machine's own from the case."""
    document = _document()
    document["generators"] = [_machine(1, 0.1, unit=1), _machine(1, 0.4, 60.0, unit=2)]
    if factors is not None:
        for machine, factor in zip(document["generators"], factors, strict=True):
            machine["op"] = {"p_max_mw": factor * machine["mbase_mva"]}
    first, second = factors or (0.85, 0.85)
    more = {} if factors is None else {"rated_power_factor": None}
    answer = _run(_state(document), [_relay()], **more)
    together = 1.0 / (_kg(0.1, first) * 0.1) + 0.6 / (_kg(0.4, second) * 0.4)
    expected = 1.1 / (1.0 / together + 0.1) * 100.0 / math.sqrt(3.0) / 110.0
    assert answer["tables"]["relays"][0]["current_ka"] == pytest.approx(expected, rel=1e-6)


@pytest.mark.parametrize("silent", [0, 1])
def test_a_machine_without_impedance_beside_one_with_it_adds_nothing(silent: int) -> None:
    document = _document()
    document["generators"] = [_machine(1, 0.2, unit=1), _machine(1, 0.2, unit=2)]
    document["generators"][silent]["x_subtransient_pu"] = None
    answer = _run(_state(document), [_relay()])
    expected = 1.1 / (_kg(0.2) * 0.2 + 0.1) * 100.0 / math.sqrt(3.0) / 110.0
    assert answer["tables"]["relays"][0]["current_ka"] == pytest.approx(expected, rel=1e-6)


def test_a_power_factor_nobody_gives_is_asked_for(small: Any) -> None:
    with pytest.raises(ElementValidationError, match="gen:1-1.*rated_power_factor"):
        _run(small, [_relay()], rated_power_factor=None)


def test_a_reference_machine_without_impedance_feeds_nothing_and_is_named() -> None:
    document = _document()
    document["generators"][0]["x_subtransient_pu"] = None
    answer = _run(_state(document), [_relay(), _relay(key="branch:2-3-1")])
    line, transformer = answer["tables"]["relays"]
    assert line["current_ka"] == pytest.approx(0.0, abs=1e-9)
    assert transformer["current_ka"] > 0.1
    assert any("gen:1-1 has no subtransient reactance" in note for note in answer["notes"])


def test_a_bus_no_machine_feeds_has_no_answer(small: Any) -> None:
    answer = _run(small, [_relay()], "bus:5")
    assert not answer["converged"]
    assert answer["status"].endswith("feeds the faulted bus")


@pytest.mark.parametrize(
    ("relays", "fault_bus", "message"),
    [
        ([_relay()], "bus:99", "fault_bus"),
        ([_relay(key="branch:9-9-1")], "bus:2", "branch:9-9-1"),
        ([_relay(end="middle")], "bus:2", "end"),
        ([_relay(curve="long")], "bus:2", "curve"),
        ([_relay(pickup_ka=0.0)], "bus:2", "pickup_ka"),
        ([_relay(time_multiplier=0.0)], "bus:2", "time_multiplier"),
        ([_relay(), _relay()], "bus:2", "two relays"),
    ],
)
def test_refusals(
    small: Any, relays: list[dict[str, Any]], fault_bus: str, message: str
) -> None:
    with pytest.raises(ElementValidationError, match=message):
        _run(small, relays, fault_bus)


def test_no_machine_with_an_impedance_and_a_dead_fault_bus_are_refused() -> None:
    document = copy.deepcopy(_document())
    for unit in document["generators"]:
        unit["x_subtransient_pu"] = None
    with pytest.raises(ElementValidationError, match="subtransient reactance"):
        _run(_state(document), [_relay()])
    document = _document()
    document["buses"][4]["in_service"] = False
    with pytest.raises(ElementValidationError, match="bus:5.*out of service"):
        _run(_state(document), [_relay()], "bus:5")
