"""Documents and comparisons for OPF, short circuit and network matrices."""

from __future__ import annotations

import json

import pytest

from tensa.engines.compare import ComparisonInput, compare_documents
from tensa.engines.results_doc import (
    EngineBlock,
    PflowGeneratorRow,
    PflowTable,
    ResultsDocument,
    ResultsTables,
    matrix_document,
    opf_document,
    short_circuit_document,
    validate_results_document,
)

pytestmark = pytest.mark.unit

ENGINE = EngineBlock(name="pandapower", versions={"pandapower": "3.5.6"})


def _opf_answer() -> dict[str, object]:
    return {
        "converged": True,
        "status": "OPTIMAL",
        "objective_usd_h": 1000.0,
        "network_model": "ac",
        "generators": [{"key": "gen:1-1", "p_mw": 100.0, "q_mvar": 20.0}],
        "buses": [{"key": "bus:1", "v_pu": 1.0, "angle_rad": 0.0, "price_usd_mwh": 25.0}],
        "branches": [{"key": "branch:1-2-1", "p_from_mw": 80.0, "loading_pct": 40.0}],
    }


def _compare(reference: ResultsDocument, comparison: ResultsDocument):  # type: ignore[no-untyped-def]
    return compare_documents(
        ComparisonInput.from_document(reference),
        ComparisonInput.from_document(comparison),
        tolerances={},
    )


def test_opf_builder_and_comparison_worked_differences() -> None:
    reference = opf_document(_opf_answer(), engine=ENGINE, study=None)
    changed = _opf_answer()
    changed["objective_usd_h"] = 1002.0
    changed["generators"] = [{"key": "gen:1-1", "p_mw": 101.5, "q_mvar": None}]
    changed["buses"] = [{"key": "bus:1", "v_pu": 1.00005, "angle_rad": 0.0, "price_usd_mwh": 25.2}]
    comparison = opf_document(changed, engine=ENGINE, study=None)

    result = _compare(reference, comparison)
    assert result.opf is not None
    rows = {(row.quantity, row.key): row for row in result.opf.rows}
    # Arithmetic independent of the implementation: 101.5 - 100 and 25.2 - 25.
    assert rows["p", "gen:1-1"].diff == pytest.approx(1.5)
    assert rows["p", "gen:1-1"].within_tolerance is False
    assert rows["price", "bus:1"].diff == pytest.approx(0.2)
    assert rows["price", "bus:1"].within_tolerance is False
    assert rows["voltage", "bus:1"].within_tolerance is True
    assert result.opf.objective is not None
    assert result.opf.objective.relative_diff == pytest.approx(0.002)
    assert result.opf.objective.within_tolerance is False
    assert [(row.quantity, row.key) for row in result.opf.not_comparable] == [("q", "gen:1-1")]


def test_what_neither_result_has_is_not_listed() -> None:
    """Two DC solutions have no reactive power: on 200 buses the list of it was all one saw."""
    answer = _opf_answer()
    answer["generators"] = [{"key": "gen:1-1", "p_mw": 100.0, "q_mvar": None}]
    answer["objective_usd_h"] = None
    document = opf_document(answer, engine=ENGINE, study=None)
    result = _compare(document, document)
    assert result.opf is not None
    assert result.opf.not_comparable == []


def test_two_dispatches_of_one_cost_are_explained() -> None:
    """The PEGASE cases price every unit alike, so two solvers dispatch them apart."""
    reference = opf_document(_opf_answer(), engine=ENGINE, study=None)
    moved = _opf_answer()
    moved["generators"] = [{"key": "gen:1-1", "p_mw": 140.0, "q_mvar": None}]

    def notes(answer: dict[str, object]) -> list[str]:
        result = _compare(reference, opf_document(answer, engine=ENGINE, study=None))
        assert result.opf is not None
        return result.opf.notes

    assert any("more than one dispatch" in note for note in notes(moved))
    assert notes(_opf_answer()) == []
    dearer = _opf_answer()
    dearer["buses"] = [row | {"price_usd_mwh": row["price_usd_mwh"] + 6.0} for row in dearer["buses"]]
    (note,) = notes(dearer)
    assert note.startswith("The two give one plan at one cost")
    dearer["objective_usd_h"] = 1100.0
    assert notes(dearer) == []
    moved["objective_usd_h"] = 1100.0
    assert not any("more than one dispatch" in note for note in notes(moved))


