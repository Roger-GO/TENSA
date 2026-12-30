"""A VeraGrid grid read into the case document.

The proof is VeraGrid's own power flow: a grid and the grid TENSA builds from its document have
the same voltages. The values of the records are checked against hand arithmetic beside it.
"""

from __future__ import annotations

import json
import math
import random
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from tensa.engines.case_doc import CaseDocument, CaseDocumentError
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.veragrid.grid import build_grid
from tensa.engines.veragrid.read import document_from_grid, read_veragrid_file

pytest.importorskip("VeraGridEngine")

import VeraGridEngine.api as vg
import VeraGridEngine.Devices as dev
from VeraGridEngine.enumerations import (
    ExternalGridMode,
    GeneratorControlMode,
    LoadModelType,
    ShuntControlMode,
    TapModuleControl,
)

CASES = Path(__file__).parents[2] / "src" / "tensa" / "examples" / "cases"
VOLTS = 1e-6
BASE = 50.0


# Grids


def _grid(base: float = BASE) -> tuple[Any, list[Any]]:
    """Six buses of three voltages with two parallel circuits, a phase shifter and a transformer
    whose windings are rated off the voltages of its buses. No bus has a number."""
    grid = vg.MultiCircuit()
    grid.Sbase = base
    names = ("North", "South", "Town A", "Town B", "Mill", "Coast")
    buses = [
        dev.Bus(name, Vnom=volts)
        for name, volts in zip(names, (132.0, 132.0, 33.0, 33.0, 11.0, 132.0), strict=True)
    ]
    for bus in buses:
        grid.add_bus(bus)
    north, south, town_a, town_b, mill, coast = buses
    north.is_slack = True
    grid.add_line(dev.Line(north, south, name="L1", r=0.01, x=0.08, b=0.04, rate=90))
    grid.add_line(dev.Line(north, south, name="L1b", r=0.012, x=0.09, b=0.03, rate=80))
    grid.add_line(dev.Line(south, coast, name="L2", r=0.02, x=0.1, b=0.05))
    grid.add_line(dev.Line(north, coast, name="L3", r=0.02, x=0.1, b=0.05))
    grid.add_line(dev.Line(town_a, town_b, name="L4", r=0.03, x=0.1, b=0.001))
    grid.add_transformer2w(dev.Transformer2W(
        south, town_a, name="T1", HV=138.0, LV=34.5, nominal_power=60.0, r=0.005, x=0.09,
        b=-0.002, tap_module=1.03, tap_phase=0.05, rate=60,
    ))
    grid.add_transformer2w(dev.Transformer2W(
        town_b, coast, name="T2", HV=132.0, LV=33.0, nominal_power=60.0, r=0.006, x=0.1,
        tap_module=0.98,
    ))
    grid.add_transformer2w(dev.Transformer2W(
        town_b, mill, name="T3", HV=33.0, LV=11.0, nominal_power=20.0, r=0.01, x=0.2,
    ))
    grid.add_generator(north, dev.Generator("G0", P=0, vset=1.02))
    grid.add_generator(coast, dev.Generator(
        "G5", P=20, vset=1.01, Qmin=-20, Qmax=25, Snom=40, Pmax=35, Pmin=5,
    ))
    grid.add_load(town_a, dev.Load("LA", P=15, Q=5))
    grid.add_load(mill, dev.Load("LM", P=6, Q=2))
    return grid, buses


def _with(change: Callable[[Any, list[Any]], None]) -> Any:
    grid, buses = _grid()
    change(grid, buses)
    return grid


def _set(elm: Any, **values: Any) -> Any:
    for name, value in values.items():
        setattr(elm, name, value)
    return elm


# The proof


def _rebuilt(document: CaseDocument, folder: Path) -> tuple[Any, Any]:
    """The grid TENSA builds from the document, and its keys."""
    raw = folder / "case.raw"
    write_raw_document(document, raw, no_limit_as_zero=True)
    grid, keys, _notes = build_grid({
        "document": document.model_dump(mode="json", by_alias=True), "raw": str(raw), "notes": [],
    })
    return grid, keys


def _keys(document: CaseDocument) -> dict[str, str]:
    """The key of the bus that each bus of the grid became, by VeraGrid's own id."""
    held = document.ext["veragrid"]
    answer = {bus["idtag"]: key for key, bus in held["buses"].items()}
    for key, group in held.get("joined", {}).items():
        answer |= {bus["idtag"]: key for bus in group["buses"]}
    return answer


def _gap(grid: Any, folder: Path, options: Any = None) -> tuple[CaseDocument, float]:
    """The document of a grid, and the largest difference between the voltages of the grid and
    of the one built from the document."""
    document = document_from_grid(grid, "case")
    json.dumps(document.model_dump(mode="json", by_alias=True), allow_nan=False)
    built, keys = _rebuilt(document, folder)
    mine, other = (vg.power_flow(each, options=options) for each in (grid, built))
    assert mine.converged and other.converged
    place = {id(bus): index for index, bus in enumerate(built.buses)}
    names = _keys(document)
    gaps = [
        abs(mine.voltage[index] - other.voltage[place[id(keys.buses[names[bus.idtag]])]])
        for index, bus in enumerate(grid.buses)
        if not bus.is_dc
    ]
    return document, float(np.max(gaps))


