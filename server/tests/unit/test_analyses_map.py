"""The neutral option mapping of every built-in analysis operation."""

from __future__ import annotations

import asyncio
import math
from types import SimpleNamespace
from typing import get_args

import pytest

from tensa.api.analysis_runs import (
    _sienna_opf_wire,
    _why_no_power_flow,
    _without_factors,
    case_given,
    finite_json,
    operation_args,
    operation_for,
    refuse_lacking_models,
    run_on_engine,
)
from tensa.core.errors import ElementValidationError
from tensa.core.pflow_options import METHODS
from tensa.core.session import WorkerError
from tensa.engines.analyses import ANALYSES, ENGINE_OPTIONS
from tensa.engines.case_doc import CaseDocument, DynamicRecord
from tensa.engines.results_doc import EngineBlock, matrix_document
from tensa.engines.routines import (
    ROUTINES,
    STUDY_ENGINE_OPTIONS,
    OptionKind,
    check_options,
    routine,
)


def test_every_field_is_of_a_kind_the_form_draws() -> None:
    """A kind the page does not know gets a text box, which no value but text passes."""
    options = [
        *(option for item in ROUTINES for option in item.options),
        *(option for item in ANALYSES for option in item.options),
        *(option for given in ENGINE_OPTIONS.values() for option in given),
    ]
    assert {option.kind for option in options} <= set(get_args(OptionKind))
    assert all(option.choices for option in options if option.kind == "choice")
    flags = [option for option in options if option.kind == "flag"]
    assert all(isinstance(option.default, bool) for option in flags)


def test_a_choice_names_the_field_it_needs_and_a_request_without_it_is_refused() -> None:
    lists = [
        *(item.options for item in ROUTINES),
        *(item.options for item in ANALYSES),
        *ENGINE_OPTIONS.values(),
        *STUDY_ENGINE_OPTIONS.values(),
    ]
    for options in lists:
        by_name = {option.name: option for option in options}
        for option in options:
            if option.required_with is not None:
                other, values = option.required_with
                assert set(values) < set(by_name[other].choices), option.name
    fault = routine("unbalanced_fault")
    given = {
        "rated_power_factor": 0.9,
        "line_r0_r1": 3.0,
        "line_x0_x1": 3.0,
        "line_b0_b1": 0.6,
        "transformer_connection": "Dyn",
        "transformer_x0_x1": 1.0,
        "machine_x2_x1": 1.0,
        "machine_x0_x1": 0.5,
    }
    checked = check_options(fault, given, engine="pandapower")
    assert checked["conductor_end_temperature_c"] is None
    with pytest.raises(ElementValidationError, match="Conductors at the end of the fault"):
        check_options(fault, {**given, "method": "iec_min"}, engine="pandapower")


def test_every_non_study_table_row_has_an_operation() -> None:
    for item in ANALYSES:
        if item.study:
            continue
        for engine in item.engines:
            op, _args = operation_for(engine, item.routine)
            assert op


def test_a_study_that_lacks_julia_is_refused_without_calling_its_engine_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tensa.engines import registry
    from tensa.engines.sienna import environment

    monkeypatch.setattr(registry, "engine_unavailable_reason", lambda name: None)
    monkeypatch.setattr(
        environment, "sienna_unavailable_reason", lambda: "run: tensa warm-cache --engine sienna"
    )
    # Refused before a session is asked for, so there is no manager to ask.
    outcome = asyncio.run(
        run_on_engine(None, "home", "pandapower", SimpleNamespace(routine="switching"), {})  # type: ignore[arg-type]
    )
    assert not outcome.ran
    assert outcome.problem is not None
    assert outcome.problem["status"] == 409
    assert outcome.problem["category"] == "JuliaUnavailableError"
    said = outcome.problem["detail"]
    assert said.startswith("Optimal transmission switching with pandapower runs on Julia")
    assert said.endswith("run: tensa warm-cache --engine sienna")
    assert "engine is not available" not in said


def test_pflow_options_and_non_default_method() -> None:
    op, args = operation_args(
        "pandapower",
        "pflow",
        {"tolerance": 1e-7, "max_iterations": 30, "enforce_q_limits": True},
        {"method": "iwamoto"},
        None,
    )
    assert op == "run_pflow"
    assert args == {
        "tolerance": 1e-7,
        "max_iterations": 30,
        "enforce_q_limits": True,
        "method": "iwamoto",
    }


def test_a_power_flow_without_a_solution_says_why() -> None:
    wire = {"converged": False, "iterations": 26}
    said = {"notes": ["The sweep did not converge.", "It is made for radial networks."]}
    assert _why_no_power_flow(said, wire) == (
        "The sweep did not converge. It is made for radial networks."
    )
    assert "did not converge after 26 iterations" in _why_no_power_flow({"notes": []}, wire)
    # Sienna keeps no count, which is no count of 0.
    assert "did not converge. More" in _why_no_power_flow({}, {**wire, "iterations": 0})


