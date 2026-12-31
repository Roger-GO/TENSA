"""What a ``.dyr`` file cannot hold of a dynamic model is named, for every kind with a record.

Each kind is written with every parameter off its usual value and read back. A parameter that
does not come back as it was has to be in what the writer says.
"""

from __future__ import annotations

import math
from itertools import count
from typing import Any

import pytest

from tensa.engines.case_doc import CaseDocument, DeviceRecord
from tensa.engines.language import kinds
from tensa.engines.language.psse import WrittenRecords, read_records, write_records
from tests._dynamic_kinds import network

#: The kinds with a record whose constants have names, but one that needs an element no other has.
WITH_A_RECORD = [name for name, kind in kinds().items() if kind.get("psse") and name != "STBSVC"]


def _off_its_default(item: dict[str, Any]) -> Any:
    if item["type"] == "text":
        return "a text"
    default = item["default"] if isinstance(item["default"], int | float) else 0
    # Not below zero: a threshold there is one that is switched off, whatever its size.
    return 1 - int(default) if item["type"] == "flag" else abs(default) + 1.5


def _written(document: CaseDocument, changed: DeviceRecord) -> tuple[DeviceRecord, WrittenRecords]:
    """The element read back from the file ``document`` is written as with ``changed`` in it."""
    devices = [changed if device.key == changed.key else device for device in document.devices]
    document = document.model_copy(update={"devices": devices})
    done, number = write_records(document), count()
    back = read_records(done.text, document, lambda _kind, _place: str(next(number))).devices
    return back[done.written.index(changed.key)], done


def _same(one: Any, other: Any) -> bool:
    if isinstance(one, int | float) and isinstance(other, int | float):
        return math.isclose(one, other, rel_tol=1e-9)
    return bool(one == other)


@pytest.mark.parametrize("kind", WITH_A_RECORD)
def test_every_parameter_a_record_has_no_place_for_is_named(kind: str) -> None:
    document = network(kind)
    device = next(item for item in document.devices if item.kind == kind)
    silent = []
    for name, item in kinds()[kind]["params"].items():
        if name in ("u", "name") or item["type"] == "reference":
            continue
        value = _off_its_default(item)
        params = device.params | {name: value}
        back, done = _written(document, device.model_copy(update={"params": params}))
        said = " ".join(done.said()).replace(",", " ").split()
        if not _same(back.params.get(name), value) and name not in said:
            silent.append(name)
    assert silent == []


def test_the_rating_of_a_governors_turbine_is_named() -> None:
    document = network("IEEEG1")
    governor = next(item for item in document.devices if item.kind == "IEEEG1")
    _back, done = _written(document, governor.model_copy(update={"params": governor.params | {"Tn": 75.0}}))
    assert any("no place" in note and "Tn of IEEEG1" in note and governor.key in note for note in done.said())


def test_a_name_and_a_connection_without_a_place_are_named() -> None:
    document = network("IEEEST")
    device = next(item for item in document.devices if item.kind == "GENROU")
    changed = device.model_copy(update={"name": "Oak", "refs": device.refs | {"coi": "bus:1"}})
    _back, done = _written(document, changed)
    assert any("no name" in note and device.key in note for note in done.said())
    assert any("coi of GENROU" in note for note in done.said())
    assert not any("no name" in note for note in done.said(for_a_run=True))


def test_a_model_every_constant_of_which_has_a_place_says_nothing() -> None:
    assert write_records(network("IEEEG1")).said() == []
