"""The VeraGrid grid of a case document: what it solves, what it holds and what it says.

The equations are held to the admittance matrix and the balance of each bus as
``tests/_networks.py`` writes them from the document alone.
"""

from __future__ import annotations

import cmath
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest

pytest.importorskip("VeraGridEngine")

from tensa.core.errors import AndesAppError, ElementValidationError
from tensa.engines.case_doc import CaseDocument, validate_case_document
from tensa.engines.file_numbers import numbered_for_files
from tensa.engines.starting import starting_voltages
from tensa.engines.veragrid.grid import build_grid
from tensa.engines.veragrid.keymap import KeyMap
from tensa.engines.veragrid.read import document_from_grid, read_veragrid_file
from tensa.engines.veragrid.runtime import veragrid_runtime
from tensa.engines.veragrid.static import run_dcpf, run_opf, run_pflow
from tests._networks import admittance, mismatch, network


def _exchange(document: CaseDocument) -> dict[str, Any]:
    """An exchange with the document alone, which is all a grid needs."""
    return {"document": document.model_dump(mode="json", by_alias=True)}


def _build(document: CaseDocument, **how: bool) -> tuple[Any, KeyMap, list[str]]:
    return build_grid(_exchange(document), **how)


def _case(**lists: Any) -> CaseDocument:
    """Two buses at 110 kV and a line, on 50 MVA, with what a test changes."""
    case: dict[str, Any] = {
        "name": "small", "base_mva": 50.0, "freq_hz": 50.0,
        "buses": [_bus(1, "ref"), _bus(2, "pq")],
        "lines": [_line(1, 2)],
        "generators": [_unit(1, "1", v_set_pu=1.02)],
        "loads": [{"key": "load:2-1", "bus": 2, "id": "1", "p_mw": 10.0, "q_mvar": 3.0}],
    }
    return validate_case_document({**case, **lists})


def _bus(number: int, kind: str, **more: Any) -> dict[str, Any]:
    return {"key": f"bus:{number}", "number": number, "vn_kv": 110.0, "type": kind, **more}


def _line(first: int, second: int, ckt: str = "1", **more: Any) -> dict[str, Any]:
    return {
        "key": f"branch:{first}-{second}-{ckt}", "from": first, "to": second, "ckt": ckt,
        "x_pu": 0.1, **more,
    }


def _unit(bus: int, ident: str, **more: Any) -> dict[str, Any]:
    return {"key": f"gen:{bus}-{ident}", "bus": bus, "id": ident, "p_mw": 0.0, **more}


def _holding(keys: KeyMap) -> set[str]:
    return {key for key, unit in keys.generators.items() if unit.is_controlled}


def _about(notes: list[str], words: str) -> str:
    """The one note that has ``words``."""
    found = [note for note in notes if words in note]
    assert len(found) == 1, notes
    return found[0]


def _compiled(grid: Any) -> Any:
    from VeraGridEngine.Compilers.circuit_to_data import compile_numerical_circuit_at

    return compile_numerical_circuit_at(grid).get_admittance_matrices().Ybus.toarray()


# The network


@pytest.mark.parametrize("seed", range(1, 13))
@pytest.mark.parametrize("for_file", [False, True])
def test_the_admittances_are_those_of_the_document(seed: int, for_file: bool) -> None:
    document = network(seed)
    # VeraGrid takes a branch that is open or ends at a bus that is off out of the equations
    # only as it solves them, which the balance below holds it to.
    off = {bus.number for bus in document.buses if not bus.in_service}
    document = document.model_copy(update={
        group: [
            branch for branch in getattr(document, group)
            if branch.in_service and not {branch.from_bus, branch.to_bus} & off
        ]
        for group in ("lines", "transformers")
    })
    grid, _keys, _notes = _build(document, for_file=for_file)
    expected = admittance(document)
    live = [i for i, bus in enumerate(document.buses) if bus.in_service]
    found = _compiled(grid)
    # What VeraGrid writes for nothing, 1e-20, is all that may differ.
    assert np.max(np.abs((found - expected)[np.ix_(live, live)])) < 1e-9 * np.max(np.abs(expected))


