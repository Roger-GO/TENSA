"""What the loads are in a time-domain run or an eigenvalue analysis on ANDES."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from tensa.core.errors import TdsRequestError, short_repr
from tensa.engines.andes.loads import give_one_law
from tensa.engines.load_shares import load_notes

if TYPE_CHECKING:
    from tensa.engines.case_doc import CaseDocument

#: The parts of ``PQ.config`` that weigh a load's power as constant power, current and
#: impedance once a run starts (contract 16 in ``ANDES_VERSIONS.md``).
_WEIGHTS = {
    "impedance": {"p2p": 0.0, "p2i": 0.0, "p2z": 1.0, "q2q": 0.0, "q2i": 0.0, "q2z": 1.0},
    "power": {"p2p": 1.0, "p2i": 0.0, "p2z": 0.0, "q2q": 1.0, "q2i": 0.0, "q2z": 0.0},
}

#: Where a System keeps what was asked for its loads.
_ASKED = "_tensa_load_model"

#: What the loads can be asked to be. ``None`` is nothing asked, which is ``as-case``.
LOAD_MODELS = ("impedance", "power", "as-case")

#: What a change of a load's power acts on where the load is a constant impedance, and how much
#: of it one of power is at the voltage ``v0`` the run starts from.
_AS_IMPEDANCE = {"Ppf": "Req", "Qpf": "Xeq"}


def aim_load_steps(ss: Any) -> None:
    """Make the case's changes of a load's power act on a load that is a constant impedance.

    A step of a load is an ``Alter`` of ``Ppf`` and ``Qpf``, the powers a run starts from. The
    equations of a constant impedance load do not read them (contract 16 in
    ``ANDES_VERSIONS.md``), so the step goes to the conductance and the susceptance that draw
    that power at the voltage of the power flow. A load with a ``ZIP`` is left alone, since
    :func:`~tensa.engines.andes.loads.let_events_reach_zip` reads its powers. For a System whose
    power flow is solved and whose run has not started; a second call changes nothing.
    """
    config = ss.PQ.config
    if float(config.p2z) != 1.0 or float(config.q2z) != 1.0:
        return
    alter, split = ss.Alter, set(ss.ZIP.pq.v)
    for at in range(alter.n):
        aimed = _AS_IMPEDANCE.get(alter.src.v[at])
        if aimed is None or alter.model.v[at] not in ("PQ", "StaticLoad") or alter.attr.v[at] != "v":
            continue
        if alter.dev.v[at] in split:
            continue
        v0 = float(ss.Bus.get(src="v", idx=ss.PQ.get(src="bus", idx=alter.dev.v[at], attr="v"), attr="v"))
        alter.src.v[at] = aimed
        if alter.method.v[at] in ("=", "+", "-"):
            alter.amount.v[at] /= v0**2
        for bound in (alter.lb, alter.ub):
            bound.v[at] /= v0**2


def check_load_model(load_model: str | None) -> None:
    """Refuse what is no load model."""
    if load_model is not None and load_model not in LOAD_MODELS:
        raise TdsRequestError(
            f"unknown load_model {short_repr(load_model)}; expected "
            + ", ".join(repr(name) for name in LOAD_MODELS)
        )


def set_load_model(ss: Any, load_model: str | None) -> None:
    """Make the loads of ``ss`` what is asked for them from the start of a run, or what the case
    says.

    ``None`` and ``as-case`` are what the case says: a load it gives shares of constant
    impedance, current and power has a ``ZIP``, which follows them, and any other is a ``PQ``,
    whose weights are here a constant impedance. ``impedance`` and ``power`` make that of both
    kinds. ``ss`` is at its power flow, which writes the shares for the voltage it finds, and
    its run has not started.
    """
    check_load_model(load_model)
    setattr(ss, _ASKED, load_model)
    if load_model in _WEIGHTS:
        give_one_law(ss, "z" if load_model == "impedance" else "p")
    for name, value in _WEIGHTS["power" if load_model == "power" else "impedance"].items():
        setattr(ss.PQ.config, name, value)


def notes_on_loads(ss: Any, document: CaseDocument) -> list[str]:
    """What the loads were in the run or the analysis of ``ss``, by the keys of the case."""
    loads = {load.key for load in document.loads}
    own = {
        str(ref)
        for device in document.devices
        if device.in_service
        for ref in device.refs.values()
        if ref in loads
    }
    return load_notes(document, getattr(ss, _ASKED, None), own)


__all__ = ["LOAD_MODELS", "aim_load_steps", "check_load_model", "notes_on_loads", "set_load_model"]
