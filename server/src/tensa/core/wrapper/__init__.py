"""ANDES on the open case of a session.

``Wrapper`` is the case of a session (``tensa.core.open_case.OpenCase``) with the routines of ANDES
on it. It runs in the session's worker process (``tensa.core.session``), on its main thread; the
abort flag is set from the thread that reads the control pipe (``tensa.core.worker``).

The case is opened, changed and saved without ANDES. A routine asks for the System of it
(``WrapperBase._require_loaded``), which is made of the case the first time and again once the
case, or what happens to it, has been changed. ANDES 2.0.0 takes no additions after ``setup()``
and its ``PFlow.run`` and ``TDS.run`` do not call it, so a routine calls ``_ensure_setup`` first.

The class is put together here from one mixin per group of routines, each in its own module of
this package over the state in ``base.WrapperBase`` (a mixin that calls another's methods inherits
from it): ``pflow``, ``tds``, ``eig``, ``cpf``, ``se``, ``connectivity``, ``ybus`` and
``load_model`` are the routines, ``disturbances`` moves the reference of a unit, ``snapshot`` keeps
the System beside a snapshot, ``sweep`` runs one, ``pmu`` writes what was measured, and ``docs``
reads the models ANDES ships off a fresh System of their own.

``results`` holds the records the methods return, ``params`` the models and parameters a client
may touch, ``pflow_extract`` the readers of a solved power flow and ``topology`` those of the
elements of a System. Every name the single-file module defined and still has a use for is
importable from here.
"""

from __future__ import annotations

from tensa.core.case_edits import DELETE_DEPENDENTS_CAP, EDIT_LOG_MAX
from tensa.core.case_edits import GENROU_REACTANCE_CHAINS as _GENROU_REACTANCE_CHAINS
from tensa.core.case_edits import GENROU_REACTANCE_NAMES as _GENROU_REACTANCE_NAMES
from tensa.core.case_edits import edit_number as _edit_number
from tensa.core.case_edits import validate_genrou_reactance_edit as _validate_genrou_reactance_edit
from tensa.core.case_edits import validate_genrou_reactances as _validate_genrou_reactances
from tensa.core.wrapper.base import _PATH_PATTERN, _sanitize_message
from tensa.core.wrapper.connectivity import ConnectivityMixin
from tensa.core.wrapper.cpf import CpfMixin, _argmax, _build_cpf_result, _first_turn
from tensa.core.wrapper.disturbances import DisturbanceMixin
from tensa.core.wrapper.docs import DocsMixin
from tensa.core.wrapper.eig import (
    EigMixin,
    _compute_damping_ratio,
    _compute_frequency_hz,
    _eig_state_names,
)
from tensa.core.wrapper.load_model import LoadModelMixin
from tensa.core.wrapper.params import (
    _ALTERABLE_SERVICES,
    _CONTROLLER_MODEL_NAMES,
    _PARAMS_BY_MODEL,
    ParamKind,
    ParamMeta,
    allowed_param_names,
    param_metadata_for_form,
)
from tensa.core.wrapper.pflow_extract import (
    _extract_generator_outputs,
    _extract_line_flows,
    _extract_load_consumption,
    _in_service_flags,
    _is_zero,
    _reference_angle_drift,
    _safe_list,
    _scaled,
    _shunt_absorption,
    _static_shunts,
    _summarize_pflow,
)
from tensa.core.wrapper.pmu import PmuMixin
from tensa.core.wrapper.results import (
    DeletedDisturbance,
    DeleteResult,
    GeneratorOutput,
    LineFlow,
    LoadConsumption,
    ParamValue,
    PflowResult,
    PflowSummary,
    TdsBatchResult,
    TopologyEntry,
    TopologySnapshot,
    YbusEntry,
    YbusResult,
)
from tensa.core.wrapper.se import SeMixin
from tensa.core.wrapper.sweep import SweepMixin
from tensa.core.wrapper.tds import (
    _TDS_OVERRIDE_ALIASES,
    _qndf_needs_init,
    _tds_unstepped,
    tds_fixed_step,
    validate_step_size,
    validate_tds_overrides,
)
from tensa.core.wrapper.topology import (
    _coerce_scalar,
    _collect_models,
    _extract_params,
    _split_lines_transformers,
    _system_base_mva,
    _system_frequency_hz,
)
from tensa.core.wrapper.ybus import YbusMixin


class Wrapper(
    PmuMixin,
    SweepMixin,
    EigMixin,
    LoadModelMixin,
    CpfMixin,
    SeMixin,
    ConnectivityMixin,
    YbusMixin,
    DocsMixin,
    DisturbanceMixin,
):
    """The open case, and the routines of ANDES on it.

    Each call runs to its end before the next can start. The caller, which is the main loop of
    the worker process, sends them one after the other.
    """


# Every name the single-file module defined, kept importable from here; the private
# ones are what the tests and the engines' adapters reach for.
__all__ = [
    "DELETE_DEPENDENTS_CAP",
    "DeleteResult",
    "DeletedDisturbance",
    "EDIT_LOG_MAX",
    "GeneratorOutput",
    "LineFlow",
    "LoadConsumption",
    "ParamKind",
    "ParamMeta",
    "ParamValue",
    "PflowResult",
    "PflowSummary",
    "TdsBatchResult",
    "TopologyEntry",
    "TopologySnapshot",
    "Wrapper",
    "YbusEntry",
    "YbusResult",
    "_ALTERABLE_SERVICES",
    "_CONTROLLER_MODEL_NAMES",
    "_GENROU_REACTANCE_CHAINS",
    "_GENROU_REACTANCE_NAMES",
    "_PARAMS_BY_MODEL",
    "_PATH_PATTERN",
    "_TDS_OVERRIDE_ALIASES",
    "_argmax",
    "_build_cpf_result",
    "_coerce_scalar",
    "_collect_models",
    "_compute_damping_ratio",
    "_compute_frequency_hz",
    "_edit_number",
    "_eig_state_names",
    "_extract_generator_outputs",
    "_extract_line_flows",
    "_extract_load_consumption",
    "_extract_params",
    "_first_turn",
    "_in_service_flags",
    "_is_zero",
    "_qndf_needs_init",
    "_reference_angle_drift",
    "_safe_list",
    "_sanitize_message",
    "_scaled",
    "_shunt_absorption",
    "_split_lines_transformers",
    "_static_shunts",
    "_summarize_pflow",
    "_system_base_mva",
    "_system_frequency_hz",
    "_tds_unstepped",
    "_validate_genrou_reactance_edit",
    "_validate_genrou_reactances",
    "allowed_param_names",
    "param_metadata_for_form",
    "tds_fixed_step",
    "validate_step_size",
    "validate_tds_overrides",
]
