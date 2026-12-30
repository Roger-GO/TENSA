"""Export an ANDES session's case for the other engines."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

from pydantic import ValidationError

from tensa.core.disturbance import DisturbanceSpec, FaultSpec, ToggleSpec
from tensa.engines.andes.case_doc import at_power_flow, build_case_document
from tensa.engines.andes.events import EVENT_EXTRAS, EventDevice, event_devices, events_of
from tensa.engines.case_doc import CaseDocument
from tensa.engines.exchange import Exchange, as_disturbance, fingerprint
from tensa.engines.language.held import as_dict
from tensa.engines.study_doc import Disturbance

if TYPE_CHECKING:
    from tensa.core.wrapper import Wrapper


def at_operating_point(wrapper: Wrapper, document: CaseDocument) -> CaseDocument:
    """``document`` with the voltages and outputs of the power flow, where one has converged.

    After a time-domain run the System stands at the end of it, which is no power flow, and
    the document keeps what the case says. So does a generator a machine has taken over, which
    ANDES switches off when a run is prepared, its output with it.
    """
    ss = wrapper._require_loaded()  # noqa: SLF001
    if not at_power_flow(ss):
        return document
    book = wrapper.keys()
    base = float(ss.config.mva)
    voltage = {
        str(idx): (float(v), math.degrees(float(a)))
        for idx, v, a in zip(ss.Bus.idx.v, ss.Bus.v.v, ss.Bus.a.v, strict=True)
    }
    output = {
        str(idx): (float(p) * base, float(q) * base)
        for model in (ss.PV, ss.Slack)
        if model.n
        for idx, u, p, q in zip(model.idx.v, model.u.v, model.p.v, model.q.v, strict=True)
        if u
    }

    def held(record: Any, values: dict[str, tuple[float, float]], *names: str) -> Any:
        entry = book.entry_of(record.key)
        found = values.get(str(entry.idx)) if entry is not None else None
        if found is None or not all(math.isfinite(value) for value in found):
            return record
        return record.model_copy(update=dict(zip(names, found, strict=True)))

    buses = [held(bus, voltage, "v_pu", "angle_deg") for bus in document.buses]

    return document.model_copy(
        update={
            "buses": buses,
            "generators": [held(g, output, "p_mw", "q_mvar") for g in document.generators],
        }
    )


def export_exchange(wrapper: Wrapper) -> dict[str, Any]:
    """The open case for the engines, without changing the System, disturbances or edit log."""
    document = build_case_document(wrapper)
    case_path = wrapper._case_path  # noqa: SLF001
    folder = case_path.parent if case_path is not None else wrapper._workspace  # noqa: SLF001
    acting, acting_notes = _acting(wrapper)
    return Exchange(
        document=document.model_dump(mode="json", by_alias=True),
        held=as_dict(wrapper.held),
        fingerprint=fingerprint(document),
        acting=acting,
        acting_notes=acting_notes,
        case_path=str(case_path) if case_path is not None else None,
        folder=str(folder) if folder is not None else None,
    ).as_dict()


def _acting(wrapper: Wrapper) -> tuple[list[dict[str, Any]], list[str]]:
    """The case's events and the session's disturbances, as study disturbances."""
    held = wrapper.held
    notes: list[str] = []
    devices: list[EventDevice] = []
    told: list[dict[str, Any]] = []
    needed = event_devices(held.document, held.handles)
    for event, acting in zip(held.document.events, needed, strict=True):
        if not event.get("in_service", True):
            continue
        if acting.problem is not None:
            told.append(event)
        devices += [EventDevice(kind, "", params) for kind, params in acting.devices]
    # One list, because a second toggle of a device undoes the first whoever added it.
    devices += [_device_of(spec) for spec in wrapper.list_disturbances()]
    told += [event for _, event in events_of(devices, held.document, held.keys, notes)]
    answer: list[dict[str, Any]] = []
    for event in told:
        one = as_disturbance(event)
        try:
            Disturbance.model_validate(one)
            if of_andes := sorted(EVENT_EXTRAS & event.keys()):
                raise ValueError(f"only ANDES knows its {', '.join(of_andes)}")
        except ValueError as exc:
            when = event.get("t_on", event.get("t"))
            what = str(event.get("name") or event.get("key") or event["kind"])
            notes.append(
                f"the event {what} at {when} s is left out of the runs of other engines: "
                f"{_reason(exc)}"
            )
            continue
        answer.append(one)
    return answer, notes


def _reason(exc: ValueError) -> str:
    if isinstance(exc, ValidationError):
        return "; ".join(str(error["msg"]).removeprefix("Value error, ") for error in exc.errors())
    return str(exc)


def _device_of(spec: DisturbanceSpec) -> EventDevice:
    """A disturbance of the session as the device it is in the System."""
    if isinstance(spec, FaultSpec):
        fault = {"bus": spec.bus_idx, "tf": spec.tf, "tc": spec.tc, "rf": spec.rf, "xf": spec.xf}
        return EventDevice("Fault", "", fault)
    params: dict[str, Any] = {"model": spec.model, "dev": spec.dev_idx, "t": spec.t}
    if isinstance(spec, ToggleSpec):
        return EventDevice("Toggle", "", params)
    return EventDevice(
        "Alter", "", params | {"src": spec.src, "method": spec.method, "amount": spec.amount}
    )


__all__ = ["at_operating_point", "export_exchange"]
