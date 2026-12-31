"""``tensa.core.wrapper`` keeps the import surface it had as one module.

The ``Wrapper`` is put together from one mixin per routine, in the modules beside
it, and the helpers its routines share live there too. Callers (the worker, the
routes, the clone manager, scripts and tests) still reach every name through
``tensa.core.wrapper`` and every method through ``Wrapper``; these tests pin that.
"""

from __future__ import annotations

import importlib
import subprocess
import sys

import pytest

import tensa.core.wrapper as wrapper_pkg
from tensa.core import case_edits
from tensa.core.case_bundle import CaseBundles
from tensa.core.case_files import CaseFiles
from tensa.core.case_snapshots import CaseSnapshots
from tensa.core.open_case import OpenCase
from tensa.core.wrapper import Wrapper
from tensa.core.wrapper.base import WrapperBase

# Every name the single-file module defined, and the module of the package that
# defines it now. ``tensa.core.wrapper`` must hand out that very object.
SURFACE: dict[str, str] = {
    "_PATH_PATTERN": "base",
    "_sanitize_message": "base",
    "_argmax": "cpf",
    "_build_cpf_result": "cpf",
    "_first_turn": "cpf",
    "_compute_damping_ratio": "eig",
    "_compute_frequency_hz": "eig",
    "_eig_state_names": "eig",
    "ParamKind": "params",
    "ParamMeta": "params",
    "_ALTERABLE_SERVICES": "params",
    "_CONTROLLER_MODEL_NAMES": "params",
    "_PARAMS_BY_MODEL": "params",
    "allowed_param_names": "params",
    "param_metadata_for_form": "params",
    "_extract_generator_outputs": "pflow_extract",
    "_extract_line_flows": "pflow_extract",
    "_extract_load_consumption": "pflow_extract",
    "_in_service_flags": "pflow_extract",
    "_is_zero": "pflow_extract",
    "_reference_angle_drift": "pflow_extract",
    "_safe_list": "pflow_extract",
    "_scaled": "pflow_extract",
    "_shunt_absorption": "pflow_extract",
    "_static_shunts": "pflow_extract",
    "_summarize_pflow": "pflow_extract",
    "DeleteResult": "results",
    "DeletedDisturbance": "results",
    "GeneratorOutput": "results",
    "LineFlow": "results",
    "LoadConsumption": "results",
    "ParamValue": "results",
    "PflowResult": "results",
    "PflowSummary": "results",
    "TdsBatchResult": "results",
    "TopologyEntry": "results",
    "TopologySnapshot": "results",
    "YbusEntry": "results",
    "YbusResult": "results",
    "_TDS_OVERRIDE_ALIASES": "tds",
    "_qndf_needs_init": "tds",
    "_tds_unstepped": "tds",
    "tds_fixed_step": "tds",
    "validate_step_size": "tds",
    "validate_tds_overrides": "tds",
    "_coerce_scalar": "topology",
    "_collect_models": "topology",
    "_extract_params": "topology",
    "_split_lines_transformers": "topology",
    "_system_base_mva": "topology",
    "_system_frequency_hz": "topology",
}

# The names that are of no engine and moved out of the package, with what they are called there.
IN_CASE_EDITS: dict[str, str] = {
    "DELETE_DEPENDENTS_CAP": "DELETE_DEPENDENTS_CAP",
    "EDIT_LOG_MAX": "EDIT_LOG_MAX",
    "_GENROU_REACTANCE_CHAINS": "GENROU_REACTANCE_CHAINS",
    "_GENROU_REACTANCE_NAMES": "GENROU_REACTANCE_NAMES",
    "_edit_number": "edit_number",
    "_validate_genrou_reactance_edit": "validate_genrou_reactance_edit",
    "_validate_genrou_reactances": "validate_genrou_reactances",
}

# The methods the session's worker, the routes and the tests call on a ``Wrapper``.
PUBLIC_METHODS: tuple[str, ...] = (
    # Added with the open case, which holds the disturbances in TENSA's own form and hands every
    # engine the document with what happens in it (design/multiengine/hub.md).
    "acting",
    "add_neutral_disturbance",
    "case_document",
    "exchange",
    "go_through",
    "happening",
    "keep_solution",
    "note_run",
    "ran_last",
    "solution",
    "told",
    "add_disturbance",
    "add_element",
    "add_pmu",
    "add_timeseries",
    "adopt_sweep_source",
    "alterable_params",
    "bus_admittance_matrix",
    "check_tds_request",
    "clear_disturbances",
    "compute_connectivity",
    "create_blank",
    "delete_element",
    "angle_limits",
    "units",
    "delete_pmu",
    "delete_snapshot",
    "delete_timeseries",
    "edit_element",
    "fill_values",
    "eig_participation",
    "export_pmu_csv",
    "generate_measurements_from_pflow",
    "get_eig_state_matrix",
    "import_bundle",
    "init_tds",
    # Added with element keys (design/multiengine/spec.md, section 4).
    "keys",
    "list_disturbances",
    "list_pmus",
    "list_snapshots",
    "list_timeseries",
    "load_case",
    # Added with the case document as the open case (design/multiengine/hub.md).
    "load_document",
    "model_doc",
    "operating_point",
    "redo_edit",
    "reload_case",
    "restore_snapshot",
    "run_cpf",
    "run_cpf_qv",
    "run_eig",
    "run_eig_sweep",
    "run_pflow",
    "run_se",
    "run_sweep",
    "run_sweep_iteration",
    "run_tds",
    "save_case",
    "save_snapshot",
    # Added with the analyses of several engines (design/multiengine/analyses.md): the loads of
    # a run, and what a change of a set point writes.
    "set_load_model",
    "setpoint_target",
    "supported_models",
    "sweep_plan",
    "sweep_source",
    "tds_controller_catalogue",
    "tds_controllers",
    "topology_snapshot",
    "undo_last_edit",
    "upload_profile",
)

