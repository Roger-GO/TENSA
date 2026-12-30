"""The neutral option mapping of every built-in analysis operation."""

from __future__ import annotations

import asyncio
import math
from types import SimpleNamespace

import pytest

from tensa.api.analysis_runs import (
    _sienna_opf_wire,
    _why_no_power_flow,
    _without_factors,
    case_files,
    finite_json,
    operation_args,
    operation_for,
    run_on_engine,
)
from tensa.core.errors import ElementValidationError
from tensa.core.pflow_options import METHODS
from tensa.engines.analyses import ANALYSES, ENGINE_OPTIONS
from tensa.engines.results_doc import EngineBlock, matrix_document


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
    "document": {}, "raw": "x/exchange.raw", "dyr": "x/exchange.dyr", "matpower": "x/exchange.m",
    "native": {"path": "case.xlsx", "addfiles": ["own.dyr"]}, "fingerprint": "f", "notes": [],
    "acting": [{"kind": "branch_trip"}], "acting_notes": [],
}


def test_the_engine_of_the_open_case_reads_the_case_s_own_files() -> None:
    own = case_files("andes", "andes", "eig", {}, _EXCHANGE)
    assert own.arguments == {"path": "case.xlsx", "addfiles": ["own.dyr"]}
    assert not own.exchanged
    other = case_files("andes", "sienna", "eig", {}, _EXCHANGE)
    assert other.arguments == {"path": "x/exchange.raw", "addfiles": ["x/exchange.dyr"]}
    assert other.exchanged and other.mark != own.mark


def test_sienna_reads_dynamics_and_costs_only_where_they_count() -> None:
    def files(routine: str, **options: bool) -> dict[str, object]:
        return case_files("sienna", "andes", routine, options, _EXCHANGE).arguments

    assert files("pflow") == {"path": "x/exchange.raw", "addfiles": None, "on_unsupported": "refuse"}
    assert files("tds")["addfiles"] == ["x/exchange.dyr"]
    assert files("tds", leave_out_unsupported=True)["on_unsupported"] == "drop"
    assert files("opf")["path"] == "x/exchange.m"
    with pytest.raises(ElementValidationError, match="MATPOWER"):
        case_files("sienna", "andes", "opf", {}, {**_EXCHANGE, "matpower": None})


def test_an_analysis_engine_gets_the_case_and_not_what_acts_in_it() -> None:
    files = case_files("veragrid", "andes", "tds", {}, _EXCHANGE)
    assert files.op == "load_exchange"
    assert files.arguments["raw"] == "x/exchange.raw"
    assert not any(name.startswith("acting") for name in files.arguments)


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