@pytest.mark.parametrize("seed", range(1, 9))
def test_a_power_flow_balances_the_document(seed: int) -> None:
    document = network(seed)
    grid, keys, _notes = _build(document)
    answer = run_pflow(grid, keys, document, tolerance=1e-11)
    assert answer["converged"]
    holding = {unit.key for unit in document.generators if unit.v_set_pu is not None}
    assert _holding(keys) == holding
    assert mismatch(document, answer, holding) < 1e-6
    for unit in document.generators:
        if unit.key in holding:
            assert answer["bus_voltages"][f"bus:{unit.bus}"] == pytest.approx(unit.v_set_pu, abs=1e-9)
        else:
            # What it is set to, also beside a unit that holds the bus.
            assert answer["generator_outputs"][unit.key]["q"] == pytest.approx(unit.q_mvar, abs=1e-6)


def test_a_dc_power_flow_has_the_ratio_of_a_transformer_with_windings_of_its_own() -> None:
    """VeraGrid's DC equations read the tap module alone, never a rated voltage."""
    transformer = {
        **_line(1, 2, "T"), "x_pu": 0.08, "rate_mva": 25.0, "tap": 1.02, "vn_from_kv": 115.0,
        "vn_to_kv": 20.0,
    }
    document = _case(
        buses=[_bus(1, "ref"), _bus(2, "pq", vn_kv=22.0)], lines=[], transformers=[transformer]
    )
    grid, keys, _notes = _build(document)
    answer = run_dcpf(grid, keys, document)
    vf, vt = 115.0 / 110.0, 20.0 / 22.0
    x = 0.08 * (50.0 / 25.0) * vf**2
    expected = -(10.0 / 50.0) * x * 1.02 * vf / vt
    assert answer["bus_angles"]["bus:2"] == pytest.approx(expected, rel=1e-9)


def test_what_a_branch_has_to_ground_is_kept_end_by_end() -> None:
    document = _case(
        lines=[
            _line(1, 2, b_pu=0.04, more={"g": 0.01, "g1": 0.002, "g2": 0.005, "b1": 0.03, "b2": -0.01}),
            _line(1, 2, "2", b_pu=0.04, more={"g1": 0.002, "g2": 0.002}),
        ],
        transformers=[{
            **_line(1, 2, "T"), "rate_mva": 20.0, "tap": 1.05, "vn_from_kv": 112.0, "vn_to_kv": 109.0,
            "more": {"g1": 0.004, "g2": 0.001, "b1": 0.03, "b2": 0.02},
        }],
    )
    grid, keys, notes = _build(document)
    assert np.allclose(_compiled(grid), admittance(document), atol=1e-12)
    # Alike at both ends it is the branch's own and goes with it.
    alike = keys.branches["branch:1-2-2"]
    held = alike.G, alike.B
    assert held == pytest.approx((0.004, 0.04))
    said = _about(notes, "more to ground at one end")
    assert "branch:1-2-1, branch:1-2-T" in said and "branch:1-2-2" not in said
    # The unit at the first bus gives what the end there takes as well.
    answer = run_pflow(grid, keys, document, tolerance=1e-11)
    voltage = np.array([
        cmath.rect(answer["bus_voltages"][bus], answer["bus_angles"][bus]) for bus in ("bus:1", "bus:2")
    ])
    given = 50.0 * voltage[0] * np.conj(admittance(document) @ voltage)[0]
    found = answer["generator_outputs"]["gen:1-1"]
    assert (found["p"], found["q"]) == pytest.approx((given.real, given.imag), abs=1e-6)


