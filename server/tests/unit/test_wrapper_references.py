"""Where a unit's references are in ANDES, and what a switch does at a time."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

andes = pytest.importorskip("andes")

from tensa.core.disturbance import ToggleSpec  # noqa: E402
from tensa.core.errors import DisturbanceValidationError  # noqa: E402
from tensa.core.wrapper import Wrapper  # noqa: E402

_CASES = Path(andes.__file__).parent / "cases"


def _wrapper(raw: str, dyr: str) -> Wrapper:
    wrapper = Wrapper()
    wrapper.load_case(_CASES / raw, addfiles=[_CASES / dyr])
    return wrapper


def _reference(wrapper: Wrapper, signal: str) -> dict[str, Any]:
    return wrapper.setpoint_target(wrapper._require_loaded(), "gen:2-1", signal)


def test_each_reference_is_on_the_model_that_reads_it() -> None:
    wrapper = _wrapper("ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    ss = wrapper._require_loaded()
    entries = [entry for entry in wrapper.keys().entries() if entry.key.startswith("gen:2-1/")]
    roles = {entry.key.split("/")[1]: entry for entry in entries}
    governor, exciter = _reference(wrapper, "p_ref"), _reference(wrapper, "v_ref")
    assert (governor["model"], str(governor["dev"])) == (
        roles["governor"].model, str(roles["governor"].idx),
    )
    assert exciter["model"] == roles["exciter"].model
    assert _reference(wrapper, "omega_ref") == {**governor, "src": "wref0"}
    # Asking keeps nothing: an element may be added after it.
    assert all("_ctrl_cache" not in group.__dict__ for group in ss.groups.values())
    with pytest.raises(DisturbanceValidationError, match="gen:2-1.*q_ref"):
        _reference(wrapper, "q_ref")


def _with_governor(model: str, params: dict[str, Any]) -> Wrapper:
    """Four classical machines, the first with the only governor."""
    wrapper = _wrapper("kundur/kundur.raw", "kundur/kundur_gencls.dyr")
    machines = [entry.idx for entry in wrapper.topology_snapshot().generators if entry.kind == "GENCLS"]
    for machine in machines:
        wrapper.edit_element("GENCLS", machine, {"D": 20.0})
    wrapper.add_element(model, {"idx": "added", "syn": machines[0], **params})
    return wrapper


@pytest.mark.parametrize("model", ["TGOV1", "TGOV1N", "IEEEG1", "HYGOV", "GAST"])
def test_a_step_of_the_power_reference_raises_the_turbine_by_it(model: str) -> None:
    """Less what the droop takes back at the speed the system settles at."""
    params: dict[str, Any] = {"At": 1.2, "R": 0.9} if model == "HYGOV" else {}
    wrapper = _with_governor(model, params)
    wrapper.add_neutral_disturbance(
        {"kind": "setpoint", "target": "gen:1-1", "signal": "p_ref", "t": 0.5, "method": "+", "value": 0.03}
    )
    wrapper.run_pflow()
    wrapper.run_tds(tf=0.4)
    before = float(getattr(wrapper._require_loaded(), model).pout.v[0])
    wrapper.run_tds(tf=120.0)
    # Read again: each run has a System of its own.
    governor = getattr(wrapper._require_loaded(), model)
    gain = float(governor.K.v[0]) if model == "IEEEG1" else 1.0 / float(governor.R.v[0])
    if model == "HYGOV":
        gain *= float(governor.At.v[0])
    speed = float(governor.omega.v[0]) - 1.0
    assert abs(speed) > 1e-5
    assert float(governor.pout.v[0]) - before == pytest.approx(0.03 - speed * gain, abs=1e-3)


def test_a_reference_no_equation_reads_is_refused() -> None:
    wrapper = _with_governor("HYGOV4", {})
    with pytest.raises(DisturbanceValidationError, match="HYGOV4"):
        wrapper.setpoint_target(wrapper._require_loaded(), "gen:1-1", "p_ref")


def test_a_unit_without_controls_has_its_mechanical_power_and_no_voltage_reference() -> None:
    wrapper = _wrapper("kundur/kundur.raw", "kundur/kundur_gencls.dyr")
    ss = wrapper._require_loaded()
    assert wrapper.setpoint_target(ss, "gen:1-1", "p_ref")["src"] == "tm0"
    with pytest.raises(DisturbanceValidationError, match="gen:1-1.*v_ref"):
        wrapper.setpoint_target(ss, "gen:1-1", "v_ref")


def test_what_a_switch_does_depends_on_the_ones_before_it() -> None:
    wrapper = _wrapper("ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    # The case's own events switch the first line.
    line = wrapper.topology_snapshot().lines[1]
    for t in (2.0, 1.0, 3.0):
        wrapper.add_disturbance(ToggleSpec(kind="toggle", model="Line", dev_idx=line.idx, t=t))
    assert {row["t"]: row["kind"] for row in wrapper.told()} == {
        1.0: "branch_trip", 2.0: "branch_close", 3.0: "branch_trip",
    }  # fmt: skip
