"""Two grid connections of one network, each a reference bus, in the studies every engine has.

An optimal dispatch and the factors of a network take a reference for what it is, and answer as
if the case had one. The works buy at bus 3 at 40 $/MWh and sell at bus 1 at 60.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.integration.test_units_that_take_power import _outcomes, opened_case
from tests.unit.test_one_reference import _with_a_second_reference

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Any:
    folder: Path = tmp_path_factory.mktemp("two")
    document = _with_a_second_reference(20.0).model_dump(mode="json", by_alias=True)
    (folder / "two.tensa.json").write_text(json.dumps(document), encoding="utf-8")
    yield from opened_case(folder, "two.tensa.json")


@pytest.mark.parametrize("network_model", ["dc", "ac"])
def test_a_dispatch_buys_at_one_and_sells_at_the_other(client: Any, network_model: str) -> None:
    for one in _outcomes(client, "opf", {"network_model": network_model}):
        rows = one["document"]["tables"]["opf"]["generators"]
        given = {row["key"]: row["p_mw"] for row in rows}
        expected = {"gen:1-1": -35.0, "gen:2-1": 25.0, "gen:3-1": 20.0}
        assert given == pytest.approx(expected, abs=1e-2), one["engine"]


@pytest.mark.parametrize("routine", ["opf_series", "uc"])
def test_so_does_every_step_of_a_day(client: Any, routine: str) -> None:
    profile = [1.0, 0.5, 1.4]
    sold = sum(45.0 - 10.0 * factor for factor in profile)
    options = {"load_profile": profile, "network_model": "dc"} if routine == "uc" else {
        "load_profile": profile
    }
    for one in _outcomes(client, routine, options):
        cost = one["document"]["tables"]["study"]["summary"]["cost_usd"]
        assert cost == pytest.approx(3 * (25 * 30 + 20 * 40) - 60 * sold, abs=0.5), one["engine"]


@pytest.mark.parametrize(
    ("kind", "expected"),
    [("ptdf", {("branch:1-2-1", "bus:2"): -1.0, ("branch:2-3-1", "bus:3"): -1.0}), ("lodf", {})],
)
def test_the_factors_are_for_power_taken_out_at_the_larger(
    client: Any, kind: str, expected: dict[tuple[str, str], float]
) -> None:
    for one in _outcomes(client, "matrices", {"kind": kind}):
        matrix = one["document"]["tables"]["matrix"]
        found = {
            (row, column): value
            for row, values in zip(matrix["row_keys"], matrix["values"], strict=True)
            for column, value in zip(matrix["col_keys"], values, strict=True)
        }
        for place, value in expected.items():
            assert found[place] == pytest.approx(value, abs=1e-6), one["engine"]
        said = [note for note in one["notes"] if "taken out at Grid (bus:1)" in note]
        assert len(said) == (1 if kind == "ptdf" else 0), one["engine"]
