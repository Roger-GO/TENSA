"""What ``GET /engines`` reports for each engine.

The shapes of section 7 of ``design/multiengine/spec.md``, first scope: name,
availability, versions, the files its own package writes, its routines and the ops its
worker answers. A case is opened, edited and saved without any of them. The section-7 object shape (an
object keyed by routine name) is the target; the first-scope form is the flat
list plus a ``routine_options`` sibling on the Sienna block, which is additive.
This module imports only ``importlib.metadata`` for the ANDES version, never
``andes`` itself, so the server process does not load ANDES to answer.
"""

from __future__ import annotations

import importlib.metadata
from typing import Any

from tensa.core.pflow_options import METHODS
from tensa.engines.export_formats import EXPORT_FORMATS
from tensa.engines.fidelity import models_map
from tensa.engines.ops import ENGINE_NAMES, ENGINE_OPS, STREAMING_ENGINES
from tensa.engines.registry import engine_unavailable_reason

#: The fields of a time-domain request that ANDES takes and another engine may not. The page
#: offers a control for each only where the engine of the run lists it.
_ANDES_TDS_FIELDS = (
    "integrator",
    "vars",
    "dae_vars",
    "controllers",
    "tds_config_overrides",
    "pflow",
)

#: The same for the settings of a power flow, by engine.
_PFLOW_FIELDS = {
    "andes": ("flat_start", "enforce_q_limits", "n_factorize", "linesearch"),
    "sienna": ("enforce_q_limits",),
    "pandapower": ("enforce_q_limits", "distributed_slack"),
    "veragrid": ("enforce_q_limits", "distributed_slack"),
}


def _formats(name: str) -> dict[str, list[str]]:
    """The files an engine has a part in. TENSA reads every file itself."""
    return {"read": [], "write": [item.format for item in EXPORT_FORMATS if item.written_by == name]}


def _pflow_methods(name: str) -> list[str]:
    """The solution methods of an engine, by the names the option list has for them."""
    from tensa.engines.analyses import ENGINE_OPTIONS

    (method,) = (option for option in ENGINE_OPTIONS[(name, "pflow")] if option.name == "method")
    return list(method.choices)


def engine_capabilities(name: str) -> dict[str, Any]:
    """The capability block of one engine. An unknown name raises ``ValueError``."""
    reason = engine_unavailable_reason(name)
    if reason is not None:
        return {
            "name": name,
            "available": False,
            "unavailable_reason": reason,
            "versions": {},
            "formats": {"read": [], "write": []},
            "routines": [],
            "ops": [],
            "models": {},
        }
    if name in ("pandapower", "veragrid"):
        package = "pandapower" if name == "pandapower" else "VeraGridEngine"
        routines = (
            ["pflow", "dcpf", "opf", "short_circuit", "matrices"]
            if name == "pandapower"
            else [
                "pflow",
                "dcpf",
                "eig",
                "tds",
                "opf",
                "short_circuit",
                "matrices",
            ]
        )
        options: dict[str, Any] = {
            "pflow": {"methods": _pflow_methods(name), "fields": list(_PFLOW_FIELDS[name])}
        }
        if "tds" in routines:
            loads = {"load_model": ["impedance", "power", "as-case"]}
            # It solves the power flow both start from by itself, without settings.
            options["eig"] = {"options": loads, "fields": []}
            # A run answers when it has ended, and takes a fixed step and nothing of a solver.
            options["tds"] = {"streaming": name in STREAMING_ENGINES, "options": loads, "fields": []}
        return {
            "name": name,
            "available": True,
            "unavailable_reason": None,
            "versions": {package: importlib.metadata.version(package)},
            "formats": _formats(name),
            "routines": routines,
            "routine_options": options,
            "ops": sorted(ENGINE_OPS[name]),
            "models": {},
        }
    if name == "sienna":
        # Imported lazily, as ``registry.engine_unavailable_reason`` imports the
        # environment check, so this module keeps importing nothing of an engine.
        # ``ext`` imports pydantic and the key helpers only, no Julia.
        from tensa.engines.sienna.compiled import slow_reason
        from tensa.engines.sienna.environment import sienna_project
        from tensa.engines.sienna.ext import INVERTER_PARAMETER_SETS
        from tensa.engines.sienna.manifest import sienna_versions

        return {
            "name": name,
            "available": True,
            "unavailable_reason": None,
            "slow_start": True,
            "slow_reason": slow_reason(sienna_project()),
            "versions": sienna_versions(),
            "formats": _formats(name),
            "routines": ["matrices", "pflow", "eig", "tds", "dispatch", "uc", "sim"],
            "routine_options": {
                "pflow": {
                    "methods": [
                        "ac",
                        "newton",
                        "trust_region",
                        "levenberg_marquardt",
                        "robust_homotopy",
                        "gradient_descent",
                        "dc",
                        "ptdf-dc",
                    ],
                    "fields": list(_PFLOW_FIELDS[name]),
                },
                "dispatch": {
                    "network_models": ["copper_plate", "dc", "ptdf", "ac"],
                },
                "uc": {
                    "network_models": ["copper_plate", "dc", "ptdf"],
                    "resolutions_min": [15, 30, 60],
                    "horizon_h": {"min": 1, "max": 168},
                    "overrides": ["startup_cost", "min_up_h", "min_down_h", "must_run"],
                },
                # ``pflow``: the settings of the power flow the analysis starts from.
                "eig": {
                    "options": {"load_model": ["impedance", "power", "as-case"]},
                    "fields": ["pflow"],
                },
                "sim": {
                    "network_models": ["copper_plate", "dc", "ptdf"],
                    "profile_steps": 96,
                    "profile_step_minutes": 15,
                },
                "tds": {
                    "streaming": True,
                    "abort": True,
                    "disturbances": [
                        "branch_trip",
                        "branch_close",
                        "bus_fault",
                        "gen_trip",
                        "load_step",
                        "setpoint",
                        "set",
                    ],
                    "options": {"load_model": ["impedance", "power", "as-case"]},
                    "fields": ["pflow"],
                    "ext": {
                        "dynamic_branches": True,
                        "inverters": {
                            "parameter_sets": sorted(INVERTER_PARAMETER_SETS),
                        },
                    },
                },
            },
            "ops": sorted(ENGINE_OPS[name]),
            "models": models_map(name),
        }
    return {
        "name": name,
        "available": True,
        "unavailable_reason": None,
        "versions": {"andes": importlib.metadata.version("andes")},
        "formats": _formats(name),
        "routines": ["pflow", "tds", "eig", "cpf", "se"],
        "routine_options": {
            "pflow": {
                "methods": list(METHODS),
                "fields": list(_PFLOW_FIELDS[name]),
            },
            "eig": {
                "options": {"load_model": ["impedance", "power", "as-case"]},
                "fields": ["pflow"],
            },
            "cpf": {"fields": ["pflow"]},
            "se": {"fields": ["pflow"]},
            "tds": {
                "streaming": True,
                "options": {"load_model": ["impedance", "power", "as-case"]},
                "fields": list(_ANDES_TDS_FIELDS),
            },
        },
        "ops": sorted(ENGINE_OPS[name]),
        "models": models_map(name),
    }


def all_engine_capabilities() -> list[dict[str, Any]]:
    """Every engine's capability block, in ``ENGINE_NAMES`` order."""
    return [engine_capabilities(name) for name in ENGINE_NAMES]
