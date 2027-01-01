"""Reading a pandapower network into the case document, held to pandapower's own solution.

``_hold`` is the proof most tests use: the network and the one ``build_network`` makes from its
document are both solved by ``runpp``, and every voltage, angle and branch flow is compared. A
branch flow is taken where the branch meets its bus: with the charging of a transformer and
what the branch loses to earth, which ``build_network`` puts at the bus as shunts.
"""

from __future__ import annotations

import copy
import json
import math
import random
from collections import defaultdict
from pathlib import Path
from typing import Any

import pytest

from tensa.engines.case_doc import CaseDocument, CaseDocumentError, validate_case_document
from tensa.engines.costs import convex_segments
from tensa.engines.doc_raw import on_system_base

pp = pytest.importorskip("pandapower")

import pandapower.networks as networks  # noqa: E402
from pandapower.toolbox import nets_equal  # noqa: E402

from tensa.engines.pandapower.network import build_network  # noqa: E402
from tensa.engines.pandapower.read import document_from_network, read_pandapower_file  # noqa: E402

pytestmark = [
    pytest.mark.filterwarnings("ignore::DeprecationWarning"),
    pytest.mark.filterwarnings("ignore::FutureWarning"),
]

_SIDES = {
    "line": ("from", "to"),
    "impedance": ("from", "to"),
    "trafo": ("hv", "lv"),
    "trafo3w": ("hv", "mv", "lv"),
}


def _elements(document: CaseDocument, table: str) -> dict[int, list[str]]:
    """The keys each element of a table became."""
    held = document.ext["pandapower"]["elements"].get(table, {})
    return {int(index): item["keys"] for index, item in held.items()}


def _checked(document: CaseDocument) -> CaseDocument:
    """The document, once it has been written as JSON, read back and found sound."""
    text = document.model_dump_json(by_alias=True)
    assert validate_case_document(json.loads(text)) == document
    return document


def _power(row: Any, side: str = "") -> complex:
    names = (f"p_{side}_mw", f"q_{side}_mvar") if side else ("p_mw", "q_mvar")
    p, q = (float(row[name]) for name in names)
    return complex(0.0 if math.isnan(p) else p, 0.0 if math.isnan(q) else q)


def _hold(net: Any, **options: Any) -> CaseDocument:
    """Hold the document of ``net`` to pandapower's solution, and give it back."""
    before = copy.deepcopy(net)
    document = _checked(document_from_network(net, "case"))
    assert nets_equal(before, net)
    solved = copy.deepcopy(net)
    pp.runpp(solved, **options)
    built = build_network(document)
    pp.runpp(built.net, **options)

    kept = {
        index: int(keys[0].removeprefix("bus:"))
        for index, keys in _elements(document, "bus").items()
    }
    assert set(kept) == set(solved.bus.index)
    for index, number in kept.items():
        want, have = solved.res_bus.loc[index], built.net.res_bus.loc[number]
        assert have.vm_pu == pytest.approx(want.vm_pu, abs=1e-6, nan_ok=True), (
            f"voltage of bus {index}"
        )
        turned = (have.va_degree - want.va_degree + 180.0) % 360.0 - 180.0
        assert turned == pytest.approx(0.0, abs=1e-6) or math.isnan(want.va_degree), (
            f"angle of bus {index}"
        )

    rows = {row.key: row for row in built.branches}
    charging = defaultdict(list)
    for place, shunt in built.net.shunt.iterrows():
        charging[shunt["name"]].append(place)
    for table, sides in _SIDES.items():
        for index, keys in _elements(document, table).items():
            want_at: dict[int, complex] = defaultdict(complex)
            have_at: dict[int, complex] = defaultdict(complex)
            for side in sides:
                at = kept[int(solved[table].at[index, f"{side}_bus"])]
                want_at[at] += _power(solved[f"res_{table}"].loc[index], side)
            for key in keys:
                shunts = charging[f"{key} charging"]
                if key in rows:
                    row = rows[key]
                    flow = built.net[f"res_{row.table}"].loc[row.index]
                    ends = ("from", "to") if row.table == "line" else ("hv", "lv")
                    for number, side in zip((row.from_bus, row.to_bus), ends, strict=True):
                        have_at[number] += _power(flow, side)
                elif key in built.shunts:
                    shunts = [built.shunts[key]]
                for place in shunts:
                    have_at[int(built.net.shunt.at[place, "bus"])] += _power(
                        built.net.res_shunt.loc[place]
                    )
            for number, want in want_at.items():
                assert have_at[number] == pytest.approx(want, abs=1e-4), (
                    f"flow of {table} {index} at {number}"
                )
    return document


def _said(document: CaseDocument, *parts: str) -> bool:
    """Whether one note has every one of ``parts``."""
    return any(all(part in note for part in parts) for note in document.notes)


def _two_level(sn_mva: float = 37.0, f_hz: float = 60.0) -> Any:
    """A 110 kV line and an empty 20 kV bus: 0 (the grid), 5 and 9."""
    net = pp.create_empty_network(sn_mva=sn_mva, f_hz=f_hz)
    for index, kv, name in ((0, 110.0, "Süd"), (5, 110.0, "Mitte 'A'"), (9, 20.0, "")):
        pp.create_bus(net, kv, index=index, name=name)
    pp.create_ext_grid(net, 0, vm_pu=1.02, va_degree=12.0)
    _line(net, 0, 5)
    pp.create_load(net, 9, 9.0, 3.0)
    return net


def _line(net: Any, start: int, end: int, **more: Any) -> int:
    values: dict[str, Any] = {
        "length_km": 11.0, "r_ohm_per_km": 0.06, "x_ohm_per_km": 0.4,
        "c_nf_per_km": 9.0, "max_i_ka": 0.5, **more,
    }  # fmt: skip
    return int(pp.create_line_from_parameters(net, start, end, **values))


