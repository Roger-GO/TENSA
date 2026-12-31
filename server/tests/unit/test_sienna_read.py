"""The reader of PowerSystems' system files, on systems TENSA did not write.

The systems are written here as ``to_json`` lays them out, so no Julia runs. What a file TENSA
writes reads back as is held by ``tests/integration/test_sienna_case_builder.py``.
"""

from __future__ import annotations

import io
import json
import math
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import CaseLoadError
from tensa.engines.case_doc import CaseDocument, CaseDocumentError
from tensa.engines.open_file import program_of, read_case_file
from tensa.engines.sienna.read import LoadProfile, document_from_system, read_sienna_file
from tensa.engines.to_earth import branch_to_earth


class System:
    """A system file under construction: components with uuids that point at each other."""

    def __init__(self, base: float = 100.0, frequency: float = 60.0) -> None:
        self.components: list[dict[str, Any]] = []
        self.base, self.frequency = base, frequency
        self.more: dict[str, Any] = {}

    def add(self, type_name: str, name: str, **fields: Any) -> dict[str, str]:
        uuid = f"uuid-{len(self.components)}"
        self.components.append(
            {
                "__metadata__": {"module": "PowerSystems", "type": type_name},
                "internal": {"uuid": {"value": uuid}, "ext": None},
                "name": name,
                "available": True,
                "ext": {},
                **fields,
            }
        )
        return {"value": uuid}

    def bus(self, number: int, kind: str, vn: float, v: float = 1.0, **more: Any) -> dict[str, str]:
        name = more.pop("name", f"bus-{number}")
        fields = {"angle": 0.0, "voltage_limits": {"min": 0.94, "max": 1.06}, **more}
        return self.add("ACBus", name, number=number, bustype=kind, base_voltage=vn, magnitude=v, **fields)

    def branch(self, type_name: str, name: str, ends: tuple[Any, Any], **fields: Any) -> dict[str, str]:
        arc = self.add("Arc", "arc", **{"from": ends[0], "to": ends[1]})
        return self.add(type_name, name, arc=arc, **fields)

    def data(self) -> dict[str, Any]:
        return {
            "data_format_version": "4.0.0",
            "units_settings": {
                "base_value": self.base,
                "unit_system": "DEVICE_BASE",
                "__metadata__": {"module": "InfrastructureSystems", "type": "SystemUnitsSettings"},
            },
            "frequency": self.frequency,
            "internal": {"uuid": {"value": "system"}, "ext": None},
            "metadata": {"name": None, "description": None},
            "data": {"components": self.components, "masked_components": [], **self.more},
        }

    def read(self, *profiles: LoadProfile) -> CaseDocument:
        return document_from_system(json.loads(json.dumps(self.data())), "given", profiles)


def _curve(kind: str, **function: Any) -> dict[str, Any]:
    return {
        "__metadata__": {"module": "InfrastructureSystems", "type": kind},
        "function_data": function,
        "input_at_zero": None,
    }


def _cost(curve: dict[str, Any], units: str = "NATURAL_UNITS", type_name: str = "CostCurve", **more: Any) -> dict[str, Any]:
    fixed = more.pop("fixed", 0.0)
    return {
        "__metadata__": {"module": "PowerSystems", "type": "ThermalGenerationCost"},
        "variable": {
            "__metadata__": {"module": "InfrastructureSystems", "type": type_name},
            "power_units": units,
            "value_curve": curve,
            "vom_cost": _curve("InputOutputCurve", proportional_term=more.pop("vom", 0.0), constant_term=0.0),
            **({"fuel_cost": more.pop("fuel_cost")} if "fuel_cost" in more else {}),
        },
        "fixed": fixed,
        "start_up": 0.0,
        "shut_down": 0.0,
        **more,
    }


