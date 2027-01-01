"""An answer depends on the case and on what the request asks, never on what ran before it."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tensa.core.wrapper import Wrapper
from tests._alike import RUNTIMES, answers, options_for, states
from tests._engines import need
from tests._order import differences, with_switched_shunts
from tests._whole import whole_system

LIMITS = {"enforce_q_limits": True}


def _case(folder: Path) -> Wrapper:
    wrapper: Wrapper = states(with_switched_shunts(whole_system(3)), folder, "andes")["andes"]
    return wrapper


def _run(wrapper: Wrapper, **given: Any) -> Any:
    settings = {"tf": given.pop("tf", 0.2), "h": 0.01, **given}
    wrapper.start_tds(pflow=settings.pop("pflow", None))
    return wrapper.run_tds(**settings)


#: What may run on a case before something else does.
BEFORE = {
    "power flow": lambda wrapper: wrapper.run_pflow(),
    "power flow within the limits": lambda wrapper: wrapper.run_pflow(**LIMITS),
    "eigenvalues": lambda wrapper: wrapper.run_eig(),
    "run": _run,
    "run of another integrator": lambda wrapper: _run(wrapper, integrator="qndf", h=None, tf=1.0),
}


@pytest.mark.parametrize("before", BEFORE)
def test_the_case_every_engine_is_handed_is_the_case_alone(before: str, tmp_path: Path) -> None:
    """With what a power flow of ANDES settles, the blocks of a switched shunt, not in it."""
    wrapper = _case(tmp_path)
    first = wrapper.exchange()
    BEFORE[before](wrapper)
    assert wrapper.exchange() == first
    solution = wrapper.solution()
    assert solution is not None
    position = {shunt["key"]: shunt["b_mvar"] for shunt in first["document"]["shunts"]}
    assert len(solution.blocks) == 2
    assert all(abs(b - position[key]) > 1.0 for key, (_g, b) in solution.blocks.items())


def _pandapower(wrapper: Wrapper) -> Any:
    need("pandapower")
    runtime = RUNTIMES["pandapower"]()
    state = runtime.make_state(None, None, None)
    runtime.dispatch(state, "load_exchange", wrapper.exchange(), None, None, None)
    return runtime.dispatch(state, "run_pflow", {}, None, None, None)


def test_the_power_flow_of_another_engine_is_the_same_before_and_after(tmp_path: Path) -> None:
    wrapper = _case(tmp_path)
    first = _pandapower(wrapper)
    wrapper.run_pflow(**LIMITS)
    wrapper.run_eig()
    assert first["converged"] and differences(first, _pandapower(wrapper)) == []


def test_a_file_of_the_solved_state_has_the_blocks_that_are_in(tmp_path: Path) -> None:
    wrapper = _case(tmp_path)
    given = {shunt.key: shunt.b_mvar for shunt in wrapper.case_document().shunts}
    wrapper.run_pflow()
    solution = wrapper.solution()
    assert solution is not None
    saved = {shunt.key: shunt.b_mvar for shunt in wrapper._as_solved().shunts}  # noqa: SLF001
    for key, (_g, b) in solution.blocks.items():
        assert saved[key] == pytest.approx(b) and saved[key] != pytest.approx(given[key])
    assert {key: b for key, b in saved.items() if key not in solution.blocks} == {
        key: b for key, b in given.items() if key not in solution.blocks
    }
    wrapper.save_case("raw", str(tmp_path / "solved.raw"))
    said = wrapper.save_notes
    assert [note for note in said if "blocks the last power flow switched in" in note], said


@pytest.mark.parametrize("before", BEFORE)
def test_a_run_is_the_one_a_case_nothing_ran_on_gives(before: str, tmp_path: Path) -> None:
    fresh, used = (_case(tmp_path) for _ in range(2))
    alone = _run(fresh)
    BEFORE[before](used)
    later = _run(used)
    assert (later.converged, later.final_t) == (alone.converged, alone.final_t)
    ours, theirs = (one._require_loaded().dae for one in (used, fresh))  # noqa: SLF001
    assert ours.ts.t[0] == 0.0 and list(ours.ts.t) == list(theirs.ts.t)
    assert ours.ts.y == pytest.approx(theirs.ts.y, abs=1e-9)
    assert ours.ts.x == pytest.approx(theirs.ts.x, abs=1e-9)


def test_an_analysis_starts_from_the_power_flow_the_request_describes(tmp_path: Path) -> None:
    """And from the one without settings where it describes none, whatever ran last."""
    wrapper = _case(tmp_path)

    def held() -> int:
        wrapper.run_eig(pflow=LIMITS if asked else None)
        ss = wrapper._require_loaded()  # noqa: SLF001
        return int(ss.PV.qlim.zl.sum() + ss.PV.qlim.zu.sum())

    asked = False
    freely = held()
    asked = True
    within = held()
    asked = False
    assert within != freely and held() == freely


def _told(study: str, before: str | None, folder: Path) -> dict[str, Any]:
    folder.mkdir()
    wrapper = _case(folder)
    if before is not None:
        BEFORE[before](wrapper)
    told = answers({"andes": wrapper}, study, options_for(whole_system(3), study))["andes"]
    assert isinstance(told, dict), told
    return told


@pytest.mark.parametrize("before", BEFORE)
@pytest.mark.parametrize("study", ["se", "cpf"])
def test_a_study_starts_from_the_power_flow(study: str, before: str, tmp_path: Path) -> None:
    fresh = _told(study, None, tmp_path / "fresh")
    later = _told(study, before, tmp_path / "later")
    assert later["summary"] == pytest.approx(fresh["summary"])


@pytest.mark.parametrize("before", BEFORE)
def test_measurements_stay_through_a_run(before: str, tmp_path: Path) -> None:
    wrapper = _case(tmp_path)
    wrapper.generate_measurements_from_pflow(noise_seed=1)
    first = wrapper.run_se()
    BEFORE[before](wrapper)
    assert wrapper.run_se().residuals == pytest.approx(first.residuals)
