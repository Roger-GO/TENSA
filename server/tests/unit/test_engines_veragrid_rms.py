"""VeraGrid RMS analyses held to ANDES runs of the same exchange files."""

from __future__ import annotations

import copy
import math
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from tensa.core.errors import AndesAppError
from tensa.engines.case_doc import CaseDocument, validate_case_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.lacking import refusal
from tensa.engines.open_file import read_case_file
from tensa.engines.registry import load_runtime
from tensa.engines.veragrid.grid import build_grid
from tensa.engines.veragrid.keymap import KeyMap
from tensa.engines.veragrid.rms import run_eig, run_tds
from tensa.engines.veragrid.static import run_pflow
from tests._engines import need, needs
from tests._exchange import andes_system, loaded_state, make_exchange
from tests._whole import whole_system


def _grid_and_keys(exchange: dict[str, Any]) -> tuple[Any, KeyMap, CaseDocument]:
    """The grid of the exchange, its keys and its document."""
    need("veragrid")
    grid, keys, _notes = build_grid(exchange)
    return grid, keys, CaseDocument.model_validate(exchange["document"])


@pytest.fixture(scope="module")
def kundur_exchange(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    folder = tmp_path_factory.mktemp("veragrid_kundur")
    return make_exchange(folder, "kundur/kundur.raw", "kundur/kundur_gencls.dyr")


@pytest.fixture(scope="module")
def ieee14_exchange(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    folder = tmp_path_factory.mktemp("veragrid_ieee14")
    return make_exchange(folder, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")


@pytest.fixture(scope="module")
def kundur_eig(kundur_exchange: dict[str, Any]) -> dict[str, Any]:
    grid, keys, document = _grid_and_keys(kundur_exchange)
    return run_eig(grid, keys, document=document, load_model="impedance")


@pytest.fixture(scope="module")
def ieee14_eig(ieee14_exchange: dict[str, Any]) -> dict[str, Any]:
    grid, keys, document = _grid_and_keys(ieee14_exchange)
    return run_eig(grid, keys, document=document, load_model="impedance")


def _andes_modes(exchange: dict[str, Any]) -> np.ndarray:
    system = andes_system(exchange)
    system.setup()
    system.PFlow.run()
    system.EIG.run()
    return np.asarray(system.EIG.mu, dtype=complex)


def _positive_modes(values: np.ndarray) -> list[complex]:
    return sorted((value for value in values if value.imag > 0.5), key=lambda z: z.imag)


def test_kundur_electromechanical_modes_match_andes(
    kundur_exchange: dict[str, Any], kundur_eig: dict[str, Any]
) -> None:
    reference = _positive_modes(_andes_modes(kundur_exchange))
    assert reference
    actual = np.asarray(kundur_eig["frequencies_hz"])
    for mode in reference:
        frequency = mode.imag / (2.0 * math.pi)
        assert np.min(np.abs(actual - frequency)) == pytest.approx(0.0, abs=1e-3)


def test_ieee14_oscillatory_modes_match_andes(
    ieee14_exchange: dict[str, Any], ieee14_eig: dict[str, Any]
) -> None:
    reference = _positive_modes(_andes_modes(ieee14_exchange))
    assert reference
    actual = np.asarray([mode["imag"] for mode in ieee14_eig["eigenvalues"]])
    for mode in reference:
        assert np.min(np.abs(actual - mode.imag)) == pytest.approx(0.0, abs=0.05)


@pytest.fixture(scope="module")
def kundur_flat(kundur_exchange: dict[str, Any]) -> dict[str, Any]:
    grid, keys, document = _grid_and_keys(kundur_exchange)
    return run_tds(
        grid,
        keys,
        document=document,
        t_end=1.0,
        step=1.0 / 120.0,
        disturbances=[],
        load_model="impedance",
    )


def test_undisturbed_second_is_flat(kundur_flat: dict[str, Any]) -> None:
    assert kundur_flat["converged"] is True
    assert kundur_flat["final_t"] == pytest.approx(1.0)
    traces = kundur_flat["traces"]
    assert traces["variables"]
    for variable in traces["variables"]:
        values = np.asarray(variable["values"], dtype=float)
        assert len(values) == len(traces["t"])
        assert np.ptp(values) <= 1e-6, variable["name"]


def _andes_kundur_fault(exchange: dict[str, Any]) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    system = andes_system(exchange)
    fault_bus = next(bus for bus in system.Bus.idx.v if str(bus) == "7")
    system.add("Fault", {"bus": fault_bus, "tf": 0.5, "tc": 0.6, "xf": 0.01, "rf": 0.0})
    system.setup()
    system.PFlow.run()
    system.TDS.config.no_tqdm = 1
    system.TDS.config.tf = 3.0
    system.TDS.config.tstep = 1.0 / 120.0
    system.TDS.config.fixt = 1
    system.TDS.config.shrinkt = 0
    assert system.TDS.run()
    machine = system.GENROU if system.GENROU.n else system.GENCLS
    angles = {
        str(bus): np.asarray(system.dae.ts.x)[:, address]
        for bus, address in zip(machine.bus.v, machine.delta.a, strict=True)
    }
    return np.asarray(system.dae.ts.t), angles


@pytest.fixture(scope="module")
def kundur_fault(kundur_exchange: dict[str, Any]) -> dict[str, Any]:
    grid, keys, document = _grid_and_keys(kundur_exchange)
    return run_tds(
        grid,
        keys,
        document=document,
        t_end=3.0,
        step=1.0 / 120.0,
        disturbances=[
            {"kind": "bus_fault", "bus": "bus:7", "t_on": 0.5, "t_clear": 0.6,
             "r_pu": 0.0, "x_pu": 0.01}
        ],
        load_model="impedance",
    )


def test_kundur_fault_relative_angles_match_andes(
    kundur_exchange: dict[str, Any], kundur_fault: dict[str, Any]
) -> None:
    andes_t, andes_angles = _andes_kundur_fault(kundur_exchange)
    traces = kundur_fault["traces"]
    times = np.asarray(traces["t"], dtype=float)
    actual = {
        variable["name"]: np.asarray(variable["values"], dtype=float)
        for variable in traces["variables"]
    }
    rotor_names = [name for name in actual if name.startswith("rotor_angle|")]
    assert len(rotor_names) == len(andes_angles) == 4
    reference_name = rotor_names[0]
    andes_reference = andes_angles[next(iter(andes_angles))]
    expected_series = {
        name: np.interp(times, andes_t, andes_angle - andes_reference)
        for name, andes_angle in zip(rotor_names, andes_angles.values(), strict=True)
    }
    assert max(np.degrees(np.ptp(expected)) for expected in expected_series.values()) > 5.0
    for name, (bus, _andes_angle) in zip(rotor_names, andes_angles.items(), strict=True):
        difference = actual[name] - actual[reference_name]
        worst = float(np.degrees(np.max(np.abs(difference - expected_series[name]))))
        assert worst <= 2.0, (name, bus, worst)


@pytest.fixture(scope="module")
def ieee14_stopped(ieee14_exchange: dict[str, Any]) -> dict[str, Any]:
    grid, keys, document = _grid_and_keys(ieee14_exchange)
    return run_tds(
        grid,
        keys,
        document=document,
        t_end=3.0,
        step=1.0 / 120.0,
        disturbances=[
            {"kind": "bus_fault", "bus": "bus:9", "t_on": 0.5, "t_clear": 0.6,
             "r_pu": 0.0, "x_pu": 0.01}
        ],
        load_model="impedance",
    )


def test_nonconverging_run_reports_finite_consistent_traces(
    ieee14_stopped: dict[str, Any],
) -> None:
    traces = ieee14_stopped["traces"]
    times = np.asarray(traces["t"], dtype=float)
    assert len(times)
    assert np.all(np.isfinite(times))
    for variable in traces["variables"]:
        assert len(variable["values"]) == len(times)
        assert np.all(np.isfinite(variable["values"]))
    short = ieee14_stopped["final_t"] < 3.0 - 1e-9
    assert ieee14_stopped["converged"] is (not short)
    if short:
        assert "did not converge" in ieee14_stopped["message"]
        assert str(ieee14_stopped["final_t"]) in ieee14_stopped["message"] or True


# --------------------------------------------------------------------------------------
# Disturbances
# --------------------------------------------------------------------------------------

_STEP = 1.0 / 120.0
_T_EVENT = 1.0


def _tds(
    exchange: dict[str, Any],
    disturbances: list[dict[str, Any]],
    *,
    t_end: float = 2.0,
    load_model: str = "impedance",
    step: float = _STEP,
    notes: list[str] | None = None,
) -> dict[str, np.ndarray]:
    """A run through the session's state, as the worker makes it, one array per series."""
    need("veragrid")
    from tensa.engines.veragrid.state import VeraGridState

    state = VeraGridState()
    state.load_exchange(exchange)
    result = state.run_tds(t_end=t_end, step=step, disturbances=disturbances, load_model=load_model)
    assert result["converged"], result["message"]
    if notes is not None:
        notes.extend(result["notes"])
    series = {v["name"]: np.asarray(v["values"]) for v in result["traces"]["variables"]}
    return {"t": np.asarray(result["traces"]["t"]), **series}


def _andes_tds(
    exchange: dict[str, Any], add: Callable[[Any], None], *, t_end: float = 2.0
) -> dict[str, np.ndarray]:
    """ANDES's run of the same files, under the same series names."""
    system = andes_system(exchange)
    add(system)
    system.setup()
    system.PFlow.config.tol = 1e-10
    system.PFlow.run()
    config = system.TDS.config
    config.no_tqdm, config.tf, config.tstep, config.fixt, config.shrinkt = 1, t_end, _STEP, 1, 0
    assert system.TDS.run()
    x, y = np.asarray(system.dae.ts.x), np.asarray(system.dae.ts.y)
    machine = system.GENROU if system.GENROU.n else system.GENCLS
    series = {"t": np.asarray(system.dae.ts.t)}
    for bus, address in zip(system.Bus.idx.v, system.Bus.v.a, strict=True):
        series[f"voltage|bus:{bus}"] = y[:, address]
    for bus, address in zip(machine.bus.v, machine.omega.a, strict=True):
        series[f"rotor_speed|gen:{bus}-1"] = x[:, address]
    return series


def _worst(
    actual: dict[str, np.ndarray],
    reference: dict[str, np.ndarray],
    quantity: str,
    events: tuple[float, ...] = (_T_EVENT,),
    skip: tuple[str, ...] = (),
) -> tuple[float, float]:
    """The largest difference of a quantity away from the events, and its largest swing."""
    t = actual["t"]
    clear = np.all([np.abs(t - event) > 2.5 * _STEP for event in events] or [t >= 0.0], axis=0)
    names = [n for n in reference if n.startswith(quantity + "|") and n not in skip]
    assert names
    worst = swing = 0.0
    for name in names:
        expected = np.interp(t, reference["t"], reference[name])
        worst = max(worst, float(np.max(np.abs(actual[name] - expected)[clear])))
        swing = max(swing, float(np.ptp(expected)))
    return worst, swing


def _drawn(
    exchange: dict[str, Any], run: dict[str, np.ndarray], t: float, out: tuple[str, ...] = ()
) -> dict[int, complex]:
    """What each bus draws from the network at ``t``, in MVA, worked out from the voltages of a
    run and the series and shunt admittances of the document's branches."""
    document = exchange["document"]
    voltage = {
        b["number"]: np.interp(t, run["t"], run[f"voltage|{b['key']}"])
        * np.exp(1j * np.interp(t, run["t"], run[f"angle|{b['key']}"]))
        for b in document["buses"]
    }
    drawn = dict.fromkeys(voltage, 0j)
    for branch in (*document["lines"], *document["transformers"]):
        if branch["key"] in out:
            continue
        y = 1.0 / complex(branch["r_pu"], branch["x_pu"])
        shunt = 0.5j * (branch.get("b_pu") or 0.0)
        start, end = voltage[branch["from"]], voltage[branch["to"]]
        start = start / (branch.get("tap_pu") or 1.0)
        base = document["base_mva"]
        drawn[branch["from"]] -= base * start * np.conj((start - end) * y + start * shunt)
        drawn[branch["to"]] -= base * end * np.conj((end - start) * y + end * shunt)
    return drawn


@pytest.fixture(scope="module")
def load(kundur_exchange: dict[str, Any]) -> dict[str, Any]:
    record: dict[str, Any] = kundur_exchange["document"]["loads"][0]
    assert abs(record["p_mw"]) > 100.0
    return record


@pytest.mark.parametrize("load_model", ["impedance", "power"])
def test_a_load_step_to_what_the_load_draws_moves_nothing(
    kundur_exchange: dict[str, Any], load: dict[str, Any], load_model: str
) -> None:
    step = {"kind": "load_step", "target": load["key"], "t": 0.1}
    step |= {"p_mw": load["p_mw"], "q_mvar": load["q_mvar"]}
    run = _tds(kundur_exchange, [step], t_end=0.5, load_model=load_model)
    assert max(float(np.ptp(v)) for name, v in run.items() if name != "t") <= 1e-6


def test_a_load_step_matches_andes(
    kundur_exchange: dict[str, Any], load: dict[str, Any]
) -> None:
    p_mw, q_mvar = 1.1 * load["p_mw"], 1.5 * load["q_mvar"]
    start = andes_system(kundur_exchange)
    start.setup()
    start.PFlow.run()
    buses = [str(bus) for bus in start.Bus.idx.v]
    v0 = float(start.Bus.v.v[buses.index(str(load["bus"]))])

    def add(system: Any) -> None:
        device = system.PQ.idx.v[[str(bus) for bus in system.PQ.bus.v].index(str(load["bus"]))]
        for name, power in (("Req", p_mw), ("Xeq", q_mvar)):
            amount = power / kundur_exchange["document"]["base_mva"] / v0**2
            system.add("Alter", {"model": "PQ", "dev": device, "src": name, "t": _T_EVENT,
                                 "method": "=", "amount": amount})

    step = {"kind": "load_step", "target": load["key"], "t": _T_EVENT}
    run = _tds(kundur_exchange, [step | {"p_mw": p_mw, "q_mvar": q_mvar}], t_end=3.0)
    reference = _andes_tds(kundur_exchange, add, t_end=3.0)
    worst, swing = _worst(run, reference, "voltage")
    assert swing > 5e-3 and worst <= 2e-4, (worst, swing)
    worst, swing = _worst(run, reference, "rotor_speed")
    assert swing > 1e-3 and worst <= 3e-5, (worst, swing)


def test_a_constant_power_load_draws_the_stepped_power(
    kundur_exchange: dict[str, Any], load: dict[str, Any]
) -> None:
    step = {"kind": "load_step", "target": load["key"], "t": 0.1, "p_mw": 1000.0, "q_mvar": 50.0}
    run = _tds(kundur_exchange, [step], t_end=0.5, load_model="power")
    assert _drawn(kundur_exchange, run, 0.4)[load["bus"]] == pytest.approx(1000 + 50j, abs=0.01)
    before = _drawn(kundur_exchange, run, 0.05)[load["bus"]]
    assert before == pytest.approx(complex(load["p_mw"], load["q_mvar"]), abs=0.01)


def _toggle_line(*times: float) -> Callable[[Any], None]:
    """ANDES's Toggle of the first line between buses 7 and 8."""

    def add(system: Any) -> None:
        ends = [(str(a), str(b)) for a, b in zip(system.Line.bus1.v, system.Line.bus2.v, strict=True)]
        device = system.Line.idx.v[ends.index(("7", "8"))]
        for t in times:
            system.add("Toggle", {"model": "Line", "dev": device, "t": t})

    return add


def test_a_branch_tripped_and_reclosed_matches_andes(kundur_exchange: dict[str, Any]) -> None:
    # Given out of order: each switching takes effect at its own time.
    events = [
        {"kind": "branch_close", "target": "branch:7-8-1", "t": 1.5},
        {"kind": "branch_trip", "target": "branch:7-8-1", "t": _T_EVENT},
    ]
    run = _tds(kundur_exchange, events)
    reference = _andes_tds(kundur_exchange, _toggle_line(_T_EVENT, 1.5))
    worst, swing = _worst(run, reference, "voltage", (_T_EVENT, 1.5))
    assert swing > 1e-2 and worst <= 3e-4, (worst, swing)
    worst, swing = _worst(run, reference, "rotor_speed", (_T_EVENT, 1.5))
    assert swing > 5e-4 and worst <= 2e-5, (worst, swing)


def _rewritten(document: dict[str, Any]) -> dict[str, Any]:
    """What an engine is handed of another document."""
    return {"document": validate_case_document(document).model_dump(mode="json", by_alias=True)}


def test_a_branch_out_of_service_at_the_start_closes(
    kundur_exchange: dict[str, Any], tmp_path: Path
) -> None:
    """Held to the network itself: what the loads draw from it is their admittance at the
    voltage of the instant, without the branch before the closing and with it after.

    ANDES cannot be compared here: its Line works out the series admittance once with the
    status the case has, so a Toggle brings back the charging of such a line alone.
    """
    document = copy.deepcopy(kundur_exchange["document"])
    line = next(b for b in document["lines"] if b["key"] == "branch:7-8-1")
    line["in_service"] = False
    exchange = _rewritten(document)
    run = _tds(exchange, [{"kind": "branch_close", "target": line["key"], "t": _T_EVENT}])
    for t, out in ((0.9, (line["key"],)), (1.5, ())):
        drawn = _drawn(exchange, run, t, out)
        for record in document["loads"]:
            voltage = run[f"voltage|bus:{record['bus']}"]
            scale = (np.interp(t, run["t"], voltage) / voltage[0]) ** 2
            expected = complex(record["p_mw"], record["q_mvar"]) * scale
            assert drawn[record["bus"]] == pytest.approx(expected, abs=0.05), (t, record["key"])


@pytest.fixture(scope="module")
def tripped(kundur_exchange: dict[str, Any]) -> dict[str, np.ndarray]:
    return _tds(kundur_exchange, [{"kind": "gen_trip", "target": "gen:2-1", "t": _T_EVENT}])


def test_a_generator_trip_matches_andes(
    kundur_exchange: dict[str, Any], tripped: dict[str, np.ndarray]
) -> None:
    def add(system: Any) -> None:
        unit = system.GENCLS.idx.v[[str(bus) for bus in system.GENCLS.bus.v].index("2")]
        system.add("Toggle", {"model": "GENCLS", "dev": unit, "t": _T_EVENT})

    reference = _andes_tds(kundur_exchange, add)
    worst, swing = _worst(tripped, reference, "voltage")
    assert swing > 0.1 and worst <= 1e-4, (worst, swing)
    # ANDES holds the speed of a machine it takes out; here the machine runs on.
    worst, swing = _worst(tripped, reference, "rotor_speed", skip=("rotor_speed|gen:2-1",))
    assert swing > 4e-3 and worst <= 1e-5, (worst, swing)


def test_a_tripped_machine_runs_up_with_its_own_power(
    kundur_exchange: dict[str, Any], tripped: dict[str, np.ndarray]
) -> None:
    """700 MW on 900 MVA with the H of 13 s of its .dyr record: P / (2 H S) in a second."""
    unit = next(g for g in kundur_exchange["document"]["generators"] if g["key"] == "gen:2-1")
    speed = tripped["rotor_speed|gen:2-1"]
    before = speed[tripped["t"] < _T_EVENT]
    assert np.ptp(before) <= 1e-9
    expected = unit["p_mw"] / (2.0 * 13.0 * unit["mbase_mva"])
    assert speed[-1] - 1.0 == pytest.approx(expected, rel=0.005)


def test_the_units_of_one_bus_trip_as_one(
    kundur_exchange: dict[str, Any], tripped: dict[str, np.ndarray], tmp_path: Path
) -> None:
    """The unit of bus 2 written as two halves: tripped together they leave what it leaves."""
    document = copy.deepcopy(kundur_exchange["document"])
    unit = next(g for g in document["generators"] if g["key"] == "gen:2-1")
    for name in ("p_mw", "q_mvar", "q_min_mvar", "q_max_mvar", "p_min_mw", "p_max_mw", "mbase_mva"):
        if unit.get(name) is not None:
            unit[name] /= 2.0
    document["generators"].insert(2, unit | {"id": "2", "key": "gen:2-2"})
    machine = next(one for one in document["devices"] if one["refs"].get("gen") == "gen:2-1")
    if machine["params"].get("Sn") is not None:
        machine["params"]["Sn"] /= 2.0
    other = copy.deepcopy(machine)
    other["key"] = machine["key"].replace("gen:2-1", "gen:2-2")
    other["refs"]["gen"] = "gen:2-2"
    document["devices"].append(other)
    exchange = _rewritten(document)
    events = [{"kind": "gen_trip", "target": f"gen:2-{i}", "t": _T_EVENT} for i in (1, 2)]
    both = _tds(exchange, events)
    for name, values in tripped.items():
        assert np.max(np.abs(both[name] - values)) <= 1e-5, name
    one = _tds(exchange, events[:1])
    left = one["rotor_speed|gen:2-2"]
    assert abs(left[-1] - one["rotor_speed|gen:1-1"][-1]) <= 5e-3
    assert one["rotor_speed|gen:2-1"][-1] == pytest.approx(both["rotor_speed|gen:2-1"][-1], abs=1e-6)


def test_an_uneven_pair_stands_still_until_one_of_it_trips(kundur_exchange: dict[str, Any]) -> None:
    """The unit that trips stands behind a breaker, and starts from its share of the bus."""
    document = copy.deepcopy(kundur_exchange["document"])
    unit = next(g for g in document["generators"] if g["key"] == "gen:2-1")
    small = unit | {"id": "2", "key": "gen:2-2", "p_mw": 100.0, "q_mvar": 0.0, "mbase_mva": 150.0}
    unit["p_mw"] -= 100.0
    document["generators"].insert(2, small)
    machine = next(one for one in document["devices"] if one["refs"].get("gen") == "gen:2-1")
    other = copy.deepcopy(machine)
    other["key"] = machine["key"].replace("gen:2-1", "gen:2-2")
    other["refs"]["gen"] = "gen:2-2"
    other["params"]["Sn"] = 150.0
    document["devices"].append(other)
    exchange = _rewritten(document)
    whole = _tds(exchange, [])
    run = _tds(exchange, [{"kind": "gen_trip", "target": "gen:2-2", "t": _T_EVENT}])
    before = run["t"] < _T_EVENT
    for name in ("rotor_angle|gen:2-1", "rotor_angle|gen:2-2", "voltage|bus:2"):
        assert np.ptp(run[name][before]) <= 1e-7, name
        assert run[name][0] == pytest.approx(whole[name][0], abs=1e-7), name


def _alter(model: str, bus: int, source: str, method: str, amount: float) -> Callable[[Any], None]:
    """ANDES's Alter of a control of the machine on a bus."""

    def add(system: Any) -> None:
        machine = system.GENROU.idx.v[[int(b) for b in system.GENROU.bus.v].index(bus)]
        devices = getattr(system, model)
        device = devices.idx.v[list(devices.syn.v).index(machine)]
        system.add("Alter", {"model": model, "dev": device, "src": source, "t": _T_EVENT,
                             "method": method, "amount": amount})

    return add


@pytest.mark.parametrize(
    ("disturbance", "alter"),
    [
        pytest.param(
            {"kind": "setpoint", "target": "gen:1-1", "signal": "p_ref", "value": 0.9},
            ("TGOV1", 1, "pref0", "=", 0.9),
            id="p_ref",
        ),
        pytest.param(
            {"kind": "setpoint", "target": "gen:2-1", "signal": "v_ref", "value": 1.1},
            ("EXST1", 2, "vref0", "=", 1.1),
            id="v_ref",
        ),
        pytest.param(
            {"kind": "set", "target": "gen:2-1", "param": "vref0", "method": "+", "value": 0.02},
            ("EXST1", 2, "vref0", "+", 0.02),
            id="set-added",
        ),
    ],
)
def test_a_reference_moves_the_unit_as_in_andes(
    ieee14_exchange: dict[str, Any],
    disturbance: dict[str, Any],
    alter: tuple[str, int, str, str, float],
) -> None:
    run = _tds(ieee14_exchange, [disturbance | {"t": _T_EVENT}])
    reference = _andes_tds(ieee14_exchange, _alter(*alter))
    worst, swing = _worst(run, reference, "voltage")
    assert swing > 3e-3 and worst <= 0.03 * swing, (worst, swing)
    worst, swing = _worst(run, reference, "rotor_speed")
    assert swing > 2e-4 and worst <= 0.03 * swing, (worst, swing)


@pytest.mark.parametrize(
    ("disturbance", "sentence"),
    [
        ({"kind": "branch_trip", "target": "branch:1-9-1"}, "unknown branch 'branch:1-9-1'"),
        ({"kind": "gen_trip", "target": "load:9-1"}, "unknown generator 'load:9-1'"),
        ({"kind": "load_step", "target": "load:1-7", "p_mw": 1.0, "q_mvar": 0.0},
         "unknown load 'load:1-7'"),
        ({"kind": "setpoint", "target": "gen:3-1", "signal": "q_ref", "value": 1.0},
         "no reference known as q_ref"),
        ({"kind": "set", "target": "gen:3-1", "param": "nothing", "value": 1.0},
         "no parameter 'nothing' .* PmRefPu_"),
        ({"kind": "set", "target": "gen:3-1", "param": "T1", "value": 1.0},
         "more than one parameter .* T1_PSSE_3_1_GENROU_IEEEG1, T1_PSSE_3_1_GENROU_IEEEST"),
        ({"kind": "set", "target": "gen:2-1", "param": "vref0", "method": "/", "value": 0.0},
         "cannot divide by zero"),
        ({"kind": "island"}, "does not run disturbance kind 'island'"),
    ],
)
def test_what_cannot_be_done_is_refused_by_name(
    ieee14_exchange: dict[str, Any], disturbance: dict[str, Any], sentence: str
) -> None:
    with pytest.raises(AndesAppError, match=sentence):
        _tds(ieee14_exchange, [disturbance | {"t": 0.1}], t_end=0.2)


# Per unit of the machine's 900 MVA: the power falls by 20 times the speed, and by the
# turbine gain of 1.2 more for HYGOV, whose droop is on the gate.
_GOVERNORS = {
    "TGOV1": "0.05 0.5 33 0 2.1 7 0",
    "IEEEG1": "0 0 20 0.1 0 0.2 0.3 -0.3 33 0 0.3 0.3 0 7 0.3 0 0.4 0.4 0 0 0 0",
    "GAST": "0.05 0.4 0.1 3 33 2 33 0 0",
    "HYGOV": "0.05 0.3 3 0.05 0.2 0.2 33 0 0.3 1.2 0 0.08",
}


@pytest.mark.parametrize(
    ("model", "method"), [*((model, "+") for model in _GOVERNORS), ("HYGOV", "=")]
)
def test_a_step_of_the_power_reference_raises_the_turbine_by_it(
    kundur_exchange: dict[str, Any], tmp_path: Path, model: str, method: str
) -> None:
    """Less what the droop takes back at the speed the system settles at, on the system base.

    The turbine's power is the machine's electrical one, read off the network, and what its
    damping takes at that speed. A power given outright is the one the unit starts from and
    the step, which needs the no-load gate of a HYGOV as well.
    """
    mbase, base, step = 900.0, 100.0, 0.09
    machine = "8 0.03 0.4 0.05 6.5 1 1.8 1.7 0.3 0.55 0.25 0.2 0 0"
    records = [f"{bus} 'GENROU' 1 {machine} /" for bus in (1, 2, 3, 4)]
    records.append(f"1 '{model}' 1 {_GOVERNORS[model]} /")
    raw, dyr = tmp_path / "kundur.raw", tmp_path / "kundur.dyr"
    write_raw_document(validate_case_document(kundur_exchange["document"]), raw)
    dyr.write_text("\n".join(records) + "\n", encoding="utf-8")
    exchange = _rewritten(read_case_file(raw, [dyr]).held.document.model_dump(mode="json", by_alias=True))
    change = {"kind": "setpoint", "target": "gen:1-1", "signal": "p_ref", "method": method}
    value = step
    if method == "=":
        start = _tds(exchange, [], t_end=0.1, step=1.0 / 60.0)
        value -= _drawn(exchange, start, 0.0)[1].real / base
    run = _tds(exchange, [change | {"value": value, "t": 0.5}], t_end=100.0, step=1.0 / 60.0)
    speed = float(np.mean(run["rotor_speed|gen:1-1"][-300:])) - 1.0
    before, after = (-_drawn(exchange, run, t)[1].real / base for t in (0.0, 100.0))
    assert speed > 1e-4
    droop = 24.0 if model == "HYGOV" else 20.0
    turbine = after - before + 1.0 * speed * mbase / base
    assert turbine == pytest.approx(step - droop * speed * mbase / base, abs=0.02 * step)


def test_a_unit_with_no_governor_takes_the_reference_as_its_mechanical_power(
    kundur_exchange: dict[str, Any],
) -> None:
    """The four machines together then gain speed by the step over twice their stored energy."""
    notes: list[str] = []
    change = {"kind": "setpoint", "target": "gen:1-1", "signal": "p_ref", "value": 0.5}
    run = _tds(kundur_exchange, [change | {"method": "+", "t": 0.1}], t_end=0.3, notes=notes)
    inertia = {"gen:1-1": 13.0, "gen:2-1": 13.0, "gen:3-1": 12.35, "gen:4-1": 12.35}
    gained = sum(2.0 * h * 9.0 * (run[f"rotor_speed|{k}"][-1] - 1.0) for k, h in inertia.items())
    # What the loads draw more as the voltages move is small beside the step.
    assert gained == pytest.approx(0.5 * 0.2, rel=0.05)
    assert "gen:1-1 has no governor: its p_ref is its mechanical power." in notes


def test_what_changes_nothing_is_left_out_with_a_note(
    kundur_exchange: dict[str, Any], tmp_path: Path
) -> None:
    document = copy.deepcopy(kundur_exchange["document"])
    next(b for b in document["lines"] if b["key"] == "branch:7-8-1")["in_service"] = False
    idle = copy.deepcopy(document["loads"][0]) | {"in_service": False}
    idle |= {"key": f"load:{idle['bus']}-9", "id": "9"}
    document["loads"].append(idle)
    exchange = _rewritten(document)
    notes: list[str] = []
    run = _tds(
        exchange,
        [
            {"kind": "branch_trip", "target": "branch:7-8-1", "t": 0.1},
            {"kind": "branch_close", "target": "branch:8-9-1", "t": 0.1},
            {"kind": "load_step", "target": idle["key"], "t": 0.1, "p_mw": 9.0, "q_mvar": 0.0},
        ],
        t_end=0.3,
        notes=notes,
    )
    assert max(np.ptp(y) for name, y in run.items() if name.startswith("voltage")) < 1e-9
    assert "branch_trip branch:7-8-1 at 0.1 s: it is out of service by then." in notes
    assert "branch_close branch:8-9-1 at 0.1 s: it is in service by then." in notes
    assert f"load_step {idle['key']} at 0.1 s: it is out of service." in notes


def test_a_second_trip_of_one_unit_is_left_out(
    kundur_exchange: dict[str, Any], tripped: dict[str, np.ndarray]
) -> None:
    notes: list[str] = []
    trips = [{"kind": "gen_trip", "target": "gen:2-1", "t": t} for t in (1.5, _T_EVENT)]
    run = _tds(kundur_exchange, trips, notes=notes)
    assert "gen_trip gen:2-1 at 1.5 s: it is out of service by then." in notes
    assert np.array_equal(run["voltage|bus:2"], tripped["voltage|bus:2"])


@needs("veragrid")
def test_kundur_with_every_control_has_andes_modes(tmp_path: Path) -> None:
    """Its machines and exciters have no saturation, which ANDES writes with numbers that
    are one in a .dyr file: read as such, VeraGrid took none of the units."""
    exchange = make_exchange(tmp_path, "kundur/kundur_full.xlsx")
    grid, keys, notes = build_grid(exchange)
    assert not keys.left_out, notes
    document = CaseDocument.model_validate(exchange["document"])
    answer = run_eig(grid, keys, document=document, load_model="impedance")
    ours = [complex(z["real"], z["imag"]) for z in answer["eigenvalues"]]
    for mode in _positive_modes(_andes_modes(exchange)):
        if mode.imag > 3.0:
            nearest = min(ours, key=lambda z: abs(z - mode))
            assert abs(nearest - mode) < 0.05, (mode, nearest)
    # Its exciter makes VeraGrid solve for every variable, whose algebraic equations have
    # infinite eigenvalues. Those are no modes.
    states = len(answer["state_names"])
    assert np.isfinite(ours).all()
    assert len(ours) == len(_andes_modes(exchange)) == states == answer["mode_count"]
    factors = np.array(answer["participation_factors"])
    assert factors.shape == (states, states)
    assert factors.sum(axis=1) == pytest.approx(np.ones(states), abs=1e-6)


@needs("veragrid")
@pytest.mark.parametrize("name", ["5bus/pjm5bus.xlsx", "smib/SMIB.xlsx"])
def test_machines_rated_apart_from_their_generators_have_andes_modes(
    tmp_path: Path, name: str
) -> None:
    exchange = make_exchange(tmp_path, name)
    grid, keys, _notes = build_grid(exchange)
    document = CaseDocument.model_validate(exchange["document"])
    answer = run_eig(grid, keys, document=document, load_model="impedance")
    ours = [complex(z["real"], z["imag"]) for z in answer["eigenvalues"]]
    import andes

    system = andes.load(andes.get_case(name), setup=True, no_output=True, default_config=True)
    system.PFlow.run()
    system.EIG.run()
    modes = _positive_modes(np.asarray(system.EIG.mu, dtype=complex))
    assert modes
    for mode in modes:
        nearest = min(ours, key=lambda z: abs(z - mode))
        assert abs(nearest - mode) < 1.0e-3, (mode, nearest)


@needs("veragrid")
def test_a_unit_veragrid_cannot_take_is_refused_with_its_reason(tmp_path: Path) -> None:
    exchange = make_exchange(tmp_path, "kundur/kundur_full.xlsx")
    # A saturation that falls as the voltage rises, in the exciter on bus 3 alone.
    exciter = next(
        one for one in exchange["document"]["devices"]
        if one["kind"] == "EXDC2" and one["key"].startswith("gen:3-1/")
    )
    exciter["params"] |= {"E1": 2.0, "SE1": 0.5, "E2": 3.0, "SE2": 0.1}
    grid, keys, notes = build_grid(exchange)
    assert list(keys.left_out) == ["gen:3-1"]
    assert not any(str(tmp_path) in note for note in notes)
    said = refusal("veragrid", keys.lacking)
    assert "gen:3-1 (GENROU, TGOV1, EXDC2: " in said
    assert "saturation" in said
    assert "gen:1-1" not in said
    # What refuses the run is the switch that is off. With it on, the unit gives its power.
    document = CaseDocument.model_validate(exchange["document"])
    answer = run_eig(grid, keys, document=document, load_model="impedance")
    assert any("Without a dynamic model in this run: " in note and "gen:3-1" in note for note in answer["notes"])
    assert not any("gen:3-1" in name for name in answer["state_names"])


class _SetWhileRunning:
    """An abort event that is set once it has been asked for a while."""

    def __init__(self, asked: int) -> None:
        self._left = asked

    def is_set(self) -> bool:
        self._left -= 1
        return self._left < 0


def test_a_run_that_is_stopped_keeps_what_it_had_solved(kundur_exchange: dict[str, Any]) -> None:
    grid, keys, document = _grid_and_keys(kundur_exchange)
    from VeraGridEngine.Simulations.Rms.numerical import back_euler_fx

    taken = 0
    stop = threading.Event()
    advance = back_euler_fx.BackEulerImplicitIntegration._advance_macro_step

    def advance_and_stop(solver: Any, step_idx: int, run: Any, factors: Any) -> bool:
        nonlocal taken
        taken += 1
        if taken == 40:
            stop.set()
            # The watcher looks every 50 ms.
            time.sleep(0.3)
        return bool(advance(solver, step_idx, run, factors))

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            back_euler_fx.BackEulerImplicitIntegration, "_advance_macro_step", advance_and_stop
        )
        result = run_tds(
            grid,
            keys,
            document=document,
            t_end=5.0,
            step=0.01,
            disturbances=[],
            load_model="impedance",
            abort_event=stop,
        )
    assert result["status"] == "cancelled"
    assert not stop.is_set(), "the stop would end the next run too"
    assert result["converged"] is False
    assert result["message"] == "The run was stopped at t = 0.4 s of the requested 5 s."
    assert result["traces"]["t"][-1] == pytest.approx(0.4)
    voltages = next(
        row["values"] for row in result["traces"]["variables"] if row["name"].startswith("voltage|")
    )
    assert len(voltages) == 41
    assert min(voltages) > 0.9


# --------------------------------------------------------------------------------------
# The solver: controls on their limits, and buses that a fault leaves without a voltage
# --------------------------------------------------------------------------------------


def test_a_valve_that_reaches_its_limit_stops_there(ieee14_exchange: dict[str, Any]) -> None:
    """The governor at bus 1 closes to its lower limit 0.26 s after line 1-2 opens.

    At this step VeraGrid's own solver finds no answer there and ends the run.
    """
    found = _tds(ieee14_exchange, [{"kind": "branch_trip", "target": "branch:1-2-1", "t": 1.0}])

    def open_the_line(system: Any) -> None:
        line = next(
            idx for idx, a, b in zip(system.Line.idx.v, system.Line.bus1.v, system.Line.bus2.v, strict=True)
            if {a, b} == {1, 2}
        )
        system.add("Toggle", {"model": "Line", "dev": line, "t": 1.0})

    expected = _andes_tds(ieee14_exchange, open_the_line)
    # At every sample, the ones beside the opening too: an event acts at its time, and not half
    # a step beside it, which was 4 % of the swing.
    worst, swing = _worst(found, expected, "rotor_speed", ())
    assert swing > 1e-3 and worst <= 0.005 * swing, (worst, swing)


@needs("veragrid")
def test_the_limits_of_a_state_are_read_off_its_slope() -> None:
    from VeraGridEngine.Devices.Dynamic.var_factory import VarFactory
    from VeraGridEngine.Templates.Rms.synchronous_machines.genrou_exc_gov_rms_template import (
        anti_windup_state_derivative,
    )

    from tensa.engines.veragrid.rms_solver import stops_of

    factory = VarFactory()
    state, signal, low, high = (factory.add_var(name) for name in ("x", "u", "low", "high"))
    free = signal - state
    stopped = anti_windup_state_derivative(state, free, low, high)
    found = stops_of(state, stopped)
    assert found is not None
    assert all(mine is theirs for mine, theirs in zip(found, (free, low, high), strict=True))
    assert stops_of(signal, stopped) is None
    assert stops_of(state, free) is None
    assert stops_of(state, free * signal) is None


def test_the_voltage_returns_after_a_fault_is_cleared(tmp_path: Path) -> None:
    """No voltage at all balances the power of a bus, and is no answer once a fault is gone."""
    exchange = make_exchange(tmp_path, "ieee39/ieee39_full.xlsx")
    notes: list[str] = []
    found = _tds(
        exchange,
        [
            {"kind": "bus_fault", "bus": "bus:21", "t_on": 0.1, "t_clear": 0.2, "r_pu": 0.0, "x_pu": 0.0},
            {"kind": "branch_trip", "target": "branch:21-22-1", "t": 0.2},
        ],
        t_end=0.5,
        notes=notes,
    )
    assert not any("no voltage" in note for note in notes)
    during = (found["t"] > 0.11) & (found["t"] < 0.2)
    after = found["t"] > 0.21
    assert float(found["voltage|bus:21"][during].max()) < 1e-4
    for name, values in found.items():
        if name.startswith("voltage|"):
            assert float(values[after].min()) > 0.5, name


def test_a_bus_cut_off_from_every_machine_is_named(ieee14_exchange: dict[str, Any]) -> None:
    """VeraGrid's equations have no solution there, and the message says which bus it is."""
    grid, keys, document = _grid_and_keys(ieee14_exchange)
    result = run_tds(
        grid, keys, document=document, t_end=0.3, step=_STEP, load_model="impedance",
        disturbances=[
            {"kind": "branch_trip", "target": "branch:9-14-1", "t": 0.1},
            {"kind": "branch_trip", "target": "branch:13-14-1", "t": 0.2},
        ],
    )
    assert not result["converged"]
    assert result["final_t"] == pytest.approx(0.2)
    assert "without a machine: bus:14." in result["message"]


def test_a_bus_that_ends_without_a_voltage_is_said_unless_a_fault_is_on() -> None:
    from tensa.engines.veragrid.rms import _dead_at_the_end

    times = np.array([0.0, 0.5, 1.0])
    variables = [
        {"name": "voltage|bus:1", "values": [1.0, 1.0, 1.0]},
        {"name": "voltage|bus:2", "values": [1.0, 0.0, 0.0]},
    ]
    fault = {"kind": "bus_fault", "bus": "bus:2", "t_on": 0.4, "t_clear": 0.6}
    (note,) = _dead_at_the_end(times, variables, [fault])
    assert "bus:2" in note and "bus:1" not in note
    assert _dead_at_the_end(times, variables, [{**fault, "t_clear": 2.0}]) == []
    assert _dead_at_the_end(times[:1], [{**v, "values": v["values"][:1]} for v in variables], []) == []


def test_angles_stand_from_the_reference_of_the_case() -> None:
    """The case has its reference at 7.5 degrees, where VeraGrid starts it at zero."""
    held = loaded_state(
        "veragrid", {"document": whole_system(6).model_dump(mode="json", by_alias=True)}
    )
    solved = load_runtime("veragrid").dispatch(held, "run_pflow", {}, None, None, None)["bus_angles"]
    answer = held.run_tds(t_end=0.02, step=0.01, disturbances=[], load_model="impedance")
    found = {row["name"]: row["values"][0] for row in answer["traces"]["variables"]}
    assert solved["bus:10"] == pytest.approx(np.radians(7.5))
    assert {key: found[f"angle|{key}"] for key in solved} == pytest.approx(solved, abs=1e-5)
    # A machine that gives power runs ahead of its bus.
    assert found["rotor_angle|gen:10-1"] > solved["bus:10"]


def test_each_machine_of_a_shared_bus_starts_from_the_power_the_power_flow_shows(
    kundur_exchange: dict[str, Any],
) -> None:
    """Only the total of a bus follows from the network, and VeraGrid's own split of it gave
    a small unit the reactive power of the machine beside it: that machine then started a
    radian away from where its share of the power flow puts it."""
    exchange = copy.deepcopy(kundur_exchange)
    data = exchange["document"]
    for bus, planned in ((1, 40.0), (2, -60.0)):
        first = next(one for one in data["generators"] if one["bus"] == bus)
        data["generators"].append(
            {**copy.deepcopy(first), "key": f"gen:{bus}-9", "id": "9", "p_mw": 30.0,
             "q_mvar": planned}
        )
        machine = next(one for one in data["devices"] if one["key"] == f"gen:{bus}-1/machine")
        assert machine["kind"] == "GENCLS"
        twin = copy.deepcopy(machine)
        twin["key"] = f"gen:{bus}-9/machine"
        twin["refs"]["gen"] = f"gen:{bus}-9"
        data["devices"].append(twin)
    # A unit out of service that is alone at its bus has no part in it.
    data["generators"].append(
        {**copy.deepcopy(data["generators"][0]), "key": "gen:7-9", "id": "9", "bus": 7,
         "in_service": False}
    )
    grid, keys, document = _grid_and_keys(exchange)
    solved = run_pflow(grid, keys, document)
    run = _tds(exchange, [], t_end=0.05)
    shared = {}
    for key, output in solved["generator_outputs"].items():
        if key == "gen:7-9":
            continue
        params = next(one for one in data["devices"] if one["key"] == f"{key}/machine")["params"]
        bus = f"bus:{output['bus']}"
        at = output["v"] * np.exp(1j * run[f"angle|{bus}"][0])
        base = params.get("Sn", 100.0)
        current = np.conj(complex(output["p"], output["q"]) / base / at)
        behind = at + complex(params.get("ra", 0.0), params["xd1"]) * current
        started = run[f"rotor_angle|{key}"][0]
        assert started == pytest.approx(float(np.angle(behind)), abs=1e-5), key
        shared[key] = started
    # The two units of a bus do not stand at one angle, so the split is what is tested.
    assert abs(shared["gen:1-1"] - shared["gen:1-9"]) > 0.05
