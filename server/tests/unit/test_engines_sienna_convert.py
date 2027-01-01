"""The power flow of the Sienna engine as the ``PflowResult`` every engine answers.

The recorded answers of Julia for nine cases (``sienna_samples/``) are converted and held to a
power flow of ANDES on the same files, bus by bus and branch by branch through the keys.
"""

from __future__ import annotations

import math
import shutil
from pathlib import Path
from typing import Any

import pytest

from tensa.core.examples import _andes_cases_dir
from tensa.core.wrapper import Wrapper
from tensa.engines.keys import KeyBook, KeyEntry
from tensa.engines.open_file import read_case_file
from tensa.engines.sienna.convert import pflow_result
from tests._sienna import sample

pytestmark = pytest.mark.unit

# case name -> (raw file relative to the ANDES cases dir, dyr file or None)
CASES: dict[str, tuple[str, str | None]] = {
    "kundur": ("kundur/kundur.raw", None),
    "kundur_dyr": ("kundur/kundur.raw", "kundur/kundur_full.dyr"),
    "ieee14": ("ieee14/ieee14.raw", None),
    "ieee14_dyr": ("ieee14/ieee14.raw", "ieee14/ieee14.dyr"),
    "ieee39": ("ieee39/ieee39.raw", None),
    "wscc9": ("wscc9/wscc9.raw", None),
    "npcc": ("npcc/npcc.raw", None),
    "wecc": ("wecc/wecc.raw", None),
    "case14_m": ("matpower/case14.m", None),
}

CASE_NAMES = tuple(CASES)


def _book(name: str) -> KeyBook:
    """The names the elements of a recorded case have in the System."""
    book = KeyBook()
    for row in sample(name, "build")["names"]:
        book.assign(KeyEntry(row["key"], row["bucket"], row["model"], row["idx"], "document"))
    return book


def _case_path(name: str) -> Path:
    cases_dir = _andes_cases_dir()
    assert cases_dir is not None, "ANDES cases folder not found"
    path = Path(cases_dir) / CASES[name][0]
    assert path.is_file(), f"ANDES case file missing: {CASES[name][0]}"
    return path


def _dyr_path(name: str) -> Path | None:
    dyr = CASES[name][1]
    if dyr is None:
        return None
    cases_dir = _andes_cases_dir()
    assert cases_dir is not None
    path = Path(cases_dir) / dyr
    assert path.is_file(), f"ANDES case file missing: {dyr}"
    return path



def _small_topology() -> dict[str, Any]:
    """Two buses, a phase-shifting transformer with no rating, a generator out
    of service with a unit whose stabiliser is listed before its exciter."""
    return {
        "base_mva": 100.0,
        "freq_hz": 50.0,
        "buses": [
            {"number": 1, "name": "A", "vn_kv": 20.0, "type": "REF", "v_pu": 1.0,
             "angle_rad": 0.0, "available": True},
            {"number": 2, "name": "B", "vn_kv": 0.0, "type": "PQ", "v_pu": 1.0,
             "angle_rad": 0.0, "available": True},
        ],
        "branches": [
            {"name": "T", "from": 1, "to": 2, "ckt": "1", "kind": "transformer",
             "sienna_type": "PhaseShiftingTransformer", "r_pu": 0.001, "x_pu": 0.1,
             "b_pu": 0.0, "tap": 0.95, "shift_rad": 0.1, "rate_mva": None,
             "available": True},
        ],
        "generators": [
            {"name": "g", "bus": 1, "id": "1", "kind": "Slack", "sienna_type": "ThermalStandard",
             "p_mw": 50.0, "q_mvar": 5.0, "v_set_pu": 1.02, "q_min_mvar": -30.0,
             "q_max_mvar": 40.0, "mbase_mva": 80.0, "available": False, "has_dynamics": True},
        ],
        "loads": [],
        "shunts": [
            {"name": "s", "bus": 2, "order": 1, "kind": "fixed", "sienna_type": "FixedAdmittance",
             "g_mw": 1.0, "b_mvar": 20.0, "available": True},
        ],
        "dynamics": [
            {"bus": 1, "id": "1", "model": "IEEEST", "generator": "g"},
            {"bus": 1, "id": "1", "model": "SEXS", "generator": "g"},
            {"bus": 1, "id": "1", "model": "GENROU", "generator": "g"},
        ],
    }