def test_a_line_between_two_voltages_has_the_ratio_of_one_the_case_gives_it() -> None:
    document = _case(buses=[_bus(1, "ref"), _bus(2, "pq", vn_kv=100.0)])
    grid, keys, _notes = _build(document)
    assert np.allclose(_compiled(grid), admittance(document), atol=1e-12)
    assert list(keys.branches) == ["branch:1-2-1"]


def test_a_transformer_at_a_bus_without_a_base_voltage_has_its_own() -> None:
    transformer = {**_line(1, 2, "T"), "vn_from_kv": 110.0, "vn_to_kv": 110.0, "tap": 0.978}
    document = _case(
        buses=[_bus(1, "ref", vn_kv=None), _bus(2, "pq", vn_kv=None)], lines=[],
        transformers=[transformer],
    )
    for for_file in (False, True):
        grid, _keys, notes = _build(document, for_file=for_file)
        assert np.allclose(_compiled(grid), admittance(document), atol=1e-12)
        assert "bus:1, bus:2" in _about(notes, "no base voltage")


def test_a_branch_without_a_reactance_is_refused() -> None:
    with pytest.raises(AndesAppError, match="branch:1-2-1 has no reactance"):
        _build(_case(lines=[_line(1, 2, x_pu=None)]))


# Names


def test_ids_and_names_are_whole() -> None:
    name = "A substation with a long name"
    document = _case(
        buses=[_bus(1, "ref", name=name), _bus(2, "pq")],
        lines=[_line(1, 2, "NORTH"), _line(1, 2, "NORTHWEST")],
        generators=[_unit(1, "WIND1", v_set_pu=1.0), _unit(1, "WIND2", v_set_pu=1.0)],
    )
    _grid, keys, _notes = _build(document)
    assert keys.buses["bus:1"].name == name
    assert [branch.code for branch in keys.branches.values()] == ["1_2_NORTH", "1_2_NORTHWEST"]
    assert [unit.code for unit in keys.generators.values()] == ["1_WIND1", "1_WIND2"]


# Units


def test_a_unit_holds_a_voltage_where_the_case_says_so() -> None:
    document = _case(
        buses=[_bus(1, "ref"), _bus(2, "pv"), _bus(3, "pq"), _bus(4, "pv")],
        lines=[_line(1, 2), _line(2, 3), _line(3, 4)],
        generators=[
            _unit(1, "1", v_set_pu=1.02), _unit(2, "1", v_set_pu=1.01), _unit(2, "2", q_mvar=4.0),
            _unit(3, "1", v_set_pu=1.05, q_mvar=2.0), _unit(4, "1"),
        ],
    )
    _grid, keys, notes = _build(document)
    assert _holding(keys) == {"gen:1-1", "gen:2-1", "gen:4-1"}
    assert keys.generators["gen:4-1"].Vset == 1.0
    assert "gen:4-1" in _about(notes, "no voltage set point is given, and 1 pu is taken")
    assert "gen:3-1" in _about(notes, "gives its stated reactive power")


def test_the_reference_has_the_angle_its_unit_holds() -> None:
    buses = [_bus(1, "ref", angle_deg=5.0), _bus(2, "pq")]
    document = _case(buses=buses, generators=[_unit(1, "1", v_set_pu=1.0, angle_set_deg=-12.0)])
    grid, keys, _notes = _build(document)
    answer = run_pflow(grid, keys, document)
    assert answer["bus_angles"]["bus:1"] == pytest.approx(math.radians(-12.0))
    document = _case(buses=buses)
    grid, keys, _notes = _build(document)
    assert run_pflow(grid, keys, document)["bus_angles"]["bus:1"] == pytest.approx(math.radians(5.0))