def _thermal(system: System, name: str, bus: Any, base: float, **more: Any) -> dict[str, str]:
    fields = {
        "active_power": 0.5, "reactive_power": 0.1, "base_power": base, "rating": 1.0, "status": True,
        "active_power_limits": {"min": 0.2, "max": 0.9}, "reactive_power_limits": {"min": -0.3, "max": 0.4},
        "ramp_limits": {"up": 0.01, "down": 0.02}, "time_limits": {"up": 8.0, "down": 4.0},
        "operation_cost": _cost(_curve("InputOutputCurve", quadratic_term=0.02, proportional_term=15.0, constant_term=3.0), fixed=7.0),
        "fuel": "COAL", "prime_mover_type": "ST", "dynamic_injector": None, "must_run": False,
        "time_at_status": 10000.0, "services": [],
    }  # fmt: skip
    return system.add("ThermalStandard", name, bus=bus, **{**fields, **more})


def _network() -> System:
    """A 50 MVA, 50 Hz system: two parallel circuits, a phase shifter, one bus out of service."""
    system = System(base=50.0, frequency=50.0)
    area, zone = system.add("Area", "North"), system.add("LoadZone", "4")
    one = system.bus(11, "REF", 132.0, 1.02, name="Harbour", angle=0.1, area=area, load_zone=zone)
    two = system.bus(12, "PV", 132.0, 1.01, area=area, load_zone=None)
    three = system.bus(13, "PQ", 33.0, voltage_limits=None)
    system.bus(14, "ISOLATED", 33.0)
    lines: dict[str, Any] = {"angle_limits": {"min": -math.pi / 2, "max": 2 * math.pi}}
    system.branch("Line", "Harbour cable", (one, two), r=0.01, x=0.1, b={"from": 0.02, "to": 0.02},
                  g={"from": 0.0, "to": 0.0}, rating=1.6, rating_b=None, rating_c=None, **lines)  # fmt: skip
    system.branch("Line", "11-12-i_B2", (two, one), r=0.02, x=0.2, b={"from": 0.03, "to": 0.01}, rating=1e5,
                  g={"from": 0.0, "to": 0.0}, available=False, angle_limits={"min": -0.5, "max": 0.5})  # fmt: skip
    system.branch(
        "PhaseShiftingTransformer", "shifter", (two, three), r=0.002, x=0.08, primary_shunt={"real": 0.0, "imag": -0.01},
        tap=1.05, base_power=80.0, base_voltage_primary=138.0, base_voltage_secondary=33.0, rating=1.25,
        **{"α": -math.pi / 12},
    )  # fmt: skip
    _thermal(system, "Coal 1", two, 40.0)
    system.add(
        "StandardLoad", "Mill", bus=three, base_power=50.0,
        constant_active_power=0.2, constant_reactive_power=0.05, current_active_power=0.1,
        current_reactive_power=0.0, impedance_active_power=0.1, impedance_reactive_power=0.05,
        max_constant_active_power=0.2, max_constant_reactive_power=0.05, max_current_active_power=0.1,
        max_current_reactive_power=0.0, max_impedance_active_power=0.1, max_impedance_reactive_power=0.05,
    )  # fmt: skip
    system.add("FixedAdmittance", "bank", bus=three, Y={"real": 0.0, "imag": 0.24})
    return system


def _said(document: CaseDocument, *words: str) -> bool:
    return any(all(word in note for word in words) for note in document.notes)


def test_a_network_of_another_base_and_frequency() -> None:
    document = _network().read()
    assert (document.name, document.base_mva, document.freq_hz) == ("given", 50.0, 50.0)
    first, second, third, fourth = document.buses
    assert (first.key, first.name, first.type, first.vn_kv, first.v_pu) == ("bus:11", "Harbour", "ref", 132.0, 1.02)
    assert first.angle_deg == pytest.approx(math.degrees(0.1))
    assert (first.v_min_pu, first.v_max_pu) == (0.94, 1.06)
    assert (first.zone, second.zone, second.area) == (4, None, first.area)
    # No limits in the file are no limits here.
    assert (third.v_min_pu, third.v_max_pu) == (None, None)
    assert (fourth.type, fourth.in_service) == ("isolated", False)


