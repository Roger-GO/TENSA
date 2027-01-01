"""An optimal power flow pandapower's solver stops on is answered with its costs scaled."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests._bare_cases import whole_case
from tests._exchange import document_exchange, loaded_state

pytestmark = pytest.mark.unit
pytest.importorskip("pandapower")

from tensa.engines.pandapower.opf import OptimalPowerFlow  # noqa: E402


def _ring(costs: list[dict[str, Any]]) -> dict[str, Any]:
    """A bus for each cost, in a ring with no ratings: a unit of 100 MW and 85 MW of load on each."""
    bare = whole_case(machines=False).model_dump(mode="json", by_alias=True)
    buses = range(1, len(costs) + 1)
    return bare | {name: [] for name, value in bare.items() if isinstance(value, list)} | {
        "buses": [
            {"key": f"bus:{bus}", "number": bus, "vn_kv": 110.0, "type": "ref" if bus == 1 else "pq"}
            for bus in buses
        ],
        "lines": [
            {"key": f"branch:{bus}-{bus % len(costs) + 1}-1", "from": bus, "to": bus % len(costs) + 1,
             "ckt": "1", "r_pu": 0.0, "x_pu": 0.1, "b_pu": 0.0}
            for bus in buses
        ],
        "generators": [
            {"key": f"gen:{bus}-1", "bus": bus, "id": "1", "p_mw": 0.0, "v_set_pu": 1.0, "mbase_mva": 100.0,
             "q_min_mvar": -100.0, "q_max_mvar": 100.0,
             "op": {"p_min_mw": 0.0, "p_max_mw": 100.0, "cost": cost}}
            for bus, cost in zip(buses, costs, strict=True)
        ],
        "loads": [
            {"key": f"load:{bus}-1", "bus": bus, "id": "1", "p_mw": 85.0, "q_mvar": 0.0} for bus in buses
        ],
    }


def _linear(slope: float) -> dict[str, Any]:
    return {"kind": "polynomial", "coefficients": [slope, 7.0]}


def _in_pieces(slope: float) -> dict[str, Any]:
    return {"kind": "piecewise", "points": [[0.0, 0.0], [50.0, 50.0 * slope], [100.0, 100.0 * slope]]}


@pytest.mark.parametrize("model", ["dc", "ac"])
@pytest.mark.parametrize("cost", [_linear, _in_pieces])
@pytest.mark.parametrize("level", [100.0, 10_000.0])
def test_dear_units_are_dispatched_in_the_order_of_their_costs(
    tmp_path: Path, model: str, cost: Any, level: float
) -> None:
    document = _ring([cost(level * (unit + 1)) for unit in range(4)])
    state = loaded_state("pandapower", document_exchange(tmp_path, document))
    problem = OptimalPowerFlow(state.require_built(), model, v_min_pu=0.9, v_max_pu=1.1)
    net = problem.built.net
    given = net.poly_cost.copy(), net.pwl_cost.copy()
    assert problem.solve() is None
    # 340 MW of load and no losses: the three cheapest run full, and the last one sets the price.
    outputs = problem.outputs()
    assert [outputs[f"gen:{bus}-1"] for bus in (1, 2, 3, 4)] == pytest.approx([100.0, 100.0, 100.0, 40.0], abs=1e-3)
    assert net.res_bus["lam_p"].to_numpy() == pytest.approx(4 * level, rel=1e-4)
    # The costs of the case are what the network holds afterwards.
    assert net.poly_cost.equals(given[0]) and net.pwl_cost.equals(given[1])


def test_the_solver_stops_on_this_ring_with_the_costs_as_they_are(tmp_path: Path) -> None:
    document = _ring([_linear(100.0 * (unit + 1)) for unit in range(4)])
    state = loaded_state("pandapower", document_exchange(tmp_path, document))
    assert OptimalPowerFlow(state.require_built(), "dc")._run() is not None


def test_a_load_beyond_the_units_has_no_answer_either_way(tmp_path: Path) -> None:
    document = _ring([_linear(100.0)] * 4)
    for load in document["loads"]:
        load["p_mw"] = 120.0
    state = loaded_state("pandapower", document_exchange(tmp_path, document))
    assert OptimalPowerFlow(state.require_built(), "dc").solve() is not None
