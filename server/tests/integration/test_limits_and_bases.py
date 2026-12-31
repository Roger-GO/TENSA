"""A limit is in the case only where its file states one, and a new system is on the frequency
and the base it was started with."""

from __future__ import annotations

from pathlib import Path

import pytest

from tensa.api.schemas.cases import BlankSystemRequest
from tensa.core.wrapper import Wrapper
from tensa.engines.open_file import read_case_file

_MATPOWER = """function mpc = three
mpc.version = '2';
mpc.baseMVA = 100;
mpc.bus = [
 1 3 0 0 0 0 1 1 0 230 1 1.1 0.9;
 2 2 0 0 0 0 1 1 0 230 1 1.1 0.9;
 3 1 90 30 0 0 1 1 0 230 1 1.1 0.9;
];
mpc.gen = [
 1 0 0 9999 -9999 1 100 1 {top} 0 0 0 0 0 0 0 0 0 0 0 0;
 2 40 0 50 -20 1 100 1 80 10 0 0 0 0 0 0 0 0 0 0 0;
];
mpc.branch = [
 1 2 0.01 0.1 0 0 0 0 0 0 1 -360 360;
 2 3 0.01 0.1 0 0 0 0 0 0 1 -360 360;
 1 3 0.01 0.1 0 0 0 0 0 0 1 -360 360;
];
"""


@pytest.mark.parametrize("top", ["9999", "99999", "Inf", "1e10"])
def test_a_number_that_stands_for_no_limit_is_none(tmp_path: Path, top: str) -> None:
    file = tmp_path / "three.m"
    file.write_text(_MATPOWER.format(top=top), encoding="utf-8")
    first, second = read_case_file(file).held.document.generators
    assert (first.q_min_mvar, first.q_max_mvar) == (None, None)
    assert first.op is not None and first.op.p_max_mw is None
    assert (second.q_min_mvar, second.q_max_mvar) == (-20.0, 50.0)
    assert second.op is not None and (second.op.p_min_mw, second.op.p_max_mw) == (10.0, 80.0)


def test_a_limit_as_large_as_a_unit_can_be_is_kept(tmp_path: Path) -> None:
    file = tmp_path / "three.m"
    file.write_text(_MATPOWER.format(top="10000"), encoding="utf-8")
    unit = read_case_file(file).held.document.generators[0]
    assert unit.op is not None and unit.op.p_max_mw == 10000.0


def test_a_new_system_is_on_the_frequency_and_the_base_it_was_given(tmp_path: Path) -> None:
    wrapper = Wrapper(workspace=tmp_path)
    wrapper.create_blank(freq_hz=50.0, base_mva=20.0)
    wrapper.add_element("Bus", {"idx": 1, "Vn": 20.0})
    wrapper.add_element("Bus", {"idx": 2, "Vn": 20.0})
    wrapper.add_element("Slack", {"bus": 1, "v0": 1.0})
    wrapper.add_element("Line", {"bus1": 1, "bus2": 2, "r": 0.01, "x": 0.1})
    wrapper.add_element("PQ", {"bus": 2, "p0": 0.5, "q0": 0.1})
    document = wrapper.held.document
    assert (document.freq_hz, document.base_mva) == (50.0, 20.0)
    assert document.loads[0].p_mw == pytest.approx(10.0)
    system = wrapper._require_loaded()  # noqa: SLF001
    assert (system.config.freq, system.config.mva) == (50.0, 20.0)
    assert wrapper.run_pflow().converged
    # They stay through an undo, which builds the System again, and are those of the next one.
    wrapper.undo_last_edit()
    assert (wrapper.held.document.freq_hz, wrapper.held.document.base_mva) == (50.0, 20.0)
    wrapper.create_blank(replace=True)
    assert (wrapper.held.document.freq_hz, wrapper.held.document.base_mva) == (60.0, 100.0)


@pytest.mark.parametrize("wrong", [{"freq_hz": 0}, {"freq_hz": -50}, {"base_mva": 0}, {"base_mva": float("inf")}])
def test_a_base_no_system_has_is_refused(wrong: dict[str, float]) -> None:
    with pytest.raises(ValueError, match="greater than|less than|finite"):
        BlankSystemRequest(**wrong)