def test_lines_keep_their_direction_circuit_and_limits() -> None:
    cable, spare = _network().read().lines
    assert (cable.key, cable.ckt, cable.name) == ("branch:11-12-1", "1", "Harbour cable")
    assert (cable.r_pu, cable.x_pu, cable.b_pu, cable.rate_a_mva) == (0.01, 0.1, 0.04, 80.0)
    # A limit of the file is a limit here, and a whole turn is none.
    assert (cable.angle_min_deg, cable.angle_max_deg) == (-90.0, None)
    assert (spare.from_bus, spare.to_bus, spare.ckt, spare.in_service) == (12, 11, "B2", False)
    # What only one end has of the charging is a shunt there.
    assert spare.b_pu == pytest.approx(0.02)
    assert spare.angle_max_deg == pytest.approx(math.degrees(0.5))


def test_what_a_line_has_at_one_end_alone_is_its_own() -> None:
    document = _network().read()
    line = next(line for line in document.lines if line.key == "branch:12-11-B2")
    assert line.b_pu == pytest.approx(0.02)
    assert line.more == {"b1": pytest.approx(0.02)}
    # It goes with the line, where a shunt would stay.
    assert [shunt.name for shunt in document.shunts] == ["bank"]


def test_a_transformer_on_its_own_base_and_voltages() -> None:
    document = _network().read()
    (shifter,) = document.transformers
    assert (shifter.rate_mva, shifter.vn_from_kv, shifter.vn_to_kv) == (80.0, 138.0, 33.0)
    assert shifter.shift_deg == pytest.approx(-15.0)
    assert shifter.rate_a_mva == pytest.approx(100.0)
    # The document's impedance and ratio are on the rated voltages and PowerSystems' on the bus.
    step = 138.0 / 132.0
    assert shifter.x_pu == pytest.approx(0.08 / step**2)
    assert shifter.tap == pytest.approx(1.05 / step)
    # What it draws at its first bus is before the ratio in PowerSystems and behind it here.
    first, second = branch_to_earth(shifter, 50.0 / 80.0 * step**2, 50.0)
    assert first / 1.05**2 == pytest.approx(-0.01j * 80.0)
    assert second == 0


def test_a_unit_in_mw_with_its_ramps_times_and_cost() -> None:
    (unit,) = _network().read().generators
    assert (unit.name, unit.bus, unit.mbase_mva, unit.p_mw, unit.q_mvar) == ("Coal 1", 12, 40.0, 20.0, 4.0)
    assert (unit.v_set_pu, unit.q_min_mvar, unit.q_max_mvar) == (1.01, -12.0, 16.0)
    assert unit.op is not None and unit.op.cost is not None
    assert (unit.op.p_min_mw, unit.op.p_max_mw) == (8.0, 36.0)
    assert (unit.op.ramp_up_mw_per_min, unit.op.ramp_down_mw_per_min) == (0.4, 0.8)
    assert (unit.op.min_up_h, unit.op.min_down_h, unit.op.initial_status) == (8.0, 4.0, "on")
    assert unit.op.cost.coefficients == [0.02, 15.0, 10.0]


def test_a_load_with_three_parts() -> None:
    (load,) = _network().read().loads
    assert (load.p_mw, load.q_mvar, load.name) == (20.0, 5.0, "Mill")
    assert load.zip is not None
    assert load.zip.p == pytest.approx([0.25, 0.25, 0.5])
    assert load.zip.q == pytest.approx([0.5, 0.0, 0.5])


@pytest.mark.parametrize(
    ("kind", "powers", "stated"),
    [
        ("PowerLoad", {"active_power": 0.4, "reactive_power": 0.1}, False),
        ("StandardLoad", {"constant_active_power": 0.4, "constant_reactive_power": 0.1}, False),
        # Its exponents are what somebody said of the voltage.
        ("ExponentialLoad", {"active_power": 0.4, "reactive_power": 0.1, "α": 0.0, "β": 0.0}, True),
    ],
)
def test_a_load_of_power_alone_states_it_only_by_its_exponents(
    kind: str, powers: dict[str, float], stated: bool
) -> None:
    system = System()
    system.add(kind, "Mill", bus=system.bus(1, "REF", 230.0), base_power=50.0, available=True, **powers)
    (load,) = system.read().loads
    assert (load.p_mw, load.q_mvar) == (20.0, 5.0)
    assert (load.zip is not None and load.zip.constant_power()) is stated


