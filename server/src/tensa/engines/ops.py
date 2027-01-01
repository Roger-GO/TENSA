"""Which ops each worker answers, as data.

A session has one worker for its case, and it answers :data:`CASE_OPS`: the case is opened,
changed, saved and read there, whatever runs on it. What is calculated is in :data:`ENGINE_OPS`,
op against engine (section 13 of ``design/multiengine/spec.md``). ANDES runs in the process that
holds the case, and every other engine in one of its own, which is handed the case by the ops of
:data:`HANDED_OVER` before it runs.

Nothing is imported from an engine here, so the server process can read the tables without loading
one. A unit test holds them to what the runtimes answer.
"""

from typing import Final, Literal, get_args

EngineName = Literal["andes", "sienna", "pandapower", "veragrid"]
ENGINE_NAMES: tuple[EngineName, ...] = get_args(EngineName)

#: Ops that read the case, or what a run left, and leave both as they are. A request that comes
#: while one of them is answered waits for it, where one that comes during a run is told the
#: session is busy.
READS: Final = frozenset(
    {
        "topology",
        "list_keys",
        "operating_point",
        "fidelity",
        "list_disturbances",
        "alterable_params",
        "supported_models",
        "model_doc",
        "list_dae_variables",
        "list_tds_controllers",
        "list_pmus",
        "list_timeseries",
        "list_snapshots",
        "compute_connectivity",
        "bus_admittance_matrix",
        "network_matrix",
        "eig_participation",
        "eig_state_matrix",
        "case_document",
        "export_exchange",
        "keep_solution",
        "note_run",
    }
)

#: What is done with the case of a session, for which no engine is needed.
CASE_OPS: Final = frozenset(
    {
        "load_case",
        "load_document",
        "create_blank",
        "reload_case",
        "save_case",
        "topology",
        "list_keys",
        "case_document",
        "export_exchange",
        "keep_solution",
        "note_run",
        "operating_point",
        "add_element",
        "edit_element",
        "delete_element",
        "fill_values",
        "undo_last_edit",
        "redo_edit",
        "add_disturbance",
        "list_disturbances",
        "clear_disturbances",
        "go_through",
        "alterable_params",
        "add_pmu",
        "list_pmus",
        "delete_pmu",
        "upload_profile",
        "add_timeseries",
        "list_timeseries",
        "delete_timeseries",
        "save_snapshot",
        "restore_snapshot",
        "list_snapshots",
        "delete_snapshot",
        "export_bundle",
        "import_bundle",
    }
)

#: What each engine calculates, or writes, of a case.
ENGINE_OPS: dict[str, frozenset[str]] = {
    "andes": frozenset(
        {
            "run_pflow",
            "run_eig",
            "run_eig_sweep",
            "eig_participation",
            "eig_state_matrix",
            "run_tds",
            "init_tds",
            "list_dae_variables",
            "list_tds_controllers",
            "export_pmu_csv",
            "run_sweep",
            "run_cpf",
            "run_cpf_qv",
            "generate_measurements_from_pflow",
            "run_se",
            "compute_connectivity",
            "bus_admittance_matrix",
            "generate_report",
            "fidelity",
            "supported_models",
            "model_doc",
            "run_routine",
        }
    ),
    "sienna": frozenset(
        {
            "run_pflow",
            "run_eig",
            "eig_participation",
            "run_tds",
            "init_tds",
            "network_matrix",
            "run_dispatch",
            "run_uc",
            "run_sim",
            "fidelity",
            "export_case",
            "run_routine",
        }
    ),
    "pandapower": frozenset(
        {
            "run_pflow",
            "run_dcpf",
            "run_opf",
            "run_short_circuit",
            "network_matrix",
            "export_case",
            "run_routine",
        }
    ),
    "veragrid": frozenset(
        {
            "run_pflow",
            "run_dcpf",
            "run_eig",
            "run_tds",
            "run_opf",
            "run_short_circuit",
            "network_matrix",
            "export_case",
            "run_routine",
        }
    ),
}

#: How the worker of an engine is handed the case it runs, and what it is asked of it. The worker
#: of ANDES holds the case itself; the other three ops there are how a sweep is spread over
#: workers of its own.
HANDED_OVER: dict[str, frozenset[str]] = {
    "andes": frozenset({"sweep_plan", "adopt_sweep_source", "run_sweep_iteration"}),
    "sienna": frozenset({"load_document", "list_keys", "go_through"}),
    "pandapower": frozenset({"load_exchange", "list_keys"}),
    "veragrid": frozenset({"load_exchange", "list_keys"}),
}


#: The engines that tell a time-domain run as it goes. The others answer once it has ended.
STREAMING_ENGINES: Final = ("andes", "sienna")

#: What an engine is called in a sentence for a user.
ENGINE_LABELS: dict[str, str] = {
    "andes": "ANDES",
    "sienna": "Sienna",
    "pandapower": "pandapower",
    "veragrid": "VeraGrid",
}


def engines_with_op(op: str) -> list[str]:
    """The engine names whose set holds ``op``, in ``ENGINE_NAMES`` order."""
    return [name for name in ENGINE_NAMES if op in ENGINE_OPS[name]]


def answers(engine: str, op: str) -> bool:
    """Whether the worker of ``engine`` answers ``op``."""
    if op in ENGINE_OPS[engine] or op in HANDED_OVER[engine]:
        return True
    return engine == "andes" and op in CASE_OPS


def is_engine(name: str) -> bool:
    """Whether ``name`` is an engine the server knows, available or not."""
    return name in ENGINE_OPS
