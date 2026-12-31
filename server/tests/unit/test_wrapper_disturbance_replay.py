"""The disturbances a case holds: the list a client reads, and the element a spec names."""

from __future__ import annotations

import pytest

from tensa.core.disturbance import AlterSpec, FaultSpec, ToggleSpec
from tensa.core.errors import DisturbanceValidationError, NoCaseLoadedError
from tensa.core.open_case import OpenCase
from tests._sienna import document_of

pytestmark = pytest.mark.unit


@pytest.fixture
def case() -> OpenCase:
    """Seven buses in a row, whose lines go by a name."""
    from tensa.engines.case_doc import validate_case_document

    case = OpenCase()
    document = document_of("ref pq pq pq pq pq pq", [(n, n + 1) for n in range(1, 7)], [(1, {})])
    handles = {f"branch:{n}-{n + 1}-1": ("Line", f"L{n}") for n in range(1, 7)}
    case.load_document(validate_case_document(document), handles)
    return case


def test_with_no_case_there_is_nothing_to_list_and_nothing_to_add_to() -> None:
    case = OpenCase()
    assert case.list_disturbances() == [] == case.told()
    with pytest.raises(NoCaseLoadedError):
        case.add_disturbance(FaultSpec(bus_idx=4, tf=1.0, tc=1.1))


def test_the_list_is_the_reader_s_own(case: OpenCase) -> None:
    added = [FaultSpec(bus_idx=4, tf=1.0, tc=1.1), ToggleSpec(model="Line", dev_idx="L1", t=1.5)]
    for spec in added:
        case.add_disturbance(spec)
    case.list_disturbances().clear()
    assert case.list_disturbances() == added
    case.clear_disturbances()
    assert case.list_disturbances() == []


def test_disturbance_specs_are_json_round_trippable() -> None:
    """Snapshot metadata (Unit 7) will JSON-serialize specs via
    ``model_dump()`` and reconstruct them via the discriminated union.
    Verify the round-trip preserves every field for each spec type."""
    specs = [
        FaultSpec(bus_idx=4, tf=1.0, tc=1.1, xf=0.0001, rf=0.0),
        ToggleSpec(model="Line", dev_idx="Line_2", t=1.5),
        AlterSpec(model="GENROU", dev_idx=1, src="p0", t=2.0, value=0.5),
    ]
    for spec in specs:
        as_dict = spec.model_dump()
        # Discriminator field must always be present.
        assert "kind" in as_dict
        # Reconstructable via the same constructor.
        cls = type(spec)
        rebuilt = cls(**as_dict)
        assert rebuilt == spec


def test_a_number_sent_as_text_is_the_bus_of_that_number(case: OpenCase) -> None:
    """JSON clients send "7"; the case has the bus 7."""
    case.add_disturbance(FaultSpec(bus_idx="7", tf=1.0, tc=1.1))
    case.add_disturbance(ToggleSpec(model="Line", dev_idx="L6", t=1.0))
    assert [row["target"] if "target" in row else row["bus"] for row in case.told()] == [
        "bus:7", "branch:6-7-1",
    ]  # fmt: skip


@pytest.mark.parametrize(
    "spec",
    [
        FaultSpec(bus_idx="99", tf=1.0, tc=1.1),
        ToggleSpec(model="Line", dev_idx="1", t=1.0),
        ToggleSpec(model="Nothing", dev_idx="L1", t=1.0),
    ],
)
def test_what_the_case_does_not_have_is_refused(case: OpenCase, spec: FaultSpec | ToggleSpec) -> None:
    with pytest.raises(DisturbanceValidationError):
        case.add_disturbance(spec)
    assert case.list_disturbances() == []
