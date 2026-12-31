"""What the loads are in an eigenvalue analysis or a time-domain run on ANDES."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

andes = pytest.importorskip("andes")

from tensa.core.errors import TdsRequestError  # noqa: E402
from tensa.core.wrapper import Wrapper  # noqa: E402

_CASES = Path(andes.__file__).parent / "cases" / "ieee14"


def _wrapper() -> Wrapper:
    wrapper = Wrapper()
    wrapper.load_case(_CASES / "ieee14.raw", addfiles=[_CASES / "ieee14.dyr"])
    wrapper.run_pflow()
    return wrapper


def _damping(wrapper: Wrapper, load_model: str | None = None) -> list[float]:
    return sorted(mode.real for mode in wrapper.run_eig(load_model=load_model).eigenvalues)


def test_the_modes_do_not_depend_on_when_the_load_model_was_chosen() -> None:
    chosen_first = _damping(_wrapper(), "power")
    later = _wrapper()
    impedance = _damping(later)
    chosen_later = _damping(later, "power")
    assert chosen_later == pytest.approx(chosen_first, abs=1e-5)
    assert max(np.abs(np.subtract(impedance, chosen_later))) > 1e-2
    # What one analysis asked for is not what the next one gets.
    assert _damping(later) == pytest.approx(impedance, abs=1e-5)
    later.run_tds(tf=0.1)
    assert _damping(later, "power") == pytest.approx(chosen_first, abs=1e-5)


def test_none_is_what_the_case_came_with_and_a_run_keeps_its_model() -> None:
    wrapper = _wrapper()
    own = float(wrapper._require_loaded().PQ.config.p2p)
    wrapper.set_load_model("impedance" if own else "power")
    wrapper.set_load_model(None)
    assert wrapper._require_loaded().PQ.config.p2p == own
    wrapper.set_load_model("power")
    wrapper.run_tds(tf=0.1)
    wrapper.set_load_model(None)
    assert wrapper._require_loaded().PQ.config.p2p == 1.0
    wrapper.set_load_model("power")
    with pytest.raises(TdsRequestError, match="cannot change their model on the way"):
        wrapper.set_load_model("impedance")


def test_a_model_the_loads_have_no_parts_for_is_refused() -> None:
    with pytest.raises(TdsRequestError, match="'impedance' and 'power'"):
        _wrapper().set_load_model("as-case")
