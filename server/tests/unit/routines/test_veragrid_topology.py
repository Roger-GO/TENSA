"""VeraGrid's network structure against a count by hand and a search of networkx."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import networkx as nx
import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import validate_case_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.routines import run_routine
from tensa.engines.veragrid.runtime import veragrid_runtime
from tests._exchange import make_exchange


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


def _case(
    buses: dict[int, str], ends: list[tuple[int, int]], *, off: tuple[int, ...] = (),
    out: tuple[tuple[int, int], ...] = (), units: tuple[int, ...] = (),
) -> dict[str, Any]:
    """Buses by number and type, a line for each pair of ends (a pair twice is two circuits)."""
    lines = []
    for place, (first, second) in enumerate(ends):
        circuit = str(1 + ends[:place].count((first, second)))
        lines.append({
            "key": f"branch:{first}-{second}-{circuit}", "from": first, "to": second,
            "ckt": circuit, "r_pu": 0.01, "x_pu": 0.1, "b_pu": 0.0,
            "in_service": (first, second) not in out,
        })
    return {
        "tensa_case": 1, "name": "structure", "base_mva": 100.0, "freq_hz": 50.0,
        "buses": [
            {
                "key": f"bus:{number}", "number": number, "vn_kv": 110.0, "type": kind,
                "in_service": number not in off,
            }
            for number, kind in buses.items()
        ],
        "lines": lines,
        "generators": [
            {
                "key": f"gen:{bus}-1", "bus": bus, "id": "1", "p_mw": 0.0, "q_mvar": 0.0,
                "v_set_pu": 1.0,
            }
            for bus in units
        ],
        "loads": [],
    }


def _run(state: Any, **options: Any) -> dict[str, Any]:
    return run_routine("veragrid", state, {"routine": "topology", "options": options})


def _columns(answer: dict[str, Any]) -> dict[int, tuple[Any, ...]]:
    return {
        int(row["key"][4:]): (row["island"], row["supplied"], row["branches"], row["distance"])
        for row in answer["tables"]["buses"]
    }


def _cut(answer: dict[str, Any]) -> dict[str, int]:
    return {row["key"]: row["buses_cut_off"] for row in answer["tables"]["bridges"]}


def test_a_network_counted_by_hand(tmp_path: Path) -> None:
    # 20-30-40 is a triangle with the tail 40-50-60-70 behind it, and the reference is at the
    # end of the tail: 60-70 cuts off the five buses that are not 70, not the one that is.
    # Bus 5 has its line out of service. Bus 90 is out of service, so the way over it between
    # 40 and 50 is none.
    state = _state(tmp_path, _case(
        {20: "pq", 30: "pq", 40: "pq", 50: "pq", 60: "pq", 70: "ref", 5: "pq", 90: "pq"},
        [(20, 30), (30, 40), (40, 20), (40, 50), (50, 60), (70, 60), (20, 5), (40, 90), (90, 50)],
        off=(90,), out=((20, 5),), units=(70,),
    ))
    answer = _run(state)
    assert answer["summary"] == {"islands": 3, "bridges": 3}
    assert _columns(answer) == {
        5: (1, False, 0, None),
        20: (2, True, 2, 4), 30: (2, True, 2, 4), 40: (2, True, 3, 3),
        50: (2, True, 2, 2), 60: (2, True, 2, 1), 70: (2, True, 1, 0),
        90: (3, False, 0, None),
    }
    assert _cut(answer) == {"branch:40-50-1": 3, "branch:50-60-1": 4, "branch:70-60-1": 5}


def test_two_references_and_two_circuits(tmp_path: Path) -> None:
    # 1-2-3-4-5 with two circuits between 2 and 3 and a reference at each end. No side is the
    # one without the reference, so the smaller one is counted.
    state = _state(tmp_path, _case(
        {1: "ref", 2: "pq", 3: "pq", 4: "pq", 5: "ref"},
        [(1, 2), (2, 3), (2, 3), (3, 4), (4, 5)], units=(1, 5),
    ))
    answer = _run(state)
    assert [columns[3] for columns in _columns(answer).values()] == [0, 1, 2, 1, 0]
    assert _columns(answer)[2][2] == 3
    assert _cut(answer) == {"branch:1-2-1": 1, "branch:3-4-1": 2, "branch:4-5-1": 1}


def test_a_reference_bus_without_a_unit_supplies_nothing(tmp_path: Path) -> None:
    data = _case({1: "ref", 2: "pq"}, [(1, 2)], units=(1,))
    data["generators"][0]["in_service"] = False
    answer = _run(_state(tmp_path, data))
    assert _columns(answer) == {1: (1, False, 1, None), 2: (1, False, 1, None)}


def test_ieee14_against_networkx(tmp_path: Path) -> None:
    exchange = make_exchange(tmp_path, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    document = exchange["document"]
    graph = nx.Graph()
    keys = {}
    for record in [*document["lines"], *document["transformers"]]:
        graph.add_edge(record["from"], record["to"])
        keys[frozenset((record["from"], record["to"]))] = record["key"]
    answer = _run(_state(tmp_path / "case", document))
    distance = nx.single_source_shortest_path_length(graph, 1)
    assert _columns(answer) == {
        bus: (1, True, graph.degree(bus), distance[bus]) for bus in graph.nodes
    }
    expected = {}
    for ends in nx.bridges(graph):
        rest = nx.restricted_view(graph, [], [ends])
        expected[keys[frozenset(ends)]] = 14 - len(nx.node_connected_component(rest, 1))
    assert len(expected) == 1
    assert _cut(answer) == expected


def test_an_option_is_refused(tmp_path: Path) -> None:
    state = _state(tmp_path, _case({1: "ref"}, [], units=(1,)))
    with pytest.raises(ElementValidationError, match="no option 'reference'"):
        _run(state, reference="bus:1")
