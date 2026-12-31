"""What the loads are in a time-domain run or an eigenvalue analysis on ANDES."""

from __future__ import annotations

from typing import Any

from tensa.core.errors import TdsRequestError

#: The parts of ``PQ.config`` that weigh a load's power as constant power, current and
#: impedance once a run starts (contract 16 in ``ANDES_VERSIONS.md``).
_WEIGHTS = {
    "impedance": {"p2p": 0.0, "p2i": 0.0, "p2z": 1.0, "q2q": 0.0, "q2i": 0.0, "q2z": 1.0},
    "power": {"p2p": 1.0, "p2i": 0.0, "p2z": 0.0, "q2q": 1.0, "q2i": 0.0, "q2z": 0.0},
}

#: What a change of a load's power acts on where the load is a constant impedance, and how much
#: of it one of power is at the voltage ``v0`` the run starts from.
_AS_IMPEDANCE = {"Ppf": "Req", "Qpf": "Xeq"}


def aim_load_steps(ss: Any) -> None:
    """Make the case's changes of a load's power act on a load that is a constant impedance.

    A step of a load is an ``Alter`` of ``Ppf`` and ``Qpf``, the powers a run starts from. The
    equations of a constant impedance load do not read them (contract 16 in
    ``ANDES_VERSIONS.md``), so the step goes to the conductance and the susceptance that draw
    that power at the voltage of the power flow. For a System whose power flow is solved and
    whose run has not started; a second call changes nothing.
    """
    config = ss.PQ.config
    if float(config.p2z) != 1.0 or float(config.q2z) != 1.0:
        return
    alter = ss.Alter
    for at in range(alter.n):
        aimed = _AS_IMPEDANCE.get(alter.src.v[at])
        if aimed is None or alter.model.v[at] not in ("PQ", "StaticLoad") or alter.attr.v[at] != "v":
            continue
        v0 = float(ss.Bus.get(src="v", idx=ss.PQ.get(src="bus", idx=alter.dev.v[at], attr="v"), attr="v"))
        alter.src.v[at] = aimed
        if alter.method.v[at] in ("=", "+", "-"):
            alter.amount.v[at] /= v0**2
        for bound in (alter.lb, alter.ub):
            bound.v[at] /= v0**2


def check_load_model(load_model: str | None) -> None:
    """Refuse a load model ANDES has none for."""
    if load_model is not None and load_model not in _WEIGHTS:
        raise TdsRequestError(
            f"load_model {load_model!r} is not available with ANDES, which has "
            + " and ".join(repr(name) for name in _WEIGHTS)
            + ": its loads are PQ loads, with no parts of their own"
        )


def set_load_model(ss: Any, load_model: str | None) -> None:
    """Make the loads of ``ss`` constant impedance or constant power from the start of a run.

    ``ss`` is at its power flow. ``None`` is what ANDES has, which is constant impedance.
    """
    check_load_model(load_model)
    if load_model is not None:
        for name, value in _WEIGHTS[load_model].items():
            setattr(ss.PQ.config, name, value)


__all__ = ["aim_load_steps", "check_load_model", "set_load_model"]
