"""Tests of pandapower's N-1 contingency study."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import validate_case_document
from tensa.engines.pandapower.convert import _branch_flow, branch_loadings
from tensa.engines.pandapower.runtime import pandapower_runtime
from tensa.engines.routines import run_routine
from tests._engines import need
from tests._exchange import make_exchange

need("pandapower")


def _state(document: dict[str, Any]) -> Any:
    runtime = pandapower_runtime()
    state = runtime.make_state(None, "test", None)
    runtime.dispatch(state, "load_exchange", {"document": document}, None, None, None)
    return state


def _study(state: Any, **options: Any) -> dict[str, Any]:
    return run_routine("pandapower", state, {"routine": "contingency", "options": options})


def _document(
    buses: list[dict[str, Any]],
    lines: list[dict[str, Any]],
    generators: list[dict[str, Any]],
    loads: list[dict[str, Any]],
) -> dict[str, Any]:
    return validate_case_document(
        {
            "name": "contingency-test",
            "base_mva": 100.0,
            "freq_hz": 60.0,
            "buses": buses,
            "lines": lines,
            "generators": generators,
            "loads": loads,
        }
    ).model_dump(mode="json", by_alias=True)


def _triangle_document() -> dict[str, Any]:
    return _document(
        [
            {"key": "bus:10", "number": 10, "vn_kv": 110.0, "type": "ref"},
            {"key": "bus:20", "number": 20, "vn_kv": 110.0, "type": "pq"},
            {"key": "bus:30", "number": 30, "vn_kv": 110.0, "type": "pq"},
        ],
        [
            {
                "key": "branch:10-20-1",
                "from": 10,
                "to": 20,
                "ckt": "1",
                "r_pu": 0.0,
                "x_pu": 0.1,
                "b_pu": 0.0,
                "rate_a_mva": 100.0,
            },
            {
                "key": "branch:20-30-1",
                "from": 20,
                "to": 30,
                "ckt": "1",
                "r_pu": 0.0,
                "x_pu": 0.1,
                "b_pu": 0.0,
                "rate_a_mva": 50.0,
            },
            {
                "key": "branch:10-30-1",
                "from": 10,
                "to": 30,
                "ckt": "1",
                "r_pu": 0.0,
                "x_pu": 0.2,
                "b_pu": 0.0,
                "rate_a_mva": 100.0,
            },
        ],
        [{"key": "gen:10-1", "bus": 10, "id": "1", "p_mw": 100.0, "v_set_pu": 1.0}],
        [
            {"key": "load:20-1", "bus": 20, "id": "1", "p_mw": 60.0, "q_mvar": 0.0},
            {"key": "load:30-1", "bus": 30, "id": "1", "p_mw": 40.0, "q_mvar": 0.0},
        ],
    )


def test_dc_outage_matches_hand_calculation() -> None:
    answer = _study(
        _state(_triangle_document()),
        outages=["branch:10-20-1"],
        method="dc",
        loading_limit_pct=90.0,
    )

    # With 10-20 out, all 100 MW uses 10-30, and the 60 MW load at bus 20 is
    # supplied through 20-30. Thus 10-30 carries 100 MW (100% of 100 MVA) and
    # 20-30 carries 60 MW (120% of 50 MVA). Both exceed 90%, and 20-30 is worst.
    row = answer["tables"]["outages"][0]
    assert row["solved"] is True
    assert row["max_loading_key"] == "branch:20-30-1"
    assert row["max_loading_pct"] == pytest.approx(120.0, abs=1e-7)
    assert row["v_min_pu"] is None and row["v_max_pu"] is None
    assert answer["tables"]["violations"] == [
        {
            "outage": "branch:10-20-1",
            "key": "branch:20-30-1",
            "quantity": "loading",
            "value": pytest.approx(120.0, abs=1e-7),
            "limit": 90.0,
        },
        {
            "outage": "branch:10-20-1",
            "key": "branch:10-30-1",
            "quantity": "loading",
            "value": pytest.approx(100.0, abs=1e-7),
            "limit": 90.0,
        },
    ]
    assert answer["summary"] == {"studied": 1, "with_violations": 1, "not_solved": 0, "with_load_lost": 0}


def test_ac_uses_case_voltage_limits_before_options() -> None:
    state = _state(_triangle_document())
    # BusRecord does not declare voltage limits yet, so attach the documented
    # optional field directly. The case's 1.01 pu upper limit at the reference
    # overrides the tighter option; other buses retain the option. Reactive
    # losses leave both PQ buses below 0.99 pu after this outage.
    object.__setattr__(state.require_built().buses[10], "v_max_pu", 1.01)
    answer = _study(
        state,
        outages=["branch:10-20-1"],
        method="ac",
        v_max_pu=0.99,
    )
    violations = answer["tables"]["violations"]
    # Only the 1.0 pu reference exceeds the option. Its own 1.01 pu limit
    # applies instead, so an implementation that ignores the case limit fails.
    assert [row for row in violations if row["quantity"] == "v_max"] == []
    row = answer["tables"]["outages"][0]
    assert row["v_max_pu"] == pytest.approx(1.0, abs=1e-7)
    assert row["v_max_key"] == "bus:10"


@pytest.fixture(scope="module")
def ieee14_state(tmp_path_factory: pytest.TempPathFactory) -> Any:
    folder = tmp_path_factory.mktemp("pandapower-contingency-ieee14")
    exchange = make_exchange(folder, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    return _state(exchange["document"])


def test_ieee14_all_branches_and_independent_outage_solve(ieee14_state: Any) -> None:
    import pandapower as pp

    answer = _study(ieee14_state, method="dc")
    built = ieee14_state.require_built()
    expected_outages = [row for row in built.branches if row.in_service]
    assert answer["summary"]["studied"] == len(expected_outages)
    assert answer["summary"]["not_solved"] == 0

    # Independently apply the first outage to a deep copy and solve it without
    # the contingency module. DC is linear, so 1e-6 percentage points is only
    # solver and floating-point noise, not a modelling tolerance.
    outage = expected_outages[0]
    net = copy.deepcopy(built.net)
    net[outage.table].at[outage.index, "in_service"] = False
    pp.rundcpp(net, trafo_model="pi", numba=False)
    expected: dict[str, float] = {}
    for branch in built.branches:
        if branch is outage or not branch.rate_a_mva or not branch.in_service:
            continue
        end = "from" if branch.table == "line" else "hv"
        flow = float(net[f"res_{branch.table}"].at[branch.index, f"p_{end}_mw"])
        expected[branch.key] = 100.0 * abs(flow) / branch.rate_a_mva
    worst = max(expected, key=expected.__getitem__)
    row = next(row for row in answer["tables"]["outages"] if row["key"] == outage.key)
    assert row["max_loading_key"] == worst
    assert row["max_loading_pct"] == pytest.approx(expected[worst], abs=1e-6)


def test_loadings_read_whole_are_those_of_each_branch(ieee14_state: Any) -> None:
    """The quick reading of the tables answers what the power flow's own answer has."""
    import pandapower as pp

    built = ieee14_state.require_built()
    net = copy.deepcopy(built.net)
    pp.runpp(net, trafo_model="pi", numba=False, calculate_voltage_angles=True)
    expected = {}
    for branch in built.branches:
        loading = _branch_flow(net, branch, dc=False).loading_pct
        if loading is not None:
            expected[branch.key] = loading
    assert len(expected) > 10
    assert branch_loadings(net, built, dc=False) == pytest.approx(expected, rel=1e-12)