@pytest.mark.parametrize(
    ("units", "scale"), [("NATURAL_UNITS", 1.0), ("SYSTEM_BASE", 100.0), ("DEVICE_BASE", 250.0)]
)
def test_a_cost_says_the_unit_of_its_power(units: str, scale: float) -> None:
    system = System()
    bus = system.bus(1, "REF", 230.0)
    curve = _curve("InputOutputCurve", quadratic_term=0.02 * scale**2, proportional_term=15.0 * scale, constant_term=9.0)
    _thermal(system, "unit", bus, 250.0, operation_cost=_cost(curve, units))
    (unit,) = system.read().generators
    assert unit.op is not None and unit.op.cost is not None
    assert unit.op.cost.coefficients == pytest.approx([0.02, 15.0, 9.0])


def test_costs_of_other_shapes_are_summed_up() -> None:
    system = System()
    bus = system.bus(1, "REF", 230.0)
    slope = _curve("IncrementalCurve", x_coords=[10.0, 50.0, 100.0], y_coords=[12.0, 20.0]) | {"initial_input": 300.0}
    heat = _curve("InputOutputCurve", quadratic_term=0.001, proportional_term=9.0, constant_term=40.0)
    pieces = _curve("InputOutputCurve", points=[{"x": 0.0, "y": 0.0}, {"x": 60.0, "y": 900.0}])
    _thermal(system, "slope", bus, 100.0, operation_cost=_cost(slope))
    _thermal(system, "fuel", bus, 100.0, operation_cost=_cost(heat, type_name="FuelCurve", fuel_cost=2.5, vom=1.5))
    _thermal(system, "pieces", bus, 100.0, operation_cost=_cost(pieces, fixed=50.0, start_up={"hot": 1.0, "warm": 2.0, "cold": 5.0}))
    document = system.read()
    slope_cost, fuel_cost, piece_cost = (unit.op.cost for unit in document.generators if unit.op is not None)
    assert slope_cost is not None and fuel_cost is not None and piece_cost is not None
    assert [list(p) for p in slope_cost.points or []] == [[10.0, 300.0], [50.0, 780.0], [100.0, 1780.0]]
    assert fuel_cost.coefficients == pytest.approx([0.0025, 24.0, 100.0])
    assert [list(p) for p in piece_cost.points or []] == [[0.0, 50.0], [60.0, 950.0]]
    assert piece_cost.startup_usd == 5.0
    assert _said(document, "how long it was off")


def test_units_that_are_not_thermal_are_generators_and_said() -> None:
    system = System()
    bus = system.bus(1, "REF", 230.0)
    sun = {"active_power": 0.6, "reactive_power": 0.0, "base_power": 50.0, "rating": 1.0, "power_factor": 0.95}
    system.add("RenewableDispatch", "Solar", bus=bus, reactive_power_limits=None, prime_mover_type="PVe", **sun)
    system.add("SynchronousCondenser", "Syncon", bus=bus, reactive_power=0.2, rating=1.0, base_power=30.0,
               reactive_power_limits={"min": -1.0, "max": 1.0}, active_power_losses=0.0)  # fmt: skip
    document = system.read()
    solar, condenser = document.generators
    assert (solar.p_mw, solar.mbase_mva) == (30.0, 50.0)
    assert (condenser.p_mw, condenser.q_mvar, condenser.q_max_mvar) == (0.0, 6.0, 30.0)
    assert _said(document, solar.key, "RenewableDispatch")
    assert document.ext["sienna"]["elements"][solar.key]["type"] == "RenewableDispatch"
    assert document.ext["sienna"]["elements"][solar.key]["power_factor"] == 0.95


def test_a_component_without_a_place_is_kept_and_said() -> None:
    system = _network()
    system.add("VariableReserve", "Spin", requirement=0.4, time_frame=10.0)
    document = system.read()
    assert _said(document, "Spin", "VariableReserve")
    (kept,) = document.ext["sienna"]["components"]
    assert (kept["type"], kept["name"], kept["requirement"]) == ("VariableReserve", "Spin", 0.4)


