"""A case that has no power flow has none in any VeraGrid study.

VeraGrid 7.0.4 goes from one method to the next when a power flow fails, and calls what the
last one, a linear one, makes of it converged. Here two buses that hold 1 pu are joined by
0.1 pu and by 0.2 pu, which carry 1500 MW at the most, and the load of one is 9000 MW.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tensa.engines.case_doc import validate_case_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.veragrid.runtime import veragrid_runtime


def _state(folder: Path) -> Any:
    unit = {"id": "1", "q_mvar": 0.0, "v_set_pu": 1.0, "x_subtransient_pu": 0.2, "mbase_mva": 100.0}
    document = validate_case_document({
        "tensa_case": 1, "name": "too much", "base_mva": 100.0, "freq_hz": 50.0,
        "buses": [
            {"key": f"bus:{n}", "number": n, "vn_kv": 110.0, "type": kind, "v_pu": 1.0}
            for n, kind in ((10, "ref"), (20, "pq"), (30, "pv"))
        ],
        "lines": [
            {"key": f"branch:{a}-{b}-1", "from": a, "to": b, "ckt": "1", "r_pu": 0.0,
             "x_pu": 0.1, "b_pu": 0.0, "rate_a_mva": 100.0}
            for a, b in ((10, 20), (20, 30), (30, 10))
        ],
        "generators": [
            {"key": "gen:10-1", "bus": 10, "p_mw": 0.0, **unit},
            {"key": "gen:30-1", "bus": 30, "p_mw": 10.0, **unit},
        ],
        "loads": [
            {"key": "load:30-1", "bus": 30, "id": "1", "p_mw": 9000.0, "q_mvar": 0.0},
        ],
    })
    write_raw_document(document, folder / "case.raw")
    state = veragrid_runtime().make_state(None, "test", None)
    state.load_exchange({
        "document": document.model_dump(mode="json", by_alias=True),
        "raw": str(folder / "case.raw"), "dyr": None, "matpower": None, "native": None,
        "fingerprint": "test", "notes": [],
    })
    return state


_SEQUENCE = {
    "line_r0_r1": 3.0, "line_x0_x1": 3.0, "line_b0_b1": 0.6, "transformer_connection": "YNyn",
    "transformer_x0_x1": 1.0, "machine_x2_x1": 1.0, "machine_x0_x1": 0.5,
}


@pytest.mark.parametrize(
    ("study", "options"),
    [
        ("stochastic_pflow", {"load_sigma_pct": 1.0, "samples": 10}),
        ("cascade", {"outages": ["branch:20-30-1"]}),
        ("cpf", {}),
        ("emt_eig", _SEQUENCE),
    ],
)
def test_a_study_does_not_answer_for_it(tmp_path: Path, study: str, options: dict[str, Any]) -> None:
    from tensa.engines.routines import run_routine

    answer = run_routine("veragrid", _state(tmp_path), {"routine": study, "options": options})
    assert answer["converged"] is False


def test_nor_does_the_short_circuit(tmp_path: Path) -> None:
    answer = veragrid_runtime().dispatch(
        _state(tmp_path), "run_short_circuit", {"x_fault_pu": 0.0}, None, None, None
    )
    assert answer["converged"] is False


def test_a_reason_is_told_without_the_log_it_came_with() -> None:
    from tensa.engines.veragrid.grid import reason_of

    logged = (
        "The power flow did not converge: 09:52:10 Information: Using the limited support method   \n"
        "09:52:10 Error: Did not converge, even after retry! \n09:52:11 Error: Did not converge, even after retry! \n"
    )
    assert reason_of(ValueError(logged)) == "The power flow did not converge: Did not converge, even after retry!"
    assert reason_of(ValueError("Nothing is left at 09:52.")) == "Nothing is left at 09:52."
