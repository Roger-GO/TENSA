"""Report pandapower's case-diagnosis findings with TENSA element keys."""

from __future__ import annotations

import copy
from typing import Any

from tensa.engines.pandapower.network import BuiltNetwork
from tensa.engines.routines import Answer

_CASE = "case"
#: The check of the nominal voltages, which pandapower lists with an argument of another name
#: than the one it reads, so that it never runs unless it is given the one it reads.
_NOMINAL = "nominal_voltages_dont_match"
#: What each of pandapower's checks looks for, by its name there.
CHECKS = {
    "missing_bus_indices": "Element at a bus that is not there",
    "disconnected_elements": "Not connected to a reference",
    "different_voltage_levels_connected": "Line between two voltage levels",
    "implausible_impedance_values": "Implausible impedance",
    _NOMINAL: "Transformer and bus voltages differ",
    "invalid_values": "Value out of range",
    "overload": "Too much load or generation to solve",
    "wrong_line_capacitance": "Line capacitance too large to solve",
    "wrong_line_resistance": "Line resistance too large to solve",
    "wrong_line_reactance": "Line reactance too large to solve",
    "wrong_switch_configuration": "Open switches that keep it from solving",
    "test_subnet_from_zone": "Zone that does not solve by itself",
    "test_continuous_bus_indices": "Numbering of the buses",
    "multiple_voltage_controlling_elements_per_bus": "Several units hold one voltage",
    "no_ext_grid": "No reference unit",
    "wrong_reference_system": "Sign of an active power",
    "deviation_from_std_type": "Differs from its standard type",
    "numba_comparison": "Result depends on the numba setting",
    "parallel_switches": "Parallel switches",
    "optimistic_powerflow": "Power flow without limits",
    "disable_voltage_dependent_loads": "Loads that depend on voltage",
    "check_dc_powerflow": "DC power flow",
}
_TABLE_ALIASES = {
    "buses": "bus",
    "lines": "line",
    "trafos": "trafo",
    "trafos3w": "trafo3w",
    "loads": "load",
    "gens": "gen",
    "sgens": "sgen",
    "switches": "switch",
    "isolated_trafos": "trafo",
    "isolated_trafos3w": "trafo3w",
}


def _key_lookup(built: BuiltNetwork) -> dict[tuple[str, int], str]:
    """Map pandapower table indices to keys without relying on row positions."""
    lookup = {( "bus", number): bus.key for number, bus in built.buses.items()}
    for branch in built.branches:
        lookup[(branch.table, branch.index)] = branch.key
    for generator in built.generators:
        lookup[(generator.table, generator.index)] = generator.key
    for key, index in built.loads.items():
        lookup[("load", index)] = key
    for key, index in built.shunts.items():
        lookup[("shunt", index)] = key
    return lookup


def _element_key(lookup: dict[tuple[str, int], str], table: str, index: Any) -> str:
    """Resolve one result-table index, retaining a useful fallback for foreign elements."""
    plain = table.removeprefix("res_")
    plain = _TABLE_ALIASES.get(plain, plain)
    try:
        number = int(index)
    except (TypeError, ValueError):
        return f"{plain}:{index}"
    return lookup.get((plain, number), f"{plain}:{number}")


def _add(
    rows: dict[tuple[str, str], list[str]], check: str, key: str, detail: str
) -> None:
    """Add a finding, combining repeated reports about the same element."""
    details = rows.setdefault((check, key), [])
    if detail not in details:
        details.append(detail)


def _add_disconnected(
    rows: dict[tuple[str, str], list[str]],
    lookup: dict[tuple[str, int], str],
    check: str,
    sections: Any,
) -> None:
    """Translate each unsupplied network section into one finding per element."""
    if not isinstance(sections, list):
        return
    for number, section in enumerate(sections, start=1):
        if not isinstance(section, dict):
            continue
        for table, indices in section.items():
            for index in indices:
                key = _element_key(lookup, str(table), index)
                _add(
                    rows,
                    check,
                    key,
                    f"In-service element in network section {number}, which has no "
                    "connection to an in-service reference.",
                )


def _add_bool_result(
    rows: dict[tuple[str, str], list[str]], check: str, value: bool
) -> None:
    """Put the meaning of pandapower's boolean trial-solve results into words."""
    messages = {
        "no_ext_grid": "No in-service external grid or slack generator exists.",
        "wrong_line_capacitance": (
            "The power flow converges with line capacitance reduced to 1 percent."
            if value
            else "The power flow still fails with line capacitance reduced to 1 percent."
        ),
        "wrong_line_resistance": (
            "The power flow converges with line resistance reduced to 1 percent."
            if value
            else "The power flow still fails with line resistance reduced to 1 percent."
        ),
        "wrong_line_reactance": (
            "The power flow converges with line reactance reduced to 1 percent."
            if value
            else "The power flow still fails with line reactance reduced to 1 percent."
        ),
        "wrong_switch_configuration": (
            "The power flow converges with every switch closed."
            if value
            else "The power flow still fails with every switch closed."
        ),
        "test_continuous_bus_indices": (
            "The power flow still fails after reindexing the buses consecutively."
        ),
        "disable_voltage_dependent_loads": (
            "The power flow still fails with voltage-dependent loads disabled."
        ),
        "check_dc_powerflow": "The DC power flow did not converge.",
    }
    _add(rows, check, _CASE, messages.get(check, f"pandapower reported {value}."))


