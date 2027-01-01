"""One analysis of one case in several engines, in this process, and how far they are apart."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from tensa.engines.case_doc import CaseDocument
from tensa.engines.case_rows import case_rows
from tensa.engines.pandapower.runtime import pandapower_runtime
from tensa.engines.routines import AREA_OPTIONS, ROUTINES, compare_answers, run_routine
from tensa.engines.routines import routine as find
from tensa.engines.veragrid.runtime import veragrid_runtime
from tests._engines import need

RUNTIMES = {"pandapower": pandapower_runtime, "veragrid": veragrid_runtime}
#: The analyses that more than one of these engines does.
SHARED = [
    item.routine for item in ROUTINES if len({"andes", "pandapower", "veragrid"} & set(item.engines)) > 1
]


def options_for(document: CaseDocument, routine: str) -> dict[str, Any]:
    """What the analysis has to be told: the case's own rows, and the usual value of the rest."""
    given: dict[str, Any] = {}
    fed = _fed(document)
    for option in find(routine).options:
        if not option.required:
            continue
        if option.from_case:
            rows = case_rows(document, routine, option.name).rows
            needed = [column.name for column in option.columns if column.required]
            given[option.name] = [
                {name: value for name, value in row.items() if value is not None}
                for row in rows
                if all(row[name] is not None for name in needed)
            ]
        elif option.typical is not None:
            given[option.name] = option.typical
        elif option.name in AREA_OPTIONS:
            taken = {given.get(name) for name in AREA_OPTIONS}
            given[option.name] = min({bus.area for bus in document.buses if bus.area is not None} - taken)
        elif option.kind == "numbers":
            given[option.name] = [0.6, 0.8, 1.0, 0.9]
        elif option.kind == "keys":
            given[option.name] = fed[: max(2, len(fed) // 2)]
            if routine == "equivalent":
                # The reference of every part of the network has to stay.
                references = [bus.key for bus in document.buses if bus.type == "ref" and bus.in_service]
                given[option.name] = list(dict.fromkeys(given[option.name] + references))
        elif option.kind == "key":
            given[option.name] = fed[len(fed) // 2]
        else:
            raise LookupError(f"nothing says what to give {option.name}")
    return given


def _fed(document: CaseDocument) -> list[str]:
    """The buses of the network with the first reference, nearest to it first."""
    key = {bus.number: bus.key for bus in document.buses if bus.in_service}
    near: dict[int, set[int]] = {number: set() for number in key}
    for branch in (*document.lines, *document.transformers):
        if branch.in_service and branch.from_bus in key and branch.to_bus in key:
            near[branch.from_bus].add(branch.to_bus)
            near[branch.to_bus].add(branch.from_bus)
    order = [next(bus.number for bus in document.buses if bus.type == "ref" and bus.in_service)]
    for number in order:
        order += sorted(near[number] - set(order))
    return [key[number] for number in order]


def states(document: CaseDocument, folder: Path, *engines: str) -> dict[str, Any]:
    """The case opened in ANDES and in ``engines`` (left out, in each of ``RUNTIMES``), as it is
    handed to a side session. Without one of them the test skips."""
    from tensa.core.wrapper import Wrapper

    engines = engines or tuple(RUNTIMES)
    need(*(name for name in engines if name in RUNTIMES))
    wrapper = Wrapper(workspace=folder)
    wrapper.load_document(document)
    found: dict[str, Any] = {"andes": wrapper}
    for name in engines:
        if name not in RUNTIMES:
            continue
        runtime = RUNTIMES[name]()
        found[name] = runtime.make_state(None, None, None)
        given = {"document": document.model_dump(mode="json", by_alias=True)}
        runtime.dispatch(found[name], "load_exchange", given, None, None, None)
    return found


#: What only one engine has to be told: it works out a machine's fault current with it.
_ONLY_OF = {
    ("pandapower", name): {"rated_power_factor": 0.85} for name in ("unbalanced_fault", "protection")
}


def answers(held: Mapping[str, Any], routine: str, options: Mapping[str, Any]) -> dict[str, Any]:
    """What each engine that has the analysis answers, or the reason it refuses."""
    told: dict[str, Any] = {}
    for engine in find(routine).engines:
        if engine not in held:
            continue
        try:
            told[engine] = run_routine(engine, held[engine], {"routine": routine, "options": {**options, **_ONLY_OF.get((engine, routine), {})}})
        except Exception as exc:  # noqa: BLE001 - a refusal is part of what is compared
            told[engine] = exc
    return told


def apart(told: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Each engine that answered against the first that did."""
    ran = {name: answer for name, answer in told.items() if isinstance(answer, dict)}
    if len(ran) < 2:
        return {}
    first, *rest = ran
    return {name: compare_answers(ran[first], ran[name]) for name in rest}


def shares(comparison: Mapping[str, Any]) -> dict[str, tuple[float, str]]:
    """The largest difference of each quantity as a share of its largest value, and where it is."""
    return {
        row["quantity"]: (
            abs(row["largest"]) / row["scale"] if row["scale"] > 1e-9 else abs(row["largest"]), row["at"],
        )
        for row in comparison["quantities"]
    }  # fmt: skip
