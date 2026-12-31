"""The events of a case as ANDES's ``Fault``, ``Toggle`` and ``Alter`` devices, both ways.

The document says what happens in the words of the study document (spec section 6.4): a branch
opens, a unit is lost, a load draws so much from then on. ANDES has a device that shorts a bus,
one that flips the status of whatever it names, and one that changes a parameter.
:func:`events_of` reads those devices and :func:`event_devices` gives the ones an event needs.

An event of the document has, beside the fields of a disturbance, its ``key``, a ``name`` when
the case gives it one, and ``in_service`` when it is switched off.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from tensa.engines.andes.elements import network_of, params_of
from tensa.engines.andes.stand_ins import alteration
from tensa.engines.case_doc import CaseDocument, system_base
from tensa.engines.language import kinds, kinds_in
from tensa.engines.roles import role_of_model

#: The kinds of ANDES that make something happen, which the document has as events.
EVENT_KINDS = ("Fault", "Toggle", "Alter")
#: The models that feed a unit's current into the network where it has no machine.
CONVERTER_MODELS = frozenset(
    {"REGCA1", "REGCP1", "REGCV1", "REGCV2", "REGF1", "REGF2", "REGF3", "PVD1", "ESD1", "EV1", "EV2"}
)
#: The second device of an event that takes two: a load step sets both powers of the load.
SECOND = "/q"
_CHANGES_OF_AN_ALTER = {"attr": "v", "rand": 0, "lb": 0, "ub": 0}
#: The fields of an event that only ANDES has a meaning for.
EVENT_EXTRAS = frozenset(_CHANGES_OF_AN_ALTER)

Handle = tuple[str, int | str]


@dataclass
class EventDevice:
    """A ``Fault``, ``Toggle`` or ``Alter`` of a System: its handle and its params."""

    kind: str
    idx: int | str
    params: Mapping[str, Any]
    name: str | None = None
    in_service: bool = True

    @property
    def at(self) -> float | None:
        """When it acts, ``None`` for one that never does: ANDES passes over a time below 0."""
        t = self.params.get("tf" if self.kind == "Fault" else "t")
        return float(t) if isinstance(t, int | float) and t >= 0 else None


# ----- the devices of a System as events -----


@dataclass
class _Load:
    p_mw: float
    q_mvar: float


@dataclass
class _Reader:
    """Tells events in the order they happen, since what one does depends on those before."""

    document: CaseDocument
    kind_of: Mapping[str, str]
    status: dict[str, bool] = field(default_factory=dict)
    loads: dict[str, _Load] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.base = system_base(self.document)
        for name in ("lines", "transformers", "generators", "loads", "shunts", "buses", "devices"):
            for record in getattr(self.document, name):
                self.status[record.key] = record.in_service
        net = network_of(self.document)
        for load in self.document.loads:
            drawn = params_of(load, net)[1]
            self.loads[load.key] = _Load(drawn["p0"] * self.base, drawn["q0"] * self.base)

    def tell(self, device: EventDevice, key: str) -> dict[str, Any]:
        params = device.params
        t = device.at
        if device.kind == "Fault":
            told: dict[str, Any] = {"kind": "bus_fault", "bus": key, "t_on": t}
            if (tc := params.get("tc")) is not None and tc >= 0:
                told["t_clear"] = tc
            told["r_pu"] = params.get("rf", 0.0)
            told["x_pu"] = params.get("xf", 1e-4)
            return told
        kind = self.kind_of[key]
        if device.kind == "Toggle":
            on = self.status[key]
            if device.in_service:
                self.status[key] = not on
            return {"t": t, **self._switched(kind, key, opens=on)}
        return {"t": t, **self._altered(kind, key, params, device.in_service)}

    def _switched(self, kind: str, key: str, *, opens: bool) -> dict[str, Any]:
        if kind == "Line":
            return {"kind": "branch_trip" if opens else "branch_close", "target": key}
        if opens and (
            kind in ("PV", "Slack") or role_of_model(kind) == "machine" or kind in CONVERTER_MODELS
        ) and key.startswith("gen:"):
            return {"kind": "gen_trip", "target": key.split("/", 1)[0]}
        if kind == "PQ":
            drawn = _Load(0.0, 0.0) if opens else self.loads[key]
            return {"kind": "load_step", "target": key, "p_mw": drawn.p_mw, "q_mvar": drawn.q_mvar}
        return {"kind": "set", "target": key, "param": "u", "value": 0.0 if opens else 1.0}

    def _altered(
        self, kind: str, key: str, params: Mapping[str, Any], acts: bool
    ) -> dict[str, Any]:
        source, amount = str(params.get("src")), params.get("amount")
        method = str(params.get("method") or "=")
        extra = {
            name: params[name]
            for name, usual in _CHANGES_OF_AN_ALTER.items()
            if params.get(name) not in (None, usual)
        }
        if kind == "PQ" and source in ("Ppf", "Qpf") and amount is not None and not extra:
            before = self.loads[key]
            after = _Load(before.p_mw, before.q_mvar)
            if source == "Ppf":
                after.p_mw = altered(before.p_mw, method, amount, self.base)
            else:
                after.q_mvar = altered(before.q_mvar, method, amount, self.base)
            if acts:
                self.loads[key] = after
            return {"kind": "load_step", "target": key, "p_mw": after.p_mw, "q_mvar": after.q_mvar}
        told = {"kind": "set", "target": key, "param": source, "value": amount, **extra}
        return told if method == "=" else {**told, "method": method}


def altered(value: float, method: str, amount: float, base: float) -> float:
    """A power in MW after ANDES's ``Alter``, whose operand is per unit of ``base``
    when it is added and a plain number when it scales."""
    if method == "=":
        return amount * base
    if method == "+":
        return value + amount * base
    if method == "-":
        return value - amount * base
    return value * amount if method == "*" else value / amount


def events_of(
    devices: Iterable[EventDevice],
    document: CaseDocument,
    keys: Mapping[tuple[str, str], str],
    notes: list[str],
) -> list[tuple[EventDevice, dict[str, Any]]]:
    """Each device with the event it amounts to, in time order.

    A ``Toggle`` on a line opens or closes the branch, one on a machine, a plant or a static
    generator trips the unit, and one on a load is a load step to nothing or back; on anything
    else, and for a unit that comes back, it is a ``set`` of the element's status ``u``. An
    ``Alter`` of the power a load draws is a ``load_step``, with the load's other power as it
    stands by then, and any other a ``set`` with its method. One that never acts, or that acts
    on what the case does not have, is named in ``notes`` and left out.
    """

    def key_of(model: str, idx: Any) -> str | None:
        return next((keys[(kind, str(idx))] for kind in kinds_in(model) if (kind, str(idx)) in keys), None)

    kind_of = {key: kind for (kind, _), key in keys.items()}
    reader = _Reader(document, kind_of)
    told: list[tuple[EventDevice, dict[str, Any]]] = []
    for device in sorted(devices, key=lambda one: -1.0 if one.at is None else one.at):
        model = "Bus" if device.kind == "Fault" else str(device.params.get("model") or "")
        idx = device.params.get("bus" if device.kind == "Fault" else "dev")
        if device.at is None:
            notes.append(f"{device.kind} {device.idx} has no time, so it never happens, and is left out")
            continue
        key = key_of(model, idx) if idx is not None else None
        if key is None:
            notes.append(
                f"the event at {device.at:g} s acts on {model} {idx}, which the case "
                "has no key for, and is left out"
            )
            continue
        told.append((device, reader.tell(device, key)))
    return told


# ----- an event as devices of ANDES -----


@dataclass(frozen=True)
class Acting:
    """The devices one event needs, or why ANDES cannot have it."""

    devices: tuple[tuple[str, dict[str, Any]], ...] = ()
    problem: str | None = None


def event_devices(document: CaseDocument, handles: Mapping[str, Handle]) -> list[Acting]:
    """What each event of ``document`` is to ANDES, in the order of its events.

    ANDES's ``Toggle`` flips a status, whatever it is, while an event says what it is to be. One
    that finds the element as it leaves it changes nothing, and gets no device.
    """
    base = system_base(document)
    status = {
        record.key: record.in_service
        for name in ("lines", "transformers", "generators", "loads", "shunts", "buses", "devices")
        for record in getattr(document, name)
    }
    kind_of = {record.key: record.kind for record in document.devices}
    net = network_of(document)
    # What each load draws by then. One that varies with the voltage starts from what it draws at
    # the voltage of the power flow, which is not known here, so any step of it is a change.
    draws = {
        load.key: (drawn["p0"] * base, drawn["q0"] * base)
        for load in document.loads
        if load.zip is None or not any((*load.zip.p[:2], *load.zip.q[:2]))
        for drawn in (params_of(load, net)[1],)
    }
    unit_source: dict[str, str] = {}
    for record in document.devices:
        unit = record.refs.get("gen")
        if not isinstance(unit, str) or record.key not in handles:
            continue
        if kinds()[record.kind]["group"] == "SynGen" or record.kind in CONVERTER_MODELS:
            unit_source.setdefault(unit, record.key)

    def switch(key: str, on: bool, t: Any) -> Acting:
        if status.get(key, True) == on:
            return Acting()
        status[key] = on
        model, idx = handles[key]
        return Acting((("Toggle", {"model": model, "dev": idx, "t": t}),))

    def acting(event: Mapping[str, Any]) -> Acting:
        kind = event["kind"]
        key = str(event.get("bus") if kind == "bus_fault" else event.get("target"))
        if key not in handles:
            return Acting(problem=f"it acts on {key}, which ANDES has no model for")
        model, idx = handles[key]
        t = event.get("t")
        if kind == "bus_fault":
            fault = {"bus": idx, "tf": event.get("t_on"), "tc": event.get("t_clear"),
                     "rf": event.get("r_pu"), "xf": event.get("x_pu")}  # fmt: skip
            return Acting((("Fault", {name: v for name, v in fault.items() if v is not None}),))
        if kind in ("branch_trip", "branch_close"):
            return switch(key, kind == "branch_close", t)
        if kind == "gen_trip":
            # The machine goes, or the converter of a unit that has none: a run takes the
            # static generator out of a unit that has a dynamic model, whatever its status.
            return switch(unit_source.get(key, key), False, t)
        if kind == "load_step":
            wanted = (event.get("p_mw") or 0.0, event.get("q_mvar") or 0.0)
            if wanted == (0.0, 0.0):
                return switch(key, False, t)
            back = switch(key, True, t).devices
            stands, draws[key] = draws.get(key), wanted
            changes = [
                (source, power)
                for source, power, before in zip(("Ppf", "Qpf"), wanted, stands or (None, None), strict=True)
                if before is None or not math.isclose(power, before, rel_tol=1e-12)
            ]
            return Acting(
                back
                + tuple(
                    ("Alter", {"model": model, "dev": idx, "src": source, "t": t, "method": "=",
                               "amount": power / base})
                    for source, power in changes
                )
            )  # fmt: skip
        if kind == "set" and event.get("param") in ("u", "in_service") and "method" not in event:
            return switch(key, bool(event.get("value")), t)
        if kind == "set":
            extra = {name: event[name] for name in _CHANGES_OF_AN_ALTER if name in event}
            source, method, amount = event.get("param"), event.get("method") or "=", event.get("value")
            own = kind_of.get(key, model)
            if own != model:
                try:
                    source, amount = alteration(own, str(source), method, float(amount or 0.0))
                except ValueError as exc:
                    return Acting(problem=str(exc))
            change = {"model": model, "dev": idx, "src": source, "t": t, "method": method, "amount": amount}
            return Acting((("Alter", change | extra),))
        return Acting(problem=f"ANDES has nothing for an event of the kind {kind}")

    when = [event.get("t_on") if event["kind"] == "bus_fault" else event.get("t") for event in document.events]
    answer: dict[int, Acting] = {}
    for at in sorted(range(len(when)), key=lambda one: when[one] or 0.0):
        event = document.events[at]
        t = when[at]
        if event.get("in_service", True) and t is not None and t >= 0:
            answer[at] = acting(event)
            continue
        # One that is switched off, or has no time or one below zero, changes nothing for those
        # after it.
        held, drawn_before = dict(status), dict(draws)
        answer[at] = acting(event)
        status.clear()
        status.update(held)
        draws.clear()
        draws.update(drawn_before)
    return [answer[at] for at in range(len(when))]


__all__ = [
    "CONVERTER_MODELS",
    "EVENT_EXTRAS",
    "EVENT_KINDS",
    "SECOND",
    "Acting",
    "EventDevice",
    "altered",
    "event_devices",
    "events_of",
]
