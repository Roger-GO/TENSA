"""The edits a session makes to its case, kept so they can be replayed.

``OpenCase`` keeps every element added, every parameter changed and every element deleted since
the case was loaded, in order. The open case is the document the file gave (or an empty one)
with that log applied, which ``tensa.engines.language.held`` does.
That one rule is what the rest follows from:

- taking the last edit back is the case with the log up to it, whatever kind of edit it was,
  and putting it back is the case with it;
- deleting an element the case file brought is one more entry, replayed like the others, so
  the file is never written and the delete can be taken back.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

# A device, as the model that holds it and its idx.
DeviceRef = tuple[str, int | str]

# References that say what a bus belongs to: a code of the case, which a system can hold
# with no device of that idx, so nothing goes when the device it names does.
LABEL_PARAMS: frozenset[str] = frozenset({"area", "zone", "owner"})


@dataclass(frozen=True)
class AddOp:
    """One device added: the params ``System.add`` was given, idx included.

    ``key`` is the key the element was given, and ``number`` the number of a bus, so that the
    log applied again gives every element the name it had.
    """

    model: str
    params: dict[str, Any]
    key: str | None = None
    number: int | None = None


@dataclass(frozen=True)
class EditOp:
    """Values written to one device's params, as they were written."""

    model: str
    idx: int | str
    params: dict[str, Any]


@dataclass(frozen=True)
class DroppedDisturbance:
    """A pending disturbance a delete dropped because it acted on what went.

    ``position`` is where it stood in the session's list of pending
    disturbances, and ``restored_position`` where it stood among the ones a
    bundle or a snapshot had replayed (``None`` when the client committed it),
    so taking the delete back puts both back where they were.
    """

    position: int
    #: As the session of the engine holds it.
    spec: Any
    restored_position: int | None = None


@dataclass(frozen=True)
class DeleteOp:
    """One element deleted, with everything that went with it.

    ``devices`` is every device the delete removes from the System the log is
    replayed on: the element itself, last, after the devices that depended on
    it and the case's own events that acted on any of them. ``dropped`` is not
    replayed (a pending disturbance is not part of that System); it is what
    taking the delete back has to put back.
    """

    model: str
    idx: int | str
    devices: tuple[DeviceRef, ...]
    dropped: tuple[DroppedDisturbance, ...] = ()


@dataclass(frozen=True)
class FillOp:
    """Values put into the case for an analysis: by key, then by field of the case document.

    They are one entry however many elements they are on, so one undo takes them all back.
    """

    values: dict[str, dict[str, Any]]


Op = AddOp | EditOp | DeleteOp | FillOp


@dataclass(frozen=True)
class EditStep:
    """What one entry of the log did, for a client to name it.

    ``params`` are the names an edit wrote, and ``also`` is how many devices a
    delete removed besides the one it names. A ``fill`` names no device of an engine:
    its ``model`` is ``Case``, its ``idx`` the key of the first element it gave a value,
    ``params`` the fields and ``also`` how many more elements it gave values.
    """

    op: Literal["add", "edit", "delete", "fill"]
    model: str
    idx: int | str | None
    params: tuple[str, ...] = ()
    also: int = 0


def step_of(op: Op) -> EditStep:
    """The step a log entry amounts to."""
    if isinstance(op, AddOp):
        return EditStep(op="add", model=op.model, idx=plain_idx(op.params.get("idx")))
    if isinstance(op, EditOp):
        return EditStep(
            op="edit", model=op.model, idx=plain_idx(op.idx), params=tuple(op.params)
        )
    if isinstance(op, FillOp):
        fields = dict.fromkeys(name for given in op.values.values() for name in given)
        return EditStep(
            op="fill",
            model="Case",
            idx=next(iter(op.values), None),
            params=tuple(fields),
            also=len(op.values) - 1,
        )
    return EditStep(
        op="delete", model=op.model, idx=plain_idx(op.idx), also=len(op.devices) - 1
    )


# ----- references -----


def plain_idx(value: Any) -> Any:
    """An idx as a plain ``int`` or ``str``: ANDES hands back numpy scalars too."""
    if value is None or isinstance(value, int | str):
        return value
    item = value.item() if hasattr(value, "item") else value
    return item if isinstance(item, int | str) else str(item)
