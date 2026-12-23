"""Every engine solves the same system, whatever is awkward about it.

What is switched off, the base a value is on, the name of a bus and the number of a bus are
all said differently from one engine and one file to the next. The power flow of each is held
to ANDES's, bus by bus and branch by branch, by the keys of the case.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("andes")

from tensa.engines.registry import engine_unavailable_reason, load_runtime  # noqa: E402
from tests._awkward import AWKWARD, opened  # noqa: E402
from tests._exchange import exchange_of, loaded_state, power_flow_of  # noqa: E402


@pytest.mark.parametrize("engine", ["pandapower", "veragrid"])
@pytest.mark.parametrize("name", sorted(AWKWARD))
def test_the_power_flow_is_that_of_andes(name: str, engine: str, tmp_path: Path) -> None:
    if (reason := engine_unavailable_reason(engine)) is not None:
        pytest.skip(reason)
    wrapper = opened(tmp_path, *AWKWARD[name])
    expected = power_flow_of(wrapper)
    exchange = exchange_of(wrapper, tmp_path)

    state = loaded_state(engine, exchange)
    found = load_runtime(engine).dispatch(state, "run_pflow", {"tolerance": 1e-8}, None, None, None)
    assert found["converged"]
    assert found["bus_voltages"].keys() == expected["bus"].keys()
    for key, (voltage, angle) in expected["bus"].items():
        assert found["bus_voltages"][key] == pytest.approx(voltage, abs=1e-6), key
        assert found["bus_angles"][key] == pytest.approx(angle, abs=1e-6), key
    for key, (p, q, _p_to, _q_to) in expected["branch"].items():
        flow = found["line_flows"][key]
        assert (flow["p"], flow["q"]) == pytest.approx((p, q), abs=1e-3), key