def test_a_limit_of_zero_is_not_a_missing_one() -> None:
    document = _case(generators=[
        _unit(1, "1", v_set_pu=1.0, q_min_mvar=0.0, q_max_mvar=0.0, op={"p_min_mw": -5.0, "p_max_mw": 0.0}),
        _unit(1, "2", v_set_pu=1.0),
        _unit(1, "3", v_set_pu=1.0, p_mw=-8.0),
    ])
    _grid, keys, _notes = _build(document)
    stated, open_, pumping = keys.generators.values()
    assert (stated.Qmin, stated.Qmax, stated.Pmin, stated.Pmax) == (0.0, 0.0, -5.0, 0.0)
    assert (open_.Qmin, open_.Qmax, open_.Pmin, open_.Pmax) == (-9999.0, 9999.0, 0.0, 9999.0)
    assert pumping.Pmin == -8.0


def test_the_machine_impedance_is_put_on_the_system_base() -> None:
    document = _case(generators=[
        _unit(1, "1", v_set_pu=1.0, mbase_mva=200.0, r_source_pu=0.01, x_source_pu=0.3,
              x_subtransient_pu=0.2),
    ])
    _grid, keys, _notes = _build(document)
    unit = keys.generators["gen:1-1"]
    assert (unit.R1, unit.X1, unit.Snom) == pytest.approx((0.0025, 0.05, 200.0))


def _priced(*costs: dict[str, Any] | None, **more: Any) -> CaseDocument:
    units = [
        _unit(1, str(i), v_set_pu=1.0, op={"p_min_mw": 0.0, "p_max_mw": 60.0, "cost": cost, **more})
        for i, cost in enumerate(costs, start=1)
    ]
    return _case(generators=units)


def test_costs_ramps_and_times_are_carried() -> None:
    cost = {
        "kind": "polynomial", "coefficients": [0.0, 0.02, 20.0, 7.0], "startup_usd": 100.0,
        "shutdown_usd": 40.0,
    }
    times = {"ramp_up_mw_per_min": 2.0, "ramp_down_mw_per_min": 3.0, "min_up_h": 4.0, "min_down_h": 6.0}
    _grid, keys, _notes = _build(_priced(cost, **times))
    unit = keys.generators["gen:1-1"]
    assert (unit.Cost2, unit.Cost, unit.Cost0) == (0.02, 20.0, 7.0)
    assert (unit.startup_cost, unit.shutdown_cost) == (100.0, 40.0)
    # VeraGrid has a ramp in MW per hour.
    assert (unit.ramp_up, unit.ramp_down) == (120.0, 180.0)
    assert (unit.min_time_up, unit.min_time_down) == (4.0, 6.0)


def test_an_optimal_power_flow_dispatches_by_the_costs_of_the_case() -> None:
    document = _priced(
        {"kind": "polynomial", "coefficients": [30.0, 0.0]},
        {"kind": "polynomial", "coefficients": [12.0, 5.0]},
    )
    grid, keys, _notes = _build(document, for_opf=True)
    answer = run_opf(grid, keys, document, network_model="dc")
    dispatch = {row["key"]: row["p_mw"] for row in answer["generators"]}
    assert dispatch == pytest.approx({"gen:1-1": 0.0, "gen:1-2": 10.0}, abs=1e-6)
    assert answer["objective_usd_h"] == pytest.approx(125.0)


def test_a_cost_veragrid_cannot_hold_and_a_missing_one_are_told() -> None:
    curve = {"kind": "piecewise", "points": [[0.0, 0.0], [30.0, 300.0], [60.0, 900.0]]}
    document = _priced(curve)
    grid, keys, notes = _build(document, for_opf=True)
    assert "gen:1-1" in _about(notes, "polynomial of degree 2 or less")
    with pytest.raises(AndesAppError, match="gen:1-1 has a cost that is not a polynomial"):
        run_opf(grid, keys, document, network_model="dc")
    document = _priced({"kind": "polynomial", "coefficients": [30.0, 0.0]}, None)
    grid, keys, _notes = _build(document, for_opf=True)
    with pytest.raises(ElementValidationError, match="gen:1-2 is in service but has no cost"):
        run_opf(grid, keys, document, network_model="dc")


