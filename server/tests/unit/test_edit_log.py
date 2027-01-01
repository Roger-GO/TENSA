"""The entries of the edit log, and where a device of ANDES stands by its idx."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from tensa.core.edit_log import AddOp, DeleteOp, EditOp, EditStep, plain_idx, step_of
from tensa.engines.andes.references import device_position

pytestmark = pytest.mark.unit


def _model(*idx: Any) -> Any:
    return SimpleNamespace(idx=SimpleNamespace(v=list(idx)))


def test_a_device_is_found_as_the_model_holds_it_or_by_its_text() -> None:
    assert device_position(_model(1, 2, 3), 2) == 1
    assert device_position(_model(1, 2, 3), "2") == 1
    assert device_position(_model("L1", "L2"), "L2") == 1
    assert device_position(_model(1, 2, 3), 9) is None


def test_an_idx_held_as_text_is_not_taken_for_the_number_of_another_device() -> None:
    mixed = _model("1", 1)
    assert device_position(mixed, 1) == 1
    assert device_position(mixed, "1") == 0
    # A number is the same number in whatever integer type it was read into.
    assert device_position(mixed, np.int64(1)) == 1
    assert device_position(_model("1", np.int64(1)), 1) == 1


def test_plain_idx_turns_a_numpy_scalar_into_what_json_takes() -> None:
    assert plain_idx(np.int64(5)) == 5 and type(plain_idx(np.int64(5))) is int
    assert plain_idx(np.str_("Line_3")) == "Line_3"
    assert plain_idx(7) == 7 and plain_idx("7") == "7" and plain_idx(None) is None
    assert plain_idx(2.0) == "2.0"


def test_each_entry_names_what_it_did() -> None:
    assert step_of(AddOp("Bus", {"idx": np.int64(4), "Vn": 110})) == EditStep(
        op="add", model="Bus", idx=4
    )
    assert step_of(EditOp("Line", "L1", {"r": 0.1, "x": 0.2})) == EditStep(
        op="edit", model="Line", idx="L1", params=("r", "x")
    )
    assert step_of(
        DeleteOp("Bus", 2, devices=(("Line", "L1"), ("Line", "L2"), ("Bus", 2)))
    ) == EditStep(op="delete", model="Bus", idx=2, also=2)