def _trafo(net: Any, high: int = 5, low: int = 9, **more: Any) -> int:
    values: dict[str, Any] = {
        "sn_mva": 40.0, "vn_hv_kv": 112.0, "vn_lv_kv": 20.5, "vk_percent": 11.0,
        "vkr_percent": 0.4, "pfe_kw": 30.0, "i0_percent": 0.3, **more,
    }  # fmt: skip
    return int(pp.create_transformer_from_parameters(net, high, low, **values))


def _trafo3w(net: Any, high: int, middle: int, low: int, **more: Any) -> int:
    values: dict[str, Any] = {
        "vn_hv_kv": 110.0, "vn_mv_kv": 20.0, "vn_lv_kv": 10.2,
        "sn_hv_mva": 40.0, "sn_mv_mva": 30.0, "sn_lv_mva": 15.0,
        "vk_hv_percent": 10.0, "vk_mv_percent": 11.0, "vk_lv_percent": 12.0,
        "vkr_hv_percent": 0.3, "vkr_mv_percent": 0.31, "vkr_lv_percent": 0.32,
        "pfe_kw": 30.0, "i0_percent": 0.1, "shift_mv_degree": 150.0, "shift_lv_degree": 30.0, **more,
    }  # fmt: skip
    return int(pp.create_transformer3w_from_parameters(net, high, middle, low, **values))


@pytest.mark.parametrize(
    "name",
    [
        "case5", "case14", "case24_ieee_rts", "case_ieee30", "case39", "case89pegase", "case118",
        "case145", "case300", "iceland", "GBreducednetwork", "example_simple", "example_multivoltage",
        "mv_oberrhein", "create_cigre_network_hv", "create_cigre_network_mv", "create_cigre_network_lv",
        "create_kerber_landnetz_freileitung_1", "ieee_european_lv_asymmetric",
        "four_loads_with_branches_out", "simple_mv_open_ring_net",
        "create_synthetic_voltage_control_lv_network",
    ],
)  # fmt: skip
def test_networks_of_pandapower_solve_the_same(name: str) -> None:
    net = getattr(networks, name)()
    document = _hold(net)
    assert document.base_mva == net.sn_mva
    assert document.freq_hz == net.f_hz


def _random_network(seed: int) -> Any:
    """A meshed network on two or three voltages, with parts out of service and switched off."""
    draw = random.Random(seed)
    net = pp.create_empty_network(
        sn_mva=draw.choice([1.0, 37.5, 100.0, 250.0]), f_hz=draw.choice([50.0, 60.0])
    )
    numbers = draw.sample(range(400), 24)
    high, low, spare = numbers[:12], numbers[12:20], numbers[20:]
    for number in high:
        pp.create_bus(net, 110.0, index=number, name=draw.choice(["", f"HV {number}", "same"]))
    for number in low + spare:
        pp.create_bus(net, 20.0, index=number, name=f"MV/{number}")
    pp.create_ext_grid(net, high[0], vm_pu=1.01, va_degree=draw.uniform(-40.0, 40.0))
    if draw.random() < 0.5:
        pp.create_gen(net, high[4], 6.0, vm_pu=1.0, slack=True)
    for place, number in enumerate(high):
        end = high[(place + 1) % len(high)]
        _line(net, number, end, length_km=draw.uniform(2, 20), parallel=draw.choice([1, 1, 2, 3]),
              g_us_per_km=draw.choice([0.0, 0.4]), df=draw.choice([1.0, 0.8]))  # fmt: skip
    for _ in range(5):
        _line(
            net,
            *draw.sample(high, 2),
            length_km=draw.uniform(2, 20),
            in_service=draw.random() < 0.7,
        )
    for number in low:
        _trafo(
            net, draw.choice(high), number,
            shift_degree=draw.choice([0.0, 0.0, 150.0]) if number == low[0] else 0.0,
            parallel=draw.choice([1, 2]), tap_side=draw.choice(["hv", "lv"]), tap_neutral=0,
            tap_pos=draw.randint(-4, 4), tap_min=-9, tap_max=9,
            tap_step_percent=1.25, tap_step_degree=draw.choice([0.0, 60.0]), tap_changer_type="Ratio",
        )  # fmt: skip
        pp.create_load(net, number, draw.uniform(1, 8), draw.uniform(-1, 3), scaling=draw.choice([1.0, 0.6]),
                       in_service=draw.random() < 0.9)  # fmt: skip
        if draw.random() < 0.5:
            pp.create_sgen(net, number, draw.uniform(0, 5), draw.uniform(-1, 1), scaling=0.9)
        if draw.random() < 0.3:
            pp.create_shunt(net, number, draw.uniform(-2, 1), 0.01, vn_kv=draw.choice([20.0, 21.0]))
    cables = [
        _line(
            net,
            *draw.sample(low[1:], 2),
            length_km=draw.uniform(1, 6),
            c_nf_per_km=250.0,
            r_ohm_per_km=0.2,
        )
        for _ in range(4)
    ]
    for number in draw.sample(high[5:], 3):
        pp.create_gen(net, number, draw.uniform(2, 12), vm_pu=1.0, scaling=draw.choice([1.0, 0.7]),
                      in_service=draw.random() < 0.8, min_q_mvar=-20.0, max_q_mvar=20.0)  # fmt: skip
        pp.create_sgen(net, number, 1.0, 0.4)
    # A spare bus joined by a switch, one behind an open one, one out of service, one alone.
    pp.create_switch(net, low[1], spare[0], "b", closed=True)
    pp.create_load(net, spare[0], 1.0, 0.2)
    pp.create_switch(net, low[2], spare[1], "b", closed=False)
    _line(net, low[3], spare[2], length_km=3.0, c_nf_per_km=250.0)
    net.bus.at[spare[2], "in_service"] = False
    for cable in draw.sample(cables, 2):
        side = draw.choice(["from_bus", "to_bus"])
        pp.create_switch(net, int(net.line.at[cable, side]), cable, "l", closed=draw.random() < 0.3)
    return net


