"""Tests of pandapower's network-structure study."""

from __future__ import annotations

from typing import Any

import pytest

from tensa.core.errors import ElementValidationError, NoCaseLoadedError
from tensa.engines.pandapower.runtime import pandapower_runtime
from tensa.engines.routines import run_routine
from tests._exchange import make_exchange

pytest.importorskip("pandapower")
nx = pytest.importorskip("networkx")  # a dependency of the engine


def _bus(number: int, kind: str = "pq", in_service: bool = True) -> dict[str, Any]:
    return {
        "key": f"bus:{number}",
        "number": number,
        "vn_kv": 110.0,
        "type": kind,
        "in_service": in_service,
    }


def _line(first: int, second: int, ckt: str = "1", in_service: bool = True) -> dict[str, Any]:
    return {
        "key": f"branch:{first}-{second}-{ckt}",
        "from": first,
        "to": second,
        "ckt": ckt,
        "r_pu": 0.01,
        "x_pu": 0.1,
        "b_pu": 0.0,
        "in_service": in_service,
    }


def _document(buses: list[dict[str, Any]], lines: list[dict[str, Any]]) -> dict[str, Any]:
    references = [bus["number"] for bus in buses if bus["type"] == "ref"]
    return {
        "tensa_case": 1,
        "name": "topology-test",
        "base_mva": 100.0,
        "freq_hz": 50.0,
        "buses": buses,
        "lines": lines,
        "generators": [
            {
                "key": f"gen:{number}-1",
                "bus": number,
                "id": "1",
                "p_mw": 0.0,
                "q_mvar": 0.0,
                "v_set_pu": 1.0,
            }
            for number in references
        ],
    }


def _run(document: dict[str, Any]) -> dict[str, Any]:
    runtime = pandapower_runtime()
    state = runtime.make_state(None, "test", None)
    runtime.dispatch(state, "load_exchange", {"document": document}, None, None, None)
    return run_routine("pandapower", state, {"routine": "topology", "options": {}})


def test_hand_worked_islands_distances_and_bridges() -> None:
    # By hand: 1-2-3-1 is a triangle, with the tail 3-4-5. The out-of-service
    # branch leaves 6 alone, and out-of-service bus 7 is alone too. Thus bus
    # distances from reference 1 are 0,1,1,2,3; 3-4 cuts off {4,5}, and 4-5
    # cuts off {5}. These are integers, so the appropriate tolerance is zero.
    answer = _run(_document(
        [_bus(1, "ref"), _bus(2), _bus(3), _bus(4), _bus(5), _bus(6), _bus(7, in_service=False)],
        [
            _line(1, 2), _line(2, 3), _line(3, 1), _line(3, 4), _line(4, 5),
            _line(2, 6, in_service=False), _line(1, 7),
        ],
    ))
    assert answer["summary"] == {"islands": 3, "bridges": 2}
    assert answer["tables"]["buses"] == [
        {"key": "bus:1", "island": 1, "supplied": True, "branches": 2, "distance": 0},
        {"key": "bus:2", "island": 1, "supplied": True, "branches": 2, "distance": 1},
        {"key": "bus:3", "island": 1, "supplied": True, "branches": 3, "distance": 1},
        {"key": "bus:4", "island": 1, "supplied": True, "branches": 2, "distance": 2},
        {"key": "bus:5", "island": 1, "supplied": True, "branches": 1, "distance": 3},
        {"key": "bus:6", "island": 2, "supplied": False, "branches": 0, "distance": None},
        {"key": "bus:7", "island": 3, "supplied": False, "branches": 0, "distance": None},
    ]
    assert answer["tables"]["bridges"] == [
        {"key": "branch:3-4-1", "buses_cut_off": 2},
        {"key": "branch:4-5-1", "buses_cut_off": 1},
    ]