# Limits of branches, loads and shunts


def test_the_ratings_and_the_angle_limits_of_branches() -> None:
    angles = {"angle_min_deg": -20.0, "angle_max_deg": 30.0}
    document = _case(
        lines=[
            _line(1, 2, rate_a_mva=50.0, rate_b_mva=60.0, rate_c_mva=75.0, **angles),
            _line(1, 2, "2", rate_b_mva=60.0),
        ],
        transformers=[{**_line(1, 2, "T"), **angles}],
    )
    _grid, keys, notes = _build(document)
    rated, unrated, _transformer = keys.branches.values()
    assert (rated.rate, rated.contingency_factor, rated.protection_rating_factor) == (50.0, 1.2, 1.5)
    assert (rated.angle_min, rated.angle_max) == pytest.approx((math.radians(-20), math.radians(30)))
    assert (rated.monitor_loading, unrated.monitor_loading) == (True, False)
    assert "branch:1-2-2" in _about(notes, "emergency rating")
    assert "branch:1-2-T" in _about(notes, "no limit of the angle")


def test_a_load_keeps_what_varies_with_the_voltage() -> None:
    load = {
        "key": "load:2-1", "bus": 2, "id": "1", "p_mw": 10.0, "q_mvar": 4.0,
        "zip": {"p": [0.2, 0.3, 0.5], "q": [0.5, 0.25, 0.25]},
    }
    _grid, keys, notes = _build(_case(loads=[load]))
    held = keys.loads["load:2-1"]
    assert (held.P, held.Ir, held.G) == pytest.approx((5.0, 3.0, 2.0))
    assert (held.Q, held.Ii, held.B) == pytest.approx((1.0, -1.0, -2.0))
    _grid, keys, notes = _build(_case(loads=[load]), for_opf=True)
    held = keys.loads["load:2-1"]
    assert (held.P, held.Q, held.Ir, held.G) == pytest.approx((10.0, 4.0, 0.0, 0.0))
    assert _about(notes, "Loads that depend on the voltage: 1.")


def test_a_missing_frequency_is_told() -> None:
    grid, _keys, notes = _build(_case(freq_hz=None))
    assert grid.fBase == 60.0
    assert _about(notes, "no frequency")
    # An optimal power flow reads none.
    assert _build(_case(freq_hz=None), for_opf=True)[2] == []


# Dynamic models


def test_the_dynamic_models_go_to_the_units_they_name() -> None:
    """Two units on one bus, one with models."""
    document = _case(generators=[
        _unit(1, "1", v_set_pu=1.02, mbase_mva=50.0, x_source_pu=0.3),
        _unit(1, "2", v_set_pu=1.02, mbase_mva=50.0, x_source_pu=0.3),
    ], devices=[{
        "key": "gen:1-2/machine", "kind": "GENCLS", "refs": {"bus": "bus:1", "gen": "gen:1-2"},
        "params": {"M": 8.0, "D": 0.0, "xd1": 0.3, "Sn": 50.0, "Vn": 110.0},
    }])
    exchange = _exchange(document)
    _grid, keys, notes = build_grid(exchange)
    assert notes == []
    first, second = keys.generators.values()
    assert first.rms_model.empty()
    assert not second.rms_model.empty()
    # An optimal power flow reads none.
    _grid, keys, _notes = build_grid(exchange, for_opf=True)
    assert all(unit.rms_model.empty() for unit in keys.generators.values())


# The file


def _values(document: CaseDocument) -> dict[tuple[str, str], Any]:
    """Every value of the records, by the key of the element and the name of the field."""
    found: dict[tuple[str, str], Any] = {}

    def put(key: str, path: str, value: Any) -> None:
        if isinstance(value, dict):
            for name, item in value.items():
                put(key, f"{path}.{name}" if path else name, item)
        elif value is not None:
            found[key, path] = value

    data = document.model_dump(mode="json", by_alias=True)
    for group in ("buses", "lines", "transformers", "generators", "loads", "shunts"):
        for record in data[group]:
            put(record["key"], "", record)
    return found


