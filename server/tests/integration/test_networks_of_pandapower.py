"""Networks pandapower makes and TENSA did not, against pandapower's own answer.

Each is made and solved by pandapower alone and saved by it. TENSA opens the file, and an engine
solves the document that comes of it. They have phase shifts of 150 degrees with no voltage
stored behind them, short cables, three-winding transformers, switches and low voltages.
"""

from __future__ import annotations

import warnings
from pathlib import Path

import pytest

from tensa.core.wrapper import Wrapper
from tensa.engines.open_file import read_case_file

pandapower = pytest.importorskip("pandapower")
pytestmark = pytest.mark.integration

#: The name of the network and the most a voltage may differ, in per unit.
NETWORKS = {
    "create_cigre_network_hv": 1e-8,
    "create_cigre_network_mv": 1e-8,
    "create_cigre_network_lv": 1e-8,
    "mv_oberrhein": 1e-8,
    "example_multivoltage": 1e-7,
    "example_simple": 1e-7,
    "case57": 1e-8,
    "case145": 1e-6,
    "case300": 1e-6,
    "case1354pegase": 1e-7,
}


@pytest.mark.parametrize("name", NETWORKS)
def test_andes_finds_the_voltages_pandapower_finds(name: str, tmp_path: Path) -> None:
    import pandapower.networks as networks

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        net = getattr(networks, name)()
        pandapower.runpp(net, tolerance_mva=1e-9)
        pandapower.to_json(net, str(tmp_path / "network.json"))
        document = read_case_file(tmp_path / "network.json").held.document

    wrapper = Wrapper(workspace=tmp_path)
    wrapper.load_document(document)
    result = wrapper.run_pflow(tolerance=1e-9)
    assert result.converged
    key_of = {str(idx): key for idx, key in result.keys["bus"].items()}
    found = {key_of[str(idx)]: volts for idx, volts in result.bus_voltages.items()}

    compared = 0
    for number, volts in net.res_bus.vm_pu.items():
        # A bus a closed switch joins to another is that other one.
        if volts == volts and f"bus:{number}" in found:
            assert found[f"bus:{number}"] == pytest.approx(volts, abs=NETWORKS[name]), number
            compared += 1
    assert compared >= len(document.buses) // 2


#: Networks with the short-circuit power of the grid that feeds them, and their fault levels.
FED_BY_A_GRID = ("create_cigre_network_lv", "create_cigre_network_mv")


@pytest.mark.parametrize("name", FED_BY_A_GRID)
def test_a_fault_draws_what_pandapower_says_it_draws(name: str, tmp_path: Path) -> None:
    """The grid is its short-circuit power and no machine, so nothing is asked of the user, and
    a file TENSA writes has it for pandapower alone."""
    import pandapower.networks as networks
    import pandapower.shortcircuit as faults

    from tensa.engines.pandapower.network import build_network
    from tensa.engines.pandapower.runtime import _handle_run_short_circuit
    from tensa.engines.pandapower.state import PandapowerState
    from tensa.engines.pandapower.write import network_for_file

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        net = getattr(networks, name)()
        pandapower.to_json(net, str(tmp_path / "network.json"))
        faults.calc_sc(net, case="max")
        own = {f"bus:{number}": ik for number, ik in net.res_bus_sc.ikss_ka.items()}
        document = read_case_file(tmp_path / "network.json").held.document

        state = PandapowerState(document=document, built=build_network(document))
        found = {row["key"]: row["ik_ka"] for row in _handle_run_short_circuit(state, {})["buses"]}
        again, _notes = network_for_file(document)
        faults.calc_sc(again, case="max")

    compared = [key for key in own if key in found]
    assert len(compared) >= 15
    assert [found[key] for key in compared] == pytest.approx([own[key] for key in compared], rel=1e-9)
    written = {f"bus:{number}": ik for number, ik in again.res_bus_sc.ikss_ka.items()}
    assert [written[key] for key in compared] == pytest.approx([own[key] for key in compared], rel=1e-6)
