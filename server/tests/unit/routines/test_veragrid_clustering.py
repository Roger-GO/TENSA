"""VeraGrid's representative steps against groups worked out by hand and by trial."""

from __future__ import annotations

import itertools
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import validate_case_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.routines import run_routine
from tensa.engines.veragrid.runtime import veragrid_runtime


@pytest.fixture(scope="module")
def state(tmp_path_factory: pytest.TempPathFactory) -> Any:
    """20 MW of load in service: 24 and -4 at bus 8, while 9 at bus 5 are switched off and
    the 7 at bus 6 are on a bus that is out of service."""
    document = validate_case_document({
        "tensa_case": 1, "name": "clustering", "base_mva": 100.0, "freq_hz": 60.0,
        "buses": [
            {"key": "bus:5", "number": 5, "vn_kv": 138.0, "type": "ref", "v_pu": 1.0},
            {"key": "bus:8", "number": 8, "vn_kv": 138.0, "type": "pq", "v_pu": 1.0},
            {
                "key": "bus:6", "number": 6, "vn_kv": 138.0, "type": "isolated",
                "in_service": False,
            },
        ],
        "lines": [{
            "key": "branch:5-8-1", "from": 5, "to": 8, "ckt": "1",
            "r_pu": 0.01, "x_pu": 0.1, "b_pu": 0.0, "rate_a_mva": 0.0,
        }],
        "generators": [{
            "key": "gen:5-1", "bus": 5, "id": "1", "p_mw": 20.0, "q_mvar": 0.0, "v_set_pu": 1.0,
        }],
        "loads": [
            {"key": "load:8-1", "bus": 8, "id": "1", "p_mw": 24.0, "q_mvar": 2.0},
            {"key": "load:8-2", "bus": 8, "id": "2", "p_mw": -4.0, "q_mvar": 0.0},
            {
                "key": "load:5-1", "bus": 5, "id": "1", "p_mw": 9.0, "q_mvar": 1.0,
                "in_service": False,
            },
            {"key": "load:6-1", "bus": 6, "id": "1", "p_mw": 7.0, "q_mvar": 1.0},
        ],
    })
    folder: Path = tmp_path_factory.mktemp("clustering")
    write_raw_document(document, folder / "case.raw")
    made = veragrid_runtime().make_state(None, "test", None)
    made.load_exchange({
        "document": document.model_dump(mode="json", by_alias=True),
        "raw": str(folder / "case.raw"), "dyr": None, "matpower": None, "native": None,
        "fingerprint": "test", "notes": [],
    })
    return made


def _run(state: Any, profile: list[float], points: int) -> dict[str, Any]:
    options = {"load_profile": profile, "points": points}
    return run_routine("veragrid", state, {"routine": "clustering", "options": options})


def test_groups_by_hand(state: Any) -> None:
    # Low steps 0.42, 0.50, 0.46 (mean 0.46: step 4), one peak of 1.5 (step 1), and 0.9, 1.0
    # with 0.98 (mean 0.96: step 5 is 0.02 away). Loads are 20 MW times the factor.
    answer = _run(state, [0.42, 1.5, 0.5, 0.9, 0.46, 0.98, 1.0], 3)
    steps = answer["tables"]["steps"]
    assert [row["step"] for row in steps] == [1, 4, 5]
    assert [row["probability"] for row in steps] == pytest.approx([1 / 7, 3 / 7, 3 / 7])
    assert [row["load_mw"] for row in steps] == pytest.approx([30.0, 9.2, 19.6])
    # Weighted: (30 + 3 * 9.2 + 3 * 19.6) / 7 = 16.6286; all: 20 * 5.76 / 7 = 16.4571.
    assert "16.6286 MW" in answer["notes"][1] and "16.4571 MW" in answer["notes"][1]


def test_groups_are_the_best_of_all_there_are(state: Any) -> None:
    """In one dimension the best groups are runs of the sorted steps, so all can be tried."""
    profile = [float(v) for v in np.random.default_rng(7).uniform(0.3, 1.4, 24)]
    order = np.argsort(profile)
    values = np.asarray(profile)[order]

    def spread(cuts: tuple[int, ...]) -> float:
        return sum(
            float(((part - part.mean()) ** 2).sum()) for part in np.split(values, list(cuts))
        )

    best = min(itertools.combinations(range(1, 24), 3), key=spread)
    expected = {}
    for part in np.split(order, list(best)):
        group = np.asarray(profile)[part]
        expected[int(part[np.argmin(abs(group - group.mean()))])] = len(part) / 24
    steps = _run(state, profile, 4)["tables"]["steps"]
    assert {row["step"]: row["probability"] for row in steps} == pytest.approx(expected)


def test_the_profile_stands_for_the_powers_of_the_buses() -> None:
    """What the module relies on: the groups of the bus powers are those of the factors."""
    from VeraGridEngine.Simulations.Clustering.clustering import kmeans_sampling

    factors = np.random.default_rng(3).uniform(0.2, 1.3, 100)
    loads = np.random.default_rng(4).normal(20.0, 40.0, 30)
    generation = np.random.default_rng(5).uniform(0.0, 90.0, 30)
    by_bus = kmeans_sampling(generation - np.outer(factors, loads), 6)
    by_factor = kmeans_sampling(factors[:, None], 6)
    for of_buses, of_factors in zip(by_bus, by_factor, strict=True):
        assert np.array_equal(of_buses, of_factors)


def test_every_step_kept_has_an_equal_weight(state: Any) -> None:
    steps = _run(state, [0.7, 1.1, 0.9], 3)["tables"]["steps"]
    assert [row["step"] for row in steps] == [0, 1, 2]
    assert [row["probability"] for row in steps] == pytest.approx([1 / 3] * 3)


@pytest.mark.parametrize(
    ("profile", "points"), [([0.5, 1.0], 3), ([1.0, 1.0, 1.0, 0.5], 3)]
)
def test_more_points_than_different_steps_are_refused(
    state: Any, profile: list[float], points: int
) -> None:
    with pytest.raises(ElementValidationError, match="more than the 2 different values"):
        _run(state, profile, points)
