"""The elements of the open case that ANDES has no model for, or runs as another one.

The case is TENSA's (``tensa.engines.language.held``), so it can hold a model only other engines
know. Such an element is shown, added, changed and deleted as any other: on the document
(``tensa.core.case_edits``). The System is then built again, which leaves it out or has a model of ANDES in its place
(``tensa.engines.andes.stand_ins``).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING, Any

from tensa.core.case_edits import entry_of, is_beyond, listed_among
from tensa.core.edit_log import DeviceRef, dependents
from tensa.core.wrapper.results import TopologySnapshot

if TYPE_CHECKING:
    from tensa.engines.language.held import HeldCase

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
            getattr(snapshot, listed_among(device.kind)).append(entry_of(held, device.key))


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


def handles_in(held: HeldCase) -> Iterable[tuple[str, str]]:
    """The handles of the elements only the case has."""
    return ((kind, str(idx)) for kind, idx in held.handles.values() if is_beyond(kind))


__all__ = [
    "add_beyond",
    "all_dependents",
    "handles_in",
]
