"""The elements of the open case that ANDES has no model for, or runs as another one.

The case is TENSA's (``tensa.engines.language.held``), so it can hold a model only other engines
know. Such an element is shown, added, changed and deleted as any other: on the document. The
System is then built again, which leaves it out or has a model of ANDES in its place
(``tensa.engines.andes.stand_ins``).
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING, Any, Final

from tensa.core.andes_models import ANDES_MODELS
from tensa.core.edit_log import AddOp, DeviceRef, EditOp, dependents
from tensa.core.errors import ElementNotFoundError, ElementValidationError
from tensa.core.wrapper.params import (
    _CONTROLLER_MODEL_NAMES,
    _GENERATOR_MODEL_NAMES,
    _LOAD_MODEL_NAMES,
)
from tensa.core.wrapper.results import TopologyEntry, TopologySnapshot
from tensa.engines.language import kinds

if TYPE_CHECKING:
    from tensa.engines.language.held import HeldCase

#: What a topology lists the elements of a group among; one of any other group is an ``other``.
_LISTED_AMONG: Final[dict[str, str]] = {
    **{
        ANDES_MODELS[name].group: listed
        for names, listed in (
            (_GENERATOR_MODEL_NAMES, "generators"),
            (_LOAD_MODEL_NAMES, "loads"),
            (_CONTROLLER_MODEL_NAMES, "controllers"),
        )
        for name in names
    },
    "SynGen": "generators",
    "Motor": "loads",
}
#: The constants of a record whose layout is not known, in the order the file has them.
_CONSTANTS = "constants"


def is_beyond(kind: str) -> bool:
    """Whether ``kind`` is one TENSA knows and ANDES has no model for."""
    return kind in kinds() and kinds()[kind]["engines"].get("andes") is None


def entry_of(held: HeldCase, key: str) -> TopologyEntry:
    """An element as the topology has it, from the case alone."""
    from tensa.engines.language.held import params_with_idx

    kind, params = params_with_idx(held, key)
    idx = held.handles[key][1]
    name = str(params.pop("name", idx))
    values = getattr(held.records[key], "values", None)
    if values is not None:
        params[_CONSTANTS] = "; ".join(map(str, values))
    return TopologyEntry(idx=idx, name=name, kind=kind, params=params, key=key)


def add_beyond(snapshot: TopologySnapshot, held: HeldCase, own: Mapping[str, DeviceRef]) -> None:
    """Put the elements the System does not hold as they are into ``snapshot``, and take the
    models of ANDES that stand for them (``own``) out of it."""
    lists = ("generators", "loads", "controllers", "others")
    standing = {(model, str(idx)) for model, idx in own.values()}
    if standing:
        for name in lists:
            entries = getattr(snapshot, name)
            setattr(
                snapshot,
                name,
                [entry for entry in entries if (entry.kind, str(entry.idx)) not in standing],
            )
    for device in held.document.devices:
        if is_beyond(device.kind):
            listed = _LISTED_AMONG.get(str(kinds()[device.kind]["group"]), "others")
            getattr(snapshot, listed).append(entry_of(held, device.key))


def all_dependents(
    ss: Any, held: HeldCase, own: Mapping[str, DeviceRef], target: DeviceRef
) -> list[DeviceRef]:
    """Every element that cannot stay without ``target``, nearest first, and the events that act
    on one of them. A model of ANDES that stands for an element is that element."""
    from tensa.engines.language.held import dependents_of

    key = held.keys.get((target[0], str(target[1])))
    here = own.get(key or "", target)
    found: list[DeviceRef] = []
    if here[0] in ss.models:
        stands_for = {(model, str(idx)): held.handles[one] for one, (model, idx) in own.items()}
        found = [
            stands_for.get((model, str(idx)), (model, idx))
            for model, idx in dependents(ss, *here)
        ]
    known = {(model, str(idx)) for model, idx in (target, *found)}
    keys = [one for handle in known if (one := held.keys.get(handle)) is not None]
    for one in dependents_of(held, keys):
        model, idx = held.handles[one]
        if (model, str(idx)) not in known:
            found.append((model, idx))
    return found


def add_op(held: HeldCase, kind: str, params: Mapping[str, Any]) -> AddOp:
    """The edit that adds an element of ``kind`` to the case. Refuses what no engine could run."""
    from tensa.engines.language.held import device_key_for

    known = kinds()[kind]["params"]
    if not any(item["type"] != "reference" for item in known.values()):
        raise ElementValidationError(
            f"{kind} can be read from a PSS/E file and kept, and not be added here: TENSA does "
            "not have the names of its constants"
        )
    checked = _checked(held, kind, params)
    absent = [
        name
        for name, item in known.items()
        if checked.get(name) is None and item.get("default") is None and name != "u"
    ]
    if absent:
        raise ElementValidationError(
            f"{kind} cannot be added without {', '.join(absent)}: there is no usual value for "
            f"{'it' if len(absent) == 1 else 'them'}"
        )
    taken = {str(idx) for model, idx in held.handles.values() if model == kind}
    idx = checked.get("idx")
    if idx in (None, ""):
        number = 1
        while f"{kind}_{number}" in taken:
            number += 1
        idx = f"{kind}_{number}"
    elif str(idx) in taken:
        raise ElementValidationError(f"the case has a {kind} with idx={idx!r} already")
    refs = [
        key
        for name, item in known.items()
        if item["type"] == "reference" and (key := held.key_of(item["to"], checked.get(name)))
    ]
    return AddOp(
        model=kind,
        params={**checked, "idx": idx},
        key=device_key_for(held, kind, idx, refs),
        number=None,
    )


def edit_op(held: HeldCase, kind: str, idx: int | str, params: Mapping[str, Any]) -> EditOp:
    """The edit that changes an element of ``kind``."""
    key = held.keys.get((kind, str(idx)))
    if key is None:
        raise ElementNotFoundError(f"no {kind} with idx={idx!r}")
    if fixed := sorted({"idx", "name"} & params.keys()):
        raise ElementValidationError(
            f"editing {fixed[0]!r} is not supported; create a new element instead"
        )
    return EditOp(model=kind, idx=held.handles[key][1], params=_checked(held, kind, params))


def _checked(held: HeldCase, kind: str, params: Mapping[str, Any]) -> dict[str, Any]:
    """``params`` with every value of the type the catalogue says, and every reference found."""
    known = kinds()[kind]["params"]
    checked: dict[str, Any] = {}
    for name, value in params.items():
        item = known.get(name, {})
        if name in ("idx", "name"):
            checked[name] = value
        elif item.get("type") == "reference":
            key = held.key_of(item["to"], value)
            if key is None:
                raise ElementValidationError(f"{kind}.{name}: the case has no {item['to']} {value!r}")
            checked[name] = held.handles[key][1]
        else:
            checked[name] = _number(kind, name, value, flag=name == "u" or item.get("type") == "flag")
    return checked


def _number(kind: str, name: str, value: Any, *, flag: bool) -> float | int | None:
    if value is None or value == "":
        raise ElementValidationError(f"{kind}.{name} needs a value")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ElementValidationError(f"{kind}.{name} takes a number, not {value!r}") from None
    if not math.isfinite(number):
        raise ElementValidationError(f"{kind}.{name} takes a finite number, not {value!r}")
    if flag:
        if number not in (0.0, 1.0):
            raise ElementValidationError(f"{kind}.{name} is 1 for on or 0 for off, not {value!r}")
        return int(number)
    return number


def handles_in(held: HeldCase) -> Iterable[tuple[str, str]]:
    """The handles of the elements only the case has."""
    return ((kind, str(idx)) for kind, idx in held.handles.values() if is_beyond(kind))


__all__ = [
    "add_beyond",
    "add_op",
    "all_dependents",
    "edit_op",
    "entry_of",
    "handles_in",
    "is_beyond",
]