@pytest.mark.parametrize("seed", range(12))
def test_random_networks_solve_the_same(seed: int) -> None:
    _hold(_random_network(seed))


def test_parallel_circuits_and_ratings_of_lines() -> None:
    net = _two_level()
    _trafo(net)
    second = _line(net, 5, 0, parallel=2, df=0.9, max_i_ka=0.4, g_us_per_km=0.7)
    limited = _line(net, 0, 5, max_i_ka=0.4, max_loading_percent=80.0)
    unrated = _line(net, 0, 5, max_i_ka=99999.0)
    document = _hold(net)
    lines = {line.key: line for line in document.lines}
    assert list(lines) == ["branch:0-5-1", "branch:5-0-2", "branch:0-5-3", "branch:0-5-4"]
    keys = _elements(document, "line")
    double = lines[keys[second][0]]
    z_base = 110.0**2 / 37.0
    assert double.r_pu == pytest.approx(0.06 * 11.0 / 2.0 / z_base)
    assert double.x_pu == pytest.approx(0.4 * 11.0 / 2.0 / z_base)
    assert double.b_pu == pytest.approx(2 * math.pi * 60.0 * 9e-9 * 11.0 * 2.0 * z_base)
    assert double.rate_a_mva == pytest.approx(math.sqrt(3) * 110.0 * 0.4 * 0.9 * 2)
    assert lines[keys[limited][0]].rate_a_mva == pytest.approx(0.8 * math.sqrt(3) * 110.0 * 0.4)
    assert lines[keys[unrated][0]].rate_a_mva is None
    # Leakage to earth has no field in a line: half at each end, 0.7 uS/km over 2 x 11 km.
    ends = [shunt for shunt in document.shunts if shunt.key in keys[second][1:]]
    assert [shunt.bus for shunt in ends] == [5, 0]
    assert [shunt.g_mw for shunt in ends] == pytest.approx([0.7e-6 * 22.0 * 110.0**2 / 2.0] * 2)
    assert _said(document, "loses to earth", "branch:5-0-2")


def test_a_transformer_is_on_its_own_rating() -> None:
    net = _two_level()
    _trafo(
        net,
        vn_hv_kv=110.0,
        vn_lv_kv=20.0,
        pfe_kw=0.0,
        i0_percent=0.0,
        parallel=2,
        shift_degree=150.0,
    )
    [record] = _hold(net).transformers
    assert (record.from_bus, record.to_bus) == (5, 9)
    assert record.rate_mva == record.rate_a_mva == 80.0
    assert (record.vn_from_kv, record.vn_to_kv) == (110.0, 20.0)
    assert record.r_pu == pytest.approx(0.004)
    assert record.x_pu == pytest.approx(math.sqrt(0.11**2 - 0.004**2))
    assert (record.b_pu, record.tap, record.shift_deg) == (0.0, 1.0, 150.0)


@pytest.mark.parametrize("side", ["hv", "lv"])
@pytest.mark.parametrize(
    "tap",
    [
        {"tap_changer_type": "Ratio", "tap_step_percent": 1.5, "tap_step_degree": 0.0},
        {"tap_changer_type": "Ratio", "tap_step_percent": 1.5, "tap_step_degree": 60.0},
        {"tap_changer_type": "Symmetrical", "tap_step_percent": 1.5, "tap_step_degree": 90.0},
        {"tap_changer_type": "Ideal", "tap_step_degree": 1.2},
        {"tap_changer_type": "Ideal", "tap_step_percent": 2.0},
    ],
)
def test_tap_changers(side: str, tap: dict[str, Any]) -> None:
    net = _two_level()
    _trafo(net, shift_degree=150.0)
    _trafo(
        net,
        shift_degree=150.0,
        tap_side=side,
        tap_neutral=0,
        tap_pos=-2,
        tap_min=-9,
        tap_max=9,
        **tap,
    )
    document = _hold(net)
    changed = document.transformers[1]
    sign = 1.0 if side == "hv" else -1.0
    if tap["tap_changer_type"] == "Ideal":
        turn = -2 * 1.2 if "tap_step_degree" in tap else math.degrees(2 * math.asin(-0.02))
        assert changed.tap == 1.0
        assert changed.shift_deg == pytest.approx(150.0 + sign * turn)
    elif not tap["tap_step_degree"]:
        assert changed.tap == pytest.approx(0.97**sign)
    assert (changed.vn_from_kv, changed.vn_to_kv) == (112.0, 20.5)


def test_leakage_shared_unevenly_between_the_windings() -> None:
    """Where one transformer of the table says nothing, half is on each of its windings."""
    net = _two_level()
    _trafo(net, leakage_resistance_ratio_hv=0.3, leakage_reactance_ratio_hv=0.7)
    _trafo(net)
    assert net.trafo["leakage_reactance_ratio_hv"].isna().tolist() == [False, True]
    document = document_from_network(net, "case")
    whole = copy.deepcopy(net)
    shares = ["leakage_resistance_ratio_hv", "leakage_reactance_ratio_hv"]
    whole.trafo[shares] = whole.trafo[shares].fillna(0.5)
    assert document.transformers == _hold(whole).transformers


def test_a_tap_position_without_a_model_is_said() -> None:
    net = _two_level()
    _trafo(
        net, tap_side="hv", tap_neutral=0, tap_pos=3, tap_min=-9, tap_max=9, tap_step_percent=1.5
    )
    net.trafo["tap_changer_type"] = None
    document = _hold(net)
    assert document.transformers[0].tap == 1.0
    assert _said(document, "trafo 0", "no type of tap changer")


