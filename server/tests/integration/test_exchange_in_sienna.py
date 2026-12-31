"""The open case as Sienna is handed it: every element, and ANDES's voltages."""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tensa.core.wrapper import Wrapper
from tensa.engines.case_doc import validate_case_document
from tensa.engines.language.plain import plain_document
from tensa.engines.sienna import environment
from tensa.engines.sienna.bridge import JuliaBridge
from tensa.engines.sienna.state import SiennaState
from tests._exchange import andes_case, exchange_of

pytestmark = [
    pytest.mark.integration,
    pytest.mark.sienna,
    pytest.mark.skipif(
        environment.sienna_unavailable_reason() is not None,
        reason="Sienna's Julia runtime is not available",
    ),
]


@pytest.fixture(scope="module")
def bridge() -> Iterator[JuliaBridge]:
    started = JuliaBridge()
    started.start()
    yield started


def _voltages(result: Any) -> list[float]:
    return [float(value) for _bus, value in sorted(result.bus_voltages.items(), key=lambda row: int(row[0]))]


@pytest.mark.parametrize(
    "case",
    [
        # A branch that runs from the higher bus number, and transformers between two voltages.
        "ieee14/ieee14_full.xlsx",
        "wscc9/wscc9.xlsx",
        "ieee39/ieee39_full.xlsx",
        "5bus/pjm5bus.xlsx",
        "smib/SMIB.xlsx",
        "kundur/kundur_full.xlsx",
        # Shunts, a part of the network out of service, and transformers with charging.
        "ieee14/ieee14_shuntsw.xlsx",
        "npcc/npcc.xlsx",
        "wecc/wecc_gencls.xlsx",
    ],
)
def test_sienna_has_the_case_andes_has(case: str, bridge: JuliaBridge, tmp_path: Path) -> None:
    file = tmp_path / Path(case).name
    shutil.copy(andes_case(case), file)
    wrapper = Wrapper(workspace=tmp_path)
    wrapper.load_case(file)
    solved = wrapper.run_pflow()
    assert solved.converged
    # ANDES switches the blocks of a switched shunt in its power flow, and the document other
    # engines are handed has the shunt at the position the case gives. So that the two solve one
    # network here, the blocks are put where ANDES has them by hand.
    solution = wrapper.solution()
    assert solution is not None
    assert validate_case_document(exchange_of(wrapper)["document"]) == wrapper.case_document()
    document = plain_document(wrapper.held.document, blocks=solution.blocks)
    state = SiennaState(str(tmp_path), "test", None, bridge)
    state.load_document(document)

    held = {entry.key for entry in state.keys().entries()}
    for record in (
        *document.buses, *document.lines, *document.transformers,
        *document.generators, *document.loads, *document.shunts,
    ):
        assert record.key in held

    found = state.run_pflow()
    assert found.converged
    assert _voltages(found) == pytest.approx(_voltages(solved), abs=1e-5)