def test_a_switched_shunt_is_held_at_its_steps() -> None:
    system = System()
    bus = system.bus(1, "REF", 230.0)
    system.add("SwitchedAdmittance", "steps", bus=bus, Y={"real": 0.0, "imag": 0.1}, initial_status=[2, 0],
               number_of_steps=[3, 1], Y_increase=[{"real": 0.0, "imag": 0.05}, {"real": 0.0, "imag": 0.5}])  # fmt: skip
    document = system.read()
    assert document.shunts[0].b_mvar == pytest.approx(20.0)
    assert _said(document, "switched shunt")


def test_a_load_whose_parts_cancel_is_one_load_for_each_part() -> None:
    system = System()
    bus = system.bus(1, "REF", 230.0)
    system.add("StandardLoad", "odd", bus=bus, base_power=100.0, constant_active_power=0.5, impedance_active_power=-0.5)
    document = system.read()
    assert sorted(load.p_mw or 0.0 for load in document.loads) == [-50.0, 50.0]
    assert len({load.key for load in document.loads}) == 2
    assert _said(document, "cancel out")


def _machine(system: System, unit: str, static: Any, **parts: dict[str, Any]) -> None:
    def part(type_name: str, **fields: Any) -> dict[str, Any]:
        return {"__metadata__": {"module": "PowerSystems", "type": type_name}, "ext": {}, **fields}

    made = {name: part(**fields) for name, fields in parts.items()}
    usual = {
        "pss": part("PSSFixed", V_pss=0.0),
        "prime_mover": part("TGFixed", efficiency=1.0),
        "avr": part("AVRFixed", Vf=1.0),
    }
    ref = system.add("DynamicGenerator", unit, **{"ω_ref": 1.0, "base_power": 40.0, **usual, **made})
    for component in system.components:
        if component["internal"]["uuid"]["value"] == static["value"]:
            component["dynamic_injector"] = ref


_ROUND_ROTOR = {
    "type_name": "RoundRotorQuadratic", "R": 0.003, "Td0_p": 7.0, "Td0_pp": 0.03, "Tq0_p": 0.6, "Tq0_pp": 0.05,
    "Xd": 1.7, "Xq": 1.6, "Xd_p": 0.3, "Xq_p": 0.5, "Xd_pp": 0.22, "Xl": 0.15, "Se": [0.05, 0.3],
}  # fmt: skip


def test_the_parts_of_a_machine_are_models_with_named_parameters() -> None:
    system = System()
    bus = system.bus(3, "REF", 230.0)
    unit = _thermal(system, "generator-3-H1", bus, 40.0)
    _machine(system, "generator-3-H1", unit, machine=_ROUND_ROTOR, shaft={"type_name": "SingleMass", "H": 4.0, "D": 0.5})
    document = system.read()
    (machine,) = document.devices
    assert (machine.kind, machine.key) == ("GENROU", "gen:3-H1/machine")
    assert machine.refs == {"bus": "bus:3", "gen": "gen:3-H1"}
    params = machine.params
    # M is twice H, and PowerSystems has one subtransient reactance for both axes.
    assert (params["M"], params["D"], params["xd2"], params["xq2"]) == (8.0, 0.5, 0.22, 0.22)
    assert (params["S10"], params["S12"], params["Td10"], params["ra"]) == (0.05, 0.3, 7.0, 0.003)