def _with_tap_table(*positions: int) -> Any:
    net = _two_level()
    for position in positions:
        _trafo(
            net,
            tap_side="hv",
            tap_neutral=0,
            tap_pos=position,
            tap_min=-2,
            tap_max=2,
            tap_changer_type="Tabular",
        )
    net.trafo["tap_dependency_table"] = True
    net.trafo["id_characteristic_table"] = 4
    import pandas as pd

    net["trafo_characteristic_table"] = pd.DataFrame(
        {
            "id_characteristic": [4] * 3,
            "step": [-1, 0, 1],
            "voltage_ratio": [0.98, 1.0, 1.03],
            "angle_deg": [-0.5, 0.0, 0.7],
            "vk_percent": [10.0, 11.0, 12.5],
            "vkr_percent": [0.35, 0.4, 0.45],
        }
    )
    return net


def test_a_table_over_the_tap_position() -> None:
    [record] = _hold(_with_tap_table(1)).transformers
    assert record.tap == pytest.approx(1.03)
    assert record.shift_deg == pytest.approx(0.7)
    [plain] = document_from_network(_with_tap_table(0), "case").transformers
    assert record.r_pu is not None and plain.r_pu is not None
    assert record.r_pu / plain.r_pu == pytest.approx(0.45 / 0.4, rel=1e-3)


def test_transformers_that_share_a_table_keep_their_own_positions() -> None:
    document = document_from_network(_with_tap_table(-1, 1), "case")
    assert [record.tap for record in document.transformers] == pytest.approx([0.98, 1.03])
    assert _said(document, "share the tables", "pandapower gives them all those of one")


def test_a_tap_position_its_table_has_not() -> None:
    document = document_from_network(_with_tap_table(2), "case")
    [record] = document.transformers
    assert (record.tap, record.shift_deg) == (1.0, 0.0)
    assert _said(document, "no row for the position", "trafo 0")


@pytest.mark.parametrize("losses", ["hv", "mv", "lv", "star"])
@pytest.mark.parametrize("star_point", [False, True])
def test_three_winding_transformers(losses: str, star_point: bool) -> None:
    net = _two_level()
    low = pp.create_bus(net, 10.0)
    pp.create_load(net, low, 4.0, 1.0)
    _trafo3w(net, 5, 9, low, name="T3", tap_side="mv", tap_pos=2, tap_neutral=0, tap_step_percent=1.2,
             tap_step_degree=0.0, tap_min=-8, tap_max=8, tap_changer_type="Ratio", tap_at_star_point=star_point)  # fmt: skip
    pp.set_user_pf_options(net, trafo3w_losses=losses)
    document = _hold(net)
    star, *keys = _elements(document, "trafo3w")[0]
    [bus] = [bus for bus in document.buses if bus.key == star]
    assert (bus.name, bus.vn_kv) == ("T3 star point", 110.0)
    assert [record.rate_mva for record in document.transformers] == [40.0, 30.0, 15.0]
    assert [record.key for record in document.transformers] == [
        key for key in keys if key.startswith("branch")
    ]
    assert _said(document, "T3", star, "three transformers")


def test_open_switches_leave_branches_charged_from_the_other_end() -> None:
    net = _two_level()
    other, low = pp.create_bus(net, 20.0), pp.create_bus(net, 10.0)
    _trafo(net, name="closed")
    idle = _trafo(net, name="idle")
    cable = _line(net, 9, other, c_nf_per_km=250.0, name="cable")
    apart = _line(net, 0, 5, name="apart")
    three = _trafo3w(net, 5, 9, low, name="T3", shift_mv_degree=0.0)
    pp.create_switch(net, 9, idle, "t", closed=False)
    pp.create_switch(net, other, cable, "l", closed=False)
    pp.create_switch(net, 0, apart, "l", closed=False)
    pp.create_switch(net, 5, apart, "l", closed=False)
    pp.create_switch(net, low, three, "t3", closed=False)
    document = _hold(net)
    lines = {line.key: line for line in document.lines}
    numbers = {bus.number: bus for bus in document.buses}
    open_line = lines[_elements(document, "line")[cable][0]]
    assert open_line.from_bus == 9 and open_line.in_service
    assert numbers[open_line.to_bus].name == "cable open end"
    assert numbers[open_line.to_bus].vn_kv == 20.0
    assert not lines[_elements(document, "line")[apart][0]].in_service
    assert _said(document, "An open switch", "cable", "idle", "T3")
    assert _said(document, "apart", "out of service")


def test_switches_between_buses() -> None:
    net = _two_level()
    _trafo(net)
    joined, chained, near, apart = (
        pp.create_bus(net, 20.0, name=name) for name in ("J", "K", "near", "apart")
    )
    pp.create_switch(net, 9, joined, "b", closed=True)
    pp.create_switch(net, joined, chained, "b", closed=True)
    pp.create_switch(net, chained, near, "b", closed=True, z_ohm=0.4)
    pp.create_switch(net, 9, apart, "b", closed=False, name="tie")
    loop = _line(net, joined, chained, c_nf_per_km=250.0, g_us_per_km=2.0)
    pp.create_load(net, chained, 2.0, 0.5)
    pp.create_load(net, near, 1.0, 0.5)
    document = _hold(net)
    kept = {index: keys[0] for index, keys in _elements(document, "bus").items()}
    assert kept[9] == kept[joined] == kept[chained] != kept[near]
    assert len(document.buses) == len(net.bus) - 2
    # A line between two buses that are one is what it draws there, a shunt.
    [key] = _elements(document, "line")[loop]
    [shunt] = [shunt for shunt in document.shunts if shunt.key == key]
    assert shunt.g_mw == pytest.approx(2e-6 * 11.0 * 400.0)
    assert shunt.b_mvar == pytest.approx(2 * math.pi * 60.0 * 250e-9 * 11.0 * 400.0)
    [bridge] = [line for line in document.lines if line.from_bus != 0]
    assert bridge.r_pu is not None and bridge.x_pu is not None
    assert bridge.r_pu == pytest.approx(2.0 * bridge.x_pu)
    assert math.hypot(bridge.r_pu, bridge.x_pu) == pytest.approx(0.4 * 37.0 / 400.0)
    assert _said(document, "Closed switches join", "(J)", kept[9])
    assert _said(document, "tie", "apart")
    # What the bus that is no longer there had is kept.
    whole = document.ext["pandapower"]["elements"]["bus"]
    gone = [index for index in (9, joined, chained) if f"bus:{index}" != kept[9]]
    assert all(whole[str(index)]["columns"]["vn_kv"] == 20.0 for index in gone)