#: What a file says of a value the case leaves out, because VeraGrid has a number there whatever
#: happens: the field, and what the reader then finds.
_FILLED: dict[str, Any] = {
    "shift_deg": 0.0, "tap": 1.0, "q_mvar": 0.0, "g_mw": 0.0, "v_pu": 1.0, "angle_deg": 0.0,
    "r_source_pu": 0.0, "op.p_min_mw": 0.0, "op.cost.startup_usd": 0.0, "op.cost.shutdown_usd": 0.0,
}


@pytest.mark.parametrize("costs", [False, True])
@pytest.mark.parametrize("seed", [1, 2, 3, 5, 8, 13])
def test_a_file_gives_the_document_back(tmp_path: Path, seed: int, costs: bool) -> None:
    import VeraGridEngine as vg

    document = network(seed, costs=costs)
    grid, _keys, _notes = _build(document, for_file=True)
    path = tmp_path / "case.veragrid"
    vg.save_file(grid, str(path))
    back = read_veragrid_file(path)
    assert (back.base_mva, back.freq_hz) == (document.base_mva, document.freq_hz)
    before, after = _values(document), _values(back)
    free = {
        unit.key for unit in document.generators if unit.v_set_pu is None
    }
    for (key, name), value in before.items():
        assert (key, name) in after, (key, name, value)
        if isinstance(value, str):
            assert after[key, name] == value, (key, name)
        else:
            assert after[key, name] == pytest.approx(value, rel=1e-9, abs=1e-12), (key, name)
    volts = {bus.number: bus.vn_kv for bus in document.buses}
    ends = {item.key: (item.from_bus, item.to_bus) for item in document.transformers}
    starts = {f"bus:{number}": start for number, start in starting_voltages(document).items()}
    for (key, name), value in after.items():
        if (key, name) in before:
            continue
        if name in ("v_pu", "angle_deg"):
            # A file has a voltage for every bus: the one a power flow starts at.
            assert value == pytest.approx(starts[key][name == "angle_deg"], abs=1e-9), (key, name)
        elif name in _FILLED:
            assert value == pytest.approx(_FILLED[name], abs=1e-12), (key, name)
        elif name in ("vn_from_kv", "vn_to_kv"):
            assert value == pytest.approx(volts[ends[key][name == "vn_to_kv"]]), (key, name)
        elif name == "rate_mva":
            assert value == pytest.approx(document.base_mva), (key, name)
        elif name in ("q_min_mvar", "q_max_mvar") and key in free:
            # The reader has a fixed reactive output as both limits.
            assert value == pytest.approx(before[key, "q_mvar"]), (key, name)
        else:
            # VeraGrid has one reactance for a machine, which is read as both.
            assert name == "x_source_pu" and value == pytest.approx(before[key, "x_subtransient_pu"]), (
                key, name, value,
            )


def test_a_file_solves_as_the_case_does() -> None:
    import VeraGridEngine as vg

    for seed in (1, 4, 6):
        document = network(seed)
        study, _keys, _notes = _build(document)
        file, _keys, _notes = _build(document, for_file=True)
        options = vg.PowerFlowOptions(tolerance=1e-11)
        one, other = (vg.power_flow(grid, options).voltage for grid in (study, file))
        assert np.max(np.abs(np.abs(one) - np.abs(other))) < 1e-9


