"""An analysis that starts from the power flow gives one answer, whatever ran before it."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tensa.core.wrapper import Wrapper
from tests._alike import answers, options_for, states
from tests._whole import whole_system


def _after(moves: str, folder: Path) -> Wrapper:
    wrapper: Wrapper = states(whole_system(3), folder)["andes"]
    wrapper.run_pflow()
    if moves == "run":
        wrapper.run_tds(tf=1.0, h=1 / 120)
    elif moves == "eigenvalues":
        wrapper.run_eig()
    return wrapper


def _told(study: str, moves: str, folder: Path) -> dict[str, Any]:
    folder.mkdir()
    options = options_for(whole_system(3), study)
    told = answers({"andes": _after(moves, folder)}, study, options)["andes"]
    assert isinstance(told, dict), told
    return told


@pytest.mark.parametrize("moves", ["run", "eigenvalues"])
@pytest.mark.parametrize("study", ["se", "cpf"])
def test_a_study_starts_from_the_power_flow(study: str, moves: str, tmp_path: Path) -> None:
    fresh = _told(study, "none", tmp_path / "fresh")
    later = _told(study, moves, tmp_path / "later")
    assert later["summary"] == pytest.approx(fresh["summary"])


@pytest.mark.parametrize("moves", ["run", "eigenvalues"])
def test_measurements_stay_through_a_run(moves: str, tmp_path: Path) -> None:
    wrapper = _after("none", tmp_path)
    wrapper.generate_measurements_from_pflow(noise_seed=1)
    before = wrapper.run_se()
    wrapper.run_tds(tf=1.0, h=1 / 120) if moves == "run" else wrapper.run_eig()
    after = wrapper.run_se()
    assert after.residuals == pytest.approx(before.residuals)