def test_a_new_bus_never_takes_the_number_of_a_joined_one() -> None:
    net = _two_level()
    last = pp.create_bus(net, 20.0, index=30)
    pp.create_switch(net, 9, last, "b", closed=True)
    _trafo(net)
    idle = _trafo(net)
    pp.create_switch(net, 5, idle, "t", closed=False)
    document = _hold(net)
    assert max(bus.number for bus in document.buses) == 31


def test_elements_out_of_service() -> None:
    net = _two_level()
    dead = pp.create_bus(net, 20.0, in_service=False)
    alone = pp.create_bus(net, 20.0)
    _trafo(net)
    _trafo(net, in_service=False)
    _trafo(net, low=dead)
    stub = _line(net, 9, dead, c_nf_per_km=250.0, name="stub")
    pp.create_load(net, 9, 5.0, 1.0, in_service=False)
    pp.create_gen(net, 5, 5.0, vm_pu=0.9, in_service=False)
    pp.create_sgen(net, dead, 3.0)
    pp.create_shunt(net, 9, -2.0, in_service=False)
    document = _hold(net)
    buses = {bus.number: bus for bus in document.buses}
    assert (buses[dead].in_service, buses[dead].type) == (False, "isolated")
    assert (buses[alone].in_service, buses[alone].type) == (True, "pq")
    assert buses[5].type == "pq"
    assert [record.in_service for record in document.transformers] == [True, False, True]
    assert [load.in_service for load in document.loads] == [True, False]
    # The core losses of a transformer to a dead bus are not drawn from the live one.
    losses = [key for key in _elements(document, "trafo")[2] if key.startswith("shunt")]
    assert losses and not any(shunt.in_service for shunt in document.shunts if shunt.key in losses)
    [line] = [line for line in document.lines if line.key == _elements(document, "line")[stub][0]]
    assert line.to_bus not in (dead, alone) and line.in_service
    assert _said(document, "stub", "bus that is out of service")


def test_what_is_not_given_stays_absent() -> None:
    net = _two_level()
    _trafo(net)
    pp.create_gen(net, 5, 5.0, vm_pu=1.0)
    document = _checked(document_from_network(net, "case"))
    grid, unit = document.generators
    assert grid.p_mw is None and grid.q_mvar is None
    assert unit.q_mvar is None and unit.q_min_mvar is None and unit.mbase_mva is None
    assert unit.op is None and grid.op is None
    for bus in document.buses:
        assert bus.v_pu is None and bus.v_max_pu is None and bus.zone is None and bus.area is None
    assert document.source is None


def test_the_stored_state_comes_from_the_results() -> None:
    net = _two_level()
    _trafo(net)
    pp.create_gen(net, 5, 5.0, vm_pu=1.0)
    pp.runpp(net)
    document = _hold(net)
    buses = {bus.number: bus for bus in document.buses}
    assert buses[9].v_pu == net.res_bus.vm_pu[9]
    assert buses[9].angle_deg == net.res_bus.va_degree[9]
    assert document.generators[0].p_mw == net.res_ext_grid.p_mw[0]
    assert document.generators[1].q_mvar == net.res_gen.q_mvar[0]


def test_bus_data() -> None:
    net = _two_level()
    _trafo(net)
    net.bus["zone"] = ["4", "north", None]
    net.bus["max_vm_pu"] = [1.1, math.nan, 0.9]
    net.bus["min_vm_pu"] = [0.9, 0.95, 1.1]
    document = _hold(net)
    south, middle, low = document.buses
    assert (south.name, south.zone, south.v_min_pu, south.v_max_pu) == ("Süd", 4, 0.9, 1.1)
    assert (middle.name, middle.zone, middle.v_min_pu, middle.v_max_pu) == (
        "Mitte 'A'",
        None,
        0.95,
        None,
    )
    assert (low.v_min_pu, low.v_max_pu) == (None, None)
    assert _said(document, "lower voltage limit is above", "bus:9")
    held = document.ext["pandapower"]["elements"]["bus"]
    assert held["5"]["columns"]["zone"] == "north"
    assert held["9"]["columns"]["max_vm_pu"] == 0.9


def test_generators_references_first() -> None:
    net = _two_level()
    _trafo(net)
    pp.create_sgen(net, 0, 2.0, 0.5)
    pp.create_gen(net, 0, 3.0, vm_pu=1.02)
    pp.create_gen(net, 5, 7.0, vm_pu=1.01, slack=True, sn_mva=20.0, scaling=0.5,
                  min_q_mvar=-3.0, max_q_mvar=8.0, min_p_mw=1.0, max_p_mw=9.0)  # fmt: skip
    document = _hold(net)
    buses = {bus.number: bus for bus in document.buses}
    assert (buses[0].type, buses[0].angle_deg) == ("ref", 12.0)
    assert (buses[5].type, buses[5].angle_deg) == ("ref", 0.0)
    assert [unit.key for unit in document.generators] == [
        "gen:0-1",
        "gen:5-1",
        "gen:0-2",
        "gen:0-3",
    ]
    unit = document.generators[1]
    assert (unit.p_mw, unit.mbase_mva, unit.v_set_pu) == (3.5, 20.0, 1.01)
    assert (unit.q_min_mvar, unit.q_max_mvar) == (-3.0, 8.0)
    assert unit.op is not None and (unit.op.p_min_mw, unit.op.p_max_mw) == (1.0, 9.0)