def test_opf_unmatched_rows_and_null_objective() -> None:
    reference_answer = _opf_answer()
    reference_answer["objective_usd_h"] = None
    reference = opf_document(reference_answer, engine=ENGINE, study=None)
    comparison_answer = _opf_answer()
    comparison_answer["generators"] = [{"key": "gen:2-1", "p_mw": 100.0, "q_mvar": 0.0}]
    comparison = opf_document(comparison_answer, engine=ENGINE, study=None)

    result = _compare(reference, comparison)
    assert result.opf is not None
    assert result.opf.unmatched.missing_in_comparison == ["gen:1-1"]
    assert result.opf.unmatched.missing_in_reference == ["gen:2-1"]
    assert result.opf.objective is None
    assert any(row.quantity == "objective" for row in result.opf.not_comparable)


def test_dc_power_flow_null_reactive_is_not_unmatched_or_a_difference() -> None:
    reference = ResultsDocument(
        tensa_results=1,
        engine=ENGINE,
        status="completed",
        tables=ResultsTables(pflow=PflowTable(converged=True, generators=[PflowGeneratorRow(key="gen:1-1", p_mw=50.0, q_mvar=None)])),
    )
    comparison = ResultsDocument(
        tensa_results=1,
        engine=ENGINE,
        status="completed",
        tables=ResultsTables(pflow=PflowTable(converged=True, generators=[PflowGeneratorRow(key="gen:1-1", p_mw=50.0, q_mvar=3.0)])),
    )

    result = _compare(reference, comparison)
    assert result.power_flow is not None
    assert result.power_flow.unmatched.missing_in_comparison == []
    assert result.power_flow.unmatched.missing_in_reference == []
    assert [(row.quantity, row.key) for row in result.power_flow.not_comparable] == [("q", "gen:1-1")]
    assert all(row.quantity != "q" for row in result.power_flow.rows)


def test_short_circuit_relative_tolerance_unmatched_and_method_note() -> None:
    reference = short_circuit_document(
        {"fault_type": "three_phase", "method": "iec", "prefault": "1.0 pu", "buses": [{"key": "bus:1", "ik_ka": 10.0, "sk_mva": 200.0}]},
        engine=ENGINE,
        study=None,
    )
    comparison = short_circuit_document(
        {"fault_type": "three_phase", "method": "superposition", "prefault": "1.0 pu", "buses": [{"key": "bus:1", "ik_ka": 10.6, "sk_mva": 200.0}, {"key": "bus:2", "ik_ka": 2.0, "sk_mva": 40.0}]},
        engine=ENGINE,
        study=None,
    )

    result = _compare(reference, comparison)
    assert result.short_circuit is not None
    current = next(row for row in result.short_circuit.rows if row.quantity == "ik")
    assert current.diff == pytest.approx(0.6)
    assert current.tolerance == pytest.approx(0.5)
    assert current.within_tolerance is False
    assert result.short_circuit.unmatched.missing_in_reference == ["bus:2"]
    assert result.short_circuit.notes == [
        "The two follow different methods, so their currents are not meant to be equal: iec, and "
        "superposition."
    ]


def _matrix_answer(values: list[list[float]]) -> dict[str, object]:
    return {
        "kind": "ptdf",
        "n_rows": 2,
        "n_cols": 3,
        "n_entries": 6,
        "complex": False,
        "base_mva": 100.0,
        "rows": [{"from": 1, "to": 2, "keys": ["branch:1-2-1"]}, {"from": 2, "to": 3, "keys": ["branch:2-3-1"]}],
        "cols": [{"bus": 1, "key": "bus:1"}, {"bus": 2, "key": "bus:2"}, {"bus": 3, "key": "bus:3"}],
        "ref_buses": ["bus:1"],
        "distributed_slack": False,
        "values": values,
        "entries": None,
    }