@pytest.mark.parametrize(("rating", "reactance", "inertia", "base"), [
    (40.0, 0.4, 8.0, 80.0),  # Xd_p is 0.2 now, where 0.15 stood, and the machine is rated 80 MVA
    (50.0, 0.2, 16.0, 50.0),  # another rating of the unit is that of every value
])  # fmt: skip
def test_a_value_changed_in_sienna_is_on_the_base_the_machine_has(
    rating: float, reactance: float, inertia: float, base: float
) -> None:
    system = System()
    bus = system.bus(1, "REF", 132.0)
    unit = _thermal(system, "generator-1-1", bus, rating)
    _machine(system, "generator-1-1", unit, machine={"type_name": "BaseMachine", "R": 0.0, "Xd_p": 0.2, "eq_p": 1.0},
             shaft={"type_name": "SingleMass", "H": 8.0, "D": 0.0})  # fmt: skip
    system.components[-1]["ext"] = {"tensa": {"devices": [{
        "key": "gen:1-1/machine", "kind": "GENCLS",
        "held": {"xd1": [0.3, 0.15], "M": [8.0, 16.0], "Sn": [80.0, 40.0]},
        "bases": {"mbase_mva": 40.0, "factors": {"xd1": 0.5, "M": 2.0, "D": 2.0}},
    }]}}  # fmt: skip
    (machine,) = system.read().devices
    params = machine.params
    assert (params["xd1"], params["M"], params["Sn"]) == (reactance, inertia, base)


def test_a_part_of_no_kind_is_kept_and_said() -> None:
    system = System()
    bus = system.bus(3, "REF", 230.0)
    unit = _thermal(system, "generator-3-1", bus, 40.0)
    _machine(
        system, "generator-3-1", unit, machine=_ROUND_ROTOR, shaft={"type_name": "SingleMass", "H": 4.0, "D": 0.0},
        avr={"type_name": "AVRTypeII", "K0": 200.0, "T1": 4.0},
    )  # fmt: skip
    document = system.read()
    assert [device.kind for device in document.devices] == ["GENROU"]
    assert _said(document, "gen:3-1", "AVRTypeII")
    assert document.ext["sienna"]["elements"]["gen:3-1"]["dynamics"]["avr"]["K0"] == 200.0


def test_a_source_is_a_machine_without_inertia() -> None:
    system = System()
    bus = system.bus(9, "REF", 230.0, 1.05)
    system.add("Source", "grid", bus=bus, active_power=0.3, reactive_power=0.0, R_th=0.001, X_th=0.02,
               internal_voltage=1.0, internal_angle=0.0, base_power=100.0, dynamic_injector=None,
               active_power_limits={"min": -9.0, "max": 9.0}, reactive_power_limits=None)  # fmt: skip
    document = system.read()
    (unit,), (machine,) = document.generators, document.devices
    assert (unit.p_mw, unit.v_set_pu, unit.x_source_pu) == (30.0, 1.05, 0.02)
    assert (machine.kind, machine.params["M"], machine.params["xd1"], machine.params["ra"]) == ("GENCLS", 0.0, 0.02, 0.001)
    assert _said(document, unit.key, "voltage source")


def test_two_of_a_name_get_keys_of_their_own() -> None:
    system = System()
    bus = system.bus(1, "REF", 230.0)
    for _ in range(2):
        _thermal(system, "generator-1-1", bus, 100.0)
    keys = [unit.key for unit in system.read().generators]
    assert len(set(keys)) == 2


def test_load_profiles_become_factors_of_the_power() -> None:
    system = _network()
    owner = next(c["internal"]["uuid"]["value"] for c in system.components if c["name"] == "Mill")
    document = system.read(LoadProfile(owner, "2030-06-01T00:00:00", 900.0, [1.0, 0.5, 0.25], True))
    assert document.series is not None and document.series.start == "2030-06-01T00:00:00"
    (profile,) = document.series.load
    assert (profile.applies_to, profile.resolution_s) == (document.loads[0].key, 900.0)
    assert profile.factors == [1.0, 0.5, 0.25]


