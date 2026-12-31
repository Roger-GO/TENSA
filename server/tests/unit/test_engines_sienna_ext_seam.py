"""What the seam makes of a request on its way to the engine that runs it.

One body serves every engine: a field an engine has nothing for is refused by name before the
engine starts, and a method two engines call otherwise has the name of the one that runs. The
schema half of ``ext_sienna`` is held by ``test_engines_sienna_ext.py``.
"""

from __future__ import annotations

from typing import Any

import pytest

from tensa.core.errors import AndesAppError, PflowRequestError, TdsRequestError
from tensa.engines.arguments import arguments_for
from tensa.engines.sienna.runtime import _handle_run_tds

pytestmark = pytest.mark.unit

_EXT = {"dynamic_branches": [{"target": "branch:7-8-1"}], "inverters": []}


def test_newton_has_the_name_of_the_engine_that_runs() -> None:
    for asked in ("NR", "newton", "ac"):
        for engine, name in {
            "andes": "NR", "sienna": "newton", "pandapower": "newton", "veragrid": "newton",
        }.items():  # fmt: skip
            assert arguments_for(engine, "run_pflow", {"method": asked})["method"] == name
    # Another name is the engine's to take or to refuse.
    assert arguments_for("andes", "run_pflow", {"method": "NK"}) == {"method": "NK"}


@pytest.mark.parametrize(
    ("engine", "op", "args", "named"),
    [
        ("pandapower", "run_pflow", {"flat_start": True}, "pandapower does not take flat_start"),
        ("veragrid", "run_pflow", {"n_factorize": 4}, "VeraGrid does not take n_factorize"),
        ("andes", "run_tds", {"tf": 1.0, "ext_sienna": _EXT}, "ANDES does not take it"),
        ("veragrid", "run_tds", {"tf": 1.0, "ext_sienna": _EXT}, "does not take ext_sienna"),
        ("veragrid", "run_tds", {"tf": 1.0, "dae_vars": ["v Bus 1"]}, "does not take dae_vars"),
        ("veragrid", "run_tds", {"tf": 1.0, "integrator": "bdf"}, "does not take integrator"),
    ],
)
def test_what_an_engine_would_pass_over_is_refused(
    engine: str, op: str, args: dict[str, Any], named: str
) -> None:
    with pytest.raises((PflowRequestError, TdsRequestError), match=named):
        arguments_for(engine, op, args)


def test_a_run_of_veragrid_has_its_words() -> None:
    assert arguments_for("veragrid", "run_tds", {"tf": 2.0, "h": 0.01, "integrator": "trapezoidal"}) == {
        "t_end": 2.0, "step": 0.01, "load_model": "impedance",
    }  # fmt: skip
    args = {"tf": 2.0, "ext_sienna": _EXT}
    assert arguments_for("sienna", "run_tds", args) == args


def test_streamed_run_refuses_ext_sienna() -> None:
    # The streaming arm of the Sienna runtime refuses the block by name,
    # before a plan is built (which would need a bridge).
    with pytest.raises(AndesAppError) as excinfo:
        _handle_run_tds(
            state=None,  # type: ignore[arg-type]  # never reached: the refusal precedes any state use
            args={
                "stream": True,
                "tf": 1.0,
                "ext_sienna": {"dynamic_branches": [], "inverters": []},
            },
            abort_event=None,
            data=object(),
            seq=object(),
        )
    assert str(excinfo.value) == "ext.sienna is not taken on a streamed run yet; run it batch"