def test_pflow_of_a_hand_built_case() -> None:
    topology = _small_topology()
    book = KeyBook()
    for key, bucket, model, idx in (
        ("bus:1", "bus", "Bus", 1),
        ("bus:2", "bus", "Bus", 2),
        ("branch:1-2-1", "transformer", "Line", "T"),
        ("gen:1-1", "generator", "Slack", "g"),
    ):
        book.assign(KeyEntry(key, bucket, model, idx, "document"))
    pflow = {
        "converged": True, "tolerance": 1e-9, "max_iterations": 30, "notes": [],
        "buses": [{"number": 1, "v_pu": 1.02, "angle_rad": 0.0},
                  {"number": 2, "v_pu": 0.9, "angle_rad": -0.2}],
        "branches": [{"name": "T", "from": 1, "to": 2, "ckt": "1", "p_from_mw": 30.0,
                      "q_from_mvar": 4.0, "p_to_mw": -29.0, "q_to_mvar": 12.0}],
        "generators": [{"name": "g", "bus": 1, "id": "1", "p_mw": 30.0, "q_mvar": 4.0}],
        "loads": [],
    }
    result = pflow_result(pflow, topology, book)
    flow = result.line_flows["T"]
    assert (flow.from_idx, flow.to_idx) == (1, 2)
    assert (flow.p, flow.q, flow.p_to, flow.q_to) == (30.0, 4.0, -29.0, 12.0)
    assert flow.loss == 1.0
    assert flow.rate_a is None and flow.loading_pct is None
    output = result.generator_outputs["g"]
    assert (output.v, output.bus, output.q_min, output.q_max) == (1.02, 1, None, None)
    assert result.bus_angles == {1: 0.0, 2: -0.2}
    summary = result.summary
    assert summary is not None
    assert summary.shunt_p == pytest.approx(1.0 * 0.81)
    assert summary.shunt_q == pytest.approx(-20.0 * 0.81)
    assert summary.loss_q == 16.0
    assert summary.slack_p == 30.0
    assert result.keys == {
        "bus": {"1": "bus:1", "2": "bus:2"},
        "line": {"T": "branch:1-2-1"},
        "generator": {"g": "gen:1-1"},
        "load": {},
    }


def test_a_bus_that_is_off_has_no_voltage() -> None:
    topology = sample("kundur", "topology")
    topology["buses"][-1]["available"] = False
    off = topology["buses"][-1]["number"]
    whole = pflow_result(sample("kundur", "pflow"), sample("kundur", "topology"), _book("kundur"))
    result = pflow_result(sample("kundur", "pflow"), topology, _book("kundur"))
    assert whole.bus_voltages.keys() - result.bus_voltages.keys() == {off}
    assert whole.bus_angles.keys() - result.bus_angles.keys() == {off}
    assert str(off) not in result.keys["bus"]


def _run_andes_pflow(name: str, tmp_path: Path) -> Any:
    """A live ANDES power flow on the case, through the Wrapper."""
    import andes

    andes.config_logger(stream_level=50)
    workspace = tmp_path / f"{name}-pf"
    workspace.mkdir()
    raw = shutil.copy2(_case_path(name), workspace / Path(CASES[name][0]).name)
    addfiles = None
    dyr = _dyr_path(name)
    if dyr is not None:
        copied = shutil.copy2(dyr, workspace / dyr.name)
        addfiles = [str(copied)]
    wrapper = Wrapper(workspace=str(workspace), session_id="t", owner_pid=None)
    wrapper.load_case(str(raw), addfiles=addfiles)
    result = wrapper.run_pflow()
    assert result.converged, f"ANDES power flow did not converge for {name}"
    return result