def test_parallel_branches_are_not_bridges() -> None:
    answer = _run(_document(
        [_bus(10, "ref"), _bus(20)],
        [_line(10, 20, "1"), _line(10, 20, "2")],
    ))
    assert answer["summary"] == {"islands": 1, "bridges": 0}
    assert answer["tables"]["buses"] == [
        {"key": "bus:10", "island": 1, "supplied": True, "branches": 2, "distance": 0},
        {"key": "bus:20", "island": 1, "supplied": True, "branches": 2, "distance": 1},
    ]
    assert answer["tables"]["bridges"] == []


def test_nearest_of_two_references_gives_distance() -> None:
    answer = _run(_document(
        [_bus(1, "ref"), _bus(2), _bus(3), _bus(4, "ref")],
        [_line(1, 2), _line(2, 3), _line(3, 4)],
    ))
    assert [row["distance"] for row in answer["tables"]["buses"]] == [0, 1, 1, 0]
    # Neither side has the only reference, so the smaller side is reported.
    assert answer["tables"]["bridges"] == [
        {"key": "branch:1-2-1", "buses_cut_off": 1},
        {"key": "branch:2-3-1", "buses_cut_off": 2},
        {"key": "branch:3-4-1", "buses_cut_off": 1},
    ]


@pytest.fixture(scope="module")
def ieee14(tmp_path_factory: pytest.TempPathFactory) -> tuple[Any, dict[str, Any]]:
    folder = tmp_path_factory.mktemp("pandapower-topology-ieee14")
    exchange = make_exchange(folder, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    runtime = pandapower_runtime()
    state = runtime.make_state(None, "test", None)
    runtime.dispatch(state, "load_exchange", exchange, None, None, None)
    return state, exchange


def test_ieee14_against_an_independent_graph_search(ieee14: tuple[Any, dict[str, Any]]) -> None:
    state, exchange = ieee14
    answer = run_routine("pandapower", state, {"routine": "topology", "options": {}})
    document = exchange["document"]
    graph = nx.Graph()
    graph.add_nodes_from(bus["number"] for bus in document["buses"] if bus["in_service"])
    branch_ends: dict[tuple[int, int], str] = {}
    for record in [*document["lines"], *document["transformers"]]:
        if record["in_service"]:
            ends = tuple(sorted((record["from"], record["to"])))
            graph.add_edge(*ends)
            branch_ends[ends] = record["key"]

    # Independent breadth-first search and NetworkX's bridge implementation.
    # Every expected value is an integer branch count, hence zero tolerance.
    distances = nx.single_source_shortest_path_length(graph, 1)
    expected_buses = [
        {
            "key": f"bus:{number}",
            "island": 1,
            "supplied": True,
            "branches": graph.degree(number),
            "distance": distances[number],
        }
        for number in sorted(graph.nodes)
    ]
    assert answer["tables"]["buses"] == expected_buses
    expected_bridges = []
    for first, second in nx.bridges(graph):
        without = graph.copy()
        without.remove_edge(first, second)
        cut_off = len(nx.node_connected_component(without, second))
        key = branch_ends[tuple(sorted((first, second)))]
        expected_bridges.append({"key": key, "buses_cut_off": cut_off})
    expected_bridges.sort(key=lambda row: row["key"])
    assert answer["summary"] == {"islands": 1, "bridges": len(expected_bridges)}
    assert answer["tables"]["bridges"] == expected_bridges


def test_unknown_option_is_refused(ieee14: tuple[Any, dict[str, Any]]) -> None:
    state, _ = ieee14
    with pytest.raises(ElementValidationError, match="no option 'reference'"):
        run_routine("pandapower", state, {"routine": "topology", "options": {"reference": "bus:1"}})


def test_no_loaded_case_is_refused() -> None:
    state = pandapower_runtime().make_state(None, "test", None)
    with pytest.raises(NoCaseLoadedError, match="no case is loaded"):
        run_routine("pandapower", state, {"routine": "topology", "options": {}})
