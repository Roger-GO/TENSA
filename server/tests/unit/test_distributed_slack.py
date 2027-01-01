"""The shared slack: one rule, held by every engine that offers it."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from tensa.engines.case_doc import CaseDocument, validate_case_document
from tensa.engines.distributed_slack import islands, share_the_slack, slack_weights
from tensa.engines.pandapower.runtime import pandapower_runtime
from tensa.engines.veragrid.runtime import veragrid_runtime
from tests._engines import need
from tests._exchange import make_exchange


def _document(limits: tuple[float | None, ...], join: bool = True) -> CaseDocument:
    return validate_case_document(
        {
            "tensa_case": 1, "name": "three units", "base_mva": 100.0, "freq_hz": 60.0,
            "buses": [
                {"key": f"bus:{n}", "number": n, "vn_kv": 110.0, "type": "ref" if n == 1 else "pv"}
                for n in (1, 2, 3)
            ],
            "lines": [
                {"key": f"branch:{a}-{b}-1", "from": a, "to": b, "ckt": "1",
                 "r_pu": 0.0, "x_pu": 0.1, "b_pu": 0.0, "in_service": on}
                for a, b, on in ((1, 2, True), (2, 3, join))
            ],
            "generators": [
                {"key": f"gen:{n}-1", "bus": n, "id": "1", "p_mw": 10.0 * n, "v_set_pu": 1.0,
                 "op": None if limit is None else {"p_max_mw": limit}}
                for n, limit in zip((1, 2, 3), limits, strict=True)
            ],
        }
    )


def test_the_weights_are_the_limits_where_every_unit_has_one() -> None:
    assert slack_weights(_document((50.0, 150.0, 200.0)))[0] == {
        "gen:1-1": 50.0, "gen:2-1": 150.0, "gen:3-1": 200.0,
    }
    weights, what = slack_weights(_document((50.0, None, 200.0)))
    assert set(weights.values()) == {1.0} and "equal" in what


def test_a_bus_belongs_to_the_island_its_branches_in_service_make() -> None:
    joined, parted = islands(_document((1.0, 1.0, 1.0))), islands(_document((1.0, 1.0, 1.0), join=False))
    assert len(set(joined.values())) == 1
    assert parted[1] == parted[2] != parted[3]


def test_the_units_of_the_island_share_what_the_schedule_leaves() -> None:
    """A network without losses that is 40 MW short: 1/8, 3/8 and 4/8 of it each. With bus 3
    on its own, the two units left share it 1 to 3 and the third keeps its schedule."""

    def solve(schedule: Mapping[str, float]) -> dict[str, Any]:
        demand = 100.0 if joined else 70.0
        rest = demand - schedule["gen:2-1"] - (schedule["gen:3-1"] if joined else 0.0)
        powers = {**schedule, "gen:1-1": rest}
        return {
            "converged": True, "generator_outputs": {key: {"p": p} for key, p in powers.items()}
        }

    joined = True
    answer = share_the_slack(_document((50.0, 150.0, 200.0)), solve)["generator_outputs"]
    assert [answer[f"gen:{n}-1"]["p"] for n in (1, 2, 3)] == pytest.approx([15.0, 35.0, 50.0])
    joined = False
    answer = share_the_slack(_document((50.0, 150.0, 200.0), join=False), solve)["generator_outputs"]
    assert [answer[f"gen:{n}-1"]["p"] for n in (1, 2, 3)] == pytest.approx([20.0, 50.0, 30.0])


@pytest.mark.parametrize("case", ["ieee14/ieee14.raw", "ieee39/ieee39.raw"])
def test_two_engines_share_the_slack_alike(tmp_path: Path, case: str) -> None:
    need("pandapower", "veragrid")
    exchange = make_exchange(tmp_path, case)
    document = validate_case_document(exchange["document"])
    weights, _what = slack_weights(document)
    answers = []
    for runtime in (pandapower_runtime(), veragrid_runtime()):
        state = runtime.make_state(None, "test", None)
        runtime.dispatch(state, "load_exchange", exchange, None, None, None)
        options = {"tolerance": 1e-10}
        shared = runtime.dispatch(
            state, "run_pflow", {**options, "distributed_slack": True}, None, None, None
        )
        plain = runtime.dispatch(state, "run_pflow", options, None, None, None)
        assert shared["converged"] and plain["converged"]
        scheduled = {unit.key: unit.p_mw for unit in document.generators if unit.in_service}
        part = {
            key: (shared["generator_outputs"][key]["p"] - float(p or 0.0)) / weights[key]
            for key, p in scheduled.items()
        }
        assert max(part.values()) - min(part.values()) < 1e-9
        # The schedule is put back: a power flow after it leaves the rest to the reference.
        reference = {bus.number for bus in document.buses if bus.type == "ref"}
        for unit in document.generators:
            if unit.in_service and unit.bus not in reference:
                assert plain["generator_outputs"][unit.key]["p"] == pytest.approx(unit.p_mw)
        balance = shared["summary"]
        assert balance["generation_p"] == pytest.approx(
            balance["load_p"] + balance["loss_p"] + balance["shunt_p"], abs=1e-4
        )
        answers.append(shared)
    for key, voltage in answers[0]["bus_voltages"].items():
        assert answers[1]["bus_voltages"][key] == pytest.approx(voltage, abs=1e-6)
    for key, output in answers[0]["generator_outputs"].items():
        assert answers[1]["generator_outputs"][key]["p"] == pytest.approx(output["p"], abs=1e-3)