def test_an_outage_of_an_element_that_is_off_is_the_intact_case() -> None:
    document = _triangle_document()
    document["lines"][2]["in_service"] = False
    answer = _study(_state(document), method="dc", outages=["branch:10-30-1", "branch:20-30-1"])
    rows = answer["tables"]["outages"]
    # With 10-30 off, 10-20 carries both loads and 20-30 the 40 MW of bus 30.
    assert [row["key"] for row in rows] == ["branch:10-30-1", "branch:20-30-1"]
    assert rows[0]["max_loading_pct"] == pytest.approx(100.0, abs=1e-7)
    assert rows[1]["max_loading_pct"] == pytest.approx(60.0, abs=1e-7)


def test_islands_unrated_branch_and_second_unit() -> None:
    document = _document(
        [
            {"key": "bus:1", "number": 1, "vn_kv": 110.0, "type": "ref"},
            {"key": "bus:2", "number": 2, "vn_kv": 110.0, "type": "pq"},
            {"key": "bus:3", "number": 3, "vn_kv": 110.0, "type": "pq"},
            {"key": "bus:5", "number": 5, "vn_kv": 110.0, "type": "ref"},
            {"key": "bus:6", "number": 6, "vn_kv": 110.0, "type": "pq"},
        ],
        [
            {
                "key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1",
                "r_pu": 0.0, "x_pu": 0.1, "b_pu": 0.0, "rate_a_mva": 100.0,
            },
            {
                "key": "branch:2-3-1", "from": 2, "to": 3, "ckt": "1",
                "r_pu": 0.0, "x_pu": 0.1, "b_pu": 0.0, "rate_a_mva": 100.0,
            },
            {
                "key": "branch:3-5-1", "from": 3, "to": 5, "ckt": "1",
                "r_pu": 0.0, "x_pu": 0.1, "b_pu": 0.0, "rate_a_mva": 100.0,
                "in_service": False,
            },
            {
                "key": "branch:5-6-1", "from": 5, "to": 6, "ckt": "1",
                "r_pu": 0.0, "x_pu": 0.1, "b_pu": 0.0, "rate_a_mva": None,
            },
        ],
        [
            {"key": "gen:1-1", "bus": 1, "id": "1", "p_mw": 20.0, "v_set_pu": 1.0},
            {"key": "gen:1-2", "bus": 1, "id": "2", "p_mw": 0.0, "v_set_pu": 1.0},
            {"key": "gen:5-1", "bus": 5, "id": "1", "p_mw": 10.0, "v_set_pu": 1.0},
        ],
        [
            {"key": "load:2-1", "bus": 2, "id": "1", "p_mw": 20.0, "q_mvar": 0.0},
            {"key": "load:6-1", "bus": 6, "id": "1", "p_mw": 10.0, "q_mvar": 0.0},
        ],
    )
    state = _state(document)
    answer = _study(state, method="dc")
    keys = [row["key"] for row in answer["tables"]["outages"]]
    assert keys == ["branch:1-2-1", "branch:2-3-1", "branch:5-6-1"]
    assert all(row["solved"] for row in answer["tables"]["outages"])

    # Taking 1-2 out leaves buses 2 and 3 without a reference. The other two
    # islands still solve, and the unrated 5-6 branch supplies no loading value.
    split = answer["tables"]["outages"][0]
    assert split["max_loading_key"] is None
    assert split["max_loading_pct"] is None
    assert answer["tables"]["violations"] == []

    generator = _study(state, outages=["gen:1-1"], method="dc")
    assert generator["tables"]["outages"][0]["solved"] is True
    assert generator["summary"]["not_solved"] == 0