def test_a_fixed_unit_beside_one_that_holds_the_voltage() -> None:
    net = _two_level()
    _trafo(net)
    pp.create_gen(net, 5, 5.0, vm_pu=1.03)
    pp.create_sgen(net, 5, 4.0, 1.5, scaling=0.5)
    pp.create_sgen(net, 9, 4.0, 1.5)
    document = _hold(net)
    beside, alone = document.generators[2:]
    assert (beside.p_mw, beside.q_mvar, beside.v_set_pu) == (2.0, 0.75, 1.03)
    assert beside.q_min_mvar == beside.q_max_mvar == 0.75
    assert (alone.v_set_pu, alone.q_min_mvar, alone.q_max_mvar) == (None, None, None)
    assert _said(document, beside.key, "fixed reactive power")


def test_voltage_dependent_loads() -> None:
    net = _two_level()
    _trafo(net)
    net.load["const_z_p_percent"] = 30.0
    net.load["const_i_p_percent"] = 20.0
    net.load["const_z_q_percent"] = 10.0
    net.load["const_i_q_percent"] = 60.0
    net.load["scaling"] = 0.5
    document = _hold(net)
    [load] = document.loads
    assert (load.p_mw, load.q_mvar) == (4.5, 1.5)
    assert load.zip is not None
    assert load.zip.p == pytest.approx([0.3, 0.2, 0.5])
    assert load.zip.q == pytest.approx([0.1, 0.6, 0.3])
    assert not _said(document, "not everything depends")
    pp.create_motor(net, 9, 1.0, 0.8)
    assert _said(
        document_from_network(net, "case"), "bus:9", "not everything depends on the voltage alike"
    )


def test_a_load_of_an_ordinary_network_states_no_dependence() -> None:
    """Every load has the four columns, at zero until somebody sets one."""
    net = _two_level()
    _trafo(net)
    assert not net.load[["const_z_p_percent", "const_i_q_percent"]].to_numpy().any()
    assert {load.zip for load in _hold(net).loads} == {None}


def test_motors_wards_storages_and_loads_by_phase() -> None:
    net = _two_level()
    _trafo(net)
    pp.create_motor(net, 9, 1.2, 0.85, loading_percent=70.0, efficiency_percent=93.0, scaling=0.9)
    pp.create_ward(net, 9, 1.0, 0.2, 0.3, 0.1)
    pp.create_storage(net, 9, 2.0, 10.0, q_mvar=0.4, scaling=0.5, min_p_mw=-5.0, max_p_mw=3.0,
                      min_q_mvar=-1.0, max_q_mvar=2.0)  # fmt: skip
    pp.create_asymmetric_load(net, 9, p_a_mw=0.1, p_b_mw=0.2, p_c_mw=0.4, q_b_mvar=0.3, scaling=0.5)
    pp.create_asymmetric_sgen(net, 9, p_a_mw=0.1, q_c_mvar=0.3)
    document = _hold(net)
    _plain, motor, phases, ward = document.loads
    p = 1.2 / 0.93 * 0.7 * 0.9
    assert (motor.p_mw, motor.q_mvar) == pytest.approx((p, p * math.tan(math.acos(0.85))))
    assert (phases.p_mw, phases.q_mvar) == pytest.approx((0.35, 0.15))
    assert (ward.p_mw, ward.q_mvar) == (1.0, 0.2)
    shunt = document.shunts[-1]
    assert (shunt.g_mw, shunt.b_mvar) == (0.3, -0.1)
    storage = next(
        unit for unit in document.generators if unit.key in _elements(document, "storage")[0]
    )
    assert (storage.p_mw, storage.q_mvar) == (-1.0, -0.2)
    assert (storage.q_min_mvar, storage.q_max_mvar) == (-2.0, 1.0)
    assert storage.op is not None and (storage.op.p_min_mw, storage.op.p_max_mw) == (-3.0, 5.0)
    assert document.ext["pandapower"]["elements"]["storage"]["0"]["columns"]["max_e_mwh"] == 10.0
    for word in ("Motors", "ward 0", "Storages", "each phase"):
        assert _said(document, word)


def test_an_extended_ward_has_a_source_of_its_own() -> None:
    net = _two_level()
    _trafo(net)
    pp.create_xward(net, 9, 0.5, 0.1, 0.2, 0.1, r_ohm=0.05, x_ohm=1.1, vm_pu=1.01)
    pp.create_xward(net, 5, 0.0, 0.0, 0.0, 0.0, r_ohm=0.05, x_ohm=9.0, vm_pu=1.01, in_service=False)
    document = _hold(net)
    keys = _elements(document, "xward")[0]
    [source] = [unit for unit in document.generators if unit.key in keys]
    assert (source.p_mw, source.v_set_pu) == (0.0, 1.01)
    [line] = [line for line in document.lines if line.key in keys]
    assert line.x_pu == pytest.approx(1.1 * 37.0 / 400.0)
    off = _elements(document, "xward")[1]
    assert not any(bus.in_service for bus in document.buses if bus.key in off)


