"""A unit has the fault reactance of its machine, whatever kind of machine that is."""

from __future__ import annotations

import pytest

from tensa.engines.andes.elements import fault_reactance_of
from tensa.engines.case_doc import DeviceRecord, validate_case_document
from tensa.engines.language import kinds
from tensa.engines.language.held import open_case
from tests._sienna import document_of

_MACHINES = [name for name, kind in kinds().items() if kind["group"] == "SynGen"]
_WITH_ONE = [name for name in _MACHINES if {"xd2", "Xd2", "xd1", "Xd1"} & set(kinds()[name]["params"])]


def _own(kind: str) -> str:
    given = kinds()[kind]["params"]
    return next(name for name in ("xd2", "Xd2", "xd1", "Xd1") if name in given)


@pytest.mark.unit
@pytest.mark.parametrize("kind", _WITH_ONE)
def test_a_unit_takes_the_reactance_of_its_machine(kind: str) -> None:
    device = {"key": "gen:1-1/machine", "kind": kind, "refs": {"gen": "gen:1-1", "bus": "bus:1"}, "params": {_own(kind): 0.21}}
    document = document_of("ref pv", [(1, 2)], [(1, {}), (2, {})], devices=[device])
    units = {unit.key: unit for unit in open_case(validate_case_document(document)).document.generators}
    assert units["gen:1-1"].x_subtransient_pu == pytest.approx(0.21)


@pytest.mark.unit
def test_every_machine_with_equations_has_one() -> None:
    """The ones without are a playback, a compensator and motors with no named constants."""
    without = set(_MACHINES) - set(_WITH_ONE)
    assert without == {"CIMTR1", "CIMTR2", "CIMTR3", "CIMTR4", "CSVGN1", "PLBVFU1"}
    assert fault_reactance_of(DeviceRecord(key="k", kind="PLBVFU1", params={"xs": 0.2})) is None
