"""What VeraGrid is given in the place of a model of the case for it to compute what the model says.

A flag of 0 can leave constants of a control in no equation: the gains of the two PI controllers
of a REECB1 behind QFLAG, and those of the active power of a plant control behind Fflag. VeraGrid
takes the first with a value of 0 only. It reads Fflag as the switch of the droop alone and goes on
controlling the power of the plant with the second. Both are 0 in the record it is given.

VeraGrid takes a REECB1 with some values only for constants that do act: no reference of its own for
the injection of reactive current, and no integral gain in the plant control beside it. Its REECA1
has neither limit. WECC published how to turn the one into the other when it retired the REEC_B
("Converting REEC_B to REEC_A for Solar PV Generators"): the same constants, with what only the
REEC_A has set so that it does nothing. A REECB1 is run so where VeraGrid takes it no other way,
since its own one is the closer of the two: it holds the current orders in a dip.

None of this changes the case, which keeps the model it was given with every constant. ``beside.py``
says when it is done, and :func:`notes_of` says it to a person, as ``engines/andes/stand_ins.py``
does for ANDES.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from tensa.engines.case_doc import DeviceRecord
from tensa.engines.keys import named
from tensa.engines.language import kinds

#: The kinds that are run as another one where they have to be.
STAND_INS: Mapping[str, str] = {"REECB1": "REECA1", "REECBU1": "REECA1"}

#: The voltages the current limits of a REECA1 are given at. They are Imax at each of them.
_VOLTAGES = (0.1, 0.4, 0.8, 1.2)

#: Thresholds with which a voltage of a network is always in a dip.
_ALWAYS = {"Vdip": 98.0, "Vup": 99.0}


@dataclass(frozen=True)
class Idle:
    """The constants of ``kinds`` that a ``flag`` of 0 leaves in no equation of the model. The
    kinds have the constants of the first one, and ``so`` is what the flag does."""

    kinds: tuple[str, ...]
    flag: str
    names: tuple[str, ...]
    so: str


IDLE = (
    Idle(
        ("REECB1", "REECBU1"), "QFLAG", ("VFLAG", "Kqp", "Kqi", "Kvp", "Kvi"),
        "takes neither PI controller of the reactive power, and VeraGrid takes their constants as 0 only",
    ),
    Idle(
        ("REPCA1", "REPCAU1", "REPCTA1", "REPCTAU1"), "Fflag", ("Kpg", "Kig"),
        "leaves the active power alone, where VeraGrid would go on controlling it with these",
    ),
)  # fmt: skip


def _given(device: DeviceRecord, names: Sequence[str]) -> dict[str, Any]:
    """The constants of ``device`` by name. ``names`` are those of its kind in the order of the
    record, for a kind whose constants are given by position."""
    if device.values is None:
        return dict(device.params)
    return dict(zip(names, device.values, strict=False))


def _value(given: Mapping[str, Any], kind: str, name: str) -> float:
    return float(given.get(name, kinds()[kind]["params"][name].get("default") or 0.0))


def without_idle(device: DeviceRecord, names: Sequence[str]) -> DeviceRecord | None:
    """``device`` with 0 for each constant that a flag of it leaves in no equation, or None where it
    has none that is something else."""
    row = next((row for row in IDLE if device.kind in row.kinds), None)
    if row is None:
        return None
    given = _given(device, names)
    idle = {name for name in row.names if _value(given, row.kinds[0], name)}
    if given.get(row.flag) != 0 or not idle:
        return None
    if device.values is None:
        return device.model_copy(update={"params": {**device.params, **dict.fromkeys(idle, 0.0)}})
    values = [
        0.0 if at < len(names) and names[at] in idle else value
        for at, value in enumerate(device.values)
    ]
    return device.model_copy(update={"values": values})


def as_reeca1(device: DeviceRecord, names: Sequence[str]) -> DeviceRecord | None:
    """``device``, a REECB1, as the REECA1 that does the same, or None where VeraGrid has none.

    In a REECB1 the injection of reactive current with the voltage is always on, and in a REECA1
    only in a dip. With QFLAG 0 VeraGrid's REECA1 has the dip for nothing else, so it is told that
    there always is one. With QFLAG 1 a dip also holds the integrators, and the thresholds stay.
    """
    given = _given(device, names)
    if device.values is not None and float(given.pop("busr", 0)):
        return None  # Another bus is a number here, which the params of a kind have no place for.

    def value(name: str) -> float:
        return _value(given, "REECB1", name)

    regulated = value("QFLAG") == 1
    # Neither model means anything with the first two, which only the reader of the REECB1 says,
    # and with both its PI controllers VeraGrid's REECA1 asks for limits of a voltage.
    if value("Imax") <= 0 or value("Vdip") >= value("Vup"):
        return None
    if regulated and value("VFLAG") == 1 and value("VMIN") <= 0:
        return None
    limits = {
        f"{axis}{at}": number
        for at, voltage in enumerate(_VOLTAGES, start=1)
        for axis, number in (
            ("Vq", voltage), ("Iq", value("Imax")), ("Vp", voltage), ("Ip", value("Imax")),
        )
    }  # fmt: skip
    unused = {"PFLAG": 0, "Iqfrz": 0.0, "Thld": 0.0, "Thld2": 0.0, "Vref1": 0.0}
    dip = {} if regulated else _ALWAYS
    changed = {"kind": "REECA1", "params": {**given, **unused, **limits, **dip}, "values": None}
    return device.model_copy(update=changed)


def injects_at_rest(record: DeviceRecord, voltage: float) -> bool:
    """Whether a REECB1 run as the REECA1 ``record`` injects reactive current at ``voltage`` already,
    which the power flow the study starts from does not have."""
    given = record.params
    if given.get("Vdip") != _ALWAYS["Vdip"]:
        return False
    reference, gain = _value(given, "REECB1", "Vref0"), _value(given, "REECB1", "Kqv")
    low, high = _value(given, "REECB1", "dbd1"), _value(given, "REECB1", "dbd2")
    return bool(reference and gain) and not low <= reference - voltage <= high


def notes_of(
    stood_in: Mapping[str, tuple[str, DeviceRecord]],
    idle: Mapping[str, str],
    left_out: Iterable[str],
) -> list[str]:
    """What VeraGrid is given in the place of what the case has, a sentence for each way.

    ``stood_in`` has the kind in the case and the record VeraGrid is given, by key, and ``idle`` the
    kind of each device with constants that are in no equation.
    """
    out = set(left_out)
    said: dict[tuple[str, bool], list[str]] = {}
    for key, (kind, record) in stood_in.items():
        if key not in out:
            always = record.params.get("Vdip") == _ALWAYS["Vdip"]
            said.setdefault((kind, always), []).append(key)
    dip = {
        True: "Its injection of reactive current is on at every voltage, as in the model of the "
        "case, and the orders of the currents are not held in a dip, where the model holds them.",
        False: "Its injection of reactive current is on in a dip only (outside Vdip and Vup), where "
        "the model of the case has it on at every voltage.",
    }
    notes = [
        f"VeraGrid does not take the {kind} of {named(keys)} with the constants it has and runs it as "
        f"a {STAND_INS[kind]} with the same ones, as WECC converts the one to the other: no use of the "
        f"speed, nothing held after a dip, and Imax as the limit at every voltage. {dip[always]}"
        for (kind, always), keys in said.items()
    ]
    for row in IDLE:
        keys = [key for key, kind in idle.items() if kind in row.kinds and key not in out]
        if keys:
            notes.append(
                f"{named(keys)}: {row.flag} 0 {row.so}. {', '.join(row.names)} are 0 in what "
                "VeraGrid is given."
            )
    return notes


__all__ = ["IDLE", "STAND_INS", "as_reeca1", "injects_at_rest", "notes_of", "without_idle"]
