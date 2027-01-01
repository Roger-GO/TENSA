"""What Sienna says of a dynamic model that starts beyond one of its limits, in TENSA's words.

PowerSimulationsDynamics checks most models as it sets them to the power flow. Of a turbine beyond
its valve it says an error and builds no simulation; of a regulator beyond its ceiling it logs one
and runs on from there. Either names the unit by the name it has in PowerSystems.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

from tensa.core.errors import SiennaError

_LIMITS = re.compile(r"(outside (of )?(the |its |inverter )?(\w+ )?limits|out of limits)", re.I)
_UNIT = re.compile(r"\bgenerator-(\d+-[^\s,:()]+?)(?=[\s,:()]|\.(?:\s|$)|$)")

_WHAT_TO_DO = (
    "To have the run start within the limits, change the limit, or the voltage or the power of "
    "the unit."
)


def notes_on_start(notes: Iterable[Any]) -> list[str]:
    """What an answer says of the models that started beyond a limit, from the ``notes`` of Julia."""
    said = dict.fromkeys(
        _of_the_case(str(note.get("text", "")))
        for note in notes
        if isinstance(note, Mapping)
        and note.get("level") in ("warning", "error")
        and _LIMITS.search(str(note.get("text", "")))
    )
    if not said:
        return []
    return [
        "The power flow asks more of a model than its limits allow, and Sienna starts the model "
        f"there all the same. Its packages say: {' '.join(said)} {_WHAT_TO_DO}"
    ]


def start_refused(error: SiennaError) -> SiennaError:
    """``error`` as the caller is told it: one about a start beyond a limit says so first."""
    text = str(error)
    if error.stage != "build" or not _LIMITS.search(text):
        return error
    return SiennaError(
        "The power flow asks more of a model than its limits allow, and Sienna does not start such "
        f"a run. Its packages say: {_of_the_case(text)} {_WHAT_TO_DO}",
        stage=error.stage,
    )


def _of_the_case(text: str) -> str:
    """``text`` with the units named as the case names them, as one sentence."""
    own = text.removeprefix("PSID could not build the simulation: ").strip()
    own = re.sub(r"\s+", " ", _UNIT.sub(r"gen:\1", own))
    return own if own.endswith(".") else own + "."


__all__ = ["notes_on_start", "start_refused"]
