"""What a document says in names the catalogue does not have, and what is connected wrongly.

A document can be written by hand and by any program, so a name that is misspelt or a key that
is of another element is found here, by the catalogue alone and the same way for every form.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator, Mapping
from difflib import get_close_matches
from typing import Any, Final, NamedTuple

from tensa.engines.case_doc import CaseDocument, CaseDocumentError, DeviceRecord
from tensa.engines.language import kinds, kinds_in
from tensa.engines.language.plain import SWITCHED_SHUNTS

#: The kinds the elements of each list of the network are, and what a person calls one.
NETWORK_KINDS: Final[Mapping[str, tuple[frozenset[str], str]]] = {
    "buses": (frozenset({"Bus"}), "bus"),
    "lines": (frozenset({"Line"}), "line"),
    "transformers": (frozenset({"Line"}), "transformer"),
    "generators": (frozenset({"PV", "Slack"}), "generator"),
    "loads": (frozenset({"PQ"}), "load"),
    "shunts": (frozenset({"Shunt"}), "shunt"),
}
#: What the targets the network answers to are called; any other goes by its kind or group.
_TARGETS: Final = {
    "Bus": "a bus", "ACNode": "a bus", "ACTopology": "a bus", "ACLine": "a line or a transformer",
    "StaticGen": "a generator", "StaticLoad": "a load", "PQ": "a load", "Shunt": "a shunt",
    "SynGen": "a synchronous machine", "Exciter": "an exciter", "DG": "a distributed unit",
    "RenGen": "a converter", "RenExciter": "a converter's electrical control",
    "RenGovernor": "a wind turbine's drive train", "RenAerodynamics": "a wind turbine's aerodynamics",
    "RenPitch": "a wind turbine's pitch control", "PLL": "a phase-locked loop",
    "BusFreq": "a bus frequency measurement", "BusROCOF": "a measurement of the rate of change of frequency",
    "COI": "a center of inertia", "Area": "an area", "Node": "a DC node",
}
#: What a device can have beside the parameters of its kind: the id of its record in a PSS/E file.
_BESIDE: Final = frozenset({"id"})
#: How many mistakes one message names.
_MOST: Final = 10
#: How many elements a refusal lists of those a name could have been.
_SHOWN: Final = 10


class Misplaced(NamedTuple):
    """A connection to an element of a kind it cannot be made to."""

    device: DeviceRecord
    param: str
    key: str
    is_a: str
    expected: str


def expected_kinds(kind: str, param: str, params: Mapping[str, Any]) -> tuple[frozenset[str], str]:
    """The kinds a reference of an element of ``kind`` can name, and what they are called.

    None are listed where the catalogue does not say, such as for an owner.
    """
    item = kinds()[kind]["params"].get(param, {})
    target = str(item.get("to") or params.get(item.get("kind_in", ""), "") or "")
    allowed = frozenset(kinds_in("Bus" if target == "ACTopology" else target))
    return allowed, _TARGETS.get(target, f"an element of {target}")


def those_there(handles: Mapping[str, tuple[str, int | str]], allowed: Collection[str]) -> str:
    """What the case has of the kinds of ``allowed``, for the refusal of one it has not."""
    found = [str(idx) for kind, idx in handles.values() if kind in allowed]
    if not found:
        return "It has none."
    more = f" and {len(found) - _SHOWN} more" if len(found) > _SHOWN else ""
    return f"It has {', '.join(found[:_SHOWN])}{more}."


def not_there(
    handles: Mapping[str, tuple[str, int | str]],
    kind: str, param: str, params: Mapping[str, Any], value: Any,
) -> str:
    """The refusal of a reference to an element the case does not have, with those it has."""
    allowed, called = expected_kinds(kind, param, params)
    # "a bus" in "the case has no bus 9".
    plain = called.removeprefix("an ").removeprefix("a ")
    return f"the case has no {plain} {value!r}. {those_there(handles, allowed)}"


def misplaced(document: CaseDocument) -> Iterator[Misplaced]:
    """The connections of the devices to an element of another kind than the catalogue asks for."""
    held = {
        record.key: (allowed, f"a {word}")
        for bucket, (allowed, word) in NETWORK_KINDS.items()
        for record in getattr(document, bucket)
    }
    held |= {
        model.key: (frozenset({model.model}), f"of the kind {model.model}")
        for model in document.dynamics
        if model.model in kinds()
    }
    held |= {device.key: (frozenset({device.kind}), f"of the kind {device.kind}") for device in document.devices}
    for device in document.devices:
        if device.kind not in kinds():
            continue
        for param, given in device.refs.items():
            allowed, expected = expected_kinds(device.kind, param, device.params)
            for key in given if isinstance(given, list) else [given]:
                if allowed and key in held and not allowed & held[key][0]:
                    yield Misplaced(device, param, key, held[key][1], expected)


def near(name: str, known: Iterable[str]) -> str | None:
    """The one of ``known`` that ``name`` is likely a misspelling of."""
    by_folded = {one.casefold(): one for one in known}
    found = get_close_matches(name.casefold(), list(by_folded), 1, 0.6)
    return by_folded[found[0]] if found else None


def _connections(document: CaseDocument) -> Iterator[tuple[DeviceRecord, str, str]]:
    for device in document.devices:
        for param, given in device.refs.items():
            for key in given if isinstance(given, list) else [given]:
                yield device, param, key


def _mistakes(document: CaseDocument) -> Iterator[str]:
    network = {record.key for bucket in NETWORK_KINDS for record in getattr(document, bucket)}
    # The shunt a switched one stands for has its key, in the form of the case an engine reads.
    alike = {shunt.key for shunt in document.shunts}
    seen: set[str] = set()
    for device in document.devices:
        if device.kind not in kinds():
            meant = near(device.kind, kinds())
            yield f"{device.key} is of the kind {device.kind}, which TENSA does not have" + (
                f"; did you mean {meant}?" if meant else ""
            )
        elif device.key in seen or (
            device.key in network and not (device.kind in SWITCHED_SHUNTS and device.key in alike)
        ):
            yield f"two elements have the key {device.key}"
        seen.add(device.key)
    there = network | seen | {model.key for model in document.dynamics}
    for device, param, key in _connections(document):
        if key not in there:
            yield f"{param} of {device.key} names {key}, which is no element of the case"
    for wrong in misplaced(document):
        yield (
            f"{wrong.param} of {wrong.device.key} names {wrong.key}, which is {wrong.is_a}; "
            f"{wrong.expected} goes there"
        )


def require_devices(document: CaseDocument) -> None:
    """Refuse a document with a device of no kind, a key two elements have, or a connection to
    nothing or to an element of the wrong kind. The error has all that is wrong with it."""
    if wrong := list(_mistakes(document)):
        more = f"; and {len(wrong) - _MOST} more" if len(wrong) > _MOST else ""
        raise CaseDocumentError("; ".join(wrong[:_MOST]) + more)


def _not_known(kind: str, name: str, known: Iterable[str]) -> str:
    meant = near(name, known)
    return (
        f"{name} of {kind} is not a parameter TENSA knows. It is kept and written back, and no "
        "analysis uses it." + (f" Did you mean {meant}?" if meant else "")
    )


def unknown_names(document: CaseDocument) -> list[str]:
    """A sentence for each parameter of a kind the catalogue does not have, and for each
    connection to an element that is not there, which a reader keeps as it was given.

    None says which elements it is about, so that the file of a changed case says it once.
    """
    said: dict[str, None] = {}
    for bucket, (its_kinds, word) in NETWORK_KINDS.items():
        known = {name: item for kind in its_kinds for name, item in kinds()[kind]["params"].items()}
        for record in getattr(document, bucket):
            for name in record.more.keys() - known.keys():
                said[_not_known(f"a {word}", name, known)] = None
    for device in document.devices:
        if device.kind not in kinds():
            continue
        params = kinds()[device.kind]["params"]
        connections = [name for name, item in params.items() if item["type"] == "reference"]
        for name in device.params.keys() - params.keys() - _BESIDE:
            said[_not_known(device.kind, name, params)] = None
        for name in device.refs.keys() - set(connections):
            said[_not_known(device.kind, name, connections)] = None
        for name in connections:
            if device.params.get(name) is not None and expected_kinds(device.kind, name, device.params)[0]:
                said[
                    f"{name} of {device.kind} names an element the case does not have. It is kept as "
                    "it was given, and no analysis uses it."
                ] = None
    return sorted(said)


def with_unknown_names(document: CaseDocument) -> CaseDocument:
    """``document`` with :func:`unknown_names` among its notes, each once."""
    new = [note for note in unknown_names(document) if note not in document.notes]
    return document.model_copy(update={"notes": [*document.notes, *new]}) if new else document


__all__ = [
    "Misplaced", "expected_kinds", "misplaced", "near", "not_there", "require_devices", "those_there",
    "unknown_names",
    "with_unknown_names",
]