def _only(document: CaseDocument, start: str) -> str:
    """The one note that starts so."""
    found = [note for note in document.notes if note.startswith(start)]
    assert len(found) == 1, document.notes
    return found[0]


def _zip_loads(grid: Any, buses: list[Any]) -> None:
    grid.add_load(buses[3], dev.Load("Z", P=3, Q=1, Ir=2, Ii=-1, G=1, B=-0.5))
    grid.add_load(buses[3], dev.Load("Zc", P=3, Q=1, Ir=2, Ii=0.5, G=1, B=0.5))
    grid.add_load(buses[3], _set(dev.Load("Zk", P=3000, Q=1000, G=500), use_kw=True))


def _exponents(grid: Any, buses: list[Any]) -> None:
    load = _set(dev.Load("E", P=9, Q=4), load_model=LoadModelType.EXPONENTIAL, alpha=1.0, beta=2.0)
    grid.add_load(buses[3], load)


def _losses(grid: Any, _buses: list[Any]) -> None:
    grid.lines[0].G = 0.01
    grid.transformers2w[0].G = 0.02
    grid.transformers2w[1].G = 0.01


def _warm(grid: Any, _buses: list[Any]) -> None:
    grid.lines[0].temp_oper = 70.0
    grid.transformers2w[0].temp_oper = 60.0


def _clock(grid: Any, _buses: list[Any]) -> None:
    for transformer in list(grid.transformers2w)[:2]:
        transformer.vector_group_number = 1


def _two_voltages(_grid: Any, buses: list[Any]) -> None:
    buses[1].Vnom = 138.0


def _fixed_q(grid: Any, buses: list[Any]) -> None:
    for name, at in (("Gq", 3), ("Gq5", 5)):
        unit = _set(dev.Generator(name, P=4, Q=2), control_mode=GeneratorControlMode.Q)
        grid.add_generator(buses[at], unit)
    for name, at in (("S3", 3), ("S5", 5), ("S0", 0)):
        grid.add_static_generator(buses[at], dev.StaticGenerator(name, P=4, Q=1))


def _battery(grid: Any, buses: list[Any]) -> None:
    grid.add_battery(buses[3], dev.Battery("B", P=3, vset=1.0, Enom=20))


def _external_reference(grid: Any, buses: list[Any]) -> None:
    buses[0].is_slack = False
    grid.delete_generator(grid.generators[0])
    grid.add_external_grid(buses[0], dev.ExternalGrid("X", Vm=1.03, mode=ExternalGridMode.VD))


def _external_pv(grid: Any, buses: list[Any]) -> None:
    grid.add_external_grid(
        buses[3], dev.ExternalGrid("X", Vm=1.0, mode=ExternalGridMode.PV, P=3, Q=1))


def _external_line(grid: Any, buses: list[Any]) -> None:
    beyond = dev.ExternalGrid("X", mode=ExternalGridMode.PQ, P=3, Q=1)
    grid.add_external_grid(buses[3], _set(beyond, r=0.05, x=0.2, g=0.001, b=0.01))


def _external_source(grid: Any, buses: list[Any]) -> None:
    beyond = dev.ExternalGrid("X", mode=ExternalGridMode.VD, Vm=1.02, Va=0.0)
    grid.add_external_grid(buses[3], _set(beyond, r=0.05, x=0.2, g=0.001, b=0.01))


def _shunts(grid: Any, buses: list[Any]) -> None:
    grid.add_shunt(buses[2], dev.Shunt("S", G=0.5, B=4))
    grid.add_shunt(buses[2], dev.Shunt("S2", B=-1))
    grid.add_shunt(buses[3], _set(dev.Shunt("Sk", G=100, B=2000), use_kw=True))


def _regulated(mode: Any, **values: Any) -> Callable[[Any, list[Any]], None]:
    def change(grid: Any, buses: list[Any]) -> None:
        shunt = _set(dev.ControllableShunt("C"), control_mode=mode, G=0.3, B=3.0, **values)
        grid.add_controllable_shunt(buses[3], shunt)

    return change


def _compensator(kind: str, add: str, **values: Any) -> Callable[[Any, list[Any]], None]:
    def change(grid: Any, buses: list[Any]) -> None:
        getattr(grid, add)(buses[3], _set(getattr(dev, kind)(name="K"), **values))

    return change


def _current(grid: Any, buses: list[Any]) -> None:
    grid.add_current_injection(buses[3], dev.CurrentInjection("I", Ir=3, Ii=1))


