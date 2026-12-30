"""Every fault study says by which method it works, since the two give other currents."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tensa.engines.case_doc import validate_case_document
from tensa.engines.pandapower.runtime import pandapower_runtime
from tensa.engines.routines import run_routine
from tensa.engines.veragrid.runtime import veragrid_runtime
from tensa.engines.zero_sequence import IEC_60909_FAULT, POWER_FLOW_FAULT, iec_60909_notes
from tests._exchange import document_exchange, loaded_state
from tests._unbalanced import SEQUENCE, fault_document

_FACTOR = {"rated_power_factor": 0.85}


@pytest.fixture(scope="module")
def exchange(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    return document_exchange(Path(tmp_path_factory.mktemp("methods")), fault_document())


def _short_circuit(engine: str, state: Any, **extra: Any) -> list[str]:
    runtime = {"pandapower": pandapower_runtime, "veragrid": veragrid_runtime}[engine]()
    answer = runtime.dispatch(
        state, "run_short_circuit", {"fault": "three_phase", **extra}, None, None, None
    )
    return list(answer["notes"])


def test_a_short_circuit_study_names_its_method(exchange: dict[str, Any]) -> None:
    ours = _short_circuit("pandapower", loaded_state("pandapower", exchange), **_FACTOR)
    theirs = _short_circuit("veragrid", loaded_state("veragrid", exchange))
    assert IEC_60909_FAULT in ours
    assert POWER_FLOW_FAULT not in ours
    assert POWER_FLOW_FAULT in theirs
    assert IEC_60909_FAULT not in theirs


@pytest.mark.parametrize(
    ("method", "note"),
    [("iec_max", IEC_60909_FAULT), ("iec_min", IEC_60909_FAULT), ("power_flow", POWER_FLOW_FAULT)],
)
def test_an_unbalanced_fault_names_the_method_that_was_asked(
    exchange: dict[str, Any], method: str, note: str
) -> None:
    options = {**SEQUENCE, "fault_type": "line_to_ground", "buses": ["bus:31"]}
    answer = run_routine(
        "pandapower",
        loaded_state("pandapower", exchange),
        {"routine": "unbalanced_fault", "options": {**options, "method": method, "conductor_end_temperature_c": 80.0}},
    )
    assert note in answer["notes"]
    other = run_routine(
        "veragrid", loaded_state("veragrid", exchange), {"routine": "unbalanced_fault", "options": options}
    )
    assert POWER_FLOW_FAULT in other["notes"]


def test_a_phase_shifter_left_out_of_the_iec_currents_is_named() -> None:
    document = fault_document()
    for unit in document["transformers"]:
        unit["shift_deg"] = 0.0
    assert iec_60909_notes(validate_case_document(document)) == [IEC_60909_FAULT]
    document["transformers"][0]["shift_deg"] = 30.0
    method, shifters = iec_60909_notes(validate_case_document(document))
    assert method == IEC_60909_FAULT
    assert document["transformers"][0]["key"] in shifters
