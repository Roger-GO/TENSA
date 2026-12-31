"""What the loads are in a time-domain run or an eigenvalue analysis on ANDES."""

from __future__ import annotations

from typing import Any

from tensa.core.errors import TdsRequestError
from tensa.core.wrapper.base import WrapperBase

#: The parts of ``PQ.config`` that weigh a load's power as constant power, current and
#: impedance once a run starts (contract 16 in ``ANDES_VERSIONS.md``).
_WEIGHTS = {
    "impedance": {"p2p": 0.0, "p2i": 0.0, "p2z": 1.0, "q2q": 0.0, "q2i": 0.0, "q2z": 1.0},
    "power": {"p2p": 1.0, "p2i": 0.0, "p2z": 0.0, "q2q": 1.0, "q2i": 0.0, "q2z": 0.0},
}

#: Where a System keeps the weights it came with, once they are changed.
_OWN = "_tensa_load_weights"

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


class LoadModelMixin(WrapperBase):
    """The load model of the runs of a session."""

    def set_load_model(self, load_model: str | None) -> None:
        """Make the loads constant impedance or constant power from the start of a run.

        ``None`` is what the System came with, which is constant impedance: what an earlier
        analysis asked for does not stay. A run that carries on from another keeps its loads
        with ``None``; one that asks to change them on the way is refused, since the loads
        would jump at the voltages the run has reached.
        """
        if load_model is not None and load_model not in _WEIGHTS:
            raise TdsRequestError(
                f"load_model {load_model!r} is not available with ANDES, which has "
                + " and ".join(repr(name) for name in _WEIGHTS)
                + ": its loads are PQ loads, with no parts of their own"
            )
        ss = self._require_loaded()
        config = ss.PQ.config
        own: dict[str, float] | None = getattr(ss, _OWN, None)
        if load_model is not None:
            wanted = _WEIGHTS[load_model]
        elif own is None or float(ss.dae.t) > 0.0:
            return
        else:
            wanted = own
        if all(float(getattr(config, name)) == value for name, value in wanted.items()):
            return
        if float(ss.dae.t) > 0.0:
            raise TdsRequestError(
                "the loads of a run cannot change their model on the way. Call reload with "
                f"keep_edits=true and start the run again from 0 s with load_model {load_model!r}"
            )
        if own is None:
            setattr(ss, _OWN, {name: float(getattr(config, name)) for name in wanted})
        for name, value in wanted.items():
            setattr(config, name, value)
        if bool(getattr(ss.TDS, "initialized", False)):
            # An initialised System works on copies of the weights and holds the Jacobian it
            # made with them, which an eigenvalue analysis reads. At the start of a run the
            # loads draw the same power by either model, so the state stands.
            ss.PQ.refresh_inputs()
            ss.PQ.refresh_inputs_arg()
            models = ss.exist.pflow_tds
            ss.TDS.fg_update(models)
            ss.j_update(models=models)


__all__ = ["LoadModelMixin", "aim_load_steps"]