def test_an_outage_without_factors_is_named() -> None:
    axis = [{"from": 1, "to": 2, "keys": ["branch:1-2-1"]}, {"from": 2, "to": 3, "keys": ["branch:2-3-1"]}]
    answer = {
        "kind": "lodf", "n_rows": 2, "n_cols": 2, "complex": False, "base_mva": 100.0,
        "rows": axis, "cols": axis, "values": [[-1.0, None], [0.0, None]],
    }
    block = EngineBlock(name="pandapower", versions={})
    (note,) = _without_factors(matrix_document(answer, engine=block, study=None))
    assert note == "The loss of each of these splits the network, so it has no factors: branch:2-3-1."
    answer["values"] = [[-1.0, 0.0], [0.0, -1.0]]
    assert _without_factors(matrix_document(answer, engine=block, study=None)) == []


def test_andes_gets_no_more_iterations_than_it_takes() -> None:
    """One limit goes to every engine asked, and 2000 are for the slow methods of others."""
    options = {"max_iterations": 2000}
    assert operation_args("andes", "pflow", options, {}, None)[1] == {"max_iterations": 1000}
    assert operation_args("pandapower", "pflow", options, {}, None)[1] == options


def test_andes_gets_its_own_name_for_every_method_it_is_offered_with() -> None:
    offered = next(o for o in ENGINE_OPTIONS[("andes", "pflow")] if o.name == "method").choices
    sent = {
        name: operation_args("andes", "pflow", {}, {"method": name}, None)[1]["method"]
        for name in offered
    }
    assert sent == {"newton": "NR", "dishonest_newton": "dishonest", "newton_krylov": "NK"}
    assert set(sent.values()) == set(METHODS)


_EXCHANGE = {
    "document": {"name": "x"}, "held": {"handles": {}}, "folder": "cases", "fingerprint": "f",
    "case_path": "case.xlsx", "acting": [{"kind": "branch_trip"}], "acting_notes": [],
    "leave_out_unsupported": False,
}


def test_every_engine_is_given_the_case_of_tensa_and_no_file() -> None:
    andes = case_given("andes", "eig", {}, _EXCHANGE)
    assert andes.op == "load_document"
    assert andes.arguments == {name: _EXCHANGE[name] for name in ("held", "document", "folder")}
    sienna = case_given("sienna", "eig", {}, _EXCHANGE)
    assert sienna.op == "load_document"
    whole = CaseDocument.model_validate(_EXCHANGE["document"]).model_dump(mode="json", by_alias=True)
    assert sienna.arguments == {"document": whole, "on_unsupported": "refuse"}
    for engine in ("veragrid", "pandapower"):
        given = case_given(engine, "pflow", {}, _EXCHANGE)
        assert (given.op, given.arguments) == ("load_exchange", {"document": {"name": "x"}})


def test_sienna_needs_its_dynamic_models_only_where_they_count() -> None:
    def handling(routine: str, exchange: dict[str, object] = _EXCHANGE, **options: bool) -> object:
        return case_given("sienna", routine, options, exchange).arguments["on_unsupported"]

    assert handling("pflow") == handling("opf") == "drop"
    assert handling("tds") == handling("eig") == "refuse"
    assert handling("tds", leave_out_unsupported=True) == "drop"
    # A case that was opened without them is run without them.
    assert handling("tds", {**_EXCHANGE, "leave_out_unsupported": True}) == "drop"
    marks = {case_given("sienna", routine, {}, _EXCHANGE).mark for routine in ("pflow", "opf", "tds")}
    assert len(marks) == 2


def test_a_model_sienna_lacks_is_refused_before_a_worker_is_asked() -> None:
    def case(*kinds_on: tuple[str, str]) -> dict[str, object]:
        machine = {"key": "gen:1-1/machine", "kind": "GENROU", "refs": {"bus": "bus:1", "gen": "gen:1-1"}}
        on = {"exciter": {"syn": machine["key"]}, "governor": {"syn": machine["key"]}, "pss": {"avr": "gen:1-1/exciter"}}
        return {
            "tensa_case": 1, "name": "x", "base_mva": 100.0, "freq_hz": 60.0,
            "buses": [{"key": "bus:1", "number": 1, "vn_kv": 20.0, "type": "ref"}],
            "generators": [{"key": "gen:1-1", "bus": 1, "id": "1", "in_service": True}],
            "devices": [
                machine,
                *({"key": key, "kind": kind, "refs": on[key.split("/")[1]]} for key, kind in kinds_on),
            ],
        }

    def asked(document: dict[str, object], routine: str = "tds", engine: str = "sienna", **options: bool) -> None:
        request = SimpleNamespace(routine=routine, engine_options={engine: options})
        refuse_lacking_models(engine, request, {**_EXCHANGE, "document": document})  # type: ignore[arg-type]

    lacking = case(("gen:1-1/exciter", "ESST3A"), ("gen:1-1/governor", "TGOV1N"), ("gen:1-1/pss", "ST2CUT"))
    with pytest.raises(WorkerError) as caught:
        asked(lacking)
    assert caught.value.category == "UnsupportedModelsError"
    # The way on is the option of the run, by the name the page has for it.
    assert ENGINE_OPTIONS[("sienna", "tds")][0].label in str(caught.value)
    assert ENGINE_OPTIONS[("sienna", "tds")][0].name in str(caught.value)
    # A TGOV1N is a TGOV1 to Sienna.
    assert caught.value.extra["unsupported"] == [
        {"model": "ESST3A", "bus": "1", "id": "1"},
        {"model": "ST2CUT", "bus": "1", "id": "1"},
    ]
    asked(lacking, leave_out_unsupported=True)
    asked(lacking, "pflow")
    asked(lacking, engine="veragrid")
    asked(case(("gen:1-1/exciter", "SEXS")))


