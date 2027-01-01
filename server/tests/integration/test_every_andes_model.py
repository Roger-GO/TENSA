"""Every model ANDES has, added by hand to a small system.

One test per model of ``andes_models.json``: added with what the schema calls required,
solved, saved as a workbook and opened again, edited, deleted, undone and redone.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tensa.core.andes_models import ANDES_MODELS
from tensa.core.errors import SetupFailedError
from tensa.core.wrapper import Wrapper
from tensa.core.wrapper.results import TopologyEntry
from tests._build_models import base_system, build

#: Models ANDES 2.0.0 takes and solves a power flow with, and cannot start a run with.
NO_TIME_DOMAIN = {
    # Its regulator limits are read from a value the model never sets.
    "ESDC1A": "does not support item assignment",
    # It wants one on every bus, which one device on three buses is not.
    "FreqDiv": "requires exactly one device per bus",
}

#: Its pitch angle has no equation, so the first step has no solution.
STOPS_AT_ONCE = {"WTARV1"}

#: What an edit writes where it is not a number of the model's own that can grow by a tenth.
EDITS: dict[str, dict[str, Any]] = {
    "Bus": {"Vn": 220},
    "TimeSeries": {"tkey": "time"},
    # The shares of a load add up to the whole of it.
    "ZIP": {"kpp": 50, "kpi": 30, "kpz": 20},
    "ShuntSw": {"bs": "[0.1, 0.2]", "gs": "[0, 0]", "ns": "[1, 2]"},
}


@pytest.fixture
def wrapper(tmp_path: Path) -> Iterator[Wrapper]:
    # The profile the TimeSeries of the build reads.
    import pandas as pd

    pd.DataFrame({"t": [0.0, 1.0], "p": [0.7, 0.7], "q": [0.2, 0.2]}).to_excel(
        tmp_path / "profile.xlsx", index=False
    )
    wrapper = Wrapper(workspace=tmp_path, session_id="every-model")
    base_system(wrapper)
    yield wrapper


def _entry(wrapper: Wrapper, model: str, idx: str = "new") -> TopologyEntry | None:
    snapshot = wrapper.topology_snapshot()
    entries = (
        *snapshot.buses,
        *snapshot.lines,
        *snapshot.transformers,
        *snapshot.generators,
        *snapshot.loads,
        *snapshot.shunts,
        *snapshot.controllers,
        *snapshot.others,
    )
    return next((e for e in entries if e.kind == model and str(e.idx) == idx), None)


def _same(a: dict[str, Any], b: dict[str, Any]) -> None:
    assert a.keys() == b.keys()
    for name, value in a.items():
        if isinstance(value, float | int) and not isinstance(value, bool):
            assert b[name] == pytest.approx(value), name
        else:
            assert str(b[name]) == str(value), name


@pytest.mark.parametrize("model", list(ANDES_MODELS))
def test_a_model_is_added_solved_saved_edited_deleted_and_undone(
    model: str, wrapper: Wrapper, tmp_path: Path
) -> None:
    sent = build(wrapper, model)
    added = _entry(wrapper, model)
    assert added is not None, f"{model} is in no bucket of the topology"
    assert added.key
    for name, value in sent.items():
        if name in added.params and isinstance(value, int | float):
            assert added.params[name] == pytest.approx(value), name

    # Saved as TENSA's workbook and opened again: the same device with the same values, and
    # none that it was not given (a file in the format of ANDES has the usual ones too).
    saved = wrapper.save_case("tensa", str(tmp_path / "built.xlsx"))
    again = Wrapper(workspace=tmp_path, session_id="again")
    again.load_case(saved)
    reopened = _entry(again, model)
    assert reopened is not None
    _same(added.params, reopened.params)

    # Edited: the value holds, and undo and redo take it back and give it again.
    change = EDITS.get(model) or _a_tenth_more(model, added.params)
    wrapper.edit_element(model, "new", dict(change))
    edited = _entry(wrapper, model)
    assert edited is not None
    for name, value in change.items():
        assert str(edited.params.get(name, edited.name)) in (str(value), str(float_of(value)))
    wrapper.undo_last_edit()
    undone = _entry(wrapper, model)
    assert undone is not None
    _same(added.params, undone.params)
    wrapper.redo_edit()
    redone = _entry(wrapper, model)
    assert redone is not None
    _same(edited.params, redone.params)
    wrapper.undo_last_edit()

    # Deleted, brought back, deleted again.
    wrapper.delete_element(model, "new", cascade=True)
    assert _entry(wrapper, model) is None
    wrapper.undo_last_edit()
    back = _entry(wrapper, model)
    assert back is not None
    _same(added.params, back.params)
    wrapper.redo_edit()
    assert _entry(wrapper, model) is None
    wrapper.undo_last_edit()

    # The file that was opened again solves, and a run starts.
    assert again.run_pflow().converged
    if model in NO_TIME_DOMAIN:
        with pytest.raises(SetupFailedError, match=NO_TIME_DOMAIN[model]):
            again.run_tds(tf=0.1)
        return
    result = again.run_tds(tf=0.1)
    if model in STOPS_AT_ONCE:
        assert not result.converged
        return
    assert result.final_t == pytest.approx(0.1)


def float_of(value: Any) -> Any:
    return float(value) if isinstance(value, int | float) else value


def _a_tenth_more(model: str, params: dict[str, Any]) -> dict[str, Any]:
    """A change of one number of the device that its model has a value for."""
    for param in ANDES_MODELS[model].params:
        value = params.get(param["name"])
        if (
            param["kind"] == "number"
            and "(0 or 1)" not in param["info"]
            and isinstance(value, float | int)
            and math.isfinite(value)
            and value != 0
        ):
            return {param["name"]: value * 1.1}
    # Nothing but switches and names.
    return {"u": 0}
