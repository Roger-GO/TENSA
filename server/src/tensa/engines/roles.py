"""The role of a PSS/E dynamic model name, shared by every engine's adapter.

A dynamic model is a machine, an exciter, a governor, a stabiliser or a renewable
plant controller; anything else is ``other``. The group the catalogue has it in says which.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from tensa.engines.language import kinds

ROLES: tuple[str, ...] = ("machine", "exciter", "governor", "pss", "renewable", "other")

#: What a model of each group is in its unit, in the order the models act on one another.
IN_A_UNIT: Final[Mapping[str, str]] = {
    "SynGen": "machine", "DG": "distributed source", "Exciter": "exciter", "TurbineGov": "governor",
    "PSS": "stabiliser", "RenGen": "converter", "RenExciter": "electrical control",
    "RenPlant": "plant control", "RenGovernor": "drive train", "RenAerodynamics": "aerodynamic model",
    "RenPitch": "pitch control", "RenTorque": "torque control", "RenMechanical": "mechanical model",
}  # fmt: skip

#: The parameters that say which part of the active and of the reactive power a model takes over.
SHARES: Final = {"gammap": "active", "gammaq": "reactive"}
#: The role of each group of the catalogue that is part of a generating unit.
_BY_GROUP = {
    "SynGen": "machine",
    "Exciter": "exciter",
    "TurbineGov": "governor",
    "PSS": "pss",
    "DG": "renewable",
}


def role_of_group(group: str) -> str:
    """The role of the kinds of ``group``, one of :data:`ROLES`."""
    return _BY_GROUP.get(group) or ("renewable" if group.startswith("Ren") else "other")


def role_of_model(model: str) -> str:
    """The role of the dynamic model ``model``, one of :data:`ROLES`.

    A model the catalogue does not have is told by its name alone, as far as that goes.
    """
    name = model.strip().upper()
    kind = kinds().get(name)
    if kind is not None:
        return role_of_group(str(kind["group"]))
    return "renewable" if name.startswith(("RE", "WT")) else "other"