def test_shunts_on_their_own_voltage_and_step() -> None:
    import pandas as pd

    net = _two_level()
    _trafo(net)
    pp.create_shunt(net, 9, -0.7, 0.02, vn_kv=21.0, step=3)
    pp.create_shunt(
        net, 9, 9.0, 9.0, vn_kv=20.0, step=2, step_dependency_table=True, id_characteristic_table=1
    )
    net["shunt_characteristic_table"] = pd.DataFrame(
        {"id_characteristic": [1, 1], "step": [1, 2], "q_mvar": [-0.5, -1.1], "p_mw": [0.01, 0.03]}
    )
    document = _hold(net)
    keys = _elements(document, "shunt")
    held = {shunt.key: shunt for shunt in document.shunts}
    plain, listed = held[keys[0][0]], held[keys[1][0]]
    assert plain.b_mvar == pytest.approx(2.1 * (20.0 / 21.0) ** 2)
    assert plain.g_mw == pytest.approx(0.06 * (20.0 / 21.0) ** 2)
    assert (listed.g_mw, listed.b_mvar) == (0.03, 1.1)


def test_impedances() -> None:
    net = _two_level()
    pp.create_impedance(
        net, 0, 5, 0.01, 0.05, 50.0, gf_pu=0.001, bf_pu=0.02, gt_pu=0.003, bt_pu=0.05
    )
    # As large from either end, at another angle: a phase shifter.
    turned = pp.create_impedance(net, 0, 5, 0.02, 0.05, 50.0, rtf_pu=0.05, xtf_pu=0.02)
    pp.create_impedance(net, 5, 9, 0.02, 0.3, 50.0)
    document = _hold(net)
    shifter = _elements(document, "impedance")[turned][0]
    records = {record.key: record for record in document.transformers}
    assert records[shifter].shift_deg == pytest.approx(
        math.degrees(math.atan2(0.02, 0.05) - math.atan2(0.05, 0.02)) / 2.0
    )
    assert (document.lines[1].r_pu, document.lines[1].x_pu) == pytest.approx((0.0074, 0.037))
    assert document.lines[1].b_pu == pytest.approx(2 * 0.02 * 50.0 / 37.0)


def test_an_impedance_no_branch_has_is_left_out_and_said() -> None:
    net = _two_level()
    _trafo(net)
    pp.create_impedance(net, 0, 5, 0.01, 0.05, 50.0, rtf_pu=0.02, xtf_pu=0.09, name="Ersatz")
    document = _checked(document_from_network(net, "case"))
    assert len(document.lines) == 1
    assert _said(document, "NOT IN THE CASE", "Ersatz")
    assert document.ext["pandapower"]["tables"]["impedance"]["0"]["xtf_pu"] == 0.09


@pytest.mark.parametrize("power", [8.0, -8.0, 0.0])
def test_dc_lines(power: float) -> None:
    net = _two_level()
    _trafo(net)
    pp.create_dcline(net, 0, 5, p_mw=power, loss_percent=2.0, loss_mw=0.3, vm_from_pu=1.02, vm_to_pu=1.01,
                     max_p_mw=50.0, min_q_from_mvar=-9.0, max_q_from_mvar=7.0, name="HVDC")  # fmt: skip
    document = _hold(net)
    keys = _elements(document, "dcline")[0]
    sending, arriving = (unit for unit in document.generators if unit.key in keys)
    assert sending.bus == 0 and arriving.bus == 5
    if power > 0:
        assert (sending.p_mw, arriving.p_mw) == pytest.approx((-8.0, 8.0 * 0.98 - 0.3))
    elif power < 0:
        assert (sending.p_mw, arriving.p_mw) == pytest.approx((8.0 * 0.98 - 0.3, -8.0))
    assert (sending.q_min_mvar, sending.q_max_mvar) == (-9.0, 7.0)
    assert _said(document, "HVDC", *keys)


def test_costs() -> None:
    net = _two_level()
    _trafo(net)
    pp.create_gen(net, 5, 5.0, vm_pu=1.0, min_p_mw=0.0, max_p_mw=20.0)
    pp.create_storage(net, 9, 1.0, 10.0)
    pp.create_poly_cost(
        net, 0, "ext_grid", 5.0, cp0_eur=3.0, cp2_eur_per_mw2=0.1, cq1_eur_per_mvar=1.0
    )
    pp.create_pwl_cost(net, 0, "gen", [[0, 10, 1], [10, 20, 2]])
    pp.create_pwl_cost(net, 0, "storage", [[-2, 0, 1], [0, 3, 4]])
    pp.create_poly_cost(net, 0, "load", 2.0)
    document = _hold(net)
    grid, unit, storage = (unit.op.cost if unit.op else None for unit in document.generators)
    assert grid is not None and grid.coefficients == [0.1, 5.0, 3.0]
    assert unit is not None and unit.points == [[0.0, 0.0], [10.0, 10.0], [20.0, 30.0]]
    assert convex_segments(document.generators[1]) == [(0.0, 10.0, 1.0), (10.0, 20.0, 2.0)]
    # Charging at 3 MW costs 12 an hour, and giving 2 MW saves 2.
    assert storage is not None and storage.points is not None
    slopes = [
        (b[1] - a[1]) / (b[0] - a[0])
        for a, b in zip(storage.points, storage.points[1:], strict=False)
    ]
    assert [point[0] for point in storage.points] == [-3.0, 0.0, 2.0]
    assert slopes == [-4.0, -1.0]
    assert _said(document, "euro")
    assert _said(document, "load 0", "no place")
    assert _said(document, "reactive power", "gen:0-1")