@pytest.mark.parametrize("name", CASE_NAMES)
def test_pflow_matches_andes(name: str, tmp_path: Path) -> None:
    topology = sample(name, "topology")
    pflow = sample(name, "pflow")
    sienna = pflow_result(pflow, topology, _book(name))
    assert sienna.converged
    andes = _run_andes_pflow(name, tmp_path)

    # Each result's ``keys`` goes from that result's idx to the key; the
    # comparison goes the other way, key to idx on each side.
    def by_key(result: Any, kind: str) -> dict[str, str]:
        lookup: dict[str, str] = result.keys[kind]
        inverted = {key: idx for idx, key in lookup.items()}
        assert len(inverted) == len(lookup), f"{kind}: two idx share a key"
        return inverted

    # Buses, matched by key, angles relative to the lowest-numbered bus.
    andes_bus_by_key = {key: int(idx) for key, idx in by_key(andes, "bus").items()}
    sienna_bus_by_key = {key: int(idx) for key, idx in by_key(sienna, "bus").items()}
    assert set(sienna_bus_by_key) == set(andes_bus_by_key)
    assert len(sienna_bus_by_key) == len(pflow["buses"])
    reference = min(sienna_bus_by_key.values())
    s_offset = sienna.bus_angles[reference]
    a_offset = andes.bus_angles[reference]
    for key, number in sienna_bus_by_key.items():
        a_number = andes_bus_by_key[key]
        assert sienna.bus_voltages[number] == pytest.approx(
            andes.bus_voltages[a_number], abs=2e-5
        ), f"bus {key} voltage"
        assert (sienna.bus_angles[number] - s_offset) == pytest.approx(
            andes.bus_angles[a_number] - a_offset, abs=2e-5
        ), f"bus {key} angle"

    # Branches, matched by key, oriented by the from/to buses of each side.
    andes_line_by_key = by_key(andes, "line")
    sienna_line_by_key = by_key(sienna, "line")
    assert set(sienna_line_by_key) == set(andes_line_by_key)
    assert len(sienna_line_by_key) == len(pflow["branches"])
    for key, s_name in sienna_line_by_key.items():
        a_name = andes_line_by_key[key]
        s_flow = sienna.line_flows[s_name]
        a_flow = andes.line_flows[a_name]
        same = (s_flow.from_idx, s_flow.to_idx) == (a_flow.from_idx, a_flow.to_idx)
        swapped = (s_flow.from_idx, s_flow.to_idx) == (a_flow.to_idx, a_flow.from_idx)
        assert same or swapped, f"branch {key} joins other buses in the two engines"
        swapped = swapped and not same
        if swapped:
            pairs = ((s_flow.p, a_flow.p_to), (s_flow.q, a_flow.q_to),
                     (s_flow.p_to, a_flow.p), (s_flow.q_to, a_flow.q))
        else:
            pairs = ((s_flow.p, a_flow.p), (s_flow.q, a_flow.q),
                     (s_flow.p_to, a_flow.p_to), (s_flow.q_to, a_flow.q_to))
        for s_value, a_value in pairs:
            assert s_value == pytest.approx(a_value, abs=0.05), (
                f"branch {key} flow (swapped: {swapped})"
            )

    # Generators and loads, matched by key.
    andes_gen_by_key = by_key(andes, "generator")
    sienna_gen_by_key = by_key(sienna, "generator")
    assert set(sienna_gen_by_key) == set(andes_gen_by_key)
    assert len(sienna_gen_by_key) == len(pflow["generators"])
    for key, s_name in sienna_gen_by_key.items():
        a_output = andes.generator_outputs[andes_gen_by_key[key]]
        s_output = sienna.generator_outputs[s_name]
        assert s_output.p == pytest.approx(a_output.p, abs=0.05), f"generator {key} p"
        assert s_output.q == pytest.approx(a_output.q, abs=0.05), f"generator {key} q"

    andes_load_by_key = by_key(andes, "load")
    sienna_load_by_key = by_key(sienna, "load")
    assert set(sienna_load_by_key) == set(andes_load_by_key)
    assert len(sienna_load_by_key) == len(pflow["loads"])
    for key, s_name in sienna_load_by_key.items():
        a_load = andes.load_consumption[andes_load_by_key[key]]
        s_load = sienna.load_consumption[s_name]
        assert s_load.p == pytest.approx(a_load.p, abs=0.05), f"load {key} p"
        assert s_load.q == pytest.approx(a_load.q, abs=0.05), f"load {key} q"


def test_the_reference_total_is_of_the_units_that_meet_the_balance() -> None:
    topology, pflow, book = sample("kundur", "topology"), sample("kundur", "pflow"), _book("kundur")
    row = next(row for row in topology["generators"] if row["kind"] == "Slack")
    key = book.key_of("Slack", row["name"])
    assert key is not None
    held = pflow_result(pflow, topology, book, balance={key})
    assert held.summary is not None and held.summary.slack_p == held.generator_outputs[row["name"]].p
    given = pflow_result(pflow, topology, book, balance=set())
    assert given.summary is not None and given.summary.slack_p is None


