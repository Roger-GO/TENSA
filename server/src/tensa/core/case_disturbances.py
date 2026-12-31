"""What happens in time to the open case: its own events, and the disturbances of the next run.

A disturbance belongs to the system and not to an engine. A client gives one in the words of the
disturbance route (a ``Fault``, a ``Toggle`` or an ``Alter`` of an element) or as a disturbance of
a study document. :meth:`CaseDisturbances.happening` tells the case's events and all of these
together in the form of the case document, in the order they happen, and that list is what every
engine's run is given.

What is checked here is that a disturbance names something the case has. That an engine cannot make
one of them is said by the run on that engine.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import ValidationError

from tensa.core.case_edits import CaseEdits
from tensa.core.case_events import CaseEvent, event_from_spec
from tensa.core.disturbance import AlterSpec, DisturbanceSpec, FaultSpec, ToggleSpec
from tensa.core.errors import DisturbanceValidationError, ElementValidationError
from tensa.engines.andes.events import (
    EVENT_EXTRAS,
    EVENT_KINDS,
    SECOND,
    EventDevice,
    event_devices,
    events_of,
)
from tensa.engines.exchange import as_disturbance
from tensa.engines.language import kinds
from tensa.engines.language.held import HeldCase
from tensa.engines.study_doc import Disturbance, StudyDocError

#: How many of what the case holds a refusal names.
_SHOWN = 10
_SPECS: Mapping[str, type[FaultSpec | ToggleSpec | AlterSpec]] = {
    "fault": FaultSpec,
    "toggle": ToggleSpec,
    "alter": AlterSpec,
}
#: The device of the disturbance route each kind of a study document is one of.
_DEVICE = {"bus_fault": "Fault", "branch_trip": "Toggle", "branch_close": "Toggle", "gen_trip": "Toggle"}
_SWITCHES = ("branch_trip", "branch_close")
#: What a disturbance of each kind acts on, by the bucket of the key book.
_ACTS_ON = {
    "bus_fault": ("bus",),
    "branch_trip": ("line", "transformer"),
    "branch_close": ("line", "transformer"),
    "gen_trip": ("generator",),
    "setpoint": ("generator",),
    "load_step": ("load",),
}


@dataclass(frozen=True)
class Pending:
    """One disturbance of the next run.

    ``spec`` is what the disturbance route was given, or ``neutral`` the disturbance of a study
    document. ``device`` is the kind and the idx it goes by, among the case's own events.
    """

    device: tuple[str, str]
    spec: DisturbanceSpec | None = None
    neutral: dict[str, Any] | None = None

    @property
    def key(self) -> str:
        """The key of the event it is told as."""
        return f"event:session:{self.device[1]}"

    def as_dict(self) -> dict[str, Any]:
        """As a snapshot keeps it."""
        return self.spec.model_dump() if self.spec is not None else {"neutral": self.neutral}


def spec_of(data: Mapping[str, Any]) -> DisturbanceSpec | None:
    """A disturbance as the route takes it, from its JSON; ``None`` for another kind."""
    made = _SPECS.get(str(data.get("kind")))
    return None if made is None else made(**data)


def _listed(held: HeldCase, model: str) -> str:
    """What the case has of a kind, for the refusal of one it has not."""
    found = [str(idx) for kind, idx in held.handles.values() if kind == model]
    if not found:
        return "It has none."
    more = f" and {len(found) - _SHOWN} more" if len(found) > _SHOWN else ""
    return f"It has {', '.join(found[:_SHOWN])}{more}."


def alterable(kind: str) -> list[str]:
    """The parameters an ``Alter`` can change of a kind: its numbers, and the powers a load or a
    battery starts a run from, which are none of the parameters it is described by."""
    from tensa.core.wrapper.params import _ALTERABLE_SERVICES

    known = kinds().get(kind)
    if known is None:
        raise ElementValidationError(f"unknown model {kind!r}")
    numbers = [name for name, item in known["params"].items() if item["type"] in ("number", "flag")]
    return [*numbers, *(name for name in _ALTERABLE_SERVICES.get(kind, ()) if name not in numbers)]


class CaseDisturbances(CaseEdits):
    """The disturbances of the next run, beside the events of the open case."""

    #: In the order they were added. The list is replaced and never changed in place.
    _pending: list[Pending]
    #: Those a bundle or a snapshot brought, as the topology lists them.
    _restored_events: list[CaseEvent]
    #: Whether the events of the case act in a run. They do not where an analysis was handed the
    #: case with what is to happen in it.
    _events_act: bool

    def _start_disturbances(self) -> None:
        """Nothing pending, and the events of the case act."""
        self._pending = []
        self._restored_events = []
        self._events_act = True

    # ---- what a client gives -----

    def _acted_on(self, held: HeldCase, model: str, idx: Any) -> str:
        """The key of the element a spec names, or the refusal of one that is not there."""
        # A generator is one or the other by its bus, which a client need not know.
        names = (model, *({"PV", "Slack"} - {model})) if model in ("PV", "Slack") else (model,)
        for name in names:
            if (key := held.keys.get((name, str(idx)))) is not None and name not in EVENT_KINDS:
                return key
        if model not in kinds():
            raise DisturbanceValidationError(f"there is no model {model!r} to disturb")
        raise DisturbanceValidationError(
            f"no {model} with idx {idx!r} to disturb. {_listed(held, model)}"
        )

    def alterable_params(self, model: str) -> list[str]:
        """What an ``Alter`` can change of a kind of element of the open case."""
        self.held  # noqa: B018 - no case is the first refusal
        return alterable(model)

    def _device_of(self, held: HeldCase, spec: DisturbanceSpec, key: str) -> EventDevice:
        """A spec as the device it is among those of the case's events."""
        if isinstance(spec, FaultSpec):
            bus = held.handles[self._acted_on(held, "Bus", spec.bus_idx)][1]
            fault = {"bus": bus, "tf": spec.tf, "tc": spec.tc, "rf": spec.rf, "xf": spec.xf}
            return EventDevice("Fault", key, fault)
        model, idx = held.handles[self._acted_on(held, spec.model, spec.dev_idx)]
        params: dict[str, Any] = {"model": model, "dev": idx, "t": spec.t}
        if isinstance(spec, ToggleSpec):
            return EventDevice("Toggle", key, params)
        change = {"src": spec.src, "method": spec.method, "amount": spec.amount}
        return EventDevice("Alter", key, params | change)

    def add_disturbance(self, spec: DisturbanceSpec) -> int | str:
        """Hold a disturbance for the next run, and answer the idx it goes by.

        One can be added before a run and after one: the next run has all of them. Raises
        :class:`DisturbanceValidationError` for one that names nothing of the case.
        """
        held = self.held
        self._device_of(held, spec, "")
        if isinstance(spec, FaultSpec) and 0.0 <= spec.tc <= spec.tf:
            raise DisturbanceValidationError(
                f"the fault is cleared at {spec.tc:g} s and starts at {spec.tf:g} s: tc has to be "
                "later than tf"
            )
        if isinstance(spec, AlterSpec) and spec.src not in (known := alterable(spec.model)):
            raise DisturbanceValidationError(
                f"{spec.model} has no parameter {spec.src!r} to change. It has {', '.join(known)}."
            )
        kind = "Fault" if isinstance(spec, FaultSpec) else "Toggle" if isinstance(spec, ToggleSpec) else "Alter"
        return self._hold(kind, spec=spec)

    def go_through(self, disturbances: Sequence[Mapping[str, Any]]) -> None:
        """Have the next run go through these disturbances of a study document and nothing else:
        the events of the case do not act, and those held before are forgotten."""
        before = (self._pending, self._restored_events, self._events_act)
        self.clear_disturbances()
        self._events_act = False
        try:
            for one in disturbances:
                self.add_neutral_disturbance(one)
        except DisturbanceValidationError:
            self._pending, self._restored_events, self._events_act = before
            raise

    def add_neutral_disturbance(self, neutral: Mapping[str, Any]) -> int | str:
        """Hold a disturbance of a study document for the next run, as :meth:`add_disturbance`."""
        try:
            item = Disturbance.model_validate(neutral)
        except StudyDocError as exc:
            raise DisturbanceValidationError(str(exc)) from exc
        except ValidationError as exc:
            problem = exc.errors()[0]
            place = ".".join(str(part) for part in problem["loc"])
            text = str(problem["msg"]).removeprefix("Value error, ")
            raise DisturbanceValidationError(f"{place}: {text}" if place else text) from exc
        from tensa.engines.language.held import key_entry

        held = self.held
        key = str(item.bus if item.kind == "bus_fault" else item.target)
        if key not in held.records and key not in held.handles:
            raise DisturbanceValidationError(f"the case has no element {key!r} for the {item.kind}")
        wanted = _ACTS_ON.get(item.kind)
        if wanted is not None and key_entry(held, key).bucket not in wanted:
            raise DisturbanceValidationError(
                f"a {item.kind} acts on a {' or a '.join(wanted)}, and {key!r} is none"
            )
        return self._hold(
            _DEVICE.get(item.kind, "Alter"), neutral=item.model_dump(mode="json", exclude_none=True)
        )

    def _hold(
        self, kind: str, *, spec: DisturbanceSpec | None = None, neutral: dict[str, Any] | None = None
    ) -> str:
        taken = {str(idx) for model, idx in self.held.handles.values() if model == kind}
        taken |= {item.device[1] for item in self._pending if item.device[0] == kind}
        number = 1
        while f"{kind}_{number}" in taken:
            number += 1
        item = Pending((kind, f"{kind}_{number}"), spec, neutral)
        self._pending = [*self._pending, item]
        return item.device[1]

    def disturbances_as_given(self) -> list[dict[str, Any]]:
        """The disturbances of the next run, each as it was given, in the order they were added."""
        return [
            item.spec.model_dump() if item.spec is not None else dict(item.neutral or {})
            for item in self._pending
        ]

    def list_disturbances(self) -> list[DisturbanceSpec]:
        """Those of :meth:`disturbances_as_given` that name an element by its model and idx."""
        return [item.spec for item in self._pending if item.spec is not None]

    def clear_disturbances(self) -> None:
        """Forget the disturbances of the next run. The events of the case stay."""
        self._pending = []
        self._restored_events = []

    # ---- what a run goes through -----

    def _own_events(self) -> list[dict[str, Any]]:
        """The events of the case that act: not one switched off, or whose time is below zero."""
        if not self._events_act:
            return []
        return [
            event
            for event in self.held.document.events
            if event.get("in_service", True) and when(event) >= 0.0
        ]

    def happening(self) -> tuple[list[dict[str, Any]], list[str]]:
        """Everything a run goes through, as events of the case document in the order they happen,
        and what is said of one that never does.

        An event says what an element is to be. A ``Toggle`` changes what it is, so what one does
        depends on all that come before it, whoever gave them.
        """
        held = self.held
        given = self._own_events()
        given += [{**item.neutral, "key": item.key} for item in self._pending if item.neutral is not None]
        own = {str(event["key"]): event for event in given}
        notes: list[str] = []
        devices: list[EventDevice] = []
        told: list[dict[str, Any]] = []
        document = held.document.model_copy(update={"events": given})
        for event, acting in zip(given, event_devices(document, held.handles), strict=True):
            if acting.problem is not None:
                told.append(event)
            elif not acting.devices:
                notes.append(
                    f"{event['key']} finds its element as it would leave it, so it changes nothing"
                )
            devices += [
                EventDevice(kind, str(event["key"]) + SECOND * at, params)
                for at, (kind, params) in enumerate(acting.devices)
            ]
        devices += [
            self._device_of(held, item.spec, item.key) for item in self._pending if item.spec is not None
        ]
        found: dict[str, dict[str, Any]] = {}
        for device, event in events_of(devices, held.document, held.keys, notes):
            # An event that takes two devices is told by the last, which knows of both.
            key = str(device.idx)
            while key.endswith(SECOND):
                key = key.removesuffix(SECOND)
            was = own.get(key)
            if was is not None and _does_as(was, event):
                found[key] = was
            else:
                name = {} if was is None or not was.get("name") else {"name": was["name"]}
                found[key] = {"key": key, **event, **name}
        told += found.values()
        return sorted(told, key=when), notes

    def acting(self) -> tuple[list[dict[str, Any]], list[str]]:
        """:meth:`happening` as disturbances of a study document, by key, and what is said of one
        that is none."""
        events, notes = self.happening()
        answer: list[dict[str, Any]] = []
        for event in events:
            one = as_disturbance(event)
            try:
                Disturbance.model_validate(one)
                if of_andes := sorted(EVENT_EXTRAS & event.keys()):
                    raise ValueError(f"only ANDES knows its {', '.join(of_andes)}")
            except ValueError as exc:
                notes.append(
                    f"the event {event.get('name') or event['key']} at {when(event):g} s is left out "
                    f"of the runs of other engines: {_reason(exc)}"
                )
                continue
            answer.append(one)
        return answer, notes

    def told(self) -> list[dict[str, Any]]:
        """The disturbances of the session as those of a study document, in the order they happen."""
        if not self._pending:  # nor is a case needed to say so
            return []
        keys = {item.key for item in self._pending}
        return [as_disturbance(event) for event in self.happening()[0] if event["key"] in keys]

    # ---- what a change of the case does to them -----

    def _acts_on(self, item: Pending, going: Collection[str], held: HeldCase | None = None) -> bool:
        """Whether a disturbance acts on one of the elements ``going``."""
        held = held or self.held
        if item.neutral is not None:
            return bool({item.neutral.get("target"), item.neutral.get("bus")} & set(going))
        spec = item.spec
        if isinstance(spec, FaultSpec):
            return self._acted_on(held, "Bus", spec.bus_idx) in going
        assert spec is not None
        return self._acted_on(held, spec.model, spec.dev_idx) in going

    def _event_of(self, item: Pending, held: HeldCase | None = None) -> CaseEvent:
        """A disturbance as the topology and a delete list it, by the ids of ``held``."""
        if item.spec is not None:
            return event_from_spec(item.spec)
        neutral = item.neutral or {}
        key = str(neutral.get("target") or neutral.get("bus"))
        model, idx = (held or self.held).handles.get(key, (None, key))
        told: Literal["fault", "toggle", "alter"] = (
            "fault" if item.device[0] == "Fault" else "toggle" if item.device[0] == "Toggle" else "alter"
        )
        return CaseEvent(
            source="restored",
            kind=told,
            t=when(neutral),
            tc=neutral.get("t_clear"),
            model=model,
            dev_idx=idx,
        )


def when(event: Mapping[str, Any]) -> float:
    """The time of an event."""
    return float(event.get("t_on", event.get("t")) or 0.0)


def _does_as(was: Mapping[str, Any], now: Mapping[str, Any]) -> bool:
    """Whether an event still does what it said, with the others that come before it."""
    if was["kind"] in _SWITCHES or now["kind"] in _SWITCHES:
        # A branch goes by its status ``u`` as well.
        return _opens(was) == _opens(now)
    if now["kind"] == "set" and now.get("param") == "u":
        return bool(was.get("value")) == bool(now.get("value"))
    return True


def _opens(event: Mapping[str, Any]) -> bool:
    return event["kind"] == "branch_trip" or (event["kind"] == "set" and not event.get("value"))


def _reason(exc: ValueError) -> str:
    if isinstance(exc, ValidationError):
        return "; ".join(str(error["msg"]).removeprefix("Value error, ") for error in exc.errors())
    return str(exc)


def specs_of(items: Sequence[Pending]) -> list[dict[str, Any]]:
    """The disturbances as a snapshot keeps them."""
    return [item.as_dict() for item in items]


__all__ = [
    "CaseDisturbances",
    "Pending",
    "alterable",
    "spec_of",
    "specs_of",
    "when",
]