def test_devices_a_case_has_not_are_said_and_kept() -> None:
    net = _two_level()
    _trafo(net, tap_side="hv", tap_neutral=0, tap_pos=0, tap_min=-9, tap_max=9, tap_step_percent=1.5,
           tap_changer_type="Ratio")  # fmt: skip
    pp.create_svc(net, 9, 1.0, -10.0, 1.0, 145.0, name="SVC 1")
    pp.create_measurement(net, "v", "bus", 1.01, 0.01, 9)
    pp.control.DiscreteTapControl(net, 0, 0.98, 1.02)
    net["owner"] = "a utility"
    pp.set_user_pf_options(net, max_iteration=30)
    document = _checked(document_from_network(net, "case"))
    kept = document.ext["pandapower"]
    assert kept["tables"]["svc"]["0"]["name"] == "SVC 1"
    assert kept["tables"]["measurement"]["0"]["value"] == 1.01
    assert "DiscreteTapControl" in json.dumps(kept["tables"]["controller"])
    assert kept["network"]["owner"] == "a utility"
    assert "std_types" not in kept["network"]
    assert _said(document, "NOT IN THE CASE", "svc (1)")
    assert _said(document, "Controllers are not run")
    assert _said(document, "measurement")
    assert _said(document, "max_iteration")


def test_the_way_back_of_build_network() -> None:
    """A document, its network and the document of that hold the same system."""
    first = document_from_network(_random_network(3), "case")
    net = build_network(first).net
    second = _hold(net)
    base = first.base_mva or 0.0
    assert (second.base_mva, second.freq_hz) == (first.base_mva, first.freq_hz)
    numbers = {bus.number: bus for bus in first.buses}
    again = {bus.number: bus for bus in second.buses}
    assert set(numbers) == set(again)
    for number, bus in numbers.items():
        assert (again[number].vn_kv, again[number].in_service) == (bus.vn_kv, bus.in_service)
        assert (again[number].type == "ref") == (bus.type == "ref")
    for one, two in zip(first.lines, second.lines, strict=True):
        assert (two.key, two.in_service) == (one.key, one.in_service)
        for name in ("r_pu", "x_pu", "b_pu", "rate_a_mva"):
            assert getattr(two, name) == pytest.approx(getattr(one, name))
    for one, two in zip(first.transformers, second.transformers, strict=True):
        (scale, ratio), (scale2, ratio2) = (
            on_system_base(one, numbers, base),
            on_system_base(two, again, base),
        )
        assert ratio2 == pytest.approx(ratio)
        assert two.shift_deg == pytest.approx(one.shift_deg)
        assert two.rate_a_mva == pytest.approx(one.rate_a_mva)
        assert (two.r_pu or 0.0) * scale2 == pytest.approx((one.r_pu or 0.0) * scale)
        assert (two.x_pu or 0.0) * scale2 == pytest.approx((one.x_pu or 0.0) * scale)
    assert [(load.key, load.p_mw, load.q_mvar) for load in second.loads] == [
        (load.key, load.p_mw, load.q_mvar) for load in first.loads
    ]


def test_an_unrated_transformer_of_build_network_gets_no_limit() -> None:
    first = document_from_network(_two_level_with_trafo(), "case")
    first.transformers[0].rate_a_mva = None
    [record] = document_from_network(build_network(first).net, "case").transformers
    assert record.rate_a_mva is None


def _two_level_with_trafo() -> Any:
    net = _two_level()
    _trafo(net)
    return net


def test_reading_a_file(tmp_path: Path) -> None:
    net = _random_network(5)
    pp.control.ConstControl(net, "load", "p_mw", 0, profile_name=None)
    path = tmp_path / "Netz Süd.json"
    pp.to_json(net, str(path))
    document = _checked(read_pandapower_file(path))
    assert document.name == "Netz Süd"
    assert document.source is not None
    assert (document.source.format, document.source.files) == ("pandapower", ["Netz Süd.json"])
    assert document.source.sha256 is not None and len(document.source.sha256[0]) == 64
    direct = document_from_network(net, "Netz Süd")
    for name in ("buses", "lines", "transformers", "generators", "loads", "shunts"):
        assert {record.key for record in getattr(document, name)} == {
            record.key for record in getattr(direct, name)
        }


def test_a_file_with_a_controller_that_is_not_installed(tmp_path: Path) -> None:
    net = _two_level_with_trafo()
    pp.control.ConstControl(net, "load", "p_mw", 0, profile_name=None)
    path = tmp_path / "case.json"
    text = pp.to_json(net)
    assert "pandapower.control.controller.const_control" in text
    path.write_text(
        text.replace("pandapower.control.controller.const_control", "not_here"), encoding="utf-8"
    )
    with pytest.warns(UserWarning, match="not_here"):
        document = _checked(read_pandapower_file(path))
    assert "element_index" in json.dumps(document.ext["pandapower"]["tables"]["controller"])


@pytest.mark.parametrize("text", ["not json", "[1, 2]", '{"a": 1}', "{}", '"bus"'])
def test_a_file_that_is_no_network(tmp_path: Path, text: str) -> None:
    path = tmp_path / "other.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(CaseDocumentError, match=r"other\.json"):
        read_pandapower_file(path)


def test_references_to_what_is_not_there() -> None:
    net = _two_level_with_trafo()
    net.load.loc[0, "bus"] = 77
    with pytest.raises(CaseDocumentError, match="load 0 is on bus 77"):
        document_from_network(net, "case")
    net = _two_level_with_trafo()
    pp.create_switch(net, 5, 0, "l", closed=False)
    net.switch.loc[0, "element"] = 12
    with pytest.raises(CaseDocumentError, match="line 12"):
        document_from_network(net, "case")


def test_the_names_of_the_network_are_those_of_the_elements() -> None:
    document = document_from_network(networks.example_simple(), "simple")
    assert len({line.name for line in document.lines}) == len(document.lines)
    assert [t.name for t in document.transformers] == ["110kV/20kV transformer"]
    assert {g.name for g in document.generators} >= {"generator"}
    assert [load.name for load in document.loads] == ["load"]
