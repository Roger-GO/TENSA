"""An optimal power flow holds a branch to its rating with what the branch has to earth.

pandapower's transformer has no charging of its own, so what the case gives one stands beside it
as shunts. The power at its ends that is held to the rating is the one that is reported."""

from __future__ import annotations

import warnings

import pytest

from tensa.engines.case_doc import validate_case_document
from tensa.engines.pandapower.convert import opf_result
from tensa.engines.pandapower.network import build_network
from tensa.engines.pandapower.opf import OptimalPowerFlow

pytest.importorskip("pandapower")


@pytest.mark.parametrize("charging", [0.0, 0.3, -0.3])
def test_the_loading_of_a_full_transformer_is_its_rating(charging: float) -> None:
    """A cheap unit behind a transformer of 60 MVA, a dear one at the load of 100 MW."""

    def unit(bus: int, price: float) -> dict[str, object]:
        cost = {"kind": "polynomial", "coefficients": [price, 0.0]}
        return {"key": f"gen:{bus}-1", "bus": bus, "id": "1", "v_set_pu": 1.0, "q_min_mvar": -80.0,
                "q_max_mvar": 80.0, "op": {"p_min_mw": 0.0, "p_max_mw": 200.0, "cost": cost}}  # fmt: skip

    document = validate_case_document({
        "tensa_case": 1, "name": "full", "base_mva": 100.0, "freq_hz": 50.0,
        "buses": [
            {"key": "bus:1", "number": 1, "vn_kv": 110.0, "type": "ref"},
            {"key": "bus:2", "number": 2, "vn_kv": 20.0, "type": "pv"},
        ],
        "transformers": [{"key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1", "r_pu": 0.01,
                          "x_pu": 0.1, "b_pu": charging, "tap": 1.0, "rate_a_mva": 60.0}],
        "generators": [unit(1, 10.0), unit(2, 50.0)],
        "loads": [{"key": "load:2-1", "bus": 2, "id": "1", "p_mw": 100.0, "q_mvar": 40.0}],
    })  # fmt: skip
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        problem = OptimalPowerFlow(build_network(document), "ac", v_min_pu=0.9, v_max_pu=1.1)
        assert problem.solve() is None
        (branch,) = opf_result(problem.built, "ac")["branches"]
    assert branch["loading_pct"] == pytest.approx(100.0, abs=1e-3)