def test_unknown_outage_key_is_refused() -> None:
    with pytest.raises(ElementValidationError, match="branch:10-99-1"):
        _study(_state(_triangle_document()), outages=["branch:10-99-1"])


def test_a_transformer_that_is_out_takes_its_charging_with_it() -> None:
    """It stands as shunts at its two buses in pandapower, which stayed on: the study of the
    outage was that of a case nobody has. The reference is the case without the transformer."""
    document = _triangle_document()
    document["buses"].append({"key": "bus:40", "number": 40, "vn_kv": 20.0, "type": "pq"})
    document["loads"].append(
        {"key": "load:40-1", "bus": 40, "id": "1", "p_mw": 5.0, "q_mvar": 1.0}
    )
    document["transformers"] = [
        {
            "key": f"branch:30-40-{ckt}", "from": 30, "to": 40, "ckt": ckt, "r_pu": 0.0, "x_pu": 0.1,
            "b_pu": 0.4, "tap": 1.02, "rate_mva": 100.0,
        }
        for ckt in ("1", "2")
    ]
    out = "branch:30-40-2"
    study = _study(_state(document), outages=[out], method="ac", v_min_pu=0.99999, v_max_pu=1.00001)
    document["transformers"].pop()
    alone = _state(document)
    solved = pandapower_runtime().dispatch(alone, "run_pflow", {}, None, None, None)
    found = {row["key"]: row["value"] for row in study["tables"]["violations"]}
    assert found["bus:40"] == pytest.approx(solved["bus_voltages"]["bus:40"], abs=1e-8)
