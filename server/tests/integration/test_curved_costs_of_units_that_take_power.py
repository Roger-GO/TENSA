"""A quadratic cost of a unit that also takes power, in the dispatches of every engine.

One MWh more costs 60 + p at the grid and 30 + 2 q at the works, so with a load of d the works
gives (30 + d) / 3 and the grid takes what is left. A cost that is one straight line over the
whole of a unit's range would have the works at its limit of 25 MW.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.integration.test_units_that_take_power import _document, _outcomes, opened_case

pytestmark = pytest.mark.integration

_PROFILE = [1.0, 0.5, 1.4]


def _least(load: float) -> tuple[float, float, float]:
    """What the grid and the works give at the least cost, and the cost."""
    works = (30.0 + load) / 3.0
    grid = load - works
    return grid, works, 0.5 * grid**2 + 60.0 * grid + works**2 + 30.0 * works


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Any:
    folder: Path = tmp_path_factory.mktemp("curved")
    document = _document()
    for unit, terms in zip(document["generators"], ([0.5, 60.0, 0.0], [1.0, 30.0, 0.0]), strict=True):
        unit["op"]["cost"]["coefficients"] = terms
    (folder / "curved.tensa.json").write_text(json.dumps(document), encoding="utf-8")
    yield from opened_case(folder, "curved.tensa.json")


def test_a_dispatch(client: Any) -> None:
    grid, works, cost = _least(10.0)
    for one in _outcomes(client, "opf", {"network_model": "dc"}):
        table = one["document"]["tables"]["opf"]
        given = {row["key"]: row["p_mw"] for row in table["generators"]}
        assert given == pytest.approx({"gen:1-1": grid, "gen:2-1": works}, abs=2.1), one["engine"]
        assert table["objective_usd_h"] == pytest.approx(cost, rel=0.01), one["engine"]


@pytest.mark.parametrize(
    ("routine", "more"),
    [
        ("opf_series", {}),
        ("uc", {}),
        ("sddp", {"storage": [{
            "name": "small", "bus": "bus:2", "p_max_mw": 1e-3, "energy_mwh": 1e-3, "start_pct": 0.0,
            "efficiency_pct": 100.0,
        }]}),
    ],
)  # fmt: skip
def test_every_step_of_a_day(client: Any, routine: str, more: dict[str, Any]) -> None:
    cost = sum(_least(10.0 * factor)[2] for factor in _PROFILE)
    for one in _outcomes(client, routine, {"load_profile": _PROFILE, **more}):
        summary = one["document"]["tables"]["study"]["summary"]
        assert summary["cost_usd"] == pytest.approx(cost, rel=0.01), one["engine"]