@pytest.mark.parametrize("name", CASE_NAMES)
def test_pflow_result_details(name: str) -> None:
    topology = sample(name, "topology")
    pflow = sample(name, "pflow")
    book = _book(name)
    result = pflow_result(pflow, topology, book)
    assert result.converged
    assert result.iterations == 0
    assert result.mismatch == 0.0
    assert result.settings is None

    rate_of = {row["name"]: row["rate_mva"] for row in topology["branches"]}
    for branch_name, flow in result.line_flows.items():
        assert flow.loss == flow.p + flow.p_to
        rate = rate_of[branch_name]
        if rate is None or rate == 0:
            assert flow.rate_a is None
            assert flow.loading_pct is None
        else:
            assert flow.rate_a == rate
            bigger = max(
                math.hypot(flow.p, flow.q), math.hypot(flow.p_to, flow.q_to)
            )
            assert flow.loading_pct == pytest.approx(100.0 * bigger / rate)

    summary = result.summary
    assert summary is not None
    assert summary.generation_p == pytest.approx(
        summary.load_p + summary.shunt_p + summary.loss_p, abs=0.05
    ), f"{name}: generation_p off by {summary.generation_p - summary.load_p - summary.shunt_p - summary.loss_p}"
    assert summary.generation_q == pytest.approx(
        summary.load_q + summary.shunt_q + summary.loss_q, abs=0.5
    ), f"{name}: generation_q off by {summary.generation_q - summary.load_q - summary.shunt_q - summary.loss_q}"

    slack_rows = [row for row in topology["generators"] if row["kind"] == "Slack"]
    if slack_rows:
        assert summary.slack_p is not None
        assert summary.slack_q is not None
        expected_p = sum(
            result.generator_outputs[row["name"]].p for row in slack_rows
        )
        assert summary.slack_p == pytest.approx(expected_p)
    else:
        assert summary.slack_p is None
        assert summary.slack_q is None

    # The keys maps name every element of each kind.
    assert set(result.keys["bus"]) == {str(row["number"]) for row in pflow["buses"]}
    assert set(result.keys["line"]) == {row["name"] for row in pflow["branches"]}
    assert set(result.keys["generator"]) == {row["name"] for row in pflow["generators"]}
    assert set(result.keys["load"]) == {row["name"] for row in pflow["loads"]}


def test_pflow_not_converged() -> None:
    topology = sample("kundur", "topology")
    book = _book("kundur")
    pflow = {
        "converged": False,
        "tolerance": 1e-9,
        "max_iterations": 50,
        "notes": [],
        "buses": [],
        "branches": [],
        "generators": [],
        "loads": [],
    }
    result = pflow_result(pflow, topology, book)
    assert not result.converged
    assert result.bus_voltages == {}
    assert result.bus_angles == {}
    assert result.line_flows == {}
    assert result.generator_outputs == {}
    assert result.load_consumption == {}
    assert result.summary is None
    assert result.keys == {}


@pytest.mark.parametrize("name", CASE_NAMES)
def test_pflow_with_ratings_matches_andes(name: str, tmp_path: Path) -> None:
    topology = sample(name, "topology")
    pflow = sample(name, "pflow")
    book = _book(name)
    document = read_case_file(_case_path(name)).held.document
    ratings = {
        row.key: row.rate_a_mva or 0.0 for row in (*document.lines, *document.transformers)
    }
    sienna = pflow_result(pflow, topology, book, ratings)
    assert sienna.converged
    andes = _run_andes_pflow(name, tmp_path)

    def by_key(result: Any, kind: str) -> dict[str, str]:
        lookup: dict[str, str] = result.keys[kind]
        return {key: idx for idx, key in lookup.items()}

    andes_line_by_key = by_key(andes, "line")
    sienna_line_by_key = by_key(sienna, "line")
    assert set(sienna_line_by_key) == set(andes_line_by_key)
    for key, s_name in sienna_line_by_key.items():
        a_flow = andes.line_flows[andes_line_by_key[key]]
        s_flow = sienna.line_flows[s_name]
        if a_flow.rate_a is None:
            # The file gives no rating: no rating and no loading on either side.
            assert s_flow.rate_a is None, f"branch {key} rate_a"
            assert s_flow.loading_pct is None, f"branch {key} loading_pct"
        else:
            assert s_flow.rate_a == pytest.approx(a_flow.rate_a, abs=1e-6), (
                f"branch {key} rate_a"
            )
            assert s_flow.loading_pct == pytest.approx(
                a_flow.loading_pct, abs=0.05
            ), f"branch {key} loading_pct"


def test_ratings_given_replace_the_engines_where_both_rate() -> None:
    """A rating of the case is the one shown, and the loading is worked out from it."""
    topology = sample("ieee14", "topology")
    pflow = sample("ieee14", "pflow")
    book = _book("ieee14")
    engine = pflow_result(pflow, topology, book)
    doubled: dict[str, float] = {}
    for row in topology["branches"]:
        key = book.key_of("Line", row["name"])
        assert key is not None
        assert float(row["rate_mva"]) > 0.0
        doubled[key] = 2.0 * float(row["rate_mva"])
    result = pflow_result(pflow, topology, book, doubled)
    for line_name, flow in result.line_flows.items():
        before = engine.line_flows[line_name]
        assert before.rate_a is not None and before.loading_pct is not None
        assert flow.rate_a == 2.0 * before.rate_a
        assert flow.loading_pct == pytest.approx(before.loading_pct / 2.0, rel=1e-12)
