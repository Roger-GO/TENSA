"""The models of ANDES and their parameters, read from the file that was made of them.

``andes_models.json`` is written by ``scripts/build_andes_models.py`` from the
installed ANDES, so that the server process, which never imports ANDES, knows every
model a system can hold: its group, what it is, and for each parameter the kind, the
unit, the default, whether it is needed, and what a reference points to. A test holds
the file to the installed ANDES.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

_FILE: Final = Path(__file__).with_name("andes_models.json")


@dataclass(frozen=True)
class AndesModel:
    """One model: the group ANDES has it in, a line on it, and its parameters."""

    name: str
    group: str
    info: str | None
    params: tuple[dict[str, Any], ...]


def _read() -> dict[str, AndesModel]:
    data = json.loads(_FILE.read_text(encoding="utf-8"))
    return {
        name: AndesModel(name, model["group"], model["info"], tuple(model["params"]))
        for name, model in data["models"].items()
    }


#: Every model by name, in the order ANDES has them.
ANDES_MODELS: Final[Mapping[str, AndesModel]] = _read()


def group_of(model: str) -> str | None:
    """The ANDES group ``model`` belongs to, or ``None`` for a model that is not ANDES's."""
    found = ANDES_MODELS.get(model)
    return found.group if found is not None else None


def models_of(*groups: str) -> tuple[str, ...]:
    """The models of ``groups``, in the order ANDES has them."""
    return tuple(name for name, model in ANDES_MODELS.items() if model.group in groups)


__all__ = ["ANDES_MODELS", "AndesModel", "group_of", "models_of"]
