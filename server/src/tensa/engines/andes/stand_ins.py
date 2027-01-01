"""The kinds ANDES has no model for and runs as another one.

ANDES's own reader of PSS/E data does the same, and says nothing of it. The case keeps the
model it was given with every constant, which is what the other engines are handed; here is only
what the System has in its place, in the way of that reader, and the sentence that says so.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from tensa.engines.case_doc import CaseDocument, DeviceRecord
from tensa.engines.keys import named
from tensa.engines.language import kinds
from tensa.engines.language.holding import holding

Handle = tuple[str, int | str]


@dataclass(frozen=True)
class StandIn:
    """The model of ANDES a kind is run as, the params it is given, and what that changes."""

    model: str
    params_of: Callable[[Mapping[str, Any]], dict[str, Any]]
    difference: str


#: What a salient pole machine and a round rotor one call the same constant.
_ALIKE = {
    "D": "D", "xd": "Xd", "xq": "Xq", "xd1": "Xd1", "xd2": "Xd2", "xl": "Xl", "S10": "S10",
    "S12": "S12", "Td10": "Tdo1", "Td20": "Tdo2", "Tq20": "Tqo2", "Sn": "Sn", "Vn": "Vn",
    "ra": "ra",
}  # fmt: skip


def _round_rotor(given: Mapping[str, Any]) -> dict[str, Any]:
    """A GENSAL as a GENROU: its q axis takes the transient values of the d axis."""
    params = {own: given[name] for own, name in _ALIKE.items() if given.get(name) is not None}
    if given.get("H") is not None:
        params["M"] = 2.0 * float(given["H"])
    for own, name in (("xq1", "Xd1"), ("xq2", "Xd2"), ("Tq10", "Tdo1")):
        if given.get(name) is not None:
            params[own] = given[name]
    return params


def _nothing(_given: Mapping[str, Any]) -> dict[str, Any]:
    return {}


_PLAIN_EXCITER = StandIn(
    "SEXS", _nothing, "none of its constants is used: SEXS has its usual values"
)

STAND_INS: Mapping[str, StandIn] = {
    "GENSAL": StandIn(
        "GENROU", _round_rotor, "its q axis is given the transient reactance and time constant of the d axis"
    ),
    "ESAC6A": _PLAIN_EXCITER,
    "SCRX": _PLAIN_EXCITER,
    "EXPIC1": _PLAIN_EXCITER,
    "GGOV1": StandIn(
        "TGOV1",
        lambda given: {"R": given["R"]} if given.get("R") is not None else {},
        "only its droop is used: the rest of TGOV1 has its usual values",
    ),
}


def acts_through(kind: str, param: str) -> tuple[str, float] | None:
    """The one param of the stand-in that ``param`` of ``kind`` is in a System, and what it is
    multiplied by there. ``None`` for one ANDES does not use, or that makes more than one."""
    one, two = (STAND_INS[kind].params_of({param: value}) for value in (1.0, 2.0))
    if len(one) != 1:
        return None
    [(own, factor)] = one.items()
    return (own, factor) if two[own] == 2.0 * factor else None


def acting_params(kind: str) -> list[str]:
    """The params of ``kind`` a change during a run can reach."""
    return [
        name
        for name, entry in kinds()[kind]["params"].items()
        if entry["type"] == "number" and acts_through(kind, name) is not None
    ]


def alteration(kind: str, param: str, method: str, amount: float) -> tuple[str, float]:
    """The param and the amount an ``Alter`` of ``param`` of ``kind`` takes on its stand-in.

    Raises ``ValueError``, in words for the user, where there is none.
    """
    found = acts_through(kind, param)
    if found is None:
        some = acting_params(kind)
        raise ValueError(
            f"ANDES has no {kind} and runs it as {STAND_INS[kind].model}, where a change of {param} "
            f"has no single meaning. It can change {', '.join(some) if some else 'none of its values'}"
        )
    own, factor = found
    return own, amount if method in ("*", "/") else amount * factor


def runs_as(kind: str) -> str | None:
    """The model of ANDES an element of ``kind`` is in a System, ``None`` where it is in none."""
    if kinds()[kind]["engines"].get("andes") is not None:
        return kind
    return STAND_INS[kind].model if kind in STAND_INS else None


def stand_ins(document: CaseDocument, handles: Mapping[str, Handle]) -> dict[str, Handle]:
    """The model and the idx in a System of each element ANDES runs as another kind, by key.

    ANDES has one model for a unit that meets the balance of its bus and one for a unit that gives
    its output. Which a unit is follows from the case (``language/holding.py``). The two have
    their idx in common, so it keeps its own.
    """
    found: dict[str, Handle] = {}
    balance = holding(document).balance
    for unit in document.generators:
        model = "Slack" if unit.key in balance else "PV"
        if unit.key in handles and handles[unit.key][0] != model:
            found[unit.key] = (model, handles[unit.key][1])
    taken = {(kind, str(idx)) for kind, idx in handles.values()}
    for device in document.devices:
        if device.kind not in STAND_INS or device.key not in handles:
            continue
        model, idx = STAND_INS[device.kind].model, handles[device.key][1]
        if (model, str(idx)) in taken:
            idx = f"{device.kind}_{idx}"
        while (model, str(idx)) in taken:
            idx = f"{idx}_"
        taken.add((model, str(idx)))
        found[device.key] = (model, idx)
    return found


def notes_of(devices: list[DeviceRecord]) -> list[str]:
    """What is run as another model, a sentence for each kind."""
    by_kind: dict[str, list[str]] = {}
    for device in devices:
        by_kind.setdefault(device.kind, []).append(device.key)
    return [
        f"ANDES has no {kind} and runs {named(keys)} as {STAND_INS[kind].model}: "
        f"{STAND_INS[kind].difference}"
        for kind, keys in by_kind.items()
    ]


__all__ = [
    "STAND_INS",
    "StandIn",
    "acting_params",
    "acts_through",
    "alteration",
    "notes_of",
    "runs_as",
    "stand_ins",
]
