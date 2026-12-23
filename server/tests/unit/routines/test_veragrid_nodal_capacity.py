"""VeraGrid's hosting-capacity study, including a capacity worked out by hand."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import validate_case_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.routines import run_routine
from tensa.engines.veragrid.runtime import veragrid_runtime
from tests._exchange import make_exchange


def _small_state(folder: Path) -> Any:
    """Two rated paths in parallel, one out, and an unrated branch beyond them."""
    data = {
        "tensa_case": 1,
        "name": "capacity",
        "base_mva": 100.0,
        "freq_hz": 50.0,
        "buses": [
            {"key": "bus:1", "number": 1, "vn_kv": 110.0, "type": "ref", "v_pu": 1.0},
            {"key": "bus:2", "number": 2, "vn_kv": 110.0, "type": "pq", "v_pu": 1.0},
            {"key": "bus:3", "number": 3, "vn_kv": 110.0, "type": "pq", "v_pu": 1.0},
        ],
        "lines": [
            {
                "key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1",
                "r_pu": 0.01, "x_pu": 0.1, "b_pu": 0.0, "rate_a_mva": 40.0,
            },
            {
                "key": "branch:1-2-2", "from": 1, "to": 2, "ckt": "2",
                "r_pu": 0.01, "x_pu": 0.1, "b_pu": 0.0, "rate_a_mva": 100.0,
                "in_service": False,
            },
            {
                "key": "branch:2-3-1", "from": 2, "to": 3, "ckt": "1",
                "r_pu": 0.01, "x_pu": 0.1, "b_pu": 0.0, "rate_a_mva": 0.0,
            },
        ],
        "generators": [
            {
                "key": "gen:1-1", "bus": 1, "id": "1", "p_mw": 50.0, "q_mvar": 0.0,
                "v_set_pu": 1.0, "q_min_mvar": -100.0, "q_max_mvar": 100.0,
                "mbase_mva": 100.0, "x_subtransient_pu": 0.2,
            },
            {
                "key": "gen:1-2", "bus": 1, "id": "2", "p_mw": 50.0, "q_mvar": 0.0,
                "v_set_pu": 1.0, "q_min_mvar": -100.0, "q_max_mvar": 100.0,
                "mbase_mva": 100.0, "x_subtransient_pu": 0.2,
            },
        ],
    }
    document = validate_case_document(data)
    raw = folder / "capacity.raw"
    write_raw_document(document, raw)
    state = veragrid_runtime().make_state(None, "test", None)
    state.load_exchange({
        "document": document.model_dump(mode="json", by_alias=True),
        "raw": str(raw),
        "dyr": None,
        "matpower": None,
        "native": None,
        "fingerprint": "test",
        "notes": [],
    })
    return state


@pytest.fixture(scope="module")
def ieee14_state(tmp_path_factory: pytest.TempPathFactory) -> Any:
    exchange = make_exchange(
        tmp_path_factory.mktemp("nodal-capacity-ieee14"),
        "ieee14/ieee14.raw",
        "ieee14/ieee14.dyr",
    )
    state = veragrid_runtime().make_state(None, "test", None)
    state.load_exchange(exchange)
    return state


def test_small_case_capacity_with_an_overloaded_base_case(tmp_path: Path) -> None:
    state = _small_state(tmp_path)
    answer = run_routine("veragrid", state, {
        "routine": "nodal_capacity",
        "options": {"kind": "generation", "buses": ["bus:2", "bus:3"]},
    })
    assert answer["converged"]
    # The two 50 MW reference units already send 100 MW through the only in-service
    # parallel branch, rated 40 MVA. Every MW added at bus 2 or bus 3 increases that
    # overload, so neither bus can host any generation; the unrated branch adds no limit.
    # The linear study's zero lower bound makes these values exact to 1e-4 MW.
    assert [row["key"] for row in answer["tables"]["buses"]] == ["bus:2", "bus:3"]
    for row in answer["tables"]["buses"]:
        assert row["capacity_mw"] == pytest.approx(0.0, abs=1e-4)


def test_ieee14_answers_the_requested_bus(ieee14_state: Any) -> None:
    answer = run_routine("veragrid", ieee14_state, {
        "routine": "nodal_capacity",
        "options": {"kind": "generation", "buses": ["bus:14"]},
    })
    assert answer["converged"]
    assert len(answer["tables"]["buses"]) == 1
    row = answer["tables"]["buses"][0]
    assert row["key"] == "bus:14"
    assert row["capacity_mw"] is not None and row["capacity_mw"] >= 0.0


def test_unknown_bus_is_refused_by_key(ieee14_state: Any) -> None:
    with pytest.raises(ElementValidationError, match="bus:999"):
        run_routine("veragrid", ieee14_state, {
            "routine": "nodal_capacity",
            "options": {"buses": ["bus:999"]},
        })
