"""One analysis of one case in several engines, in this process, and how far they are apart."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from tensa.engines.case_doc import CaseDocument
from tensa.engines.pandapower.runtime import pandapower_runtime
from tensa.engines.routines import ROUTINES, compare_answers, run_routine
from tensa.engines.routines import routine as find
from tensa.engines.veragrid.runtime import veragrid_runtime

RUNTIMES = {"pandapower": pandapower_runtime, "veragrid": veragrid_runtime}
#: The analyses that more than one of these engines does, with what each cannot do without.
SHARED: dict[str, dict[str, Any]] = {
    name: {} for item in ROUTINES for name in [item.routine]
    if len({"andes", "pandapower", "veragrid"} & set(item.engines)) > 1
}  # fmt: skip


def states(document: CaseDocument, folder: Path) -> dict[str, Any]:
    """The case opened in each engine, as it is handed to a side session."""
    from tensa.core.wrapper import Wrapper

    wrapper = Wrapper(workspace=folder)
    wrapper.load_document(document)
    found: dict[str, Any] = {"andes": wrapper}
    for name, make in RUNTIMES.items():
        runtime = make()
        found[name] = runtime.make_state(None, None, None)
        given = {"document": document.model_dump(mode="json", by_alias=True)}
        runtime.dispatch(found[name], "load_exchange", given, None, None, None)
    return found


def answers(held: Mapping[str, Any], routine: str, options: Mapping[str, Any]) -> dict[str, Any]:
    """What each engine that has the analysis answers, or the reason it refuses."""
    told: dict[str, Any] = {}
    for engine in find(routine).engines:
        if engine not in held:
            continue
        try:
            told[engine] = run_routine(engine, held[engine], {"routine": routine, "options": dict(options)})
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
