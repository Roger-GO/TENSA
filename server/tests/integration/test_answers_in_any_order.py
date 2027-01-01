"""Whatever an engine is asked, it answers the same first and after everything else.

A case with the data of every analysis is opened in an engine once for each request, and once more
for all of them in one session. What a request is told there, after the others, is what it is told
on a case that nothing has run on (``tests/_order.py``).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tensa.engines.registry import engine_unavailable_reason
from tests._alike import states
from tests._order import answer, differences, requests_of, with_switched_shunts
from tests._whole import whole_system

pytestmark = pytest.mark.integration


def _open(engine: str, document: Any, folder: Path, name: str) -> Any:
    if engine != "sienna":
        return states(document, folder, engine)[engine]
    from tensa.engines.language.running import as_it_runs
    from tensa.engines.sienna.state import SiennaState

    state = SiennaState(workspace=str(folder), session_id=name, owner_pid=None)
    state.load_document(as_it_runs(document))
    return state


@pytest.mark.parametrize("seed", [1, 3])
@pytest.mark.parametrize(
    "engine", ["andes", "pandapower", "veragrid", pytest.param("sienna", marks=pytest.mark.sienna)]
)
def test_an_answer_does_not_depend_on_what_ran_before(engine: str, seed: int, tmp_path: Path) -> None:
    reason = engine_unavailable_reason(engine)
    if reason is not None:
        pytest.skip(reason)
    document = with_switched_shunts(whole_system(seed))
    asked = requests_of(engine, document)
    first = {
        name: answer(engine, _open(engine, document, tmp_path, f"alone{place}"), requests)
        for place, (name, requests) in enumerate(asked.items())
    }
    assert sum(not isinstance(told, str) for told in first.values()) > len(asked) / 2, first
    used = _open(engine, document, tmp_path, "all")
    for requests in asked.values():
        answer(engine, used, requests)
    apart = {
        name: found[:3]
        for name in reversed(list(asked))
        if (found := differences(first[name], answer(engine, used, asked[name])))
    }
    assert apart == {}