def test_ptdf_two_reference_buses_from_three_bus_network() -> None:
    # For a lossless three-bus path with equal reactances, injections at bus 1
    # split equally on the two parallel paths only in this hand-built example.
    # Changing reference adds a constant to each row: reference bus 1 gives
    # columns [0, 1/3, 2/3], while reference bus 3 gives [-2/3, -1/3, 0].
    reference = matrix_document(_matrix_answer([[0.0, 1.0 / 3.0, 2.0 / 3.0], [0.0, -1.0 / 3.0, 1.0 / 3.0]]), engine=ENGINE, study=None)
    comparison = matrix_document(_matrix_answer([[-2.0 / 3.0, -1.0 / 3.0, 0.0], [-1.0 / 3.0, -2.0 / 3.0, 0.0]]), engine=ENGINE, study=None)

    result = _compare(reference, comparison)
    assert result.matrix is not None
    assert result.matrix.outside_tolerance == 0
    assert all(row.diff == pytest.approx(0.0) for row in result.matrix.differences)
    assert "PTDF reference buses differ" in result.matrix.notes[0]
    assert "bus:1" in result.matrix.notes[0]


def test_matrix_reports_only_fifty_largest_and_full_outside_count() -> None:
    values = [[float(10 * row + col) / 1000.0 for col in range(10)] for row in range(8)]
    answer = _matrix_answer([[0.0, 0.0, 0.0], [0.0, 0.0, 0.0]])
    answer["n_rows"] = 8
    answer["n_cols"] = 10
    answer["n_entries"] = 80
    answer["rows"] = [{"from": row, "to": row + 1, "keys": [f"branch:{row}-{row + 1}-1"]} for row in range(8)]
    answer["cols"] = [{"bus": col, "key": f"bus:{col}"} for col in range(10)]
    answer["values"] = [[0.0] * 10 for _ in range(8)]
    reference = matrix_document(answer, engine=ENGINE, study=None)
    answer["values"] = values
    comparison = matrix_document(answer, engine=ENGINE, study=None)

    result = _compare(reference, comparison)
    assert result.matrix is not None
    assert result.matrix.compared_entries == 80
    assert result.matrix.outside_tolerance == 79
    assert len(result.matrix.differences) == 50
    assert result.matrix.differences[0].diff == pytest.approx(0.079)
    assert result.matrix.differences[-1].diff == pytest.approx(0.030)


def test_ybus_entries_round_trip_as_real_and_imaginary() -> None:
    answer: dict[str, object] = {
        "kind": "ybus", "n_rows": 2, "n_cols": 2, "n_entries": 2,
        "complex": True, "base_mva": 100.0,
        "rows": [{"bus": 1, "key": "bus:1"}, {"bus": 2, "key": "bus:2"}],
        "cols": [{"bus": 1, "key": "bus:1"}, {"bus": 2, "key": "bus:2"}],
        "entries": [{"row": 0, "col": 0, "re": 2.0, "im": -5.0}, {"row": 0, "col": 1, "re": -2.0, "im": 5.0}],
    }
    document = matrix_document(answer, engine=ENGINE, study={"routine": "matrices"})
    assert document.tables.matrix is not None
    assert document.tables.matrix.re == [[2.0, -2.0], [0.0, 0.0]]
    assert document.tables.matrix.im == [[-5.0, 5.0], [0.0, 0.0]]

    landed = ResultsDocument.model_validate(json.loads(document.model_dump_json()))
    assert landed == document
    assert validate_results_document(landed) == []


def test_old_document_without_new_tables_still_validates() -> None:
    old = {"tensa_results": 1, "engine": {"name": "andes", "versions": {}}, "study": None, "status": "completed", "series": [], "tables": {"pflow": None, "eig": None, "optimization": None}}
    document = ResultsDocument.model_validate(old)
    assert document.tables.opf is None
    assert document.tables.short_circuit is None
    assert document.tables.matrix is None
    assert validate_results_document(document) == []