def _switches(grid: Any, buses: list[Any]) -> None:
    section = dev.Bus("Section", Vnom=33.0)
    grid.add_bus(section)
    grid.add_switch(dev.Switch(buses[3], section, name="SW1"))
    grid.add_switch(dev.Switch(buses[2], section, name="SW2", active=False))
    grid.add_load(section, dev.Load("Ls", P=5, Q=2))
    grid.add_line(dev.Line(section, buses[2], name="Ls", r=0.02, x=0.07, b=0.002))


def _held_section(grid: Any, buses: list[Any]) -> None:
    """The reference has the last word on a joined bus, whichever bus is first."""
    section = dev.Bus("Section", Vnom=132.0)
    grid.add_bus(section)
    grid.add_switch(dev.Switch(section, buses[0], name="SW1"))
    grid.add_generator(section, dev.Generator("Gs", P=5, vset=1.07))


def _empty_reference_section(grid: Any, buses: list[Any]) -> None:
    """A reference without a unit keeps 1 pu over the unit of the bus it is joined to."""
    grid.delete_generator(grid.generators[0])
    _held_section(grid, buses)


def _no_impedance(grid: Any, buses: list[Any]) -> None:
    section = dev.Bus("Section", Vnom=33.0)
    grid.add_bus(section)
    grid.add_line(dev.Line(buses[3], section, name="Z0", r=0.0, x=0.0, b=0.1))
    grid.add_line(dev.Line(buses[3], section, name="Beside", r=0.1, x=0.2, b=0.06))
    grid.add_load(section, dev.Load("Ls", P=5, Q=2))


def _hvdc(power: float) -> Callable[[Any, list[Any]], None]:
    def change(grid: Any, buses: list[Any]) -> None:
        grid.add_hvdc(dev.HvdcLine(
            buses[1], buses[3], name="DC", Pset=power, r=2.0, Vset_f=1.0, Vset_t=1.01))

    return change


def _hvdc_with_statcom(grid: Any, buses: list[Any]) -> None:
    """VeraGrid takes the losses of the line another way once a controlled device is there."""
    _hvdc(-8.0)(grid, buses)
    _compensator("STATCOM", "add_statcom", Vset=1.0)(grid, [None, None, None, buses[2]])


def _out_of_service(grid: Any, buses: list[Any]) -> None:
    grid.lines[1].active = False
    grid.add_generator(buses[3], dev.Generator("Off", P=9, vset=1.1, active=False))
    grid.add_load(buses[3], dev.Load("Off", P=9, active=False))
    dead = dev.Bus("Dead", Vnom=33.0, active=False)
    grid.add_bus(dead)
    grid.add_line(dev.Line(buses[3], dead, name="Ld", r=0.1, x=0.2))


def _three_windings(grid: Any, buses: list[Any]) -> None:
    grid.add_transformer3w(dev.Transformer3W(
        name="W", bus1=buses[1], bus2=buses[3], bus3=buses[4], V1=132.0, V2=33.0, V3=11.0,
        r12=0.01, r23=0.01, r31=0.01, x12=0.1, x23=0.12, x31=0.15,
        rate12=40, rate23=20, rate31=20,
    ))


def _reactor(grid: Any, buses: list[Any]) -> None:
    grid.add_series_reactance(dev.SeriesReactance(buses[2], buses[3], name="SR", r=0.001, x=0.05))


def _two_set_points(grid: Any, buses: list[Any]) -> None:
    grid.add_generator(buses[5], dev.Generator("G5b", P=2, vset=1.04))


def _bare_reference(grid: Any, _buses: list[Any]) -> None:
    grid.delete_generator(grid.generators[0])


CHANGES: dict[str, Callable[[Any, list[Any]], None]] = {
    "plain": lambda _grid, _buses: None,
    "zip loads": _zip_loads,
    "exponents": _exponents,
    "conductance": _losses,
    "warm": _warm,
    "vector group": _clock,
    "line between two voltages": _two_voltages,
    "fixed reactive power": _fixed_q,
    "battery": _battery,
    "external reference": _external_reference,
    "external grid that holds a voltage": _external_pv,
    "external grid behind a line": _external_line,
    "external source behind an impedance": _external_source,
    "shunts": _shunts,
    "locked shunt": _regulated(ShuntControlMode.Locked),
    "continuous shunt": _regulated(ShuntControlMode.Continuous, Vset=1.0),
    "stepped shunt": _regulated(
        ShuntControlMode.Discrete, b_steps=np.array([1.0, 2.0, 3.0]), g_steps=np.zeros(3), step=2),
    "statcom": _compensator("STATCOM", "add_statcom", Vset=1.0),
    "statcom of a fixed output": _compensator(
        "STATCOM", "add_statcom", is_controlled=False, Qset=4.0),
    "svc": _compensator("SVC", "add_svc", Vset=1.0),
    "svc of a fixed susceptance": _compensator("SVC", "add_svc", is_controlled=False, Bset=4.0),
    "synchronous compensator": _compensator(
        "SynchronousCompensator", "add_synchronous_compensator", Vset=1.0),
    "current injection": _current,
    "switches": _switches,
    "section with a unit": _held_section,
    "reference without a unit in a section": _empty_reference_section,
    "branch without impedance": _no_impedance,
    "hvdc": _hvdc(8.0),
    "hvdc the other way": _hvdc(-8.0),
    "hvdc beside a statcom": _hvdc_with_statcom,
    "out of service": _out_of_service,
    "three windings": _three_windings,
    "reactor": _reactor,
    "two set points": _two_set_points,
    "reference without a unit": _bare_reference,
}


