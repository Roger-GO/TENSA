"""The neutral option mapping of every built-in analysis operation."""

from __future__ import annotations

import math

import pytest

from tensa.api.analysis_runs import case_files, finite_json, operation_args, operation_for
from tensa.core.errors import ElementValidationError
from tensa.core.pflow_options import METHODS
from tensa.engines.analyses import ANALYSES, ENGINE_OPTIONS


def test_every_non_study_table_row_has_an_operation() -> None:
    for item in ANALYSES:
        if item.study:
            continue
        for engine in item.engines:
            op, _args = operation_for(engine, item.routine)
            assert op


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
