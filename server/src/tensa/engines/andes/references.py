"""What the reference params of ANDES's models point into, and where a device stands in one.

An ``IdxParam`` names the group or the model it points into, a ``Toggle``, an ``Alter`` and a
``TimeSeries`` name theirs in a ``model`` param beside the ``dev``, and the few references ANDES
declares without a target are listed in ``_UNTYPED_REFERENCES``. The catalogue of TENSA's
language has its references from here (``scripts/make_catalogue.py``).
"""

from __future__ import annotations

from typing import Any

from tensa.core.edit_log import LABEL_PARAMS

# Models that name what they act on in two params: the model (or group) in one
# and the device in an ``IdxParam`` that declares no target of its own.
_PAIRED_REFERENCES: dict[str, tuple[str, str]] = {
    "Toggle": ("model", "dev"),
    "Alter": ("model", "dev"),
    "TimeSeries": ("model", "dev"),
}

# References ANDES 2.0.0 declares without saying what they point into, with the
# group they do point into (from each model's own description of the param).
_UNTYPED_REFERENCES: dict[tuple[str, str], str] = {
    ("ST2CUT", "busr"): "ACNode",
    ("ST2CUT", "busr2"): "ACNode",
    ("PLL1", "bus"): "ACNode",
    ("PLL2", "bus"): "ACNode",
    ("WTARA1", "rego"): "RenGovernor",
    ("WTARV1", "rego"): "RenGovernor",
    ("WTPTA1", "rea"): "RenAerodynamics",
    ("WTTQA1", "rep"): "RenPitch",
    ("DGPRCT1", "dev"): "DG",
    ("DGPRCTExt", "dev"): "DG",
}

# Groups a reference names by a name ANDES no longer has.
_RENAMED_GROUPS: dict[str, str] = {"Synchronous": "SynGen"}

# ``IdxParam`` that hold the name of a parameter, not the idx of a device.
_NOT_REFERENCES: frozenset[tuple[str, str]] = frozenset(
    {("Alter", "src"), ("Alter", "attr")}
)


def device_position(model_obj: Any, idx: int | str) -> int | None:
    """Where ``idx`` stands in a model's lists, or ``None`` when it holds no such device.

    An idx is matched as the model holds it (a number as a number, whatever
    integer type ANDES read it into, and text as text) and, failing that, by
    its text: a RAW case holds integers and a client sends text.
    """
    held = _values(getattr(model_obj, "idx", None))
    for position, value in enumerate(held):
        if isinstance(value, str) == isinstance(idx, str) and value == idx:
            return position
    text = str(idx)
    for position, value in enumerate(held):
        if str(value) == text:
            return position
    return None


def _target_of(model: str, name: str, param: Any) -> str | None:
    """The group or model a reference points into, where ANDES or this module says one."""
    target = getattr(param, "model", None)
    if not isinstance(target, str):
        return _UNTYPED_REFERENCES.get((model, name))
    return _RENAMED_GROUPS.get(target, target)


def is_label(name: str, param: Any) -> bool:
    """Whether a reference is only the code of an area, a zone or an owner.

    The ``area`` of an ``ACE`` device is none: it is mandatory, and the device works out
    nothing without it.
    """
    if name not in LABEL_PARAMS:
        return False
    get_property = getattr(param, "get_property", None)
    return not (callable(get_property) and get_property("mandatory"))


def reference_params(ss: Any) -> dict[tuple[str, str], str | None]:
    """Every ``IdxParam`` of every model with what it points into.

    ``None`` is one that names a parameter, or one
    ANDES declares without a target and that is not listed here. A model that
    names the target per device has ``"<model>"``.
    """
    out: dict[tuple[str, str], str | None] = {}
    for name, model_obj in ss.models.items():
        paired = _PAIRED_REFERENCES.get(name)
        for param_name, param in getattr(model_obj, "idx_params", {}).items():
            target = getattr(param, "model", None)
            if (name, param_name) in _NOT_REFERENCES:
                out[(name, param_name)] = None
            elif target is None and paired is not None and param_name == paired[1]:
                out[(name, param_name)] = f"<{paired[0]}>"
            else:
                out[(name, param_name)] = _target_of(name, param_name, param)
    return out


def _values(holder: Any) -> list[Any]:
    """``holder.v`` as a list, empty when there is none."""
    values = getattr(holder, "v", None)
    return [] if values is None else list(values)