def _add_result(
    rows: dict[tuple[str, str], list[str]],
    lookup: dict[tuple[str, int], str],
    check: str,
    value: Any,
) -> None:
    """Translate the documented result shape of each default diagnostic check."""
    if check == "disconnected_elements":
        _add_disconnected(rows, lookup, check, value)
    elif check in ("missing_bus_indices", "invalid_values") and isinstance(value, dict):
        for table, findings in value.items():
            for finding in findings:
                index, attribute, found = finding[:3]
                key = _element_key(lookup, str(table), index)
                if check == "invalid_values":
                    restriction = finding[3]
                    detail = f"{attribute} = {found}; expected {restriction}."
                else:
                    detail = f"{attribute} refers to bus {found}, which is not in net.bus."
                _add(rows, check, key, detail)
    elif check == "different_voltage_levels_connected" and isinstance(value, dict):
        for table, indices in value.items():
            for index in indices:
                _add(
                    rows,
                    check,
                    _element_key(lookup, str(table), index),
                    "This element connects buses with different nominal voltages.",
                )
    elif check == "implausible_impedance_values" and isinstance(value, list):
        for part in value:
            for table, found in part.items():
                if table == "loadflow_converges_with_switch_replacement":
                    _add(
                        rows,
                        check,
                        _CASE,
                        "Replacing implausible elements with switches gives convergence: "
                        f"{found}.",
                    )
                    continue
                for index in found:
                    _add(
                        rows,
                        check,
                        _element_key(lookup, str(table), index),
                        "An impedance is outside pandapower's plausible ohmic range.",
                    )
    elif check == "nominal_voltages_dont_match" and isinstance(value, dict):
        for table, aspects in value.items():
            for aspect, indices in aspects.items():
                for index in indices:
                    _add(
                        rows,
                        check,
                        _element_key(lookup, str(table), index),
                        f"The transformer nominal voltage does not match its bus ({aspect}).",
                    )
    elif check == "multiple_voltage_controlling_elements_per_bus" and isinstance(value, dict):
        for kind, buses in value.items():
            for number in buses:
                _add(
                    rows,
                    check,
                    _element_key(lookup, "bus", number),
                    f"Multiple voltage-controlling elements share this bus ({kind}).",
                )
    elif check == "wrong_reference_system" and isinstance(value, dict):
        for table, indices in value.items():
            for index in indices:
                _add(
                    rows,
                    check,
                    _element_key(lookup, str(table), index),
                    "Active power is negative in pandapower's load reference system.",
                )
    elif check == "deviation_from_std_type" and isinstance(value, dict):
        for table, elements in value.items():
            for index, found in elements.items():
                _add(
                    rows,
                    check,
                    _element_key(lookup, str(table), index),
                    f"The element differs from its standard type: {found}.",
                )
    elif check == "numba_comparison" and isinstance(value, dict):
        for table, columns in value.items():
            for column, deviations in columns.items():
                for index, deviation in deviations.items():
                    _add(
                        rows,
                        check,
                        _element_key(lookup, str(table), index),
                        f"{column} differs between numba modes by {deviation}.",
                    )
    elif check == "parallel_switches" and isinstance(value, list):
        for group in value:
            for index in group:
                _add(
                    rows,
                    check,
                    _element_key(lookup, "switch", index),
                    f"This switch is parallel with switches {group}.",
                )
    elif isinstance(value, bool):
        _add_bool_result(rows, check, value)
    elif check == "overload" and isinstance(value, dict):
        detail = "; ".join(f"{part} overload suspected: {found}" for part, found in value.items())
        _add(rows, check, _CASE, detail)
    elif check == "test_subnet_from_zone" and isinstance(value, dict):
        failed = [str(zone) for zone, solved in value.items() if not solved]
        _add(rows, check, _CASE, f"Power flow failed in zones: {', '.join(failed)}.")
    else:
        _add(rows, check, _CASE, f"pandapower reported {value!r}.")


def _findings(
    built: BuiltNetwork, results: dict[str, Any], errors: dict[str, Any]
) -> list[dict[str, str]]:
    """Convert all check results and per-check errors to unique, sorted table rows."""
    lookup = _key_lookup(built)
    rows: dict[tuple[str, str], list[str]] = {}
    for check, value in results.items():
        _add_result(rows, lookup, check, value)
    for check, error in errors.items():
        _add(rows, check, _CASE, f"The check could not run: {error}")
    return [
        {"check": CHECKS.get(check, check), "key": key, "detail": "; ".join(rows[(check, key)])}
        for check, key in sorted(rows)
    ]


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Run pandapower's full diagnostic battery on a private copy of the loaded net."""
    del options  # This study has no options; run_routine has already checked that.
    import pandapower as pp
    from pandapower.diagnostic import Diagnostic
    from pandapower.diagnostic.diagnostic_functions import (
        default_argument_values,
        default_diagnostic_functions,
    )

    built = state.require_built()
    net = copy.deepcopy(built.net)
    diagnostic = Diagnostic(add_default_functions=False)
    diagnostic.kwargs = dict(default_argument_values)
    tolerance = "nom_voltage_tolerance"
    diagnostic.kwargs.setdefault(tolerance, diagnostic.kwargs["nominal_voltage_tolerance"])
    for name, check, needs in default_diagnostic_functions:
        diagnostic.register_function(check, [tolerance] if name == _NOMINAL else needs, name)
    found = diagnostic.diagnose_network(
        net,
        report_style=None,
        return_result_dict=True,
        run=pp.runpp,
        trafo_model="pi",
        numba=False,
    )
    results = found if isinstance(found, dict) else {}
    return Answer(
        method=(
            "pandapower's Diagnostic checks run on a deep copy of the case, with trial "
            "power flows using pi transformers and numba disabled."
        ),
        status="diagnosed",
        tables={"findings": _findings(built, results, diagnostic.diag_errors)},
        notes=[
            *built.notes,
            "pandapower's default diagnostic thresholds and scaling factors are used, "
            "including 0.1 percent injections and 1 percent line parameters in trial solves.",
        ],
    )