def _store(path: Path, owner: str, values: list[float]) -> None:
    """A time series file as InfrastructureSystems writes it: HDF5 with an SQLite table in it."""
    h5py, numpy = pytest.importorskip("h5py"), pytest.importorskip("numpy")
    base = sqlite3.connect(":memory:")
    base.execute(
        "CREATE TABLE time_series_associations (id INTEGER PRIMARY KEY, time_series_uuid TEXT, time_series_type TEXT,"
        " initial_timestamp TEXT, resolution TEXT, length INTEGER, name TEXT, owner_uuid TEXT, owner_type TEXT,"
        " features TEXT, scaling_factor_multiplier TEXT)"
    )
    row = ("SingleTimeSeries", "2030-01-01T00:00:00.000", "PT1H", len(values))
    text = "INSERT INTO time_series_associations VALUES (?,?,?,?,?,?,?,?,?,?,?)"
    multiplier = '{"__metadata__": {"function": "get_max_active_power", "module": "PowerSystems"}}'
    base.execute(text, (1, "s1", *row, "max_active_power", owner, "StandardLoad", "[]", multiplier))
    base.execute(text, (2, "s2", *row, "requirement", "other", "VariableReserve", "[]", None))
    with h5py.File(path, "w") as file:
        file["time_series/s1/data"] = numpy.array(values)
        file["time_series_metadata"] = numpy.frombuffer(io.BytesIO(base.serialize()).getvalue(), dtype="uint8")


def test_the_time_series_file_beside_the_system(tmp_path: Path) -> None:
    system = _network()
    owner = next(c["internal"]["uuid"]["value"] for c in system.components if c["name"] == "Mill")
    system.more = {"time_series_storage_file": "case_time_series_storage.h5"}
    (tmp_path / "case.json").write_text(json.dumps(system.data()), encoding="utf-8")
    alone = read_sienna_file(tmp_path / "case.json")
    assert alone.series is None and _said(alone, "time series", "not beside the file")

    _store(tmp_path / "case_time_series_storage.h5", owner, [0.9, 1.0])
    document = read_sienna_file(tmp_path / "case.json")
    assert document.series is not None and document.series.load[0].factors == [0.9, 1.0]
    assert _said(document, "requirement of VariableReserve", "left out")
    assert (document.name, document.source and document.source.files) == ("case", ["case.json"])


    # A system that names no such file has no series, whatever was left beside it.
    system.more = {}
    (tmp_path / "case.json").write_text(json.dumps(system.data()), encoding="utf-8")
    assert read_sienna_file(tmp_path / "case.json").series is None


def test_a_system_opens_as_any_case_file_does(tmp_path: Path) -> None:
    path = tmp_path / "case.json"
    path.write_text(json.dumps(_network().data()), encoding="utf-8")
    read = read_case_file(path)
    assert program_of(path) == "PowerSystems"
    assert [bus.key for bus in read.held.document.buses] == [bus.key for bus in read_sienna_file(path).buses]


@pytest.mark.parametrize("text", ["not json", "[]", '{"a": 1}'])
def test_a_file_that_is_no_system_is_refused(tmp_path: Path, text: str) -> None:
    path = tmp_path / "other.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(CaseDocumentError):
        read_sienna_file(path)


def test_the_metadata_beside_a_system_goes_with_it(tmp_path: Path) -> None:
    """PowerSystems writes ``<name>_metadata.json`` beside a system and reads it with the system:
    it is neither dynamic data nor a case, and whoever names it is told whose it is."""
    system = System()
    bus = system.bus(1, "REF", 230.0)
    system.bus(2, "PQ", 230.0)
    system.add("PowerLoad", "load", bus=bus, active_power=0.1, reactive_power=0.0, base_power=100.0)
    grid, beside, other = (tmp_path / name for name in ("grid.json", "grid_metadata.json", "b_metadata.json"))
    grid.write_text(json.dumps(system.data()), encoding="utf-8")
    for file in (beside, other):
        file.write_text('{"name": null}', encoding="utf-8")

    assert read_case_file(grid, [beside]).held.document == read_case_file(grid).held.document
    with pytest.raises(CaseLoadError, match=r"b_metadata\.json goes with b\.json and is read with it"):
        read_case_file(grid, [other])
    with pytest.raises(CaseLoadError, match=r"so open grid\.json"):
        read_case_file(beside)
    # Another dynamic data file is refused as before.
    with pytest.raises(CaseLoadError, match=r"goes with a PSS/E \.raw file only"):
        read_case_file(grid, [tmp_path / "grid.dyr"])