def test_an_option_says_what_the_open_case_means_for_it() -> None:
    option = ENGINE_OPTIONS[("sienna", "tds")][0]
    assert option.case_help is not None

    def says(*models: str) -> str:
        records = [DynamicRecord(key=f"gen:{n}-1/x", unit=f"gen:{n}-1", role="exciter", model=m)
                   for n, m in enumerate(models)]
        return option.case_help(CaseDocument.model_construct(dynamics=records))  # type: ignore[misc]

    assert says("GENROU", "TGOV1N") == ""
    assert says("ST2CUT", "GENROU", "ESST3A", "ESST3A") == (
        "Sienna does not have ESST3A, ST2CUT, which this case has."
    )


def test_sienna_dc_and_opf_mappings() -> None:
    assert operation_args("sienna", "dcpf", {}, {}, None) == (
        "run_pflow",
        {"method": "dc"},
    )
    assert operation_args("sienna", "opf", {"network_model": "ac"}, {}, None) == (
        "run_dispatch",
        {"network_model": "ac", "duals": True},
    )
    limited = {"network_model": "ac", "v_min_pu": 0.9, "v_max_pu": 1.1}
    assert operation_args("sienna", "opf", limited, {}, None) == (
        "run_dispatch",
        {**limited, "duals": True},
    )


def test_dynamic_and_matrix_mappings() -> None:
    assert operation_args("veragrid", "tds", {"t_end": 0.5, "step": 0.01}, {}, "power") == (
        "run_tds",
        {"t_end": 0.5, "step": 0.01, "load_model": "power"},
    )
    assert operation_args("andes", "eig", {}, {}, None)[1]["load_model"] == "impedance"
    assert operation_args("veragrid", "matrices", {"kind": "lodf"}, {}, None) == (
        "network_matrix",
        {"kind": "lodf"},
    )


def test_study_mapping_and_refusal_by_name() -> None:
    assert operation_args("pandapower", "topology", {}, {}, None) == (
        "run_routine",
        {"routine": "topology", "options": {}},
    )
    with pytest.raises(ElementValidationError, match="andes.*topology"):
        operation_args("andes", "topology", {}, {}, None)
    with pytest.raises(ElementValidationError, match="pandapower.*eig"):
        operation_args("pandapower", "eig", {}, {}, None)


def test_non_finite_numbers_become_null() -> None:
    assert finite_json({"x": [math.nan, math.inf, -math.inf, 1.0]}) == {
        "x": [None, None, None, 1.0]
    }


def test_the_dispatch_of_sienna_is_read_as_the_common_answer() -> None:
    """The cost has the constant terms (40 of 1040 $/h here), as every engine's has, and
    the prices and flows the linear models give by key are not left out."""
    linear = {
        "status": "completed",
        "network_model": "dc",
        "objective_per_h": 1000.0,
        "fixed_per_h": 40.0,
        "objective_check_per_h": 1040.0,
        "generators": {"gen-1": {"p_mw": 100.0, "bus": 1, "id": "1", "q_mvar": None}},
        "buses": {},
        "branches": {},
        "keys": {"generator": {"gen-1": "gen:1-1"}, "bus": {"b1": "bus:1"}},
        "prices_usd_mwh": {"bus:1": 10.0},
        "flows_mw": {"branch:1-2-1": 60.0},
    }
    answer = _sienna_opf_wire(linear)
    assert answer["objective_usd_h"] == 1040.0
    assert answer["generators"] == [{"key": "gen:1-1", "p_mw": 100.0, "q_mvar": None}]
    assert answer["buses"] == [
        {"key": "bus:1", "v_pu": None, "angle_rad": None, "price_usd_mwh": 10.0}
    ]
    assert answer["branches"] == [
        {"key": "branch:1-2-1", "p_from_mw": 60.0, "loading_pct": None}
    ]
    full = {**linear, "buses": {"b1": {"v_pu": 1.02, "bus": 1, "angle_rad": 0.1}}}
    assert _sienna_opf_wire(full)["buses"] == [
        {"key": "bus:1", "v_pu": 1.02, "angle_rad": 0.1, "price_usd_mwh": 10.0}
    ]