@pytest.mark.parametrize("name", CHANGES)
def test_the_document_solves_as_the_grid(name: str, tmp_path: Path) -> None:
    _document, gap = _gap(_with(CHANGES[name]), tmp_path)
    assert gap < VOLTS


def _random_grid(seed: int) -> Any:
    """A connected grid nobody chose, with a reference, that has many kinds of device at once."""
    pick = random.Random(seed)
    grid = vg.MultiCircuit()
    base = grid.Sbase = pick.choice([10.0, 50.0, 100.0, 337.0])
    count = pick.randint(4, 12)
    volts = [pick.choice([132.0, 33.0, 11.0]) for _ in range(count)]
    buses = []
    for index in range(count):
        name = pick.choice([f"B{index}", str(index + 7), f'Sub {index}, "x"', "same"])
        buses.append(dev.Bus(name, Vnom=volts[index]))
        grid.add_bus(buses[-1])
    buses[pick.randrange(count)].is_slack = True

    def join(first: int, second: int, active: bool) -> None:
        ends = (buses[first], buses[second])
        if volts[first] == volts[second] and pick.random() < 0.8:
            line = dev.Line(
                *ends, r=pick.uniform(0, 0.02), x=pick.uniform(0.02, 0.1), b=pick.uniform(0, 0.05),
                active=active,
            )
            grid.add_line(_set(line, temp_oper=pick.choice([20.0, 60.0]), G=pick.choice([0, 0.003])))
        else:
            grid.add_transformer2w(dev.Transformer2W(
                *ends, HV=volts[first] * pick.choice([1, 1.04, 0.97]),
                LV=volts[second] * pick.choice([1, 1.05]),
                nominal_power=pick.choice([0.001, base, 2 * base]), r=pick.uniform(0, 0.02),
                x=pick.uniform(0.03, 0.12), b=-0.001, tap_module=pick.choice([1, 1.02, 0.98]),
                tap_phase=pick.choice([0, 0.03]), active=active,
            ))

    def on() -> bool:
        return pick.random() > 0.12

    for index in range(1, count):
        join(pick.randrange(index), index, True)
    for _ in range(count // 2):
        join(*pick.sample(range(count), 2), pick.random() > 0.3)
    if pick.random() < 0.5:
        first, second = pick.sample(range(count), 2)
        if volts[first] == volts[second]:
            grid.add_switch(dev.Switch(buses[first], buses[second], active=pick.random() < 0.7))
    elif pick.random() < 0.6:
        first, second = pick.sample(range(count), 2)
        grid.add_hvdc(dev.HvdcLine(
            buses[first], buses[second], Pset=pick.uniform(-0.1, 0.1) * base, r=0.1,
            Vset_f=1.01, Vset_t=1.0))

    def held() -> float:
        return pick.uniform(1.0, 1.01)

    for bus in buses:
        if pick.random() < 0.7:
            load = dev.Load(
                P=pick.uniform(-0.02, 0.1) * base, Q=pick.uniform(-0.03, 0.05) * base, active=on())
            if pick.random() < 0.4:
                _set(load, **{part: pick.uniform(-0.02, 0.02) * base for part in ("Ir", "Ii", "G", "B")})
            grid.add_load(bus, load)
        for _ in range(pick.choice([0, 0, 1, 2])):
            unit = dev.Generator(
                P=pick.uniform(0, 0.12) * base, Q=0.01 * base, vset=held(), Qmin=-base, Qmax=base,
                active=on())
            if pick.random() < 0.2:
                unit.control_mode = GeneratorControlMode.Q
            grid.add_generator(bus, unit)
        kind = pick.random()
        if kind < 0.1:
            grid.add_battery(bus, dev.Battery(P=0.02 * base, vset=held()))
        elif kind < 0.2:
            grid.add_static_generator(bus, dev.StaticGenerator(P=0.03 * base, active=on()))
        elif kind < 0.3:
            grid.add_shunt(bus, dev.Shunt(G=0.001 * base, B=0.03 * base, active=on()))
        elif kind < 0.35:
            grid.add_external_grid(bus, dev.ExternalGrid(
                mode=pick.choice([ExternalGridMode.PQ, ExternalGridMode.PV]), Vm=held(),
                P=0.02 * base, Q=0.01 * base))
        elif kind < 0.4:
            grid.add_statcom(bus, _set(dev.STATCOM(), Vset=held()))
    return grid


@pytest.mark.parametrize("seed", range(40))
def test_a_grid_nobody_chose_solves_the_same(seed: int, tmp_path: Path) -> None:
    _document, gap = _gap(_random_grid(seed), tmp_path)
    assert gap < VOLTS


@pytest.mark.parametrize(
    "name", ["case89pegase.m", "pglib_opf_case24_ieee_rts.m", "RTS-GMLC.RAW", "case_ACTIVSg200.m"])
def test_a_published_case_solves_the_same(name: str, tmp_path: Path) -> None:
    _document, gap = _gap(vg.open_file(str(CASES / name)), tmp_path)
    assert gap < VOLTS


# Values


def test_buses_have_keys_areas_and_limits() -> None:
    grid, buses = _grid()
    west, ninth = dev.Area("West"), dev.Zone("Z", code="9")
    grid.add_area(west)
    grid.add_zone(ninth)
    _set(buses[1], area=west, zone=ninth, Vmin=0.94, Vmax=1.06, code="40", Vm0=1.01, Va0=0.1)
    buses[2].name = "7"
    buses[4].name = "7"
    document = document_from_grid(grid, "named")
    assert document.name == "named"
    assert document.base_mva == BASE
    assert [bus.number for bus in document.buses] == [1, 40, 7, 2, 3, 4]
    south = document.buses[1]
    assert (south.key, south.area, south.zone) == ("bus:40", 1, 9)
    assert (south.v_min_pu, south.v_max_pu, south.v_pu) == (0.94, 1.06, 1.01)
    assert south.angle_deg == pytest.approx(math.degrees(0.1))
    assert document.buses[0].area is None
    assert [bus.type for bus in document.buses] == ["ref", "pq", "pq", "pq", "pq", "pv"]
    assert "bus:1 is North" in _only(document, "These buses have no number")
    assert "1 is West" in _only(document, "VeraGrid names these areas")


def test_parallel_circuits_and_ratings() -> None:
    grid, _buses = _grid()
    document = document_from_grid(grid, "case")
    first, second = document.lines[:2]
    assert (first.key, second.key) == ("branch:1-2-1", "branch:1-2-2")
    assert (first.r_pu, first.x_pu, first.b_pu, first.rate_a_mva) == (0.01, 0.08, 0.04, 90.0)
    assert second.x_pu == 0.09
    # 6.28 rad either way is no limit.
    assert first.angle_min_deg is None and first.angle_max_deg is None


def test_a_transformer_is_on_its_own_rating_and_first_winding() -> None:
    grid, _buses = _grid()
    transformer = document_from_grid(grid, "case").transformers[0]
    # Per unit of 34.5 kV on 50 MVA in VeraGrid; of 138 kV on 60 MVA here.
    onto = (34.5 / 33.0) ** 2 / (138.0 / 132.0) ** 2 * 60.0 / BASE
    assert transformer.x_pu == pytest.approx(0.09 * onto, rel=1e-12)
    assert transformer.b_pu == pytest.approx(-0.002 / onto, rel=1e-12)
    assert transformer.rate_mva == 60.0
    assert (transformer.vn_from_kv, transformer.vn_to_kv) == pytest.approx((138.0, 34.5))
    assert transformer.tap == 1.03
    assert transformer.shift_deg == pytest.approx(math.degrees(0.05))


def test_a_vector_group_is_a_phase_shift() -> None:
    plain = document_from_grid(_grid()[0], "case").transformers[1]
    turned = document_from_grid(_with(_clock), "case").transformers[1]
    assert plain.shift_deg == 0.0
    assert abs(turned.shift_deg) == pytest.approx(30.0)


def test_a_warm_conductor_has_the_resistance_veragrid_solves_with() -> None:
    grid = _with(_warm)
    line = grid.lines[0]
    document = document_from_grid(grid, "case")
    warm = 0.01 * (1.0 + line.alpha * (70.0 - line.temp_base))
    assert document.lines[0].r_pu == pytest.approx(warm, rel=1e-12)
    assert document.ext["veragrid"]["lines"]["branch:1-2-1"]["R"] == 0.01
    assert "branch:1-2-1" in _only(document, "The resistance of these branches")


def test_a_load_has_the_shares_of_its_parts() -> None:
    document = document_from_grid(_with(_zip_loads), "case")
    loads = {load.key: load for load in document.loads}
    mixed = loads["load:4-1"]
    # P 3 + 2 + 1; Q 1 - Ii - B = 1 + 1 + 0.5.
    assert (mixed.p_mw, mixed.q_mvar) == (6.0, 2.5)
    assert mixed.zip is not None
    assert mixed.zip.p == pytest.approx([1 / 6, 2 / 6, 3 / 6])
    assert mixed.zip.q == pytest.approx([0.5 / 2.5, 1 / 2.5, 1 / 2.5])
    # The reactive parts of the second one add to nothing, so it is three loads.
    parts = [loads[f"load:4-{number}"] for number in (2, 3, 4)]
    assert sum(part.p_mw or 0.0 for part in parts) == pytest.approx(6.0)
    assert sum(part.q_mvar or 0.0 for part in parts) == pytest.approx(0.0)
    assert "Zc is load:4-2, load:4-3, load:4-4" in _only(document, "The constant power, current")
    kilowatts = loads["load:4-5"]
    assert (kilowatts.p_mw, kilowatts.q_mvar) == (3.5, 1.0)


def test_an_exponent_the_case_cannot_hold_is_said() -> None:
    grid, buses = _grid()
    load = _set(dev.Load("E", P=9, Q=4), load_model=LoadModelType.EXPONENTIAL, alpha=1.3, beta=2.0)
    grid.add_load(buses[3], load)
    document = document_from_grid(grid, "case")
    assert "load:4-1 (P by 1.3, Q by 2)" in _only(document, "These loads follow a power")
    assert document.ext["veragrid"]["loads"]["load:4-1"]["alpha"] == 1.3


def test_a_generator_has_its_limits_costs_and_machine() -> None:
    grid, _buses = _grid()
    _set(
        grid.generators[1], Cost2=0.02, Cost=30.0, Cost0=5.0, startup_cost=100.0,
        shutdown_cost=40.0, min_time_up=3.0, min_time_down=2.0, ramp_up=120.0, X1=0.25, R1=0.01,
    )
    document = document_from_grid(grid, "case")
    bare, unit = document.generators
    assert (unit.p_mw, unit.v_set_pu, unit.q_min_mvar, unit.q_max_mvar) == (20.0, 1.01, -20.0, 25.0)
    assert unit.mbase_mva == 40.0
    # From the system's 50 MVA to the machine's 40.
    assert unit.x_source_pu == pytest.approx(0.25 * 40.0 / BASE)
    assert unit.r_source_pu == pytest.approx(0.01 * 40.0 / BASE)
    assert unit.op is not None and unit.op.cost is not None
    assert (unit.op.p_min_mw, unit.op.p_max_mw) == (5.0, 35.0)
    assert unit.op.ramp_up_mw_per_min == 2.0
    assert unit.op.ramp_down_mw_per_min is None
    assert (unit.op.min_up_h, unit.op.min_down_h) == (3.0, 2.0)
    assert unit.op.cost.coefficients == [0.02, 30.0, 5.0]
    assert (unit.op.cost.startup_usd, unit.op.cost.shutdown_usd) == (100.0, 40.0)
    # VeraGrid's 9999 is no limit, and nobody gave the other unit a reactance.
    assert bare.q_min_mvar is None and bare.q_max_mvar is None
    assert bare.x_source_pu is None


def test_a_unit_in_kilowatts() -> None:
    grid, _buses = _grid()
    _set(
        grid.generators[1], use_kw=True, P=20000.0, Qmin=-9000.0, Qmax=8000.0, Pmin=0.0,
        Pmax=9000.0, Snom=9500.0, Cost=30000.0, Cost2=20000.0,
    )
    unit = document_from_grid(grid, "case").generators[1]
    assert (unit.p_mw, unit.q_min_mvar, unit.q_max_mvar, unit.mbase_mva) == (20.0, -9.0, 8.0, 9.5)
    assert unit.op is not None and unit.op.cost is not None
    assert unit.op.p_max_mw == 9.0
    assert unit.op.cost.coefficients == pytest.approx([0.02, 30.0, 0.0])


def test_a_unit_of_fixed_reactive_power_says_its_range() -> None:
    document = document_from_grid(_with(_fixed_q), "case")
    unit = next(unit for unit in document.generators if unit.key == "gen:4-1")
    assert (unit.q_mvar, unit.q_min_mvar, unit.q_max_mvar, unit.v_set_pu) == (2.0, 2.0, 2.0, None)
    assert "gen:4-1" in _only(document, "These units have a fixed reactive output")
    assert document.ext["veragrid"]["generators"]["gen:4-1"]["Qmax"] == 9999.0


def test_a_battery_keeps_its_energy() -> None:
    document = document_from_grid(_with(_battery), "case")
    held = document.ext["veragrid"]["generators"]["gen:4-1"]
    assert held["Enom"] == 20.0
    assert {"soc_0", "min_soc", "max_soc", "charge_efficiency", "discharge_efficiency"} <= set(held)
    assert "gen:4-1" in _only(document, "The case holds these batteries")


def test_a_stepped_shunt_keeps_its_steps() -> None:
    document = document_from_grid(_with(CHANGES["stepped shunt"]), "case")
    shunt = document.shunts[0]
    assert shunt.b_mvar == 3.0
    assert document.ext["veragrid"]["shunts"][shunt.key]["b_steps"] == [1.0, 2.0, 3.0]
    assert shunt.key in _only(document, "These shunts are switched or regulated")


def test_switches_join_and_open() -> None:
    document = document_from_grid(_with(_switches), "case")
    assert len(document.buses) == 6
    assert "bus:4 is also Section (through SW1)" in _only(document, "Closed switches")
    assert "Switch SW2" in _only(document, "These switches are open")
    # The line of the section is a second circuit of the bus the section became.
    assert {"branch:3-4-1", "branch:4-3-2"} <= {line.key for line in document.lines}
    assert document.ext["veragrid"]["joined"]["bus:4"]["buses"][0]["name"] == "Section"


def test_an_hvdc_line_is_two_units() -> None:
    document = document_from_grid(_with(_hvdc(8.0)), "case")
    units = {unit.key: unit for unit in document.generators}
    loss = 2.0 * (8.0 / 132.0) ** 2
    assert units["gen:2-1"].p_mw == -8.0
    assert units["gen:4-1"].p_mw == pytest.approx(8.0 - loss)
    assert (units["gen:2-1"].v_set_pu, units["gen:4-1"].v_set_pu) == (1.0, 1.01)
    held = document.ext["veragrid"]["hvdc_lines"]["gen:2-1"]
    assert (held["name"], held["other_end"], held["r"]) == ("DC", "gen:4-1", 2.0)
    assert "DC is gen:2-1 and gen:4-1" in _only(document, "The case has no HVDC line")


def test_the_power_veragrid_loses_behind_a_switch_is_said(tmp_path: Path) -> None:
    """An HVDC line at a bus that a switch joins to another: VeraGrid's plain power flow drops
    its power there. On the bus that is left, the same line gives what the case has."""
    grid, buses = _grid()
    section = dev.Bus("Section", Vnom=33.0)
    grid.add_bus(section)
    grid.add_switch(dev.Switch(buses[3], section, name="SW"))
    link = dev.HvdcLine(buses[1], section, name="DC", Pset=8.0, r=2.0, Vset_f=1.0, Vset_t=1.01)
    grid.add_hvdc(link)
    document, gap = _gap(grid, tmp_path)
    assert gap > VOLTS
    assert any("DC at Section" in note for note in document.notes)
    link.bus_to = buses[3]
    moved, gap = _gap(grid, tmp_path)
    assert gap < VOLTS
    assert moved.generators == document.generators


def test_three_windings_meet_at_a_bus_of_the_case() -> None:
    document = document_from_grid(_with(_three_windings), "case")
    assert len(document.buses) == 7
    assert len(document.transformers) == 6
    assert "W meets at bus:7" in _only(document, "The case has no transformer of three windings")
    assert document.ext["veragrid"]["star_transformers"]["bus:7"]["name"] == "W"


def test_out_of_service_stays_out_of_service() -> None:
    document = document_from_grid(_with(_out_of_service), "case")
    assert [line.in_service for line in document.lines[:2]] == [True, False]
    assert not document.buses[6].in_service
    assert [unit.in_service for unit in document.generators if unit.bus == 4] == [False]
    assert [load.in_service for load in document.loads if load.bus == 4] == [False]


def test_a_part_without_a_reference_gets_the_one_veragrid_takes(tmp_path: Path) -> None:
    grid, buses = _grid()
    buses[0].is_slack = False
    grid.transformers2w[0].tap_phase = 0.0
    grid.add_battery(buses[3], dev.Battery("B", P=30, vset=1.0))
    alone = dev.Bus("Alone", Vnom=20.0)
    grid.add_bus(alone)
    grid.add_load(alone, dev.Load("Dark", P=1.0))
    document, gap = _gap(grid, tmp_path)
    assert gap < VOLTS
    assert [bus.key for bus in document.buses if bus.type == "ref"] == ["bus:4"]
    assert "bus:4 for the part of bus:1 (6 buses)" in _only(document, "No bus of these parts of the network is marked")
    assert "bus:7 (1 bus)" in _only(document, "No bus of these parts of the network is a reference")


def test_what_a_control_moves_is_said_and_equal_without_it(tmp_path: Path) -> None:
    grid, buses = _grid()
    _set(
        grid.transformers2w[2], tap_module_control_mode=TapModuleControl.Vm,
        regulation_bus=buses[4], vset=1.0,
    )
    remote = dev.Generator("R", P=4, vset=1.0)
    grid.add_generator(buses[3], remote)
    remote.control_bus = buses[2]
    fixed = vg.PowerFlowOptions(
        control_taps_modules=False, control_taps_phase=False, control_remote_voltage=False)
    document, gap = _gap(grid, tmp_path, fixed)
    assert gap < VOLTS
    assert "branch:4-5-1 (Vm)" in _only(document, "These transformers move their ratio")
    held = document.ext["veragrid"]["transformers"]["branch:4-5-1"]
    assert (held["regulation_bus"], held["vset"]) == ("bus:5", 1.0)
    assert "R holds bus:3" in _only(document, "These devices hold the voltage of another bus")


def test_the_direct_current_side_is_kept_aside(tmp_path: Path) -> None:
    grid, _buses = _grid()
    poles = [dev.Bus(f"DC{pole}", Vnom=100.0, is_dc=True) for pole in range(2)]
    for pole in poles:
        grid.add_bus(pole)
    grid.add_dc_line(dev.DcLine(*poles, name="Cable", r=0.01))
    document, gap = _gap(grid, tmp_path)
    assert gap < VOLTS
    assert len(document.buses) == 6
    assert "Cable" in _only(document, "The case holds the AC network only. These DC lines")
    assert document.ext["veragrid"]["not_held"]["DC line"][0]["R"] == 0.01


# Series, lists and files


def _with_series() -> Any:
    import pandas as pd

    grid, buses = _grid()
    grid.time_profile = pd.date_range("2026-01-01", periods=4, freq="30min")
    grid.ensure_profiles_exist()
    first, second = grid.loads
    first.P_prof = np.array([15.0, 7.5, 30.0, 0.0])
    first.Q_prof = np.array([5.0, 2.5, 10.0, 0.0])
    second.P_prof = np.array([6.0, 7.0, 6.0, 6.0])
    second.Q_prof = np.array([2.0, 2.0, 2.0, 2.0])
    switched = dev.Load("Shift", P=2, Q=1)
    grid.add_load(buses[3], switched)
    switched.active_prof = np.array([True, False, True, True])
    grid.generators[1].P_prof = np.array([20.0, 10.0, 5.0, 0.0])
    grid.add_vm_measurement(dev.VmMeasurement(1.0, 0.01, buses[2]))
    return grid


def test_profiles_of_loads_are_factors_and_the_others_are_kept() -> None:
    document = document_from_grid(_with_series(), "case")
    assert document.series is not None
    assert document.series.start == "2026-01-01T00:00:00"
    profiles = {profile.applies_to: profile for profile in document.series.load}
    assert set(profiles) == {"load:3-1", "load:4-1"}
    assert profiles["load:3-1"].factors == [1.0, 0.5, 2.0, 0.0]
    assert profiles["load:3-1"].resolution_s == 1800.0
    assert profiles["load:4-1"].factors == [1.0, 0.0, 1.0, 1.0]
    held = document.ext["veragrid"]
    # P and Q of this one do not move together.
    assert "load:5-1" in _only(document, "The profiles of these loads cannot be one factor")
    assert "P_prof" in held["loads"]["load:5-1"]
    assert "P_prof" in held["generators"]["gen:6-1"]
    assert "P of G5" in _only(document, "The case has a profile for the power of a load only")
    assert held["time"][1] == "2026-01-01T00:30:00"


def test_a_list_without_a_place_is_kept_whole() -> None:
    document = document_from_grid(_with_series(), "case")
    measured = document.ext["veragrid"]["other"]["Vm Measurement"]
    assert (measured[0]["value"], measured[0]["sigma"], measured[0]["device"]) == (1.0, 0.01, "bus:3")
    assert "Vm Measurement (1)" in _only(document, "The case has no place for these lists")


def test_a_saved_grid_reads_as_the_grid(tmp_path: Path) -> None:
    grid = _with_series()
    path = tmp_path / "my grid.veragrid"
    vg.save_file(grid, str(path))
    document = document_from_grid(grid, "my grid")
    read = read_veragrid_file(path)
    assert read.source is not None
    assert (read.source.format, read.source.files) == ("veragrid", ["my grid.veragrid"])
    assert len(read.source.sha256[0]) == 64
    assert read.name == "my grid"
    for part in ("buses", "lines", "transformers", "generators", "loads", "shunts", "series", "notes"):
        assert getattr(read, part) == getattr(document, part), part


def test_a_file_that_is_no_grid_is_refused(tmp_path: Path) -> None:
    broken = tmp_path / "broken.veragrid"
    broken.write_bytes(b"not a grid")
    with pytest.raises(CaseDocumentError, match=r"could not open broken\.veragrid"):
        read_veragrid_file(broken)
    with pytest.raises(CaseDocumentError, match=r"absent\.veragrid cannot be read"):
        read_veragrid_file(tmp_path / "absent.veragrid")


def test_an_empty_grid_says_so() -> None:
    document = document_from_grid(vg.MultiCircuit(), "nothing")
    assert document.buses == []
    assert document.notes == ["The VeraGrid grid has no AC bus, so the case is empty."]


def test_reading_leaves_the_grid_as_it_was() -> None:
    grid = _with(_zip_loads)
    before = vg.power_flow(grid).voltage
    first = document_from_grid(grid, "case")
    assert document_from_grid(grid, "case") == first
    assert np.array_equal(vg.power_flow(grid).voltage, before)