def test_the_file_says_what_it_fills_in_or_leaves_out() -> None:
    document = _case(
        buses=[_bus(1, "ref", owner=3), _bus(2, "pq", v_min_pu=0.9, v_max_pu=1.1)],
        generators=[_unit(1, "1", v_set_pu=1.0, angle_set_deg=2.0, op={"initial_p_mw": 5.0})],
    )
    _grid, _keys, notes = _build(document, for_file=True)
    for words, key in (
        ("9999 MW or MVAr", "gen:1-1"), ("lack a voltage limit", "bus:1"),
        ("least power", "gen:1-1"), ("no cost in the case", "gen:1-1"), ("an owner", "bus:1"),
        ("the angle a unit holds", "gen:1-1"), ("a unit commitment starts from", "gen:1-1"),
    ):
        assert key in _about(notes, words), words
    assert "bus:2" not in _about(notes, "lack a voltage limit")
    # None of it matters to a study, which reads the document.
    _grid, _keys, notes = _build(document)
    assert notes == []


def test_a_battery_and_a_switched_shunt_are_devices_of_their_own_in_a_file() -> None:
    from VeraGridEngine import Devices as dev

    document = _case(
        generators=[_unit(1, "1", v_set_pu=1.0), _unit(2, "B", p_mw=2.0)],
        shunts=[{"key": "shuntsw:1", "bus": 2, "id": "1", "g_mw": 0.0, "b_mvar": 5.0}],
        devices=[
            {
                "key": "esd1:1", "kind": "ESD1", "refs": {"bus": "bus:2", "gen": "gen:2-B"},
                "params": {"En": 40.0, "SOCinit": 0.6, "SOCmin": 0.1, "SOCmax": 0.9, "EtaC": 0.95, "EtaD": 0.9},
            },
            {
                "key": "shuntsw:1", "kind": "ShuntSw", "refs": {"bus": "bus:2"},
                # On 20 MVA of its own and at the voltage of the bus.
                "params": {
                    "Sn": 20.0, "Vn": 110.0, "bs": [0.1, 0.2], "gs": [0.0, 0.0], "ns": [2, 1],
                    "vref": 1.03,
                },
            },
        ],
    )
    grid, keys, notes = _build(document, for_file=True)
    battery, shunt = keys.generators["gen:2-B"], keys.shunts["shuntsw:1"]
    assert isinstance(battery, dev.Battery)
    assert (battery.Enom, battery.soc_0, battery.min_soc, battery.max_soc) == (40.0, 0.6, 0.1, 0.9)
    assert (battery.charge_efficiency, battery.discharge_efficiency) == (0.95, 0.9)
    assert isinstance(shunt, dev.ControllableShunt)
    assert list(shunt.b_steps) == pytest.approx([2.0, 2.0, 4.0])
    assert (shunt.B, shunt.Vset) == (5.0, 1.03)
    assert _about(notes, "locked at what the case has in now")
    assert np.allclose(_compiled(grid), admittance(document), atol=1e-12)
    # A study has them as a generator and a fixed shunt, which every method of VeraGrid takes.
    _grid, keys, _notes = _build(document)
    assert isinstance(keys.generators["gen:2-B"], dev.Generator)
    assert isinstance(keys.shunts["shuntsw:1"], dev.Shunt)


def test_the_load_profiles_are_in_the_file() -> None:
    loads = [
        {"key": f"load:2-{i}", "bus": 2, "id": str(i), "p_mw": 10.0 * i, "q_mvar": 3.0} for i in (1, 2)
    ]
    series = {
        "start": "2026-03-01T00:00:00",
        "load": [
            {"applies_to": "*", "resolution_s": 900.0, "factors": [1.0, 1.1, 1.2]},
            {"applies_to": "load:2-2", "resolution_s": 900.0, "factors": [0.5, 0.7]},
        ],
    }
    grid, keys, _notes = _build(_case(loads=loads, series=series), for_file=True)
    assert list(keys.loads["load:2-1"].P_prof.toarray()) == pytest.approx([10.0, 11.0, 12.0])
    # A shorter one keeps its last factor to the end.
    assert list(keys.loads["load:2-2"].P_prof.toarray()) == pytest.approx([10.0, 14.0, 14.0])
    times = [str(moment) for moment in grid.time_profile]
    assert times == ["2026-03-01 00:00:00", "2026-03-01 00:15:00", "2026-03-01 00:30:00"]
    series["load"][1]["resolution_s"] = 3600.0  # type: ignore[index]
    grid, _keys, notes = _build(_case(loads=loads, series=series), for_file=True)
    assert grid.time_profile is None
    assert _about(notes, "one time axis")