# Private methods that code outside the module reaches for: the clone manager binds
# its System through one, and the tests build, patch and read through the others.
REACHED_BY_OTHERS: tuple[str, ...] = (
    "_build_system",
    "_ensure_setup",
    "_held_after",
    "_system_of",
    "_require_loaded",
)


@pytest.mark.unit
@pytest.mark.parametrize(("name", "module"), sorted(SURFACE.items()))
def test_a_name_the_module_defined_is_the_object_its_new_module_defines(
    name: str, module: str
) -> None:
    home = importlib.import_module(f"tensa.core.wrapper.{module}")
    assert hasattr(wrapper_pkg, name)
    assert getattr(wrapper_pkg, name) is getattr(home, name)


@pytest.mark.unit
@pytest.mark.parametrize(("name", "there"), sorted(IN_CASE_EDITS.items()))
def test_a_name_that_moved_to_the_shared_module_is_the_object_it_has(name: str, there: str) -> None:
    assert getattr(wrapper_pkg, name) is getattr(case_edits, there)


@pytest.mark.unit
def test_the_package_exports_exactly_the_names_the_module_defined() -> None:
    assert set(wrapper_pkg.__all__) == {*SURFACE, *IN_CASE_EDITS, "Wrapper"}


@pytest.mark.unit
def test_the_wrapper_is_still_defined_at_the_old_module_path() -> None:
    assert Wrapper.__module__ == "tensa.core.wrapper"
    assert wrapper_pkg.Wrapper is Wrapper


@pytest.mark.unit
@pytest.mark.parametrize("method", [*PUBLIC_METHODS, *REACHED_BY_OTHERS])
def test_the_wrapper_has_the_method(method: str) -> None:
    assert callable(getattr(Wrapper, method))


@pytest.mark.unit
def test_the_wrapper_has_no_public_method_beyond_the_pinned_ones() -> None:
    public = {n for n in dir(Wrapper) if not n.startswith("_") and callable(getattr(Wrapper, n))}
    assert public == set(PUBLIC_METHODS)


# What a class only says is there, for another of them to have: the mixin of the routine, or the
# open case for the parts of it.
DECLARED: dict[type, tuple[str, ...]] = {
    WrapperBase: ("_rebuild", "_solved", "_move_setpoint"),
    CaseFiles: ("keep_solution",),
    CaseSnapshots: ("_dill_writer", "_has_simulated", "_solve_again", "_restore_dill", "reload_case"),
    CaseBundles: ("load_case",),
}
# What the wrapper adds to a method of the open case, whose own it calls, and what the open case
# adds to one of its own parts.
CARRIED_ON: tuple[str, ...] = ("__init__", "_forget_runs", "_rename", "keys")
CARRIED_ON_BY: dict[type, tuple[str, ...]] = {WrapperBase: CARRIED_ON, OpenCase: ("_rename",)}


@pytest.mark.unit
def test_no_method_is_defined_by_two_of_the_mixins() -> None:
    # A name defined twice would be settled by the order the mixins are listed in,
    # which a later edit of that list could change without anyone noticing.
    defined_in: dict[str, str] = {}
    for klass in Wrapper.__mro__[:-1]:
        for name in vars(klass):
            if name.startswith("__") and name.endswith("__") and name != "__init__":
                continue
            if name in DECLARED.get(klass, ()) or name in CARRIED_ON_BY.get(klass, ()):
                continue
            assert name not in defined_in, (
                f"{name} is defined by {defined_in[name]} and by {klass.__name__}"
            )
            defined_in[name] = klass.__name__


@pytest.mark.integration
@pytest.mark.parametrize(
    "first",
    [
        "tensa.core.case_edits",
        "tensa.core.open_case",
        "tensa.core.wrapper.base",
        "tensa.core.wrapper.params",
    ],
)
def test_the_package_imports_whichever_module_a_fresh_interpreter_reaches_first(
    first: str,
) -> None:
    # The modules of the package import each other: none may depend on the order.
    done = subprocess.run(
        [sys.executable, "-c", f"import {first}; import tensa.core.wrapper"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