def test_what_a_veragrid_file_stated_goes_back_into_one() -> None:
    import VeraGridEngine as vg
    from VeraGridEngine.enumerations import TapModuleControl, WindingType

    grid = vg.MultiCircuit(Sbase=80.0, fbase=50.0)
    high, low = (vg.Bus(name=str(n), code=str(n), Vnom=v, is_slack=n == 1) for n, v in ((1, 110.0), (2, 20.0)))
    grid.add_bus(high)
    grid.add_bus(low)
    grid.add_generator(high, vg.Generator(name="G", code="1_1", vset=1.0))
    transformer = vg.Transformer2W(
        bus_from=high, bus_to=low, name="T", code="1_2_1", HV=115.0, LV=21.0, r=0.01, x=0.1, rate=40.0,
        nominal_power=40.0, tap_module=1.02,
    )
    transformer.R0, transformer.X0, transformer.vset = 0.03, 0.25, 1.01
    transformer.tap_module_control_mode = TapModuleControl.Vm
    transformer.regulation_bus = low
    transformer.conn_f = WindingType.Delta
    grid.add_transformer2w(transformer)
    document = document_from_grid(grid, "t")
    _grid, keys, _notes = _build(document, for_file=True)
    held = keys.branches["branch:1-2-1"]
    for name in ("HV", "LV", "R", "X", "R0", "X0", "vset", "tap_module"):
        assert getattr(held, name) == pytest.approx(getattr(transformer, name)), name
    assert held.tap_module_control_mode == TapModuleControl.Vm
    assert held.regulation_bus is keys.buses["bus:2"]
    assert held.conn_f == WindingType.Delta


def test_the_export_op_writes_the_case_and_not_the_grid_of_a_study(tmp_path: Path) -> None:
    document = network(3, costs=True)
    runtime = veragrid_runtime()
    state = runtime.make_state(None, "test", None)
    runtime.dispatch(state, "load_exchange", _exchange(document), None, None, None)
    answer = runtime.dispatch(
        state, "export_case", {"path": str(tmp_path / "out.veragrid")}, None, None, None
    )
    back = read_veragrid_file(Path(answer["path"]))
    want = {t.key: (t.vn_from_kv, t.vn_to_kv) for t in document.transformers if t.vn_from_kv}
    found = {t.key: (t.vn_from_kv, t.vn_to_kv) for t in back.transformers}
    assert want
    for key, volts in want.items():
        assert found[key] == pytest.approx(volts), key
    assert {g.key for g in back.generators if g.op and g.op.cost} == {g.key for g in document.generators}
    assert any("9999" in note for note in answer["notes"]) == any(
        unit.q_min_mvar is None for unit in document.generators
    )


def test_numbers_a_file_cannot_hold_are_said_in_an_export(tmp_path: Path) -> None:
    document = _case(
        buses=[{**_bus(1, "ref"), "key": "bus:0", "number": 0}, _bus(2, "pq")],
        lines=[_line(0, 2)], generators=[_unit(0, "1", v_set_pu=1.0)],
    )
    assert numbered_for_files(document).buses[0].number != 0
    runtime = veragrid_runtime()
    state = runtime.make_state(None, "test", None)
    runtime.dispatch(state, "load_exchange", _exchange(document), None, None, None)
    answer = runtime.dispatch(state, "export_case", {"path": str(tmp_path / "o")}, None, None, None)
    assert answer["path"].endswith(".veragrid")
    assert "bus:0 is bus" in _about(answer["notes"], "The file numbers a bus from 1")
